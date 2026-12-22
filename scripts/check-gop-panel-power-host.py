#!/usr/bin/env python3
"""Host tests of the display power publication and panel power state machines
(drivers/GopFramebuffer/GopPanelPower.h).

Compiles drivers/GopFramebuffer/tests/GopPanelPowerHostTests.cpp and runs it.
Nothing here touches hardware: the test checks the early-boot suppression of
off publishes (logged once per distinct state), change-only publish recording,
and the panel request/begin/finish sequence including a superseded request and
a stale completion that must not light the panel.

usage: check-gop-panel-power-host.py [--cxx c++]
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
        exe = Path(tmp) / ("gop_panel_host.exe" if sys.platform == "win32" else "gop_panel_host")
        subprocess.run([args.cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O1",
                        "-I", str(ROOT / "drivers/GopFramebuffer"),
                        str(ROOT / "drivers/GopFramebuffer/tests/GopPanelPowerHostTests.cpp"), "-o", str(exe)], check=True)
        # A compiler given by path (MinGW on Windows) also needs its runtime DLLs.
        env = os.environ.copy()
        compiler = Path(args.cxx)
        if compiler.parent.is_dir():
            env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
