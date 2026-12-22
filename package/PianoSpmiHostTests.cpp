// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the shared SPMI transaction lock and the arbiter channel primitives (package/PianoSpmi.h, ported from 7promac).
//   - the protocol: take/give, nesting (the interrupt state is restored per level), the counts, the bound's take-over, a lost hold;
//   - the primitives against one channel model: the command word, the byte packing, the retries outside the hold, the drain after a
//     timeout inside it, a denied read final, readStable;
//   - no lock: the primitives still run (the Hold is a no-op), as host code without a lock does.
// No threads here: the upstream test (drivers/soc/gpu/include/tests/spmi_lock_host.cpp) has the multi-kext concurrency model, which
// needs the three kext SpmiObserver.h headers; this one pins the protocol and the channel semantics.
//   c++ -std=c++20 -Wall -Wextra -Werror -I. PianoSpmiHostTests.cpp -o spmi_host && ./spmi_host
#include "PianoSpmi.h"
#include <cstdio>
#include <cstring>

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

// ----------------------------------------------------------------------------------------------------------------- the protocol
struct Host {
    PianoSpmiWords words{};
    PianoSpmiLock lock{};
    bool interrupts = true;       // the CPU's interrupt state, restored per nesting level
    unsigned masks = 0, unmasks = 0;
    uint64_t self = 0x1000, now = 0;
    unsigned spins = 0;
};

static uintptr_t mask(void *c) { Host *h = static_cast<Host *>(c); const bool was = h->interrupts; h->interrupts = false; ++h->masks; return was ? 1u : 0u; }
static void unmask(void *c, uintptr_t was) { Host *h = static_cast<Host *>(c); h->interrupts = was != 0; ++h->unmasks; }
static uint64_t self(void *c) { return static_cast<Host *>(c)->self; }
static void spin(void *c) { Host *h = static_cast<Host *>(c); ++h->spins; h->now += 1; }
static uint64_t now_us(void *c) { return static_cast<Host *>(c)->now; }

static PianoSpmiLockOps OPS = {nullptr, mask, unmask, self, spin, now_us};

static void setup(Host &h, uint32_t tag, uint32_t bound, uint64_t me)
{
    h = Host{};
    h.self = me;
    h.lock.words = &h.words;
    h.lock.tag = tag;
    h.lock.bound_us = bound;
    OPS.context = &h;
    h.lock.ops = &OPS;
}

static void testProtocol()
{
    Host h;
    setup(h, 0x57494649u, 0, 0x1000);          // "WIFI"
    CHECK(piano_spmi_owner(&h.lock) == 0);
    // Outer take: interrupts masked, the word and holder stored, depth 1.
    PianoSpmiToken a = piano_spmi_take(&h.lock);
    CHECK(a.kind == PianoSpmiTokenOuter && !h.interrupts);
    CHECK(h.words.owner == h.lock.tag && h.words.holder == h.self && h.words.depth == 1);
    CHECK(h.lock.takes == 1 && h.words.takes == 1 && h.lock.nested == 0);
    // Nested take by the same thread only counts; the interrupt state stays masked.
    PianoSpmiToken b = piano_spmi_take(&h.lock);
    CHECK(b.kind == PianoSpmiTokenNested && !h.interrupts && h.words.depth == 2);
    CHECK(h.lock.nested == 1 && h.words.nested == 1);
    piano_spmi_give(&h.lock, b);
    CHECK(!h.interrupts && h.words.depth == 1 && h.words.owner == h.lock.tag);
    piano_spmi_give(&h.lock, a);
    CHECK(h.interrupts && h.words.owner == 0 && h.words.depth == 0);
    CHECK(h.lock.takes == 1 && h.lock.contended == 0 && h.lock.lost == 0 && h.lock.unbalanced == 0);
    // A give without a take is counted, not acted on.
    piano_spmi_give(&h.lock, PianoSpmiToken{});
    CHECK(h.unmasks == 2);
}

