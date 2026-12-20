# Muyu backlight: KTZ8866 driver, BacklightMode, display wake and SE0 sharing (2026-12-18)

Hardware (live DT):

- Two Kinetic KTZ8866 at I2C address 0x11:
  - QUP0 SE0, i2c@a80000, pins GPIO52/53, SPI 353, GCC vote 0x52008.
  - QUP1 SE4, i2c@890000 (pinctrl name qupv3_se12, mux function qup1_se4_l0), pins GPIO176/177, SPI 586, GCC vote 0x52010.
- The I2C port is shared with the WCD939x and the USB-C retimer path. `QcomDwc3` now performs WCD access through `uke_backlight_with_wcd_bus` whenever the backlight owner is present; the old direct SE0 path is only a fallback for images without `sheng-backlight=1`.

Code port:

- `package/AppleARMBacklight.cpp`, `BacklightProbe.cpp`, `UkeBacklightState.h` and `UkeClassRegistration.h` were ported from the Uke 27-line driver. `GeniI2c.c/.h` was already byte-identical.
- Uke's `uke_kext_class_begin/end` helpers do not exist in this kernel, so the copied registration header uses `OSMetaClass::preModLoad/postModLoad`.
- A minimal `UkeUsbBoard.h` supplies the `UkeWcdBusAction` type and reuses the local `AppsSmmuLock`/`muyu_apps_smmu_mutex`.
- `LegacyDisplayProbe27` calls `sheng_backlight_probe()` after framebuffer startup (`sheng-backlight=1`).

gm153 (8 GiB Data, 300 s, no USB, no buttons, `sheng-backlight=1`):

- `UKE BL: ready st=4 initial=1390/1390 proto=3000021/3000021`, interrupts 385/618, ENOSPC=0.
- AppleARMBacklight publication and `backlight-control` succeeded, but CoreBrightness sent zero requests.
- The cause is `vmm-present` making MobileGestalt answer `IsVirtualDevice`; CoreBrightness then selects `VMBLControl`, which drops brightness requests.

BacklightMode / AppSync (fixed):

- `scripts/appsync/BacklightMode.m` changes only backboardd's `initBLControl:` from virtual mode 3 to physical mode 1.
- A minimal `UniXNUAppSync.dylib` re-exports Foundation and carries `BacklightMode.m` plus `scripts/appsync/UkeBrightnessTransactions.m`.
- The stock 24A446 `/usr/libexec/backboardd` (pin `fbba7fd2...`) has its Foundation load command renamed to `/usr/lib/UniXNUAppSync.dylib` through `macho.add_dylib`; it is re-signed preserving its identifier, entitlements, and flags.
- Owner trust carries the dylib as category 0 and backboardd as category 5. Category 5 is required for this system service: gm154 with both entries category 0 mounted successfully but backboardd crash-looped about every 10 s (no logo/UI, no brightness request). gm155 with backboardd category 5 had stable backboardd PID 62 and worked.
- XNU patch `patches/xnu-27/zzzzzzzz-muyu-appsync-mount.patch` mounts `/private/var/ngpu/appsync/lib` to `/usr/lib` and `/private/var/ngpu/appsync/libexec` to `/usr/libexec` when `appsync=1`; the addon's libexec contains only backboardd. This is not the full AppSync app-installation runtime.
- The existing icon addon and owner trust were extended, preserving the icon files and original trust modules.

gm155 (manual reset at 163 s):

- `[muyu-appsync] library=5/0 backboardd=5/0`, `UKE BL: ready st=4 initial=1390/1390`.
- Backboardd stable PID 62, zero backboardd corpse/crash entries.
- 17 `UKE BL: apply request` and 21 `req=` records; levels moved 940 -> 888 -> 837 -> ... with code/read-back matching.
- Lock-screen UI labels (iconseP0/backboF1) present; user confirmed brightness adjusted normally; ENOSPC=0; no panic.
- 997-byte xnu-console menu with `sheng-backlight=1 appsync=1` and without USB/buttons.

USB/buttons plus backlight (gm156/gm157):

- `QcomDwc3.cpp` now tries `uke_backlight_with_wcd_bus` before its direct SE0 path.  gm156 logged `wcd(owner): CHIP_ID1=01`, `wcd: owner route written` and `wcd: routed via backlight owner`.
- USB enumerated and StartSession/syslog_relay succeeded on gm156; backboardd stayed stable.  The combined boot enables `usb=1` and `muyu-buttons=1` alongside `sheng-backlight=1 appsync=1`.
- The `sheng-build-tag` argument was omitted to keep the menu under the 1000-byte board limit; gm156's xnu-console was 996 bytes.

Display wake brightness (gm158):

- After gm156/gm157, pressing power turned the display off but a second press only changed `request_power_change ... powerstate` back to 1 with no new `UKE BL` request.  The display-state request reached backboardd, so the fault was not the PON wake source.
- Uke's fix is `UkeBrightnessTransactions.m`: in backboardd it replaces `BLControl -useSyncBrightnessTransactionForDisplay:` with the ordinary direct brightness transaction path for the integrated display.  The original method's parameter is the display object, not an NSNumber.
- gm158 (8 GiB Data, 300 s, `usb=1`,`muyu-buttons=1`,`sheng-backlight=1`,`appsync=1`, backboardd category 5, no `sheng-build-tag`, no platform-sleep):
  - power off at 133.98 s (`powerstate 0`), second press at 134.93 s (`powerstate 1`), first restored request at 135.11 s (`UKE BL: apply request=315 goal=8`), then levels 8 -> 51 -> 810;
  - 30 apply requests total, backboardd stable, ENOSPC=0, no panic; the user confirmed the display lights after the second press.
  - xnu-console 996 bytes, with `sheng-disable-jobs=com.apple.liveactivitiesd` retained.

Artifacts of the final dylib/addon:

- `UniXNUAppSync.dylib` cdhash `978900729f4240b93e5a989de1965ddc24cb39e2`, SHA-256 `8d34f7e07bede9dd24c83ddf519a9245e4c4a0005dad52024541a7cfd70e8044`.
- backboardd cdhash `e11381be76ce56353f4c289512da30c29265327a` (category 5), unchanged from gm155.
- addon SHA-256 `38137a008fbe2bfd7daa9e1b954928c4c1e1afbeed094405eebde35225517a99` for gm155/gm158 (without wallpapers); the gm161 desktop addon is `c636f26a2ce5cf408a35afe89665d11d448d818770a4376da9acc5ffa857361d`, with the same dylib/backboardd and the `wallpaper/` + `wallpaper-floating/` overlays (see `docs/DESKTOP-20261218.md`).
- owner trust SHA-256 `73d164c2b3d39656875eb9abcbca8ffb713f916fe98c852843415bc9bee03b89`.

Remaining integration:

1. Full system sleep (as opposed to the display power-off/on verified here) is not verified.
2. Button volume HID consumption remains deferred to the audio stage.
3. The desktop staged-app and wallpaper issue was fixed separately (gm160/gm161; see `docs/DESKTOP-20261218.md`).

Reproduce the AppSync/addon artifacts:

```
python3 scripts/build-backlight-appsync.py --os-root /path/to/mounted-24A446-OS-root
```

The script compiles `BacklightMode.m` and `UkeBrightnessTransactions.m`, writes
`build/gpuaddon-icon-backlight.bin` and `build/owner-trust-icon-backlight.bundle`
(both gitignored), and is verified to reproduce the exact cdhashes/SHA-256 values
above.
