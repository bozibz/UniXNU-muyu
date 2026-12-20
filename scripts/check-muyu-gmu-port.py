#!/usr/bin/env python3
"""Host check for the muyu GPU port: run prepare-muyu-gmu.py and assert what the driver reads.

Legacy gate for the original in-tree drivers/Adreno740 snapshot. The GM full-driver state
(feeds.toml Adreno740/AdrenoMetal/GopFramebuffer pins, build-adreno740-kits.py and the
38-patch device series) supersedes these expectations; this script is kept for archaeology
only and is no longer run by the macOS workflow.

usage: check-muyu-gmu-port.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAILS = []
TOTAL = 0


def check(name, ok, detail=""):
    global TOTAL
    TOTAL += 1
    print("%-4s %s%s" % ("PASS" if ok else "FAIL", name, (" — " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def main():
    inputs = json.loads((ROOT / "scripts/data/muyu-gpu27-inputs.json").read_text())
    env = dict(os.environ, XNU_NATIVE_ADRENO="1")
    run = subprocess.run([sys.executable, str(ROOT / "scripts/prepare-muyu-gmu.py")],
                         env=env, capture_output=True, text=True)
    check("prepare-muyu-gmu.py exits 0", run.returncode == 0, run.stderr[-400:])
    if run.returncode != 0:
        return
    out = ROOT / "build/sheng-gmu"
    src = (out / "ShengGmuSource.h").read_text()
    votes = (out / "ShengGmuVotesSource.h").read_text()
    cmd = (out / "ShengGmuCommandDbSource.h").read_text()
    report = json.loads((out / "muyu-gpu-report.json").read_text())

    def macro(text, name):
        m = re.search(r"#define\s+%s\s+\(?([^)\s]+(?:\)[^)\s]*)?\)?" % re.escape(name), text)
        return m.group(1) if m else None

    # chip / firmware identity — Adreno 735 reports the same 0x43030b00 as uke's A732
    check("SHENG_GMU_CHIP_ID is 0x43030b00", "UINT32_C(0x43030b00)" in src)
    check("SHENG_GMU_FW_CHIP_ID is 0x70b0000 (CM3 literal)", "UINT32_C(0x70b0000)" in src)
    check("SHENG_GMU_CORE_GPU_DELTA is 0x68000", "SHENG_GMU_CORE_GPU_DELTA 0x68000u" in src)
    check("SHENG_GMU_FIRMWARE_BYTES is 80680", "SHENG_GMU_FIRMWARE_BYTES 80680u" in src)
    check("GMU firmware sha256 is muyu's pin",
          "0x43,0x5c,0x7b,0xac,0x9a,0x32,0x8b,0x8a,0x10,0x0d,0xf9,0x30,0xb8,0x4b,0x65,0xb4,"
          "0xd5,0x79,0xe4,0x2b,0xe4,0x47,0x85,0xd0,0xe6,0x0e,0x37,0x29,0x29,0x1b,0xb8,0x64" in src)

    # five windows in ShengGmu.c enum order
    want_windows = "{0x3d68000,0x3d50000,0xb280000,0x3d00000,0x3d9e000}"
    check("window bases (gmu, rscc, gmu_pdc, gpu, cx_misc)", want_windows in src)
    check("window sizes", "{0x37000,0x10000,0x10000,0x40000,0x1000}" in src)
    check("RSC/PDC setup has 19 writes", "SHENG_GMU_RSC_SETUP_COUNT 19u" in src)

    # reserved GMU pool: board.toml [gpu] gmu_pool_base/bytes, GPU pool at +22 MiB
    check("SHENG_GMU_POOL_BASE 0xc8000000", "SHENG_GMU_POOL_BASE UINT64_C(0xc8000000)" in src)
    check("SHENG_GMU_POOL_BYTES 0x2000000", "SHENG_GMU_POOL_BYTES 33554432u" in src)
    check("SHENG_GPU_POOL_BASE 0xc9600000",
          "SHENG_GPU_POOL_BASE (UINT64_C(0xc8000000) + UINT64_C(0x1600000))" in src)
    check("SHENG_GPU_POOL_BYTES 0x800000", "SHENG_GPU_POOL_BYTES 0x800000u" in src)

    # OPP tables: muyu's 11 GPU levels + off, 2 GMU levels + off, 7 bandwidths
    check("SHENG_GPU_OPPS 12 (11 levels + off)", "#define SHENG_GPU_OPPS 12u" in votes)
    check("SHENG_GMU_OPPS 3 (220/550 MHz + off)", "#define SHENG_GMU_OPPS 3u" in votes)
    check("SHENG_GPU_BANDWIDTHS 7", "#define SHENG_GPU_BANDWIDTHS 7u" in votes)
    check("top GPU OPP 1100 MHz level 432", "{1100000000,432,16500000,1,2687459325}," in votes)
    check("lowest GPU OPP 255 MHz level 56", "{255000000,56,2136718,1,2284806141}," in votes)
    check("GMU OPPs 220/550 MHz levels 64/128",
          "{220000000,64,0,0,0}," in votes and "{550000000,128,0,0,0}," in votes)
    check("BCM policy SH0 16 / MC0 4 / ACV fixed perfmode 8 @ 16500000 kbps",
          "{.buswidth=16,.fixed=0,.perfmode=0,.perfmode_kbps=0}," in votes
          and "{.buswidth=4,.fixed=0,.perfmode=0,.perfmode_kbps=0}," in votes
          and "{.buswidth=0,.fixed=1,.perfmode=8,.perfmode_kbps=16500000}," in votes)

    # command-db
    check("command-db 0x81c60000 + 0x20000",
          "SHENG_GMU_COMMAND_DB_BASE UINT64_C(0x81c60000)" in cmd
          and "SHENG_GMU_COMMAND_DB_BYTES 131072u" in cmd)

    # driver profile: A735 and A732 share chip id 0x43030b00; the imported driver must know it
    profile = (ROOT / "drivers/Adreno740/NativeAdrenoProfile.cpp").read_text()
    check("imported NativeAdreno knows chip id 0x43030b00", "0x43030b00u" in profile)
    check("imported profile carries muyu's UBWC swizzle 6", "/*ubwc_swizzle*/6" in profile or "6u" in profile)

    # recorded facts agree with each other
    check("streams 0/2/5", (inputs["dt"]["streams"] == {"user": 0, "secure": 2, "gmu": 5}))
    check("zap reservation 0x9899a000 + 0x2000",
          inputs["dt"]["zap"]["base"] == 0x9899a000 and inputs["dt"]["zap"]["bytes"] == 0x2000)
    check("zap pin is muyu's (not uke's)",
          inputs["firmware"]["zap"]["sha256"].startswith("463ba9b7"))
    check("report says no hardware run yet", report["hardware_ready"] is False)

    # ADT builder: --gmu-pool adds /chosen/gmu-memory, default output is byte-identical to no flag
    with tempfile.TemporaryDirectory(prefix="muyu-adt-") as tmp:
        base = Path(tmp) / "base.bin"
        pool = Path(tmp) / "pool.bin"
        r1 = subprocess.run([sys.executable, str(ROOT / "scripts/make-muyu-adt.py"),
                             "--dram-size", "0x230000000", "--output", str(base)],
                            capture_output=True, text=True)
        r2 = subprocess.run([sys.executable, str(ROOT / "scripts/make-muyu-adt.py"),
                             "--dram-size", "0x230000000", "--gmu-pool", "0xc8000000:0x2000000",
                             "--output", str(pool)], capture_output=True, text=True)
        ok = r1.returncode == 0 and r2.returncode == 0
        if ok:
            b, p = base.read_bytes(), pool.read_bytes()
            ok = (b"gmu-memory" not in b and b"gmu-memory" in p
                  and b"\x00\x00\x00\xc8\x00\x00\x00\x00\x00\x00\x00\x02\x00\x00\x00\x00" in p)
        check("make-muyu-adt.py --gmu-pool adds /chosen/gmu-memory only when asked", ok,
              (r1.stderr + r2.stderr)[-300:])

    # board selection: the default board.toml carries no GPU wiring (existing defconfigs keep building);
    # select-muyu-gpu-board.py injects components + archives in order and refuses a second application.
    import shutil
    import tomllib

    default_board = tomllib.loads((ROOT / "board.toml").read_text(encoding="utf-8"))
    check("default board.toml selects no GPU component or archive",
          "Adreno740" not in default_board["components"]["include"]
          and not any(e.startswith("component:Adreno740") or "adreno" in e or "gmu" in e
                      for e in default_board["kernel"]["archives"])
          and "gmu-memory" not in default_board.get("adt", {}).get("chosen", {}))

    selector = ROOT / "scripts/select-muyu-gpu-board.py"
    with tempfile.TemporaryDirectory(prefix="muyu-board-") as tmp:
        board = Path(tmp) / "board.toml"
        shutil.copyfile(ROOT / "board.toml", board)
        r1 = subprocess.run([sys.executable, str(selector), str(board)], capture_output=True, text=True)
        ok = r1.returncode == 0
        if ok:
            picked = tomllib.loads(board.read_text(encoding="utf-8"))
            include = picked["components"]["include"]
            archives = picked["kernel"]["archives"]
            want_archives = ["prepare-muyu-gmu.py", "component:Adreno740",
                             "build-adreno740-kits.py", "build-adreno740-accelerator.py"]
            want_components = ["Adreno740", "AdrenoMetal", "AdrenoFirmware", "AdrenoPM4",
                               "ArmSmmu4K", "AirNir"]
            anchor = archives.index("build-fileset-release-reference.py --tree . --lto")
            ok = (include[-6:] == want_components
                  and archives[anchor - 4:anchor] == want_archives
                  and archives[anchor] == "build-fileset-release-reference.py --tree . --lto"
                  and picked["adt"]["chosen"]["gmu-memory"]["bytes"]["reg"]
                  == "000000c8000000000000000200000000")
        check("select-muyu-gpu-board.py adds the full GM driver set, the 4 archives and /chosen/gmu-memory (0xc8000000/32 MiB)",
              ok, r1.stderr[-400:])
        r2 = subprocess.run([sys.executable, str(selector), str(board)], capture_output=True, text=True)
        check("select-muyu-gpu-board.py refuses a second application",
              r2.returncode != 0 and "exactly once" in r2.stderr)
        # --no-accelerator is now only a bisect switch; the base driver archives stay the same.
        board2 = Path(tmp) / "board-noaccel.toml"
        shutil.copyfile(ROOT / "board.toml", board2)
        r3 = subprocess.run([sys.executable, str(selector), "--no-accelerator", str(board2)],
                            capture_output=True, text=True)
        ok3 = r3.returncode == 0
        if ok3:
            picked2 = tomllib.loads(board2.read_text(encoding="utf-8"))
            a2 = picked2["kernel"]["archives"]
            anchor2 = a2.index("build-fileset-release-reference.py --tree . --lto")
            ok3 = (a2[anchor2 - 3:anchor2] == ["prepare-muyu-gmu.py", "component:Adreno740",
                                               "build-adreno740-kits.py"]
                   and "build-adreno740-accelerator.py" not in a2
                   and picked2["components"]["include"][-6:] == want_components)
        check("select-muyu-gpu-board.py --no-accelerator omits only the accelerator archive", ok3, r3.stderr[-400:])

        # the GPU defconfig is the logo config + CONFIG_XNU_NATIVE_ADRENO: both selectors apply, GPU first.
        # build-muyu-gop-legacy-27.py compiles GpuPowerProbe.cpp against build/sheng-gmu and build/adreno740/include,
        # so the GPU archives must precede the display archive in [kernel] archives.
        board3 = Path(tmp) / "board-gpu-logo.toml"
        shutil.copyfile(ROOT / "board.toml", board3)
        r4 = subprocess.run([sys.executable, str(selector), str(board3)],
                            capture_output=True, text=True)
        r5 = subprocess.run([sys.executable, str(ROOT / "scripts/select-muyu-logo-board.py"), str(board3)],
                            capture_output=True, text=True)
        ok4 = r4.returncode == 0 and r5.returncode == 0
        if ok4:
            picked3 = tomllib.loads(board3.read_text(encoding="utf-8"))
            a3 = picked3["kernel"]["archives"]
            anchor3 = a3.index("build-fileset-release-reference.py --tree . --lto")
            ok4 = (a3[anchor3 - 5:anchor3] == ["prepare-muyu-gmu.py", "component:Adreno740",
                                               "build-adreno740-kits.py", "build-adreno740-accelerator.py",
                                               "build-muyu-gop-legacy-27.py"]
                   and picked3["components"]["include"][-9:] == want_components + ["GopFramebuffer",
                                                                                   "QcomGeniSpi",
                                                                                   "ShengNovatekTouch"]
                   and picked3["kernel"].get("embedded_components") == {"GopFramebuffer": "build-muyu-gop-legacy-27.py"})
        check("GPU selector then logo selector: GPU archives precede the display archive (probe sees build/sheng-gmu)",
              ok4, (r4.stderr + r5.stderr)[-400:])
        board4 = Path(tmp) / "board-logo-gpu.toml"
        shutil.copyfile(ROOT / "board.toml", board4)
        r6 = subprocess.run([sys.executable, str(ROOT / "scripts/select-muyu-logo-board.py"), str(board4)],
                            capture_output=True, text=True)
        r7 = subprocess.run([sys.executable, str(selector), "--no-accelerator", str(board4)],
                            capture_output=True, text=True)
        wrong_order = False
        if r6.returncode == 0 and r7.returncode == 0:
            a4 = tomllib.loads(board4.read_text(encoding="utf-8"))["kernel"]["archives"]
            wrong_order = a4.index("build-muyu-gop-legacy-27.py") < a4.index("prepare-muyu-gmu.py")
        check("logo selector then GPU selector is the wrong order (display archive ends up before prepare-muyu-gmu.py)",
              wrong_order)

    # the device copy of build-arm-driver.py must feed the archive the kits script and the kernel link expect
    arm_driver = (ROOT / "scripts/build-arm-driver.py").read_text(encoding="utf-8")
    check("build-arm-driver.py Adreno740 writes build/adreno740 (kits script + XNU ADRENO_ARCHIVE path)",
          "'Adreno740':'adreno740'" in arm_driver)
    check("build-arm-driver.py Adreno740 includes kits/muyu and build/sheng-gmu",
          "str(ROOT / 'kits/muyu')" in arm_driver and "str(ROOT / 'build/sheng-gmu')" in arm_driver
          and "kits/braveark" not in arm_driver.split("if component == 'Adreno740':", 1)[-1].split("\n#", 1)[0])

    # uke's Adreno bring-up probe + cliffs GpuPowerBoard + DCVS OPPs live in package/ (= kits/muyu in the build tree)
    probe = (ROOT / "package/GpuPowerProbe.cpp").read_text(encoding="utf-8", errors="replace")
    board_h = (ROOT / "package/GpuPowerBoard.h").read_text(encoding="utf-8", errors="replace")
    dcvs = ROOT / "package/GpuDcvsOpps.h"
    check("package/GpuPowerProbe.cpp is uke's Adreno probe (gpu-power, DCVS OPPs, idle/revote hooks)",
          'PE_parse_boot_argn("gpu-power"' in probe and '#include "GpuDcvsOpps.h"' in probe
          and "native_gpu_idle" in probe and "native_gpu_revote_now" in probe
          and "native_gpu_dcvs[15]" in probe and "native_gpu_power_stage" in probe)
    check("package/GpuPowerBoard.h is the cliffs layout (CX GDSCR 0x908c, cfg_ahb 0x010, AHB 0x90c8, GMU 0x90e4)",
          "#define GPB_CC_CX_GDSCR 0x908c" in board_h and "#define GPB_GCC_GPU_CFG_AHB 0x010" in board_h
          and "#define GPB_CC_AHB_CLK 0x90c8" in board_h and "#define GPB_CC_CX_GMU_CLK 0x90e4" in board_h
          and "#define GPB_CC_CX_GDS_HW_CTRL 0x90a0" in board_h)
    check("package/GpuDcvsOpps.h loads the GMU OPP table and rejects malformed ones",
          dcvs.is_file() and '#include "AdrenoHfiStartup.h"' in dcvs.read_text(encoding="utf-8")
          and "config.gpu[0].hz" in dcvs.read_text(encoding="utf-8"))

    # the 24A446 display archive (build-muyu-gop-legacy-27.py) compiles the probe only with the Adreno driver linked,
    # and LegacyDisplayProbe27.cpp starts it through a weak import
    gop_legacy = (ROOT / "scripts/build-muyu-gop-legacy-27.py").read_text(encoding="utf-8")
    probe27 = (ROOT / "package/LegacyDisplayProbe27.cpp").read_text(encoding="utf-8")
    check("build-muyu-gop-legacy-27.py compiles GpuPowerProbe.cpp only when XNU_NATIVE_ADRENO=1",
          "XNU_NATIVE_ADRENO" in gop_legacy and "kits/muyu/GpuPowerProbe.cpp" in gop_legacy
          and "*([adreno_obj] if adreno_enabled else [])" in gop_legacy
          and "drivers/Adreno740" in gop_legacy and "build/sheng-gmu" in gop_legacy)
    check("LegacyDisplayProbe27.cpp calls sheng_gpu_power_probe through a weak import",
          "void sheng_gpu_power_probe(void) __attribute__((weak_import))" in probe27
          and "if (&sheng_gpu_power_probe) sheng_gpu_power_probe();" in probe27)
    votes_c = (ROOT / "package/ShengGmuVotes.c").read_text(encoding="utf-8")
    check("package/ShengGmuVotes.c is uke's (sheng_gmu_build_fail counter + ShengGmuPerfVote for DCVS)",
          "volatile uint32_t sheng_gmu_build_fail;" in votes_c and "unsigned ShengGmuPerfVote(unsigned perf,unsigned *bandwidth)" in votes_c)
    check("build-muyu-gop-legacy-27.py defines weak shims for the probe's 17-line-only imports and kernel hooks",
          all(name in gop_legacy for name in ("native_hid_input_events", "native_usb_stats", "native_buttons_stats",
                                               "native_backlight_stats", "native_bluetooth_stats",
                                               "boot_progress_ext", "sheng_cpufreq_probe", "native_adreno_trace_stage",
                                               "native_legacy_last_display_wait", "native_legacy_direct",
                                               "native_audio_probe_stats",
                                               "native_keyboard_hid_stats", "native_cpufreq_row", "sheng_cpufreq_poll",
                                               "native_adreno_accelerator_allocate", "native_adreno_accelerator_instance_size",
                                               "__GLOBAL__sub_I_NativeAdrenoAccelerator.cpp",
                                               "iokit_physical_descriptor_close_notify", "native_pmap_user_mappings")))
    # The GPU kernel's unresolved weak references become ld64 weak binds in the chained-fixups
    # imports table, which XnuPrelink's kc_image.py rejects. scripts/muyu-prelink.py (board.toml
    # [kernel.prelink] tool) parses the imports, binds weak ones to null and runs emit_prelink.
    prelink_tool = (ROOT / "scripts/muyu-prelink.py")
    prelink_tool_text = prelink_tool.read_text(encoding="utf-8") if prelink_tool.is_file() else ""
    board_text = (ROOT / "board.toml").read_text(encoding="utf-8")
    check("board.toml [kernel.prelink] tool is scripts/muyu-prelink.py",
          "\n[kernel.prelink]\n" in board_text
          and 'tool = "scripts/muyu-prelink.py"' in board_text.split("\n[kernel.prelink]\n", 1)[1].split("\n[", 1)[0])
    check("scripts/muyu-prelink.py parses chained imports, binds only weak imports to null and runs emit_prelink",
          "def parse_imports(" in prelink_tool_text and "Chained bind to non-weak import" in prelink_tool_text
          and "weak_bind_sites_zeroed" in prelink_tool_text and "emit_prelink.main()" in prelink_tool_text
          and "kits/XnuPrelink" in prelink_tool_text)
    probe27_text = (ROOT / "package/LegacyDisplayProbe27.cpp").read_text(encoding="utf-8")
    check("with the Adreno driver linked the probe leaves GPU trace/fences and boot_log_export_put to their real owners",
          "#ifndef MUYU_NATIVE_ADRENO" in probe27_text and "-DMUYU_NATIVE_ADRENO=1" in gop_legacy
          and "-Dboot_log_export_put=muyu_gpu_probe_unused_boot_log_export_put" in gop_legacy
          and "int boot_log_export_put(uint32_t generation, uint32_t total, uint32_t offset, const void *data, uint32_t size) {" in
          (ROOT / "package/BootLog.c").read_text(encoding="utf-8"))

    # GMU Pool reservation reaches the real 24A446 firmware build line (build-muyu-firmware.yml + verify-firmware-fd.py)
    gmu_patch = ROOT / "patches/uefi/muyu-gmu-pool.patch"
    gmu_patch_text = gmu_patch.read_text(encoding="utf-8") if gmu_patch.is_file() else ""
    check("patches/uefi/muyu-gmu-pool.patch reserves the 0xc8000000/32 MiB GMU Pool after DXE_Heap",
          gmu_patch.is_file() and '{"GMU Pool",            0xC8000000, 0x02000000' in gmu_patch_text
          and "Reserv, WRITE_BACK_XN" in gmu_patch_text and "DXE_Heap" in gmu_patch_text)
    fw_workflow = (ROOT / ".github/workflows/build-muyu-firmware.yml").read_text(encoding="utf-8")
    check("build-muyu-firmware.yml applies muyu-gmu-pool.patch before Configure muyu",
          "Reserve the NativeAdreno GMU Pool in MemoryMapLib" in fw_workflow
          and "patches/uefi/muyu-gmu-pool.patch" in fw_workflow
          and fw_workflow.index("muyu-gmu-pool.patch") < fw_workflow.index("- name: Configure muyu")
          and "gmu_pool_patch_sha256=" in fw_workflow)
    verify_fd = (ROOT / "scripts/verify-firmware-fd.py").read_text(encoding="utf-8")
    check("verify-firmware-fd.py requires the GMU Pool marker and 0xc8000000:0x02000000 descriptor in FVMAIN",
          "def verify_gmu_pool(" in verify_fd and 'GMU_POOL_MARKER = b"GMU Pool"' in verify_fd
          and "GMU_POOL_BASE = 0xC8000000" in verify_fd and "GMU_POOL_BYTES = 0x02000000" in verify_fd
          and "verify_gmu_pool(expanded)" in verify_fd)
    check("build-muyu-firmware.yml rebuilds the FD on pushes to the muyu-gpu branch",
          re.search(r"push:\n\s+branches:\n\s+- muyu-ipados27\n\s+- muyu-gpu\n", fw_workflow) is not None)

    # macOS CI line: the GPU defconfig is kernel-only, selects the GPU stack before the display stack,
    # and the runner toolchain report groups the logo/GPU kernel condition explicitly
    macos_workflow = (ROOT / ".github/workflows/muyu-macos.yml").read_text(encoding="utf-8")
    # Anchor on the multi-line block (line 137 has the same prefix followed by "revision=...").
    gpu_inputs = macos_workflow.index('if [ "$DEFCONFIG" = muyu-gpu_defconfig ]; then\n')
    gpu_inputs_block = macos_workflow[gpu_inputs:macos_workflow.index("\n          fi\n", gpu_inputs)]
    check("muyu-macos.yml checks muyu-gpu_defconfig as kernel-only and selects GPU before display",
          '[ "$STEPS" = kernel ] || fail "The GPU bring-up configuration builds a kernel only"' in gpu_inputs_block
          and "select-muyu-gpu-board.py --no-accelerator device/board.toml" in gpu_inputs_block
          and "select-muyu-logo-board.py device/board.toml" in gpu_inputs_block
          and gpu_inputs_block.index("select-muyu-gpu-board.py") < gpu_inputs_block.index("select-muyu-logo-board.py"))
    check("muyu-macos.yml toolchain report groups the logo/GPU kernel condition explicitly",
          'if [ "$DEFCONFIG" = muyu-logo_defconfig ] || { [ "$DEFCONFIG" = muyu-gpu_defconfig ] && [ "$STEPS" = kernel ]; }; then'
          in macos_workflow)

    print()
    if FAILS:
        print("FAILED: %d check(s): %s" % (len(FAILS), ", ".join(FAILS)))
        raise SystemExit(1)
    print("PASS: %d checks" % TOTAL)


if __name__ == "__main__":
    main()
