#!/usr/bin/env python3
"""Host tests of the Bluetooth stable local address (package/Address.h).

Compiles package/AddressHostTests.cpp and runs it. Nothing here touches
hardware: the test checks the validity rules (unicast, not all-zero/all-ones)
and the domain-separated FNV-1a derivation against golden values, including
determinism, the locally-administered bit, and every refusal.

usage: check-bt-address-host.py [--cxx c++]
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
        exe = Path(tmp) / ("bt_address_host.exe" if sys.platform == "win32" else "bt_address_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "package"),
                        str(ROOT / "package/AddressHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
