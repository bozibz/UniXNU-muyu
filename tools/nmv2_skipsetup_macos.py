#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Inject the skip_setup overlay into the official NMV2 Data seed using macOS-native APFS.

Why: linux-apfs-rw inside a KVM guest produces an APFS container that passes apfsck
but macOS apfs.kext refuses to mount ("cannot connect disk").  Attaching the raw
seed with hdiutil and writing through mount_apfs on a macOS runner produces
checkpoints/omap history that macOS itself accepts.

Only stdlib + image/packed_ramdisk.py + image/seed_settings.py + their small data
files are needed; no KVM/apfs_vm dependency.
"""
import argparse
import hashlib
import io
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'image'))
import packed_ramdisk  # noqa: E402
import seed_settings  # noqa: E402
sys.path.insert(0, str(REPO / 'tools'))
import muyu_memory_dynamic as dyn  # noqa: E402

PAGE = 4096
HDR = 1040
CDHASH_NEW = bytes.fromhex('7320e8530eb6c106638ba42530974eabb0a3768d')

# Proven 8 GB cmdline from boot16k3-cibase-ramcmd-touch-persist2-setuptouch.img
# (CI16k KC + official NMV2 seed + apple-gpu-nmv2.trustcache, stable >60s).
CMD = (
    '-v sheng-smp=1 native-ufs-root=1 offline-apfs-load=1 rootauth=0 union-hide-lower=1 '
    'ca-triple-buffer=1 ca-free-wakeup=1 sm8750-bt=5 sm8750-bt-delay=5 data-persist=2 '
    'data-volatile-mib=1536 data-volatile-reserve-mib=256 armcpu-spi-ipi=1 '
    'pstore-console=0xa7000000 pstore-console-size=0x100000 droidvm-timebase-hz=24000000 '
    'k27-deny-exec=/usr/libexec/mobileactivationd,/usr/libexec/watchdogd '
    'acm_fastsim=1 panic_on_crash_disabled=1 piano-dpu=2 piano-rtc=1 piano-rtc-offset=1754727358 '
    'piano-cpuidle=3 muyu-cpufreq=65 muyu-cpufreq-perf=95 muyu-cpufreq-mid=48 '
    'muyu-cpufreq-prime=72 muyu-cpufreq-idle=15 muyu-cpufreq-hold-ms=300 muyu-bus-dcvs=1 '
    'muyu-rpmh-unproxy=2 vm_compression_limit=98304 piano-nvram-log=0 '
    'muyu-touch-irq=1 muyu-power=2 sheng-gpu-power=9 piano-wifi-iova=1 '
    'piano-dpu-flip=4 piano-dpu-ubwc=2 piano-dpu-cursor=1 sheng-data-persist=2 '
    'native-gop-display-builtin=1 native-gop-display-120=1 piano-video=0 muyu-touch-delay=0'
)
assert len(CMD) < 1024, len(CMD)


def run(cmd, **kwargs):
    print('+', ' '.join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kwargs)


def unpack_seed(blob: bytes, raw: Path) -> int:
    logical, extents = packed_ramdisk.regions(blob)
    with raw.open('wb') as out:
        out.truncate(logical)
        for offset, chunk in extents:
            out.seek(offset)
            out.write(chunk)
    return logical


def make_overlay(recipe: dict, path: Path) -> int:
    if path.exists():
        path.unlink()
    settings = recipe.get('settings', {})
    count = 0
    with tarfile.open(path, 'x') as tar:
        for dest, data, mode, uid, gid in seed_settings.files(settings, {}):
            entry = tarfile.TarInfo(dest)
            if mode == seed_settings.SYMLINK:
                entry.type, entry.linkname, entry.mode = tarfile.SYMTYPE, data.decode(), 0o755
                entry.uid, entry.gid = uid, gid
                tar.addfile(entry)
            else:
                entry.mode, entry.uid, entry.gid, entry.size = mode, uid, gid, len(data)
                tar.addfile(entry, io.BytesIO(data))
            count += 1
    names = [m.name for m in tarfile.open(path) if m.isfile()]
    for name in ('private/var/db/.AppleSetupDone',
                 'Library/Managed Preferences/com.apple.SetupAssistant.managed.plist'):
        if name not in names:
            raise ValueError(f'overlay missing {name}')
    return count


def volume_for_data(disk):
    """Find the Data volume device identifier inside the attached APFS container."""
    out = subprocess.check_output(['diskutil', 'apfs', 'list', '-plist'], text=True)
    pl = plistlib.loads(out.encode())
    for container in pl.get('Containers', []):
        cdev = container.get('ContainerReference', '')
        if cdev and cdev != disk and not cdev.startswith(disk + 's'):
            continue
        for vol in container.get('Volumes', []):
            name = vol.get('Name', '')
            dev = vol.get('DeviceIdentifier', '')
            if dev and (name == 'Data' or 'Data' in vol.get('Roles', [])):
                return dev
    raise RuntimeError(f'Data volume not found for {disk}')


def apply_overlay_macos(work: Path, raw: Path, overlay: Path):
    mnt = work / 'data-mount'
    if mnt.exists():
        shutil.rmtree(mnt)
    mnt.mkdir(parents=True)

    out = subprocess.check_output(
        ['hdiutil', 'attach', '-imagekey', 'diskimage-class=CRawDiskImage',
         '-nomount', str(raw)], text=True)
    disks = re.findall(r'(/dev/disk\d+)', out)
    if not disks:
        raise RuntimeError(f'hdiutil attach returned no disk: {out}')
    disk = disks[0]
    vol = None
    try:
        vol = volume_for_data(disk)
        dev = f'/dev/{vol}' if not vol.startswith('/dev/') else vol
        # diskutil may auto-mount the Data volume; unmount before rw mount.
        subprocess.run(['umount', dev], check=False)
        run(['mount_apfs', '-o', 'rw', dev, str(mnt)])
        run(['tar', '-xpf', str(overlay), '-C', str(mnt)])
        run(['sync'])
        run(['fsck_apfs', '-n', dev])
        run(['umount', str(mnt)])
        vol = None
    finally:
        if vol is not None:
            dev = vol if vol.startswith('/dev/') else f'/dev/{vol}'
            subprocess.run(['umount', dev], check=False)
        run(['hdiutil', 'detach', disk])
        shutil.rmtree(mnt, ignore_errors=True)


def parse_bundle(d: bytes):
    if d[:8] != b'ANDROID!':
        raise ValueError('not an ANDROID! boot image')
    ks = struct.unpack_from('<I', d, 8)[0]
    pos = 0
    while True:
        i = d.find(b'\xcf\xfa\xed\xfe', pos, 4_000_000)
        if i < 0:
            raise ValueError('embedded Darwin boot bundle not found')
        if i >= HDR and struct.unpack_from('<I', d, i + 12)[0] == 12:
            lens = struct.unpack_from('<4I', d, i - HDR)
            if all(lens) and (i - PAGE - HDR) + HDR + sum(lens) == ks:
                b = i - HDR
                break
        pos = i + 4
    off = b + HDR
    parts = []
    for n in lens:
        parts.append(d[off:off + n])
        off += n
    # DTB/tail sits at align(original kernel_size); boot-16k.img has one extra
    # non-DTB page before it, which assemble() strips.
    old_toff = ((ks + PAGE - 1) // PAGE) * PAGE
    return b, lens, parts, off, d[old_toff:]


def assemble(base_boot: Path, seed: bytes, trust: bytes, out: Path):
    d = base_boot.read_bytes()
    b, lens, parts, bundle_end, tail_raw = parse_bundle(d)
    dtb_size, dtb_field = struct.unpack_from('<2I', d, 1648)
    tail = tail_raw
    if len(tail_raw) == dtb_size + PAGE:
        print('stripping extra 4096 B non-DTB page before tail', flush=True)
        tail = tail_raw[PAGE:]
    assert len(tail) == dtb_size, (len(tail), dtb_size)
    kc_len, tree_len = lens[0], lens[1]
    new_lens = (kc_len, tree_len, len(seed), len(trust))
    new_ks = (b - PAGE) + HDR + sum(new_lens)
    new_bundle_end = b + HDR + sum(new_lens)
    aligned = ((new_bundle_end + PAGE - 1) // PAGE) * PAGE
    result = bytearray(d[:b + HDR])
    struct.pack_into('<4I', result, b, *new_lens)
    result[b + 16:b + HDR] = CMD.encode('ascii').ljust(1024, b'\0')
    result.extend(parts[0])
    result.extend(parts[1])
    result.extend(seed)
    result.extend(trust)
    result.extend(b'\0' * (aligned - new_bundle_end))
    result.extend(tail)
    struct.pack_into('<I', result, 8, new_ks)
    struct.pack_into('<2I', result, 1648, dtb_size, dtb_field)
    out.write_bytes(result)

    v = out.read_bytes()
    b1, l1, p1, be1, ta1 = parse_bundle(v)
    assert l1 == new_lens and p1 == [parts[0], parts[1], seed, trust]
    assert be1 == new_bundle_end
    assert struct.unpack_from('<I', v, 8)[0] == new_ks
    assert len(v) == aligned + len(tail) and v[aligned:] == tail
    assert CDHASH_NEW in trust, 'new NMV2 CDHash missing from trustcache'

    logical, extents = packed_ramdisk.regions(seed)
    raw = bytearray(logical)
    for off, chunk in extents:
        raw[off:off + len(chunk)] = chunk

    import runpy
    saved = sys.argv
    sys.argv = [str(REPO / 'tools/muyu-memory.py')]
    try:
        layout = runpy.run_path(str(REPO / 'tools/muyu-memory.py'))['load'](
            REPO / 'inputs/muyu-memory.json', sku_top_reserve='auto')
    finally:
        sys.argv = saved
    mem = dyn.verify_boot_bundle_memory(v, layout)
    assert mem['dram_size'] == '0x200000000' and mem['bank_count'] == 2
    print('8G memory verify PASS', mem, flush=True)
    print('boot.img', out, len(v), 'sha256', hashlib.sha256(v).hexdigest(), flush=True)
    print('kc', hashlib.sha256(parts[0]).hexdigest()[:16],
          'adt', hashlib.sha256(parts[1]).hexdigest()[:16],
          'seed', hashlib.sha256(seed).hexdigest()[:16],
          'trust', hashlib.sha256(trust).hexdigest()[:16],
          'dtb', len(tail), 'cmdlen', len(CMD), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seed', type=Path, required=True, help='official scratch-data-nmv2-ram.img')
    p.add_argument('--trust', type=Path, required=True, help='apple-gpu-nmv2.trustcache')
    p.add_argument('--base-boot', type=Path, required=True, help='8 GB CI boot-16k.img')
    p.add_argument('--recipe', type=Path, required=True)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--skip-apfs', action='store_true', help='testing only: skip macOS APFS write')
    args = p.parse_args()
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=True)
    recipe = tomllib.loads(args.recipe.read_text())
    settings = recipe.get('settings', {})
    if not settings.get('skip_setup') or not settings.get('user') or not settings.get('password'):
        raise ValueError('recipe must enable skip_setup with a local user/password')

    seed = args.seed.read_bytes()
    raw = args.work / 'data.raw'
    print('unpacked seed logical', unpack_seed(seed, raw), 'B', flush=True)

    overlay = args.work / 'overlay.tar'
    print('overlay files', make_overlay(recipe, overlay), flush=True)
    if not args.skip_apfs:
        apply_overlay_macos(args.work, raw, overlay)
    new_seed = args.work / 'scratch-data-nmv2-skipsetup-ram.img'
    packed_ramdisk.pack(raw, new_seed)
    seed_bytes = new_seed.read_bytes()
    if not args.skip_apfs:
        logical, extents = packed_ramdisk.regions(seed_bytes)
        check = bytearray(logical)
        for off, chunk in extents:
            check[off:off + len(chunk)] = chunk
        for needle in (b'.AppleSetupDone', b'SkipSetupItems', b'autoLoginUser', b'kcpassword',
                       b'NativeAdrenoMetalV2.publish', b'NativeAdrenoMetalV2.bundle'):
            assert check.count(needle) > 0, f'seed lost {needle}'
        print('skip_setup marks verified', {n.decode(): check.count(n) for n in (
            b'.AppleSetupDone', b'SkipSetupItems', b'autoLoginUser', b'kcpassword')}, flush=True)
    print('new seed', new_seed, new_seed.stat().st_size, 'B sha256',
          hashlib.sha256(seed_bytes).hexdigest(), flush=True)
    assemble(args.base_boot, seed_bytes, args.trust.read_bytes(), args.out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
