#!/usr/bin/env python3
"""Select the Adreno 735 GPU stack in an isolated CI device checkout (iPadOS 27.0.1, 24A446).

The board's default build stays exactly as it is: `board.toml` lists no GPU component and no
GPU archive, so every existing defconfig keeps building without the driver. A GPU build applies
this selector to its disposable checkout first, the same way a logo build applies
select-muyu-logo-board.py:

    python3 device/scripts/select-muyu-gpu-board.py device/board.toml

It adds to [components] include:  Adreno740, AdrenoMetal, AdrenoFirmware, AdrenoPM4,
ArmSmmu4K, AirNir, Sm8550Platform
inserts into [kernel] archives, in this order, before build-fileset-release-reference.py:

    prepare-muyu-gmu.py            build/sheng-gmu/{ShengGmuSource,ShengGmuVotesSource,
                                   ShengGmuCommandDbSource}.h from scripts/data/muyu-gpu27-inputs.json
    component:Adreno740            build-arm-driver.py Adreno740 -> build/adreno740/libAdreno740.a
    build-adreno740-kits.py        appends the GMU/SMMU/PM4 kit objects and the firmware slots
    build-adreno740-accelerator.py stages the Metal accelerator class

and appends [adt.chosen.gmu-memory.bytes] reg = "<base><size>" (little-endian u64 pair from
board.toml [gpu] gmu_pool_base/gmu_pool_bytes) so the generated 24A446 ADT carries /chosen/gmu-memory.

The 24A446 IOAccelerator base ABI fixture is present in the pinned framework, so the default
plan stages the Metal accelerator class too. `--no-accelerator` is kept as a bisect switch: it
omits that one entry and leaves the driver plus the GPU bring-up probe linked.

The three scripts are no-ops unless XNU_NATIVE_ADRENO=1, so the same entries are harmless in a
configuration that has CONFIG_XNU_NATIVE_ADRENO off; the selector itself is only for
configs/muyu-gpu_defconfig (or any defconfig with CONFIG_XNU_NATIVE_ADRENO=y).

muyu-gpu_defconfig is muyu-logo_defconfig + CONFIG_XNU_NATIVE_ADRENO=y, so a GPU build applies this
selector FIRST and select-muyu-logo-board.py SECOND:

    python3 device/scripts/select-muyu-gpu-board.py device/board.toml
    python3 device/scripts/select-muyu-logo-board.py device/board.toml

The order matters: build-muyu-gop-legacy-27.py compiles GpuPowerProbe.cpp against
build/sheng-gmu/*.h (prepare-muyu-gmu.py) and build/adreno740/include (component:Adreno740), so
those archives must run before the display archive. Applying the logo selector first would put
build-muyu-gop-legacy-27.py ahead of prepare-muyu-gmu.py.

Idempotence is refused on purpose: a board that already lists Adreno740 or one of the archives
raises, so a double application cannot silently reorder the archive plan.
"""
import argparse
import struct
from pathlib import Path
import re
import tomllib

# Sm8550Platform is a core-catalog kit that Adreno740 depends on. Even though the
# muyu build compiles the GMU/SMMU sources from the sm7675 feed (build-adreno740-kits.py),
# the core's build-input preflight checks Adreno740's declared dependency and requires this
# kit's source_files (ShengGmu.c, ShengGpuSmmu.c, ShengGmuCommandDb.c) to be present in the
# tree. Declaring it here makes the core fetch UniXNU-sm8550-common @ a9f45dc, which the
# core catalog pins, satisfying that preflight. Keep it last to match the GM porting.toml.
COMPONENTS = ('Adreno740', 'AdrenoMetal', 'AdrenoFirmware', 'AdrenoPM4', 'ArmSmmu4K', 'AirNir',
              'Sm8550Platform')
BASE_ARCHIVES = (
    'prepare-muyu-gmu.py',
    'component:Adreno740',
    'build-adreno740-kits.py',
)
ACCELERATOR = 'build-adreno740-accelerator.py'
ARCHIVES = BASE_ARCHIVES + (ACCELERATOR,)
# The release reference must stay last: the kernel archives end with it (board.toml comment).
ANCHOR = 'build-fileset-release-reference.py --tree . --lto'


