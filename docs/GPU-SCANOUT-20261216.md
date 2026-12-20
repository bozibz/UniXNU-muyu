# muyu iPadOS 27.0.1 (24A446) GPU scan-out and Metal-library priming — 2026-12-16

## Result

The GPU scan-out hand-off is now wired in the 27-line display path. The first
300 s run after that wiring reached the presenter (`GPU7 R P4 e0`) and served
one frame (`GPU7 R PF 1/0 r0 v0/0 t17103 a17103`), with no panic, and the
device returned to recovery. The frame counter is **1**; the repeated report
line is the persistent diagnostic field, not 83 frames. The first served frame
cost 17.103 s. The observer reports no desktop in that run, and the scan-out
client did not serve another frame through 300 s. The observer reports the
addon runs (including the CPU-display control) are black before the Apple
logo; the no-addon CPU baseline shows the Apple logo but no desktop. Later
uke-aligned presenter/default-surface changes (kernel `faf1dce0…`) still left
the addon run black: `GPU7 P4 e0` with no `PF`. The no-addon +
`sheng-gpu-metal=1` control shows the Apple logo and the lock screen; the lock
screen appeared only a few seconds before the 300 s auto-reset. The observer reports that the 600 s
addon CPU-display run (`gm16`) is black, with no Apple logo; the GPU driver
logged a repeated recovery loop. A 300 s addon CPU-display run with
`sheng-gpu-preempt=0` and no dcvs (`gm18`) reduced the recovery count from 280
to 5 but was still black with no logo (observer report). The addon mounted
without the published Metal service (`gm19`) shows the Apple logo and lock
screen (observer report). A non-publish addon (no `.publish`) with the Metal
service (`gm20`) logs the plugin bridge in backboard/cameracap and only 4
recoveries; the observer reports the Apple logo appears but not the lock
screen. The `.publish` file is a one-byte userland marker (`1`) that tells the
plugin to return the native Metal device; with it the GPU-rendered UI is
black, without it the plugin still loads but the UI stays on the CPU/logo
path. The full published-addon target with `sheng-gpu-preempt=0` and
`sheng-fb-gpu=1` now serves frames (`gm21`: 176 frames served, 0 failures;
`gm22` after adding the uke GLES renderer publication: 181 frames), but the
observer still sees black/no logo in `gm21` and `gm22`. The GPU scanout copy path
is therefore working; the remaining black is the native Metal/GPU UI rendering
surface, not the scanout copy.

The earlier 300 s run with the same primed addon but the previous kernel
(`8c9944…`) reached the plugin device and GPU scan-out client but failed at
the mode call:

```text
GPU7 R P2 ee00002d8
```

That is `kIOReturnNotReady` from `NativeGOPPresenter::handoffCall()` when
`gHandoff`/`gpuMode`/`online` is not established.

## Why the presenter was missing

`drivers/GopFramebuffer` already contains the `NativeGOPPresenter` class and
the legacy display's GPU-offer call, but `package/LegacyDisplayProbe27.cpp`
only inherited the presenter's static initializer. It never created an
instance, and it defined:

```cpp
bool native_legacy_gpu_offer(void *, IOMemoryDescriptor *, uint64_t, uint32_t, uint32_t, uint32_t) {
    return false;
}
```

The 17-line probe had the presenter creation code; the 27-line path did not.
The device-side fix in `package/LegacyDisplayProbe27.cpp` now:

- creates and starts a `NativeGOPPresenter` on the same GOP service as the
  legacy display, before the legacy display takes the console;
- keeps the presenter active and starts the legacy display with the same
  memory;
- forwards `native_legacy_gpu_offer()` to `native_gop_gpu_offer()` when the
  presenter is active;
- stops/detaches both objects when the display start or later setup fails, so
  the CPU display path remains the fallback.

The presenter's `start()` reads `sheng-fb-gpu=1`; the final boot menu already
carries that token. The code builds into a new kernel:

- linked kernel SHA-256
  `d1b92b6ab8ae8d0ea2a87b6106837779451a631267d6e2ab6d256e98268e6a79`
  (96,059,392 bytes)
- sealed kernel SHA-256
  `28ce1e7dd4f577bf338615d359bc4bd66bfa033294303dbc68afc40cbec8a205`
- verification archive SHA-256
  `1a239fd50a63ee975d265b25816b63307bfbaa5eebbecbafe915db113ebed58e`

The previous Metal-device kernel `8c9944c4e601a2853070f843d527d69fc17bf2a85750e3d3adb60b39d603637f`
is kept at `reproduce/kernel-20261216-8c9944/`; the earlier `9e6d7144…`
kernel is at `reproduce/kernel-20261216-9e6d7144/`.

## Priming list

The 24A446 Metal-library list was generated from the already-decrypted OS and
SystemOS images used for this line:

```text
reproduce/root-out/ipsw/24A446/OS.raw.dmg        (291 .metallib paths)
reproduce/root-out/ipsw/24A446/SystemOS.raw.dmg  (7 .metallib paths, prefix /System/Cryptexes/OS)
```

The merged list is
`reproduce/gpu-addon-20261216/prime-list-24A446.txt`, 298 paths, SHA-256
`4f33c10bb0211aa5e8549021b1be6eef4e445fe1eb94a7038cfda2810264757e`.
The uke 2026-11-03 release note recorded 293 paths; this list is generated
from the current raw images and has not been asserted identical to that list.
It includes `/Applications` and `/private/var/staged_system_apps` libraries
present in the OS image.

The primed addon is
`reproduce/gpu-addon-20261216/gpuaddon-prime-20261216.bin`:

- 12,169,600 bytes, 7 files, SHA-256
  `96aa5460d0bc50050c9a23d9303e849d4e177b4f2de9543dff1b2554ecc86b95`
- adds `addons/NativeAdrenoMetal.primelist` (23,329 bytes) beside the bundle;
  the executable and Turnip are unchanged, so the owner trust bundle stays
  `cbab356113064f3faf93f7765000160a59eb5142b3c8729b6f5bdc967dc28382`.
- the plugin starts its primer 90 s after the render server opens the device.
  The K-row markers in these runs do not include a separate prime-completion
  marker, so this document does not claim a measured completion time for the
  priming pass.

## Tests

The 300 s images use the existing cycle (auto-reset, recovery log read, then
recovery left running). The twelve runs below were made at 15–18% battery with
the device reporting `Charging`; longer interactive work still needs the wall
charger.

- **Primed addon, previous kernel `8c9944…`** — package
  `cycles/gpu-metal-package4`, image `cycle-gm9-ui300.img` (SHA-256
  `5a55870404d39a175183e5d98929f3fce34cb42b1dde4dcf5b902863ac9ee038`), log
  `cycles/gpu-gm9-ui300/logs/muyu-22a4ec01`. The plugin created a device and
  the scan-out client ran (`K15` with `6700 6701 6702 6710 6711`), but the
  mode call was refused (`GPU7 R P2 ee00002d8`). No panic; recovery.
- **Primed addon, scan-out kernel `d1b92b6a…`** — package
  `cycles/gpu-metal-package5`, image `cycle-gm10-ui300.img` (SHA-256
  `0c6bdb8e697d46f5855882c37ab3102539a74282bbf86400c00ee6b3fd1f6750`), log
  `cycles/gpu-gm10-ui300/logs/muyu-226ea00d`. The final stable rows were:

  ```text
  GPU3 H108 R1 I0 F0 r87/87 ff g1 s400 G0 q18 u0
  GPU4 S cameraP0 x803 c520 f0 l3/0 g30 u0
  GPU5 M a3.2/1.2 k0 s5/0 r1 o4/0/2 n2 d00:0/103
  GPU6 K22 6713 6714 6715 6720 6730 6731 6e33
  GPU7 R PF 1/0 r0 v0/0 t17103 a17103
  ```

  Earlier rows include `GPU7 R P4 e0`, `K20`/`K21` with `6700`-`6715`, and
  the device markers `6802 6803`. `6802` is device made; `6803` is returned
  to discovery. `6710`-`6715` are the scan-out client's mode/map/presenter
  steps, `6720` its first wait, `6730` a frame offered and `6731` the GPU copy
  returned. The process list in the M row reached 103 processes; camera
  process `cameraP0` was also admitted as a plugin client. The first frame was
  offered at t=120 s and completed at t=136 s; the device was made at t=100 s,
  so the primer's 90 s delay put its first activity around t=190 s, after that
  frame. The log still
  contains MACF denial lines for the plugin's user client, but the plugin's
  own client opens succeeded (`o4/0/2`) and the device/scan-out reports are
  present. Recovery was left running.

`GPU7 R PF 1/0 r0 v0/0 t17103 a17103` means one frame served, zero failures,
result 0 (success), last-frame time 17,103 ms, and average served-frame time
17,103 ms. The frame count never advanced in that window. The observer saw no
desktop; the single frame did not lead to another swap. The CPU-display
control below is intended to tell whether the UI can reach a desktop at all
while the plugin is present and scan-out is off.

