# SHLOG message window: 1 MiB → 4 MiB (2026-12-18)

## Why

The old layout had two 1 MiB limits:

- XNU `bsd/sys/msgbuf.h`: `MAX_MSG_BSIZE (1*1024*1024)`
- `board.toml`: `msgbuf=1048576`
- `package/BootLog.c`: `LogMsgBlocks = 256` (256 × 4 KiB), slots began at
  `LogSlotFirst = 257`.

With the icon addon's extra logging, a 300 s run filled the 1 MiB kernel buffer
and the earliest lines (including the 29 s `MUYU CPUFREQ` / `MUYU THERM` rows)
were gone by decode time.  The decoder (`read-board-log.py`) reads
`msg_first/msg_blocks/msg_bytes/slot_first/slot_count` from the header, so the
layout is dynamic.

## Change

- New XNU patch `patches/xnu-27/zzzzzzz-muyu-msgbuf-4m.patch` raises
  `MAX_MSG_BSIZE` to 4 MiB; added to `patches/xnu-27/series`.
- `board.toml`: `msgbuf=4194304`.
- `package/BootLog.c`: `LogMsgBlocks = 1024`, `LogSlotFirst = 1025`
  (`slot_count = (8192-1025)/16 = 447`, each slot 64 KiB).
- The local harness `reproduce/postprocess-log-boot.py` (outside the git
  repository) was changed to replace/add `msgbuf=4194304` instead of
  `msgbuf=1048576`, including its report field.

## Device verification

- gm145 (kernel `91bf432a…`): BootLog layout already 1024 but the postprocess
  harness still injected `msgbuf=1048576`, so `msg_bytes` stayed 1 MiB.  This is
  the control that caught the harness bug.
- gm146 (2 GiB Data): header `msg_blocks=1024`, `msg_bytes=1,728,855`;
  early CPUFREQ/THERM lines were present.  Its failure was Data ENOSPC, not a
  logging failure (see `DATA-ENOSPC-20261218.md`).
- gm147 (8 GiB Data reset): header `msg_blocks=1024`, `msg_bytes=452,246`,
  `slot_count=447`; `MUYU THERM summary` and `MUYU CPUFREQ` at ~26.9 s were
  retained, ENOSPC=0, backboF1/iconseP0 labels appeared and the lock screen was
  seen.

`panic: none` in the decoder only means no panic string was written; it is not
a boot-success test.  Use UI/lock-screen labels (and the screen itself).

## On-screen log console

`prepare-muyu-s0-observe.py` strips `-v -bravearktextconsole` from both menu
entries.  For screen logging add them back (the default entry is already
`xnu-console`) together with `muyu-panic-console=1`; the 1000-byte menu limit
was met by dropping `sheng-disable-jobs=com.apple.liveactivitiesd`, and for the
gm147 install boot also `muyu-touch-drv=1` (touch is restored on later boots).