def select(text, accelerator=True):
    entries = BASE_ARCHIVES + ((ACCELERATOR,) if accelerator else ())
    original = tomllib.loads(text)
    if original['board']['os_profile'] != 'ipados-27.0.1-24A446':
        raise ValueError('The GPU stack is qualified for iPadOS 27.0.1 (24A446) only')
    include = original['components']['include']
    archives = original['kernel']['archives']
    if 'Adreno740' in include or any(entry in archives for entry in ARCHIVES + (ACCELERATOR,)):
        raise ValueError('GPU stack must be selected exactly once')
    if ANCHOR not in archives:
        raise ValueError('board.toml [kernel] archives has no fileset release reference anchor')
    if any(entry.startswith('component:Adreno740') for entry in archives):
        raise ValueError('component:Adreno740 is already in [kernel] archives')
    chosen = original.get('adt', {}).get('chosen', {})
    if 'gmu-memory' in chosen:
        raise ValueError('GPU stack must be selected exactly once (adt.chosen.gmu-memory exists)')
    gpu = original.get('gpu', {})
    pool_base = int(str(gpu.get('gmu_pool_base', '0xc8000000')), 0)
    pool_bytes = int(str(gpu.get('gmu_pool_bytes', '0x2000000')), 0)
    if pool_base % 0x1000 or pool_bytes % 0x1000 or pool_bytes < 0x1a20000:
        raise ValueError('gmu_pool_base/gmu_pool_bytes must be page aligned and hold the 0x1412000 payload plus 22 MiB')
    # /chosen/gmu-memory (reg = <base size>): the pinned UniXNU devicetree.py emits open-ended
    # [adt.chosen.*] children, while top-level [adt.gmu-memory.*] (uke's board.toml shape) is not
    # in its whitelist and would be dropped silently.
    pool_reg = struct.pack('<QQ', pool_base, pool_bytes).hex()

    def replace_one(pattern, replacement, data):
        result, count = re.subn(pattern, replacement, data, flags=re.M)
        if count != 1:
            raise ValueError(f'Expected one board declaration: {pattern}')
        return result

    text = replace_one(r'^include = \[([^\n]+)\]$',
                       r'include = [\1, ' + ', '.join(f'"{name}"' for name in COMPONENTS) + ']', text)
    block = ''.join(f'  "{entry}",\n' for entry in entries)
    text = replace_one(r'^(\s*)"build-fileset-release-reference\.py --tree \. --lto",$',
                       block + r'\1"' + ANCHOR + '",', text)
    if not text.endswith('\n'):
        text += '\n'
    text += ('\n# GPU bring-up: reserved GMU/GPU payload pool (board.toml [gpu] gmu_pool_base/gmu_pool_bytes;\n'
             '# must match the UEFI "GMU Pool" memory-map entry and the ShengGmuSource.h pool macros).\n'
             '[adt.chosen.gmu-memory.bytes]\n'
             f'reg = "{pool_reg}"\n')

    variant = tomllib.loads(text)
    expected = original
    expected['components']['include'].extend(COMPONENTS)
    kernel = expected['kernel']
    at = kernel['archives'].index(ANCHOR)
    kernel['archives'][at:at] = list(entries)
    expected.setdefault('adt', {}).setdefault('chosen', {})['gmu-memory'] = {'bytes': {'reg': pool_reg}}
    if variant != expected:
        raise ValueError('The GPU plan did not round-trip through board.toml')
    return text


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board', type=Path, help='board.toml in a disposable device checkout')
    parser.add_argument('--no-accelerator', action='store_true',
                        help='bisect switch: omit build-adreno740-accelerator.py')
    args = parser.parse_args()
    entries = BASE_ARCHIVES + (() if args.no_accelerator else (ACCELERATOR,))
    args.board.write_text(select(args.board.read_text(encoding='utf-8'), accelerator=not args.no_accelerator),
                          encoding='utf-8', newline='\n')
    print('PASS: GPU stack selected in %s (components %s, archives %s)' %
          (args.board, ', '.join(COMPONENTS), ', '.join(entries)))
