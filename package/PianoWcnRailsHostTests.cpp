// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the shared WCN rails helper (package/PianoWcnRails.h) over this board's rail table
// (package/MuyuWifiBoard.h) and a model of the PMIC and apps DRV-2:
//   - the reference count: the first get votes the seven rails in DT order, the second get only reads
//     them back, a put that is not the last changes nothing, the last put keeps the rails unless it
//     asks to release, and a release withdraws only the enables the helper added;
//   - the voltage/mode rules: no voltage command when the PMIC already reads at or above the DT
//     minimum, a mode below the minimum is raised;
//   - a rail that cannot be read refuses the vote, a refused VRM transaction withdraws the enables
//     it added, the lock bound and the bad arguments.
//   c++ -std=c++20 -Wall -Wextra -Werror -I. PianoWcnRailsHostTests.cpp -o wcn_rails_host && ./wcn_rails_host
#include "PianoWcnRails.h"
#include <cstdio>
#include <cstring>
#include <map>
#include <mutex>
#include <string>
#include <vector>

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

struct Reg {
    uint8_t status = 0x80, enable = 0, mode = 0;
    uint16_t mv = 0;
    bool readable = true;
};

struct Model {
    std::map<std::string, uint16_t> ppid;
    std::map<uint16_t, Reg> regs;
    std::vector<std::pair<std::string, std::vector<PianoWcnVrmCmd>>> log;
    int failAt = -1;             // the index of the VRM transaction that fails
    unsigned sleeps = 0;
    std::mutex mutex;
};

static int vrm(void *c, const char *resource, const PianoWcnVrmCmd *cmds, unsigned count)
{
    Model *m = static_cast<Model *>(c);
    m->log.emplace_back(resource, std::vector<PianoWcnVrmCmd>(cmds, cmds + count));
    if (m->failAt >= 0 && int(m->log.size() - 1) == m->failAt) return -1;
    Reg &r = m->regs[m->ppid[resource]];
    for (unsigned i = 0; i < count; ++i) {
        if (cmds[i].reg == PianoWcnVrmVoltage) r.mv = uint16_t(cmds[i].value);
        else if (cmds[i].reg == PianoWcnVrmEnable) r.enable = cmds[i].value ? 0x80 : 0;
        else if (cmds[i].reg == PianoWcnVrmMode) r.mode = uint8_t(cmds[i].value);
    }
    return 0;
}

static int pmic(void *c, uint16_t ppid, uint8_t *status, uint8_t *enable, uint8_t *mode, uint16_t *mv)
{
    Model *m = static_cast<Model *>(c);
    const auto it = m->regs.find(ppid);
    if (it == m->regs.end() || !it->second.readable) return -1;
    *status = it->second.status;
    *enable = it->second.enable;
    *mode = it->second.mode;
    *mv = it->second.mv;
    return 0;
}

static void sleepMs(void *c, uint32_t) { ++static_cast<Model *>(c)->sleeps; }
static void mutexLock(void *c) { static_cast<Model *>(c)->mutex.lock(); }
static void mutexUnlock(void *c) { static_cast<Model *>(c)->mutex.unlock(); }

static volatile uint32_t g_state, g_lock;

// The nine cmd-db resources in MUYU_WIFI_RAILS order and the PPIDs the stock live-fdt reports.
static const char *const kNames[] = {"ldob7", "ldob5", "smpe3", "smpb3", "smpb1", "smpb2", "ldoe4", "ldod1", "ldob4"};
static const uint16_t kIds[] = {0x1c7, 0x1c5, 0x4a1, 0x1a1, 0x19b, 0x19e, 0x4c4, 0x2c1, 0x1c4};

struct Fixture {
    Model m;
    PianoWcnRails r{};
    PianoWcnRailsOps ops{};

