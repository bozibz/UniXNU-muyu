# muyu CPU frequency (EPSS) — 27-line device note (2026-12-18)

`package/CpuFreqProbe.cpp` was already in the tree but was not linked into
the 27 GPU build.  It is now compiled (C++), added to the main archive and
called weakly from `native_legacy_display_late_probe` as
`sheng_cpufreq_probe()`; a `MUYU CPUFREQ ...` IOLog makes its result visible
in the SHLOG/msgbuf.  The live muyu DT node `soc/qcom,cpufreq-hw` is
`compatible = "qcom,cpufreq-epss"` with `reg = 0x17d91000/0x1000,
0x17d92000/0x1000, 0x17d93000/0x1000` — the three domain bases the probe
already used for SM8550.

Boot argument `sheng-cpufreq` (default off):

- `1` read-only: enable/current/perf/best non-turbo LUT row for each domain.
- `2` also write domain 0 (boot CPU cluster) to `best`.
- `3` do the same for every enabled domain.

## Device results

- gm128 (package58, kernel `37400146…`, image `493c06f9…`), `sheng-cpufreq=1`:
  ```
  MUYU CPUFREQ d0:e1 c1593 p10 m14@2016  d1:e1 c2707 p19 m19@2803  d2:e1 c2918 p17 m16@2918
  ```
  all three domains enabled; 330 s / 166 slots / no panic.
- gm129 (same package58, `sheng-cpufreq=2`, no post-write readback yet):
  d0 printed `SET`, 330 s / no panic.
- gm130 (package59, kernel `08f2eb93…`, image `2a3ab2fa…`, readback added),
  `sheng-cpufreq=2`:
  ```
  d0:e1 c1593 p10 m14@2016 SET->p14/c2016
  ```
  The post-write readback confirms domain 0 moved from p10/1593 MHz to
  p14/2016 MHz.  330 s / 166 slots / no panic; thermal trend h0=50 h15=63
  h30=34 h60=73 h90=45 h120=47 pk=73.

## Limits / next

Default is off.  A write was only validated on domain 0; mode 3 (all domains),
frequency voltage/DVFS, a thermal throttle, memory-bandwidth votes and the
rest of DSP/audio/battery/platform power remain open.  This is a partial
device observation in the `power` area, not full power completion.

## All domains (`sheng-cpufreq=3`), gm134/gm135 (2026-12-18)

- gm134 (package59, kernel `08f2eb93…`, image `b4d0a94b…`): `sheng-cpufreq=3`
  issued SET for d0/d1/d2; 330 s / 166 slots / no panic; thermal pk=61 °C.
- gm135 (package60, kernel `a53c8035…`, image `78a9c994…`): the 120-byte
  CPUFREQ row was full and truncated d2's readback, so a separate
  `MUYU CPUFREQ AFTER` line was added:
  ```
  MUYU CPUFREQ AFTER d0:p14/c2016 d1:p19/c2707 d2:p16/c2918
  ```
  d0 and d2 read back at the requested states.  d1 was already p19/c2707
  before the write and stayed there; the probe's computed best was
  `m19@2803`, so that discrepancy is still open.  gm135 reset at ~108 s
  (known early-reset lottery) after the readback had been logged.
- Still no frequency governor, thermal throttle, memory-bandwidth vote, sleep
  or wake; `sheng-cpufreq` default remains off.

## Non-boost cap fix and addon requirement (2026-12-18)

The Android recovery cpufreq sysfs shows the real OPP sets: d0 ends at
2016000 kHz, d1 at 2707200 kHz with 2803200 as
`scaling_boost_frequencies`, and d2 at 2918400 kHz with 3014400 as boost.
The LUT dump from gm136 (kernel `8f436fca…`) showed d1 row 19 is
`raw=40040092, core=4, kHz=2803200` — the mainline `core_count==1` turbo
rule does not catch this vendor boost row.  `CpuFreqProbe` now clamps best
to `kMaxNonBoostKHz = {2016000, 2707200, 2918400}`; gm137 (kernel
`342bc9c3…`) read back `AFTER d0:p14/c2016 d1:p18/c2707 d2:p16/c2918`.

gm135/136/137/139 all stalled at ~108 s because packages still used the old
`gpuaddon-prime` without `/private/var/ngpu/xpc` after the 042424f kernel patch.
The control with the pre-042424f image ran 330 s, and gm140 with
`build/gpuaddon-icon-gm131.bin` + `build/owner-trust-icon-gm131.bundle` ran
310 s / 156 slots / 0 panic.  See `ICON-ADDON-REQUIREMENT.md`.  From gm136
onward cycles use `sheng-autoreset=310`.
