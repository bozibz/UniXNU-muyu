# Latched thermal governor v1 (2026-12-18)

## Implementation

- `package/MuyuThermalProbe.c`: new boot argument `muyu-thermal-governor=<°C>`.
  It starts a permanent 1 s kernel thread that reads TSENS through the existing
  survey code and calls `sheng_cpufreq_thermal_update(hot_mc, threshold)` after
  each sample.  With that argument the old finite `muyu-thermal=N` sampler is
  not started.
- `package/CpuFreqProbe.cpp`: new C entry `sheng_cpufreq_thermal_update()`.
  It latches once `hot_mc >= threshold*1000`, caps the three EPSS domains at
  roughly 60 % of the highest non-boost frequency, and logs both the cap and a
  `state=latched` line every 15 s.  There is no automatic recovery in v1; the
  cap lasts until reboot.  d0 uses LUT index 6 (1113.6 MHz), d1 index 9
  (1593.6 MHz), d2 index 8 (1651.2 MHz).
- `package/LegacyDisplayProbe27.cpp`: CPUFreq probe is now called before the
  thermal probe so the LUT index tables are populated before the governor
  thread's first tick.

`muyu-thermal-governor` currently requires the `sheng-cpufreq` probe (mode 1 or
3) to be present: that probe fills `sMaxIndex[]`/`sThrottleIndex[]`.  Without
it the governor returns `-1` and does nothing.

## Device result (gm148, 8 GiB Data)

- kernel `a07284f8…`, 300 s / 149 rounds, `disk3s1` 8 GiB, `ENOSPC=0`.
- `MUYU THERM summary ... hot=42`, then at 27.98 s:
  ```
  MUYU THERM CAP LATCHED hot=47 threshold=45 d0:p6/c1113 d1:p9/c2707 d2:p8/c1651
  ```
  and every 15 s `MUYU THERM CAP state=latched ...`.
- UI labels: `SpringP0` ×80, `WidgetP1` ×3, `backboF1` ×16,
  `iconseP0` ×13; the lock screen was observed on the previous 8 GiB boot.
- d0 and d2 readback current frequency changed to 1113/1651 MHz.  d1's
  `perf_state` changed to 9 but its `domain_state` readback remained 2707 MHz;
  the earlier read-only runs showed the same d1 behaviour and it still needs
  explanation.

## Limits

Threshold 45 °C was selected to force the path in a short test; it is not a
production threshold.  A real policy needs a sensible trip (the usual first
step on this class is 75–80 °C), hysteresis/filtering, multi-level caps, and a
recovery policy.  v1 is a latched, single-level cap that depends on the
sheng-cpufreq probe for its LUT indices.  Do not enable it as a production
thermal governor until those points are addressed.
