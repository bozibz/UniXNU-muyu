#!/usr/bin/env python3
"""Muyu prelink entry point: kits/XnuPrelink/emit_prelink.py with weak-import support.

The GPU kernel links GpuPowerProbe.o, which weak-references probe helpers and XNU hooks the
24A446 archive set does not define (see the weak shims in build-muyu-gop-legacy-27.py).
ld64 with chained fixups records every unresolved weak reference as a weak bind in the
LC_DYLD_CHAINED_FIXUPS imports table, and XnuPrelink's kc_image.py refuses any image whose
imports count is non-zero ("Chained fixup imports are not supported").

A weak import resolves to 0 at runtime (the probe only tests it against NULL), so this wrapper
keeps the unmodified XnuPrelink pipeline and adds exactly the missing piece:

  * parse the imports table; refuse anything that is not a weak import;
  * in kc_image.Image.fixups(), drop bind sites from the rebase map (they are not pointers to
    native objects) and remember them on the image;
  * after fileset_layout.relocate_native(), write a null pointer at each bind site so the
    emitted kernel cache carries the value dyld would bind;
  * log the imported symbol names (prelink.log) for follow-up cleanup in the device repo.

board.toml [kernel.prelink] tool points here instead of kits/XnuPrelink/emit_prelink.py.
"""
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / 'kits' / 'XnuPrelink'
if str(KIT) not in sys.path:
    sys.path.insert(0, str(KIT))

import kc_image  # noqa: E402

_original_fixups = kc_image.Image.fixups
_logged_imports = set()


def parse_imports(data, dataoff, imports_offset, symbols_offset, count, imports_format, symbols_format):
    """[(name, weak_import)] from a dyld_chained_fixups_header."""
    if not count:
        return []
    symbols_at = dataoff + symbols_offset
    if symbols_format == 0:
        symbols = data[symbols_at:]
    elif symbols_format == 1:
        size, = struct.unpack_from('<I', data, symbols_at)
        symbols = zlib.decompress(data[symbols_at + 4:symbols_at + 4 + size])
    else:
        raise ValueError(f'Unsupported chained fixup symbols format {symbols_format}')
    table = dataoff + imports_offset
    result = []
    for index in range(count):
        if imports_format == 1:
            # dyld_chained_import: lib_ordinal:8, weak_import:1 (bit 8), name_offset:23 (>> 9)
            raw, = struct.unpack_from('<I', data, table + 4 * index)
            weak, name_at = bool((raw >> 8) & 1), raw >> 9
        elif imports_format == 2:
            # dyld_chained_import_addend: same first word, followed by a 32-bit addend
            raw, _addend = struct.unpack_from('<II', data, table + 8 * index)
            weak, name_at = bool((raw >> 8) & 1), raw >> 9
        elif imports_format == 3:
            # dyld_chained_import_addend64: lib_ordinal:16, weak_import:1 (bit 16), name_offset:32 (>> 32)
            raw, _addend = struct.unpack_from('<QQ', data, table + 16 * index)
            weak, name_at = bool((raw >> 16) & 1), raw >> 32
        else:
            raise ValueError(f'Unsupported chained fixup imports format {imports_format}')
        end = symbols.index(b'\0', name_at)
        result.append((symbols[name_at:end].decode('latin-1'), weak))
    return result


