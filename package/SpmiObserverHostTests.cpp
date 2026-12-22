// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the shared SPMI observer (package/SpmiObserver.h) against an arbiter model: the APID map/owner lookup, the
// multi-byte read and its packing, the retries (a denial is final), the timeout drain, readStable, and the invalid-APID guard.
//   c++ -std=c++20 -Wall -Wextra -Werror -I. SpmiObserverHostTests.cpp -o spmi_observer_host && ./spmi_observer_host
#include "SpmiObserver.h"
#include <cstdio>
#include <cstring>
#include <map>

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

using spmiobserver::Window;

struct Model {
    uint32_t version = 0x70000000u, count = 4;
    std::map<uint32_t, uint32_t> map;      // APID -> map word (PPID in 19:8)
    std::map<uint32_t, uint32_t> owners;   // APID -> owner EE
    struct Chan {
        uint32_t cmd = 0, data0 = 0, data1 = 0;
        int busy_polls = 0;
        bool never_done = false, error = false, denied = false;
        unsigned polls = 0, commands = 0;
    };
    std::map<uint32_t, Chan> chans;        // APID -> observer channel
    unsigned reads = 0, writes = 0;

    Chan &chan(uint32_t apid) { return chans[apid]; }
};

static uint32_t rd(void *ctx, Window w, uint32_t off)
{
    Model *m = static_cast<Model *>(ctx);
    ++m->reads;
    if (w == Window::core) {
        if (off == 0) return m->version;
        if (off == 4) return m->count;
        if (off >= spmiobserver::kSpmiApidMap) {
            const uint32_t apid = (off - spmiobserver::kSpmiApidMap) / 4;
            auto it = m->map.find(apid);
            return it == m->map.end() ? 0u : it->second;
        }
        return 0;
    }
    if (w == Window::cnfg) {
        auto it = m->owners.find(off / 4);
        return it == m->owners.end() ? 0u : it->second;
    }
    const uint32_t apid = off / spmiobserver::kObsvStride, reg = off % spmiobserver::kObsvStride;
    Model::Chan &ch = m->chan(apid);
    switch (reg) {
    case spmiobserver::kObsvCmd: return ch.cmd;
    case spmiobserver::kObsvStatus: {
        ++ch.polls;
        if (ch.never_done) return 0;
        if (ch.busy_polls > 0) { --ch.busy_polls; return 0; }
        uint32_t st = spmiobserver::kStatusDone;
        if (ch.error) st |= 1u << 1;
        if (ch.denied) st |= 1u << 2;
        return st;
    }
    case spmiobserver::kObsvData0: return ch.data0;
    case spmiobserver::kObsvData1: return ch.data1;
    }
    return 0;
}

static void wr(void *ctx, Window w, uint32_t off, uint32_t value)
{
    Model *m = static_cast<Model *>(ctx);
    ++m->writes;
    if (w != Window::obsv) return;
    const uint32_t apid = off / spmiobserver::kObsvStride, reg = off % spmiobserver::kObsvStride;
    Model::Chan &ch = m->chan(apid);
    if (reg == spmiobserver::kObsvCmd) { ch.cmd = value; ch.polls = 0; ++ch.commands; }
}

static void delayUs(void *, unsigned) {}

static spmiobserver::Io ioOf(Model &m) { return spmiobserver::Io{&m, rd, wr, delayUs}; }

static void testArbiter()
{
    Model m;
    spmiobserver::Io io = ioOf(m);
    CHECK(spmiobserver::spmiArbiter(io).v7);
    m.version = 0x60000000u;
    CHECK(!spmiobserver::spmiArbiter(io).v7);
    m.version = 0x70000000u;
    m.count = 1025;                       // more APIDs than the arbiter can have
    CHECK(!spmiobserver::spmiArbiter(io).v7);
    m.count = 0;
    CHECK(!spmiobserver::spmiArbiter(io).v7);
}

static void testFindApid()
{
    Model m;
    spmiobserver::Io io = ioOf(m);
    m.count = 8;                              // the APIDs used below are within the arbiter's map
    m.map[2] = 0x18du << 8; m.owners[2] = 1;   // the same PPID owned by another EE
    m.map[3] = 0x18du << 8; m.owners[3] = 0;   // EE 0 wins
    m.map[5] = 0x013u << 8; m.owners[5] = 0;
    const spmiobserver::Arbiter a = spmiobserver::spmiArbiter(io);
    const spmiobserver::Apid pon = spmiobserver::spmiFindApid(io, a, 0x013);
    CHECK(pon.apid == 5 && pon.owner == 0);
    const spmiobserver::Apid gpio = spmiobserver::spmiFindApid(io, a, 0x18d);
    CHECK(gpio.apid == 3 && gpio.owner == 0);
    CHECK(spmiobserver::spmiFindApid(io, a, 0x999).apid == -1);
}

