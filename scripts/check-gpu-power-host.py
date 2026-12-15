#!/usr/bin/env python3
"""Host test for the gated GPU power observation sequence (package/GpuPowerBoard.h, the SM7675/SM8635
cliffs layout shared with uke) over a software register peer.

Run without the cross-compiler on PATH. A model test; nothing here touches hardware.

usage: check-gpu-power-host.py [--cc clang]
"""
import argparse
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / 'kits/muyu'
if not KIT.is_dir():
    # The device repository keeps the package as package/; the build tree links it as kits/<kit>.
    KIT = ROOT / 'package'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cc', default='cc')
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / 'gpb'
        subprocess.run([args.cc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-O1',
                        '-fsanitize=address,undefined',
                        '-I', str(KIT), str(KIT / 'GpuPowerBoardTests.c'), '-o', str(exe)], check=True)
        print(subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.strip())


if __name__ == '__main__':
    main()
