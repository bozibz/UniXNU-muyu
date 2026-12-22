// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the UFS sleep clock/GDSC sequence (drivers/ShengUfs/UfsSleepClocks.h) over a software
// GCC/TCSR model: the suspend order, the reverse wake order, the GDSC retain/collapse bits, the poll
// budgets, a collapse that never completes (rollback), and a branch that never wakes.
//   g++ -std=c++20 -Wall -Wextra -Werror -I.. -I.. UfsSleepClocksHostTests.cpp -o ufs_sleep_host
#include "UfsSleepClocks.h"
#include <cstdio>
#include <map>
#include <string>
#include <vector>

using namespace ufs_sleep_clocks;

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

struct Model {
    std::map<uint32_t, uint32_t> gcc, phy;
    uint32_t tcsr = 0;
    unsigned delays = 0;
    std::vector<uint32_t> gccWrites;
    bool gdscDownCompletes = true, gdscUpCompletes = true, branchWake = true;
    uint32_t lastGdscOff = ~0u;
    bool lastGdscWindow = false, lastGdscCollapse = false;
};

static uint32_t mapRead(std::map<uint32_t, uint32_t> &m, uint32_t off)
{
    const auto it = m.find(off);
    return it == m.end() ? 0u : it->second;
}

static uint32_t gccRead(void *c, uint32_t off) { return mapRead(static_cast<Model *>(c)->gcc, off); }
static uint32_t phyRead(void *c, uint32_t off) { return mapRead(static_cast<Model *>(c)->phy, off); }
static uint32_t tcsrRead(void *c) { return static_cast<Model *>(c)->tcsr; }
static void tcsrWrite(void *c, uint32_t v) { static_cast<Model *>(c)->tcsr = v; }

static void gccWrite(void *c, uint32_t off, uint32_t v)
{
    Model *m = static_cast<Model *>(c);
    m->gcc[off] = v;
    m->gccWrites.push_back(off);
    if (off == kPhyGdscPageOff) {
        m->lastGdscOff = off;
        m->lastGdscWindow = false;
        m->lastGdscCollapse = (v & kGdscSwCollapse) != 0;
        return;
    }
    // A branch: the hardware follows the enable bit (and wakes when the model lets it).
    m->gcc[off] &= ~(kCbcrNocFsmMask << kCbcrNocFsmShift);
    if (!(v & kCbcrEnable)) {
        m->gcc[off] |= kCbcrClkOff;
    } else if (!m->branchWake) {
        m->gcc[off] |= kCbcrClkOff;        // enabled but the clock never comes back
    } else {
        m->gcc[off] &= ~kCbcrClkOff;
        m->gcc[off] |= kFsmStatusOn << kCbcrNocFsmShift;
    }
}

static void phyWrite(void *c, uint32_t off, uint32_t v)
{
    Model *m = static_cast<Model *>(c);
    m->phy[off] = v;
    if (off == 0) {
        m->lastGdscOff = 0;
        m->lastGdscWindow = true;
        m->lastGdscCollapse = (v & kGdscSwCollapse) != 0;
    }
}

static void delayUs(void *c, uint32_t)
{
    Model *m = static_cast<Model *>(c);
    ++m->delays;
    if (m->lastGdscOff == ~0u) return;
    std::map<uint32_t, uint32_t> &reg = m->lastGdscWindow ? m->phy : m->gcc;
    if (m->lastGdscCollapse && m->gdscDownCompletes) reg[m->lastGdscOff + kGdscCfgOffset] = kGdscPwrDownDone;
    if (!m->lastGdscCollapse && m->gdscUpCompletes) reg[m->lastGdscOff + kGdscCfgOffset] = kGdscPwrUpDone;
}

static void init(Model &m)
{
    for (unsigned i = 0; i < kBranchCount; ++i) m.gcc[kBranches[i].pageOff] = kCbcrEnable | kCbcrHwCtl;
    m.gcc[kPhyGdscPageOff] = kGdscPwrOn;
    m.gcc[kPhyGdscPageOff + kGdscCfgOffset] = kGdscPwrUpDone;
    m.phy[0] = kGdscPwrOn;
    m.phy[kGdscCfgOffset] = kGdscPwrUpDone;
    m.tcsr = kCbcrEnable;
}

static Io ioOf(Model &m)
{
    return Io{&m, true, true, true, gccRead, gccWrite, phyRead, phyWrite, tcsrRead, tcsrWrite, delayUs};
}

// The first/last write to a branch CBCR (the GDSC offset 4 and the TCSR are not branches).
static uint32_t firstBranch(const std::vector<uint32_t> &writes)
{
    for (uint32_t off : writes)
        for (unsigned i = 0; i < kBranchCount; ++i)
            if (off == kBranches[i].pageOff) return off;
    return ~0u;
}
static uint32_t lastBranch(const std::vector<uint32_t> &writes)
{
    uint32_t last = ~0u;
    for (uint32_t off : writes)
        for (unsigned i = 0; i < kBranchCount; ++i)
            if (off == kBranches[i].pageOff) last = off;
    return last;
}

