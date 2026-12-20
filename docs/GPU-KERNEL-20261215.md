# muyu iPadOS 27.0.1 (24A446) GPU kernel integration — 2026-12-15

## Baseline

- uke device repository: `Allenwdk/UniXNU-uke` commit `c7aefb9`
  (`Promote the user-accepted iPadOS27 GPU build to the current baseline`).
- Adreno740 driver: `Allenwdk/NativeAdreno` commit `22abfe4` (repo redirects to
  `Allenwdk/Adreno735`). AdrenoMetal: `Allenwdk/AdrenoMetal` commit `854f99a`.
- SoC kit: the official core's `Sm8550Platform` kit at the pinned sm8550 feed
  (`a9f45dc`), whose `ShengGmu.c`, `ShengGpuSmmu.c`, `ShengGmuCommandDb.c` and
  headers are byte-identical to the sm7675 kit. The current official core does
  not know a `Sm7675Platform` component; adding it to
  `[components].include` fails with `unknown component`.

## Board/device integration

- `configs/muyu-gpu_defconfig` = `muyu-logo_defconfig` + `CONFIG_XNU_NATIVE_ADRENO=y`.
- `board.toml` includes `Adreno740`, `AdrenoMetal`, `AdrenoFirmware`,
  `AdrenoPM4`, `ArmSmmu4K`, `AirNir`; kernel archives add
  `prepare-muyu-gmu.py`, `component:Adreno740`, `build-adreno740-kits.py`,
  `build-adreno740-accelerator.py` before the display archive.
- `feeds.toml` records the uke GPU pins, but the current core carries
  `Adreno740`/`AdrenoMetal` as submodules and does not resolve device-feed
  overrides for them. The working build therefore passes local modules:
  - `driver:GopFramebuffer=<pinned f3e29a2 checkout>`
  - `kit:Sm8550Platform=<core feed>/kits/Sm8550Platform`
  - `driver:Adreno740=<uke 22abfe4 checkout>`
  - `driver:AdrenoMetal=<uke 854f99a checkout>`
- `scripts/build-arm-driver.py`: the Adreno740 output directory is
  `build/adreno740`, so the component's `Adreno740.o` (service) stays in
  `libAdreno740.a`; the kit builder and accelerator script append to that
  archive. The old `native-adreno` output dropped the service object and left
  stale official `NativeAdrenoPool.o` in the link.
- `scripts/prepare-muyu-gmu.py` + `scripts/data/muyu-gpu27-inputs.json`:
  header generation from muyu's stock DTB (11 OPPs, two GMU OPPs, seven
  bandwidths), uke's gen7_11_0 register/RSC/BCM data, and muyu's SQE/GMU/ZAP
  firmware pins.
- `scripts/build-adreno740-kits.py` builds the kit objects and embeds the
  three muyu firmware blobs. `build-adreno740-accelerator.py` is the core
  script.
- `package/GpuPowerProbe.cpp`/`GpuPowerBoard.h` from uke c7aefb9; `ShengGmu.*`
  and `ShengGmuVotes.*` from the same baseline (so `ShengGmuPerfVote` exists).
- `scripts/make-muyu-adt.py` now emits the `/device-tree/gmu-memory` node
  (`0xC8000000`, 32 MiB), matching `[gpu] gmu_pool_base/bytes`; the UEFI
  "GMU Pool" reservation is still missing.
- XNU device patch `patches/xnu-27/zzzz-muyu-native-pmap-user-mappings.patch`
  ports `native_pmap_user_mappings()` from the uke bring-up patch; the uke
  driver uses it to avoid freeing pages still mapped by a user task.
- The full uke `BootLatencyTrace.c` was disabled (kept as
  `BootLatencyTrace.c.uke-full`) because it needs three uke XNU user-fault/
  exit hooks this line does not carry. `package/MuyuBootLatencyStub.c` keeps
  the GpuPowerProbe trace API linkable/inert.
- `LegacyDisplayProbe27.cpp` GPU trace/fence fallbacks are weak so the uke
  driver's strong definitions win; `LegacyDisplayStubs.c` provides the weak
  boot-progress and HID counters (the M6-F touch stack has its own HID
  bridge).

## Build and verification

> The command below is the historical 2026-12-15 build. The LLCC build
> (2026-12-16) adds
> `--local-module kit:Sm7675Platform=<.../UniXNU-sm7675-common-e2a62518/kits/Sm7675Platform>`
> and uses `kits/Sm7675Platform` in the three compile scripts; see
> `GPU-SCANOUT-20261216.md`. The `Sm8550Platform` local module is only kept
> to satisfy the core catalog's `Adreno740` dependency name.

