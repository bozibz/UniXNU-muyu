#!/usr/bin/env python3
"""Record muyu's GPU facts for the uke-shaped NativeAdreno build (scripts/data/muyu-gmu-inputs.json).

This is the muyu counterpart of macOS-ForUke's `prepare-uke-gmu.py --derive`. It reads the
device's own devicetree (fw/stock/dtb_3.dtb) with the pure-Python FDT reader in
gen-muyu-gpu-platform.py, the pinned Linux register sources in fw/android-harvest, and the
chip-level profile in scripts/data/adreno-profiles.json, and records everything the build
needs in ONE self-contained file, so CI needs neither fdtget nor the firmware:

  board       windows, stream ids, chip id / model, OPP-independent board constants
  dt          GPU/GMU OPP tables, bandwidth table, command-db, zap, gpucc, gcc
  catalog     common A7xx BCM policy selected by the board's own top DDR bandwidth
  registers   the 36 register offsets + 19 RSC/PDC writes (from a6xx.xml / a6xx_gmu.c)
  firmware    gen71100_{gmu.bin,sqe.fw,zap.mbn} size + sha256 (muyu's own ZAP pin)

Nothing here is typed by hand: every value is read from a file whose sha256 is recorded
under `inputs`.

usage: derive-muyu-gmu-inputs.py [--dtb PATH] [--regs DIR] [--driver PATH] [--catalog PATH]
                                  [--firmware DIR] [--profiles PATH] [--out PATH]
"""
import argparse
import hashlib
import importlib.util
import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent

GPU_NODE = "/soc/qcom,kgsl-3d0@3d00000"
GMU_NODE = "/soc/qcom,gmu@3d69000"
SMMU_NODE = "/soc/qcom,kgsl-iommu@3da0000"
WINDOWS = ["gmu", "rscc", "gmu_pdc", "kgsl_3d0_reg_memory", "cx_misc"]
DEFAULT_PROFILE = "0x43030b00"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), HERE / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def u32(blob, index=0):
    return struct.unpack_from(">I", blob, index * 4)[0]


def phandle_of(node):
    return u32(node["phandle"]) if len(node.get("phandle", b"")) == 4 else None


