# Power-domain port audit - 7promac to UniXNU-muyu

Date: 2026-12-22. Status: audit and port plan, no 7promac driver code has
been ported yet (the one code change made so far is the UFS GCC offset fix,
commit `eaf24f6`).

## Scope and sources

- **Ours**: `bozibz/UniXNU-muyu`, branch `muyu-gpu`, iPadOS 27.0.1
  (24A446), 16 KiB pages, XNU-prelink native kexts, schema-2 `board.toml`,
  four-layer patch series (`arch` + `soc` + `os` + `device`).
- **7promac**: `dawalishi821/UniXNU-muyu` zipball at
  `6a70da63d2472089b295f06ee4ed9e65f0633ca6`, macOS 27.3 /
  XNU 12377.121.6, 4 KiB pages, UEFI + DarwinBoot, `tools/build` +
  `tools/k27` kext descriptors + `tools/build-support/drivers.py`,
  158-patch series. Also the attached `boot_8.img` (kernel extracted to
  `E:\muyu-work\tmp\boot8-kernel.bin`, prelink has 25 non-Apple
  `com.unixnu.driver.*` kexts, exactly those `drivers.py` compiles).
- Same hardware target: Xiaomi Pad 7 Pro `muyu`, SM8635 "cliffs",
  Adreno 735.

7promac's own status: most drivers are `code-written` / `host-verified`,
`ram-verified: 0`, `installed-verified: 0`, and `sleep-disabled = 1` is the
default in `boards/muyu/board.toml`. Its power/sleep design is evidence and
a reference, not a proven block. Our own working boot (gm171
`coherent-noautoreset` image, desktop, 301 s uptime, NativeAdreno recovery 0,
`owned cached coherent=1`, no panic) proves the GX rail works on this unit;
the old README/STATUS GX-rail blocker is stale. The gm171 working args
include `sheng-gpu-owned-coherent=1` and deliberately omit `platform-sleep`.

## 0. Executive summary

1. **Shared power infrastructure is already substantial.** `QcomRpmh.c/h`,
   `QcomSmp2p.c/h`, `QcomSmem.h`, `QcomQmp.h`, `ShengGmu.c/h`,
   `ShengGmuCommandDb.c/h`, `ShengGmuVotes.c/h` and most
   `NativeAdreno*.{cpp,h}` are identical to 7promac's copies. The GPU GX
   power path on our side is device-proven. This is not a from-scratch
   power stack.
2. **Our UFS GCC offsets were physically wrong and are now fixed**
   (`eaf24f6`, `drivers/ShengUfs/GccUfs.h`). See section 1.
3. **The biggest structural blocker is Apps RSC DRV-2 ownership.** Our
   `MuyuRpmhRscVoteGx` and `QcomDwc3`/`qcom_rpmh_active_request` both drive
   apps DRV-2 (0x17a20000) with no shared lock/handoff. 7promac serializes
   every DRV-2 transaction (ARC and BCM) behind one `sm8750_rpmh_drv2_owner`
   word plus kernel transport patches. Adding multi-driver votes without
   that owner would corrupt TCS state.
4. **PianoA830 is missing from the 7promac zipball.** The shared owner/state
   words (`piano_mm_votes_owner`, `piano_mm_votes[32]`, `piano_spmi_words`,
   `piano_wcn_rails_state`, `piano_wcn_pmu_owner`, `sm8750_apps_smmu_owner`,
   `sm8750_gcc_vote_owner`, `sm8750_scm_owner`) are currently defined only in
   `drivers/common/smmu/Sm8750SmmuLock.cpp`, while their contracts are
   consumed across many kexts. In our tree they must be re-hosted in one
   existing kext (or a new owner kext) before any of those helpers compile
   and link.
5. **LLCC is the largest unresolved policy/address conflict.** Ours is a
   2-slice helper (`Sm7675Llcc.h`, GPU9 + GPUHTW11) with GPU 3096 KiB / HTW
   512 KiB; 7promac's `MuyuGpuLlcc.h` is a 4-slice SM8635 driver (CPUSS1,
   GPU9, HTW11, ISLAND1 SCID12) with GPU 3200 KiB / HTW 256 KiB and a v50
   activate handshake. Worse, kernel patches 0061/0064 read ISLAND1 at
   broadcast `0x26800000 + 0x41000 + 12*64` = `0x26841300/0x26841308`
   (64-byte SCID stride), while `MuyuGpuLlcc.h` uses broadcast
   `0x25800000`, window `0x22000`, ATTR0 `0x21000 + 8*12` = `0x25821060`,
   ATTR1 `0x25821064`, ATTR2 `0x25821130` (8-byte stride). These cannot
   both be right on the same silicon; verify on cliffs with a read-only
   probe before touching SCID12 or porting the kernel ISLAND1 reservation.
   Our `muyu_gpu_llcc_host.cpp` requires that GPU init never activates
   ISLAND1.
6. **Our schema-2 `board.toml` has none of the power tables.** 7promac's
   `boards/muyu/board.toml` carries `[storage.ufs]`, `[spmi]`, `[thermal]`,
   `[wifi]`, `[power]`, `[audio.capture]`, `[video]`, `[usb.host]`,
   `[input]`, `[sleep]`; its drivers generate board headers at build time
   (`drivers/soc/wifi/board-header.py`, `drivers/board/muyu/input/board-header.py`,
   `drivers/board/muyu/backlight/board-header.py`, ...). Ported drivers need
   equivalent schema-2 tables or in-repo headers.
7. **Most of the sleep machinery is not portable yet.** 7promac sleep depends
   on kernel patches we do not carry (unified SM8750 RPMh transport, fresh
   IRQ ordering, BCM withdraw on sleep, mmcx sleep vote, LLCC ISLAND1 early
   reserve, cpuidle, s2idle, `piano-sleep-cancel`). We have our own
   `zzzzzzzzz-muyu-platform-sleep.patch` + `package/UkeSleep.cpp` and it is
   off in the working boot args. Port power bring-up first with sleep
   disabled (matching 7promac's own default), keep sleep out of scope until
   the kernel prerequisites are ported and tested.

## 1. Build and kernel model differences

| Item | Ours | 7promac |
| --- | --- | --- |
| OS / XNU | iPadOS 27.0.1 24A446 | macOS 27.3, XNU 12377.121.6 |
| Page size | 16 KiB | 4 KiB |
| Kernel extensions | XNU prelink native kexts (`[kernel.prelink]`, `scripts/muyu-prelink.py`) | `tools/k27` descriptors, `drivers.py` -> `/build/native-kexts`, linked into KC |
| Patch series | 4 layers, 108 patches: `arch` 64, `soc` 2, `os` 4, `device` 38 | 158 patches, incl. 0061/0062/0064 + many `local/arm64-*` |
| Board schema | schema 2, 767 lines: `[board] [components] [root] [userdata] [adt.*] [kernel] [gpu] [kernel.prelink] [firmware] [payload] [bootimg] [device_tree]` | schema 2 with full `[storage.ufs] [spmi] [thermal] [wifi] [power] [audio.capture] [video] [usb.host] [input] [sleep] [display.*]` |
| Boot | `fastboot boot` gm171 image (slot a), root on `userdata` partition | UEFI + DarwinBoot, `tools/build` |
| Sleep default | working args omit `platform-sleep` | `sleep-disabled = 1` by default |

Consequences for porting:

- 7promac's `board.toml` keys are consumed by Python header generators; copying
  a driver without its generator output and schema-2 table breaks the build.
- `PianoPowerContract.h` (170 lines) has three layers:
  - `pianopower::join()` is plain IOKit PM (`PMinit`, `PMRegisterDevice`,
    `registerPowerDriver`, `changePowerStateTo(kOn)`), so it works on our
    kernel unchanged; `setPowerState(kOff/kOn)` is the standard driver hook.
  - `llccIslandReady()` and `cancelSystemSleep()` go through
    `callPlatformFunction` (`piano-llcc-island-ready` on a `PianoA830`
    service; `piano-sleep-cancel` on `IOPMrootDomain`) and degrade
    gracefully: `false` / `kIOReturnNotReady` when the service or kernel
    support is absent (0064). `displayScanout()` reads properties only.
  - `piano_cpuidle_latency_hold/release`, `piano_sleep_enabled`,
    `piano_s2idle_last_reason` are direct `extern "C"` kernel symbols from
    0061/0062 (`osfmk/arm64/piano_pm.c`), resolved at KC link time. A kext
    calling them needs a kernel carrying 0061/0062 or a repo-local weak
    stub. Only `NativeUfs` calls `piano_cpuidle_latency_hold/release`.
- 7promac's 4 KiB-page MMIO assumptions are not the issue (drivers map pages
  individually); the issue is descriptor/compile flags and prelink linking.

