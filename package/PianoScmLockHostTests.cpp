// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the kernel-wide secure-call lock (package/PianoScmLock.h): take/give, nested holds of one
// kext, contention with a take-over past the bound, a lost hold, an unbalanced give, bad arguments, and
// two kexts (two locks, one word, two hold mutexes) in real threads that must never be in the section at
// the same time.
//   c++ -std=c++20 -Wall -Wextra -Werror -I. PianoScmLockHostTests.cpp -o scm_lock_host && ./scm_lock_host
#include "PianoScmLock.h"
#include <atomic>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

struct Host {
    volatile uint32_t *word = nullptr;
    PianoScmLock lock{};
    std::mutex mutex;                    // the kext's hold mutex
    unsigned sleeps = 0;
    std::vector<uint32_t> reports;
};

static void sleepMs(void *c, uint32_t) { ++static_cast<Host *>(c)->sleeps; std::this_thread::yield(); }
static void mutexLock(void *c) { static_cast<Host *>(c)->mutex.lock(); }
static void mutexUnlock(void *c) { static_cast<Host *>(c)->mutex.unlock(); }
static void report(void *c, uint32_t event, uint32_t, uint32_t) { static_cast<Host *>(c)->reports.push_back(event); }

static PianoScmLockOps OPS = {nullptr, sleepMs, mutexLock, mutexUnlock, report};

// Each host needs its own ops context, so keep one ops per host.
struct Client {
    Host host;
    PianoScmLockOps ops{};
    explicit Client(volatile uint32_t *word, uint32_t tag, uint32_t bound = 0)
    {
        ops = OPS;
        ops.context = &host;
        host.lock.ops = &ops;
        host.lock.word = word;
        host.lock.tag = tag;
        host.lock.bound_ms = bound;
    }
};

static void testBasics()
{
    volatile uint32_t word = 0;
    Client c(&word, 0x41383330u);        // "A830"
    CHECK(piano_scm_lock_take(&c.host.lock) == PianoScmLockOk);
    CHECK(word == c.host.lock.tag && c.host.lock.holds == 1 && c.host.lock.takes == 1);
    // A second take by the same kext only counts (its threads queue on the hold mutex, not here).
    CHECK(piano_scm_lock_take(&c.host.lock) == PianoScmLockOk);
    CHECK(c.host.lock.holds == 2 && word == c.host.lock.tag);
    piano_scm_lock_give(&c.host.lock);
    CHECK(c.host.lock.holds == 1 && word == c.host.lock.tag);
    piano_scm_lock_give(&c.host.lock);
    CHECK(c.host.lock.holds == 0 && word == 0);
    // An over-give is counted, not acted on.
    piano_scm_lock_give(&c.host.lock);
    CHECK(c.host.lock.unbalanced == 1 && word == 0);
}

static void testContentionAndTakeover()
{
    volatile uint32_t word = 0x99999999u;   // a kext that never gives it back
    Client c(&word, 0x504f5752u, 3);        // "POWR", bound 3 ms
    CHECK(piano_scm_lock_take(&c.host.lock) == PianoScmLockTakenOver);
    CHECK(word == c.host.lock.tag && c.host.lock.taken_over == 1);
    CHECK(c.host.lock.contended == 1 && c.host.sleeps >= 3 && c.host.lock.max_wait_ms >= 3);
    CHECK(!c.host.reports.empty() && c.host.reports.front() == PianoScmLockWaiting);
    piano_scm_lock_give(&c.host.lock);
    CHECK(word == 0);
}

static void testLostAndArguments()
{
    volatile uint32_t word = 0;
    Client c(&word, 0x56494445u);           // "VIDE"
    CHECK(piano_scm_lock_take(&c.host.lock) == PianoScmLockOk);
    word = 0x77777777u;                    // someone took it over while we held it
    piano_scm_lock_give(&c.host.lock);
    CHECK(c.host.lock.lost == 1 && word == 0x77777777u);
    word = 0;

    PianoScmLock bad{};
    CHECK(piano_scm_lock_take(&bad) == PianoScmLockArgument);
    bad = c.host.lock;
    bad.word = nullptr;
    CHECK(piano_scm_lock_take(&bad) == PianoScmLockArgument);
    bad = c.host.lock;
    bad.tag = 0;
    CHECK(piano_scm_lock_take(&bad) == PianoScmLockArgument);
    bad = c.host.lock;
    bad.ops = nullptr;
    CHECK(piano_scm_lock_take(&bad) == PianoScmLockArgument);
}

static void testThreads()
{
    volatile uint32_t word = 0;
    Client a(&word, 0x57494649u, 1000);     // "WIFI"
    Client b(&word, 0x42544831u, 1000);     // "BTH1"
    std::atomic<int> inside{0}, overlaps{0}, errors{0};
    auto loop = [&](Client *c) {
        for (unsigned i = 0; i < 2000; ++i) {
            if (piano_scm_lock_take(&c->host.lock) != PianoScmLockOk) {
                ++errors;
                continue;
            }
            if (inside.fetch_add(1) != 0) ++overlaps;
            std::this_thread::yield();
            inside.fetch_sub(1);
            piano_scm_lock_give(&c->host.lock);
        }
    };
    std::thread ta(loop, &a), tb(loop, &b);
    ta.join();
    tb.join();
    CHECK(errors == 0 && overlaps == 0);
    CHECK(word == 0 && a.host.lock.holds == 0 && b.host.lock.holds == 0);
}

int main()
{
    testBasics();
    testContentionAndTakeover();
    testLostAndArguments();
    testThreads();
    if (failures) {
        std::printf("PianoScmLock host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("PianoScmLock host tests OK\n");
    return 0;
}