static void testTakeoverAndCounts()
{
    Host h;
    setup(h, 0x54484552u, 10, 0x2000);         // "THER", bound 10 spins
    h.words.owner = 0x41424344u;              // held by a kext that never gives it back
    h.words.holder = 0x9999;
    const PianoSpmiToken t = piano_spmi_take(&h.lock);
    CHECK(t.kind == PianoSpmiTokenOuter);
    CHECK(h.lock.taken_over == 1 && h.words.taken_over == 1);
    CHECK(h.lock.contended == 1 && h.words.contended == 1 && h.words.last_holder == 0x41424344u);
    CHECK(h.spins >= 10 && !h.interrupts && h.words.owner == h.lock.tag);
    CHECK(h.lock.wait_total_us >= 10 && h.words.wait_total_us >= 10);
    piano_spmi_give(&h.lock, t);
    CHECK(h.words.owner == 0 && h.interrupts);

    // Losing the hold: someone stored another holder over ours; the give reports it and does not free their word.
    setup(h, 0x504f5745u, 0, 0x3000);         // "POWE"
    const PianoSpmiToken u = piano_spmi_take(&h.lock);
    __atomic_store_n(&h.words.holder, 0x7777ull, __ATOMIC_RELAXED);
    piano_spmi_give(&h.lock, u);
    CHECK(h.lock.lost == 1 && h.words.owner == h.lock.tag);
    h.words.owner = 0;
}

static void testNoLock()
{
    PianoSpmiLock *saved = piano_spmi_host_lock;
    piano_spmi_host_lock = nullptr;
    Host h;
    setup(h, 0, 0, 0);
    const PianoSpmiToken t = piano_spmi_take(&h.lock);   // invalid lock: nothing happens
    CHECK(t.kind == PianoSpmiTokenNone && h.masks == 0);
    piano_spmi_give(&h.lock, t);
    CHECK(h.unmasks == 0);
    piano_spmi_host_lock = saved;
}

// ------------------------------------------------------------------------------------------------- the channel primitives
struct Channel {
    uint32_t cmd = 0, status = 0, wdata0 = 0, wdata1 = 0, rdata0 = 0, rdata1 = 0;
    unsigned polls = 0, writes = 0;
    // Status behaviour: how many polls report not-done before done, and whether done carries an error or denied bit.
    int busy_polls = 0;
    bool never_done = false, error = false, denied = false;
};

static void channelCommand(Channel &ch, uint32_t value) { ch.cmd = value; ch.polls = 0; }
static uint32_t channelStatus(Channel &ch)
{
    ++ch.polls;
    if (ch.never_done) return 0;
    if (ch.busy_polls > 0) { --ch.busy_polls; return 0; }
    uint32_t st = pianospmi::kDone;
    if (ch.error) st |= pianospmi::kFailure;
    if (ch.denied) st |= pianospmi::kDenied;
    return st;
}
static uint32_t channelRead(Channel &ch, uint32_t off)
{
    switch (off) {
    case pianospmi::kCmd: return ch.cmd;
    case pianospmi::kStatus: return channelStatus(ch);
    case pianospmi::kWdata0: return ch.wdata0;
    case pianospmi::kWdata1: return ch.wdata1;
    case pianospmi::kRdata0: return ch.rdata0;
    case pianospmi::kRdata1: return ch.rdata1;
    }
    return 0;
}
static void channelWrite(Channel &ch, uint32_t off, uint32_t value)
{
    ++ch.writes;
    switch (off) {
    case pianospmi::kCmd: channelCommand(ch, value); break;
    case pianospmi::kWdata0: ch.wdata0 = value; break;
    case pianospmi::kWdata1: ch.wdata1 = value; break;
    }
}