- **CPU-display control, same scan-out kernel and primed addon** — package5,
  image `cycle-gm12-cpu300.img` (SHA-256
  `1a15987f91a01ba71e723aaa9aae4b330339bc3fb7d35df7750c705c94b12790`), log
  `cycles/gpu-gm12-cpu300/logs/muyu-22ceec56`. The menu omits
  `sheng-fb-gpu=1`, so the presenter starts with `gpuMode` false and the
  display uses the CPU copy. `GPU7` therefore reports `R P2 ee00002d8` and
  there is no `PF`; this is expected for the control, not a regression. The
  plugin still created a device (`6802`/`6803`), reached `K15`, and the M row
  reached `o4/0/2 n2` with 136 processes. No panic; recovery. The log records
  `backboardd[62] caught waking the CPU 45026 times over ~31 seconds` at
  126.75 s. The observer reports no desktop in this control either; the addon
  runs are black before the Apple logo.

- **No-addon CPU baseline** — package6 baseline, image
  `cycle-gm13-base300.img` (SHA-256
  `ba637b2d9b5aa720df5194bc75e896d5cc8201df211adc0da4c91df16901f63c`), log
  `cycles/gpu-gm13-base300/logs/muyu-21ed2878`. Same scan-out kernel
  `d1b92b6a…`, no addon, no owner-trust replacement, no
  `sheng-gpu-metal`/`gpu-addon`/`sheng-fb-gpu`; only `sheng-gpu-power=9`
  (plus the baseline M6-F display/touch args). `SpringBoard` was loaded at
  91.7 s and early boot completed at 97.5 s. The GPU stayed in mode 9 with the
  C10 row and an idle ring (`rd0/d0`); there was no Metal plugin and no
  `GPU7`. No panic; recovery. The log records `SpringBoard[29] caught waking
  the CPU 45033 times over ~228 seconds` at 320.4 s. The observer reports the
  Apple logo appears, but no desktop.

- **Uke-aligned display, addon still attached** — package7, image
  `cycle-gm14-ui300.img` (SHA-256
  `77071b8fd409a77fb787e1a1c721d3009695fbd6d6e7d0a605d188f1e02d1acb`), log
  `cycles/gpu-gm14-ui300/logs/muyu-23053441`, kernel `faf1dce0…`. The
  presenter is created under the resource service (only with `sheng-fb-gpu=1`)
  and the default-surface region is seeded. The log shows
  `Muyu: default surface region=… bytes=33554432` and
  `sheng-fb: default surface … valid 1 3200x2136`, but the carried uke
  `native_legacy_default_surface_state` reads all-zero display-object fields.
  `GPU7` reached `P4 e0` but never printed `PF`; the K row offered one frame
  (`6730`) and never returned a copy (`6731`). No panic; recovery. The
  observer reports the addon screen is black, with no Apple logo.
- **No-addon + `sheng-gpu-metal=1` control** — package8 baseline, image
  `cycle-gm15-metal300.img` (SHA-256
  `c41c3b86f55d17e1a57cb2b4bebf8cfe0b8894118d4224304372c78f3cce41c2`), log
  `cycles/gpu-gm15-metal300/logs/muyu-21cc1f5a`, kernel `faf1dce0…`. No
  addon, no `sheng-fb-gpu`, no `gpu-addon`; `sheng-gpu-power=9` and
  `sheng-gpu-metal=1`. The GPU stayed in mode 9 with an idle ring, the Metal
  plugin was absent, `backboardd`'s `AGXDeviceUserClient` open was denied, and
  there was no `GPU7`. No panic; recovery. The observer's screen report for
  this control: the Apple logo and the lock screen appeared, with the lock
  screen only a few seconds before the 300 s auto-reset. This is the first UI
  stage beyond the logo in this line.
- **600 s addon CPU-display control** — package7, image
  `cycle-gm16-cpu600.img` (SHA-256
  `eb2dfb1900ab255a53ee0a7e724b28e70044c415b601b4d75743624fea1dcddc`), log
  `cycles/gpu-gm16-cpu600/logs/muyu-22f6308d`, kernel `faf1dce0…`, primed
  addon, no `sheng-fb-gpu`. The run lasted 601 s, wrote 300 slots and reached
  211 processes with icon-services user clients. `GPU7` stayed `P2 e0`
  (expected with scanout off). The new finding is
  `NativeAdreno recovery: n=1 …` at 112.5 s through `n=280 fence=290
  status=0 replay=63 flags=2 dead=4` at 631.5 s — the GPU driver repeatedly
  recovered during the whole addon run, about once per second late. No panic;
  recovery. The observer reports the screen is black, with no Apple logo.
- **No-preemption/no-DCVS addon CPU-display control** — package7, image
  `cycle-gm18-nopreempt300.img` (SHA-256
  `38abcd4a9a0e6f0e626691da6b271473a0fd7daf21d443afcab9ae9dd1713ac0`), log
  `cycles/gpu-gm18-nopreempt300/logs/muyu-22824074`, kernel `faf1dce0…`,
  primed addon, no `sheng-fb-gpu`, `sheng-gpu-preempt=0` and no dcvs. The
  300 s run had no panic and recovery, with 151 processes. `NativeAdreno
  recovery` occurred only 5 times (n=1 at 107.4 s, n=5 at 201.1 s),
  the replay counts were 0/1 and `dead=0` throughout, compared with 280
  recoveries and `dead=4` in gm16; the terminal GPU ring was idle at
  `r5b/5b`. `GPU7` stayed `P2 e0` as expected without scan-out. The
  observer reports the screen is black, with no Apple logo.

- **Addon mounted without the GPU Metal service** — package7, image
  `cycle-gm19-addon-nometal300.img` (SHA-256
  `c0f16900d53a903d84bb4f467cb5cc228eb8a78f4a0a28f0833c7d6acd25ca04`), log
  `cycles/gpu-gm19-addon-nometal300/logs/muyu-228e8301`, kernel `faf1dce0…`,
  primed addon, `gpu-addon=1`, no `sheng-gpu-metal`, no `sheng-fb-gpu`,
  `sheng-gpu-preempt=0`. The 300 s run had no panic and recovery. There were
  no `NativeAdreno recovery` events, no `GPU7`, no AGX opens, and the GPU
  stayed idle (`r8a/8a`); early boot completed at 117.0 s. The observer
  reports the Apple logo and lock screen.

- **Non-publish addon with the Metal service** — package9, image
  `cycle-gm20-nopublish300.img` (SHA-256
  `658e8ecd2a07b82c2ebf50b32413557843d797eba5acf8f2631361ccce230903`), log
  `cycles/gpu-gm20-nopublish300/logs/muyu-22a9044b`, kernel `faf1dce0…`,
  primed addon without `.publish` (6 files, 12,169,520 bytes, SHA-256
  `5c119df409c5083225a07c293767ca0ca3f6fae6ea7a74a8a73dfd490a614e5d`),
  `gpu-addon=1`, `sheng-gpu-metal=1`, `sheng-gpu-power=9`,
  `sheng-gpu-preempt=0`, no `sheng-fb-gpu`. The 300 s run had no panic and
  recovery; `NativeAdreno recovery` occurred 4 times (n=1 at 149.4 s to n=4
  at 303.2 s), with `dead=0`. The plugin's Metal bridge still reported in
  backboard (`GPU7 R backboard s34 e0 v4/4`) and cameracap (`s28 ee00002d6`),
  while `backboardd`'s `AGXDeviceUserClient` open stayed denied; early boot
  completed at 97.6 s. The observer reports the Apple logo appears but not the
  lock screen.

- **Full published-addon target, preempt/dcvs off** — package7, image
  `cycle-gm21-full600.img` (SHA-256
  `1f6c244c7d78d70c0beced5884f925bd9ef8990b329f1be5604c1ae165095182`), log
  `cycles/gpu-gm21-full600/logs/muyu-2276dd5f`, kernel `faf1dce0…`, published
  addon, `gpu-addon=1`, `sheng-gpu-metal=1`, `sheng-gpu-power=9`,
  `sheng-gpu-preempt=0`, `sheng-fb-gpu=1`, no dcvs. The 600 s run served
  `GPU7 PF 176/0 r0` (last 1457 ms, average 1504 ms) with no panic/recovery;
  `NativeAdreno recovery` was 190 times with `dead=0`. The observer reports
  black, with no Apple logo. The display offers and GPU scanout copies work;
  the GPU-rendered content is black.
