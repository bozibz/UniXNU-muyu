# Icon addon requirement after 042424f (2026-12-18)

After commit `042424f` ("usr: add signed icon service launchd cache"), the XNU
patch `zzzzzzu-muyu-icon-services-cache.patch` mounts the owner addon's
`/private/var/ngpu/xpc` over `/System/Library/xpc`.  That addon must therefore
contain the icon-service launchd cache:

```
xpc/launchd.plist
xpc/launchd.plist.sig
```

The old 7-file `gpuaddon-prime-20261216.bin` does **not** contain them.  Using
that old addon with a kernel carrying the 042424f patch makes the boot stall at
~108 s (the SHLOG stops at 59–64 s; GPU/CPU probes ran long before).  It is not
an early-reset lottery and not a CpuFreqProbe code issue: an A/B build with the
old CpuFreqProbe still hung (gm139), while a pre-042424f control image (gm134)
ran 330 s.

Use for packages built after `042424f`:

```
--gpu-addon build/gpuaddon-icon-gm131.bin
--owner-trust-cache build/owner-trust-icon-gm131.bundle
```

gm140 with the icon addon and the current CPUFreq probe (kernel `342bc9c3…`)
completed 310 s / 156 slots / 0 panic.  The same kernel used in gm137; gm140’s
early `MUYU CPUFREQ` lines were lost when the 1 MiB `msgbuf` rolled.
