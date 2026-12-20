# Data volume ENOSPC on the 2 GiB seed, fixed with 8 GiB + real data-reset (2026-12-18)

## What was wrong

gm147's predecessor gm146 (kernel `91bf432a…`, 4 MiB logs, no governor) had:

```
disk3s1 vol-uuid: 58B481F8-... block count: 524288   # 2 GiB
apfs_lowdisk_check_volume: disk3s1 ... free: 5121
fs_tx_enter_internal: disk3s1 kernel_task: ENOSPC ...
apfs_setxattr_internal: disk3s1 ... err 28
```

`err 28` is ENOSPC.  The 2 GiB OwnerData volume was almost full at mount
(≈20 MiB free); `ENOSPC` began at 30.5 s and there were 3889 ENOSPC lines and
301 `apfs_setxattr` failures by the end.  logd and userland could not write,
`backboF1`/`iconseP0`/`WidgetP1`/`SpringP0` never appeared, and the continuous
error output kept the watchdog alive until the 300 s `sheng-autoreset`.  So
this was **not a panic and not a normal boot**; `panic: none` and a full 300 s
cycle were not pass evidence.

The earlier 2 GiB runs (gm142/gm144/gm146) had the same condition to varying
degrees; gm140 happened to reach `iconseP0` before the volume filled.  The
governor WIP was stashed during this investigation and is not implicated.

## data-reset vs sheng-data-reset

`NativeRamBlock.cpp` parses **`data-reset=1`** (or 2) for the boot menu's
"Install and boot"; only that discards the persistent store and starts the
overlay from the new seed.

WorkBuddy's 4 GiB/8 GiB experiments (gm132/gm133) used
`--boot-arg sheng-data-reset=1`.  That argument is consumed by
`BootWatchdogPolicy.c` to clear the Setup/Hello flags only; it does **not**
reset RamBlock.  Their larger seed therefore did not replace the 2 GiB
persistent Data, which explains the `disk2: device is not ready` / x0 results.

## Fix and result

- Seed: `build/data-seed-8g.dbr`, grown from the 2 GiB seed; the grow log
  reports `container_bytes=8589934592` and sha256
  `ca2e86af97df462432183f047be7f303ec9b7e429c6738915d271b901dcab2d6`.
- gm147 (package68, kernel `91bf432a…`):
  `prepare-muyu-s0-observe.py --data-seed build/data-seed-8g.dbr --persistent-data`
  and **`data-reset=1`** in the boot menu; `-v -bravearktextconsole
  muyu-panic-console=1` on screen; 4 MiB SHLOG; 300 s cycle.
- Result: `disk3s1 block count: 2097152` (8 GiB), `ENOSPC=0`, `backboF1` 34,
  `iconseP0` 83, 300 s / 150 rounds, and the **lock screen was observed** on
  the panel.  `msg_blocks=1024`, `msg_bytes=452,246`; the early 26.9 s
  `MUYU THERM`/`MUYU CPUFREQ` rows were retained.

## Rule for future rounds

- Use `build/data-seed-8g.dbr` for every future image.  A persistent 8 GiB
  Data no longer matches a 2 GiB seed image, so `--data-seed` must be given
  again or RamBlock will report the seed mismatch.
- Put `data-reset=1` only in a deliberate reinstall/re-seed boot.  Do not put
  it in normal 300 s test cycles (it erases the persistent Data each time).
- For a normal round drop the data-reset token; touch can be restored.
- Treat UI/lock-screen progress (and the panel) as the pass criterion, not
  `panic: none` or full 300 s uptime.

## Post-setup observation (gm149)

After iOS reached the lock screen and USB authentication worked, gm149's log
showed `OwnerData` as `F914C62A-AD00-47C6-8281-5746291C339A` with block count
`1468928` (~5.6 GiB), features `28.0.2`, and ENOSPC=0.  gm147/gm148 had shown
`58B481F8-4243-4430-BF60-DDD1638D4C6E` with 8 GiB.  The 8G seed file itself
still reports container 8 GiB and volume 58B481F8.  This is likely a
post-setup APFS volume-layout change; it needs a follow-up confirmation on the
next normal boot before treating the 8 GiB seed identity as stable.

gm150 (probe-clean normal boot) repeated the F914C62A/5.6 GiB volume, with
ENOSPC=0 and USB StartSession/syslog working.  The seed-versus-volume UUID
question is still open, but the boot is no longer in the 2 GiB ENOSPC state.
