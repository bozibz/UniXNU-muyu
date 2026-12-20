# muyu USB bring-up — QcomDwc3 on Cliffs: live-DT facts, stage diagnosis, USB 2 enumeration — 2026-12-18

## Result

`usb=1` now brings the DWC3 controller up, publishes the native `QcomDwc3Xdci` /
`QcomDwc3Xhci` subclasses against the original `AppleUSBXDCI` / `AppleUSBXHCI`
metaclasses, and Apple's own device stack runs. The host enumerated the tablet
at USB 2 High Speed and activated `AppleUSBDeviceMux`:

```text
[   88.697624]: [usb] uke stage=12 id=33313130 smmu=00450003 reset=00000000 start=1 device=00000000 host=00000000
[  101.663213]: QcomDwc3Xdci@0: IOUSBDeviceController::gated_setProperties: no longer forcing device off USB due to "lockdownd"
[  101.670935]: QcomDwc3Xdci@0: IOUSBDeviceController::gated_setProperties: Got new configuration descriptor from "configd"
[  101.670993]: QcomDwc3Xdci@0: IOUSBDeviceController::createUSBDevice: configuration: Apple Mobile Device
[  101.670999]: QcomDwc3Xdci@0: IOUSBDeviceController::createUSBDevice:    interface: AppleUSBMux
[  101.672732]: QcomDwc3Xdci@0: IOUSBDeviceController::startUSBStack: starting usb stack
[  101.673235]: QcomDwc3Xdci@0: IOUSBDeviceController::setPowerStateGated: kPowerStateOff -> kPowerStateOn
[  101.905084]: QcomDwc3Xdci@0: AppleUSBXDCI::handleUSBConnectionDone: Speed 'Unknown' -> 'High Speed (480 Mbps)'
[  101.938196]: QcomDwc3Xdci@0: IOUSBDeviceController::setupDeviceSetAddress: setting USB device address 7
[  101.948176]: QcomDwc3Xdci@0: IOUSBDeviceController::setupDeviceSetConfiguration: configuration 0 -> 1
[  101.948309]: AppleUSBDeviceMux::message - kMessageInterfaceWasActivated
```

- round: `gpu-gm95-usbdiag8`, image `cycles/gpu-metal-package44-usbdiag8/cycle-gm95-usbdiag8.img`
  SHA-256 `9c93ec0534979687fc058d72b55864e98e0fc43199f078e8df66424daa02e8a3`
- linked kernel SHA-256 `cc261924e78192c88dcc69e1a7a2d2a7502ad22dc3a18946ce2c980b67844d8b`
- log: `cycles/gpu-gm95-usbdiag8/logs/muyu-22a541ad`, 330 s of writer time,
  1290 slots, `write_errors=0`, no panic, autoreset returned to fastboot.
- verified gates: `verify-muyu-logo-kernel.py` (M6-F flag set) rc=0,
  `gen-muyu-owner-identity.py --check` rc=0, `prepare-muyu-s0-observe.py`
  offline pass.
- `stage=12` fields from `native_usb_stats`: stage 12 (published + role thread
  started), GSNPSID `0x33313130` (DWC3 3.31a, accepted by the 0x3331/0x3332/0x5533
  check), SMMU `slot 3 | bank 0x45<<16`, `controllerReset` result 0,
  `start=1`, both Apple kext loads 0 (`kOSReturnSuccess`).

State after the round: the tablet is in recovery (`adb devices` →
`a20248f7 recovery`), as every `muyu-cycle.sh` round leaves it.

### Not done yet

- SuperSpeed: the USB 3 path is deliberately off (`kCliffsUsb3Ported = false` in
  `superSpeedInit()`); the link is USB 2 High Speed only. See *USB 3 board port*
  below.
- Trust dialog, lockdownd pairing, service start, host mode: not reached.
  The host's `kVendorRequestSelectExtendedFunction` request for function 3 was
  stalled (expected: only AppleUSBMux is configured so far).
- The diagnostic delays (`note()` 1.2 s sleeps in `package/QcomDwc3/QcomDwc3.cpp`,
  `LogPeriodMs = 250` in `package/BootLog.c`) are still in the committed source;
  strip them and restore `LogPeriodMs = 2000` once the pacing is no longer needed
  (the kernel hash will change).

## Why the upstream module did not run as-is

`reference/QcomDwc3` (and the copy in `package/QcomDwc3/`) is the SM8550 board
port: PM8550B eUSB2 repeater, QMP USB3/DP combo, PS5169 retimer on `i2c@a80000`,
TLMM at `0xf100000`, the SM8550 tcsr block at `0x1fd5000`. muyu is Cliffs
(SM8635) and its live DT (`/proc/device-tree` tarred over recovery root adb on
2026-12-18, 1750 nodes) differs at every one of those points. Running the
bring-up verbatim reset the tablet at the first wrong register access.

### Live DT facts (muyu, 2026-12-18)

