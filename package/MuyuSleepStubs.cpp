// SPDX-License-Identifier: BSD-2-Clause-Patent
// Symbols UkeSleep references that the Muyu board does not provide.  The
// watchdog tick is optional; the Wifi AHB wake hook belongs to the Wifi
// bring-up stage.
extern "C" void uke_gunyah_wdt_sleep_tick(void) {}
extern "C" void uke_wifi_ahb_wake(void) {}
// LegacyDisplayProbe27 names this optional boot-log hook with weak_import; a weak
// import does not resolve in a static kernel link, so provide a weak definition in
// the same archive (the BootLogStubs.c pattern: it links, and a strong board
// definition still wins).
extern "C" __attribute__((weak)) void boot_log_extra_text(const char *, unsigned) {}