    explicit Fixture(uint32_t tag)
    {
        g_state = 0;
        g_lock = 0;
        for (unsigned i = 0; i < PIANO_WCN_RAIL_COUNT; ++i) {
            m.ppid[kNames[i]] = kIds[i];
            r.ppid[i] = kIds[i];
            m.regs[kIds[i]] = Reg{};      // present, disabled, mode/voltage 0
        }
        // The two PHY LDOs are on from boot and never voted; the seven PMU rails are off.
        m.regs[kIds[7]] = Reg{0x80, 0x80, 7, 880, true};
        m.regs[kIds[8]] = Reg{0x80, 0x80, 7, 1200, true};
        ops = PianoWcnRailsOps{&m, vrm, pmic, nullptr, sleepMs, mutexLock, mutexUnlock, nullptr};
        r.state = &g_state;
        r.lock = &g_lock;
        r.tag = tag;
        r.bound_ms = 5;
        r.ops = &ops;
    }
};

static void testVoteAndRefcount()
{
    Fixture f(0x57494649u);      // "WIFI"
    CHECK(piano_wcn_rails_get(&f.r, PIANO_WCN_WLAN) == PianoWcnOk);
    CHECK((g_state & (PIANO_WCN_UP | PIANO_WCN_WLAN)) == (PIANO_WCN_UP | PIANO_WCN_WLAN));
    CHECK(f.m.log.size() == PIANO_WCN_VOTED_RAILS);
    for (unsigned i = 0; i < PIANO_WCN_VOTED_RAILS; ++i) CHECK(f.m.log[i].first == kNames[i]);
    for (unsigned i = 0; i < PIANO_WCN_VOTED_RAILS; ++i) {
        CHECK(f.m.regs[kIds[i]].enable == 0x80);
        CHECK(f.m.regs[kIds[i]].mode == (i == 0 || i == 1 || i == 6 ? 7 : 3));   // hpm for vddio/vddio1p2/vddantshare
        CHECK(f.m.regs[kIds[i]].mv == (i == 0 ? 1800 : i == 1 ? 1200 : i == 2 ? 940 : i == 3 ? 968 : i == 4 ? 1856 : i == 5 ? 1256 : 1800));
    }
    CHECK(f.r.voted == PIANO_WCN_VOTED_RAILS && f.r.kept == 0);
    CHECK(g_lock == 0);

    // The second client: the rails read back up, so only a verify, no transaction.
    const size_t n = f.m.log.size();
    CHECK(piano_wcn_rails_get(&f.r, PIANO_WCN_BT) == PianoWcnOk);
    CHECK(f.m.log.size() == n && f.r.verifies == 1);
    CHECK((g_state & PIANO_WCN_BT) != 0);

    // A put that is not the last owner changes nothing on the rails.
    CHECK(piano_wcn_rails_put(&f.r, PIANO_WCN_WLAN) == PIANO_WCN_BT);
    CHECK(f.m.log.size() == n && (g_state & PIANO_WCN_UP) != 0);

    // The last put keeps the rails unless it asks to release.
    CHECK(piano_wcn_rails_put(&f.r, PIANO_WCN_BT) == 0);
    CHECK((g_state & PIANO_WCN_UP) != 0 && f.m.regs[kIds[0]].enable == 0x80);
}

static void testReleaseWithdrawsOnlyAdded()
{
    Fixture f(0x42544831u);      // "BTH1"
    // vddio is already enabled by the boot (another master): the helper adds nothing for it.
    f.m.regs[kIds[0]] = Reg{0x80, 0x80, 7, 1800, true};
    CHECK(piano_wcn_rails_get(&f.r, PIANO_WCN_WLAN) == PianoWcnOk);
    CHECK(f.m.log.size() == PIANO_WCN_VOTED_RAILS - 1);   // no transaction for vddio
    CHECK(f.r.voted == PIANO_WCN_VOTED_RAILS - 1);
    CHECK(piano_wcn_rails_put(&f.r, PIANO_WCN_WLAN | PIANO_WCN_RELEASE) == 0);
    CHECK((g_state & PIANO_WCN_UP) == 0);
    CHECK(f.m.regs[kIds[0]].enable == 0x80);              // not ours: stays
    for (unsigned i = 1; i < PIANO_WCN_VOTED_RAILS; ++i) CHECK(f.m.regs[kIds[i]].enable == 0);
    // The PHY LDOs were never voted.
    CHECK(f.m.regs[kIds[7]].enable == 0x80 && f.m.regs[kIds[8]].enable == 0x80);
    // Mode and voltage stay as voted.
    CHECK(f.m.regs[kIds[1]].mode == 7 && f.m.regs[kIds[1]].mv == 1200);
}