static void testPrimitives()
{
    Host h;
    setup(h, 0x57574649u, 0, 0x4000);          // "WWFI"
    piano_spmi_host_lock = &h.lock;
    auto delay = [](unsigned) {};
    Channel ch;
    uint32_t st = 0;
    uint8_t v[8] = {};

    // readOnce: command word = op 1, reg << 4, bytes - 1; the data words packed little-endian.
    ch.rdata0 = 0x44332211u;
    ch.rdata1 = 0x88776655u;
    CHECK(pianospmi::readOnce([&](uint32_t o) { return channelRead(ch, o); },
                              [&](uint32_t o, uint32_t x) { channelWrite(ch, o, x); },
                              delay, 0x10, v, 8, &st) == pianospmi::Result::ok);
    CHECK(ch.cmd == (pianospmi::kOpExtReadL << 27 | 0x10u << 4 | 7u));
    CHECK(st == pianospmi::kDone);
    for (unsigned i = 0; i < 8; ++i)
        CHECK(v[i] == ((i < 4 ? (0x44332211u >> (8 * i)) : (0x88776655u >> (8 * (i - 4)))) & 0xffu));
    CHECK(h.words.owner == 0 && h.interrupts);  // the hold was released

    // A bad register range is refused before touching the channel.
    ch.writes = 0;
    CHECK(pianospmi::readOnce([&](uint32_t o) { return channelRead(ch, o); },
                              [&](uint32_t o, uint32_t x) { channelWrite(ch, o, x); },
                              delay, 0xfcu, v, 8) == pianospmi::Result::error);
    CHECK(ch.writes == 0);

    // read(): a failed attempt is retried outside the hold (500 us apart), up to four more times; the ok value is kept.
    ch = Channel{};
    ch.error = true;  // every attempt fails
    unsigned retried = 0, delays = 0;
    auto countDelay = [&](unsigned us) { if (us == pianospmi::kRetryGapUs) ++delays; };
    CHECK(pianospmi::read([&](uint32_t o) { return channelRead(ch, o); },
                          [&](uint32_t o, uint32_t x) { channelWrite(ch, o, x); },
                          countDelay, 0x20, v, 4, &st, pianospmi::lock(), &retried) == pianospmi::Result::error);
    CHECK(retried == pianospmi::kRetries && delays == pianospmi::kRetries);
    CHECK((st & pianospmi::kFailure) != 0);
    CHECK(h.lock.errors == 1 + pianospmi::kRetries && h.lock.retries == pianospmi::kRetries);
    // A denied read is final: no retry.
    ch = Channel{};
    ch.denied = true;
    retried = 99;
    CHECK(pianospmi::read([&](uint32_t o) { return channelRead(ch, o); },
                          [&](uint32_t o, uint32_t x) { channelWrite(ch, o, x); },
                          countDelay, 0x20, v, 4, &st, pianospmi::lock(), &retried) == pianospmi::Result::error);
    CHECK(retried == 0);

    // A timeout polls 1000 x 1 us inside the hold, then drains up to 5000 more before releasing it.
    ch = Channel{};
    ch.never_done = true;
    unsigned drains = 0;
    CHECK(pianospmi::readOnce([&](uint32_t o) { return channelRead(ch, o); },
                              [&](uint32_t o, uint32_t x) { channelWrite(ch, o, x); },
                              [&](unsigned) { ++drains; }, 0x30, v, 4) == pianospmi::Result::timeout);
    CHECK(ch.polls == pianospmi::kPollUs + pianospmi::kDrainUs);
    CHECK(drains == pianospmi::kPollUs + pianospmi::kDrainUs);
    CHECK(h.words.owner == 0 && h.interrupts);
    CHECK(h.lock.timeouts >= 1);

    // write(): the data goes to WDATA before the command, and the poll is the same.
    ch = Channel{};
    const uint8_t w[5] = {0xaa, 0xbb, 0xcc, 0xdd, 0xee};
    CHECK(pianospmi::write([&](uint32_t o) { return channelRead(ch, o); },
                           [&](uint32_t o, uint32_t x) { channelWrite(ch, o, x); },
                           delay, 0x40, w, 5) == pianospmi::Result::ok);
    CHECK(ch.wdata0 == 0xddccbbaa && ch.wdata1 == 0xee);
    CHECK(ch.cmd == (pianospmi::kOpExtWriteL << 27 | 0x40u << 4 | 4u));
    CHECK(ch.writes == 3);  // wdata0, wdata1, cmd (poll reads are not writes)

    // readStable: two reads that agree are the answer; disagreeing ones are counted as unstable.
    ch = Channel{};
    ch.rdata0 = 0x11;
    unsigned reads = 0;
    auto flip = [&](uint32_t o) { if (o == pianospmi::kRdata0) { ++reads; return (reads & 1u) ? 0x22u : 0x11u; } return channelRead(ch, o); };
    CHECK(pianospmi::readStable([&](uint32_t o) { return flip(o); },
                                [&](uint32_t o, uint32_t x) { channelWrite(ch, o, x); },
                                delay, 0x50, v, 4) == pianospmi::Result::error);
    CHECK(h.lock.unstable >= 1);
    piano_spmi_host_lock = nullptr;
}

int main()
{
    testProtocol();
    testTakeoverAndCounts();
    testNoLock();
    testPrimitives();
    if (failures) {
        std::printf("PianoSpmi host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("PianoSpmi host tests OK\n");
    return 0;
}