static void testRoundTrip()
{
    Model m;
    init(m);
    Io io = ioOf(m);
    State st;
    const char *why = nullptr;
    CHECK(gate(io, st, true, &why));
    CHECK(why == nullptr);
    CHECK(st.active && st.gatedMask == (1u << kBranchCount) - 1u);
    CHECK(st.tcsrGated && st.memPhyCollapsed && st.phyGdscCollapsed);
    // Suspend order: tx_symbol_0 first (the DT's order), every branch enable cleared.
    CHECK(firstBranch(m.gccWrites) == kBranches[0].pageOff);
    for (unsigned i = 0; i < kBranchCount; ++i) CHECK(!(m.gcc[kBranches[i].pageOff] & kCbcrEnable));
    // The GDSCs were collapsed with retain-ff set, and the TCSR reference gate cleared.
    CHECK((m.gcc[kPhyGdscPageOff] & (kGdscRetainFf | kGdscSwCollapse)) == (kGdscRetainFf | kGdscSwCollapse));
    CHECK((m.phy[0] & (kGdscRetainFf | kGdscSwCollapse)) == (kGdscRetainFf | kGdscSwCollapse));
    CHECK(!(m.tcsr & kCbcrEnable));

    // Wake: reverse order, phy_aux (last in the table) first, tx_symbol_0 last; the GDSCs power up.
    m.gccWrites.clear();
    CHECK(ungate(io, st, &why));
    CHECK(!st.active && st.gatedMask == 0 && !st.tcsrGated && !st.memPhyCollapsed && !st.phyGdscCollapsed);
    CHECK(firstBranch(m.gccWrites) == kBranches[kBranchCount - 1].pageOff);
    CHECK(lastBranch(m.gccWrites) == kBranches[0].pageOff);
    CHECK(!(m.gcc[kPhyGdscPageOff] & kGdscSwCollapse) && !(m.phy[0] & kGdscSwCollapse));
    CHECK(m.tcsr & kCbcrEnable);
    // Nothing to do again.
    CHECK(ungate(io, st, &why));
}

static void testGateWithoutCollapse()
{
    Model m;
    init(m);
    Io io = ioOf(m);
    State st;
    CHECK(gate(io, st, false, nullptr));
    CHECK(st.gatedMask == (1u << kBranchCount) - 1u);
    CHECK(!st.memPhyCollapsed && !st.phyGdscCollapsed && !st.tcsrGated);
    CHECK(m.gcc[kPhyGdscPageOff] == kGdscPwrOn);
    CHECK(m.phy[0] == kGdscPwrOn);
    CHECK(m.tcsr & kCbcrEnable);
    const char *why = nullptr;
    CHECK(ungate(io, st, &why));
}

static void testCollapseNeverCompletes()
{
    Model m;
    init(m);
    m.gdscDownCompletes = false;          // the mem PHY GDSC never reports power-down done
    Io io = ioOf(m);
    State st;
    const char *why = nullptr;
    CHECK(!gate(io, st, true, &why));
    CHECK(why != nullptr);
    CHECK(st.failedName != nullptr && std::string(st.failedName) == "gcc_ufs_mem_phy_gdsc");
    // Rollback powered everything back up: no branch left gated, GDSCs up.
    CHECK(st.gatedMask == 0);
    CHECK((m.phy[0] & kGdscSwCollapse) == 0);
    CHECK(!(m.gcc[kPhyGdscPageOff] & kGdscSwCollapse));
    for (unsigned i = 0; i < kBranchCount; ++i) CHECK(m.gcc[kBranches[i].pageOff] & kCbcrEnable);
}

static void testBranchNeverWakes()
{
    Model m;
    init(m);
    m.gdscDownCompletes = true;
    Io io = ioOf(m);
    State st;
    CHECK(gate(io, st, true, nullptr));
    m.branchWake = false;                 // the branch stays clock-off with the FSM not on
    m.gcc[kBranches[kBranchCount - 1].pageOff] &= ~kCbcrHwCtl;   // HW_CTL would skip the halt poll
    const char *why = nullptr;
    CHECK(!ungate(io, st, &why));
    CHECK(why != nullptr);
    CHECK(st.failedName != nullptr && std::string(st.failedName) == "phy_aux");   // the first one woken
}

static void testBranchSetBudgets()
{
    Model m;
    init(m);
    Io io = ioOf(m);
    // A branch that never reports ready: the voted enable path polls the 200 us budget, then fails.
    m.gcc[kBranches[5].pageOff] = kCbcrEnable;   // voted branch, HW_CTL clear
    m.branchWake = false;
    uint32_t last = 0;
    const unsigned before = m.delays;
    CHECK(!branchSet(io, kBranches[5], true, &last));
    CHECK(m.delays - before >= kBranchPollUs);
    // With HW_CTL set the same branch is not polled.
    m.gcc[kBranches[5].pageOff] = kCbcrEnable | kCbcrHwCtl;
    const unsigned before2 = m.delays;
    CHECK(branchSet(io, kBranches[5], true, &last));
    CHECK(m.delays - before2 == 0);
}

static void testNoGcc()
{
    Model m;
    init(m);
    Io io = ioOf(m);
    io.hasGcc = false;
    State st;
    CHECK(gate(io, st, true, nullptr));
    CHECK(m.gccWrites.empty());
    CHECK(ungate(io, st, nullptr));
}

int main()
{
    testRoundTrip();
    testGateWithoutCollapse();
    testCollapseNeverCompletes();
    testBranchNeverWakes();
    testBranchSetBudgets();
    testNoGcc();
    if (failures) {
        std::printf("UfsSleepClocks host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("UfsSleepClocks host tests OK\n");
    return 0;
}