```sh
cd /Users/diannao/ipados27-muyu/reproduce/UniXNU
XNU_SOURCE_STORAGE_TABLES=userdata ./unixnu build \
  -D ../UniXNU-muyu-gpu \
  --local-module driver:GopFramebuffer=/Users/diannao/ipados27-muyu/reproduce/pinned-gop-framebuffer \
  --local-module kit:Sm8550Platform=/Users/diannao/ipados27-muyu/reproduce/UniXNU/out/feeds/UniXNU-sm8550-common-1aa39214/kits/Sm8550Platform \
  --local-module driver:Adreno740=/Users/diannao/ipados27-muyu/reference/NativeAdreno \
  --local-module driver:AdrenoMetal=/Users/diannao/ipados27-muyu/reference/AdrenoMetal \
  kernel
```

- linked kernel SHA-256:
  `26ff86e22dd05d627576eb56300ca321be1ab2634e0f9fc95601fa3f27f1ebeb`
  (96,059,392 bytes).
- `verify-muyu-logo-kernel.py` with the M6-F flag set: rc=0; all display/touch,
  S0, launch-policy and GOP checks passed. Log: `gpu-verify.log`.
- linked kernel symbols include `_native_adreno_fence_phys`,
  `_native_pmap_user_mappings`, `_sheng_gpu_power_probe`; `kernel.json`
  records `adreno_abi_sha256 = d1c8a27d6e61787073c2c56a779ff4d5c43d86f2d23ac0c0fba0368af8dcdeae`.

## Boot test (`gpu-kernel-1`)

- Packaged (`prepare-muyu-s0-observe.py --touch-request-trace`):
  `reproduce/cycles/gpu-kernel-package-1/package/m6f-touch-frame-24A446.img`,
  SHA-256 `59525dce396b0b64380512e70c2ff07b954c02adc8c5e739b48920278f0e846e`,
  105,816,064 bytes. The sealed kernel is `787a5c60380118ad335add8c0cfd17f5dab4d18310ca081b1b83f716cf069a1b`,
  payload `248e7939…`; UEFI is still the M6-F baseline `1e8b2df8…` and the ADT is the
  baseline one (no `gmu-memory` node in this image).
- Log-enabled image: `reproduce/cycles/gpu-kernel-1/cycle.img`, SHA-256
  `bcbf92ded44646b0aa3765aae3bbd0e08bd8a733403e3d07cbdcfcf509c139f8`
  (`sheng-log=1`, `sheng-autoreset=600`, root `userdata`).
- Booted at 20:54:46; fastboot returned at 21:05:28. BootLog header:
  `boot_id=58847840491`, `uptime_s=601`, `slots_written=301`.
  `write_errors=0`, `state=2`, panic: none.
- M6-F touch report was not present because no gesture was generated. The
  128 KiB `msgbuf` was the **current** boot's tail: it contains this image's
  `muyu-fb` copy rows (the M6-F probe; the 19:36 image had none). Its seconds
  are the platform counter, not the time since this kernel started; the window
  only spans ~389 s, so it does not reach the boot start. This round still does
  **not** prove the lock screen or any GPU hardware activity.
- This was a kernel-link/boot-stability test only: no `sheng-gpu-power`,
  `sheng-gpu-metal` or addon and no UEFI GMU Pool were used.

## Not done / next

- UEFI "GMU Pool" reservation in `MemoryMapLib.c` and a rebuilt UEFI FD.
- A boot image that carries the new ADT `gmu-memory` node, the GPU kernel and
  GPU boot arguments (`sheng-gpu-power=1` for a read-only probe, then `=9`
  with the GMU pool reserved; `sheng-gpu-metal`/`-addon` for the Metal addon).
- GPU addon/Turnip/AdrenoMetal userland bundle and owner trust; the M6-F image
  has no addon.
- The current M6-F baseline UEFI has no GMU pool, so the GPU kernel has **not**
  been booted with GPU power enabled. The 600 s no-GPU image boot returned to
  fastboot with no panic.

## Log window and cycle endpoint (2026-12-15, after `gpu-kernel-1`)

- `patches/xnu-27/zzzz-muyu-msgbuf-boot-arg.patch` makes XNU's upstream
  `msgbuf` boot argument active outside `CONFIG_XNUPOST`; `msgbuf=1048576`
  allocates the maximum 1 MiB message buffer at startup (instead of the
  128 KiB default).
