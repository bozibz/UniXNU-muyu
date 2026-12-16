#!/usr/bin/env python3
"""Replace the UEFI firmware volume inside a 24A446 muyu v0 boot image.

The 24A446 images (m6e-baseline / m6f-touch-frame / smp-s0-stages) carry the
firmware as a v0 kernel section: gzip(BootShim + SILICIUM_UEFI.fd) + dtb,
followed by the packed FAT payload as the v0 ramdisk.  This script keeps the
baseline BootShim prefix and dtb, swaps in a new SILICIUM_UEFI.fd (for example
one built by build-muyu-firmware.yml with patches/uefi/muyu-gmu-pool.patch),
recomputes the Android v0 image ID and leaves the payload byte-identical.
"""

import argparse
import gzip
import hashlib
import json
import struct
from pathlib import Path

PAGE = 4096
FV_BYTES = 0x300000
FDT_MAGIC = b"\xd0\x0d\xfe\xed"
GEOMETRY = (0x8000, 0x1000000, 0, 0, 0x1E00000, PAGE, 0)


def align(value, boundary):
    return (value + boundary - 1) & -boundary


def sha(data):
    return hashlib.sha256(data).hexdigest()


def image_id(kernel, ramdisk):
    digest = hashlib.sha1()
    for data in (kernel, ramdisk, b""):
        digest.update(data)
        digest.update(struct.pack("<I", len(data)))
    return digest.digest()


def check_fv(fv, label):
    if len(fv) != FV_BYTES:
        raise ValueError(f"{label} is {len(fv):#x} bytes, expected {FV_BYTES:#x}")
    if fv[40:44] != b"_FVH":
        raise ValueError(f"{label} has no _FVH signature at 0x28")
    if struct.unpack_from("<Q", fv, 32)[0] != FV_BYTES:
        raise ValueError(f"{label} length field does not match {FV_BYTES:#x}")


def split_kernel(kernel):
    dtb_at = kernel.find(FDT_MAGIC)
    if dtb_at <= 0:
        raise ValueError("kernel section has no appended DTB")
    blob = gzip.decompress(kernel[:dtb_at])
    if len(blob) <= FV_BYTES:
        raise ValueError("kernel section is too small for a firmware volume")
    prefix, fv = blob[:-FV_BYTES], blob[-FV_BYTES:]
    check_fv(fv, "baseline FV")
    return prefix, fv, kernel[dtb_at:]


def repack(base_path, fd_path, output_path):
    base = base_path.read_bytes()
    if base[:8] != b"ANDROID!":
        raise ValueError("baseline is not an Android boot image")
    ksize, kaddr, rsize, raddr, second, saddr, tags, page, version, _ = (
        struct.unpack_from("<10I", base, 8)
    )
    if (kaddr, raddr, second, saddr, tags, page, version) != GEOMETRY:
        raise ValueError("unexpected Android v0 load geometry")
    kernel_at = page
    ramdisk_at = page + align(ksize, PAGE)
    if ramdisk_at + rsize != len(base):
        raise ValueError("unexpected image tail")
    kernel = base[kernel_at:kernel_at + ksize]
    ramdisk = base[ramdisk_at:ramdisk_at + rsize]
    if base[576:596] != image_id(kernel, ramdisk):
        raise ValueError("baseline v0 image ID mismatch")
    prefix, old_fv, dtb = split_kernel(kernel)

    fd = fd_path.read_bytes()
    check_fv(fd, "new FD")

    new_blob = prefix + fd
    new_kernel = gzip.compress(new_blob, compresslevel=9, mtime=0) + dtb
    header = bytearray(base[:page])
    struct.pack_into("<I", header, 8, len(new_kernel))
    header[576:596] = image_id(new_kernel, ramdisk)
    pad = b"\0" * (align(len(new_kernel), PAGE) - len(new_kernel))
    image = bytes(header) + new_kernel + pad + ramdisk

    # Round-trip checks on the produced image.
    if image[:8] != b"ANDROID!" or image[page:page + len(new_kernel)] != new_kernel:
        raise ValueError("new image did not round-trip")
    if image[page + len(new_kernel) + len(pad):] != ramdisk:
        raise ValueError("payload changed during repack")
    rebuilt_prefix, rebuilt_fv, rebuilt_dtb = split_kernel(new_kernel)
    if rebuilt_prefix != prefix or rebuilt_fv != fd or rebuilt_dtb != dtb:
        raise ValueError("rebuilt kernel section does not match prefix + FD + DTB")
    if bytes(header[:8]) != base[:8] or header[12:576] != base[12:576] \
            or header[596:] != base[596:page]:
        raise ValueError("unexpected header change outside kernel size and image ID")

    if output_path.exists():
        raise FileExistsError(f"refusing to overwrite {output_path}")
    output_path.write_bytes(image)
    return {
        "baseline": str(base_path),
        "baseline_sha256": sha(base),
        "fd": str(fd_path),
        "fd_sha256": sha(fd),
        "old_fv_sha256": sha(old_fv),
        "output": str(output_path),
        "output_bytes": len(image),
        "output_sha256": sha(image),
        "bootshim_bytes": len(prefix),
        "dtb_bytes": len(dtb),
        "payload_sha256": sha(ramdisk),
        "gzip_bytes": len(new_kernel) - len(dtb),
        "kernel_section_bytes": len(new_kernel),
        "status": "offline-pass",
        "device_tested": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="24A446 v0 boot image to take BootShim/DTB/payload from")
    parser.add_argument("fd", type=Path, help="SILICIUM_UEFI.fd (0x300000 bytes)")
    parser.add_argument("output", type=Path, help="new image path (must not exist)")
    parser.add_argument("--json", type=Path, help="write the repack report")
    args = parser.parse_args()
    report = repack(args.baseline, args.fd, args.output)
    text = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
