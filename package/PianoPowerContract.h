// SPDX-License-Identifier: BSD-2-Clause-Patent
// The piano power contract: what a native piano driver does for system sleep and idle, and what the kernel offers it.
// Ported from 7promac drivers/common/include/PianoPowerContract.h (commit 6a70da6).
//
// Differences on this port (see docs/POWER-PORT-AUDIT.md):
//   - our kernel has no k27 0061/0062 piano_pm symbols; ArmCpu's platform sleep (platform-sleep boot arg, ArmCpuSleep.h) is
//     the equivalent. The upstream kernel functions are declared weak, and pianopower's wrappers degrade when they are absent:
//     cpuidleLatencyHold() answers -1, sleepEnabled() false, the rest "unknown". A kernel that exports them binds them;
//   - there is no PianoA830 owner kext: llccIslandReady() answers false until an LLCC owner exists;
//   - cancelSystemSleep() goes through IOPMrootDomain's platform function and answers kIOReturnUnsupported on this kernel.
//
// The sequence a driver sees (upstream docs/power.md section 3):
//   1. IOPMrootDomain decides to sleep (idle, Apple menu, lid, power key).
//   2. kIOMessageSystemWillSleep to interested clients; then every driver in the power tree gets setPowerState(kOff) and
//      acknowledges (here: returns kIOPMAckImplied once done, synchronously, within 1 s).
//   3. The kernel freezes: every CPU parked, no thread runs, no polling thread wakes, nothing of the driver runs at all until
//      the wake. mach_absolute_time() does not advance across it, so the driver's timeouts and deadlines are not consumed by
//      the time asleep; hardware that changed meanwhile (cover, USB-C, charger) must be read again on wake.
//   4. The kernel itself polls the wake sources (power key, cover opening, keyboard status line, USB-C, a timer): a driver
//      arms nothing, except the keyboard's gpio95 latch (below). The power key press that woke the tablet is held by the
//      kernel until released, so PianoInput sees no press.
//   5. setPowerState(kOn) for every driver, then kIOMessageSystemHasPoweredOn; a full wake (display on).
//
// What kOff means (each driver, for what it owns): no activity that costs power (panel and backlight off, touch and keyboard
// scanning stopped, GPU in slumber, links in their low-power state), and every RPMh vote, interconnect bandwidth vote, clock
// and GDSC the driver holds released or at its floor: the APPS RSC replays its sleep set only when the CPU subsystem goes
// down, so any active vote left in place keeps CX and DDR up for the whole sleep. Never touch a register block whose clocks
// the driver just gated (DWC3's QSCRATCH with the glue clocks off resets the SoC). Interrupts a driver enabled at the GIC:
// disabled in kOff unless they are its wake line.
#ifndef PIANO_POWER_CONTRACT_H
#define PIANO_POWER_CONTRACT_H

#include <IOKit/IOService.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/pwr_mgt/RootDomain.h>
#include <libkern/c++/OSString.h>
#include <libkern/c++/OSBoolean.h>
#include <pexpert/pexpert.h>

extern "C" {
// Upstream: k27 0061/0062 (osfmk/arm64/piano_pm.c). Weak here: our kernel does not export them, and the prelink binds the
// imports to null (board.toml [kernel.prelink] uses scripts/muyu-prelink.py for exactly this).

// While held, no CPU idle state slower than MAX_EXIT_US to leave is entered (touch DMA: hold 2000 for a transfer). Returns a
// handle, -1 when all 8 slots are taken (then go on without one). Any context.
int piano_cpuidle_latency_hold(uint32_t max_exit_us) __attribute__((weak));
void piano_cpuidle_latency_release(int handle) __attribute__((weak));

// Upstream: piano-sleep=1: system sleep is suspend-to-idle. The last wake's source, as a number.
bool piano_sleep_enabled(void) __attribute__((weak));
int piano_s2idle_last_reason(void) __attribute__((weak));
const char *piano_s2idle_reason_name(int reason) __attribute__((weak));
}

