#!/usr/bin/env python3
"""Host tests of the kernel-wide secure-call lock (package/PianoScmLock.h).

Compiles package/PianoScmLockHostTests.cpp and runs it. Nothing here touches
hardware: take/give, nested holds, contention with a take-over past the bound,
a lost hold, an unbalanced give, bad arguments, and two kexts (two locks, one
word, two hold mutexes) in real threads that must never be in the section at
the same time.

usage: check-scm-lock-host.py [--cxx c++]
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
        exe = Path(tmp) / ("scm_lock_host.exe" if sys.platform == "win32" else "scm_lock_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "package"),
                        str(ROOT / "package/PianoScmLockHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
