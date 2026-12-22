// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the display power publication and panel power state machines (drivers/GopFramebuffer/GopPanelPower.h):
//   - early boot off states are suppressed (and logged once per distinct state) until the panel was seen on;
//   - a publish is recorded only when something changed, and isPublishedOff follows it;
//   - a panel request supersedes the one in flight, a stale completion cannot light the panel, and presentation needs
//     wantedOn, no pending request and ready.
//   c++ -std=c++20 -Wall -Wextra -Werror -I.. GopPanelPowerHostTests.cpp -o gop_panel_host && ./gop_panel_host
#include "GopPanelPower.h"
#include <cstdio>

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

using gopcompose::DisplayPowerPublishState;
using gopcompose::PanelPower;

static void testPublishState()
{
    DisplayPowerPublishState s;
    bool log = false;
    // Before the panel was ever on, an off publish is suppressed; the first one is logged.
    CHECK(!s.allowPublish(false, 0, 0, &log) && log);
    // The same early state is not logged again...
    log = true;
    CHECK(!s.allowPublish(false, 0, 0, &log) && !log);
    // ...but a different one is.
    CHECK(!s.allowPublish(false, 0, 1, &log) && log);
    // Once the panel was seen on, off is allowed.
    s.noteOn();
    CHECK(s.allowPublish(false, 0, 1));
    // An on publish is always allowed and marks seenOn.
    DisplayPowerPublishState t;
    CHECK(t.allowPublish(true, 0, 1) && t.seenOn);
    // After an on publish was recorded, off is allowed even without seenOn.
    DisplayPowerPublishState u;
    CHECK(u.recordPublish(true));
    CHECK(u.allowPublish(false, 0, 0));
}

static void testRecordPublish()
{
    DisplayPowerPublishState s;
    CHECK(s.recordPublish(false));            // first publish
    CHECK(!s.recordPublish(false));           // unchanged: no notification
    CHECK(s.isPublishedOff());
    CHECK(s.recordPublish(true));
    CHECK(!s.isPublishedOff());
    CHECK(!s.recordPublish(true));
    CHECK(s.recordPublish(false));
    CHECK(s.isPublishedOff());
}

static void testPanelPower()
{
    PanelPower p;
    // Already on at boot: nothing to do.
    CHECK(!p.request(true));
    CHECK(p.canPresent());
    // Off: a request starts a transition; begin hands out the wanted state.
    CHECK(p.request(false) && p.pending && !p.wakeComplete);
    bool on = true;
    CHECK(p.begin(on) && !on && !p.pending && !p.ready);
    CHECK(!p.canPresent());
    CHECK(!p.begin(on));                     // nothing pending
    p.finish(false);
    CHECK(!p.ready && !p.wakeComplete && !p.canPresent());
    // A wake finishes with a complete wake only when nothing newer is pending.
    CHECK(p.request(true));
    CHECK(p.begin(on) && on);
    p.finish(true);
    CHECK(p.ready && p.wakeComplete && p.canPresent());
    // A request that supersedes the one in flight: the completion of the old one must not light the panel.
    CHECK(p.request(false));
    CHECK(p.begin(on) && !on);
    CHECK(p.request(true));                  // superseded: wanted on again
    p.finish(false);                         // the stale completion
    CHECK(!p.ready && !p.wakeComplete && !p.canPresent());
    CHECK(p.begin(on) && on);
    p.finish(true);
    CHECK(p.canPresent() && p.wakeComplete);
}

int main()
{
    testPublishState();
    testRecordPublish();
    testPanelPower();
    if (failures) {
        std::printf("GopPanelPower host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("GopPanelPower host tests OK\n");
    return 0;
}