- **Full target with uke GLES/Metal renderer publication** — package10, image
  `cycle-gm22-gles600.img` (SHA-256
  `520214fd170445872ea3c64f26ea69b4de0002df8b6f768acf8408d4e5aee66e`), log
  `cycles/gpu-gm22-gles600/logs/muyu-22c5e380`, kernel `43fd9479…`, published
  addon, same boot args. The kernel now sets the uke
  `IOGLESBundleName`/`IOGLESMetalBundleName = AppleMetalGLRenderer` and
  `IOGLESDefaultUseMetal` on the accelerator and attaches it to the published
  Adreno service. The 600 s run served 181 frames (`PF 181/0`), with 193
  `NativeAdreno recovery` events and `dead=0`; no panic/recovery. The observer
  reports black, with no Apple logo.

## Packaging and artifacts

- primed addon: `reproduce/gpu-addon-20261216/gpuaddon-prime-20261216.bin`
  (`96aa5460…`)
- package4 (`8c9944…` kernel, primed addon):
  - `uefi-composed.img` SHA-256
    `bdb28a0a45209ee082d610c167aa57dcd3247c5fbe442017d259e811b50261b7`
  - 300 s image SHA-256
    `5a55870404d39a175183e5d98929f3fce34cb42b1dde4dcf5b902863ac9ee038`
- package5 (`d1b92b6a…` kernel, primed addon):
  - `uefi-composed.img` SHA-256
    `dcab46fed6e335eb43ce6bae765347515d8721e2dda3b3c434a277522f94bafc`
  - 300 s image SHA-256
    `0c6bdb8e697d46f5855882c37ab3102539a74282bbf86400c00ee6b3fd1f6750`
  - 60 s image SHA-256
    `fb5cd08dc798fc83184e221310294c865c638cad45ea6cb8b8a8dca8f632069b`
    (not run in this round)
  - CPU-display 300 s control image SHA-256
    `1a15987f91a01ba71e723aaa9aae4b330339bc3fb7d35df7750c705c94b12790`
    (menu 833 bytes for `xnu`, 976 bytes for `xnu-console`)
- package6 no-addon baseline (`d1b92b6a…` kernel):
  - `uefi-composed.img` SHA-256
    `677b9fbaa49b0021040bf4be7ca6b6cda566277eec2f454e9262069d5a44da`
  - 300 s image SHA-256
    `ba637b2d9b5aa720df5194bc75e896d5cc8201df211adc0da4c91df16901f63c`
  - ADT SHA-256
    `c510a2f8d65563213fba758c0487e6b13ba37206b99f2e575af0d0e5ad782aba`
    (GMU node only), original trust cache
    `dc655bcb2ddfaea214f9ec83659b3fc8d8b658bafac2b5a004fb4179a25c89bf`,
    no addon; menu 766 bytes for `xnu`, 953 bytes for `xnu-console`
- package7 (`faf1dce0…` kernel, primed addon, uke display alignment):
  - sealed kernel SHA-256
    `ddd83d8d02728b4154ff31781adfde94d93d9169763df553aec751f004d1e6de`
  - 300 s image SHA-256
    `77071b8fd409a77fb787e1a1c721d3009695fbd6d6e7d0a605d188f1e02d1acb`
  - prepared 600 s CPU-display image (`gm16`) SHA-256
    `eb2dfb1900ab255a53ee0a7e724b28e70044c415b601b4d75743624fea1dcddc`
  - prepared 600 s GPU-scanout image (`gm17`) SHA-256
    `479e81e8dab076163c6d7c9f1eb33d608514cd7a6e0f3c8ff3b3359195f9c00c`
- package8 no-addon baseline (`faf1dce0…` kernel):
  - 300 s image SHA-256
    `c41c3b86f55d17e1a57cb2b4bebf8cfe0b8894118d4224304372c78f3cce41c2`
  - package boot (before UEFI) SHA-256
    `13e12bc779a9d672d3fda25c2b3cafd642b3ca98da3cbc3409064c91bda00c17`
- package9 non-publish addon (`faf1dce0…` kernel):
  - addon `gpuaddon-prime-nopublish-20261216.bin`, 6 files, 12,169,520 bytes,
    SHA-256
    `5c119df409c5083225a07c293767ca0ca3f6fae6ea7a74a8a73dfd490a614e5d`
  - 300 s image SHA-256
    `658e8ecd2a07b82c2ebf50b32413557843d797eba5acf8f2631361ccce230903`
- package10 (`43fd9479…` kernel, primed addon, uke GLES publication):
  - 600 s image SHA-256
    `520214fd170445872ea3c64f26ea69b4de0002df8b6f768acf8408d4e5aee66e`
- the package5 boot image before UEFI recomposition has SHA-256
  `baf1340d286e0eded45a3cf31bd64e8845313e8e550ed7eb61728daecd8304a1`;
  its menu is 848 bytes for `xnu` and 991 bytes for `xnu-console`.


## SoC identity and GPU system cache / LLCC finding

Recovery is authoritative for this device: `/sys/firmware/devicetree/base`
reports `qcom,cliffs-mtp` / `qcom,cliffs` / `qcom,mtp`, the model is
`Qualcomm Technologies, Inc. Muyu based on SM8635`, `/sys/devices/soc0`
reports `machine=CLIFFSP`, `soc_id=642` (0x282), `chip_family=0x94`,
`chip_id=SMP_PALAWAN`, and `ro.boot.product.vendor.sku=cliffs`. The
`ro.board.platform=pineapple` recovery property is not the SoC.

**The code was already Cliffs; the build wiring was not.** The 2026-12-16
correction is: `package/GpuPowerBoard.h` is byte-for-byte the uke file and its
addresses, clock/GDSC values are the uke Cliffs/SM7675 values. At feed commit
`7f857a8`, `Sm8550Platform` and `Sm7675Platform` were also byte-identical.
What was wrong was the build wiring: `build-arm-driver.py`,
`build-adreno740-kits.py` and `build-muyu-gop-legacy-27.py` included
`kits/Sm8550Platform`, and the pinned `7f857a8` feed predated the LLCC header.
However our first LLCC port also used uke's **SM7675 `cliffs7`** values, which
is a second SoC-specific mistake. The muyu DTB node
`/soc/cache-controller@25000000` says
`compatible = "qcom,cliffs-llcc", "qcom,llcc-v50"` and
`reg = <0x25000000 0x800000 0x25800000 0x200000>`. The SM8550/SM8635 Cliffs
Linux `sm8550_data` is **GPU9 / 3096 KiB fixed=0, GPUHTW11 / 512 KiB
fixed=1**, not SM7675's 3200/256 KiB. The base/broadcast addresses are the
same. The policy is corrected in `package/UkeGpuSystemCache.h` after the runs
below (the LLCC code itself was not the cause: the screen was black before
LLCC was added at all).

### LLCC port (gm23) and result

- The `sm7675` feed is now pinned to the exact uke baseline commit
  `032bcad2fd2023d5466c4ffc4a52f3883ba11bda` (uke `c7aefb9`; the lock now
  records it). `7f857a8..032bcad` adds only 26 `Sm7675Platform` files:
  `Sm7675Llcc.h` plus `remoteproc/`; no existing file changes.
- `package/UkeGpuSystemCache.h` (from uke) has LLCC base/broadcast
  `0x25000000`/`0x25800000` and default mode 2. For gm23–gm28 it used uke's
  SM7675 policy GPU slice 9 / 3200 KiB fixed=0, GPUHTW slice 11 / 256 KiB
  fixed=1; this is corrected to GPU9/3096 fixed=0 and GPUHTW11/512 fixed=1
  for the muyu DTB's `qcom,cliffs-llcc` (see below). `GpuPowerProbe.cpp` includes it
  and has uke's `gpuSystemCacheInit()` (line 1567), called from `gpuHwInit()`
  (line 1663) after `RBBM_NC_MODE_CNTL` and before the interrupt mask/SQE
  base. `sheng-gpu-llcc` is the gate (2 apply, 1 observe, 0 skip).
- The three compile scripts now read/include `kits/Sm7675Platform`. The core
  catalog still declares `Adreno740 -> Sm8550Platform`, so the worked build
  command also passes `--local-module kit:Sm8550Platform=<sm8550 kit>` to
  satisfy the catalog/preflight; no compiled source reads that path any more.
  The new kit itself must be passed as
  `--local-module kit:Sm7675Platform=<...-e2a62518/kits/Sm7675Platform>`.
- Linked kernel `a3701298a435475eb0e469660877e5b24e1a81ad772b60eee541036f3e323f16`;
  sealed kernel `c26313fbfec8740279e7b786928440cb461db1aeafe47657793137267c5fe2be`.
  Verification rc=0 and the kernel carries the `UKE GPU LLCC` strings.
- package11 `uefi-composed.img` `88adabc5bec6b75db7ea9a4acf1e64ce0b25be6a66fcbebb5a103e90ca6ea161`;
  gm23 image `cycle-gm23-llcc600.img`
  `22f9733508bc6e2bea1df77e253e6659779eac54d1e6c51734afefa7617addf6`.
