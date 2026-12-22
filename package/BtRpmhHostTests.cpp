// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the Bluetooth DRV-2 VRM sender (package/BtRpmh.h) against a software RSC model:
//   - the TCS choice is 2, 1 then 0, skipping a busy TCS and one marked stuck;
//   - the command words (msgid, address = resource + register, data), WAIT/ENABLE, IRQ enable bit, the
//     control sync sequence and the trigger are written in order, and after completion the TCS is
//     reclaimed (ENABLE, WAIT, IRQ status and CONTROL back to 0) and the IRQ mask restored;
//   - a TCS that never completes ends in -60, is marked stuck and is never used again;
//   - arguments are refused (-22) and no idle TCS is -16.
//   c++ -std=c++20 -Wall -Wextra -Werror -I. BtRpmhHostTests.cpp -o bt_rpmh_host && ./bt_rpmh_host
#include "BtRpmh.h"
#include <cstdio>
#include <map>

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

using sm8750bt::Rsc;
using sm8750bt::RscIo;
using sm8750bt::VrmResult;

struct RscModel {
    uint32_t irqEnable = 0, irqStatus = 0;
    std::map<uint32_t, uint32_t> regs;      // TCS and command registers by offset from the TCS block
    std::map<unsigned, bool> busy;          // slot -> busy (status reads 0)
    bool complete = true;
    unsigned delays = 0;
    bool pending = false;
    unsigned pendingSlot = 0;
    uint32_t pendingMask = 0;

    RscModel()
    {
        const pianokeyboard::RscLayout l = pianokeyboard::rscLayout(3u << 16);
        for (unsigned s = 0; s < 3; ++s) regs[s * l.tcsStride + l.status] = 1;   // every TCS starts idle
    }

    uint32_t get(uint32_t off) const
    {
        const auto it = regs.find(off);
        return it == regs.end() ? 0u : it->second;
    }
    void set(uint32_t off, uint32_t v) { regs[off] = v; }
};

static uint32_t rd(void *c, uint32_t off)
{
    RscModel *m = static_cast<RscModel *>(c);
    if (off == 0) return m->irqEnable;
    if (off == 4) return m->irqStatus;
    if (off == 8) return 0;
    const pianokeyboard::RscLayout l = pianokeyboard::rscLayout(3u << 16);
    if (off % l.tcsStride == l.status && m->busy.count(off / l.tcsStride)) return 0;   // held by another user
    return m->get(off);
}

static void wr(void *c, uint32_t off, uint32_t v)
{
    RscModel *m = static_cast<RscModel *>(c);
    if (off == 0) { m->irqEnable = v; return; }
    if (off == 8) { m->irqStatus &= ~v; return; }
    m->set(off, v);
    const pianokeyboard::RscLayout l = pianokeyboard::rscLayout(3u << 16);
    if (off % l.tcsStride == l.control && (v & sm8750bt::kAmcTrigger) && (v & sm8750bt::kAmcEnable)) {
        m->pending = true;
        m->pendingSlot = off / l.tcsStride;
        m->pendingMask = m->get(m->pendingSlot * l.tcsStride + l.cmdEnable);
        m->set(m->pendingSlot * l.tcsStride + l.status, 0);
    }
}

static void delayUs(void *c, unsigned)
{
    RscModel *m = static_cast<RscModel *>(c);
    ++m->delays;
    if (!m->pending || !m->complete) return;
    const pianokeyboard::RscLayout l = pianokeyboard::rscLayout(3u << 16);
    const uint32_t at = m->pendingSlot * l.tcsStride;
    m->irqStatus |= 1u << m->pendingSlot;
    for (unsigned c2 = 0; c2 < 3; ++c2)
        if (m->pendingMask & (1u << c2)) m->set(at + l.cmdStride * c2 + l.cmdData + 4, sm8750bt::kCmdCompleted);
    m->set(at + l.status, 1);
    m->pending = false;
}

static RscIo ioOf(RscModel &m) { return RscIo{&m, rd, wr, nullptr, delayUs}; }