### 1.1 UFS GCC offset fix (done, `eaf24f6`)

`drivers/ShengUfs/GccUfs.h` defined the UFS GCC blocks in physical style
(`0x177000` / `0x19e000`) while `NativeUfs.cpp` `inspect()` adds
`GCC_BASE (0x100000)`. Confirmed against:

- live DT on target: `gdsc@177004` -> `0x100000 + 0x77004`,
  `gdsc@19e000` -> `0x100000 + 0x9e000`;
- 7promac `drivers/soc/ufs/Muyu.h` comment (same two DT nodes);
- 7promac `boards/muyu/board.toml`: `gcc_ufs_block = 0x77000`,
  `gcc_ufs_mem_phy_block = 0x9e000`.

All `GCC_UFS_*` constants are now GCC-relative: `0x77004`, `0x77018`,
`0x77024`, `0x77028`, `0x7702c`, `0x77068`, `0x77074`, `0x770b0`, `0x770cc`,
`0x770e4`, with mem PHY at `0x9e000`. `drivers/ShengUfs/NativeUfs.cpp`
(uncommitted Data-geometry change) must stay out of audit/doc commits. All
later clock/GDSC code for UFS (`UfsSleepClocks.h` style) must use the same
GCC-relative convention (`GCC_BASE + 0x77000`, `GCC_BASE + 0x9e000`).

## 2. Cross-cutting power infrastructure

### 2.1 Apps RSC DRV-2 ownership and locking

- Hardware: apps RSC `0x17a00000`; DRV-2 TCS window `0x17a20000`, TCS offset
  `0xd00`. `PIANO_RPMH_STATS 0x0c3f0000`.
- 7promac contract (`PianoMmVotes.h`, `PianoSpmi.h`, `MuyuAdspGlink.cpp`,
  `MuyuThermal.cpp`, `Sm8750SmmuLock.cpp`):
  - one global `sm8750_rpmh_drv2_owner` lock word protects every APPS DRV-2
    transaction; callees must already hold it, never recurse, never program a
    TCS directly;
  - `piano_rpmh_write_batch(state, cmds, count)` kernel helper owns the lock
    and submits one transaction through an idle ACTIVE TCS, waiting for TCS
    completion (`1 ms x 100` in `VideoRpmh.h`); BCM writes are complete
    transactions with commit bit 30 / valid bit 29.
  - `piano_rpmh_adsp_handover()` (called from `MuyuAdspGlink.cpp` after DSP
    boot: "handover: DSP owns its rails") transfers rail ownership to ADSP
    firmware.
  - `sm8750_rpmh_drv2_owner` is also read by `MuyuThermal.cpp` (read-only
    snapshot) and required by `PianoWcnRails.h` / `BtRpmh.h` / `VideoRpmh.h`
    / `MuyuAdspGlink.cpp`.
- Ours:
  - `package/MuyuRpmhRsc.c/h`: DRV-2 transport plus the GX vote.
    `MuyuRpmhRscBatch` sends 1..16 commands (ARC selectors or BCM words) as
    one ACTIVE TCS transfer, waits for every command, then cleans the TCS up;
    `MuyuRpmhRscVoteGx` is now a two-command wrapper (`gfx.lvl` then
    `mxc.lvl`) and its register sequence is unchanged (host tests pin the
    exact write trace). The transport is generic enough for `PianoMmVotes`
    (mxc/mmcx/MM1) and WCN rail batches; what is still missing is the shared
    owner/serialisation described below.
  - `package/QcomDwc3/*` contains `qcom_rpmh_active_request` (another direct
    DRV-2 path used during USB bring-up).
  - No shared lock, no unified transport, no kernel `piano_rpmh_write_batch`
    (our kernel series does not contain `arm64-add-unified-SM8750-RPMh-transport-sleep-cache-and-TCS-*.patch`).
- Decision: before porting any second DRV-2 user (WCN rails, MMCX votes,
  video, ADSP proxy votes, USB), introduce one DRV-2 owner/serialization
  layer. Options:
  1. Port the kernel unified RPMh transport patches + `piano_rpmh_write_batch`
     (larger kernel surface, needed for sleep later anyway); or
  2. A user-space (kext-side) `drv2_owner` word + single transaction helper
     that both `MuyuRpmhRscVoteGx` and `QcomDwc3` call, with the existing
     GX vote as the first client (smaller step, sufficient for bring-up
     without sleep).
  Whichever is chosen first, `MuyuGpuPowerProbe.cpp` / `GpuPowerBoard` and
  `QcomDwc3` must be converted to it rather than keeping parallel TCS
  writers.

### 2.2 Shared owner/state words (PianoA830 gap)

Defined only in `drivers/common/smmu/Sm8750SmmuLock.cpp` in the 7promac
zipball (the `PianoA830` kext that owns them is absent):

| Word | Used by |
| --- | --- |
| `piano_mm_votes_owner`, `piano_mm_votes[32]` | `PianoMmVotes.h` (Video/GPU/DISPLAY/CAMERA clients), `PianoVideo`, `VideoRpmh.h` |
| `piano_spmi_words` | `PianoSpmi.h` via `PianoInput`, `Sm8750Bluetooth`, `PianoUsbHost` (`spmi/SpmiObserver.h`), `PianoWifi`, `MuyuBootFlagSdam.h` |
| `piano_wcn_rails_state`, `piano_wcn_pmu_owner` | `PianoWcnRails.h` via `PianoWifi`, `Sm8750Bluetooth` |
| `sm8750_apps_smmu_owner` | `Sm8750SmmuLock.h` (Apps SMMU lock helpers; stream 0x60, base 0x15000000) |
| `sm8750_gcc_vote_owner` | Bluetooth GCC vote, display AHB vote (`DpuAhbVote.h`), other GCC branch votes |
| `sm8750_scm_owner` | SCM calls in ADSP/video firmware paths |

Our tree has `package/AppsSmmuLock.h`, `package/ShengGpuSmmu.c/h`, and
`MuyuRpmhRsc.*`, but no equivalents of these shared words and no
`PianoWcnRails.h` yet. When porting, hold each shared word in exactly one
kext and reference it via extern (or one header), never define it in two
prelinked kexts (duplicate symbols in the prelink/kextlink path).
`PianoSpmi.h` and `PianoMmVotes.h` are now ported in `package/` (host-tested,
words not hosted yet), and `PianoScmLock.h` too (ported; host-tested by
`scripts/check-scm-lock-host.py`: nesting, take-over, lost/unbalanced, two
kexts in threads never inside together).