static void testVoltageAndModeRules()
{
    Fixture f(0x57494649u);
    // vddio reads above its DT minimum and at its mode: no command for it at all.
    f.m.regs[kIds[0]] = Reg{0x80, 0x80, 7, 1900, true};
    // vdddig is enabled but in a low mode: only the mode is raised.
    f.m.regs[kIds[3]] = Reg{0x80, 0x80, 0, 1000, true};
    CHECK(piano_wcn_rails_get(&f.r, PIANO_WCN_WLAN) == PianoWcnOk);
    bool sawVddio = false, sawDig = false;
    for (const auto &tx : f.m.log) {
        if (tx.first == kNames[0]) sawVddio = true;
        if (tx.first == kNames[3]) {
            sawDig = true;
            CHECK(tx.second.size() == 1 && tx.second[0].reg == PianoWcnVrmMode && tx.second[0].value == 3);
        }
    }
    CHECK(!sawVddio && sawDig);
    CHECK(f.m.regs[kIds[0]].mv == 1900);   // never lowered to the minimum
}

static void testFailures()
{
    // A rail that cannot be read refuses the vote before anything is written.
    {
        Fixture f(0x57494649u);
        f.m.regs[kIds[3]].readable = false;
        CHECK(piano_wcn_rails_get(&f.r, PIANO_WCN_WLAN) == PianoWcnRailRead);
        CHECK((g_state & PIANO_WCN_CLIENTS) == 0 && f.m.log.empty());
    }
    // A refused VRM transaction: no owner, and the enables this attempt added are withdrawn.
    {
        Fixture f(0x54484552u);      // "THER"
        f.m.failAt = 2;
        CHECK(piano_wcn_rails_get(&f.r, PIANO_WCN_WLAN) == PianoWcnRailVote);
        CHECK((g_state & (PIANO_WCN_CLIENTS | PIANO_WCN_UP)) == 0);
        CHECK(f.m.regs[kIds[0]].enable == 0 && f.m.regs[kIds[1]].enable == 0);
        CHECK(f.m.regs[kIds[0]].mode == 7);   // the mode stays
    }
    // The lock held past the bound: busy, nothing changed.
    {
        Fixture f(0x504f5745u);      // "POWE"
        g_lock = 0x12345678u;
        CHECK(piano_wcn_rails_get(&f.r, PIANO_WCN_WLAN) == PianoWcnBusy);
        CHECK(f.r.busy == 1 && g_state == 0);
        g_lock = 0;
    }
    // Bad arguments.
    {
        Fixture f(0x57494649u);
        PianoWcnRails bad{};
        CHECK(piano_wcn_rails_get(&bad, PIANO_WCN_WLAN) == PianoWcnArgument);
        CHECK(piano_wcn_rails_get(&f.r, 0) == PianoWcnArgument);
        CHECK(piano_wcn_rails_get(&f.r, 0x100) == PianoWcnArgument);
        CHECK(piano_wcn_rails_put(&f.r, 0) == 0);
    }
}

int main()
{
    testVoteAndRefcount();
    testReleaseWithdrawsOnlyAdded();
    testVoltageAndModeRules();
    testFailures();
    if (failures) {
        std::printf("PianoWcnRails host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("PianoWcnRails host tests OK\n");
    return 0;
}
