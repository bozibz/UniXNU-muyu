# Boot-arg probes to remove for normal boots (2026-12-18)

The clean boot now reaches the lock screen on 8 GiB Data and USB
authentication works with the existing macOS host record.  The probe flags
below were added for bring-up; they should be removed for normal/acceptance
images.

## Remove for normal boots

- `-v`, `-bravearktextconsole` — verbose on-screen kernel console (added for
  the no-panic investigation).
- `muyu-panic-console=1` — keep the first panic on the panel; diagnostic only.
- `log-sys=1` — used by the earlier USB diagnostics; gm150 removed it
  and USB StartSession + syslog_relay still worked (SessionID
  C29419BA-5360-4FBF-B733-8B6B5B8790FC, port 49246).
- `sheng-cpufreq=3` — manual all-domain frequency forcing/validation.
- `muyu-thermal-governor=45` — test threshold of the latched governor.  Note
  the governor currently needs `sheng-cpufreq` to populate its LUT indexes, so
  remove both or rework that dependency.
- `muyu-thermal=<n>` / `muyu-thermal-panic` — finite sampling and panic
  capture; not currently used in the normal image.
- `data-reset=1` / `sheng-data-reset` — install/reseed only, never in normal
  cycles.
- `sheng-autoreset=<n>`, `sheng-build-tag=<tag>` — unattended cycle harness,
  not part of a normal boot.
- Already absent and should stay absent: `muyu-display-trace`,
  `muyu-logo-ui-history`, `muyu-touch-latency`, `muyu-s0-diag`.

## Keep (functional, not probes)

- `usb=1`, `uke-aks-wrap=1` — USB device path and AKS wrapping; required for
  the verified USB pairing/syslog path.
- `muyu-buttons=1` — physical buttons (power/volume-down on PON, volume-up on
  PMXR2230 GPIO6); required for the button path.
- `sheng-backlight=1`, `appsync=1` — physical backlight brightness with the minimal
  BacklightMode AppSync adapter; `appsync=1` only mounts that adapter, it is not the
  full AppSync app-installation runtime.
- `muyu-touch-drv=1` — touchscreen driver.
- `sheng-aks=1`, `sheng-aks-sls=3`, `offline-key-events=1` — owned AKS and the
  lock-state-3 Trust path.
- GPU args (`sheng-gpu-power=9`, `sheng-gpu-metal=1`, `gpu-addon=1`,
  `sheng-gpu-preempt=2`, `sheng-gpu-dcvs=1`, `sheng-fb-gpu=1`,
  `sheng-fb-bgra=1`), `smp=1`, `armcpu-spi-ipi=1`, and the base root/UFS args.
- `sheng-data-persist=2` — persistent Data.
- Logging infrastructure, not a probe: `sheng-log=1` and `msgbuf=4194304`
  (or a smaller buffer later).  These are kept while diagnosis continues.

## Restore

- `sheng-disable-jobs=com.apple.liveactivitiesd` — dropped only to make room
  for the console flags.  Restore it once those flags are removed.

## Code-level notes

- `UsbProbe`, the base `KeyStoreProbe`/`AppleKeyStoreState`, touch and GPU
  drivers are functionality; keep them.
- `CpuFreqProbe`'s manual write path, the `MuyuThermalProbe` governor and the
  selector-31 log-only tracing are bring-up probes; they are compiled in and
  default off.  They can stay until the production policy is decided.
- The latched governor at a 45 °C test threshold is not a production thermal
  policy: it needs a real trip (~75–80 °C), hysteresis/filtering, a
  self-contained LUT initialization, and a recovery/emergency path.

## Result: gm150 probe-clean boot (2026-12-18)

The clean image (no -v, no -bravearktextconsole, no muyu-panic-console,
no log-sys, no sheng-cpufreq, no governor; sheng-disable-jobs restored;
usb=1 uke-aks-wrap=1 touch kept) ran 300 s / 150 rounds with ENOSPC=0.
It reached the lock-screen stage (WidgetP1 71, iconseP0 41, backboF1 12) and
USB StartSession/syslog_relay worked with the existing macOS host record.
The Data volume remained F914C62A/5.6 GiB; see DATA-ENOSPC-20261218.md.
