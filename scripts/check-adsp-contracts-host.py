#!/usr/bin/env python3
"""Host tests of the ported ADSP/USB contracts (package/PianoAdspContract.h,
PianoUsbcContract.h, PmicSnapshot.h).

Compiles package/AdspContractsHostTests.cpp and runs it. Nothing here touches
hardware: it pins the shared constants and struct layouts, and the truth table
of piano_usbc_observation_fresh (version, owned, ready, valid, connector,
status byte bounds, the monotonic time window).

usage: check-adsp-contracts-host.py [--cxx c++]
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
        exe = Path(tmp) / ("adsp_contracts_host.exe" if sys.platform == "win32" else "adsp_contracts_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "package"),
                        str(ROOT / "package/AdspContractsHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