def fixups(self):
    """kc_image.Image.fixups with weak binds tolerated (see module docstring)."""
    found = self.command(kc_image.LC_DYLD_CHAINED_FIXUPS)
    if not found:
        self.imports, self.bind_sites = [], {}
        return {}
    dataoff, _ = struct.unpack_from('<II', self.data, found[0] + 8)
    header = struct.unpack_from('<7I', self.data, dataoff)
    if not header[4]:
        self.imports, self.bind_sites = [], {}
        return _original_fixups(self)
    _, starts_offset, imports_offset, symbols_offset, count, imports_format, symbols_format = header
    header_key = ('header', dataoff, header)
    if header_key not in _logged_imports:
        _logged_imports.add(header_key)
        print('muyu-prelink: chained fixups header %r' % (header,))
    imports = parse_imports(self.data, dataoff, imports_offset, symbols_offset, count,
                            imports_format, symbols_format)
    key = tuple(imports)
    if key not in _logged_imports:
        _logged_imports.add(key)
        print('muyu-prelink: %d chained import(s): %s' % (
            len(imports), ', '.join('%s%s' % (name, '' if weak else ' [strong]') for name, weak in imports)))
    self.imports, self.bind_sites = imports, {}
    table = dataoff + starts_offset
    chains, = struct.unpack_from('<I', self.data, table)
    result = {}
    for index in range(chains):
        relative, = struct.unpack_from('<I', self.data, table + 4 + 4 * index)
        if not relative:
            continue
        at = table + relative
        _, page_size, fmt, segment_offset, _, pages = struct.unpack_from('<IHHQIH', self.data, at)
        if fmt not in (kc_image.PTR_ARM64E_KERNEL, kc_image.PTR_64_KERNEL_CACHE):
            raise ValueError(f'Unsupported chained pointer format {fmt}')
        for page, start in enumerate(struct.unpack_from(f'<{pages}H', self.data, at + 22)):
            if start == 0xffff:
                continue
            if start & 0x8000:
                raise ValueError('Multi-start pages are not supported')
            site = self.base + segment_offset + page * page_size + start
            while True:
                value, = struct.unpack_from('<Q', self.data, self.offset(site, 8))
                auth = value >> 63
                if fmt == kc_image.PTR_64_KERNEL_CACHE:
                    if (value >> 30) & 3:
                        raise ValueError('Only cache level 0 is supported')
                    target, step = self.base + (value & 0x3fffffff), (value >> 51) & 0xfff
                elif (value >> 62) & 1:
                    # arm64e bind (plain or authenticated): low 16 bits are the import ordinal,
                    # bits 51..61 the chain step. Only a weak import may be bound to null here.
                    ordinal = value & 0xffff
                    if ordinal >= len(imports) or not imports[ordinal][1]:
                        name = imports[ordinal][0] if ordinal < len(imports) else f'#{ordinal}'
                        raise ValueError(f'Chained bind to non-weak import {name!r} at {site:#x}')
                    self.bind_sites[site] = ordinal
                    step = (value >> 51) & 0x7ff
                    if not step:
                        break
                    site += step * 4
                    continue
                else:
                    offset = value & 0xffffffff if auth else (value & 0x7ffffffffff) | ((value >> 43) & 0xff) << 56
                    target, step = self.base + offset, (value >> 51) & 0x7ff
                result[site] = (target, auth, (value >> 49) & 3 if auth else None,
                                (value >> 32) & 0xffff if auth else None, (value >> 48) & 1 if auth else None)
                if not step:
                    break
                site += step * 4
    return result


kc_image.Image.fixups = fixups

import fileset_layout  # noqa: E402
import fileset_segmented  # noqa: E402
import fileset_match  # noqa: E402  (imported before emit_prelink.main picks it up)
import emit_prelink  # noqa: E402

_original_relocate_native = fileset_layout.relocate_native
_original_split_references = fileset_layout.split_references


def split_references(image):
    """split_references() without pointer records whose site is a weak bind.

    ld64's split-segment table only describes references to image-local targets, so a bind
    site should not appear there; if one is listed as a pointer record, skip it instead of
    failing relocate_native()'s "pointer disagrees with fixup" check.
    """
    binds = getattr(image, 'bind_sites', {})
    for kind, source_section, source_offset, target_section, target_offset in _original_split_references(image):
        if kind in (2, 13) and binds:
            source = image.sections[source_section - 1]['va'] + source_offset if source_section else image.base + source_offset
            if source in binds:
                continue
        yield kind, source_section, source_offset, target_section, target_offset


fileset_layout.split_references = split_references


def relocate_native(data, layout):
    pointers, counts = _original_relocate_native(data, layout)
    binds = getattr(layout.native, 'bind_sites', {})
    for site in binds:
        at = layout.translate(site) - layout.cache.base
        data[at:at + 8] = bytes(8)
    if binds:
        counts['weak_bind_sites_zeroed'] += len(binds)
        print('muyu-prelink: zeroed %d weak bind site(s) in the emitted kernel' % len(binds))
    return pointers, counts


fileset_layout.relocate_native = relocate_native
fileset_segmented.relocate_native = relocate_native

if __name__ == '__main__':
    emit_prelink.main()