- `package/BootLog.c` now reserves `LogMsgBlocks = 256` (1 MiB) at block 1 and
  starts the text slots at block 257. The 32 MiB SHLOG window stays unchanged;
  it now carries 1 MiB of kernel messages and 495 slots (990 s at one slot per
  2 s).
- `board.toml` and `postprocess-log-boot.py` add `msgbuf=1048576` to the xnu
  menu arguments. The postprocess keeps the rewrite idempotent and still
  enforces the 1000-byte board limit.
- `muyu-cycle.sh` now leaves the installed recovery running with root adb after
  decoding the log; it no longer reboots recovery back to the bootloader.

### `gpu-msgbuf-1` test

- Kernel rebuild with the log-window change: SHA-256
  `c0ca012837cc1ce257951ed7e3967e15b5baa617b14393ed54484ddaf722c1b1`
  (96,059,392 bytes); `verify-muyu-logo-kernel.py` rc=0 and
  `gen-muyu-owner-identity.py --check` rc=0. The linked kernel has
  `_oslog_init_msgbuf` and the `__startup_OSLOG_entry_oslog_init_msgbuf_847`
  startup entry.
- Packaged image SHA-256
  `61e92d299fd05a8098e774b7bf32f9225fdba183107faf1060f3b70ec1a7fa68`;
  log-enabled cycle image SHA-256
  `463445b1c5233481e39b114da8dfd1345c5d902d1fb9f28879ee0e7682887ff3`
  (`msgbuf=1048576`, `sheng-autoreset=600`, `msgbuf` once per xnu entry;
  argument lengths 756 and 943 bytes).
- Booted at 21:22:37; auto reset returned to fastboot at 21:33:19, recovery
  decoded the log at 21:33:42. Header: `msg_blocks=256`,
  `msg_bytes=261503`, `msg_first=1`, `slot_first=257`, `slot_count=495`,
  `slots_written=300`, `write_errors=0`, `state=2`, `uptime_s=601`.
- The decoded `msgbuf` is 261,503 bytes (previously a 128 KiB cap) and now
  starts at kernel boot: `Darwin Kernel Version 25.5.0` at `1035.749` and
  `System message buffer configured: 1048576 bytes` at `1036.039`. It is
  therefore the whole current boot, not a 389 s tail.
- No kernel panic. The cycle's old `panic(` substring check falsely matched
  the process name `DumpPanic(52)`; the check now requires a non-alphanumeric
  boundary before `panic(`.
- Endpoint check: `adb devices` reports `a20248f7 recovery` and
  `adb shell id` is `uid=0(root)`. Recovery is left running for inspection.
- No GPU boot arguments or addon were added in this test; it verifies the log
  window and recovery endpoint only.

## GPU power probe wiring and `gpu-power1` (2026-12-15)

- Integration gap found: the 27-line `package/LegacyDisplayProbe27.cpp` never
  called `sheng_gpu_power_probe()`. `GpuPowerProbe.o` was linked, but only the
  17-line `LegacyDisplayProbe.cpp` called it, so `sheng-gpu-power=*` would have
  been inert. Added a weak import and a call in the 27-line display late probe,
  at the same point as `boot_log_tick(0)`.
- `package/BootLog.c` now copies the GPU rows
  (`boot_progress_ext[4..7]` and `boot_progress_ext_wide[0..1]`) into every
  text slot, so the probe result is available over recovery adb without a
  photograph.
- Kernel SHA-256
  `9e6d7144e166dfb0acce3d0a1bc7c8c7b11b4438bb7627ee2d23b2d3cffc4779`;
  `verify-muyu-logo-kernel.py` rc=0, owner identity rc=0. Packaged image SHA-256
  `a4bddc5bbf51c8b96b6667f4c21a0a41f081b2cc7027bcce0d10eeb572937154`;
  test image SHA-256
  `47e79f40fe1873cb2d969f2a03e51b0c8e2e69ba30c8e2a8dac4ea43c8bbe710`
  (xnu args 772 and 959 bytes; `sheng-gpu-power=1`, `sheng-log=1`,
  `msgbuf=1048576`, `sheng-autoreset=180`).
- Short cycle: boot 21:51:43, auto reset back to fastboot 21:55:24, log decoded
  21:55:47; endpoint recovery (`a20248f7 recovery`, root adb). Header:
  `msg_blocks=256`, `msg_bytes=115739`, `slots_written=91`,
  `write_errors=0`, `state=2`, `uptime_s=180`; panic: none.
