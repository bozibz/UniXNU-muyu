# NativeMetal A735 bring-up (Uke reference)

Status: **working on Muyu as of 2026-12-19** on branch `gpu-native-metal`.
The A735 NativeMetal V2 runtime and AIR worker are installed and boot to the
desktop.  The current Uke-aligned stack, its component pins, the black-screen
root cause and the remaining gaps are recorded in
[HANDOFF-2026-12-19.md](HANDOFF-2026-12-19.md).

The status and build details below are historical; the current working image
is `reproduce/cycles/gpu-metal-package88-adreno06c4-preflight/cycle-gm171-coherent.img`
(SHA256 `614b8c6e32fa61d546760f574260e80a4d47733913e68c7c0e4472d25efcf858`).
Its required GPU boot argument is `sheng-gpu-owned-coherent=1`; without it the
new Adreno740 driver enters a fence recovery loop and the desktop stays black.

## Reference

- Uke's NativeMetal A735/A732 work is in
  [Allenwdk/NativeMetal:feat/a735-bringup](https://github.com/Allenwdk/NativeMetal/tree/feat/a735-bringup)
  (pin `d3eaca6c8faf0c87b8176e7aae148ea77a66ee7d`); its README lists
  Adreno 732/735 (`chip_id = 0x43030b00`, Mesa FD735, 1.5 MiB GMEM) and iPadOS 27.
- Uke's device repository is [Allenwdk/UniXNU-uke](https://github.com/Allenwdk/UniXNU-uke)
  and its core fork is [Allenwdk/UniXNU](https://github.com/Allenwdk/UniXNU/tree/uke)
  (`uke` branch `b65ccf2ce3099ca7db9a44f52061e06cbfc30e2a`).
- The Uke record is
  [docs/GPU-NATIVE-METAL-A732.md](https://github.com/Allenwdk/UniXNU-uke/blob/main/docs/GPU-NATIVE-METAL-A732.md).
  It documents first device boot to the desktop and the remaining NativeMetal
  icon/wallpaper/cache/performance issues.  The Uke default is NativeMetal with
  `sheng-gpu-metal=2`; AdrenoMetal is retained as the alternate runtime.
- Official [UniXNU/NativeMetal](https://github.com/UniXNU/NativeMetal) main has
  no A735 target; the Uke A735 support is a fork/PR.  Upstreaming it is still
  required for official-mainline compliance.

## Muyu changes in this branch

- `package/GpuPowerProbe.cpp`: `publishMetal(unsigned frontend)` now publishes
  `NativeAdrenoMetalV2` / `NativeAdrenoMetalV2Device` when `sheng-gpu-metal=2`;
  `sheng-gpu-metal=1` continues to publish `NativeAdrenoMetal` /
  `NativeAdrenoMetalDevice`.  A kernel build with the change passed
  (`468fc7a03325bd2d990818e8055989f80405be3d6740d71ba032d73f830d804c`).
  This has not been device-tested with an actual NativeMetal bundle.
- The default boot arguments still say `sheng-gpu-metal=1`.  The existing
  `NativeAdrenoMetal.bundle` remains in the addon, so the kernel extension
  visibility check (`NativeAdrenoMetal.bundle/Info.plist`) still passes until
  the V2 bundle can be installed beside it.

## Missing build inputs

- Uke's `build-native-metal-ios27.py` (documented in it as
  `UniXNU/scripts/build-native-metal-ios27.py`) is not present in the public
  `Allenwdk/UniXNU` `uke` branch (its Git history at that path is empty) and is
  not in the local Uke checkout.  Uke's core branch has `drivers/NativeMetal`
  (submodule pin `6dcd4cbb69eb5625988706de42aa8ad3009b8ee7`) and
  `scripts/build-native-metal-bridge.py`, but not the iOS27 bundle builder.
- No local or downloaded `uke-artifacts` tree / qualified
  `NativeAdrenoMetalV2.bundle` was found.  Uke's
  `scripts/package-uke-native-metal.py` expects a built
  `build/native-metal-ios27` directory and a qualified Uke runtime.
- Until the Uke build script or an A735 NativeMetal bundle is available, the
  next Muyu step is blocked on that input; alternatively the builder must be
  reconstructed from the Uke documentation and the NativeMetal branch.

## Next

1. Obtain Uke's `build-native-metal-ios27.py` / qualified NativeMetal A735
   runtime, or reconstruct the iOS27 builder.
2. Add `NativeAdrenoMetalV2.bundle` (and its AIR worker/trust entries if
   required) to the Muyu addon; keep V1 initially for the extension check.
3. Boot with `sheng-gpu-metal=2`, collect device/GPU logs, and iterate on the
   Uke-documented NativeMetal issues.
4. Upstream the A735 target/PRs to official NativeMetal.
