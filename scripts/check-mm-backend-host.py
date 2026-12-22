#!/usr/bin/env python3
"""Host tests of MuyuMmBackend.h (PianoMmVotes over MuyuRpmhRscBatch).

Compiles package/MuyuRpmhRsc.c + package/MuyuMmBackendHostTests.c and runs it.
Nothing here touches hardware: a software DRV-2 model acks the TCS commands and
a synthetic AOP command-db holds mxc.lvl, mmcx.lvl and MM1.

usage: check-mm-backend-host.py [--cc gcc]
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
    ap.add_argument("--cc", default="cc")
    args = ap.parse_args(argv[1:])
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("mm_backend.exe" if sys.platform == "win32" else "mm_backend")
        subprocess.run([args.cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "package"),
                        str(ROOT / "package/MuyuRpmhRsc.c"), str(ROOT / "package/MuyuMmBackendHostTests.c"),
                        "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cc)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