namespace pianopower {

enum : unsigned long { kOff = 0, kOn = 1, kStateCount = 2 };

// Degrading wrappers for the weak upstream symbols.
inline int cpuidleLatencyHold(uint32_t max_exit_us)
{
	return piano_cpuidle_latency_hold ? piano_cpuidle_latency_hold(max_exit_us) : -1;
}
inline void cpuidleLatencyRelease(int handle)
{
	if (piano_cpuidle_latency_release) piano_cpuidle_latency_release(handle);
}
inline bool sleepEnabled() { return piano_sleep_enabled ? piano_sleep_enabled() : false; }
inline int s2idleLastReason() { return piano_s2idle_last_reason ? piano_s2idle_last_reason() : -1; }
inline const char *s2idleReasonName(int reason)
{
	return piano_s2idle_reason_name ? piano_s2idle_reason_name(reason) : "unknown";
}

// The two states every piano driver registers: kOff (nothing it owns powered or voted) and kOn (usable; needs the system on).
inline IOPMPowerState *
powerStates()
{
	static IOPMPowerState states[kStateCount] = {
		{ kIOPMPowerStateVersion1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 },
		{ kIOPMPowerStateVersion1, kIOPMPowerOn | kIOPMDeviceUsable, kIOPMPowerOn, kIOPMPowerOn, 0, 0, 0, 0, 0, 0, 0, 0 },
	};
	return states;
}

// In start(), once the hardware is up: joins the power tree where the platform expert puts the provider and asks for kOn, so
// that IOPMrootDomain takes the driver down before a sleep and up after it. PMstop() in stop().
inline IOReturn
join(IOService *driver)
{
	driver->PMinit();
	IOService::getPlatform()->PMRegisterDevice(driver->getProvider(), driver);
	IOReturn r = driver->registerPowerDriver(driver, powerStates(), kStateCount);
	if (r == kIOReturnSuccess) {
		driver->changePowerStateTo(kOn);
	}
	return r;
}

// A driver whose kOff/kOn takes longer than 1 s returns the worst case in microseconds from setPowerState instead of
// kIOPMAckImplied and calls acknowledgeSetPowerState() when done (at most 30 s, or IOPMrootDomain's watchdog fires).
constexpr IOReturn kAckNow = kIOPMAckImplied;

// Votes other blocks depend on: the GPU's host CX/MX/DDR votes on apps DRV-2 are the only HLOS votes for those resources,
// and the power tree's drivers go down in no fixed order. So the GPU owner powers the GPU down in its kOff and lowers those
// votes only in an IOPlatformSleepAction (PreSleep, after every driver acknowledged kOff), puts them back in its
// IOPlatformWakeAction (PostResume, before any driver's kOn), and keeps CX/MX at NOM_L1 unless told otherwise: a driver that
// needs CX while suspended is covered by that floor; at 0 the rails' votes go and only blocks already off in their kOff are
// safe. Refusing a suspend: a driver that cannot go down puts itself back up as it was and acknowledges; the suspend goes on
// without its saving. With k27 0064 and piano-sleep-cancel=1 it may also cancel the whole suspend (cancelSystemSleep
// below): nothing is suspended, PostResume and every driver's kOn follow at once. Only for a state the system must not sleep
// in, not for a lost saving: a cancelled sleep costs the whole suspend.

// The display's scanout (who reads the framebuffer from DDR while suspended): stopped only when the panel slice put the panel
// to sleep with the timing engines stopped ("piano-dpu-panel" property "asleep", and piano-dpu-panel-engines not 0); running
// when the slice is there and awake, or PianoDpu says so with a "piano-display-scanout" boolean (preferred when present:
// true while an engine fetches); unknown without the slice: the boot framebuffer then scans as ABL left it, so treat unknown
// as running.
enum class Scanout : uint8_t { unknown = 0, running = 1, stopped = 2 };

inline Scanout
displayScanout(IOService *dpu)
{
	if (dpu == nullptr) {
		return Scanout::unknown;
	}
	if (OSBoolean *b = OSDynamicCast(OSBoolean, dpu->getProperty("piano-display-scanout"))) {
		return b->isTrue() ? Scanout::running : Scanout::stopped;
	}
	OSString *panel = OSDynamicCast(OSString, dpu->getProperty("piano-dpu-panel"));
	if (panel == nullptr) {
		return Scanout::unknown;
	}
	if (!panel->isEqualTo("asleep")) {
		return Scanout::running;
	}
	uint32_t engines = 1;
	if (!PE_parse_boot_argn("piano-dpu-panel-engines", &engines, sizeof(engines))) {
		engines = 1;
	}
	return engines != 0 ? Scanout::stopped : Scanout::running;
}

// The LLCC ISLAND1 slice (SCID 12) as CX collapse needs it (reserved ways 0x7fffffff, no bonus ways): the LLCC owner reads
// the slice at every GPU boot and programs it; this asks it, reading the two words again (lock-free, any thread). False
// without an owner or before its first reading. Our LLCC numbers are not reconciled yet (docs/POWER-PORT-AUDIT.md 2.4).
inline bool
llccIslandReady()
{
	IOService *owner = IOService::copyMatchingService(IOService::serviceMatching("PianoA830"));
	if (owner == nullptr) {
		return false;
	}
	bool ready = false;
	const IOReturn r = owner->callPlatformFunction("piano-llcc-island-ready", false, &ready, nullptr, nullptr, nullptr);
	owner->release();
	return r == kIOReturnSuccess && ready;
}

// k27 0064: cancel the system sleep in progress. From the driver's kOff (setPowerState) or its IOPlatformSleepAction
// (PreSleep), thread context; WHO (its class name is fine, at most 31 bytes shown) and WHY (at most 95) go to the console.
// Through IOPMrootDomain's platform function, so a kext calling it links with any kernel: kIOReturnSuccess this suspend
// will not happen; kIOReturnUnsupported refused (no piano-sleep, or a kernel before 0064): the sleep goes on; kIOReturnNotReady
// no system sleep in progress; kIOReturnBusy too late.
inline IOReturn
cancelSystemSleep(const char *who, const char *why)
{
	IOService *root = IOService::getPMRootDomain();
	if (root == nullptr) {
		return kIOReturnNotReady;
	}
	return root->callPlatformFunction("piano-sleep-cancel", false, const_cast<char *>(who), const_cast<char *>(why), nullptr, nullptr);
}

// The keyboard's wake line: before acknowledging kOff with the cover open, set TLMM gpio95 INTR_CFG to latch rising edges
// (raw status, bit 4; detection edge, polarity high; enable bit 0 clear: nothing reaches the GIC) and clear its INTR_STATUS;
// the kernel then wakes on the latch. Clear INTR_STATUS again in kOn. Never gpio97.
constexpr uint32_t kKeyboardWakeGpio = 95;

} // namespace pianopower

#endif
