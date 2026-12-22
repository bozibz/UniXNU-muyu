#!/usr/bin/env python3
"""Host tests of the Bluetooth DRV-2 VRM sender (package/BtRpmh.h).

Compiles package/BtRpmhHostTests.cpp and runs it. Nothing here touches
hardware: an RSC model stores the TCS/command registers and completes the
triggered transaction, and the test checks the TCS choice (2, 1, 0), the
command words and control sequence, the reclaim, a stuck TCS and the argument
refusals.

usage: check-bt-rpmh-host.py [--cxx c++]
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
        exe = Path(tmp) / ("bt_rpmh_host.exe" if sys.platform == "win32" else "bt_rpmh_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "package"),
                        str(ROOT / "package/BtRpmhHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