### 2.3 SPMI bus lock / PMIC access

- 7promac `PianoSpmi.h`: bus-wide lock/take-over protocol on the SPMI
  arbiter (`0x0c400000` core, `0x0c42d000` config, `0x0c440000` observer,
  `0x0c500000` channels per `board.toml`), plus the observer channel read
  protocol (`SpmiObserver.h`) and owner-channel writes. PMIC SID 7, PON PPID
  0x013, GPIO PPID 0x18d; BT_EN owner APID is checked to belong to EE0; the
  observer channel serves one reader at a time (PianoUsbHost reads it, and
  when `piano-power` is set MuyuPower reads the Type-C block on its own
  schedule).
- Ours has `package/GeniI2c.c/h` (I2C) and `MuyuA735Hwcg.*`, no SPMI
  arbiter/observer driver. `PianoInput`, `PianoWifi`, `Sm8750Bluetooth`,
  `PianoUsbHost`, `MuyuPower` (via `PmicChannel`/`PmicSnapshot`) all need
  this bus layer first. Port it as a single self-contained helper (pure
  MMIO/protocol core + host tests), then wire consumers.
  - Done: `package/PianoSpmi.h` (lock + channel primitives, logic unchanged
    from 7promac) and `package/PianoSpmiHostTests.cpp` (take/give, nesting,
    the interrupt state per level, bound take-over, lost hold, command word,
    byte packing, retry outside the hold, drain after timeout, denied final,
    readStable), run by `scripts/check-spmi-host.py`.
  - Done: `package/SpmiObserver.h`, one shared copy of the observer read path
    (windows, arbiter version/count, APID map/owner lookup, 1..8-byte reads,
    retry, readStable) ported from the wifi copy that is a superset of the
    input one, with `package/SpmiObserverHostTests.cpp` (arbiter model) run
    by `scripts/check-spmi-observer-host.py`.
  - Still open: `PianoSpmiWords piano_spmi_words` has no definition in any
    kext yet (the first consumer must host it), and no SPMI register has been
    touched on device. The upstream multi-kext concurrency host test needs
    the per-kext accessor consumers plus the thermal/torch models.

### 2.4 LLCC and ISLAND1

Ours (`package/UkeGpuSystemCache.h`, `kits/Sm8550Platform/Sm7675Llcc.h`):

- DTB says `cache-controller@25000000`, `qcom,cliffs-llcc` +
  `qcom,llcc-v50`, regions `0x25000000/0x800000` and `0x25800000/0x200000`.
- 2-slice helper only: GPU9 + GPUHTW11; caller supplies IDs/KiB/fixed.
- Policy in use: GPU9 = **3096 KiB fixed=0**, GPUHTW11 = **512 KiB fixed=1**
  (`UkeGpuSystemCache.h`; "do not use SM7675's cliffs7 policy 3200/256").
- `configure()`: per-bank reads of ATTR0/1/2 (expected `0x3fff` for attr2),
  blank/match/conflict checks, writes via broadcast region, readback, route
  writes (`Route0 0x3c01*4`, `Route1 0x3c02*4`), 100 polls, no SCID12/SCID1,
  no v50 activate handshake.
- `muyu_gpu_llcc_host.cpp` asserts GPU init never activates ISLAND1.

7promac (`drivers/soc/gpu/package/MuyuGpuLlcc.h`, 262 lines):

- 4 slices: CPUSS SCID1 3200 KiB active (wrScid/wrCache), GPU SCID9
  3200 KiB active (wrScid/wrCache), GPUHTW SCID11 256 KiB fixed active,
  ISLAND1 SCID12 3328 KiB fixed, `activate=false`, resWays `0x1fff`,
  bonusWays 0 ("ISLAND1 attrs"). Device DBGC log comment: status0
  `0x404004e9`, banks=4.
- Windows: bank0 common `0x25034000`; broadcast `0x25800000`, size `0x22000`;
  ATTR0 `0x21000 + 8*scid`, ATTR1 `0x21004 + 8*scid`, ATTR2 `0x21100 + 4*scid`,
  DIS_CAP `0x21f00`, WR_SCID_EN `0x21f20`, WR_SCID_CACHE_EN `0x21f2c`.
- v50 activate handshake: write `1` to +8 (clear status), write `3` to +0,
  write `2` to +0; poll status for Active && !Idle (2000 x 10 us), clear,
  verify Active && !Idle (and idle wait 2000 x 10 us).
- GBIF SCACHE: regs `0x3c01` = `0x2500`, `0x3c02` = `0x1294a529` (all six
  5-bit slots -> SCID 9). Note our comments say CU32 offsets in GPU window
  (`0x3c01*4` dword vs byte); verify against our `MuyuGpuLlcc`-equivalent
  probe before writing.
- 7promac `MuyuGpuLlcc.h` vs our policy conflict: **3096/512 vs 3200/256**
  (cliffs7 vs cliffs). Our `kits/Sm8550Platform/README.md` notes SM8550/
  SM8635 are 3200/256 per 7promac, while `UkeGpuSystemCache.h` chose
  3096/512. The working GPU boot uses 3096/512 (and does not activate
  ISLAND1). Do not change until device telemetry or a reviewed decision.