| Item | Value | Upstream SM8550 code |
| --- | --- | --- |
| hsphy `vdd-supply` | `rpmh-regulator-ldob2` (pmxr2230_l2, 880–950 mV) → vote 880 | `ldoe1` 880 |
| hsphy `vdda12-supply`, ssphy `core-supply` | `ldob4` (pmxr2230_l4, 1200 mV fixed) → 1200 | `ldoe3` 1200 |
| ssphy `vdd-supply` | `ldob3` (pmxr2230_l3, 880–920 mV) → 880 | `ldof3` 912 |
| eusb2-repeater@fd00 (`pm7550ba@7`, SID 7 PID 0xfd) `vdd18` / `vdd3` | `ldob7` (1800) / `ldob17` (2700–3300 → 3075) | `ldob15` 1800 / `ldob5` 3104 |
| `ldoe1` / `ldoe3` on muyu | pmr735a_l1 (488–912) / pmr735a_l3 (504–868): **unrelated rails** | voted as USB rails |
| tcsrcc | `clock-controller@1f40000`; USB2 clkref gate `0x1ff1118` (page offset 0x118), QMP ref gate `0x1ff1108` (0x108) | `0x1fd5118` / `0x1fd5108` |
| TLMM | `pinctrl@f000000`, 0xf000000–0x1000000, `qcom,cliffs-pinctrl` | `0xf100000` (+ n·0x1000 per GPIO) |
| port select | `usb_phy_ps` = gpio122 (`0xf07a000`), `wcd_usbss_reset` = gpio119 (`0xf077000`) | orientation gpio 11 at `0xf10b000` |
| USB-C switch on `i2c@a80000` | `wcd939x_i2c@e` (WCD939x), under `qupv3_0_geni_se@ac0000` | PS5169 at 0x28 on the same bus |
| GDSCs | `gcc_usb30_prim_gdsc` 0x39004, `gcc_usb3_phy_gdsc` 0x50018 | same |
| core clocks | 0x39088, 0x39018, 0x3908c, 0x39024, 0x39028; RCG cmd 0x3902c/cfg 0x39030 = 0x105; resets 0x39000 / 0x12000 | same set + extra `rcg(0x39044, 0)` |
| apps-smmu@15000000 | firmware leaves SID 0x40 mapped at **slot 3** (`SMR 0x80000040`, `S2CR 0x3`) | treats a pre-mapped stream as fatal |
| QMP init seq `qcom,qmp-phy-init-seq` | 167 pairs; 166 identical to uke's `kUkeQmpUsb3Init`, last entry 0x1d6c: DT 0x17 vs uke 0x16 | `kQmpUsb3Init` has 165 pairs (a subset) |

