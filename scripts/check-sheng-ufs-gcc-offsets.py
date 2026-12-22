#!/usr/bin/env python3
"""Static check: ShengUfs GCC offsets are GCC-relative (cliffs 0x77000 / 0x9e000).

The previous GccUfs.h carried physical-style offsets (0x177000 / 0x19e000)
while NativeUfs.cpp inspect() maps GCC_BASE + offset, so it read the wrong
pages. This script pins the corrected table and the use sites in
drivers/ShengUfs/NativeUfs.cpp without touching hardware or needing a
compiler.

Facts pinned (live muyu DT + 7promac drivers/soc/ufs/Muyu.h):
  - clock-controller@100000: GCC_BASE = 0x100000
  - /soc/qcom,gdsc@177004 -> GCC_BASE + 0x77004 (UFS PHY GDSC)
  - /soc/qcom,gdsc@19e000 -> GCC_BASE + 0x9e000 (UFS MEM PHY GDSC)
  - ufshc@1d84000, size 0x3000

Exit status 0 = clean, 1 = at least one failure.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GCC_UFS = ROOT / "drivers/ShengUfs/GccUfs.h"
NATIVE_UFS = ROOT / "drivers/ShengUfs/NativeUfs.cpp"

EXPECTED_SCALARS = {
    "GCC_BASE": 0x100000,
    "UFS_HC_BASE": 0x1D84000,
    "UFS_HC_SIZE": 0x3000,
    "GCC_UFS_BLOCK_BASE": 0x77000,
    "GCC_UFS_MEM_PHY_BLOCK_BASE": 0x9E000,
    "GCC_UFS_PHY_GDSCR": 0x77004,
    "GCC_UFS_MEM_PHY_GDSCR": 0x9E000,
}

# Branch enable registers (all inside the 0x77000 GCC UFS page).
EXPECTED_REGS = {
    "GCC_UFS_PHY_AXI_ENABLE": 0x77018,
    "GCC_UFS_PHY_AHB_ENABLE": 0x77024,
    "GCC_UFS_PHY_TX_SYMBOL0_ENABLE": 0x77028,
    "GCC_UFS_PHY_RX_SYMBOL0_ENABLE": 0x7702C,
    "GCC_UFS_PHY_UNIPRO_CORE_ENABLE": 0x77068,
    "GCC_UFS_PHY_ICE_CORE_ENABLE": 0x77074,
    "GCC_UFS_PHY_PHY_AUX_ENABLE": 0x770B0,
    "GCC_UFS_PHY_RX_SYMBOL1_ENABLE": 0x770CC,
    "GCC_AGGRE_UFS_PHY_AXI_ENABLE": 0x770E4,
}
EXPECTED_REGS.update({k: v for k, v in EXPECTED_SCALARS.items()
                      if k not in ("GCC_BASE", "UFS_HC_BASE", "UFS_HC_SIZE")})


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def parse_defines(text: str) -> dict[str, int]:
    """Read simple `#define NAME 0x...` constants (suffixes U/ULL allowed)."""
    code = strip_comments(text)
    out: dict[str, int] = {}
    for m in re.finditer(r"^\s*#define\s+([A-Za-z_][A-Za-z0-9_]*)\s+\(?\s*(0x[0-9A-Fa-f]+)[uUlL]*\s*\)?\s*$",
                         code, flags=re.M):
        out[m.group(1)] = int(m.group(2), 16)
    return out


def check_header(fails: list[str]) -> dict[str, int]:
    defs = parse_defines(GCC_UFS.read_text(encoding="utf-8"))
    for name, want in EXPECTED_SCALARS.items():
        got = defs.get(name)
        if got != want:
            fails.append(f"GccUfs.h: {name} = {got if got is None else hex(got)}, expected {hex(want)}")
    for name, want in EXPECTED_REGS.items():
        got = defs.get(name)
        if got != want:
            fails.append(f"GccUfs.h: {name} = {got if got is None else hex(got)}, expected {hex(want)}")

    # No physical-style constant may survive: the fixed table tops out at 0x9e000
    # inside GCC; a value >= 0x100000 would mean GCC_BASE was folded in again.
    for name, value in sorted(defs.items()):
        if name in ("GCC_BASE", "UFS_HC_BASE"):
            continue
        if value >= 0x100000:
            fails.append(f"GccUfs.h: {name} = {hex(value)} looks physical (>= GCC_BASE); offsets must be GCC-relative")

    # Branch registers share the 4 KiB window NativeUfs maps at GCC_UFS_BLOCK_BASE.
    block = EXPECTED_SCALARS["GCC_UFS_BLOCK_BASE"]
    for name in EXPECTED_REGS:
        if name.startswith("GCC_UFS_PHY_") or name.startswith("GCC_AGGRE_"):
            value = EXPECTED_REGS[name]
            if not (block <= value < block + 0x1000):
                fails.append(f"GccUfs.h: {name} = {hex(value)} is outside the {hex(block)} page mapped by NativeUfs.cpp")
    return defs


def check_native(fails: list[str]) -> None:
    text = NATIVE_UFS.read_text(encoding="utf-8")
    code = strip_comments(text)

    if '#include "GccUfs.h"' not in text:
        fails.append('NativeUfs.cpp: missing #include "GccUfs.h"')
    if "GCC_BASE + GCC_UFS_BLOCK_BASE" not in code:
        fails.append("NativeUfs.cpp: GCC UFS page is not mapped as GCC_BASE + GCC_UFS_BLOCK_BASE")
    if "GCC_BASE + GCC_UFS_MEM_PHY_BLOCK_BASE" not in code:
        fails.append("NativeUfs.cpp: GCC UFS mem PHY page is not mapped as GCC_BASE + GCC_UFS_MEM_PHY_BLOCK_BASE")

    # No folded physical literals in code (comments may mention DT node names).
    for lit in ("0x177000", "0x177004", "0x19e000", "0x19E000"):
        if re.search(re.escape(lit), code, flags=re.I):
            fails.append(f"NativeUfs.cpp: physical GCC literal {lit} in code; use GCC_BASE + GCC_UFS_* offsets")

    # read32(gcc, X): X must subtract GCC_UFS_BLOCK_BASE from a GDSC/branch offset.
    for m in re.finditer(r"read32\s*\(\s*gcc\s*,\s*([^)]+)\)", code):
        expr = " ".join(m.group(1).split())
        if "GCC_UFS_BLOCK_BASE" not in expr:
            fails.append(f"NativeUfs.cpp: read32(gcc, {expr}) does not subtract GCC_UFS_BLOCK_BASE")
            continue
        off = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s*-\s*GCC_UFS_BLOCK_BASE", expr)
        if not off:
            fails.append(f"NativeUfs.cpp: read32(gcc, {expr}) is not a single GCC_UFS_* - GCC_UFS_BLOCK_BASE offset")
            continue
        name = off.group(1)
        if name in ("GCC_UFS_MEM_PHY_GDSCR", "GCC_UFS_MEM_PHY_BLOCK_BASE"):
            fails.append(f"NativeUfs.cpp: read32(gcc, {expr}) uses the MEM PHY offset in the PHY page")
        elif name not in EXPECTED_REGS:
            fails.append(f"NativeUfs.cpp: read32(gcc, {expr}) names unknown register {name}")
        elif name.startswith("GCC_UFS_PHY_") or name.startswith("GCC_AGGRE_"):
            reg = EXPECTED_REGS[name] - EXPECTED_SCALARS["GCC_UFS_BLOCK_BASE"]
            if not 0 <= reg < 0x1000:
                fails.append(f"NativeUfs.cpp: {name} window offset {hex(reg)} outside 0x1000")

    # read32(memPhy, 0) is the MEM PHY GDSC at the start of its own page.
    for m in re.finditer(r"read32\s*\(\s*memPhy\s*,\s*([^)]+)\)", code):
        expr = " ".join(m.group(1).split())
        if expr not in ("0", "0x0", "0U", "0u"):
            fails.append(f"NativeUfs.cpp: read32(memPhy, {expr}); expected offset 0 for GCC_UFS_MEM_PHY_GDSCR")


def main() -> int:
    fails: list[str] = []
    if not GCC_UFS.is_file():
        fails.append(f"missing {GCC_UFS}")
    else:
        check_header(fails)
    if not NATIVE_UFS.is_file():
        fails.append(f"missing {NATIVE_UFS}")
    else:
        check_native(fails)

    ok = not fails
    print("ShengUfs GCC offsets:", "OK" if ok else "FAIL")
    for f in fails:
        print("  -", f)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
