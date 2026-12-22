// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the two small power models: the DSP startup coordination (package/PowerStartup.h)
// and the Data disk's sleep hold (package/PowerHold.h).
//   c++ -std=c++20 -Wall -Wextra -Werror -I. PowerModelsHostTests.cpp -o power_models_host && ./power_models_host
#include "PowerHold.h"
#include "PowerStartup.h"
#include <cstdio>
#include <cstring>

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

using muyupower::PowerStartup;

static void testStartup()
{
    // Whichever side arrives second completes the pair, exactly once.
    {
        PowerStartup s;
        CHECK(!s.registered());
        CHECK(!s.hostReady());
        CHECK(!s.registered());          // the host alone does not register the service
        CHECK(s.serviceReady());
        CHECK(s.registered());
        CHECK(!s.serviceReady());        // already signalled
        CHECK(!s.hostReady());
    }
    {
        PowerStartup s;
        CHECK(!s.serviceReady());        // service first: the pair is not complete
        CHECK(s.registered());
        CHECK(s.hostReady());
    }
    // hostCoordinated: a host at level 5 or 6 with USB below 2.
    CHECK(muyupower::PowerStartup::hostCoordinated(5, 0));
    CHECK(muyupower::PowerStartup::hostCoordinated(6, 1));
    CHECK(!muyupower::PowerStartup::hostCoordinated(4, 0));
    CHECK(!muyupower::PowerStartup::hostCoordinated(7, 0));
    CHECK(!muyupower::PowerStartup::hostCoordinated(5, 2));
    // startOnServiceReady: the pair first, else a host that is neither standalone nor coordinated.
    CHECK(muyupower::PowerStartup::startOnServiceReady(true, true, true));
    CHECK(muyupower::PowerStartup::startOnServiceReady(false, false, false));
    CHECK(!muyupower::PowerStartup::startOnServiceReady(true, false, false));
    CHECK(!muyupower::PowerStartup::startOnServiceReady(false, true, false));
    // needsWorker: any power level, or a standalone audio service.
    CHECK(muyupower::PowerStartup::needsWorker(false, 1, false));
    CHECK(muyupower::PowerStartup::needsWorker(true, 0, true));
    CHECK(!muyupower::PowerStartup::needsWorker(true, 0, false));
    CHECK(!muyupower::PowerStartup::needsWorker(false, 0, true));
}

struct Store {
    bool writable = true, syncResult = true;
    unsigned syncs = 0, vetoes = 0;
    char vetoWho[96] = {};
    bool sync()
    {
        ++syncs;
        return syncResult;
    }
    void veto(const char *who)
    {
        ++vetoes;
        std::strncpy(vetoWho, who, sizeof vetoWho - 1);
    }
};

static void testDataPowerHold()
{
    // A writable store syncs once, then holds; a second off() changes nothing.
    {
        Store store;
        DataPowerHold hold;
        CHECK(hold.off(store, true));
        CHECK(hold.held && hold.holds == 1 && hold.syncs == 1 && store.syncs == 1);
        CHECK(hold.off(store, true));
        CHECK(hold.holds == 1 && store.syncs == 1);
        CHECK(hold.on());
        CHECK(!hold.held && !hold.on());
    }
    // A read-only store has nothing on UFS to sync but is still held.
    {
        Store store;
        DataPowerHold hold;
        CHECK(hold.off(store, false));
        CHECK(hold.held && hold.holds == 1 && hold.syncs == 0 && store.syncs == 0);
    }
    // A failed sync vetoes the suspend and leaves the disk running, unheld.
    {
        Store store;
        store.syncResult = false;
        DataPowerHold hold;
        CHECK(!hold.off(store, true));
        CHECK(!hold.held && hold.holds == 0 && hold.vetoes == 1 && store.vetoes == 1);
        CHECK(store.vetoWho[0] != 0);
        // The next attempt (the disk kept running) can still hold.
        store.syncResult = true;
        CHECK(hold.off(store, true) && hold.held && store.syncs == 2);
    }
}

int main()
{
    testStartup();
    testDataPowerHold();
    if (failures) {
        std::printf("PowerModels host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("PowerModels host tests OK\n");
    return 0;
}
