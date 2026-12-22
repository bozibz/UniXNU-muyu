#!/usr/bin/env python3
"""Host tests of the shared multimedia votes (package/PianoMmVotes.h).

Compiles package/PianoMmVotesHostTests.cpp and runs it. Nothing here touches
hardware: the test models apps DRV-2 as a map of the votes it holds and checks
one client against PianoVideo's pre-helper rules over every short sequence,
two clients (a release never drops the other's need, the highest floor wins,
only what changes is sent), failures (refused transaction rollback, no level,
no address, busy lock, lost lock, bad arguments), real threads (never two
transactions at once, words agree with the model) and the cmd-db reader.

usage: check-mm-votes-host.py [--cxx c++]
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
        exe = Path(tmp) / ("mm_votes_host.exe" if sys.platform == "win32" else "mm_votes_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "package"),
                        str(ROOT / "package/PianoMmVotesHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
