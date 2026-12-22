#!/usr/bin/env python3
"""Host tests of the shared WCN rails helper (package/PianoWcnRails.h).

Compiles package/PianoWcnRailsHostTests.cpp and runs it. Nothing here touches
hardware: a PMIC/DRV-2 model applies the VRM commands and the test checks the
refcount (vote once, verify for the second client), release semantics
(withdraw only the enables the helper added), the voltage/mode rules, a rail
that cannot be read, a refused VRM transaction, the lock bound and bad
arguments. The rail table is package/MuyuWifiBoard.h (the board's nine rails).

usage: check-wcn-rails-host.py [--cxx c++]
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
        exe = Path(tmp) / ("wcn_rails_host.exe" if sys.platform == "win32" else "wcn_rails_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "package"),
                        str(ROOT / "package/PianoWcnRailsHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
