#!/usr/bin/env python3
"""Muyu prelink entry point: kits/XnuPrelink/emit_prelink.py with chained-import support.

The GPU kernel links GpuPowerProbe.o, which weak-references probe helpers and XNU hooks the
24A446 archive set does not define (see the weak shims in build-muyu-gop-legacy-27.py). ld64
with chained fixups records those references in the LC_DYLD_CHAINED_FIXUPS imports table, and
XnuPrelink's kc_image.py refuses any image whose imports count is non-zero ("Chained fixup
imports are not supported").

Two kinds of imports appear in a static kernel image:

  * weak-lookup binds to weak definitions in the same image (lib_ordinal 0xFD, weak_import=0):
    ld64 does not resolve a reference to a weak definition statically because a strong
    definition in another image could override it. Prelinking has no runtime weak lookup, so
    the bind is resolved to the definition's address from LC_SYMTAB and written as an ordinary
    (authenticated or plain) pointer with the bind word's PAC metadata;
  * weak imports with no definition anywhere (weak_import=1): these resolve to NULL at runtime,
    so the bind site is written as eight zero bytes after relocation.

Anything else (an unresolved non-weak import) is an error. This wrapper keeps the unmodified
XnuPrelink pipeline and adds exactly these pieces:

  * parse the imports table and log the imported symbol names (prelink.log);
  * in kc_image.Image.fixups(), resolve binds to in-image definitions into pointer entries,
    drop unresolved weak binds from the rebase map and remember them on the image;
  * after fileset_layout.relocate_native(), write a null pointer at each unresolved bind site.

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
    """[(name, weak_import, lib_ordinal)] from a dyld_chained_fixups_header."""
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
            # dyld_chained_import: lib_ordinal:8 (bits 0-7), weak_import:1 (bit 8), name_offset:23 (>> 9)
            raw, = struct.unpack_from('<I', data, table + 4 * index)
            lib_ordinal, weak, name_at = raw & 0xff, bool((raw >> 8) & 1), raw >> 9
        elif imports_format == 2:
            # dyld_chained_import_addend: same first word, followed by a 32-bit addend
            raw, _addend = struct.unpack_from('<II', data, table + 8 * index)
            lib_ordinal, weak, name_at = raw & 0xff, bool((raw >> 8) & 1), raw >> 9
        elif imports_format == 3:
            # dyld_chained_import_addend64: lib_ordinal:16, weak_import:1 (bit 16), name_offset:32 (>> 32)
            raw, _addend = struct.unpack_from('<QQ', data, table + 16 * index)
            lib_ordinal, weak, name_at = raw & 0xffff, bool((raw >> 16) & 1), raw >> 32
        else:
            raise ValueError(f'Unsupported chained fixup imports format {imports_format}')
        end = symbols.index(b'\0', name_at)
        result.append((symbols[name_at:end].decode('latin-1'), weak, lib_ordinal))
    return result


def defined_symbols(image):
    """{name: va} for section-defined symbols (N_SECT, including weak definitions)."""
    cached = getattr(image, '_muyu_defined_symbols', None)
    if cached is not None:
        return cached
    found = {}
    for address, names in image.symbols().items():
        for name in names:
            found.setdefault(name, set()).add(address)
    result = {}
    for name, addresses in found.items():
        if len(addresses) == 1:
            result[name] = next(iter(addresses))
    image._muyu_defined_symbols = result
    image._muyu_ambiguous_symbols = {name: sorted(addresses)
                                      for name, addresses in found.items() if len(addresses) > 1}
    return result


def fixups(self):
    """kc_image.Image.fixups with chained binds resolved or tolerated (see module docstring)."""
    found = self.command(kc_image.LC_DYLD_CHAINED_FIXUPS)
    if not found:
        self.imports, self.bind_sites, self.resolved_binds = [], {}, {}
        return {}
    dataoff, _ = struct.unpack_from('<II', self.data, found[0] + 8)
    header = struct.unpack_from('<7I', self.data, dataoff)
    if not header[4]:
        self.imports, self.bind_sites, self.resolved_binds = [], {}, {}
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
            len(imports), ', '.join('%s%s' % (name, ' [weak-import]' if weak else ' [lib 0x%02x]' % lib)
                                    for name, weak, lib in imports)))
    self.imports, self.bind_sites, self.resolved_binds = imports, {}, {}
    defined = defined_symbols(self)
    ambiguous = getattr(self, '_muyu_ambiguous_symbols', {})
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
                    # bits 51..61 the chain step; authenticated binds carry diversity/addrDiv/key
                    # in the same bit positions as an authenticated rebase word.
                    ordinal = value & 0xffff
                    if ordinal >= len(imports):
                        raise ValueError(f'Chained bind ordinal {ordinal} out of range at {site:#x}')
                    name, weak_import, lib_ordinal = imports[ordinal]
                    step = (value >> 51) & 0x7ff
                    if name in ambiguous:
                        raise ValueError(f'Ambiguous in-image definitions for {name!r}: '
                                         + ', '.join(f'{address:#x}' for address in ambiguous[name]))
                    target = defined.get(name)
                    if target is not None:
                        # Weak definition in this image: bind statically to it.
                        result[site] = (target, auth, (value >> 49) & 3 if auth else None,
                                        (value >> 32) & 0xffff if auth else None,
                                        (value >> 48) & 1 if auth else None)
                        self.resolved_binds[site] = (ordinal, target)
                    elif weak_import:
                        # Undefined weak import: dyld would bind NULL.
                        self.bind_sites[site] = ordinal
                    else:
                        raise ValueError(
                            f'Chained bind to non-weak import {name!r} (lib_ordinal {lib_ordinal:#x}, '
                            f'no definition in image) at {site:#x}')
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
    if self.resolved_binds:
        print('muyu-prelink: resolved %d weak-definition bind site(s) to in-image definitions: %s' % (
            len(self.resolved_binds),
            ', '.join(sorted({imports[ordinal][0] for ordinal, _ in self.resolved_binds.values()}))))
    return result


kc_image.Image.fixups = fixups

import fileset_layout  # noqa: E402
import fileset_segmented  # noqa: E402
import fileset_match  # noqa: E402  (imported before emit_prelink.main picks it up)
import emit_prelink  # noqa: E402

_original_relocate_native = fileset_layout.relocate_native
_original_split_references = fileset_layout.split_references


def split_references(image):
    """split_references() without pointer records whose site is an unresolved weak bind.

    ld64's split-segment table only describes references to image-local targets, so an
    unresolved bind site should not appear there; if one is listed as a pointer record, skip
    it instead of failing relocate_native()'s "pointer disagrees with fixup" check.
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
        print('muyu-prelink: zeroed %d unresolved weak import bind site(s) in the emitted kernel' % len(binds))
    return pointers, counts


fileset_layout.relocate_native = relocate_native
fileset_segmented.relocate_native = relocate_native

if __name__ == '__main__':
    emit_prelink.main()
