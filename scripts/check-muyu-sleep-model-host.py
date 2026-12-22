#!/usr/bin/env python3
"""Host tests of the offline sleep model (package/MuyuSleepModel.h).

Compiles package/MuyuSleepModelHostTests.cpp and runs it. Nothing here
touches hardware: the model has no MMIO, PSCI or SDAM I/O. The test checks the
policy gates (only the power key is simulated; SDAM writes refused while its
ownership is unknown), the acknowledgement set, the simulated-idle arm, the
power-key self-wake hold, the one-attempt rule and every fallback path.

usage: check-muyu-sleep-model-host.py [--cxx c++]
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
        exe = Path(tmp) / ("muyu_sleep_host.exe" if sys.platform == "win32" else "muyu_sleep_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "package"),
                        str(ROOT / "package/MuyuSleepModelHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
