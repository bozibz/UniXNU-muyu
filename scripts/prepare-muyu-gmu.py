#!/usr/bin/env python3
"""Prepare muyu's Adreno 735 (SM8635 cliffs) inputs for NativeAdreno, in the uke layout.

Ported from macOS-ForUke's `scripts/prepare-uke-gmu.py` (build mode). It reads the recorded
board facts in `scripts/data/muyu-gmu-inputs.json` (written by derive-muyu-gmu-inputs.py),
cross-checks them against `board.toml [gpu]`, verifies the firmware pins when the files are
present, and writes the three headers the native driver includes:

    build/sheng-gmu/ShengGmuSource.h          (registers, windows, firmware hash, GMU pool)
    build/sheng-gmu/ShengGmuVotesSource.h     (GPU/GMU OPP tables, bandwidths, BCM policy)
    build/sheng-gmu/ShengGmuCommandDbSource.h (AOP command-db window)
    build/sheng-gmu/muyu-gmu-report.json      (what was generated, from which inputs)

The build step is a no-op unless XNU_NATIVE_ADRENO=1 (or --force), so the default
muyu-logo_defconfig / muyu-userland_defconfig builds do not depend on it.

Differences from uke's prepare-uke-gmu.py, all forced by muyu's own data:
  * model Adreno735, 11 GPU OPPs (1100..255 MHz, initial level 10) instead of uke's 9
  * muyu's own ZAP pin (463ba9b7…, not uke's 12949928…); SQE/GMU are byte-identical
  * the GPU/GMU windows, streams, command-db and zap reservation are the same addresses as
    uke's (both are SM7675/SM8635 "cliffs" with the same gen7_11_0 GPU), read from muyu's DTB
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "scripts/data/muyu-gmu-inputs.json"
OUT = ROOT / "build/sheng-gmu"
FIRMWARE = ROOT / ".cache/firmware/muyu-gpu"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def device_gpu():
    path = ROOT / "board.toml"
    if not path.is_file():
        return {}
    try:
        import tomllib
    except ModuleNotFoundError:
        raise SystemExit("Python 3.11+ is required to read board.toml")
    return tomllib.loads(path.read_text()).get("gpu", {})


def load_inputs():
    if not DATA.is_file():
        raise SystemExit("%s is missing; run derive-muyu-gmu-inputs.py first" % DATA)
    return json.loads(DATA.read_text())


def verify_firmware(data):
    checked = {}
    for role in ("sqe", "gmu", "zap"):
        pin = data["firmware"][role]
        name = pin["name"]
        path = FIRMWARE / name
        if path.is_file():
            blob = path.read_bytes()
            if len(blob) != pin["bytes"] or sha(path) != pin["sha256"]:
                raise SystemExit("firmware %s does not match its pin" % name)
            checked[role] = dict(name=name, bytes=len(blob), sha256=pin["sha256"], present=True)
        else:
            checked[role] = dict(name=name, bytes=pin["bytes"], sha256=pin["sha256"], present=False)
    return checked


def check_board(data):
    """The recorded inputs and board.toml [gpu] must agree on every chip/board constant."""
    board = data["board"]
    gpu = device_gpu()
    numeric = [
        ("chip_id", data["chip"]["chip_id"], board["chip_id"]),
        ("gmu_chip_id", data["catalog"]["gmu_chip_id"], board["gmu_chip_id"]),
        ("gmu_cgc_mode", data["catalog"]["gmu_cgc_mode"], board["gmu_cgc_mode"]),
        ("gmem_bytes", data["catalog"]["gmem_bytes"], board["gmem_bytes"]),
        ("preempt_record_bytes", data["catalog"]["preempt_record_bytes"], board["preempt_record_bytes"]),
    ]
    for what, recorded, target in numeric:
        if int(str(recorded), 0) != int(str(target), 0):
            raise SystemExit("%s: recorded %s != board %s" % (what, recorded, target))
    if str(data["chip"]["model"]) != str(board["model"]):
        raise SystemExit("model: recorded %s != board %s" % (data["chip"]["model"], board["model"]))
    # board.toml is the source of truth for the reserved GMU pool when it is present.
    for key in ("gmu_pool_base", "gpu_base", "gmu_base", "sid_user", "sid_secure", "sid_gmu"):
        if key in gpu and int(str(gpu[key]), 0) != int(str(board[key]), 0):
            raise SystemExit("%s: recorded %s != board %s" % (key, board[key], gpu[key]))
    if "gmu_base" in gpu and int(str(gpu["gmu_base"]), 0) - int(str(gpu["gpu_base"]), 0) != int(
            str(data["registers"]["core_gpu_delta"]), 0):
        raise SystemExit("core_gpu_delta does not equal gmu_base - gpu_base")


def build(args):
    if os.environ.get("XNU_NATIVE_ADRENO", "0") != "1" and not args.force:
        print("SKIP: NATIVE_ADRENO is off for this configuration")
        return
    data = load_inputs()
    check_board(data)
    firmware = verify_firmware(data)
    gmu_pin = firmware["gmu"]
    regs = data["registers"]
    windows = data["dt"]["windows"]
    if len(windows) != 5 or len(regs["rsc_setup"]) != 19:
        raise SystemExit("recorded window/RSC layout is incomplete")

    gpu = device_gpu()
    pool_base = gpu.get("gmu_pool_base", "0xc8000000")
    pool_bytes = gpu.get("gmu_pool_bytes", "0x2000000")
    if int(str(pool_bytes), 0) < 0x1a20000 or int(str(pool_base), 0) & 0xfff:
        raise SystemExit("gmu_pool must be page aligned and hold the 0x1412000 payload plus the 22 MiB GPU region")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    defines = "\n".join("#define %s UINT32_C(%s)" % (key, hex(int(str(value), 0)))
                        for key, value in regs["defines"].items())
    source = ["/* Generated by scripts/prepare-muyu-gmu.py. Do not edit. */",
              "#include <stdint.h>", "#include <stddef.h>", defines,
              "#define SHENG_GMU_CHIP_ID UINT32_C(%s)" % hex(int(str(data["chip"]["chip_id"]), 0)),
              "#define SHENG_GMU_FW_CHIP_ID UINT32_C(%s)" % hex(int(str(data["catalog"]["gmu_chip_id"]), 0)),
              "#define SHENG_GMU_CORE_GPU_DELTA %su" % hex(int(str(regs["core_gpu_delta"]), 0)),
              "#define SHENG_GMU_FIRMWARE_BYTES %du" % gmu_pin["bytes"],
              "#define SHENG_GMU_AO_FATAL_MASK %su" % hex(int(str(regs["ao_fatal_mask"]), 0)),
              "#define SHENG_GMU_CM3_FATAL_MASK %su" % hex(int(str(regs["cm3_fatal_mask"]), 0)),
              "#define SHENG_GMU_POOL_BASE UINT64_C(%s)" % hex(int(str(pool_base), 0)),
              "#define SHENG_GMU_POOL_BYTES %du" % int(str(pool_bytes), 0),
              # GPU SMMU tables + SQE/ring live 22 MiB into the reserved pool, adopted the same
              # way the GMU payloads are; the GMU allocator ends at ~21.1 MiB.
              "#define SHENG_GPU_POOL_BASE (UINT64_C(%s) + UINT64_C(0x1600000))" % hex(int(str(pool_base), 0)),
              "#define SHENG_GPU_POOL_BYTES 0x800000u",
              "static const uint8_t sheng_gmu_firmware_sha256[32]={%s};" %
              ",".join("0x" + gmu_pin["sha256"][i:i + 2] for i in range(0, 64, 2)),
              "static const uint64_t sheng_gmu_window_physical[5]={%s};" %
              ",".join(hex(int(str(w["base"]), 0)) for w in windows),
              "static const size_t sheng_gmu_window_bytes[5]={%s};" %
              ",".join(hex(int(str(w["bytes"]), 0)) for w in windows),
              "typedef struct {unsigned window;size_t byte_offset;uint32_t value;} ShengGmuSetupWrite;",
              "#define SHENG_GMU_RSC_SETUP_COUNT 19u",
              "static const ShengGmuSetupWrite sheng_gmu_rsc_setup[19]={"]
    source += ["{%d,%s,%s}," % (int(w["window"]), hex(int(str(w["byte_offset"]), 0)),
                                hex(int(str(w["value"]), 0))) for w in regs["rsc_setup"]]
    source.append("};")
    (out / "ShengGmuSource.h").write_text("\n".join(source) + "\n")

    votes = ["/* Generated by scripts/prepare-muyu-gmu.py. Do not edit. */",
             "#include <stdint.h>",
             "#define SHENG_GMU_VOTES_CHIP_ID %su" % hex(int(str(data["chip"]["chip_id"]), 0)),
             "typedef struct {uint64_t hz;uint32_t level,kbps,acd_present,acd;} ShengGmuOpp;"]
    for kind in ("gpu", "gmu"):
        entries = data["dt"][kind + "_opps"]
        votes.append("#define SHENG_%s_OPPS %du" % (kind.upper(), len(entries)))
        votes.append("static const ShengGmuOpp sheng_%s_opps[]={" % kind)
        votes += ["{%d,%d,%d,%d,%d}," % (e["hz"], e["level"], e["kbps"], e["acd_present"], e["acd"])
                  for e in entries]
        votes.append("};")
    votes.append("#define SHENG_GPU_BANDWIDTHS %du" % len(data["dt"]["bandwidths_kbps"]))
    votes.append("static const uint32_t sheng_gpu_bandwidths[]={%s};" %
                 ",".join(str(v) for v in data["dt"]["bandwidths_kbps"]))
    votes.append("static const AdrenoHfiBcm sheng_bcm_policy[3]={")
    votes += ["{.buswidth=%d,.fixed=%d,.perfmode=%d,.perfmode_kbps=%d}," %
              (b["buswidth"], b["fixed"], b["perfmode"], b["perfmode_kbps"])
              for b in data["catalog"]["bcms"]]
    votes.append("};")
    (out / "ShengGmuVotesSource.h").write_text("\n".join(votes) + "\n")

    command_db = data["dt"]["command_db"]
    (out / "ShengGmuCommandDbSource.h").write_text(
        "/* Generated by scripts/prepare-muyu-gmu.py. Do not edit. */\n"
        "#define SHENG_GMU_COMMAND_DB_BASE UINT64_C(%s)\n"
        "#define SHENG_GMU_COMMAND_DB_BYTES %du\n" %
        (hex(int(str(command_db["base"]), 0)), int(str(command_db["bytes"]), 0)))

    report = dict(
        chip=data["chip"], model=data["board"]["model"], firmware=firmware,
        gpu_opps=len(data["dt"]["gpu_opps"]), gmu_opps=len(data["dt"]["gmu_opps"]),
        bandwidths=len(data["dt"]["bandwidths_kbps"]), windows=windows,
        rsc_writes=len(regs["rsc_setup"]),
        gmu_pool=dict(base=hex(int(str(pool_base), 0)), bytes=int(str(pool_bytes), 0)),
        source_sha256={name: sha(out / name) for name in
                       ("ShengGmuSource.h", "ShengGmuVotesSource.h", "ShengGmuCommandDbSource.h")},
        inputs=data.get("inputs", {}), hardware_ready=False, hardware_registers_observed=False)
    (out / "muyu-gmu-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("PASS: A735 headers for %s (%d GPU OPPs, %d GMU OPPs, %d bandwidths, %d RSC writes); "
          "firmware gmu=%s zap=%s" % (
              data["chip"]["model"], len(data["dt"]["gpu_opps"]), len(data["dt"]["gmu_opps"]),
              len(data["dt"]["bandwidths_kbps"]), len(regs["rsc_setup"]),
              "present" if gmu_pin["present"] else "absent (weak symbols)",
              "present" if firmware["zap"]["present"] else "absent (pin only)"))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--force", action="store_true", help="build headers even when NATIVE_ADRENO is off")
    build(ap.parse_args())


if __name__ == "__main__":
    main()