- gm23 (log `muyu-228416e5`): 601 s, 300 rounds, `GPU7 R PF 166/0`, 172
  `NativeAdreno recovery`, `dead=0`, no panic. LLCC logs:

  ```text
  [   40.290239]: UKE GPU LLCC: mode=2 result=0 step=5 banks=4 init=3 activate=3 polls=2 failed=0/0 got=0 expected=0
  [   40.305042]: UKE GPU LLCC: gpu9 active=0>f attr=0/0/0 htw11 active=0>f attr=0/0/0
  [   40.319152]: UKE GPU LLCC: gbif0=0>2500 gbif1=0>1294a529
  [  108.589211]: UKE GPU LLCC: mode=2 result=0 step=5 banks=4 init=0 activate=0 polls=0 failed=0/0 got=0 expected=0
  [  108.757555]: UKE GPU LLCC: gpu9 active=f>f attr=0/32000010/3fff htw11 active=f>f attr=0/4000018/3fff
  ```

  This has uke's exact success shape for its `0394BE26` candidate. The first
  apply initializes and activates both slices and routes both GBIF sides;
  later hw_init/restarts see both active and reuse them. It proves the LLCC
  register path works, but these gm23–gm28 runs used the SM7675
  `cliffs7` capacity values; the corrected Cliffs 3096/512 policy is built in
  the kernel after these runs.
- gm23b (log `muyu-22957c85`) was manually reset early at uptime 371 s after
  the observer reported the screen was black from boot, with no Apple logo.
  The LLCC port is therefore correct but is not the cause of the black GPU UI.

The accepted uke boot arguments include `sheng-fb-bgra=1`; none of gm1–gm23
carried it. In the supplied AdrenoMetal `854f99a` plugin this sets
`TU_DEBUG=sysmem,nocb` and, in backboardd, patches the 24A446
`framebuffer_pixel_format` branch so the render server uses the plain 8-bit
BGRA framebuffer this display path provides. gm24 adds only that arg to the
gm23 image:  `cycle-gm24-bgra600.img`
(`706c1be60e4250cc991739142368c0420d09a9ab1916a5f102fb7df80e95f08b`).

- The first gm24 boot was manually reset at uptime 289 s; its log
  (`muyu-22d26412`) shows the `6e42` BGRA branch patch in 98 slot records but
  no `GPU7 R PF` yet. First PF needs 333–357 s, so this was not a completed
  screen observation.
- The repeat gm24b (`muyu-225fb8e1`) ran 600 s. `6e42` appears 21 times in
  the final slot file, `GPU7 R PF 176/0`, 187 recoveries, `dead=0`, no panic.
  First PF was at t=357 s (`GPU7 R PF 11/0 r0 v4/1600`). The observer reports
  the screen is still black with no logo or UI. BGRA alone is therefore not
  sufficient.
- gm25 (`cycle-gm25-fulla600.img`
  `6ab8c35591f9316358c997acfa624b08c1e9051696a2c9e020df1aeb854da887`) adds
  the remaining accepted uke GPU args: `sheng-gpu-preempt=2` and
  `sheng-gpu-dcvs=1` (plus `sheng-fb-bgra=1` and `sheng-fb-gpu=1`, dropping
  only `muyu-s0-diag=1` to stay at 992 bytes). This tests whether the
  accepted two-ring preemption/DCVS path, rather than preempt=0 at the
  220 MHz boot vote, is what lets the Metal frontend present.
- gm25 (`muyu-22a1bce2`) ran 600 s: `GPU7 R PF 181/0`, first PF at t=345 s,
  191 recoveries, `dead=4`, no panic. The observer reports black/no logo
  again. Matching the accepted GPU boot args alone is not enough. The DCVS
  tables are also still uke's 9-level values (`kGpuMHz[9]`, top index 8), while
  muyu's board OPP has 12 entries (`0` plus 255…1100 MHz, index 11); the
  governor therefore tops out at the wrong index/frequency. Separately,
  `sheng-smp=0` in our menu is stale: the current ArmCpu parses `smp` (not
  `sheng-smp`), so all gm runs have been single-core, while accepted uke was
  SMP. gm26 (`cycle-gm26-smp600.img`
  `681f6ed18ea7dcb068074239380e184d1899e7cf42da5531a7c0c774512c1f3d`) adds
  `smp=1 armcpu-spi-ipi=1` to gm25 and drops only touch/diagnostic args to
  fit the 1000-byte limit.
- gm26 (`muyu-22e5dd97`) brought all eight CPUs online (CPU 1–7
  `arm_cpu_init(): cpu N online` at 27.196 s), no panic, and ran 601 s. It
  served `GPU7 R PF 301/0`; first PF moved from 345 s to **78 s** (slot 39),
  average 1530 ms, but 305 recoveries remained (`dead=4`). The observer
  reports the screen is still completely black with no logo. SMP removes the
  long startup delay but does not fix rendering.
- The accepted uke board also carries five `[payload] text_fixups` entries
  for `dyld_shared_cache_arm64e.01` (24A446). They re-attach
  `SWContext::create_surface_from_iosurface`'s result to the original
  `Context::track_surface` before `push_surface`; our board has no
  `text_fixups` at all. This is the next accepted-baseline difference to
  check (with `native-text-fixup.patch` already in the active XNU series).
- Added those five entries to `board.toml`; all five original-byte guards
  match this image's shared cache. `prepare-muyu-s0-observe.py --text-fixups`
  adds them to `/chosen/text-fixups` in the payload ADT. gm27/package12
  (`cycle-gm27-textfix420.img`
  `6b58ceed2d8cf4a08fa097a6ed81abd4e1230e8abd57c4c422a70fa4359b1b65`)
  ran 421 s on SMP with the accepted GPU args: `PF 181/0`, first PF at
  t=134 s, 188 recoveries, `dead=4`, no panic. The log shows the four wrapper
  fixups at `0x43ef484/494/4a4/4b4` applied; the entry fixup at `0x42c8718`
  never ran (that page was not faulted). The screen was still black/no logo.
  The SWContext track-surface fix therefore did not change the symptom.
- At this point our `GpuPowerProbe.cpp` differs from the accepted uke
  `c7aefb9` file only by three later additions: `UkeGlesDiscovery.h` +
  `ukePublishGlesRenderer`, attaching the accelerator to
  `native_adreno_published_service()` instead of `IOService::getPlatform()`,
  and the LLCC port. The first two came from later uke work, not the accepted
  baseline; the next controlled test removes them (LLCC stays) now that
  BGRA/SMP are present.
- gm28 removes both later additions and goes back to accepted `c7aefb9`'s
  accelerator publication (attached to platform, no GLES properties), keeping
  LLCC, BGRA, SMP and the accepted GPU args. Kernel: linked
  `b8eb03b49c93020782c26af0e79f6e5c0f1018344b7c860c67e78f8e954cd5ea`,
  sealed `d68ebbfde41e2a25f227507a8108ff4198bb6b7d8fd90b8f60de4df857d1f232`;
  image `cycle-gm28-c7attach420.img`
  `78bf857746934959d132cacf795ad4935c406485a8cf682b0a987f2e81fc9837`.
  Run (`muyu-225b91b1`): 421 s, `PF 181/0`, first PF at 80 s, 187 recoveries,
  `dead=4`, no panic. The four text-fixup wrappers applied again. The
  observer reports the screen is still black with no logo. Reverting that
  publication choice did not help.
- Next diagnostic: keep the addon, `.publish`, Metal service, SMP, BGRA and
  accepted args but **omit `sheng-fb-gpu=1`** so the display uses its CPU copy
  path while QuartzCore still renders through the native Metal device. If the
  UI appears, rendering works and the GPU scanout copy is at fault; if it is
  still black, the GPU compositor/render path is at fault. Per the user,
  future cycles use 390 s.
- gm29 was that CPU-display control: image
  `cycle-gm29-cpudisplay390.img`
  `f0191305e4ceb0d1fb6f0613b96c2666cd391ef3d3d635432958b407f7eb358a`.
  With `sheng-fb-gpu` omitted, `muyu-display-trace=1` logged
  `Muyu display: swap 1 accepted=1 reason=0` at 100 s and
  `transfer 1 status=0x0 bytes=27340800`; swaps 2–4 were also accepted and
  transferred. The observer (`gm29b`, log `muyu-2299d618`) manually reset at
  uptime 132 s after seeing nothing; by then swaps 1 and 2 (103.0/104.6 s) had
  both been accepted and their CPU copies completed. The CPU display path is
  therefore working but the source surface content is already black — the
  fault is in the GPU compositor/render path, not in the GPU scanout copy.
