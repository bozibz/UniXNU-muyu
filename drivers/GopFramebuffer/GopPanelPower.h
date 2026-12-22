// SPDX-License-Identifier: BSD-2-Clause-Patent
// Ported from 7promac drivers/soc/display/NativeGopDisplay/GopPanelPower.h (commit 6a70da6).
// Pure state machines: no IOKit, no MMIO. Host-tested by drivers/GopFramebuffer/tests/GopPanelPowerHostTests.cpp.
#pragma once
#include <stdint.h>

namespace gopcompose {

// Tracks "piano-display-power" publication on the work loop. Early boot off
// states before the panel has ever been commanded on (or published on) are
// suppressed so consumers do not suspend or park before kAPIPowerState becomes 1.
struct DisplayPowerPublishState {
    bool published = false;
    bool publishedOn = false;
    bool seenOn = false;
    bool suppressedLogged = false;
    uint32_t suppressedSystem = 0;
    uint32_t suppressedAPI = 0;

    void noteOn() { seenOn = true; }

    bool allowPublish(bool on, uint32_t system, uint32_t api, bool *shouldLog = nullptr)
    {
        if (shouldLog)
            *shouldLog = false;
        if (on) {
            seenOn = true;
            return true;
        }
        if (seenOn || publishedOn)
            return true;
        if (!suppressedLogged || suppressedSystem != system || suppressedAPI != api) {
            suppressedLogged = true;
            suppressedSystem = system;
            suppressedAPI = api;
            if (shouldLog)
                *shouldLog = true;
        }
        return false;
    }

    // Returns true when clients should be notified of a property change.
    bool recordPublish(bool on)
    {
        if (on)
            seenOn = true;
        if (published && on == publishedOn)
            return false;
        published = true;
        publishedOn = on;
        return true;
    }

    bool isPublishedOff() const { return published && !publishedOn; }
};

// Used under the copy lock. A request can supersede the one in flight. Only the
// work loop publishes a completed wake, so a stale completion cannot light the panel.
struct PanelPower {
    bool wantedOn = true;
    bool pending = false;
    bool ready = true;
    bool wakeComplete = false;

    bool request(bool on)
    {
        if (on == wantedOn)
            return false;
        wantedOn = on;
        pending = true;
        wakeComplete = false;
        return true;
    }

    bool begin(bool &on)
    {
        if (!pending)
            return false;
        on = wantedOn;
        pending = false;
        ready = false;
        return true;
    }

    // Both a panel wake and a backlight-only wake release presentation.
    void finish(bool on)
    {
        ready = on;
        wakeComplete = ready && wantedOn && !pending;
    }

    bool canPresent() const { return wantedOn && !pending && ready; }
};

} // namespace gopcompose