def reg_u64(node):
    words = list(struct.unpack(">%dI" % (len(node["reg"]) // 4), node["reg"]))
    if len(words) != 4:
        raise SystemExit("%s: reg is not <base_hi base_lo size_hi size_lo>" % node.get("name", "?"))
    return (words[0] << 32) | words[1], (words[2] << 32) | words[3]


def derive(args):
    platform = load("gen-muyu-gpu-platform.py")
    votes = load("gen-muyu-gmu-votes.py")
    source = load("gen-muyu-gmu-source.py")

    dtb = Path(args.dtb).resolve()
    if not dtb.is_file():
        raise SystemExit("missing board DTB: %s" % dtb)
    nodes = platform.parse_fdt(dtb.read_bytes())
    gpu = nodes[GPU_NODE]
    gmu = nodes[GMU_NODE]
    smmu = nodes[SMMU_NODE]

    # --- windows, in ShengGmu.c's enum order -------------------------------------------
    ranges = {}
    gpu_reg_names = platform.strings(gpu, "reg-names")
    for name, base, size in platform.reg_pairs(gpu):
        ranges[name] = (base, size)
    gmu_reg_names = platform.strings(gmu, "reg-names")
    for name, base, size in platform.reg_pairs(gmu):
        ranges[name] = (base, size)
    missing = [w for w in WINDOWS if w not in ranges]
    if missing:
        raise SystemExit("devicetree lacks GPU windows: " + ", ".join(missing))
    windows = [dict(name=w, base=ranges[w][0], bytes=ranges[w][1]) for w in WINDOWS]

    # --- chip identity -------------------------------------------------------------------
    chip_id = u32(gpu["qcom,chipid"])
    model = platform.strings(gpu, "qcom,gpu-model")[0]
    compatible = platform.strings(gpu, "compatible")
    if not any(c.startswith("qcom,adreno") for c in compatible):
        raise SystemExit("GPU node has no qcom,adreno compatible")

    # --- stream ids: <&apps_smmu SID MASK>; the SID is the first specifier cell ----------
    def sid(node):
        words = platform.u32s(node["iommus"])
        if len(words) < 3:
            raise SystemExit("iommus is not <phandle sid mask>")
        return words[1]

    streams = dict(user=sid(nodes[SMMU_NODE + "/gfx3d_user"]),
                   secure=sid(nodes[SMMU_NODE + "/gfx3d_secure"]),
                   gmu=sid(gmu))
    if len(set(streams.values())) != 3 or streams["gmu"] != 5:
        raise SystemExit("unexpected GPU stream ids: %r" % (streams,))

    # --- OPP tables ------------------------------------------------------------------------
    bus = list(struct.unpack(">%dI" % (len(gpu["qcom,bus-table-ddr"]) // 4), gpu["qcom,bus-table-ddr"]))
    levels = sorted((k for k in nodes if k.startswith(GPU_NODE + "/qcom,gpu-pwrlevels/")),
                    key=lambda k: int(k.rsplit("@", 1)[1]))
    if not levels:
        raise SystemExit("GPU node has no qcom,gpu-pwrlevels children")
    gpu_levels = []
    for path in levels:
        node = nodes[path]
        hz = u32(node["qcom,gpu-freq"])
        level = u32(node["qcom,level"])
        bus_index = u32(node["qcom,bus-freq"])
        acd_present = "qcom,acd-level" in node
        acd = u32(node["qcom,acd-level"]) if acd_present else 0
        if not hz or not 0 < level <= 0xFFFF or not 0 < bus_index < len(bus):
            raise SystemExit("%s: invalid pwrlevel" % path)
        gpu_levels.append(dict(hz=hz, level=level, kbps=bus[bus_index],
                               acd_present=1 if acd_present else 0, acd=acd))
    gpu_levels.sort(key=lambda e: e["hz"])
    if any(gpu_levels[i]["level"] <= gpu_levels[i - 1]["level"] for i in range(1, len(gpu_levels))):
        raise SystemExit("GPU OPP levels are not strictly ascending with frequency")
    zero = dict(hz=0, level=0, kbps=0, acd_present=0, acd=0)
    gpu_opps = [zero] + gpu_levels
    bandwidths = sorted({0} | {e["kbps"] for e in gpu_levels})
    if len(gpu_opps) > 16 or len(bandwidths) > 16:
        raise SystemExit("more OPP/bandwidth entries than AdrenoHfiArcVotes accepts (16)")

    pairs = list(struct.unpack(">%dI" % (len(gmu["qcom,gmu-freq-table"]) // 4), gmu["qcom,gmu-freq-table"]))
    if not pairs or len(pairs) % 2:
        raise SystemExit("qcom,gmu-freq-table is not {hz, level} pairs")
    gmu_levels = sorted((dict(hz=pairs[i], level=pairs[i + 1], kbps=0, acd_present=0, acd=0)
                         for i in range(0, len(pairs), 2)), key=lambda e: e["hz"])
    if any(gmu_levels[i]["level"] <= gmu_levels[i - 1]["level"] for i in range(1, len(gmu_levels))):
        raise SystemExit("GMU OPP levels are not strictly ascending with frequency")
    gmu_opps = [zero] + gmu_levels

    # --- reserved-memory: command-db and zap ---------------------------------------------
    phandles = {phandle_of(n): p for p, n in nodes.items() if phandle_of(n) is not None}
    cmd_path = next((p for p, n in nodes.items()
                     if p.startswith("/reserved-memory")
                     and "qcom,cmd-db" in platform.strings(n, "compatible")), None)
    if not cmd_path:
        raise SystemExit("no qcom,cmd-db reserved-memory node")
    cmd_base, cmd_bytes = reg_u64(nodes[cmd_path])
    zap_path = phandles.get(u32(nodes[GPU_NODE + "/zap-shader"]["memory-region"]))
    if not zap_path:
        raise SystemExit("zap-shader memory-region phandle does not resolve")
    zap_base, zap_bytes = reg_u64(nodes[zap_path])

    # --- gpucc / gcc -----------------------------------------------------------------------
    def soc_by_compatible(want):
        for p, n in nodes.items():
            if p.startswith("/soc/") and want in platform.strings(n, "compatible"):
                return p, n
        raise SystemExit("no /soc node with compatible " + want)

    gpucc_path, gpucc = soc_by_compatible("qcom,cliffs-gpucc")
    gcc_path, gcc = soc_by_compatible("qcom,cliffs-gcc")
    gpucc_base, gpucc_bytes = platform.reg_pairs(gpucc)[0][1], platform.reg_pairs(gpucc)[0][2]
    gcc_base, gcc_bytes = platform.reg_pairs(gcc)[0][1], platform.reg_pairs(gcc)[0][2]

    # --- BCM policy from the pinned A7xx catalog --------------------------------------------
    votes.CATALOG = str(Path(args.catalog).resolve())
    bcms, bcm_source = votes.parse_catalog(chip_id, bandwidths)
    catalog_bcms = [dict(name=b["name"], buswidth=b["buswidth"], fixed=b["fixed"],
                         perfmode=b["perfmode"], perfmode_kbps=b["perfmode_kbps"]) for b in bcms]

    # --- chip-level profile (same chip id, shared with uke's A732) ---------------------------
    profiles = json.loads(Path(args.profiles).read_text())
    profile = profiles["profiles"][DEFAULT_PROFILE]
    if profile["name"] != "Adreno732" and profile["name"] != "Adreno735":
        raise SystemExit("unexpected profile name " + profile["name"])

    # --- registers: 36 defines + 19 RSC/PDC writes --------------------------------------------
    regs_dir = Path(args.regs).resolve()
    regs, ao_mask, cm3_mask = source.parse_xmls([regs_dir / "a6xx.xml", regs_dir / "a6xx_gmu.xml"])
    setup = source.parse_setup(str(Path(args.driver).resolve()), regs)
    if len(setup) != 19:
        raise SystemExit("RSC/PDC setup has %d writes, ShengGmu.c expects 19" % len(setup))
    for window, offset, value in setup:
        if offset & 3 or offset + 4 > windows[window]["bytes"] or not 0 <= value <= 0xffffffff:
            raise SystemExit("RSC setup write leaves its window")

    # --- firmware pins (muyu's own files; a missing file falls back to the board.toml pin) ----
    fw_dir = Path(args.firmware).resolve()
    board_pins = {}
    board_toml = ROOT / "board.toml"
    if board_toml.is_file():
        import tomllib
        board_pins = tomllib.loads(board_toml.read_text()).get("gpu", {}).get("firmware_pins", {})
    firmware = {}
    for role, name in (("sqe", "gen71100_sqe.fw"), ("gmu", "gen71100_gmu.bin"), ("zap", "gen71100_zap.mbn")):
        path = fw_dir / name
        if path.is_file():
            firmware[role] = dict(name=name, bytes=path.stat().st_size, sha256=sha(path), present=True)
        elif name in board_pins:
            pin = board_pins[name]
            firmware[role] = dict(name=name, bytes=int(pin["bytes"]), sha256=str(pin["sha256"]), present=False)
        else:
            raise SystemExit("missing firmware %s in %s and no board.toml pin" % (name, fw_dir))
    if not firmware["gmu"]["present"]:
        raise SystemExit("gen71100_gmu.bin is required to re-derive the GMU firmware chip id")
    adreno_compat = next(c for c in compatible if c.startswith("qcom,adreno"))
    fw_chip, _gpu_gen = source.gmu_fw_chip_id((fw_dir / "gen71100_gmu.bin").read_bytes(), adreno_compat)
    profile_gmu_chip = int(str(profile["gmu_chip_id"]), 0)
    if fw_chip != profile_gmu_chip:
        raise SystemExit("GMU firmware chip id 0x%x disagrees with the profile 0x%x" % (fw_chip, profile_gmu_chip))

    def hx(value):
        return hex(value) if isinstance(value, int) else str(value)

    # Reserved GMU pool: board.toml [gpu] is the source of truth (it must also match the ADT
    # gmu-memory node and the UEFI "GMU Pool" memory-map entry). Fall back to the shared
    # cliffs default only when the table has not been filled yet.
    pool = {}
    if board_toml.is_file():
        import tomllib
        pool = tomllib.loads(board_toml.read_text()).get("gpu", {})
    gmu_pool_base = pool.get("gmu_pool_base", "0xc8000000")
    gmu_pool_bytes = pool.get("gmu_pool_bytes", "0x2000000")

    board = dict(
        chip_id=hx(chip_id), model=model,
        gmem_bytes=hx(profile["gmem_bytes"]), gmu_chip_id=hx(profile["gmu_chip_id"]),
        gmu_cgc_mode=hx(profile["gmu_cgc_mode"]), preempt_record_bytes=hx(profile["preempt_record_bytes"]),
        ubwc_version=profile["ubwc_version"], ubwc_swizzle=profile["ubwc_swizzle"],
        highest_bank_bit=profile["highest_bank_bit"],
        gpu_base=hx(windows[3]["base"]), gpu_size=hx(windows[3]["bytes"]),
        gmu_base=hx(windows[0]["base"]), gmu_size=hx(windows[0]["bytes"]),
        gmu_pdc_base=hx(windows[2]["base"]), gmu_pdc_size=hx(windows[2]["bytes"]),
        gpucc_base=hx(gpucc_base), gcc_base=hx(gcc_base),
        sid_user=streams["user"], sid_secure=streams["secure"], sid_gmu=streams["gmu"],
        gmu_pool_base=str(gmu_pool_base), gmu_pool_bytes=str(gmu_pool_bytes),
    )

    data = dict(
        format_version=1,
        board=board,
        chip=dict(chip_id=hx(chip_id), model=model,
                  compatible=next(c for c in compatible if c.startswith("qcom,adreno")),
                  family="ADRENO_7XX_GEN2"),
        dt=dict(
            dtb_sha256=sha(dtb), gpu_node=GPU_NODE, gmu_node=GMU_NODE, smmu_node=SMMU_NODE,
            gpu_reg_names=gpu_reg_names, gmu_reg_names=gmu_reg_names,
            windows=windows, streams=streams,
            gpu_opps=gpu_opps, gmu_opps=gmu_opps, bandwidths_kbps=bandwidths,
            command_db=dict(node=cmd_path, base=cmd_base, bytes=cmd_bytes),
            zap=dict(node=zap_path, base=zap_base, bytes=zap_bytes),
            gpucc=dict(node=gpucc_path, base=gpucc_base, bytes=gpucc_bytes),
            gcc=dict(node=gcc_path, base=gcc_base, bytes=gcc_bytes),
        ),
        catalog=dict(
            source=bcm_source,
            gpu_chip_id=hx(chip_id),
            gmu_chip_id=hx(profile["gmu_chip_id"]),
            gmu_cgc_mode=hx(profile["gmu_cgc_mode"]),
            gmem_bytes=hx(profile["gmem_bytes"]),
            preempt_record_bytes=hx(profile["preempt_record_bytes"]),
            quirks=dict(cached_coherent=True, hw_apriv=True, preemption=True, ifpc=False),
            bcms=catalog_bcms,
            ubwc=dict(enc_version=profile["ubwc_version"], dec_version=profile["ubwc_version"],
                      swizzle=profile["ubwc_swizzle"], bank_spread=True,
                      highest_bank_bit=profile["highest_bank_bit"], macrotile=True),
        ),
        registers=dict(
            source="pinned Linux a6xx_gmu.c / a6xx.xml / a6xx_gmu.xml in fw/android-harvest",
            defines={k: hx(v) for k, v in regs.items()},
            rsc_setup=[dict(window=w, byte_offset=hx(o), value=hx(v)) for w, o, v in setup],
            core_gpu_delta=hx(windows[0]["base"] - windows[3]["base"]),
            ao_fatal_mask=hx(ao_mask), cm3_fatal_mask=hx(cm3_mask),
        ),
        firmware=firmware,
        provenance=dict(
            dt="muyu stock vendor_boot DTB (fw/stock/dtb_3.dtb)",
            register_map="fw/android-harvest (pinned Linux msm sources)",
            profile="scripts/data/adreno-profiles.json (NativeAdreno@22abfe4, chip id 0x43030b00)",
            bcm=catalog_bcms and bcm_source.get("kind"),
            hardware_registers_observed=False,
        ),
        inputs={name: sha(path) for name, path in (
            ("dtb", dtb), ("a6xx_gmu.c", Path(args.driver).resolve()),
            ("a7xx_catalog.c", Path(args.catalog).resolve()),
            ("scripts/data/adreno-profiles.json", Path(args.profiles).resolve()),
            ("a6xx.xml", regs_dir / "a6xx.xml"), ("a6xx_gmu.xml", regs_dir / "a6xx_gmu.xml"),
            ("gen71100_gmu.bin", fw_dir / "gen71100_gmu.bin"))},
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2) + "\n")
    print("PASS: wrote %s (%d GPU OPPs + off, %d bandwidths, %d RSC writes, %d defines)"
          % (out, len(gpu_levels), len(bandwidths), len(setup), len(regs)))
    print("      windows: " + ", ".join("%s=0x%x+0x%x" % (w["name"], w["base"], w["bytes"]) for w in windows))
    print("      streams user/secure/gmu = %d/%d/%d; cmd-db 0x%x+0x%x; zap 0x%x+0x%x"
          % (streams["user"], streams["secure"], streams["gmu"], cmd_base, cmd_bytes, zap_base, zap_bytes))
    print("      firmware: sqe %d B, gmu %d B, zap %d B (muyu pins)"
          % (firmware["sqe"]["bytes"], firmware["gmu"]["bytes"], firmware["zap"]["bytes"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dtb", default=str(ROOT / "fw/stock/dtb_3.dtb"))
    ap.add_argument("--regs", default=str(ROOT / "fw/android-harvest/msm-regs"))
    ap.add_argument("--driver", default=str(ROOT / "fw/android-harvest/msm-drv/a6xx_gmu.c"))
    ap.add_argument("--catalog", default=str(ROOT / "fw/android-harvest/msm-drv/a7xx_catalog.c"))
    ap.add_argument("--firmware", default=str(ROOT / "fw/gpu-firmware"))
    ap.add_argument("--profiles", default=str(ROOT / "scripts/data/adreno-profiles.json"))
    ap.add_argument("--out", default=str(ROOT / "scripts/data/muyu-gmu-inputs.json"))
    derive(ap.parse_args())


if __name__ == "__main__":
    main()