- LLCC capacity correction: after the gm23–gm29 runs, the device DTB's
  `qcom,cliffs-llcc` (not `cliffs7`) was checked against Linux
  `sm8550_data`. The policy in `package/UkeGpuSystemCache.h` is now
  GPU9/3096 fixed=0, GPUHTW11/512 fixed=1. The resulting kernel linked
  `942663dd7c2ea1c8001049c546b182ce9cc73f5497ce9530b93ae683e45170bb`,
  sealed `bd5680565f90ba27701b1fb49c2c7b9a508fbcabb91b2541b66985a9c3a0d953`;
  verification rc=0. package14/gm30
  (`cycle-gm30-cliffsllcc390.img`
  `3596fdb1f27ec8f64a3c69c344c2c74b74ff6d3c76f04b4144c32b46f350a270`)
  tests it with SMP, BGRA, accepted args, text fixups and the c7 accelerator
  publication.
- gm30 (`muyu-226ef7aa`) ran 391 s. The corrected LLCC policy applied:
  `gpu9 attr 0x30600010`, `htw11 attr 0x8000018` (3096/512 KiB);
  `GPU7 R PF 166/0`, first PF 72 s, 172 recoveries, no panic. The observer
  reports the screen is still black with no logo/UI. LLCC capacity is
  therefore not the black-content cause either.
- Next: the default `sheng-gpu-zap` is 4 (load the 463ba9b7 muyu zap, do the
  secure-mode exit). The `Z` row is boot-progress slot 2 and is not copied by
  `BootLog` (which stores slots 4–7), so the last runs cannot show whether the
  muyu zap succeeded. gm31 uses the corrected LLCC kernel and the same accepted
  args plus `sheng-gpu-zap=0` (skip ZAP/secure-mode), image
  `cycle-gm31-zap0-350.img`
  `0021e49f8bf5e91a8fcb2ebca302ecc06df9753348ba58718c824d21fdbb37c6`.
  Per the user, cycles are now 350 s.
- gm31 (`muyu-22b1cb2e`) ran 351 s with `sheng-gpu-zap=0`:
  `GPU7 R PF 206/0`, first PF 78 s, 425 recoveries, `dead=4`, no panic;
  LLCC still reports the corrected 3096/512 values. The verification changed
  from `v4/1600` to `v4/0` (the first four scanout rows now match their source
  surface exactly), but the observer reports the screen is still black with
  no logo. Skipping ZAP did not produce a UI and made recovery worse, so the
  default `sheng-gpu-zap=4` remains. (The muyu zap ELF is 12088 file bytes
  but its loadable range is only 0x1000, inside the 0x2000 DT
  `gpu_microcode_region`; the earlier size alarm was a false start.) The
  remaining `Z` result is still not persisted.

### Diagnostic-gated success (gm32)

- The kernel now also includes uke's `BootDiagExport.c` (compiled with the BSD
  kernel record and added to `libBravearkLastLog.a`), and the probe logs
  `MUYU GPU ZAP: stage=...`. Linked kernel
  `9425e39272e91776fab23db8ed1fcb4e8e7a6260484516d15b0acede94879071`,
  sealed `11112e14f844c0f49171380ecfef5d98fcb5a1ac545b0708764fb44f1c460c40`.
  Package15/gm32 image `cycle-gm32-diag350.img`
  `a34f65804182c1bdb5492e6c03ae46cd162884cb4308e048b3a2907cc25172ea`.
- gm32 (`muyu-22804277`, 351 s) uses the accepted corrected-LLCC kernel with
  SMP, BGRA, accepted GPU args and text fixups, plus
  `sheng-diag=1 log-gpu=1 sheng-diag-export=300` (and without
  `muyu-display-trace` / `muyu-panic-console`). Result: `GPU7 R PF 4296/0`,
  first PF at 134 s, average 36 ms per frame, and only **2** `NativeAdreno
  recovery` lines (98.8 s and 99.8 s, both status=0, replay=1/0) instead of
  172–425. `dead=4`, no panic. The observer reports the **lock screen** is
  visible (near the end of the 350 s window). The probe's new log line shows
  `MUYU GPU ZAP: stage=9 limit=4 init=0 mem=0 auth=0 secure=0`, so the
  default ZAP path did complete.
- `sheng-diag-export=300` did not produce a diag region (`diag_bytes=0`); the
  frame trace/pipeline journal capture is not yet available, but the screen
  itself proves the GPU renderer works when diagnostics are on.
- gm33 isolates `sheng-diag=1` (same image without `log-gpu=1`), to find
  which diagnostic flag suppresses the recovery loop before making a stable
  fix.
- gm33 (`muyu-227f1fa3`, 351 s, image
  `9316fe3c644eeff2845829f6ca198efb6e8adcf824072642d7c2740ed4d9f89b`) kept
  `sheng-diag=1` but **not** `log-gpu=1`: `GPU7 R PF 136/0`, first PF 78 s,
  141 recoveries, `dead=4`, no panic — the same black-run shape as gm30.
  There was no observer report for this run. `sheng-diag=1` alone therefore
  does not suppress the recovery loop; the gm32 success must depend on
  `log-gpu=1` (possibly together with `sheng-diag`). Next: isolate
  `log-gpu=1` alone and then find which log-gated behavior (NSLog/journal
  path) avoids the hang. The work was paused at the user's request on
  2026-12-17 08:06 after gm33; the device is in recovery, 16% charging.
- gm34 (`muyu-2272a164`, image
  `2f7e6f7f39f87afdfd87cda450f36ef93a4b3ac94e649e26fecdc87be918aa68`,
  350 s) kept only `log-gpu=1`: `PF 136/0`, first PF 132 s, 144 recoveries,
  `dead=4`. So `log-gpu=1` alone is not enough either.
- gm35 (`muyu-22caf581`, image
  `a9a07cd4866581b5ce9e64ad76ff4836cd3638c662760e7a888e124935217a90`,
  351 s) kept `sheng-diag=1 log-gpu=1` but dropped
  `sheng-diag-export=300`: `PF 4281/0`, first PF 138 s, only 2 recoveries
  (102.8/103.8 s), `dead=4`, no panic. The observer saw the Apple logo and
  lock screen and did not manually reset. This was taken as evidence that
  the pair of diagnostic flags was enough; **that conclusion was withdrawn
  by gm49 (below)**, which repeated the exact same gm35 image and failed.
  The export step was not involved in this one success.
- Why gm35 touch had no response: base package15 menu carries
  `muyu-touch-drv=1` and `muyu-touch-latency=1`, but the postprocess used for
  gm32–gm35 dropped `muyu-touch-drv` (copied from the black-screen baseline),
  so the touch pump (`TouchProbeMuyu.cpp`) never started and there are no
  `TOUCH` lines in the log. gm36
  (`cycle-gm36-touch350.img`
  `7fd5d2e038019ac59e4d0f22990e964bace48975026b51c0b1ad5ce0d2617d6b`,
  args 910/979 bytes) restores only `muyu-touch-drv=1` with the successful
  diag pair; `muyu-touch-latency=1` remains dropped (not the driver).
- gm36/gm36b (same image `7fd5d2e0…`, no display-trace) both returned to
  fastboot early, at uptime_s 48 and 84 (kernel time ~78/114 s), with no
  `GPU7 R PF` and no HID/touch log. They did not reach the success window, so
  touch was not tested. This early reset occurred twice only with touch-drv
  restored (not with gm35); cause unresolved.
- gm37 (image `d851bb6d…`, 351 s) kept both diag flags and added
  `muyu-touch-drv=1 muyu-display-trace=1`: `PF 136/0`, 145 recoveries. But
  touch did start: `MuyuButtonsHID ... start` at 103.4 s and
  `AppleUserHIDEventDriver ... Muyu Novatek touchscreen usagePage 13 usage 4`
  at 104.9 s. The success diag pair and the touch path conflict.
- gm38 (image `95b8390b…`, 351 s) adds only `muyu-display-trace=1` to the
  successful gm35 config (no touch): `PF 136/0`, 146 recoveries. So
  display-trace alone restores the recovery loop with the diag pair.
- The touch worker waits for `logoStatusFrames`, which only incremented inside
  `if (displayTrace)`. Patched `native_legacy_transfer_observed` to increment
  `logoStatusFrames` on every successful transfer, outside the displayTrace
  block. New kernel linked
  `50b1a150433921bf2db3b676b31a3a39ed92900100ebfa9742749374f67eb0d5`,
  sealed `91e40b90a9d03451322a9d1513da73cc88e0983906f8e7deb73d2e3bb4e20691`,
  verification rc=0; package16/gm39
  (`cycle-gm39-touchframe350.img`
  `77045f929c1a77ab2a2fe694f6b92604c8ca19f9e3585d1234f05b2e0e1bc77f`)
  has the diag pair + touch-drv and **no** display-trace.
- gm39 (`muyu-22ae5560`, 351 s) started touch (HID at 101.4–103.8 s), but
  recovery came back to 143 and result is `PF 136/0`. The touch worker/HID
  start was initially blamed, but gm43 below shows the tiny frame-counter
  code change alone also loses the gm35 success, so this attribution was
  premature.
