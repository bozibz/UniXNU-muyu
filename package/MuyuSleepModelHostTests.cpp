// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the offline sleep model (package/MuyuSleepModel.h): the policy gates (only the power
// key is simulated, SDAM writes stay refused while ownership is unknown), the acknowledgement set,
// the simulated-idle arm, the power-key self-wake hold, the one-attempt rule and every fallback path.
//   c++ -std=c++20 -Wall -Wextra -Werror -I. MuyuSleepModelHostTests.cpp -o muyu_sleep_host && ./muyu_sleep_host
#include "MuyuSleepModel.h"
#include <cstdio>

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

using namespace muyusleep;

static void arm(Model &m, uint64_t now = 0, uint64_t deadline = 100)
{
    CHECK(m.begin(power, now, deadline, true) == Phase::preparing);
    CHECK(m.armed() == 0 && m.acknowledgements() == 0);
}

static void acknowledge(Model &m, uint64_t &now)
{
    CHECK(m.step(Event::quiesceReady, now++) == Phase::preparing);
    CHECK(m.step(Event::rpmhAck, now++) == Phase::preparing);
    CHECK(m.step(Event::llccAck, now++) == Phase::preparing);
    CHECK(m.acknowledgements() == requiredAcks);
}

static void testPolicies()
{
    CHECK(allowed(power));
    CHECK(!allowed(0) && !allowed(lid) && !allowed(usb) && !allowed(power | lid));
    // sdamWritesAllowed is false upstream until the PMIC SDAM ownership is verified: every write is refused,
    // including outside the protected range (the range rule itself only runs once writes are allowed).
    CHECK(!mayWriteSdam(0, 1));
    CHECK(!mayWriteSdam(0x50, 8));
    CHECK(!mayWriteSdam(0, 0));
}

static void testHappyPathAndSelfWake()
{
    Model m;
    uint64_t now = 0;
    arm(m);
    acknowledge(m, now);
    CHECK(m.step(Event::ready, now++) == Phase::simulatedIdle);
    CHECK(m.armed() == power);
    CHECK(m.step(Event::tick, now++) == Phase::simulatedIdle);
    // A power-key wake too soon after entering is held (the press is still being debounced).
    CHECK(m.step(Event::wake, now++, power) == Phase::simulatedIdle);
    m.powerReleased();
    CHECK(m.step(Event::wake, now++, power) == Phase::resumed);
    // One attempt per model.
    CHECK(m.begin(power, now, now + 10, true) == Phase::fallback);
}

static void testReadyNeedsEveryAck()
{
    Model m;
    arm(m);
    CHECK(m.step(Event::quiesceReady, 1) == Phase::preparing);
    CHECK(m.step(Event::ready, 2) == Phase::fallback);        // RPMh and LLCC missing
    CHECK(m.acknowledgements() == 0);                         // finish() cleared the state
}

static void testFallbacks()
{
    { Model m; arm(m); CHECK(m.step(Event::driverVeto, 1) == Phase::fallback); }
    { Model m; arm(m); CHECK(m.step(Event::tick, 1, power) == Phase::fallback); }   // a source on a non-wake event
    { Model m; arm(m, 0, 20); CHECK(m.step(Event::tick, 20) == Phase::fallback); }  // the deadline
    { Model m; arm(m, 10, 100); CHECK(m.step(Event::tick, 9) == Phase::fallback); } // time went backwards
    {
        Model m;
        uint64_t now = 0;
        arm(m);
        acknowledge(m, now);
        CHECK(m.step(Event::ready, now++) == Phase::simulatedIdle);
        CHECK(m.step(Event::wake, now++, lid) == Phase::fallback);   // not the armed source
    }
    {
        Model m;
        uint64_t now = 0;
        arm(m);
        acknowledge(m, now);
        CHECK(m.step(Event::ready, now++) == Phase::simulatedIdle);
        CHECK(m.step(Event::lidOpened, now++) == Phase::fallback);    // lid reopening cancels
    }
    // A fallback or resumed phase ignores later events.
    {
        Model m;
        CHECK(m.begin(lid, 0, 100, true) == Phase::fallback);
        CHECK(m.step(Event::tick, 1) == Phase::fallback);
        CHECK(m.armed() == 0 && m.acknowledgements() == 0);
    }
    // A second begin while preparing is a fallback.
    { Model m; arm(m); CHECK(m.begin(power, 1, 100, true) == Phase::fallback); }
}

int main()
{
    testPolicies();
    testHappyPathAndSelfWake();
    testReadyNeedsEveryAck();
    testFallbacks();
    if (failures) {
        std::printf("MuyuSleepModel host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("MuyuSleepModel host tests OK\n");
    return 0;
}
