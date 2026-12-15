#!/usr/bin/env python3
"""Host check for the muyu GPU port: run prepare-muyu-gmu.py and assert what the driver reads.

No compiler, no device: it generates the three headers into a temporary directory and checks
the constants the NativeAdreno driver depends on against the recorded muyu facts. Run it after
touching scripts/data/muyu-gmu-inputs.json, scripts/prepare-muyu-gmu.py, board.toml [gpu] or
drivers/Adreno740.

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
    inputs = json.loads((ROOT / "scripts/data/muyu-gmu-inputs.json").read_text())
    with tempfile.TemporaryDirectory(prefix="muyu-gmu-") as tmp:
        env = dict(os.environ, XNU_NATIVE_ADRENO="1")
        run = subprocess.run([sys.executable, str(ROOT / "scripts/prepare-muyu-gmu.py"),
                              "--out", tmp], env=env, capture_output=True, text=True)
        check("prepare-muyu-gmu.py exits 0", run.returncode == 0, run.stderr[-400:])
        if run.returncode != 0:
            return
        src = (Path(tmp) / "ShengGmuSource.h").read_text()
        votes = (Path(tmp) / "ShengGmuVotesSource.h").read_text()
        cmd = (Path(tmp) / "ShengGmuCommandDbSource.h").read_text()
        report = json.loads((Path(tmp) / "muyu-gmu-report.json").read_text())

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
                      for e in default_board["kernel"]["archives"]))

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
                             "build-native-adreno-kits.py", "build-adreno740-accelerator.py"]
            anchor = archives.index("build-fileset-release-reference.py --tree . --lto")
            ok = (include[-2:] == ["Adreno740", "AdrenoMetal"]
                  and archives[anchor - 4:anchor] == want_archives
                  and archives[anchor] == "build-fileset-release-reference.py --tree . --lto")
        check("select-muyu-gpu-board.py adds Adreno740/AdrenoMetal and the 4 archives before the release reference",
              ok, r1.stderr[-400:])
        r2 = subprocess.run([sys.executable, str(selector), str(board)], capture_output=True, text=True)
        check("select-muyu-gpu-board.py refuses a second application",
              r2.returncode != 0 and "exactly once" in r2.stderr)

    # the device copy of build-arm-driver.py must feed the archive the kits script and the kernel link expect
    arm_driver = (ROOT / "scripts/build-arm-driver.py").read_text(encoding="utf-8")
    check("build-arm-driver.py Adreno740 writes build/adreno740 (kits script + XNU ADRENO_ARCHIVE path)",
          "'Adreno740':'adreno740'" in arm_driver)
    check("build-arm-driver.py Adreno740 includes kits/muyu and build/sheng-gmu",
          "str(ROOT / 'kits/muyu')" in arm_driver and "str(ROOT / 'build/sheng-gmu')" in arm_driver
          and "kits/braveark" not in arm_driver.split("if component == 'Adreno740':", 1)[-1].split("\n#", 1)[0])

    print()
    if FAILS:
        print("FAILED: %d check(s): %s" % (len(FAILS), ", ".join(FAILS)))
        raise SystemExit(1)
    print("PASS: %d checks" % TOTAL)


if __name__ == "__main__":
    main()
