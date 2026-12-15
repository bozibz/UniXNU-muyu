#!/usr/bin/env python3
"""Select the Adreno 735 GPU stack in an isolated CI device checkout (iPadOS 27.0.1, 24A446).

The board's default build stays exactly as it is: `board.toml` lists no GPU component and no
GPU archive, so every existing defconfig keeps building without the driver. A GPU build applies
this selector to its disposable checkout first, the same way a logo build applies
select-muyu-logo-board.py:

    python3 device/scripts/select-muyu-gpu-board.py device/board.toml

It adds to [components] include:  Adreno740, AdrenoMetal
and inserts into [kernel] archives, in this order, before build-fileset-release-reference.py:

    prepare-muyu-gmu.py            build/sheng-gmu/{ShengGmuSource,ShengGmuVotesSource,
                                   ShengGmuCommandDbSource}.h from scripts/data/muyu-gmu-inputs.json
    component:Adreno740            build-arm-driver.py Adreno740 -> build/adreno740/libAdreno740.a
    build-native-adreno-kits.py    appends the GMU/SMMU/PM4 kit objects and the firmware slots
    build-adreno740-accelerator.py stages AGXAccelerator (needs scripts/data/ioaccelerator-base-abi-24A446.json)

The three scripts are no-ops unless XNU_NATIVE_ADRENO=1, so the same entries are harmless in a
configuration that has CONFIG_XNU_NATIVE_ADRENO off; the selector itself is only for
configs/muyu-gpu_defconfig (or any defconfig with CONFIG_XNU_NATIVE_ADRENO=y).

Idempotence is refused on purpose: a board that already lists Adreno740 or one of the archives
raises, so a double application cannot silently reorder the archive plan.
"""
import argparse
from pathlib import Path
import re
import tomllib

COMPONENTS = ('Adreno740', 'AdrenoMetal')
ARCHIVES = (
    'prepare-muyu-gmu.py',
    'component:Adreno740',
    'build-native-adreno-kits.py',
    'build-adreno740-accelerator.py',
)
# The release reference must stay last: the kernel archives end with it (board.toml comment).
ANCHOR = 'build-fileset-release-reference.py --tree . --lto'


def select(text):
    original = tomllib.loads(text)
    if original['board']['os_profile'] != 'ipados-27.0.1-24A446':
        raise ValueError('The GPU stack is qualified for iPadOS 27.0.1 (24A446) only')
    include = original['components']['include']
    archives = original['kernel']['archives']
    if 'Adreno740' in include or any(entry in archives for entry in ARCHIVES):
        raise ValueError('GPU stack must be selected exactly once')
    if ANCHOR not in archives:
        raise ValueError('board.toml [kernel] archives has no fileset release reference anchor')
    if any(entry.startswith('component:Adreno740') for entry in archives):
        raise ValueError('component:Adreno740 is already in [kernel] archives')

    def replace_one(pattern, replacement, data):
        result, count = re.subn(pattern, replacement, data, flags=re.M)
        if count != 1:
            raise ValueError(f'Expected one board declaration: {pattern}')
        return result

    text = replace_one(r'^include = \[([^\n]+)\]$',
                       r'include = [\1, ' + ', '.join(f'"{name}"' for name in COMPONENTS) + ']', text)
    block = ''.join(f'  "{entry}",\n' for entry in ARCHIVES)
    text = replace_one(r'^(\s*)"build-fileset-release-reference\.py --tree \. --lto",$',
                       block + r'\1"' + ANCHOR + '",', text)

    variant = tomllib.loads(text)
    expected = original
    expected['components']['include'].extend(COMPONENTS)
    kernel = expected['kernel']
    at = kernel['archives'].index(ANCHOR)
    kernel['archives'][at:at] = list(ARCHIVES)
    if variant != expected:
        raise ValueError('The GPU plan did not round-trip through board.toml')
    return text


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board', type=Path, help='board.toml in a disposable device checkout')
    args = parser.parse_args()
    args.board.write_text(select(args.board.read_text(encoding='utf-8')), encoding='utf-8', newline='\n')
    print('PASS: GPU stack selected in %s (components %s, archives %s)' %
          (args.board, ', '.join(COMPONENTS), ', '.join(ARCHIVES)))
