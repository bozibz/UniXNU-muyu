#!/usr/bin/env python3
"""Replace the UEFI FD inside a composed Muyu v0 boot image.

The M6-F packaging script carries the M6E baseline's UEFI field.  This
recomposes that field with a newly built Mu-Silicium FD while keeping the
baseline BootShim, appended DTB/tail and the verified FAT payload unchanged.
The v0 header's kernel size and image ID are updated.
"""
import argparse
import hashlib
import json
import struct
import zlib
from pathlib import Path


PAGE = 4096


def align(value, boundary):
    return (value + boundary - 1) // boundary * boundary


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('boot', type=Path)
    parser.add_argument('fd', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()

    boot = args.boot.read_bytes()
    if boot[:8] != b'ANDROID!':
        raise SystemExit('input is not an Android boot image')
    kernel_size, kernel_addr, ramdisk_size, ramdisk_addr, second_size, second_addr, tags_addr, page, version, _ = (
        struct.unpack_from('<10I', boot, 8))
    if (page, version) != (PAGE, 0):
        raise SystemExit(f'expected Android v0/4096, got page={page} version={version}')
    if (kernel_addr, ramdisk_addr, second_size, second_addr, tags_addr) != (
            0x8000, 0x1000000, 0, 0, 0x1e00000):
        raise SystemExit('unexpected v0 load geometry')
    old_ramdisk_offset = PAGE + align(kernel_size, PAGE)
    if ramdisk_size != len(boot) - old_ramdisk_offset:
        raise SystemExit('ramdisk size does not reach the end of the input image')
    old_payload = boot[old_ramdisk_offset:]
    old_field = boot[PAGE:PAGE + kernel_size]

    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
    combined = decompressor.decompress(old_field) + decompressor.flush()
    tail = decompressor.unused_data
    if not tail.startswith(b'\xd0\x0d\xfe\xed'):
        raise SystemExit('UEFI kernel field has no appended FDT')
    new_fd = args.fd.read_bytes()
    if len(new_fd) >= len(combined):
        raise SystemExit('new FD is not shorter than the decompressed field')
    shim = combined[:len(combined) - len(new_fd)]
    old_fd = combined[len(shim):]
    if len(new_fd) != len(old_fd):
        raise SystemExit('new FD size differs from the baseline FD')
    if not shim:
        raise SystemExit('baseline BootShim is empty')

    compressor = zlib.compressobj(9, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    new_field = compressor.compress(shim + new_fd) + compressor.flush() + tail
    new_ramdisk_offset = PAGE + align(len(new_field), PAGE)
    header = bytearray(boot[:PAGE])
    struct.pack_into('<I', header, 8, len(new_field))
    header[16:20] = struct.pack('<I', len(old_payload))
    header[576:596] = b'\0' * 20
    digest = hashlib.sha1()
    for data in (new_field, old_payload, b''):
        digest.update(data)
        digest.update(struct.pack('<I', len(data)))
    header[576:596] = digest.digest()

    image = bytearray(header)
    image.extend(new_field)
    image.extend(b'\0' * (new_ramdisk_offset - len(image)))
    image.extend(old_payload)
    if len(image) != new_ramdisk_offset + len(old_payload):
        raise SystemExit('composed image geometry mismatch')

    checked = bytes(image)
    if checked[:8] != b'ANDROID!' or checked[PAGE:PAGE + len(new_field)] != new_field:
        raise SystemExit('composed image kernel field did not round-trip')
    if checked[new_ramdisk_offset:] != old_payload:
        raise SystemExit('composed image payload changed')
    verify = zlib.decompressobj(16 + zlib.MAX_WBITS)
    restored = verify.decompress(new_field) + verify.flush()
    if restored[:len(shim)] != shim or restored[len(shim):] != new_fd:
        raise SystemExit('new UEFI field does not decompress to BootShim + FD')
    if verify.unused_data != tail:
        raise SystemExit('appended DTB/tail changed')

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(checked)
    report = {
        'schema': 1,
        'input_boot': str(args.boot),
        'input_boot_sha256': sha256(boot),
        'uefi_fd': str(args.fd),
        'uefi_fd_sha256': sha256(new_fd),
        'baseline_uefi_fd_sha256': sha256(old_fd),
        'boot_shim_bytes': len(shim),
        'boot_shim_sha256': sha256(shim),
        'appended_dtb_tail_bytes': len(tail),
        'appended_dtb_tail_sha256': sha256(tail),
        'payload_bytes': len(old_payload),
        'payload_sha256': sha256(old_payload),
        'kernel_field_bytes': len(new_field),
        'kernel_field_sha256': sha256(new_field),
        'output_boot': str(args.output),
        'output_boot_sha256': sha256(checked),
        'output_boot_bytes': len(checked),
        'ramdisk_offset': new_ramdisk_offset,
        'status': 'offline-pass',
        'device_tested': False,
    }
    args.output.with_suffix(args.output.suffix + '.json').write_text(
        json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