- Device evidence from the working gm171 boot
  (`E:\muyu-uke-gpu-gm171-20261219\logs\gm171\msgbuf.txt` lines 552-554):
  `UKE GPU LLCC: mode=2 result=0 step=5 banks=4 init=3 activate=3 polls=2
  failed=0/0 got=0 expected=0`, `gpu9 active=0>f attr=0/0/0 htw11 active=0>f
  attr=0/0/0`, `gbif0=0>2500 gbif1=0>1294a529`.
  - Confirms 4 LLCC banks and that our working boot activates exactly GPU9
    and GPUHTW11 (never ISLAND1).
  - Our GBIF SCACHE values (`0x2500`, `0x1294a529`) are byte-for-byte
    7promac's `MuyuGpuLlcc.h` constants, so the two trees agree on that
    register convention.
  - The source snapshot of that image
    (`E:\muyu-uke-gpu-gm171-20261219\source\muyu-gpu-4741be21.tar.gz`,
    extracted to `E:\muyu-work\tmp\gm171-src`) pins
    `UkeLlccPolicy{{9,3096,0},{11,512,1}}` and broadcast `0x25800000`
    (identical to the repo): the desktop boot ran 3096/512, not 3200/256.
    3200/256 is therefore unproven here, not disproven - do not switch
    without a reason.
  - The later LLCC report in the same snapshot's `docs/GPU-SCANOUT-20261216.md`
    (108 s) shows `gpu9 active=f>f attr=0/32000010/3fff htw11 active=f>f
    attr=0/4000018/3fff`: ATTR2 reads back `0x3fff` on device for both slices
    (our helper's expected policy value), with ATTR1 `0x32000010` /
    `0x04000018` recorded.
  - The kernel 0061/0064 constants (`0x26800000` broadcast, 64-byte ATTR
    stride, bank0 `0x24800000`) are SM8750-shaped and sit outside this SoC's
    DT windows (`0x25000000/0x800000` + `0x25800000/0x200000`); they must be
    adapted to cliffs before any ISLAND1 reservation work, not copied.
  - Still not visible in any log: the slice KiB policy on silicon (only the
    driver's choice), the ATTR address/stride that the hardware actually
    decodes beyond the driver's own reads, and ISLAND1 status.
- Kernel 0061/0064 ISLAND1 addresses conflict with `MuyuGpuLlcc.h`:
  - kernel `PIANO_LLCC_BROADCAST 0x26800000`, `PIANO_LLCC_TRP_ATTR 0x41000`,
    `ISLAND1=12`, 64-byte stride -> ATTR0 `0x26841300`, ATTR1
    `0x26841308`; bank0 `0x24800000`, COMMON_STATUS0 offset `0x6400c`,
    HW_INFO `0x64000`, broadcast AND `0x26c00000`, cap 7936 KiB, res
    `0x7fffffff`.
  - driver broadcast `0x25800000`, window `0x22000`, 8-byte stride ->
    ATTR0 `0x25821060`, ATTR1 `0x25821064`, ATTR2 `0x25821130`.
  - Earlier note in the handoff ("0x25800000+0x22000 = 0x26021300") was
    arithmetic noise; the real conflict is base + offset + stride. Verify
    with a read-only probe on cliffs (and check our live DTB's llcc nodes)
    before porting either the kernel reservation patch or the 4-slice
    driver.

### 2.5 RPMh ARC/BCM vote inventory

- Ours (`ShengGmuVotes.h`, `MuyuRpmhRsc.*`):
  - `ShengGmuVotes`: gfx, mx, cx, gmxc ARC aux inputs plus BCM `sh0`, `mc0`,
    `acv` (with aux data), `cn0_address`, `enable_acd`, `enable_ifpc` ->
    `ShengGmuBuildStartup` (Adreno HFI startup config). Built from cmd-db
    `0x50000..0x50070` style parsing; used by GpuPowerProbe.
  - `MuyuRpmhRsc`: cmd-db version check, `gfx.lvl`/`mxc.lvl` ARC parse +
    `PRNT_CHLD_CONFIG`/`GENPD_FLAG` two-command vote on DRV-2.
- 7promac:
  - `PianoMmVotes.h`: generic ref-counted helper for 3 resources
    `mxc.lvl`, `mmcx.lvl`, MM1 multimedia NoC BCM; 4 clients VIDEO=0,
    CAMERA=1, DISPLAY=2 (reserved), GPU=3 (reserved); `words[32]` layout
    need 0..11, floor 12..14, sent 16..18, valid 20, updates 21,
    transactions 22, last error 23, last tag 24; lock CAS 5 s bound; BCM
    commit word bit 30 commit / bit 29 valid / x 27:14 / y 13:0,
    ON `0x60000001`, OFF `0x40000000`; failed transaction rolls back needs
    and leaves `sent[]` as last successful state; sends one transaction
    through idle ACTIVE TCS on DRV-2 while callee holds `drv2_owner`.
  - `PianoWcnRails.h`: 7 voted PMU rails via RPMh VRM (cmd-db addresses,
    apps DRV-2 under `drv2_owner`, one transaction per rail, settle 5 ms,
    read-back verify), plus 2 read-only PHY LDOs.
  - `VideoRpmh.h`: MXC svs, MMCX max(low_svs, display floor 0x140), MM1
    on/off, TCS completion 1 ms x 100, DRV-2 lock.
  - `MuyuAdspGlink.cpp`: cmd-db `lcx.lvl`/`lmx.lvl` proxy votes, then
    `piano_rpmh_adsp_handover()`.
  - `MuyuThermal.cpp`: reads cmd-db `cx.lvl`, `mx.lvl`, `mxc.lvl`,
    `mmcx.lvl` and BCM aux range; boot-arg-gated `muyu-rpmh-unproxy`.
- Missing on our side for a full multi-driver power tree: generic mm-vote
  helper (mxc/mmcx/MM1), WCN rail vote helper, unified DRV-2 transaction
  path, handover hook, CX/MX/DDR SH0/MC0/ACV/CN0 beyond what Gmu startup
  needs, and the kernel patch to withdraw non-keepalive BCMs on sleep.

### 2.6 GpuPowerBoard PLL0 difference (review only)

Our `package/GpuPowerBoard.h` uses `0x1e, 0xbaaa` (tested working on this
unit); 7promac uses `0x1a, 0x9000`. Do not change without evidence; same for
the `MuyuGpuLlcc` slice policy above. Record as review items for any future
"align with 7promac" patch.

### 2.7 Board schema / generated headers

Our `board.toml` has `gcc_base = "0x100000"` and `[gpu]` tables, but no
power tables. 7promac's generated headers and their generators:

- `drivers/soc/wifi/board-header.py` -> `MuyuWifiBoard.h` (also used by
  `Sm8750Bluetooth` and audio build);
- `drivers/board/muyu/input/board-header.py` -> `MuyuInputBoard.h`;
- `drivers/board/muyu/backlight/board-header.py` -> `MuyuBacklightBoard.h`;
- `drivers/soc/display/...` `dpu_board.py` -> DPU board header;
- `drivers/soc/video/PianoVideo`: firmware pins generated in build
  (`vpu30_2v.mbn`, size 2,331,336, SHA-256 `900bd7ff...`);
- `drivers/soc/usb/host/board-header.py` -> `MuyuUsbHostBoard.h`.

Porting a driver therefore means: add the schema-2 `board.toml` section (or
a repo-local generator with host tests), keep the proprietary firmware out of
git, and ensure build-arm-driver/prelink picks up the generated include path.

### 2.8 Kernel patch prerequisites (absent from our series)

From 7promac's 158-patch series, none of these exist in our 4-layer series
(our device layer is 38 `muyu-*` patches + `zzzzzzzzz-muyu-platform-sleep.patch`):

- `sm8750/k27/0061-k27-piano-cpuidle-N-the-idle-loop-s-WFI-becomes-a-PS...`
- `sm8750/k27/0062-k27-piano-sleep-1-macOS-s-system-sleep-as-suspend-to...`
- `sm8750/k27/0064-k27-piano-llcc-island-live-1-and-piano-sleep-cancel-1.patch`
  (`piano-sleep-cancel`, `piano-llcc-island-live`)
- `local/arm64-add-unified-SM8750-RPMh-transport-sleep-cache-and-TCS-*.patch`
- `local/arm64-wait-for-fresh-IRQ-and-order-cleanup-in-RPMh-active-TC*.patch`
- `local/arm64-withdraw-non-keepalive-BCMs-on-sleep-and-dump-RPMh-TCS.patch`
- `local/arm64-preserve-mmcx-sleep-vote-and-log-ddr-stats.patch`
- `local/arm64-observe-s2idle-sleep-blockers-and-reserve-LLCC-ISLAND1.patch`
- `local/arm64-align-LLCC-ISLAND1-views-with-llcc-qcom.patch`
- `local/arm64-drain-IPCC-doorbell-in-s2idle-without-waking-and-count.patch`
- `local/arm64-harden-s2idle-pon-kbd-wake-and-lid-reopen-cancel.patch`
- `local/arm64-export-serialized-PMIC-SDAM-read-write-helpers.patch` and the
  RTC/SDAM/elapsed-time patches
- `local/muyu-sm8635-rpmh-drv2-pa.patch`, `local/muyu-sm8635-cpuidle-psci-powerdown.patch`
- `local/muyu-wave18..20-cpuidle-*`

Any path that needs `cancelSystemSleep`, real s2idle/sleep entry, BCM
withdraw, ISLAND1 reservation before ADSP, or MMCX sleep votes is blocked on
porting these patches (or an equivalent) into our `patches/xnu-27` and
`soc`/`arch` layers. Port bring-up with sleep disabled first, exactly as
7promac defaults to.

## 3. Per-kext audit matrix

Legend: RPMh = ARC/BCM votes; GDSC/clk = power domains and GCC/other branch
clocks/resets; PMIC = SPMI/PMIC regulators; Sleep = setPowerState/PM/
cancelSystemSleep; Kernel = kernel patch prerequisites beyond io.

| # | Kext (7promac) | Power-relevant role | Resources / mechanisms | Sleep behavior | Our equivalent | Status / risks |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | ARMPlatformStandIn | Stand-ins + `Sm8750SmmuLock.cpp` shared words | defines owner/state words; USB cable keys, SEP/KeyStore stand-ins | none directly | none (iPadOS native) | must re-host shared words if porting helpers |
| 2 | MuyuAdspCore | ADSP GLINK/QRTR, DSP boot, PMIC endpoint | ADSP SMEM/SMP2P/QMP/GLINK, IPCC, AOSS QMP, cmd-db `lcx.lvl`/`lmx.lvl` proxy votes, `piano_rpmh_adsp_handover()`; owns GLINK and PMIC endpoint; calls `piano_rpmh_write_batch` | no own sleep (contract: only MuyuPower starts/stops DSP) | `kits/Sm8550Platform/remoteproc` (`Sm7675RemoteProc*`, `QcomGlink/Qmp/Smem/Smp2p/Rpmh/Qrtr`); `QcomRpmh/Smp2p/Smem.h/Qmp.h` identical; Smem.c/Glink/Qmp differ; lacks `Sm8750Scm`, `Ucsi*`, `PmicChannel/Snapshot`, `AudioChannel` | phase 1 depends on DRV-2 owner/transport; shared contract headers needed |
| 3 | MuyuAudioBackend | Audio backend/Reach/SoundWire/WCD9395 | DSP services, GPR, PCM DMA, capture hardware | `AudioPower.h` hooks called by MuyuAudioOutput; no own PM driver | none | depends on ADSP + audio power; large codebase; no hardware proof upstream |
| 4 | MuyuAudioOutput | Audio output devices | `pianopower` join, `setPowerState`, `PianoAudioDevice`, AudioPower hooks | power request/ready/device sleep via `piano_audio_power_request()` | none | depends on MuyuAdspCore/PianoPower |
| 5 | MuyuBacklight | Backlight (I2C lamps, `piano-backlight` arg) | setPowerState/registerPowerDriver; reads `piano-display-power`; policy blank integration | sleep/wake lamp state | `package/AppleARMBacklight.cpp`, `UkeBacklightState.h`, `sheng-backlight=1` (working) | keep ours for now; port only if 7promac policies needed |
| 6 | MuyuGpu | GPU accelerator + LLCC probe | GX/GPUCC, `GpuPowerBoard`, `PianoMmVotes` reserved client GPU=3, `MuyuGpuLlcc` 4-slice, ISLAND1 via P830, Gmu votes | GPUs joined to power tree via P830 in 7promac; no own sleep code | `drivers/Adreno740`, `AdrenoMetal`, `kits/*`, `package/MuyuGpuPowerProbe.cpp`, `GpuPowerBoard.h`, `MuyuGpuPowerBoard.h`, `MuyuRpmhRsc.*`, `UkeGpuSystemCache.h`, `Sm7675Llcc.h`; **working to desktop** | do not change PLL0 or 3096/512 blindly; resolve LLCC + ISLAND1 addresses first |
| 7 | MuyuPower | Battery/charger + UCSI relay owner | GLINK endpoint `PMIC_RTR_ADSP_APPS` over MuyuAdspCore, `MuyuPmicClient`, `PianoUsbcContract` (UCSI owner 0x800b), charge policy (`BatteryBattmgr.c`), protection domains, SMB1393 charge pumps, PMIC SID 7 | charger/USB-C events, `muyu_adsp_wake_pmic`; ready when charger generation linked | none | requires MuyuAdspCore GLINK + PMIC channel; contract headers exist only in 7promac |
| 8 | MuyuThermal | Thermal governor + RPMh telemetry | tsens0/1/2, cmd-db ARC aux parse (cx/mx/mxc/mmcx), BCM aux, `piano_rpmh_write_batch` (under drv2 owner), `piano_cpuidle_snapshot_ticks` weak, `muyu-rpmh-unproxy` boot arg | none | `package/MuyuThermal.h` + `MuyuThermalProbe.c` + `MuyuThermalHostTests.c` | read-only parts portable now; write/proxy-release and cpuidle snapshot need owner + patches |
| 9 | MuyuTouch | Touch (Novatek NT36532) | reads `piano-display-power` / `piano-display-power-messages`, parks poll thread on sleep, panel blank; no `piano_cpuidle_latency` hit (grep only found it in NativeUfs) | `setPowerState` park/unpark with 500 ms deadline | `drivers/ShengNovatekTouch`, `ShengHidInput`, `TouchBoard*.h`, `TouchProbeMuyu.cpp` | touch is already working on our side; do not replace; panel-blank integration optional |
| 10 | NativeGopDisplay | Framebuffer/display shim (ABI 2) | no GDSC/clock registers of its own: publishes `piano-display-power` (boolean) + `piano-display-power-messages`, `PanelPower` state machine (`GopPanelPower.h`), backlight callout (`piano-backlight=2`), `piano-dpu-panel=1` hands the transition to PianoDpu synchronously | panel power publish state machine on system/API power changes; wake complete on first present | `drivers/GopFramebuffer` + `package/OfflineGOP*`, `LegacyDisplay*`, iOS native display | port only the power-publish state machine if audio/backlight/touch need it |
| 11 | NativeRamBlock | RAM-backed Data disk + PowerHold | `PowerHold.h` (`off` store.sync or veto; `on` release), weak `native_ufs_power_parent`/`native_ufs_power_veto`, joins power tree | Data disk part of system sleep (`native-ufs-suspend=1`) | none (our root is `userdata` on UFS; disk3 readiness is a known source-route issue) | lower priority; only relevant if RAM Data disk returns |
| 12 | NativeUfs | UFS host controller | HC 0x1d84000/0x3000, GCC UFS PHY GDSC 0x77004, mem PHY GDSC 0x9e000, UFS clocks, App SMMU stream 0x60, GIC SPI 265; `UfsSleepClocks.h` 9-branch sleep gate, Hibern8, RootPower, `piano_cpuidle_latency_hold`, `cancelSystemSleep` | `native-ufs-suspend=1`, auto-hibernate off, SYNCHRONIZE CACHE, NOP OUT on wake, failure rollback | `drivers/ShengUfs/{NativeUfs.cpp,GccUfs.h,...}`; **GCC offsets fixed in eaf24f6**; `NativeUfs.cpp` uncommitted Data geometry | phase 1: verify our GCC-relative use after fix; port `UfsSleepClocks.h`/RootPower only with sleep patches and after GCC writes are validated |
| 13 | PianoDpu | Display processing unit | GDSC MVS0/MVS0C, VIDEO_CC `0xaaf0000`, GCC video AHB/axi clocks, AHB vote (`DpuAhbVote.h`, `sm8750_gcc_vote_owner`), panel cold/sleep (`DpuCold.h` is SM8750 legacy - do not reuse offsets/pipe counts), `piano-dpu-panel`, `piano-display-scanout` | panel light-sleep/cold path (`DpuPanel.h`), displayScanout query | none (GopFramebuffer/iOS) | reference only until cliffs offsets mapped; `DpuCold.h` warning is explicit |
| 14 | PianoDwc3 | DWC3 USB controller (device/handoff) | QSCRATCH/DWC3, GCC USB30 GDSC + clocks, SPMI `SpmiObserver`/PianoSpmi, SMMU, sleep notice, `pianopower::join`, `cancelSystemSleep` when controller on loan or gadget halt unconfirmed; no RPMh/DRV-2 calls in PianoDwc3.cpp (GCC + SPMI only) | `setPowerState` kOff/kOn + priority sleep notifier; cancel sleep if not safe | `package/QcomDwc3/*`, `MuyuUsbSupport.cpp`, `MuyuUsbPhy.h`, `MuyuUsbProtocol.h`, `UkeUsbBoard.h` (probe/device bring-up) | needs SPMI + GCC vote owner; sleep cancel needs 0064; note our `QcomDwc3` does have an RPMh path, see section 2.1 |
| 15 | PianoInput | Power/vol-/vol+ key HID | PON PPID 0x013 + PMXR2230 GPIO6 (vol+) via read-only SPMI observer under shared PianoSpmi lock, PPID 0x18d, `PianoDisplayFollow`, `pianopower::join`, parks poll thread on sleep | `setPowerState` kOff parks poll thread (500 ms deadline) | `package/Buttons27.cpp`, `Buttons27Core.h`, `ButtonProbeMuyu.cpp`, `GeniI2c.c/h`; `muyu-buttons=1` working | keep ours; port only SPMI PON wake integration if kernel sleep lands |
| 16 | PianoNullEthernet | Null Ethernet | none | none | none | trivial personality, not power |
| 17 | PianoPolicy | Power-key coordinator | short-press Power -> IOPMSleepNow / wake / backlight+touch blank fallback; `piano-policy=2`, `piano-policy-powerkey`, `piano-policy-blank`, `piano-sleep`, `piano-sleep-wake`; reads display power via NativeGopDisplay | coordinates system sleep with IOPMrootDomain | none (iPadOS own power UI) | not a dependency for bring-up |
| 18 | PianoUsbHost | USB host/xHCI bring-up + UCSI client | SPMI repeater/Type-C observer, USB power domains/clocks, QMP PHY, ADSP contract (`MuyuPower` owns GLINK/UCSI), `PianoUsbcContract`, `MuyuPowerClient`, `piano-usbhost-spmi`, `piano-usbhost-power` | `cancelSystemSleep` (needs 0064); standaloneSleep; `muyu-power` coupling | none (no host stack on our side) | high complexity; depends on MuyuPower + SPMI + kernel patches |
| 19 | PianoUsbHostStackA2 | plist-only personality for path A2 | none | none | none | plist only |
| 20 | PianoVideo | Video decode (Venus VPU30) | firmware `vpu30_2v.mbn` (2,331,336 B, sha 900bd7ff...), VIDEO_CC `0xaaf0000`, GCC video AHB 0x32004/axi0 0x32018/axi1 0x32024, MVS0/MVS0C GDSCs, `PianoMmVotes` client VIDEO=0 (MXC svs, MMCX max(low_svs, 0x140), MM1 on/off), SCM/ADSP firmware loader, power ladder (`VideoPower.h`) | sleep/OPP changes gated by `PianoMmVotes` + DRV-2 lock | none | needs DRV-2 owner + SCM + video clocks verified on cliffs (board comment: verify `videocc_mvs0_shift` 0x8128/0x812c vs `VideoHw.h` 0x8144/0x8148) |
| 21 | PianoWifi | Wi-Fi (WCN7850) | 7 voted WCN rails via `PianoWcnRails` (shared with BT) + 2 read-only PHY LDOs (one is the UFS PHY PLL), PERST#/CLKREQ#/WLAN_EN TLMM, PCIe0/PHY GDSCs/clocks/resets, SMMU streams 0x1400/0x1401, PCIe NoC vote, MHI/QRTR, PMK8550 sleep clock, power ladder levels 1..8 | joins power tree at level>=2; `setPowerState` kOff stops radio (sleepoff=1 stays off until next boot; sleepoff=2 default at level 8 powers down and wake restarts ladder from level 2; sleepoff=0 keeps radio on); no `cancelSystemSleep` call in PianoWifi.cpp | none | needs SPMI, DRV-2 rail votes, ADSP; dependency on kernel sleep only for real s2idle |
| 22 | PianoWifiEthernet | network personality for Wi-Fi | none beyond Wi-Fi | none | none | not power |
| 23 | PianoXhciHost | xHCI host stack (A2) | `AppleUSBXHCI` overrides, always-on power, 64-bit register pair | host controller power via PianoUsbHost | none | depends on PianoUsbHost |
| 24 | Sm8750Bluetooth | BT (WCN7850 HSUART + BT_EN) | WCN rails shared (PIANO_WCN_BT refcount), BT_EN TLMM gpio156 (eGPIO bit 12), QUP1 SE2 0x888000 UART (GCC vote under `sm8750_gcc_vote_owner`), SPMI observer + BT_EN owner channel, `BtRpmh.h`, `BtBringup.h` powerOn/safeOff | joins power tree at level>=2; sleep takes radio down and wake brings back to level | none | same dependencies as Wi-Fi (WCN rails, SPMI, GCC vote lock) |
| 25 | SoftwareAES | software AES | none | none | none | not power |

## 4. WCN rails (generated `MuyuWifiBoard.h`, `PianoWcnRails.h`)

Generated from 7promac `boards/muyu/board.toml` lines 427-522 by
`drivers/soc/wifi/board-header.py` (the official `soc/wifi/include/PianoWcnRails.h`
includes it; the older fixture copy under `soc/gpu/include/tests/` differs).
9 rails total: 7 voted PMU rails + 2 read-only PHY LDOs.

| Rail (cmd-db name) | Regulator | Voltage (mV) | SID | Mode / flags |
| --- | --- | --- | --- | --- |
| vddio | ldob7 | 1800 | sid1 | voted |
| vddio1p2 | ldob5 | 1200 | sid1 | voted |
| vddaon | smpe3 | 940-1004 | sid4 | voted, retained vote |
| vdddig | smpb3 | 968-1040 | sid1 | voted, retained vote |
| vddrfa1p8 | smpb1 | 1856 | sid1 | voted, retained vote |
| vddrfa1p2 | smpb2 | 1256 | sid1 | voted, retained vote |
| vddantshare | ldoe4 | 1800-2000 | sid4 | voted, HPM |
| vdda-phy | ldod1 | 880-958 | sid2 | read-only PHY LDO |
| vdda-pll | ldob4 | 1200 | sid1 | read-only PHY LDO |

Helper semantics (`PianoWcnRails.h`): per-rail lock CAS owner 0->tag (1 ms
sleep retries, 30 s bound), DRV-2 action backend `ops->vrm` (one VRM
transaction per rail on apps DRV-2 under DRV-2 lock), settle 5 ms, read-back
verify, shared per-radio refcount (`PIANO_WCN_WIFI` / `PIANO_WCN_BT`), and
release only if `PIANO_WCN_RELEASE` is requested (both consumers default
`release=0` because the platform shares DRV votes with non-WCN consumers).
Blind votes are disabled by default (PMIC state must be readable). This
table and the helper should be ported together with the SPMI observer and
DRV-2 lock.

## 5. Port order and staged plan

Power foundation first. Nothing below requires real system sleep until
Phase 6; keep `sleep-disabled`-equivalent defaults and do not add
`platform-sleep` to working boot args.

### Phase 0 - already done
- UFS GCC offsets `eaf24f6`; docs/handoff commits `a0810ed`, `875818d`
  unpushed; keep `NativeUfs.cpp` uncommitted.

### Phase 1 - UFS power correctness (small, low risk)
1. Rebuild/validate `drivers/ShengUfs` with corrected GCC-relative offsets;
   static check `scripts/check-sheng-ufs-gcc-offsets.py` (added) pins
   `GCC_BASE + GCC_UFS_PHY_GDSCR == 0x177004` and
   `GCC_BASE + GCC_UFS_MEM_PHY_GDSCR == 0x19e000`, verifies every branch
   register sits in the mapped 0x77000 page, and checks `inspect()` subtracts
   the block base / never folds GCC_BASE twice.
2. Cross-check every GCC register our UFS code touches against 7promac
   `UfsSleepClocks.h` / `Muyu.h` (CBCR bits, GDSC sw-collapse/retain-ff/
   PwrOn, poll budgets 10 us/200 us/2000 us) and Linux `gcc-sm8750`.
3. Do not port Hibern8/sleep clocks until real sleep exists; if ported,
   gate behind a boot arg and default off.
   - Done, not wired: `drivers/ShengUfs/UfsSleepClocks.h` (ported; GCC
     offsets from our `GccUfs.h`) and
     `drivers/ShengUfs/tests/UfsSleepClocksHostTests.cpp`, run by
     `scripts/check-ufs-sleep-clocks-host.py`: suspend order, reverse wake
     order, GDSC retain-ff/collapse bits, 200/2000 us budgets, rollback on a
     collapse that never completes, a branch that never wakes. `NativeUfs`
     does not call it yet (no real sleep).

### Phase 2 - one DRV-2 owner + generic MM votes
1. Choose kernel unified RPMh transport (patch set) or kext-side `drv2_owner`
   helper; convert `MuyuRpmhRscVoteGx` and `QcomDwc3` first.
   - Done: `MuyuRpmhRscBatch` is the generic DRV-2 transaction (one ACTIVE
     TCS, all commands acked, cleanup), and the GX vote is a wrapper.
   - Still open: the owner word. `QcomDwc3` uses TCS 2 under
     `AppsSmmuLock`, `MuyuRpmhRscBatch` scans ACTIVE TCS {0,1,2} with no lock,
     so the two writers can collide. Interim option: one kext-side owner
     word/mutex both take; final option: 7promac's kernel transport with
     `sm8750_rpmh_drv2_owner` (needed for sleep anyway).
2. Port `PianoMmVotes.h` core as a host-testable C/C++ helper (resource
   table mxc/mmcx/MM1, needs/floor/sent/valid words, CAS lock, rollback,
   BCM encode ON/OFF). Host tests mirroring `MuyuRpmhRscHostTests.c` /
   `ShengGmuVotesHostTests.c`; no kernel dependency in the core.
   - Done: `package/PianoMmVotes.h` (logic unchanged from 7promac) and
     `package/PianoMmVotesHostTests.cpp` (upstream `mm_votes_host.cpp`: one
     client vs the old VideoRpmh rules over all short sequences, two
     clients, failures/rollback, real threads, cmd-db reader), run by
     `scripts/check-mm-votes-host.py`.
   - Done: `package/MuyuMmBackend.h` binds the votes to this board: the
     helper's own cmd-db walker for `mxc.lvl`/`mmcx.lvl`/`MM1`, and
     `MuyuRpmhRscBatch` as the single DRV-2 transaction. `MuyuMmBackendHostTests.c`
     (run by `scripts/check-mm-backend-host.py`) drives rails, the MM1 BCM
     word, a release and a floor through a software DRV-2 model. The owner
     words are still not defined in any kext.
3. Re-host shared words (`piano_mm_votes_owner`, `piano_mm_votes[32]`,
   `sm8750_rpmh_drv2_owner`, `sm8750_gcc_vote_owner`, ...) in one kext and
   list it as library in ported kext descriptors.
4. Only then add an actual consumer (initially a GPU/Video floor test that
   changes nothing at boot unless a boot arg enables it).

### Phase 3 - SPMI + PMIC primitives
1. Port `PianoSpmi.h` protocol core + `SpmiObserver` read path as a helper
   with host tests (MMIO via injected Io callbacks).
   - Done: the lock and the channel primitives with their host test; the
     shared `SpmiObserver.h` read path with its host test.
   - Next: a host to define `piano_spmi_words`, then wire the first
     read-only consumer (PON/GPIO APID lookup) on device.
2. Add schema-2 `[spmi]` and `[storage.ufs]` (GCC blocks, SMMU stream 0x60,
   GIC SPI 265) tables to our `board.toml` matching verified values.
3. No writes in first bring-up; observer reads only.

### Phase 4 - WCN rails (Wi-Fi/BT power half only)
1. Add `[wifi]` rail table + generator (or checked-in generated header with
   a host test that regenerates from board.toml) producing `MuyuWifiBoard.h`.
   - Partly done: `package/MuyuWifiBoard.h` carries the nine rails, GPIOs and
     counts from 7promac's `[wifi]` section (firmware metadata defines are
     not carried yet), `package/PianoWcnRails.h` is ported, and
     `package/PianoWcnRailsHostTests.cpp` passes with it. A board.toml
     section + generator is still open (our build has no board-header
     generator).
2. Port `PianoWcnRails.h` with `PIANO_WCN_RAILS_KERNEL`; no radio bring-up
   yet. Default `release=0`, `blind=0`.
3. Verify each rail via PMIC read-back on device before porting any WLAN/BT
   firmware ladder. Plan an attended boot with explicit boot args; never
   enable by default.

### Phase 5 - LLCC / ISLAND1 reconciliation (blocked on telemetry)
1. Read-only probe of LLCC broadcast/bank windows on cliffs: confirm
   base/stride for ATTR0/1/2 and ISLAND1 status (0x25800000/0x21000/8-byte
   stride vs 0x26800000/0x41000/64-byte stride), banks count, current
   status0, and whether our working boot left GPU9/HTW11 active.
2. Resolve 3096/512 vs 3200/256 with evidence. Do not activate ISLAND1 from
   GPU init; keep `muyu_gpu_llcc_host.cpp` invariant.
3. Decide whether to port `MuyuGpuLlcc.h` 4-slice+v50 handshake + GBIF
   SCACHE and CPUSS SCID1, or extend `Sm7675Llcc.h`; either way keep host
   tests and boot-arg gate.
4. Kernel 0061/0064 + early ISLAND1 reservation only after addresses match
   and ADSP/GPU bring-up ordering is understood.

### Phase 6 - kernel power/sleep prerequisites
- Port unified RPMh transport, fresh-IRQ ordering, BCM withdraw, mmcx sleep
  vote, cpuidle/s2idle patches (adapted to 24A446 / 16 KiB pages) only when
  needed. Keep `platform-sleep` off until host + device validation. Never
  lock bootloader.

### Phase 7 - upper subsystems (order by dependency and value)
1. ADSP GLINK core (`MuyuAdspCore` minimal: SMEM/SMP2P/QMP/GLINK + DRV-2
   proxy votes + handover). `PianoPowerContract` is ported
   (`package/PianoPowerContract.h`): `pianopower::join` works as-is; the
   0061/0062 kernel functions are weak declarations and the `pianopower`
   wrappers degrade to -1/false/"unknown" when the kernel lacks them (the
   weak-import pattern is host-checked; the IOKit parts compile only in CI);
   `llccIslandReady()` is false without a PianoA830 equivalent and
   `cancelSystemSleep()` returns `kIOReturnUnsupported` on this kernel.
2. `MuyuPower` (PMIC endpoint + UCSI relay) -> USB-C state.
3. `PianoDwc3`/`PianoUsbHost`/`PianoXhciHost` (USB host path), using SPMI
   observer and UCSI contract.
4. `MuyuThermal` read-only telemetry + governor integration; avoid write
   paths until DRV-2 owner exists.
5. `PianoVideo` (needs SCM + video clock verification + `PianoMmVotes`).
6. Audio (`MuyuAudioBackend`/`MuyuAudioOutput`) and full `PianoWifi`
   firmware ladder + `Sm8750Bluetooth`; the largest and least hardware-proven
   parts upstream.
7. `PianoDpu`/`NativeGopDisplay` panel power state machine only if needed
   for blank/backlight handoff; `DpuCold.h` offsets are not reusable on
   SM8635.

### Host test matrix to run/extend
`MuyuRpmhRscHostTests.c`, `GpuPowerBoardTests.c`,
`MuyuGpuPowerBoardTests.c`, `MuyuGmuVotesHostTests.c`, `MuyuGxHostTests.c`,
`ShengGmuHostTests.c`, `ShengGmuVotesHostTests.c`,
`ShengGmuCommandDbHostTests.c`, `MuyuGmuSmmuHostTests.c`,
`MuyuThermalHostTests.c`, `MuyuA735HwcgHostTests.c`, `TouchBoardTests.c`,
`scripts/check-muyu-rpmh-host.py`. Added: `scripts/check-sheng-ufs-gcc-offsets.py`
(static, no compiler needed), `scripts/check-mm-votes-host.py` (runs
`package/PianoMmVotesHostTests.cpp`), `scripts/check-mm-backend-host.py`
(runs `package/MuyuMmBackendHostTests.c` over `MuyuRpmhRsc.c`),
`scripts/check-spmi-host.py` (runs `package/PianoSpmiHostTests.cpp`),
`scripts/check-spmi-observer-host.py` (runs
`package/SpmiObserverHostTests.cpp`),
`scripts/check-scm-lock-host.py` (runs `package/PianoScmLockHostTests.cpp`)
and `scripts/check-ufs-sleep-clocks-host.py` (runs
`drivers/ShengUfs/tests/UfsSleepClocksHostTests.cpp`). Add next:
`PianoWcnRails` table/refcount.
`scripts/check-muyu-sleep-model-host.py` (runs
`package/MuyuSleepModelHostTests.cpp`) and
`scripts/check-power-models-host.py` (runs `package/PowerModelsHostTests.cpp`
over `PowerStartup.h` + `PowerHold.h`) and `scripts/check-wcn-rails-host.py`
(runs `package/PianoWcnRailsHostTests.cpp` with the board's rail table) and
`scripts/check-gop-panel-power-host.py` (runs
`drivers/GopFramebuffer/tests/GopPanelPowerHostTests.cpp`) and
`scripts/check-bt-rpmh-host.py` (runs `package/BtRpmhHostTests.cpp` over
`CmdDb.h` + `BtRpmh.h`) and `scripts/check-bt-address-host.py` (runs
`package/AddressHostTests.cpp`) and `scripts/check-adsp-contracts-host.py`
(runs `package/AdspContractsHostTests.cpp` over `PianoAdspContract.h` +
`PianoUsbcContract.h` + `PmicSnapshot.h`). The `host-tests` job of
`.github/workflows/ci.yml` runs all fourteen on ubuntu-latest, so a ported
helper that drifts fails CI without a device or a macOS runner.

## 6. Open items / device verification needed

1. DRV-2 ownership choice: kernel unified transport vs kext-side owner (affects
   Phase 2/6). Needs a decision before touching any second DRV-2 user.
2. LLCC addresses/stride and 3096/512 vs 3200/256 (Phase 5) - device
   read-only telemetry required.
3. `GpuPowerBoard.h` PLL0 (`0x1e, 0xbaaa` vs `0x1a, 0x9000`): review only,
   do not change.
4. PianoA830 is missing from the zipball: `PianoPowerContract.h` comments
   describe its kOff/IOPlatformSleepAction duties (GPU CX/MX/DDR votes on
   apps DRV-2, GPU power-down, IOPlatformSleepAction lowering votes after
   all kOff acks, IOPlatformWakeAction restoring them, LLCC ownership,
   `piano-llcc-island-ready`, `piano-gpu-suspend` args) and its `.json`
   descriptor is referenced as a library by consumers, but no source or
   plist is in the tree. `Sm8750SmmuLock.cpp` currently holds the shared
   words. Decide what our single owner kext is before porting consumers.
5. Close the remaining verification gaps by reading the files before port:
   NativeGopDisplay has no clock/GDSC registers and publishes only panel
   power state; PianoWifi has no `cancelSystemSleep` call; PianoDwc3 has no
   RPMh/DRV-2 calls. `MuyuGpu.cpp`'s power-tree hooks beyond the LLCC probe
   were not re-read in this pass.
6. `PianoPowerContract.h` `llccIslandReady` / `cancelSystemSleep` degrade to
   `false` / `kIOReturnNotReady` without a PianoA830-equivalent and kernel
   0064; `piano_cpuidle_latency_hold/release`, `piano_sleep_enabled`,
   `piano_s2idle_last_reason` need 0061/0062 symbols or weak stubs. Check
   each ported consumer actually tolerates the failure return.
7. Our `porting.toml`/`STATUS.md` are stale (2026-11-08) and still mention
   the old GX-rail blocker; update when the power plan lands.
8. CI: GPU kernel build still needs a green run (`GPU_DEVICE_REF=c959a9d` or
   newer); do not put proprietary GPU firmware or extracted vendor blobs in
   git; `sheng-gpu-owned-coherent=1` stays mandatory for GPU.

## 7. Key reference paths

- Ours: `board.toml`, `feeds.toml`, `patches/xnu-27/series`,
  `drivers/ShengUfs/GccUfs.h`, `drivers/ShengUfs/NativeUfs.cpp` (uncommitted),
  `package/MuyuRpmhRsc.*`, `package/ShengGmuVotes.*`,
  `package/GpuPowerBoard.h`, `package/MuyuGpuPowerProbe.cpp`,
  `package/UkeGpuSystemCache.h`, `kits/Sm8550Platform/Sm7675Llcc.h`,
  `kits/Sm8550Platform/remoteproc/*`, `package/UkeSleep.cpp`,
  `patches/xnu-27/zzzzzzzzz-muyu-platform-sleep.patch`.
- 7promac: `drivers/common/include/PianoPowerContract.h`,
  `drivers/common/include/PianoMmVotes.h`, `drivers/soc/wifi/include/PianoWcnRails.h`,
  `drivers/soc/wifi/board-header.py`, `drivers/soc/gpu/package/MuyuGpuLlcc.h`,
  `drivers/soc/adsp/MuyuAdspHw.h`, `PianoAdspContract.h`, `PianoUsbcContract.h`,
  `drivers/soc/ufs/{Muyu.h,UfsSleepClocks.h,RootPower.h}`,
  `drivers/soc/display/PianoDpu/{DpuCold.h,DpuAhbVote.h,DpuPanel.h,GopPanelPower.h}`,
  `drivers/soc/video/PianoVideo/{VideoPower.h,VideoRpmh.h}`,
  `drivers/common/smmu/Sm8750SmmuLock.cpp`,
  `boards/muyu/board.toml`, `tools/build-support/drivers.py`,
  `kernel/patches/xnu-12377.121.6/series`.
