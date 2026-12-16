#!/usr/bin/env python3
"""Focused tests for repack-muyu-uefi-boot.py."""

import gzip
import importlib.util
import struct
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).with_name("repack-muyu-uefi-boot.py")
MODULE_SPEC = importlib.util.spec_from_file_location("repack_muyu_uefi_boot", MODULE_PATH)
if MODULE_SPEC is None or MODULE_SPEC.loader is None:
    raise RuntimeError("could not load repack-muyu-uefi-boot.py")
repack = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(repack)


def make_fv(tag):
    fv = bytearray(repack.FV_BYTES)
    struct.pack_into("<Q", fv, 32, repack.FV_BYTES)
    fv[40:44] = b"_FVH"
    payload = tag + b" firmware body"
    fv[0x100:0x100 + len(payload)] = payload
    return bytes(fv)


def make_boot_image(prefix, fv, dtb, ramdisk):
    kernel = gzip.compress(prefix + fv, compresslevel=9, mtime=0) + dtb
    header = bytearray(repack.PAGE)
    header[:8] = b"ANDROID!"
    kaddr, raddr, second, saddr, tags, page, version = repack.GEOMETRY
    struct.pack_into("<10I", header, 8, len(kernel), kaddr, len(ramdisk), raddr,
                     second, saddr, tags, page, version, 0)
    header[576:596] = repack.image_id(kernel, ramdisk)
    pad = b"\0" * (repack.align(len(kernel), repack.PAGE) - len(kernel))
    return bytes(header) + kernel + pad + ramdisk


class RepackTests(unittest.TestCase):
    def test_repack_swaps_fv_keeps_payload_and_dtb(self):
        prefix = b"BOOTSHIM" * 14
        dtb = repack.FDT_MAGIC + b"dtb-bytes"
        ramdisk = b"R" * 8192
        base = make_boot_image(prefix, make_fv(b"old"), dtb, ramdisk)
        new_fv = make_fv(b"new")
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            base_path = directory / "base.img"
            fd_path = directory / "SILICIUM_UEFI.fd"
            output_path = directory / "out.img"
            base_path.write_bytes(base)
            fd_path.write_bytes(new_fv)
            report = repack.repack(base_path, fd_path, output_path)
            image = output_path.read_bytes()
            self.assertEqual(report["bootshim_bytes"], len(prefix))
            self.assertEqual(report["payload_sha256"], repack.sha(ramdisk))
            self.assertEqual(image[-len(ramdisk):], ramdisk)
            ksize = struct.unpack_from("<I", image, 8)[0]
            kernel = image[repack.PAGE:repack.PAGE + ksize]
            dtb_at = kernel.find(repack.FDT_MAGIC)
            self.assertEqual(kernel[dtb_at:], dtb)
            self.assertEqual(gzip.decompress(kernel[:dtb_at]), prefix + new_fv)
            ramdisk_at = repack.PAGE + repack.align(ksize, repack.PAGE)
            self.assertEqual(image[576:596], repack.image_id(kernel, image[ramdisk_at:]))
            with self.assertRaises(FileExistsError):
                repack.repack(base_path, fd_path, output_path)

    def test_bad_geometry_is_rejected(self):
        prefix = b"B" * 16
        base = bytearray(make_boot_image(prefix, make_fv(b"old"), repack.FDT_MAGIC + b"d", b"r" * 4096))
        struct.pack_into("<I", base, 12, 0x80000)
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            base_path = directory / "base.img"
            fd_path = directory / "fd.bin"
            base_path.write_bytes(bytes(base))
            fd_path.write_bytes(make_fv(b"new"))
            with self.assertRaisesRegex(ValueError, "load geometry"):
                repack.repack(base_path, fd_path, directory / "out.img")

    def test_wrong_fv_size_is_rejected(self):
        prefix = b"B" * 16
        base = make_boot_image(prefix, make_fv(b"old"), repack.FDT_MAGIC + b"d", b"r" * 4096)
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            base_path = directory / "base.img"
            fd_path = directory / "fd.bin"
            base_path.write_bytes(base)
            fd_path.write_bytes(b"\0" * 4096)
            with self.assertRaisesRegex(ValueError, "expected 0x300000"):
                repack.repack(base_path, fd_path, directory / "out.img")


if __name__ == "__main__":
    unittest.main()