- Mode 1 rows first appear at slot 5 (`t=10s`), i.e. the probe starts at boot
  rather than after the lock screen:

  ```text
  GPU3 GPU m1 gcc=ok cc=ok sm=skip gp=skip io=0 pw00
  GPU4 ahb=80000003>80000003 mem=80000003 dvm=82000001
  GPU5 cx=0022f801>0022f801 gx=0022f801 sv=80000000
  GPU6 SM 00000000 00000000 00000000 v0 R00000000
  ```

  The read-only probe reached the GCC GPU and GPUCC windows (`gcc=ok`,
  `cc=ok`) and read the CX/GX GDSCRs; it skipped the GPU SMMU and Adreno reads
  (`sm=skip`, `gp=skip`) with `pw00` (GPU power/clock prerequisites not on).
  This is the first hardware-probe result from the linked Adreno driver.

### Mode staircase, `gpu-power3`..`gpu-power6`

All four tests used the same `9e6d7144…` kernel and 180 s cycles. Each only
changed `sheng-gpu-power=<n>` and the build tag; every run had
`write_errors=0`, `state=2`, `uptime_s=180`, no kernel panic, and was left in
recovery with root adb.

| Run | Mode row | Result |
| --- | --- | --- |
| `gpu-power3` | `GPU m3 gcc=ok cc=ok sm=ok gp=skip io=0 pw11` | CX GDSCR `0022f801>f822f800`, SMMU is readable: `SM 00260406 4c017e18 40000016 v0 R00000000`; GX still off (`gp=skip`). Test image SHA-256 `64358219…`. |
| `gpu-power4` | `GPU m4 gcc=ok cc=ok sm=ok gp=skip io=0 pw11` | GMU context bring-up `B s7 st0 k0/0 i5511 p5w13r1e1 r4w2v1`; `T000100091867a000 S00000167 C00000001 R80000005`. SMMU context and route verified. Test image SHA-256 `b1b19c1f…`. |
| `gpu-power5` | `GPU m5 io=0 pw11 G1/0/0/0` | GMU clock tree off (`p00000100 o0 l00000000 …`); AOP command DB `D v1 m0c0330db p0 s0 x0 G1/0/0/0` (version 1, magic, parse/startup-table status 0), GMU reset/idle. Test image SHA-256 `f0055f04…`. |
| `gpu-power6` | `GPU m6 io=0 pw11 G1/0/0/0` | GMU clock bring-up `C s7 f0 l2 u2/1 pe0000005 o1 h505 g303`; after clocks `pe0000005 o1 l44440016 g0303 h0505 b111013 v3`. GMU clocks on, GMU still reset/idle. Test image SHA-256 `baaabb1e…`. |

At this point mode 6 was the last step that succeeded without the UEFI GMU
Pool. Mode 7 (GMU cold start) is the next step and needs the UEFI "GMU Pool"
reservation.

## UEFI GMU Pool build and smoke test

- Built a local UEFI FD from the pinned Mu-Silicium
  `30cadfb43a8c2a234117a5503ca5b5c0058116c1` (submodules at their pinned
  commits), the current UniXNU core `2c0b7ad`, the device integration, BDS
  direct start, SEC entry-argument and ABL-reserve patches. The M4
  diagnostic FV-config patches were not applied to this local build. The M4
  workflow keeps the FV-config patches for CI.
- Added
  `patches/uefi/muyu-gpu-gmu-pool.patch`: a 32 MiB `Reserv` descriptor
  `{"GMU Pool", 0xC8000000, 0x02000000, AddMem, SYS_MEM, SYS_MEM_CAP, Reserv,
  WRITE_BACK_XN}` after `DXE_Heap` in
  `Platforms/Xiaomi/muyuPkg/Library/MemoryMapLib/MemoryMapLib.c`. The CI
  workflow now applies and greps for it.
- First local build failed on the panel with
  `[SecurityStubDxe] Incompatible crypto binary version; requires >= 1.1,
  got 1.0` and `ASSERT OneCryptoLib.c(67)`. The newer local Mu_Basecore
  OneCrypto `.efi` files were the wrong protocol version. Extracted the exact
  v1.2.0 OneCrypto Bin/Loader `.efi` from the known-good M4 artifact
  (`m4-firmware-run-48798960473-1/SILICIUM_UEFI.fd`); hashes match the
  workflow's `onecrypto-source.sha256`
  (`3e64a5e5…` and `d231197a…`). The rebuilt FD has no version assertion.
