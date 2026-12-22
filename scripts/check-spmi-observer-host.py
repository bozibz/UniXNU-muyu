#!/usr/bin/env python3
"""Host tests of the shared SPMI observer (package/SpmiObserver.h).

Compiles package/SpmiObserverHostTests.cpp and runs it. Nothing here touches
hardware: an arbiter model supplies the version/count, the APID map and owner
table, and one observer channel per APID, and the test checks the APID lookup,
multi-byte reads and packing, retries (a denial is final), the timeout drain,
readStable and the invalid-APID guard.

usage: check-spmi-observer-host.py [--cxx c++]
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
        exe = Path(tmp) / ("spmi_observer_host.exe" if sys.platform == "win32" else "spmi_observer_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "package"),
                        str(ROOT / "package/SpmiObserverHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
