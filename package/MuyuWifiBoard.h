/* SPDX-License-Identifier: BSD-2-Clause-Patent */
// The WCN7850 board constants of the Xiaomi Pad 7 Pro (muyu, SM8635), from
// 7promac boards/muyu/board.toml [wifi] (commit 6a70da6), in the shape its
// drivers/soc/wifi/board-header.py generates. SPMI SIDs/PPIDs are from the
// stock live-fdt regulator-ocp-notifier (board.toml comments).
//
// Not carried yet: the firmware metadata defines (amss20.bin, phy_ucode20.elf,
// bd_o81.elf, regdb, qdss config). Only the PianoWifi firmware ladder needs
// them; the shared rails helper (PianoWcnRails.h) uses the rail macros below.
// A generator script and a board.toml [wifi] section are future work.
#pragma once
#define MUYU_WIFI_WLAN_EN 35
#define MUYU_WIFI_SW_CTRL 80
#define MUYU_WIFI_PERST 33
#define MUYU_WIFI_CLKREQ 118
#define MUYU_WIFI_WAKE 81
#define MUYU_WIFI_BT_EN 156
#define MUYU_WIFI_RAIL_COUNT 9
#define MUYU_WIFI_VOTED_RAILS 7
// X(supply, regulator, cmd-db resource, sid, smps, ldo, order, min_mv, max_mv, mode)
// order 1..7 is the vote order; 0 is read-only (the PHY LDOs: vdda-phy is the UFS
// refgen's and USB's, vdda-pll the UFS and DSI PHYs' PLL). mode: 3 ret, 4 lpm, 6 auto, 7 hpm.
#define MUYU_WIFI_RAILS(X) \
    X("vddio", "pmxr2230_l7", "ldob7", 1, 0, 7, 1, 1800, 1800, 7) \
    X("vddio1p2", "pmxr2230_l5", "ldob5", 1, 0, 5, 2, 1200, 1200, 7) \
    X("vddaon", "pmr735a_s3", "smpe3", 4, 3, 0, 3, 940, 1004, 3) \
    X("vdddig", "pmxr2230_s3", "smpb3", 1, 3, 0, 4, 968, 1040, 3) \
    X("vddrfa1p8", "pmxr2230_s1", "smpb1", 1, 1, 0, 5, 1856, 1856, 3) \
    X("vddrfa1p2", "pmxr2230_s2", "smpb2", 1, 2, 0, 6, 1256, 1256, 3) \
    X("vddantshare", "pmr735a_l4", "ldoe4", 4, 0, 4, 7, 1800, 2000, 7) \
    X("vdda-phy", "pm_v8_l1", "ldod1", 2, 0, 1, 0, 880, 958, 7) \
    X("vdda-pll", "pmxr2230_l4", "ldob4", 1, 0, 4, 0, 1200, 1200, 7)