- Final local FD SHA-256
  `d7d2621d95d3f3a2e498e3be6612dfd6795b8473a7a1730c77a4f7fc53a2e921`
  (3,145,728 bytes), preserved at
  `reproduce/uefi-artifacts/SILICIUM_UEFI-gmu-pool-d7d2621d.fd`.
  `verify-firmware-fd.py` rc=0; UniXNU, UniXNUDxe,
  UniXNURamDiskDxe, DarwinBoot, OneCryptoBinDxe and OneCryptoLoaderDxe GUIDs
  present; `fv_diagnostic_config` is null for this local build.
- `scripts/compose-muyu-v0-uefi.py` replaces the baseline FD inside the M6E v0
  UEFI field, preserving the BootShim, appended DTB/tail and the FAT payload,
  and updates the v0 kernel size and image ID. Smoke image SHA-256
  `e2ba812c19156033bb1e680ee251d946438815914a0e2a698e5f89eaa636d6e6` booted
  with the new UEFI: the kernel ran, wrote BootLog, auto-reset after 60 s and
  was left in recovery; header `msg_bytes=50943`, `slots_written=31`,
  `write_errors=0`, `state=2`, `uptime_s=60`; panic: none.

The successful smoke test confirms the rebuilt UEFI boots the current M6-F
kernel/payload path. The mode 7 GMU cold-start run with this UEFI is recorded
below.

### `uefi-gpu-power7` GMU cold start

- Image SHA-256
  `8753e927dedcc9be99c50d15050fe05f1ab5e825da181195f62f7073a9689e8f`
  (`sheng-gpu-power=7`, 180 s cycle). Boot 22:25:47, auto reset 22:29:17,
  decoded 22:29:40; endpoint recovery. Header: `msg_bytes=115032`,
  `slots_written=91`, `write_errors=0`, `state=2`, `uptime_s=180`; panic none.
- Rows (first stable frame):

  ```text
  GPU3 GPU m7 G1/0/0/0>G0/1/0/1
  GPU4 C s7 f0 l2 u2/1 pe0000005 o1 h505 g303
  GPU5 P0 g8 kc6 e0 t0 n4 0ms s0 h0 r0
  GPU6 S0 ph7 h1 f100 H1 r11 a0 c1 v0
  ```

- The GMU state goes from `SYSRESET=1, TCM_RET=0, HFI=0` to
  `SYSRESET=0, TCM_RET=1, HFI=1`, which is the running-firmware state
  described by the probe (`0/1/0/1`). The load reports `S0` (success), full
  firmware hash verified (`h1`), HFI ready (`r11`), and the HFI protocol
  reports `P0` with four published commands. The clock bring-up row remains
  the mode-6 success. This is the first complete GMU cold start on the
  Adreno 740 path and confirms the UEFI GMU Pool reservation is effective.

### `uefi-gpu-power9` hardware init and CP completion

- Image SHA-256
  `eadbeee98b565d57aa0696e0e74e61c2b52b8b9f9a915a99579a1bd2da5d58ad`
  (`sheng-gpu-power=9`, 180 s cycle, same UEFI FD `d7d2621d…`). Boot
  22:30:00, auto reset 22:33:30, decoded 22:33:52; endpoint recovery.
  Header: `msg_bytes=117700`, `slots_written=91`, `write_errors=0`,
  `state=2`, `uptime_s=180`; panic none.
- Stable rows after mode 9:

  ```text
  GPU3 H162 R1 I0 F0 rd0/d0 f9 g1 s400 G0 q6 u0
  GPU4 P published (rounds skipped)
  GPU5 S irq
  GPU6 C10ok R1 I100000 F0 r1c/1c m1c/2 s400
  ```

- `C10ok` means the CP consumed the ring, the GPU wrote the scratch word
  through its own 4K context, and the fence completed. `P published` is a
  successful `native_adreno_publish`; the heartbeat rate and CP read/write
  pointers remained valid until the 180 s auto reset. The Adreno GPU core is
  therefore initialized and its base service published on the Adreno 740
  path. `sheng-gpu-metal`/`sheng-gpu-addon` and the Metal plugin/owner-trust
  bundle are still not enabled; that is the next GPU milestone.

### ADT `gmu-memory` node

- `scripts/prepare-muyu-s0-observe.py --adt-gmu-memory` appends the 32 MiB
  `gmu-memory` node at `0xC8000000` to the existing payload ADT. The ADT
  sidecar SHA-256 became
  `c510a2f8d65563213fba758c0487e6b13ba37206b99f2e575af0d0e5ad782aba`;
  the trust cache, root-policy bundle and Data seed stayed byte-identical.