- gm40 (`muyu-22781b4e`, image
  `23a9956f9e113ec3346111ed6cf64cdb81634786d45a243c490e9fb1f10e9515`,
  351 s) is that preemption-off control: `PF 136/0`, 142 recoveries
  (`dead=0` now instead of 4), HID created at 103.7 s. Preemption is involved
  in the counters but disabling it did not stop the loop. Work stopped at
  the user's request on 2026-12-17 ~09:15; device is in recovery.
- gm41 (`muyu-22af37c8`, image
  `2c715c5c68752ee23e3e79553c5664f28f81043c4e2ec8df505f03707426b372`,
  351 s) adds `sheng-gpu-perf=8` to force the initial GPU OPP to index 8
  (900 MHz): `PF 136/0`, 142 recoveries; HID appeared at 101.6 s. Initial
  low GPU frequency is not the cause.
- gm42 (image
  `bab8a23df3308a905ca38c675146227ca2926fa9e2cfbd88f2b51e995aea7e44`,
  351 s) adds a `muyu-touch-delay=30` sleep after the first frame before
  startHid (new kernel with the delay in `Buttons27.cpp`: linked
  `70cd4788…`, sealed `190539f9…`, package17). HID appeared at 131.55 s,
  but recovery began at **97.3 s** and ended at 141; `PF 131/0`. Waiting
  30 s after the first frame therefore doesn't help. `sheng-gpu-perf=8`
  also didn't help.
- gm43 (`muyu-229e7844`, image
  `54450f55664574920caca10d7af6ee881dbd52083510bb6ecb799b1dc781c120`,
  351 s) is the new-kernel control: package17 kernel + gm35 diag pair but
  **no touch**. It failed too: `PF 131/0`, 140 recoveries. So the success
  was lost by the frame-counter/`touch-delay` code change (or its layout
  timing), not proven to be caused by touch. This makes the gm35 success
  look even more timing-sensitive.
- gm44 (`muyu-227d4a8d`, image
  `4c4923f298457ef44332fb17368d4b3445a8aade53189fb466c96fe25c03511e`,
  351 s) sets `sheng-gpu-dcvs=0` + `sheng-gpu-perf=8` (constant 900 MHz
  initial vote) with diag pair + touch: `PF 136/0`, 140 recoveries. A
  constant high frequency does not fix it either. NVT driver was fully
  pumping (21000 frames/0 contacts/0 published) by 368 s.
- Next we test a concrete upstream fix instead of more timing flags:
  Adreno740 `87371ec` ("count the BV thread's progress as GPU progress")
  makes `madeProgress()` include the visibility thread's CP_BV registers;
  under concurrent binning BR waits for BV, so BR-only progress can be
  static while the GPU is working and hangcheck would recover a live GPU.
  Minimally backported into worktree `reference/NativeAdreno-bvfix`
  (`bvProgressState` in Ring.cpp/.h + `last_bv_[5]` + madeProgress).
  Kernel linked
  `1f0a4a8251e86ea2d0fd6bc9c894f52ee4981e2109564016bad8ad18e0a28fd5`,
  sealed `910720bf…`, verification rc=0. package18/gm45
  (`cycle-gm45-bvfix-touch-nodiag350.img`
  `60c88b9b9504115f5ee9fae746b4ab3a05e66a140040b74d0d8cec5c0360788c`)
  uses the BV fix with touch, **without** the diag pair, to see whether the
  real hangcheck false-positive fix makes the clean config work.
- gm45 (`muyu-2294e8ee`, 351 s): `PF 136/0`, 141 recoveries, HID at 105.8 s.
  The BV-progress fix alone is not enough. Next gm46 adds the diag pair back
  on the same kernel (`cycle-gm46-bvfix-diagpair-touch350.img`
  `bacafd087f9a365d11fbdeba4bbd46a7f67c6198a69b762fa3574eff19624bb0`).
- gm46 (`muyu-22767749`, 351 s) had the BV fix + diag pair + touch:
  `PF 136/0`, 142 recoveries, HID at 102.9 s. The BV-progress fix does not
  change the outcome either.
- To stay closest to the one known-good binary (9425 kernel, gm35), we
  dropped the BV backport, the touch delay and the unconditional
  `logoStatusFrames` increment. Instead `muyu_touch27_display_frames()`
  now falls back to the always-incremented `native_legacy_transfer_calls`
  when `logoStatusFrames` stays zero (no displayTrace). This leaves the
  transfer hot path as in gm35. Kernel linked
  `cc1cca92c4140ad316c36e1953ffe15d8a67637fa6b2546f0dfc89ebd39799d9`,
  sealed `6e3fae0e3ebe219969e58f5e147c54dead43be99b6d5c05d9d3c5df4d304f8e1`;
  package19/gm47
  (`cycle-gm47-transfersignal350.img`
  `84ca518e7e55e1bdcbe9a96fb3c4d318204dcb2960fe70f51da20d2a7523f903`)
  uses diag pair + touch, no displayTrace.
- gm47 (`muyu-22601394`, 351 s) still failed: `PF 136/0`, 142 recoveries,
  HID at 104.1 s. Since this source differs from gm35 only in a function
  called by the touch worker, gm48 is the no-touch control: same kernel and
  diag pair, no `muyu-touch-drv`.
- gm47 and gm48 both failed, and **gm49 re-ran the exact original gm35 image
  (`a9a07cd4…`) unchanged: `PF 136/0`, 143 recoveries**. The gm32/gm35 lock
  screen was therefore **not reproducible**. The earlier claim that the
  diag pair "sufficed" is withdrawn: that success was a transient timing or
  scheduling lottery, not a code-level fix. Treat any single success as
  unproven. A structural fix is required; the small-code/layout sensitivity
  (gm43/gm48) points at a race or threshold, not at the diagnostic flags.
- gm50 (image
  `5e8a69d532d46c37a4ac5943d7c77cc97009d13d2af3251f09f3c8ca12faddfc`,
  `sheng-gpu-wc=0`, no diag, no touch): returned to fastboot at uptime 84 s,
  no PF. This early reset is therefore not tied to touch (it also occurred
  with gm36/gm36b). The cause is unresolved; the run is inconclusive for
  the write-combine effect.
- gm51 (image
  `2b5fb677292f440e07a43315ef6fa23aa370929a7a6c8bfac1f28c50c5254b0c`)
  additionally disables `com.apple.cameracaptured` via `sheng-disable-jobs`
  (uke's later lite list notes it as a persistent GPU client with no camera
  backend). Log confirms `cameracaptured` went to zero, but gm51 still gave
  `PF 141/0`, 145 recoveries. Not sufficient.
- gm52 applies the other concrete post-acceptance fix from uke `b56f08a`:
  skip `selfProbe()`'s SGI 1..15 injection when `armcpu-spi-ipi=1`, and move
  `native_adreno_preempt_irq` from direct call in the interrupt handler to a
  high-priority thread call. Both relevant symbols are linked in our kernel
  (`armcpu_sgi_selfprobe`, `native_adreno_preempt_irq`). Test is a clean
  config (no diag, no touch); if it restores stable GPU operation we can
  re-add touch.
- gm52 (`muyu-22c0e70e`, 351 s) with both b56 fixes: `PF 131/0`, 138
  recoveries. cameracaptured=0 again. The fix doesn't solve it. Next test
  disables the hangcheck/recovery path itself (diagnostic boot arg) to see
  whether the GPU is actually hung or merely slow and being reset too early.
- gm53 (image
  `42e37dc8adc6ddb500a520111e67e2b3e3dd93d4232701d96b9a245ef5f435ab`,
  351 s) adds `sheng-gpu-no-hangcheck=1` with the new driver switch that
  skips the hangcheck body: **0 recoveries and 0 `GPU7 R PF`**, GPU3 row
  `H336 R800005 r47/6b b47 i28000/0 j0 v28000/0`. So the GPU is truly
  stalled in the command stream, not merely slow; hangcheck is correctly
  detecting a real hang. Next: compile-test Adreno740 at uke's current pin
  `712b83d` (includes the Nov 11 fence-wake, BV progress, ring-switch and
  recovery fixes) against our probe.

- gm55 (image `c6debe0b…`) added a guilty-job diagnostic to
  `NativeAdrenoSubmit::recover()` (owner/ring/priority/words/replays/fence/
  level/context and the first eight IB words). All 141 recoveries had
  **owner=61, ring=0, prio=0**; the logs identify PID 61 as **backboardd**,
  the render server. The guilty IBs are small (12-180 words) and vary
  (`70bf8003 ...` indirect-buffer style). So the hang is on backboardd's
  normal Metal command stream, not a stray background GPU client. The
  diagnostic patch is `patches/adreno740/0003-guilty-job-log.patch`.
- gm56 repeats gm50's `sheng-gpu-wc=0` image (its first run early-reset at
  84 s) to get a conclusive answer on the write-combine hypothesis.

## Remaining