The repeater node's supplies (`vdd18`→ldob7, `vdd3`→ldob17) are the same two
extra rails uke's `voteRails()` votes (`ldob2 880, ldob4 1200, ldob7 1800,
ldob17 3075, ldob3 880`).

### Diagnosis method

The kernel `msgbuf` is only copied to the SHLOG001 window once per
`LogPeriodMs`. A reset loses whatever is newer than the last copy, so a crash
right after a `printf` shows nothing. For the diagnostic rounds the writer
period was lowered to 250 ms (`package/BootLog.c`, `LogPeriodMs = 250`) and
`stage()` / a small `note()` helper in `QcomDwc3.cpp` print
`[usb] ...` and then sleep 1.2 s so every step is on UFS before the next
hardware access. `UsbProbe.cpp` prints `[usb] probe thread start` in
`native_legacy_display_late_probe()` and `[usb] probe thread wake` after its
3 s sleep. The round script is unchanged (`muyu-cycle.sh --image ...`).

## Round log (2026-12-17 23:14 – 2026-12-18 00:22)

| Round | Image / kernel | Changes | Observation |
| --- | --- | --- | --- |
| gm82, gm83, gm85 | package35 (`26ef51ed…`) | upstream QcomDwc3 verbatim + 14 USB prelink roots, `usb=1` | reset ~32.3 s after boot, no `[usb]` line survives (probe wake at 29.9+3 s; the msgbuf copy had not run yet) |
| gm84 | package35, no `usb=1` | control for the above | reset ~54 s (the generic early reset, ~10–15 % base rate) |
| gm86 | package36 (`65a3153d…`) | USB prelink roots kept, USB archive objects + call removed | **healthy 330 s** (166 slots, desktop path as gm81): roots are not the reset cause. Without the roots the prelink refuses the USB bindings: `Original target is not retained executable code: __ZN12AppleUSBXDCI12opaque201_11Ev.original` |
| gm88 | package37 (`8f6088c9…`) | `LogPeriodMs=250`, probe start/wake + `stage()` prints | probe start 29.87 s, wake 33.11 s, stage=1 33.71, stage=2 34.92 → reset ~32.9 s writer time |
| gm89 | package38 (`102d76c9…`) | `note()` with 1.2 s sleeps; rails sub-steps | mapped / db copied / layout read; `ldoe1` → rail sent 40.93; `ldoe3` 42.12 → reset ~43.2 inside its send |
| gm90 | package39 (`b540e4bd…`) | Cliffs rails `ldob2/ldob4/ldob7/ldob17/ldob3`; TCS status prints | all 5 rails voted; every TCS: `status=1 control=0`, cmd status `00010101 polls=1`; stage=3, both GDSCs on/done, stage=4 52.70 → reset ~53.3–53.8 (upstream `clocksAndResets` next) |
| gm91 | package40 (`0bc27b44…`) | GDSC notes; `clocksAndResets`: Cliffs tcsrcc gate `0x1ff1118` (0→1), drop `rcg(0x39044, 0)` | stage 5; `qcom-dwc3: stream already mapped 80000040 3` → stage=-5; writer stopped at 78.2 s |
| gm92 | package41 (`1b66fd0a…`) | SID 0x40 **takeover** of slot 3 | stage 6, repeater mapped/enable/tuned/force/status ok, stage 7 74.34 → reset ~75.6 |
| gm93 | package42 (`2f337795…`) | stage 7 notes (eUSB2, retimer, QMP) | eUSB2 init ok; `ss: tlmm mapped` 79.50 → reset reading `tlmm.va[(11*0x1000+4)/4]` = `0xf10b004` (SM8550 TLMM page; muyu TLMM is `0xf000000`) |
| gm94 | package43 (`32d2e6be…`) | `superSpeedInit` guarded off (USB 2 only); **not yet** `followOrientation` | stage 8, stage 9 (`GSNPSID` accepted), stage 10 (`QcomDwc3Xdci` published), stage 11 (`controller->start`, `IOUSBDeviceController::prepareDefaults`, `initSpeedOverride`), stage 12 → reset ~87.5 in `followOrientation()` reading the same `0xf10b004`. The round script failed at `blockdev --getsize64` (transient); the window was dumped by hand with the same commands. |
| **gm95** | package44 (`cc261924…`) | `followOrientation()` returns early unless `gSuperSpeed`; TLMM base fixed to `0xf000000` (gpio122) for the future SS path | **stage=12**, no panic, 330 s, host enumeration at 101.66–101.95 s at High Speed (480 Mbps) |

gm88's missing `probe thread wake` line is the copy-period effect: the print
happened at 33.1 s and the reset came before the next 250 ms copy.

## Code changes in this workspace (`reproduce/UniXNU-muyu-gpu`)

`package/QcomDwc3/QcomDwc3.cpp` (modified copy of the reference module):

1. `powerRails()`: Cliffs rail set `ldob2 880, ldob4 1200, ldob7 1800,
   ldob17 3075, ldob3 880`; cmd-db lookup prints a missing rail; TCS submit
   reads status/control, writes the request, polls the command status
   (`0x40` offset, `0x10100`) up to 30 ms, then `qcom_rpmh_finish`; prints the
   first six transactions.
2. `clocksAndResets()`: Cliffs path — core BCR, RCG 0x3902c/0x39030 = 0x105,
   the five branch clocks, tcsrcc `0x1ff1118` gate (mapped at `0x1ff1000`,
   not `0x1fd5000`), PHY BCR 0x12000; `rcg(0x39044, 0)` removed.
   (gm91 changed both the tcsr block and the 0x39044 call together; which of
   the two killed gm90 is not isolated.)
3. `smmuIdentity()`: a pre-mapped stream that matches SID 0x40 is taken over
   (`slot`/`takeover`) instead of returning `-5`, like `NativeUfs` taking slot 1
   for SID 0x60.
4. `superSpeedInit()`: `kCliffsUsb3Ported = false` → logs
   `ss: Cliffs USB3 path not ported; USB2 only` and returns false, so
   `selectUtmiClock()` runs and the core stays USB 2.
5. `followOrientation()`: early return while `!gSuperSpeed`; TLMM base
   `0xf000000`, gpio122 for the future SS path.
6. Diagnostic scaffolding: `note()` (print + 1.2 s), `stage()` print + 1.2 s,
   sub-step notes in `powerRails`, `gdsc` calls in `bringUp`, `clocksAndResets`,
   `repeater`, `phyInit`/`superSpeedInit`/`retimerInit`/`qmpInit`.

`package/UsbProbe.cpp`: `[usb] probe thread start` before `IOSleep(3000)`,
`[usb] probe thread wake` + 600 ms before `qcom_dwc3_bring_up()`.

`package/BootLog.c`: `LogPeriodMs` 2000 → 250 (diagnostic rounds only).

`board.toml`: 12 USB kext roots + `!AppleOnboardSerial`, `!AppleSMC`
(identical to uke's list). The prelink needs them: without them the USB
bindings to `AppleUSBXDCI`/`AppleUSBXHCI` cannot be retained.

`scripts/build-muyu-gop-legacy-27.py`: generates `OriginalUsbXdciABI.h` /
`OriginalUsbXhciABI.h` from `scripts/usb-{xdci,xhci}-24A446.json`, compiles
`QcomDwc3.cpp`, `UsbProbe.cpp`, `GeniI2c.c`, `MuyuUsbSupport.cpp` and the six
`Sm7675Platform/remoteproc/Qcom*.c` protocol cores, emits `usb-bindings.S` /
`usb-addresses.S` and audits both vtables against the 24A446 fixture slots.

New untracked files already in the tree: `package/QcomDwc3/` (4 files),
`package/UsbProbe.cpp`, `package/MuyuUsbSupport.cpp` (`sm8550_gcc_update32` and
the AppsSmmu mutex), `package/AppsSmmuLock.h`, `package/GeniI2c.{c,h}`,
`scripts/usb-xdci-24A446.json`, `scripts/usb-xhci-24A446.json`.

## USB 3 board port (2026-12-18, gm96–gm98)

The USB 3 half is now ported from uke's `UkeUsbBoard.cpp` / `AppleARMBacklight.cpp`
and `reference/QcomDwc3-uke/QcomDwc3.cpp`; `kCliffsUsb3Ported` and the
`followOrientation()` early return are gone.

**TLMM address (corrected).** The pin registers are not at the DT window base:
`pinctrl-cliffs` has `REG_BASE 0x100000`, so `ctl = 0x0f100000 + 0x1000 * gpio`,
`io = ctl + 4` (bit 0 input, bit 1 output), ctl bits: mux [4:2], pull [1:0],
drive [8:6], OE bit 9 (`package/TouchBoardMuyu.h`). Hence WCD reset gpio119 =
`0xf177000`, `usb0_phy_ps` gpio122 = `0xf17a000`, SE0 pins gpio52/53 =
`0xf134000`/`0xf135000`. The first draft of this port used `0x0f000000 + ...`
(the wrong window); fixed before the first build.

**What runs (gm96+).**
- `wcdRoute()` / `wcdBusUp()`: gpio119 reset pulse, SE0 pinmux, GCC wrap0 votes
  `0x52008` bits 18..22, halt list, SE0 firmware check, RCG 0x18010 at 19.2 MHz/1,
  SE defaults, `geni_i2c_prepare` at 0x0e, RX watermarks; the SE's GIC output is
  then masked (polled only). Reads CHIP_ID1 0x439 = 01 (Harmonium 2.0) and
  writes the 14-entry peripheral route table with readback.
- `qmpCliffsInit(lane)`: tcsr gate 0x1ff1108, gpio122 = usb0_phy_ps pull-down,
  aux RCG 0x39070/74 = 1 (19.2 MHz), aux/comAux/pipe/pipeMux (0x39060/64/68/6c,
  mux 0 = PHY pipe clock), GDSC 0x50018 collapse-off + cfg wait bit16 + retain
  bit 11, global/PHY resets 0x50008/0x50000, COM power/reset/override, COM
  TYPEC = 0 (stopped role) or `2 | lane` (software port select, mainline
  `SW_PORTSELECT_MUX | SW_PORTSELECT_VAL`), COM MODE = 1 (USB3 only), PCS power,
  the 167-pair DT init table (`MuyuQmpUsb3.h`), pipe clock, PCS reset/start and
  PHYSTATUS wait.
- `selectUtmiClock(useUtmi)` / `restorePipeClock()`: as uke, clears the UTMI
  PHYCLOCK bits when SuperSpeed (QSCRATCH+8 mask 0x109 must read 0), re-applied
  in `XDCI_CONTROLLER_RESET`; falls back to UTMI if the readback fails.
- `superSpeedInit(-1)` at bring-up (stopped role, TYPEC 0); `followOrientation()`
  then re-programs the QMP for the plugged lane (`qmpReprogram(lane)`, WCD route
  untouched) before the Apple stack starts.

**Rounds.**

| round | kernel | result |
|---|---|---|
| gm96 | `d23053e3…` | WCD route ok (CHIP_ID1=01), QMP ready=1 phase=pcs, PCS 0x86868686, pipe 0x00000001; `handleUSBConnectionDone High Speed` |
| gm97 | `a7635663…` | + PIPE clock select (`sel=0x4`, mask 0x109 = 0) and lane 0 re-program (COM TYPEC=0x02020202); still High Speed |
| gm98 | `bc75af32…` | `usb-ss-probe=1`: lane 0 then lane 1 (COM TYPEC=0x03030303, status=0x02), role cycle at 127 s / 139 s; both lanes High Speed |
| gm99 | `bc75af32…` | C-C cable direct to Mac drd2: gpio122=1, TYPEC status=0x03, lane 1 then lane 0 probe; High Speed |
| gm100 | `a7b6dba1…` | DCFG.DEVSPD=4 in `XDCI_CONTROLLER_RESET` (dcfg=0x00200804), `note()` sleeps removed; still High Speed; cable e-marker says USB 2.0 only |

**gm97/gm98 evidence.** DWC3 `GDBGLTSSM` = `0x9cc20026` with LTSSM = 3
(Rx.Detect.Active) on every sample, DSTS CONNECTSPD = 0 (High Speed); host side
(`ioreg`): the iPad is behind a GenesysLogic USB3.1 Hub (1574) / USB2.1 Hub
(1552) pair, and that hub's SuperSpeed port 4 has `kPortStatConnectCount = 0`
over the whole session, i.e. neither side sees SuperSpeed terminations.

**gm99 (C-C cable, direct to Mac port drd2).** `gpio122` now reads 1, the QMP
COM TYPEC status reads `0x03` at bring-up (the CC logic drives the strap), so
`followOrientation()` re-programs lane 1 (`typec=0x03030303`); `usb-ss-probe`
then flips to lane 0 (`0x02020202`). Both lanes High Speed, LTSSM 3.

**gm100 (DCFG fix, kernel `a7b6dba1…`).** uke's `QcomDwc3.cpp` writes
`DCFG.DEVSPD = 4` (SuperSpeed Gen 1) in `XDCI_CONTROLLER_RESET`; our port had
only the old `if (!gSuperSpeed) DCFG &= ~7`. Added the write (and LPMCap bit 22
clear, `snps,usb2-gadget-lpm-disable`), removed the `note()` 1.2 s sleeps so the
lane re-program finishes before the Apple stack starts, and logged
`dcfg/dctl/gctl` in the diag line. Log: DCFG `0x00200804` (DEVSPD 4, LPMCap 0)
from the reset on, DCTL `0x80000000`, GCTL `0x00102000`; still
`handleUSBConnectionDone High Speed (480 Mbps)`, LTSSM 3, host SS port
`connect=2`, On time only +0.9 s over the round.

**Cable e-marker (host `ioreg`, Port-USB-C@3 SOP').** The C-C cable on the
iPad's Mac port answers Discover Identity as a passive cable with Cable VDO
`0x00082a40` (ioreg `<402a0800>`, little-endian): bits 2:0 = `000` = USB 2.0
only, bits 6:5 = 10b = 5 A, plug type 10b (Type-C), latency 0001. It is a 5 A
USB 2.0 charging cable, so the SuperSpeed pairs are not carried at all — this
explains why both device lanes and the host SS port see nothing.

**Conclusion / open point.** The device-side USB 3 path completes
(`[usb] ss: superSpeed ok`, `qmp: ready=1`, PCS started, DCFG.DEVSPD=4, PIPE
clock selected) and both cable orientations behave identically; the SuperSpeed
link is blocked by the cable (e-marker says USB 2.0 only). Next: retest with a
USB 3-capable C-C cable (5/10 Gbps or Thunderbolt; its e-marker bits 2:0 must
be non-zero), directly on the Mac. The lane strap gpio122 is driven by the
PMIC/CC logic, which this kernel does not run (no UCSI/PMIC GLINK owner);
`usb-ss-lane=0|1` overrides it and `usb-ss-probe=1` flips the lane once and
re-enters the role (both are diagnostic boot args).

## Diagnostic scaffolding removed (gm101/gm102)

`note()` and `stage()` no longer sleep (the 1.2 s sleeps were for crash-log
flushing; the whole bring-up now finishes at ~33.5 s), `BootLog.c` is back to
`LogPeriodMs = 2000`, and the diag line keeps `dcfg/dctl/gctl` on link changes.
gm101 reset at ~114 s with no panic and no configd USB configuration (the known
~10-15 % early-reset lottery, same signature as gm84); gm102 (same image,
kernel `60eeece2…`) ran the full 331 s: `[usb] uke stage=12 id=33313130` at
33.5 s, gpio122=0 (plug flipped), lane 0 QMP re-program, `handleUSBConnectionDone
High Speed (480 Mbps)`, address 1, configuration 1, AppleUSBDeviceMux
activated; a host-side ioreg poll saw the Apple device appear during the round.
`usb=1` is still passed by the image boot args, not by the default UEFI menu.

## usbmuxd / lockdownd over USB (gm107–gm110)

Same image (`cycles/gpu-metal-package49-clean/cycle-gm101-clean.img`, sha256
`7d9da75d…`, autoreset 330); gm107–gm110 all ran 330–331 s, 166 slots,
`write_errors=0`, no panic.

**Host protocol (macOS usbmuxd, `/var/run/usbmuxd`).** Both directions use a
16-byte header: `length` (LE, includes the header), `version=1`, `type=8`
(plist), `tag`, followed by the plist. A request with only a 4-byte length is
answered `{'MessageType': 'Result', 'Number': 6}`; with the full header
`ListDevices` returns the device. `ReadPairRecord` answers `Result 2` (no
record).

**gm107.** `usbmuxd` lists DeviceID 14, ProductID 4779 (`iPad`), LocationID
34603008, ConnectionSpeed 480000000, SerialNumber `ffff…ffff` (32 f's — the
device-side USB serial string is not reported). Over port 62078 lockdownd
answers `QueryType` → `com.apple.mobile.lockdown` and `GetValue`:
ProductVersion 27.0.1, BuildVersion 24A446, DeviceClass iPad, ProductType
iPad17,3, DeviceName iPad, UniqueDeviceID `ffff…ffff`, SerialNumber
`GetProhibited` (pre-session).

**gm108–gm110 (Pair).** With a host record (RSA 2048, PKCS#1 key, HostID =
uppercase SHA-1 of the cert, random SystemBUID) `Pair` returns
`{'Error': 'PasswordProtected', 'Request': 'Pair'}`. In gm110 the Pair sent at
09:39:40 was answered 37 s later (the Trust dialog was on screen and the user
tapped Trust), later attempts came back in ~2 s; in gm109 the script retried
every 2 s, which made the tablet pop a fresh Trust dialog on every attempt
while the host had already closed that connection. Holding the socket open
after `PasswordProtected` yields no further reply (85 s timeout). The tablet
has no passcode; both xnu menu entries carry `sheng-aks=1 sheng-aks-sls=3
offline-key-events=1`. Pair never succeeded, so `StartSession`, TLS and
`StartService com.apple.syslog_relay` (`SessionInactive` without a session)
are untested.

**Other host-side detail.** `SelectExtendedFunction(function 3)` still stalls
(`Did not find configuration … stallSetupRequest: c0 52 0000 0003 0001`) at
105.6 s in gm110: the device exposes only the AppleUSBMux function. In gm110
`keybagd` (pid 50) was reclaimed by `memorystatus` (long-idle-exit) at 349 s,
and `backboardd`/`imagent` are denied `mach-lookup
com.apple.mobile.keybagd.UserManager.xpc` by the sandbox.

**Conclusion / open point.** The USB data path works far enough for macOS
`usbmuxd` to see the iPad and for `lockdownd` to answer queries over the mux.
The Trust dialog appears on the home screen (desktop) and the user tapped
Trust, yet lockdownd still answers `PasswordProtected`; the tablet has no
passcode, so the lock-screen hypothesis is ruled out. Open point: why
lockdownd's lock-state query (owned AppleKeyStore `sheng-aks-sls=3` / keybagd)
still reports the device as password-protected. Debugging paused here at the
user's request.

## AKS selector trace and real-time syslog over USB (gm111–gm114)

**gm111 (package50, kernel `1d21644f…`, image `3ef7f366…`).** Added a bounded
`[aks]` trace to `package/KeyStoreProbe.cpp`. Log: `AppleKeyStore published
sls=3` at 29.5 s; selectors `0, 7, 14, 17, 35` answer `rc=0` (keybagd opens at
59 s, SpringBoard/MobileKeyBag state queries at 84–88 s); selector `10`
(wrap_key) fails `e00002bc` because `native_aks_device_id()` returns 0 without
`uke-aks-wrap=1`; selectors `107, 31, 57, 135, 142` return `e00002c7`
(unsupported). `Pair` sent at 09:56:51 answered `PasswordProtected` at
09:57:24 (Trust tapped).

**gm112 (same package, image `34fb31b7…`, boot arg `uke-aks-wrap=1`).**
Selector `10` (wrap_key, n=1,2) and `11` (unwrap_key, n=1,2,3) now succeed
(`rc=0`); `17/35` still `rc=0` with `sls=3`. `Pair` at 10:07:22 answered
`PasswordProtected` at 10:07:36 — so the software wrapping failure is not the
cause of `PasswordProtected`.

**gm113 (package51, kernel `4f073c4d…`, image `70c0a736…`, full watch-list
trace).** `[aks]` counts over 330 s: selector 17 ×4842, 35 ×1672, 7 ×193, open
×~200 (a daemon busy-polls device state), 10 ×20, 11 ×11, 31 ×18, 142 ×41
(all unsupported `e00002c7`), 107/57/135/2 once to four times unsupported.
`ReadPairRecord` now returns a 9365-byte host record (HostID
`102A2110-7649-4948-A49F-75BF4432BBD5`, created by macOS's own pairing when
Trust was tapped earlier). Using that record: `StartSession` succeeds
(`EnableSessionSSL=True`, TLSv1.2), `GetValue DeviceName` over TLS returns
`iPad`, `StartService com.apple.syslog_relay` returns `Port 49232,
EnableServiceSSL=True`, and after a TLS handshake on the relay port the
device streamed a real syslog line
(`Dec 14 12:28:53 iPad audiomxd(BTAudioHALPlugin)[115] <Error>: XPC server
error: Connection invalid`). That is the first working real-time log path over
USB.

**gm114 (same image, syslog capture + Pair).** After reboot the stored host
record gave `StartSession → InvalidHostID` until macOS paired again on the
Trust tap at 10:24:45; then `StartSession` (SessionID `1397110B-…`),
`StartService` (`Port 49247`) and a TLS relay stream worked (~203 MB in
~140 s — the stream is verbose, filter on the host). `Pair` with a fresh host
identity (HostID `C18AECF5…`) at 10:24:48 was answered `InvalidPairRecord`.
`lockdownd` syslog lines captured in that window were only XPC activity
bookkeeping.

**Conclusion / open point.** Real-time device logs over USB work: usbmuxd
`ReadPairRecord` → lockdownd `StartSession` (TLS) → `StartService
com.apple.syslog_relay` → TLS on the relay port. The host record is only
valid for the boot in which the device accepted the pairing (after a reboot it
answers `InvalidHostID` until Trust is tapped again). `Pair` from a new host
still does not complete (`PasswordProtected` before macOS's pairing,
`InvalidPairRecord` after); root-causing it needs a syslog capture taken while
the Pair request is pending.

## Data persistence and pairing across reboot (gm115–gm118)

**Root cause of the lost pair record.** The M6E baseline payload/menu used
`sheng-data-persist=0`; after enabling `sheng-data-persist=2` alone, gm115/gm116
still logged `NativeRamBlock: the persistent store holds no Data of this seed
(header 1); kept, Data runs from the seed: use Install and boot to start it
over`. `UniXNU/drivers/RamBlock/NativeRamBlock.cpp` says the store can only be
created anew by the boot menu's **Install and boot**, i.e. `data-reset=1`
(2 also asks for Setup).

**Change.** `scripts/prepare-muyu-s0-observe.py` gained `--persistent-data`:
rewrites `sheng-data-persist=0` to `=2` in both xnu menu entries and removes
`/chosen/ephemeral-storage` from the ADT when present (verified round-trip).

**Results.**
- `package52-persist`, gm115 (`cycle-gm115-persist.img`, sha256 `d4a7ba35…`):
  boot args contain `sheng-data-persist=2`; 330 s, 166 slots, no panic;
  pairing at 10:39:14 then `StartSession` + TLS syslog worked. Reboot gm116
  with the same image again answered `InvalidHostID` and the Trust dialog
  reappeared — persistence alone was not enough.
- gm117 (`cycle-gm117-install.img`, `data-reset=1`, sha256 `3ed63d221…`):
  no "holds no Data of this seed" line (Fresh overlay); pairing at 10:52:30
  (`StartSession` `50EEFB64-…`, relay port 49251); 330 s, no panic.
- gm118 (same image as gm115, **no** `data-reset`):
  `StartSession` succeeded immediately at 10:57:35 with **no** Trust dialog
  and no `InvalidHostID` (`SessionID 6F289CA7-1874-46E0-AD70-C60696617421`),
  `syslog_relay` port 49208, TLS stream; 330 s, 166 slots, no panic.
  Pairing records now survive reboot.

**Open point.** `lockdownd`'s `Pair` from a new host identity still fails
(`PasswordProtected` before macOS pairing, `InvalidPairRecord` after). A
syslog clue remains: iOS 27 `profiled(MobileKeyBag)` calls AKS selector 31,
which our owned AppleKeyStore answers `e00002c7`, producing
`Unexpected AppleKeyStore error: -536870201` and a persistent 17/35 state
polling loop. Pairing via macOS's own Trust flow works and persists.

## Notes for the next session

- The early-reset lottery (~10–15 %) is real: gm84's 54 s reset was one.
  Always keep a second round before blaming a change.
- Changing `board.toml` roots forces the full prelink closure to change
  (closure 39 → 58 kexts) and the kernel size class changes with it, but that
  alone is harmless (gm86).
- `muyu-cycle.sh`'s `blockdev --getsize64` step can fail while recovery is
  still settling; the window can be dumped by hand (`dd` skip = size/4096 −
  8192, 8192 blocks of 4096) and decoded with `read-board-log.py --decode`.
- `porting.toml` `usb` area was updated with this round's state; re-run
  `python3 ../UniXNU/scripts/porting-record.py check --device .` after editing.

## AKS selector 31: ABI probe and a failed state-DER response (gm119–gm123)

After the gm118 session, the remaining Pair blocker is selector 31.  The
AppleKeyStore.framework wrappers `_aks_get_configuration` and
`_aks_prederived_is_enabled` both call selector 31; `MKBGetDeviceConfigurations`
(`_MKBGetDeviceConfigurations` @ `0x1ae711c94`) is the call path:
`_handleToUse()` → `_aks_get_configuration(handle, &dict)`.  The wrapper
allocates a 0x8000 buffer, calls `IOConnectCallMethod` with one scalar input
(a bag handle) and no scalar output, and parses a DER SET returned through
`structureOutputDescriptor`.  Its CFDictionary fields identify the DER keys:
`gp` GracePeriod, `bd` BackOffDelay, `mua` MaxUnlockAttempts, `cf` ConfigFlags,
`uuuid`/`guuid` User/GroupUUID, `ri`/`rf`/`rti` Recovery*, `ms` MementoSupported,
`mbe` MementoBlobExists, `cmpg` MementoPasscodeGeneration, `cpg`
PasscodeGeneration, plus escrow periods / recovery params.  `MKBKeyBagCreateWithData`
calls `_aks_prederived_is_enabled` with the kernel handle as its scalar input.

- gm119–gm121 (package53; selector31 answered with `native_aks_encode_state`,
  the same DER as 17/35): all three reset to recovery about 130–140 s after
  boot (last 2-s flush ~97.7 s, i.e. just before selector 31 at ~101 s in
  gm118), no panic record.  They had not reached the post-31 steady state.
- gm122 control: the old gm115 image (same persistent Data, same boot args)
  ran 330 s / 166 slots / no panic.  The early reset is therefore caused by
  the new success response, not the device or data.
- gm123 (package54; selector31 now only logs and returns `kAksUnsupported`):
  330 s / 166 slots / no panic.  It recorded 11 calls from 100.069 to
  108.062 s: `MUYU AKS31 inCount=1 in0=0 in1=0 outCount=0 structOutSize=0
  structInSize=0 descriptor=1`.  The state DER is not a valid configuration
  dictionary (none of the config keys are present); returning it hangs the
  MobileKeyBag caller.
- Next: build `native_aks_encode_configuration` with the real `gp/bd/mua/cf/...`
  DER keys and sane values (integer fields + 16-byte UUID octet strings),
  retest in a persistent image, then check whether selector-31 trace disappears,
  17/35 polling stops, and Pair from a new host succeeds.

### gm124: a full configuration DER still hangs selector 31

gm124 (package55, image sha256 `22fee0b6…`, kernel `60d46b66…`) raised the
selector31 reply to a real configuration DER: numeric keys gp, bd, mua=10,
epp, etp, cf, ri, rf, rti, ms, mbe, cmpg, cpg plus 16-byte OCTET STRING
uuuid and guuid, all parsed from `_der_key_config_*` in AppleKeyStore.  It
still reset about 130–140 s after boot (last 2-s SHLOG flush at 89.7 s, before
the ~100 s selector31 call), just like gm119–121, so missing config keys were
not the whole cause.  The log-only/unsupported build gm123 remains the only
selector31 variant that completed 330 s; the submodule is reverted to it.

Other devices do not provide a selector31 implementation to copy.  Of 39 USB
areas in UniXNU device records, 34 are device-verified (nearly all sheng,
iPadOS 27/24A446, same AppleKeyStoreState) and their shared finding says:
"lockdownd completes Trust directly only in lock state 3. Any other state asks
for a passcode."  They set `aks-sls=3` and do not mention selector 31,
`aks_get_configuration` or Memento.  Muyu's gm118 already matches that level
(Trust, StartSession, persistent pairing record); selector31 is a remaining
veryu-specific side issue.

## gm149: USB authentication on the 8 GiB Data (2026-12-18)

gm149 (kernel `a07284f8…`, 8 GiB Data, `usb=1 log-sys=1 uke-aks-wrap=1`,
`-v -bravearktextconsole muyu-panic-console=1`, 300 s) enumerated over USB as
before.  The host's existing macOS pair record was still present
(`ReadPairRecord` returned 9373 bytes).  Using **that** record:

- `StartSession` succeeded: `SessionID 9F7058C7-A33F-44F4-826A-935AA2F7D864`
- `StartService com.apple.syslog_relay` returned port **49267**
- TLSv1.2 streaming worked (`/tmp/muyu-syslog-201143.log`).

A fresh custom host identity `Pair` returned `PasswordProtected` while the
tablet was on the lock screen; the known new-host/selector-31 limitation is
unchanged.  For the existing Mac host, USB authentication and real-time syslog
are working on the 8 GiB Data.

Observation: this boot's `OwnerData` volume showed
`F914C62A-AD00-47C6-8281-5746291C339A`, block count `1468928` (~5.6 GiB),
features `28.0.2`, ENOSPC=0, whereas gm147/gm148 showed
`58B481F8-4243-4430-BF60-DDD1638D4C6E`, 8 GiB.  The 8 GiB seed file still
reports 58B481F8/8 GiB.  Follow this up before relying on the seed identity.

## gm150: probe-clean boot, log-sys removed (2026-12-18)

With `log-sys=1`, the console flags, sheng-cpufreq and the governor all
removed (usb=1, uke-aks-wrap=1 and touch kept), USB still enumerated.  The
existing macOS host record gave StartSession with SessionID
`C29419BA-5360-4FBF-B733-8B6B5B8790FC` and syslog_relay port 49246, TLSv1.2.
So `log-sys=1` is not required for the verified USB auth/syslog path.  The
300 s cycle had ENOSPC=0 and Data volume F914C62A/5.6 GiB (unchanged from
gm149).