- The UEFI + ADT test (`uefi-adt-power9`) used the GMU-pool FD
  `d7d2621d…` and the ADT node, with `sheng-gpu-power=9`. Image SHA-256
  `9e48fd3502759bca40cb991d9ad9dd19dcae40fea89776b8eeb8e5e15bae8dc9`;
  boot 22:37:19, auto reset 22:40:58, decoded 22:41:20; endpoint recovery.
  Header `msg_bytes=116029`, `slots_written=91`, `write_errors=0`, `state=2`,
  `uptime_s=180`; panic none; the GPU rows again showed
  `C10ok` and `P published`.
- The current NativeAdreno probe does not consume the node directly (its GMU
  probe uses its own payloads), but the ADT and UEFI now both describe the
  same reserved GMU pool, which the driver's pool-adoption path and future
  Metal userspace can use.

## GPU userspace addon build: stopped on the network

- **2026-12-16 update:** the network limitation was resolved. The addon was
  built, packaged and tested. The final linked kernel is
  `8c9944c4e601a2853070f843d527d69fc17bf2a85750e3d3adb60b39d603637f`; its
  180 s run logged the plugin's `6802`/`6803` device markers. The full record
  is in [GPU-ADDON-20261216.md](GPU-ADDON-20261216.md). The stop record below
  is historical. Two corrections from that record: the addon source pin used
  was AdrenoMetal `854f99a`, and the XNU addon mount gate is `gpu-addon=1`,
  not `sheng-gpu-addon=1`.
- The GPU addon path needs a new Turnip and `NativeAdrenoMetal.bundle`. The
  core's builder fetched the pinned `metal2vulkan` commit
  `87a869f7fc4b73265d4812c40d8cccb6a83c7b17` and checked its 50 runtime
  imports, but the pinned Mesa fetch failed: the Chromium mirror
  (`chromium.googlesource.com`) is unreachable from this host, and the sparse
  fetch from `gitlab.freedesktop.org` was far too slow. The user asked to stop
  downloading. No Turnip, Metal plugin, addon or owner-trust bundle was produced.
- The host-side plumbing is ready for when the source is available:
  - `scripts/prepare-muyu-s0-observe.py` accepts `--gpu-addon` and
    `--owner-trust-cache`, writes `kernel.macho.gpuaddon`, replaces
    `kernel.macho.trustcache`, and rebuilds the FAT when the addon does not fit
    the baseline allocation.
  - `reproduce/postprocess-log-boot.py` supports repeatable `--boot-arg` and
    `--drop-arg`. A test menu with the GPU arguments
    (`sheng-gpu-power=9`, `sheng-gpu-metal=1`, `sheng-gpu-addon=1`,
    `sheng-gpu-preempt=2`, `sheng-gpu-dcvs=1`, `sheng-fb-gpu=1`), dropping
    `muyu-display-trace`/`muyu-logo-ui-history` and using tag `gm`, fits:
    `xnu` 852 bytes and `xnu-console` 995 bytes.
- Source-pin decision still to make before the addon build: the accepted uke
  baseline published AdrenoMetal `854f99a` (the commit the current GPU kernel
  uses), while the current core's plugin tree is AdrenoMetal `b25e48e` and its
  release sources used `10a077a`. The kernel/plugin ABI pair must match. The
  partial Mesa working copy and the fetched `metal2vulkan` source are left in
  place under the core's `.cache` for the next attempt.

## 2026-12-16: GPU addon and Metal device

The final images are `reproduce/cycles/gpu-metal-package3/cycle-gm6-smoke60.img`
and `cycle-gm7-metal180.img`; the final ADT is `ee173c8314c0bcea4a921cbd7fa2bb949f862c20af7bcec7dabd76488290147e`,
the addon is `35bcb8e48c9522a3d488cc40c2aa57b4d431f77248699b83239635516cb75941`
and the owner trust bundle is
`cbab356113064f3faf93f7765000160a59eb5142b3c8729b6f5bdc967dc28382`. The
packaging path now inserts the `/chosen/memory-map/GpuAddon` ADT slot that
DarwinBoot requires, and the device-layer XNU patch
`zzzzz-muyu-sandbox-grant-wildcard.patch` makes the driver's
`NativeSandboxGrantProcess="*"` grant the plugin's user client. The full
evidence, failed intermediate images, and remaining rendering work are in
[GPU-ADDON-20261216.md](GPU-ADDON-20261216.md).