- The full target now serves frames (`gm21` 176, `gm22` 181) but the GPU UI
  content is black. The `.publish` marker and native Metal device are working;
  the missing uke GLES renderer publication was added in `gm22` and its screen
  report is black/no logo. The LLCC port is now confirmed active with uke's
  exact success values (gm23) and did not change the screen. The accepted uke
  boot args include `sheng-fb-bgra=1`, which gm1–gm23 never carried; gm24
  adds it (the plugin's sysmem/nocb render plus the backboardd BGRA
  framebuffer branch). The remaining probe differences (interrupt hooks,
  `sheng-gpu-metal=2`, `ukeClassBegin/End`) are later uke work and were not
  part of the accepted `c7aefb9` baseline.
- Exercise user interaction (touch/drag/open an app) with the scan-out
  presenter kernel. A changing screen must increase `PF`'s frame counter; if
  it does not, isolate whether the single frame is a static-screen effect or a
  swap-completion stall.
- Re-measure the first-frame latency (17.103 s here) and subsequent frame
  pacing. The first frame preceded the primer's 90 s start, so the primelist
  cannot explain that 17 s; the later primer/load may still affect whether the
  desktop progresses. A no-prime build or a disabled-primer variant would be
  needed to isolate that second question.
- The earlier `GPU7` report repeats every slot because the diagnostic field
  persists; read the frame counter, not the number of repeated lines.
- Run longer/interactive tests with the wall charger; the battery was 15–18%
  during the nine 300 s and three 600 s runs recorded here.

### Latest uke Adreno stack (gm54)

- We tried coherent uke pins Adreno740 `712b83d` + AdrenoMetal `68c292a`
  against the current probe.  The first build failed because the new class
  uses `NATIVE_ACCELERATOR_BASE`, absent from our old AdrenoMetal header, and
  the include `../AdrenoMetal` resolved through the Adreno740 worktree's
  parent to the old checkout.  Checking reference/AdrenoMetal out at 68c292a
  fixed the include.
- The next link lacked `iokit_physical_descriptor_close_notify`, introduced
  by uke's XNU `gpupool-device-pager-close.patch`.  It applied cleanly to our
  XNU tree; copied to `patches/xnu-27/zzzzzz-muyu-gpupool-device-pager-close.patch`
  and appended to `patches/xnu-27/series`.
- Build then passed (`linked c6ba4317…`, sealed `1c19d13c…`, package22).
- gm54 (first boot) returned to fastboot at uptime_s 24 (kernel ~54 s), no
  PF; only `NativeAdreno: external preflight enabled after GPU publication`.
  gm54b re-ran the same image for 351 s: `PF 131/0`, 138 recoveries,
  cameracaptured=0. The new driver is active (external-preflight log line)
  but still hangs.  So the Nov11+ Adreno fixes did not cure this device.

### gm56/gm57

- gm56 repeated the exact gm50 `sheng-gpu-wc=0` image: early-reset again at
  uptime 84 s (no PF). Two for two: `sheng-gpu-wc=0` reproducibly triggers
  the early reset; it is not safe to use and could not test the hang.
- gm57 uses the latest 712b83d driver + 68c292a AdrenoMetal again, now with
  the missing board integration from uke's post-b56 GpuPowerProbe:
  `gpuIrq()` calls `native_adreno_gpu_interrupt(status)` so the driver's
  fence-wake completion pass actually receives GPU interrupts. Without
  this, a new driver falls back to polling; this is the intended uke path.
  build: linked `2bd64a40…`, sealed `8f859a6d…`; image
  `cycle-gm57-adreno712-irq-clean350.img`
  `4e2021d91934805f846272a403e774bf1c6253893a50d94ed869e8e7818a3e92`.

### gm57/gm58 and post-run checks

- gm57 (latest Adreno740 712b83d + AdrenoMetal 68c292a + XNU gpupool
  close-notify) also wires `native_adreno_gpu_interrupt(status)` from
  `gpuIrq()` to the driver's fence-wake completion pass (the actual
  post-b56 board integration). Result: `PF 131/0`, 135 recoveries, so the
  new completion path does not fix the hang either.
- Compared official `UniXNU-sm8635-common` `Sm8635Platform` with the
  `Sm7675Platform` kit we use: files are byte-identical after ignoring
  CRLF vs LF (the SM8635 repo snapshot just has CRLF).  So the kit
  operations were not wrong.
- gm58 tried `sheng-data-persist=2` to remove the repeating first-boot
  Data-migration load: the kernel log says `NativeRamBlock: the persistent
  store holds no Data of this seed (header 1); kept, Data runs from the
  seed: use Install and boot to start it over`, and the boot early-reset at
  uptime 36 s.  Persistent Data needs the Install path; the boot arg alone
  cannot be evaluated this way.
- After the tests the AdrenoMetal reference checkout was restored from
  68c292a to the accepted 854f99a; the repo patches and GpuPowerProbe
  compatibility changes remain committed.  Device is in recovery.

### Recovery kgsl hardware read; ACV BCM and ACD/IFPC

- In recovery (Android 6.1 kernel) `/sys/class/kgsl` is not present by default.
  `mount -t debugfs none /tmp/dbg` works, then
  `insmod /vendor/lib/modules/msm_kgsl.ko` loads the stock driver and exposes
  `/sys/class/kgsl/kgsl-3d0` plus `/tmp/dbg/kgsl/kgsl-3d0`.
- Live stock kgsl values: `gpu_model=Adreno735`; 11 OPPs
  `1100 1000 950 900 835 736 684 633 500 353 255` MHz; `default_pwrlevel=10`;
  `preemption=1`, `ifpc=1`, `hwcg=1`, `l3_vote=1`, `acd=1`; `gpu_llc_slice_enable=1`,
  `gpuhtw_llc_slice_enable=1`; `num_pwrlevels=11`; `temp=20900` (20.9 C);
  rate `gpuclk=255000000` when idle.
- Peridot SM8635 `gmu-votes.json` has ACV `perfmode_kbps=10687500`, uke A732 has
  16500000, but our hardcoded muyu BCM policy had ACV **0**.  Fixed both the
  generator and the recorded `muyu-gpu27-inputs.json`.  Generated
  `ShengGmuVotesSource.h` confirmed `{... .perfmode_kbps=10687500}`.
- gm59 with ACV 10687500: `PF 121/0`, 127 recoveries — still hangs.
- The active GpuPowerProbe zeroes `gVoteInputs` and never set `enable_acd` /
  `enable_ifpc`; the stock Android kgsl has both 1.  Added optional
  `sheng-gpu-acd=1` and `sheng-gpu-ifpc=1` boot args after command-DB parsing
  (written into `gVoteInputs` before ShengGmuBuildStartup). gm60 enables both.
- `native_adreno_gpu_interrupt` needed a **weak definition**, not `weak_import`
  (static Mach-O link still failed). GpuPowerProbe now carries an empty weak
  stub so the accepted driver links; a newer driver's strong symbol wins.

### gm61/gm62 (ACD/IFPC isolation) and stock preemption level

- gm61 (ACD only, ACV 10687500): `PF 121/0`, 128 recoveries.
- gm62 (IFPC only): returned to fastboot at uptime_s 84 with no PF (early reset).
- Stock kgsl debugfs `/sys/kernel/debug/kgsl/kgsl-3d0/preemption` shows
  `preempt_level=1`, `skipsaverestore=1`, `usesgmem=1`.  We always passed
  `sheng-gpu-preempt=2` (uke acceptance); that makes the normal-priority
  queue take the second ring.  We never tried level 1.  gm63 sets
  `sheng-gpu-preempt=1` on the same clean config.
- Other stock debugfs: `ifpc_hyst=5760`, `acd_calibrate=0`, `active_cnt=0`,
  globals only a memstore line.

- gm63 (`sheng-gpu-preempt=1`, no ACD/IFPC, ACV 10687500): `PF 121/0`,
  129 recoveries.  It changes the recovery record to `dead=0` and all
  guilty info to ring0 (with preempt=2: ring1 and dead=4), but still hangs;
  both rings fail, so not preemption-specific.  Also reinterpret the early
  resets (gm54/58/62, 24-84 s) as a general ~10% event, not proof that the
  wc=0 setting is deterministically bad; gm64 repeats the wc=0 image.

### gm64/gm65: sheng-gpu-wc=0 success with lock screen and touch

- gm64 repeated the gm50 image (package19, boot arg `sheng-gpu-wc=0`, no
  touch) at 330 s: **PF 4386/0, 0 NativeAdreno recovery**.  The user saw the
  lock screen.  This is the first zero-recovery run and contradicts the
  earlier conclusion that wc=0 was deterministically bad (gm50/gm56 had
  early resets at uptime 84 s; early resets are a separate, ~10% event).
