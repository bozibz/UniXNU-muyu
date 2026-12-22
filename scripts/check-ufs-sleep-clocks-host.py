#!/usr/bin/env python3
"""Host tests of the UFS sleep clock/GDSC sequence (drivers/ShengUfs/UfsSleepClocks.h).

Compiles drivers/ShengUfs/tests/UfsSleepClocksHostTests.cpp and runs it.
Nothing here touches hardware: a software GCC/TCSR model follows the enable
bits, completes the GDSC power up/down polls (or not, on purpose) and records
the write order. The test checks the suspend order, the reverse wake order,
the retain-ff/collapse bits, the 200/2000 us budgets, a collapse that never
completes (rollback) and a branch that never wakes.

usage: check-ufs-sleep-clocks-host.py [--cxx c++]
"""
import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cxx", default="c++")
    args = ap.parse_args(argv[1:])
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("ufs_sleep_host.exe" if sys.platform == "win32" else "ufs_sleep_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "drivers/ShengUfs"),
                        str(ROOT / "drivers/ShengUfs/tests/UfsSleepClocksHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
