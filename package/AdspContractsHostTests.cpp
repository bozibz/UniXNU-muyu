// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the ported ADSP/USB contracts (PianoAdspContract.h, PianoUsbcContract.h, PmicSnapshot.h): the constants and
// struct layouts the drivers share, and the one piece of pure logic, piano_usbc_observation_fresh. No IOKit, no hardware.
//   c++ -std=c++20 -Wall -Wextra -Werror -I. AdspContractsHostTests.cpp -o adsp_contracts_host && ./adsp_contracts_host
#include "PianoAdspContract.h"
#include "PianoUsbcContract.h"
#include "PmicSnapshot.h"
#include <cstdio>
#include <cstring>

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

static PianoUsbcObservation freshObservation()
{
    PianoUsbcObservation s{};
    s.version = PIANO_USBC_OBSERVATION_VERSION;
    s.owned = s.ready = s.valid = 1;
    s.connector = 1;
    s.status_bytes = 9;
    s.updated_ms = 100;
    s.expires_ms = 200;
    return s;
}

static void testUsbcFresh()
{
    PianoUsbcObservation s = freshObservation();
    CHECK(piano_usbc_observation_fresh(&s, 150));
    CHECK(piano_usbc_observation_fresh(&s, 100));   // bounds are inclusive
    CHECK(piano_usbc_observation_fresh(&s, 200));
    CHECK(!piano_usbc_observation_fresh(&s, 99));    // before it was updated
    CHECK(!piano_usbc_observation_fresh(&s, 201));   // expired
    // The upstream helper documents no null case: it dereferences its argument, so a caller must pass a real struct.
    s = freshObservation(); s.version = 0;            CHECK(!piano_usbc_observation_fresh(&s, 150));
    s = freshObservation(); s.owned = 0;              CHECK(!piano_usbc_observation_fresh(&s, 150));
    s = freshObservation(); s.ready = 0;              CHECK(!piano_usbc_observation_fresh(&s, 150));
    s = freshObservation(); s.valid = 0;              CHECK(!piano_usbc_observation_fresh(&s, 150));
    s = freshObservation(); s.connector = 0;          CHECK(!piano_usbc_observation_fresh(&s, 150));
    s = freshObservation(); s.status_bytes = 8;       CHECK(!piano_usbc_observation_fresh(&s, 150));
    s = freshObservation(); s.status_bytes = 17;      CHECK(!piano_usbc_observation_fresh(&s, 150));
    s = freshObservation(); s.status_bytes = 16;      CHECK(piano_usbc_observation_fresh(&s, 150));
}

static void testLayouts()
{
    static_assert(PIANO_ADSP_CHANNELS == 6, "six GLINK channels");
    static_assert(PIANO_ADSP_MAX_MESSAGE == 1056, "1024 data + 32 header");
    static_assert(PIANO_QRTR_FIRST_PORT == 16, "local ports start at 16");
    static_assert(PIANO_USBC_MAX_MESSAGE == 12 + 528 + 4, "a UCSI 2.x write request");
    static_assert(PIANO_USBC_OWNER_UCSI == 0x800b, "the USB-C connector owner");

    PianoAdspHealth health{};
    health.version = PIANO_ADSP_HEALTH_VERSION;
    std::strcpy(health.crash, "x");
    CHECK(sizeof health.crash == 80);
    CHECK(health.stage == 0 && health.dsp_up == 0 && health.fatal == 0);

    PianoQrtrServer server{};
    CHECK(server.up == 0 && server.node == 0 && server.port == 0 && server.instance == 0 && server.generation == 0);

    MuyuPmicClient pmic{};
    CHECK(pmic.client.state == nullptr && pmic.client.receive == nullptr && pmic.context == nullptr);
    CHECK(pmic.service == nullptr && pmic.deadline == nullptr && pmic.fatal == nullptr);
    CHECK(pmic.begin_stop == nullptr && pmic.pending == nullptr && pmic.end_stop == nullptr);

    muyuadsp::PmicGlinkSnapshot snap{};
    CHECK(!snap.channelUp && !snap.panEnabled && !snap.ucsiReady && snap.ucsiStatusBytes == 0);
    CHECK(snap.effectiveOrientation == 0 && snap.epoch == 0 && snap.txCount == 0);
}

int main()
{
    testUsbcFresh();
    testLayouts();
    if (failures) {
        std::printf("AdspContracts host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("AdspContracts host tests OK\n");
    return 0;
}