- gm65 used the same package19 image and exact args, plus
  `muyu-touch-drv=1` (and wc=0): **PF 1326/0, 0 recovery**.  The user saw
  the lock screen and confirmed touch works.  `NativeAdreno` log:
  `NATIVE-NVT frames=21000 contacts=3212 published=3212 errors=0
  hid=2838 sink=1`; HID usagePage 13 usage 4 created at ~106 s, NVT
  started ~152 s.
- The sequence now points to the write-combine setting, not ACD/IFPC/ACV
  or preemption, as the stabilizer: standard configs have 127-146
  recoveries per 330 s; two consecutive wc=0 runs have none.  More repeats
  are still needed to prove reliability.
- The passcode page is the known first-install Data seed prompt documented
  in `SMP-S0-ACCEPTANCE.md` / `HANDOFF-2026-12-11.md` (data seed
  `7c5ba788…`, skip_setup), not a rendering regression. Per policy, auth is
  not guessed, cleared or bypassed; only the owner can enter it. Desktop
  work requires a password known to the owner (or a separate normal setup
  seed).  Winning images: gm64 `5e8a69d5…`, gm65 `ccd9ff39…`
  (both `gpu-metal-package19-transfersignal`, kernel 01874be8…).

### gm66: current-source confirmation; WC off becomes default

- gm66 used the current source build (package26: ACV 10687500, b56 fixes,
  weak interrupt stub, GpuPowerProbe ACD/IFPC boot args available but off)
  with `sheng-gpu-wc=0` + `muyu-touch-drv=1`: **PF 1516/0, 0 recovery**.
  NVT: `frames=21000 contacts=5685 published=5685 errors=1 hid=5120
  sink=1` (earlier samples had errors=0; the single error was at the last
  sample).  The user saw the lock screen and confirmed touch works.
- gm64 (wc=0 no touch), gm65 (wc=0+touch), gm66 (current source) are
  three consecutive zero-recovery runs.  The practical fix is
  `sheng-gpu-wc=0`: a wc-enabled run has 121-146 recoveries; wc=0 has 0.
- `GpuPowerProbe.cpp` now defaults `sheng-gpu-wc` to **0** (WC disabled);
  `sheng-gpu-wc=1` restores the old A/B behaviour.  The winning boot args
  no longer need to spell out the wc argument after this change.

### gm67: default WC-off path validated

- gm67 used package27, built from current source after changing the
  `sheng-gpu-wc` default to 0.  Its `extra_boot_args` contain **no**
  `sheng-gpu-wc` entry (only touch and the usual GPU args).
- Result: **PF 1256/0, 0 NativeAdreno recovery**; NVT
  `frames=21000 contacts=3792 published=3792 errors=0 hid=3441 sink=1`.
  User confirmed logo, lock screen and working touch.
- Final status: gm64, gm65, gm66, gm67 are four consecutive wc=0 runs
  with 0 recovery (versus 121-146 recoveries for wc-enabled clean configs).
  `sheng-gpu-wc=0` is the fix; the default in `GpuPowerProbe.cpp` is now
  WC-off.  Remaining blocker for the desktop is the owner passcode page.

### gm68/gm69: Setup Assistant seed; still "Enter Passcode"

- `prepare-muyu-s0-observe.py` gained an optional `--data-seed` override
  (baseline seed SHA is still checked first). It was used to boot a modified
  DBRDISK1 seed without changing the baseline.
- gm68: seed `7c5ba788…` with `com.apple.purplebuddy` SetupDone=false,
  SetupFinishedAllSteps=false, daemonizeNeedsToRun=true. The device reached
  Setup Assistant but still showed "Enter Passcode" (user report).
  GPU: PF 936/0, 0 recovery; NVT contacts 1016.
- gm69: the two `com.apple.purplebuddy*.plist` files were removed entirely
  (other skip-setup prefs left). Same result: Setup Assistant still shows
  "Enter Passcode". GPU: PF 926/0, 0 recovery; NVT contacts 3780.
- The passcode requirement is therefore not in the two SetupDone plists and
  no passcode/keybag files or "passcode" strings exist in the Data seed.
  After the user asked to stop, no further Setup experiments were started.
  Device is in recovery.
- Seed identities: gm68 logical `ba02b634…` / encoded `cb45a9c7…`;
  gm69 logical `aaadd954…` / encoded `4747c1cf…`; both leave original
  baseline seed `7c5ba788…` untouched.

### gm70-gm75: strict per-porting/gpu checklist fails on sheng-gpu-selftest

The site's GPU guide asks for bounded submission/fence progress, a known
image checked by result, and client exit/mapping-lifetime/fence coverage.
We tried the probe's built-in `sheng-gpu-selftest=1` on top of the working
wc=0 image:

- gm70 (wc=0, selftest): `U ok5/7 ee00002d5@3 v-1/-1`, `P s0 w0/2
  ee00002c7@0`, `K a0 f0 ...`; UI still PF1096/0 with 0 recovery.
- gm71 (wc=1, selftest): the same `U ok5/7 e00002d5@3` result; the
  selftest failure is independent of wc. UI PF126/0, 132 recovery.
- The `@3` map Busy is caused by fixed IOVA 0x10000000 being the kernel
  preemption record (`GpuPreemptRecordIova`); 0x20000000/0x30000000 are
  also kernel reservations. gm72 (wc=0) and gm73 (wc=1) moved the
  selftest to 0x40000000: both stopped at `U run m3 n5`, the second BoMap
  (no PF thereafter); the user reset manually. gm74 and gm75 used
  0x30010000 (an already-populated 2 MiB area) and panicked right after
  ZAP (`DebuggerXCallEnter` lines, no BootLog panic record). The reported
  caller `0xfffffff007b63037` resolves to `IOTrackingAdd`
  (IOKitDebug.cpp:646); gm75 with preempt=0 panicked the same way.
- Therefore the strict GPU guide checklist is NOT satisfied (selftest /
  known-image / mapping-lifetime coverage is missing), even though the
  lock-screen UI path is device-visible.  GPU ledger status is set back
  to `implemented`; the accepted user-visible success remains recorded.
- The temporary selftest IOVA edits (0x40000000, then 0x30010000) were
  reverted after the measurements; `GpuPowerProbe.cpp` is back to the gm67
  default-wc=0 version.  The GPU ledger status is `implemented`, not
  `device-verified`, until the selftest/mapping-path panic and official
  checklist are resolved.

### gm77/gm78: AKS wiring solves the lock screen; desktop reached

- The 27 GPU build never linked the AKS provider.  Symbols `native_aks_*`,
  `native_keystore_probe` and `AppleKeyStoreState` were absent from the final
  kernel even though the menu carried `sheng-aks=1`/`sheng-aks-sls=0`.
- Fix: wire the proven 17-line path into `build-muyu-gop-legacy-27.py`
  (`KeyStoreProbe.o` + `AppleKeyStoreState.late.o`), call
  `native_keystore_probe()` from `LegacyDisplayProbe27`'s late probe, add the
  missing uke `native_aks_device_id` helper (device id only when
  `uke-aks-wrap=1`), and pass `offline-key-events=1` (the display menu builder
  was stripping it).  `sheng-aks=1` was already in the menu.
- gm77 (AKS linked, offline-key-events=1, sls=0): PF 3706/0, 0 recovery.
  gm78 (same plus `sheng-aks-sls=3` = MobileKeyBag no-passcode): PF 991/0,
  0 recovery, NVT contacts 5700 errors=0.  **The user reached the desktop.**
- This closes the desktop-entry blocker; the strict GPU selftest remains
  separately unmet (see gm70-75 above).

### gm79-gm81: desktop defaults and no console overlay

- gm79 (the standardized menu from `s0_menu`: both entries get
  `sheng-aks-sls=3`, `offline-key-events=1`) reached the desktop with
  PF 556/0, 0 recovery; user confirmed.  The default menu still had the
  `xnu-console` entry's `-v -bravearktextconsole`, leaving verbose kernel
  text on top of the desktop.  unit-scale=2 was not the cause (it only sets
  display-scale; pixel copy is 1:1).
- gm80 dropped `-v` and `-bravearktextconsole`: PF 531/0, 0 recovery; user
  confirmed **no on-screen logs, UI normal**.
- gm81 is the fully standardized image after `s0_menu` forever drops those
  two verbose tokens as well as setting the AKS args.  Both xnu entries
  checked: `sheng-aks-sls=3`, `offline-key-events=1`, no -v,
  no -bravearktextconsole.  User reached the desktop; PF 126/0, 0 recovery
  (manual reset at uptime ~162 s), NVT contacts 639.
- The squashed Apple logo: the panel is 3200×2136 (3:2), display-scale=2
  makes logical 1600×1068 (same ratio), and unit-scale=2 only publishes
  display-scale.  The OS artwork identity is iPad7,1 (artwork-device-subtype
  2732, a 4:3 iPad); a 4:3 boot logo stretched onto a 3:2 surface explains
  the squash.  All normal UI is reported normal.  Root cause not yet measured
  with a screenshot; recorded as an open display-artifact question.