static void testReadOnce()
{
    Model m;
    spmiobserver::Io io = ioOf(m);
    uint8_t v[8] = {};
    uint32_t st = 0;
    Model::Chan &ch = m.chan(3);
    ch.data0 = 0x44332211u;
    ch.data1 = 0x88776655u;
    CHECK(spmiobserver::spmiReadOnce(io, 3, 0x10, v, 8, &st) == spmiobserver::ReadResult::ok);
    CHECK(ch.cmd == (spmiobserver::kOpExtReadL << 27 | 0x10u << 4 | 7u));
    CHECK(st == spmiobserver::kStatusDone);
    for (unsigned i = 0; i < 8; ++i)
        CHECK(v[i] == ((i < 4 ? (0x44332211u >> (8 * i)) : (0x88776655u >> (8 * (i - 4)))) & 0xffu));
    // The APID's channel is at 0x20 * APID: another APID's data is never read.
    ch.data0 = 0x11111111u;
    CHECK(spmiobserver::spmiReadOnce(io, 4, 0x10, v, 4) == spmiobserver::ReadResult::ok && v[0] == 0u);
    // A busy channel is polled until done.
    m.chan(4).busy_polls = 5;
    CHECK(spmiobserver::spmiReadOnce(io, 4, 0x10, v, 4) == spmiobserver::ReadResult::ok);
    CHECK(m.chan(4).polls >= 5);
}

static void testRetriesAndTimeout()
{
    Model m;
    spmiobserver::Io io = ioOf(m);
    uint8_t v[4] = {};
    uint32_t st = 0;
    // A failing channel is retried four more times; every try is its own command.
    m.chan(3).error = true;
    CHECK(spmiobserver::spmiRead(io, 3, 0x20, v, 4, &st) == spmiobserver::ReadResult::error);
    CHECK(m.chan(3).commands == 1 + pianospmi::kRetries);
    // A denied read is final.
    m.chan(3) = Model::Chan{};
    m.chan(3).denied = true;
    CHECK(spmiobserver::spmiRead(io, 3, 0x20, v, 4, &st) == spmiobserver::ReadResult::error);
    CHECK(m.chan(3).commands == 1);
    // A channel that never finishes: the poll bound plus the drain, one command.
    m.chan(3) = Model::Chan{};
    m.chan(3).never_done = true;
    CHECK(spmiobserver::spmiReadOnce(io, 3, 0x20, v, 4) == spmiobserver::ReadResult::timeout);
    CHECK(m.chan(3).polls == pianospmi::kPollUs + pianospmi::kDrainUs);
}

static void testReadStable()
{
    Model m;
    spmiobserver::Io io = ioOf(m);
    uint8_t v[4] = {};
    // Two reads that agree are the answer.
    m.chan(3).data0 = 0x12345678u;
    CHECK(spmiobserver::spmiReadStable(io, 3, 0x30, v, 4) == spmiobserver::ReadResult::ok && v[0] == 0x78u);
    // Alternating values never agree: error after the tries. Each command flips the data register.
    auto flipWr = [](void *ctx, Window w, uint32_t off, uint32_t value) {
        wr(ctx, w, off, value);
        if (w == Window::obsv && off % spmiobserver::kObsvStride == spmiobserver::kObsvCmd) {
            Model::Chan &ch = static_cast<Model *>(ctx)->chan(off / spmiobserver::kObsvStride);
            ch.data0 = (ch.commands & 1u) ? 0xaaaaaaaau : 0x55555555u;
        }
    };
    spmiobserver::Io flipIo{&m, rd, flipWr, delayUs};
    CHECK(spmiobserver::spmiReadStable(flipIo, 3, 0x30, v, 4) == spmiobserver::ReadResult::error);
}

static void testInvalidApid()
{
    Model m;
    spmiobserver::Io io = ioOf(m);
    uint8_t v[4] = {};
    const unsigned before = m.reads + m.writes;
    CHECK(spmiobserver::spmiReadOnce(io, -1, 0x10, v, 4) == spmiobserver::ReadResult::error);
    CHECK(spmiobserver::spmiRead(io, 2000, 0x10, v, 4) == spmiobserver::ReadResult::error);
    CHECK(spmiobserver::spmiReadStable(io, -1, 0x10, v, 4) == spmiobserver::ReadResult::error);
    CHECK(m.reads + m.writes == before);   // no MMIO for an invalid APID
}

int main()
{
    testArbiter();
    testFindApid();
    testReadOnce();
    testRetriesAndTimeout();
    testReadStable();
    testInvalidApid();
    if (failures) {
        std::printf("SpmiObserver host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("SpmiObserver host tests OK\n");
    return 0;
}
