#!/usr/bin/env python3
"""Host tests of the shared SPMI transaction lock and channel primitives (package/PianoSpmi.h).

Compiles package/PianoSpmiHostTests.cpp and runs it. Nothing here touches
hardware: the test models the arbiter channel as registers and the lock's
interrupt mask as a per-nesting-level state, and checks take/give, nesting,
the bound's take-over, a lost hold, the command word and byte packing, the
retries outside the hold, the drain after a timeout inside it, a denied read
being final, and readStable.

usage: check-spmi-host.py [--cxx c++]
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
        exe = Path(tmp) / ("spmi_host.exe" if sys.platform == "win32" else "spmi_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "package"),
                        str(ROOT / "package/PianoSpmiHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