static void testSuccess()
{
    RscModel m;
    Rsc rsc;
    rsc.layout = pianokeyboard::rscLayout(3u << 16);
    RscIo io = ioOf(m);
    const PianoWcnVrmCmd cmds[2] = {{PianoWcnVrmVoltage, 1800}, {PianoWcnVrmEnable, 1}};
    VrmResult res;
    CHECK(sm8750bt::vrmSend(rsc, io, 0x30010, cmds, 2, res) == 0);
    CHECK(res.tcs == 2 && res.done);                    // the order is 2, 1, 0
    const pianokeyboard::RscLayout l = rsc.layout;
    const uint32_t at = l.tcsStride * 2;
    CHECK(m.get(at + l.cmdMsgid) == sm8750bt::kMsgidWriteResp);
    CHECK(m.get(at + l.cmdAddr) == 0x30010 + PianoWcnVrmVoltage);
    CHECK(m.get(at + l.cmdData) == 1800);
    CHECK(m.get(at + l.cmdStride + l.cmdAddr) == 0x30010 + PianoWcnVrmEnable);
    CHECK(m.get(at + l.cmdStride + l.cmdData) == 1);
    // Reclaimed: ENABLE, WAIT and CONTROL back to 0, the IRQ status bit cleared, the mask as it was.
    CHECK(m.get(at + l.cmdEnable) == 0 && m.get(at + l.waitForCmpl) == 0);
    CHECK(m.get(at + l.control) == 0);
    CHECK((m.irqStatus & (1u << 2)) == 0);
    CHECK(m.irqEnable == 0);
    CHECK(res.status[0] == sm8750bt::kCmdCompleted && res.status[1] == sm8750bt::kCmdCompleted);
}

static void testTcsChoice()
{
    RscModel m;
    Rsc rsc;
    rsc.layout = pianokeyboard::rscLayout(3u << 16);
    RscIo io = ioOf(m);
    const PianoWcnVrmCmd cmd = {PianoWcnVrmEnable, 1};
    VrmResult res;
    m.busy[2] = true;
    CHECK(sm8750bt::vrmSend(rsc, io, 0x30010, &cmd, 1, res) == 0 && res.tcs == 1);
    m.busy[1] = true;
    CHECK(sm8750bt::vrmSend(rsc, io, 0x30010, &cmd, 1, res) == 0 && res.tcs == 0);
    m.busy[0] = true;
    CHECK(sm8750bt::vrmSend(rsc, io, 0x30010, &cmd, 1, res) == -16 && res.tcs == -1);
}

static void testStuckTcs()
{
    RscModel m;
    Rsc rsc;
    rsc.layout = pianokeyboard::rscLayout(3u << 16);
    RscIo io = ioOf(m);
    const PianoWcnVrmCmd cmd = {PianoWcnVrmEnable, 1};
    VrmResult res;
    m.complete = false;                                // TCS 2 never finishes
    CHECK(sm8750bt::vrmSend(rsc, io, 0x30010, &cmd, 1, res) == -60);
    CHECK(res.tcs == 2 && !res.done && res.waited >= 100);
    CHECK(rsc.stuck[2]);
    m.complete = true;
    CHECK(sm8750bt::vrmSend(rsc, io, 0x30010, &cmd, 1, res) == 0 && res.tcs == 1);   // 2 is never used again
}

static void testArguments()
{
    RscModel m;
    Rsc rsc;
    rsc.layout = pianokeyboard::rscLayout(3u << 16);
    RscIo io = ioOf(m);
    const PianoWcnVrmCmd cmds[4] = {{0, 1}, {0, 1}, {0, 1}, {0, 1}};
    VrmResult res;
    CHECK(sm8750bt::vrmSend(rsc, io, 0x30010, cmds, 4, res) == -22);
    CHECK(sm8750bt::vrmSend(rsc, io, 0, cmds, 1, res) == -22);
    CHECK(sm8750bt::vrmSend(rsc, io, 0x30010, nullptr, 1, res) == -22);
    RscIo noRd = io;
    noRd.rd = nullptr;
    CHECK(sm8750bt::vrmSend(rsc, noRd, 0x30010, cmds, 1, res) == -22);
    RscIo noWait = io;
    noWait.delayUs = nullptr;
    noWait.sleepMs = nullptr;
    CHECK(sm8750bt::vrmSend(rsc, noWait, 0x30010, cmds, 1, res) == -22);
}

int main()
{
    testSuccess();
    testTcsChoice();
    testStuckTcs();
    testArguments();
    if (failures) {
        std::printf("BtRpmh host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("BtRpmh host tests OK\n");
    return 0;
}
