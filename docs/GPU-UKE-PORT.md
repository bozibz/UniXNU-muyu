# GPU：把 Xiaomi Pad 7（uke）的 GPU 栈移植到 muyu（2026-12-15）

> 来源：`TongHuaQWQ/macOS-ForUke` @ `9cbd32b48f5f2458d6a80ffba621d95e08bbf91d`（uke，SM7675 / Adreno 732，
> macOS 27.3，Native Metal 已上机）。目标：本仓库 `muyu`（SM8635 / Adreno 735，iPadOS 27.0.1 / 24A446）。
> 本文只写**已经落地在 `muyu-gpu` 分支上的东西**和**还没接的线**；没有一项是上机验证过的。

## 1. 为什么 uke 的 GPU 能直接拿来用

| 项 | uke（参考） | muyu（本机） | 结论 |
| --- | --- | --- | --- |
| GPU | Adreno 732 | Adreno 735 | 同代 `qcom,adreno-gpu-gen7-11-0` |
| `qcom,chipid` | `0x43030b00` | `0x43030b00` | **同一个 chip id**，驱动 profile 表直接命中 |
| GMU 固件 chip id | `0x070b0000` | `0x070b0000` | 相同（CM3 镜像里的比较字面量） |
| GPU/GMU/SMMU 窗口 | `0x3d00000+0x40000` / `0x3d68000+0x37000` / `0x3da0000+0x40000` | 同左（muyu 自己的 DTB 读出） | 相同 |
| GMU PDC | `0xb280000+0x10000` | `0xb280000+0x10000` | 相同 |
| GPUCC / GCC | `0x3d90000+0xa000` / `0x100000` | 同左（`qcom,cliffs-gpucc` / `qcom,cliffs-gcc`） | 相同（都是 cliffs） |
| SID user/secure/gmu | 0 / 2 / 5 | 0 / 2 / 5 | 相同 |
| AOP cmd-db | `0x81c60000+0x20000` | `0x81c60000+0x20000` | 相同 |
| ZAP 预留 | `0x9899a000+0x2000` | `0x9899a000+0x2000` | 相同 |
| GPU OPP | 9 档，950→255 MHz，initial 8 | **11 档，1100→255 MHz，initial 10** | **不同**：用 muyu 自己的 DT |
| GMU OPP | 220 / 550 MHz | 220 / 550 MHz | 相同 |
| SQE / GMU 固件 | `gen71100_{sqe.fw,gmu.bin}` | 逐字节相同 | 可直接用 |
| ZAP 固件 | `12949928…` | **`463ba9b7…`** | **不同**：只用 muyu 自己的 |
| 页大小 | 4K | 4K | 相同 |
| SoC 层 | `UniXNU-sm7675-common` | 同一个（`feeds.toml` 已 pin `7f857a8`） | 相同 |

所以"移植"不是重写驱动：uke 的 `drivers/Adreno740`（NativeAdreno 的 uke 分叉）已经带着
`gen7_11_0` profile、cliffs 的窗口选择、`gmu_pool` 预留池 `adopt` 路径和 A732 的 UBWC 参数
（swizzle 6，与 muyu 的 `[gpu] ubwc_swizzle` 一致）。需要做的是：把驱动拿过来、用 **muyu 自己的**
OPP / 固件 / DTB 事实喂给它、再把构建链接上。

## 2. 本分支已落地（`muyu-gpu`，基于 `m6f-touch-frame` a8b396a）

| 文件 | 内容 |
| --- | --- |
| `drivers/Adreno740/**`（121 个文件） | uke 的 NativeAdreno 分叉，**逐字节导入**（树 sha256 `84dd3f5d317e5ea01ec98a768f5daf53c91b285866f577d55a5d0af6f505ddab`） |
| `feeds.toml` | 新增 `Adreno740` 的 `local = "drivers/Adreno740"` 覆盖（与 uke 同一条板级 pin 的理由） |
| `scripts/derive-muyu-gmu-inputs.py` | 从 muyu 自己的 `fw/stock/dtb_3.dtb` + `fw/android-harvest` + `scripts/data/adreno-profiles.json` 派生并记录一份自包含的 `scripts/data/muyu-gmu-inputs.json`（uke `uke-gpu-inputs.json` 的字段形状，纯 Python FDT 解析，不需要 `fdtget`） |
| `scripts/data/muyu-gmu-inputs.json` | 派生结果：11 GPU OPP + off、2 GMU OPP + off、7 档带宽、19 条 RSC/PDC 写、37 个寄存器偏移、5 个窗口、SID、cmd-db、zap、BCM 策略、三个固件 pin（含 muyu 自己的 ZAP `463ba9b7…`） |
| `scripts/prepare-muyu-gmu.py` | uke `prepare-uke-gmu.py` 构建模式的 muyu 版：核对 `board.toml [gpu]`、校验固件 pin（有文件就校验、没有就留弱符号）、生成 `build/sheng-gmu/{ShengGmuSource.h,ShengGmuVotesSource.h,ShengGmuCommandDbSource.h,muyu-gmu-report.json}`；`XNU_NATIVE_ADRENO != 1` 时 SKIP |
| `scripts/check-muyu-gmu-port.py` | host 自检：跑一遍生成器并断言常量（chip id、窗口、池地址、OPP、BCM、cmd-db、驱动 profile、选择器/探针接线、GMU Pool 固件线接线等 46 项） |
| `configs/muyu-gpu_defconfig` | `muyu-logo_defconfig` + `CONFIG_XNU_NATIVE_ADRENO=y`（非默认配置） |
| `scripts/build-adreno740-accelerator.py` | uke 的 `AGXAccelerator` 分阶段构建脚本，原样拷入（已按 `UNIXNU_IPSW_BUILD` 区分 24A446 的 `IOAcceleratorES` 路径；`scripts/data/ioaccelerator-base-abi-24A446.json` 仍需在 CI 里用 `audit-target-accelerator-base.py` 生成） |
| `scripts/build-native-adreno-kits.py` | 替换为 uke 版本（`kits/muyu`、`build/sheng-gmu/*.h`、`scripts/data/muyu-gmu-inputs.json`、`.cache/firmware/muyu-gpu`、哨兵 `MUYUFW_*`），把 GMU/SMMU/PM4 kit 与三块固件并入 `build/adreno740/libAdreno740.a` |
| `scripts/make-muyu-adt.py` | 新增可选参数 `--gmu-pool base:bytes`：给出时才在 `/chosen` 下发 `gmu-memory` 节点（默认不输出，现有构建的内存图不变） |
| `scripts/select-muyu-gpu-board.py` | CI 一次性 checkout 的 GPU 选择器：追加 `Adreno740`/`AdrenoMetal`、4 条 archives 和 `[adt.chosen.gmu-memory.bytes]`（`/chosen/gmu-memory`，取自 `[gpu] gmu_pool_*`），重复应用拒绝；`--no-accelerator` 去掉 `build-adreno740-accelerator.py` |
| `package/GpuPowerProbe.cpp` | 换成 uke 的完整 GPU 探针（2243 行）：`gpu-power=<n>`/`sheng-gpu-power=<n>`（含 `sheng-gpu-zap`、`gpu-zap`、`gpu-wc`、`gpu-walk`、`gpu-coherent`、`gpu-owned-coherent`、`gpu-metal`、`gpu-selftest` 等），从 GCC/GPUCC 上电一路到 GMU 冷启动、GX 上电、GPU SMMU/CP 初始化、ZAP、自检和 Metal accelerator 发布；还定义 `native_gpu_dcvs[15]`、`native_gpu_idle()`、`native_gpu_revote_now()` |
| `package/GpuPowerBoard.h` / `GpuPowerBoardTests.c` | 换成 uke 的 cliffs 偏移版（muyu 原来的是 SM8550 偏移：`GPB_CC_CX_GDSCR 0x9108` 等，只有旧的 sheng 探针在用）；host 测试 5 + 16 例通过 |
| `package/GpuDcvsOpps.h` | 新增：uke 的 DCVS OPP 表（校验 GMU 下发的 0/递增 OPP 表，拒绝畸形表） |
| `package/ShengGmuVotes.c` | 换成 uke 版：补上 `sheng_gmu_build_fail` 失败原因计数和 `ShengGmuPerfVote()`（DCVS 投票用）；muyu 的 `ShengGmu.c`/`ShengGmu.h` 保留自己的两处改动（poll 超时 10 ms、`pre_hfi` 钩子） |
| `package/LegacyDisplayProbe27.cpp` | 在 `native_legacy_display_late_probe()` 里通过 weak_import 调用 `sheng_gpu_power_probe()`：只有链接了 Adreno 驱动的构建才有这个函数，默认无 boot-arg 时是空操作 |
| `scripts/build-muyu-gop-legacy-27.py` | 24A446 显示 archive 的实际构建脚本：`XNU_NATIVE_ADRENO=1` 时才编译 `GpuPowerProbe.cpp` 进 `libNativeLegacyDisplay.late.a`，并在生成的 `LegacyDisplaySupport27.cpp` 里为探针引用的 17 线专属符号（`native_hid_input_events`、`native_usb_stats`、`native_buttons_stats`、`native_backlight_stats`、`native_bluetooth_stats`、`boot_progress_ext{,_wide}`、`sheng_cpufreq_probe`、`native_adreno_trace_stage`）提供 weak 定义 |
| `scripts/build-arm-driver.py` | `Adreno740` 分支改输出 `build/adreno740`、include `kits/muyu` + `build/adreno740/include` |
| `scripts/check-gpu-power-host.py` | 指向 `package/`（构建树里是 `kits/muyu`），与 uke 版一致；可加 `--cc` |
| `docs/GPU-UKE-PORT.md` | 本文 |

### 2.1 生成的头文件相对 17 线老脚本多出来的东西

muyu 17 线已有 `scripts/gen-muyu-gmu-source.py` / `gen-muyu-gmu-votes.py`（写 `build/gpu/`，给老的
`MuyuGpuPowerProbe` 探针用）。新驱动要的是 uke 的 `build/sheng-gmu/` 布局，且多了四个宏：

```c
#define SHENG_GMU_POOL_BASE  UINT64_C(0xc8000000)   /* 保留池，驱动用 IODeviceMemory::withRange adopt */
#define SHENG_GMU_POOL_BYTES 33554432u              /* 32 MiB */
#define SHENG_GPU_POOL_BASE  (UINT64_C(0xc8000000) + UINT64_C(0x1600000))  /* 0xc9600000，+22 MiB */
#define SHENG_GPU_POOL_BYTES 0x800000u              /* 8 MiB，GPU SMMU 表 + SQE/ring */
```

池地址来自 `board.toml [gpu] gmu_pool_base/gmu_pool_bytes`（目前是 uke 的值，**还没在 muyu 上实测**），
必须与 ADT 的 `gmu-memory` 节点、UEFI 的 `GMU Pool` 内存表项三处一致。

### 2.2 验证（Windows，2026-12-15）

```text
python scripts/derive-muyu-gmu-inputs.py --dtb <muyu dtb_3.dtb> ... \
    --firmware "<04-构建输入 目录>"
PASS: wrote scripts/data/muyu-gmu-inputs.json (11 GPU OPPs + off, 7 bandwidths, 19 RSC writes, 37 defines)

python scripts/check-muyu-gmu-port.py
PASS: 46 checks

# GPU 电源/时钟状态机 host 测试（MinGW gcc 16.2；无 ASan 运行时，去掉 -fsanitize 后编译运行）
PASS: 5 GMU clock bring-up cases (Linux PLL/RCG/branch values and order, lock and update timeouts, running PLL, CX off)
PASS: 16 gated-sequence cases over a software register peer (mode gating, single Linux-style AHB enable, prerequisite skips, window absence, SMR scan cap)
```

`muyu-gmu-inputs.json` 里 `provenance.hardware_registers_observed = false`、`report.hardware_ready = false`：
这只是 host 侧一致，**没有任何一项是设备结果**。

## 3. 还没接的线（按依赖顺序）

1. **`board.toml` 接线：改用 CI 选择器，默认板面不动（2026-12-15 更新）**
   直接把 GPU 条目写进 `board.toml` 会让每个 `CONFIG_XNU_BUILD_ARCHIVES=y` 的 defconfig 都跑
   `component:Adreno740`（`build-arm-driver.py` 不读 `XNU_NATIVE_ADRENO`，缺 `build/sheng-gmu` 头就编不过）。
   所以沿用仓库里 logo 构建的现成做法（`scripts/select-muyu-logo-board.py`），新增
   **`scripts/select-muyu-gpu-board.py`**：在 CI 的一次性 checkout 里对 `device/board.toml` 打补丁，
   默认 `board.toml` 保持零 GPU 条目（`check-muyu-gmu-port.py` 有断言）。
   用法（`muyu-gpu_defconfig` 是 `muyu-logo_defconfig` + `CONFIG_XNU_NATIVE_ADRENO=y`，两个选择器都要用，
   **GPU 选择器先、logo 选择器后**）：

   ```bash
   python3 device/scripts/select-muyu-gpu-board.py --no-accelerator device/board.toml
   python3 device/scripts/select-muyu-logo-board.py device/board.toml
   ```

   顺序原因：`build-muyu-gop-legacy-27.py` 在 `XNU_NATIVE_ADRENO=1` 时编译 `GpuPowerProbe.cpp`，需要
   `build/sheng-gmu/*.h`（`prepare-muyu-gmu.py`）和 `build/adreno740/include`（`component:Adreno740`），
   所以 GPU 的三条 archives 必须排在显示 archive 之前；反过来的话显示 archive 会跑到 `prepare-muyu-gmu.py`
   前面。`check-muyu-gmu-port.py` 两种顺序都有断言（正确顺序 PASS、错误顺序能被识别）。重复应用会报错拒绝。
   选择器做的事：
   - `[components] include` 追加 `"Adreno740"`, `"AdrenoMetal"`（`AdrenoPM4` / `AdrenoFirmware` / `ArmSmmu4K` /
     `Sm8550Platform` 随 `Adreno740` 的 dependencies 自动带入；`GopFramebuffer` 仍由 logo 构建自己的选择器负责，
     不与本选择器重复）；
   - 追加 `[adt.chosen.gmu-memory.bytes]`（见下面第 3 条）；
   - `[kernel] archives` 在 `build-fileset-release-reference.py --tree . --lto` 之前依次插入
     `"prepare-muyu-gmu.py"`, `"component:Adreno740"`, `"build-native-adreno-kits.py"`,
     `"build-adreno740-accelerator.py"`。后三个脚本在 `XNU_NATIVE_ADRENO!=1` 时是 no-op，只有
     `component:Adreno740` 无条件执行，而它只在选择器打过补丁的构建里出现。
   同批还修了两个设备侧脚本的错配（否则 GPU 构建一定失败）：
   - `scripts/build-arm-driver.py` 的 `Adreno740` 分支输出目录 `build/native-adreno` → **`build/adreno740`**
     （catalog 声明的 outputs、`build-native-adreno-kits.py` 追加对象的路径、`build-xnu-4k-baseline.sh` 里
     `XNU_NATIVE_ADRENO=1` force_load 的 `ADRENO_ARCHIVE` 三处都是 `build/adreno740/libAdreno740.a`）；
   - 同一分支的 include 从 `kits/braveark`（17 线名字）改为 **`kits/muyu`**，并补上
     `build/adreno740/include`；`build/sheng-gmu` 原本就有。
   - `build-native-adreno-kits.py`（uke 版）与 `build-adreno740-accelerator.py` 已在 `abde574` 落地。
   - 仍缺：`scripts/data/ioaccelerator-base-abi-24A446.json`（uke 只带 `26C5035r` 那份）。
     `build-adreno740-accelerator.py` 在 24A446 上会去找 `scripts/data/ioaccelerator-base-abi-24A446.json`，
     找不到就调 `scripts/audit-target-accelerator-base.py` 现场审计 24A446 kernelcache。首轮 GPU 构建
     **用 `--no-accelerator` 跳过它**（只验证 `prepare → component:Adreno740 → kits → 显示 archive/探针 → 内核链接`）；
     要开 accelerator 时在 macOS runner 上跑一次 `audit-target-accelerator-base.py` 把 json 提交回仓库。
2. **`GpuPowerProbe`（已落地）**：已换成 uke 的 2243 行探针（`gpu-power` / `gpu-metal` / `gpu-coherent` /
   `gpu-owned-coherent` / `gpu-zap` / `gpu-wc` / `gpu-walk` / `gpu-selftest` 等），`GpuPowerBoard.h` /
   `GpuPowerBoardTests.c` 换成 cliffs 偏移，新增 `GpuDcvsOpps.h`，`ShengGmuVotes.c` 换成 uke 版
   （`ShengGmuPerfVote` / `sheng_gmu_build_fail`）。探针只在 `XNU_NATIVE_ADRENO=1` 时编进 24A446 显示
   archive（`build-muyu-gop-legacy-27.py`），并由 `LegacyDisplayProbe27.cpp` 通过 weak_import 调用
   `sheng_gpu_power_probe()`；17 线专属引用由构建脚本生成的 weak 定义兜底。muyu 的
   `MuyuGpuPowerProbe.cpp`（`muyu-gpu-power`，17 线）原样保留，不冲突。**还没编译过**。
3. **ADT `gmu-memory` 节点（24A446 已接，17 线另说）**：24A446 的 `board.toml` 是 `schema_version = 2`，ADT 由
   固定版 UniXNU（`2c0b7ad`）的 `scripts/unixnu/devicetree.py` 从 `[adt.*]` 生成，**不走 `make-muyu-adt.py`**
   （后者是 17 线 schema 1 的路径，它的 `--gmu-pool` 只对 17 线有效）。查过固定版 `devicetree.py`：
   - 顶层 `[adt.gmu-memory.bytes]`（uke `board.toml` 的写法）不在它的白名单
     `('defaults', 'options', 'product', 'buttons')` 里，会被**静默丢弃**；
   - `[adt.chosen.*]` 的子节点是开放式的，任何非属性类型的键都会变成 `/chosen/<name>` 子节点。

   所以 GPU 选择器现在追加 `[adt.chosen.gmu-memory.bytes] reg = "000000c8000000000000000200000000"`
   （`board.toml [gpu] gmu_pool_base/gmu_pool_bytes` 的小端 `<QQ>`），生成的 ADT 里有 `/chosen/gmu-memory`。
   注意：当前驱动/探针**不读这个节点**（池地址走 `ShengGmuSource.h` 的 `SHENG_GMU_POOL_BASE/BYTES` 宏，
   探针的冷启动用 `kColdPhys` 硬编码窗口），这个节点只是与 `[gpu]`、UEFI 表保持一致；真正决定池子不被
   DarwinBoot 窗口占用的还是 UEFI `GMU Pool` 预留（见下一条），否则内核 VM 之后可能把 `0xc8000000..`
   分配出去。muyu 的 payload 目前没有用 `owned_memory_outside_ranges`/`owned_memory_outside_reserved`
   （uke 用 `owned_memory_outside_reserved` 显式保 `0xc8000000:0x02000000`），要不要跟进等 UEFI 侧定了再说。
4. **UEFI `GMU Pool`（已重建镜像）**：Mu-Silicium 源码不在本仓库，但在本机
   `D:\muyu-build\uefi-sheng`（`Platforms/Xiaomi/muyuPkg`）。已在
   `Platforms/Xiaomi/muyuPkg/Library/MemoryMapLib/MemoryMapLib.c` 的 `DXE_Heap` 之后加了 uke 同款条目：
   `{"GMU Pool", 0xC8000000, 0x02000000, AddMem, SYS_MEM, SYS_MEM_CAP, Reserv, WRITE_BACK_XN}`（备份
   `MemoryMapLib.c.bak-pre-gmu`，补丁存 `docs/uefi-muyu-gmu-pool.patch`）。
   - 为什么这样就够：muyu payload 没有 `/chosen/darwinboot-memory-excluded`，DarwinBoot 把窗口当成
     **单段 free memory**，任何 `Reserv` 条目都会把 free run 截断，窗口不会把 `0xc8000000..` 分给 XNU。
   - **2026-12-16 更正：3.7 MB 的 `Mu-muyu.img` 是旧 M5 线（UEFI-only）镜像，不是 24A446 线用的 UEFI**。
     用 `fastboot boot` 实测它停在 UniXNU 的 built-in configuration 菜单（`no boot entry found`）；原因是
     本机 `D:\muyu-build\uefi-sheng` 只有裸 Mu-Silicium 树 + GMU Pool 改动，没有 24A446 固件线的那批补丁
     （没有 `UNIXNUSEC` SEC entry-arg 标记、没有 OneCryptoBinDxe/OneCryptoLoaderDxe 模块，`verify-firmware-fd.py`
     对本地 FD 会报缺模块）。24A446 的 104 MB 镜像（`m6f-touch-frame-24A446.img` 等，handoff 包 `02-固件镜像`）
     里的 UEFI 是 `gzip(BootShim 112 B + FV 0x300000) + dtb`，由 `.github/workflows/build-muyu-firmware.yml`
     在 macOS runner 上用固定 Mu-Silicium `30cadfb` 加全部 `patches/uefi/*.patch` 构建（含 SEC entry-arg、
     kernel-tail-probe、OneCrypto 等）。
   - **GMU Pool 已接进 24A446 固件构建线（2026-12-16）**：
     - 新增 `patches/uefi/muyu-gmu-pool.patch`（对 `MemoryMapLib.c.bak-pre-gmu` 应用后与改好的
       `MemoryMapLib.c` 逐字节一致，本地验证过）；
     - `build-muyu-firmware.yml` 在 `Preserve the ABL boot inputs…` 之后、`Configure muyu` 之前新增
       `Reserve the NativeAdreno GMU Pool in MemoryMapLib` 步骤应用该补丁并 grep 断言条目，产物元数据增加
       `gmu_pool_patch_sha256` / `gmu_pool_range=0xc8000000:0x02000000`；push 触发分支补上 `muyu-gpu`
       （paths 已含 `patches/uefi/**` 与 `scripts/verify-firmware-fd.py`），推到该分支即自动重建 FD；
     - `scripts/verify-firmware-fd.py` 新增 `verify_gmu_pool()`：要求 LZMA 展开的 FVMAIN 里同时出现
       `GMU Pool` 字符串和 `<QQ>(0xc8000000, 0x02000000)` 描述符（本地重建 FD 上实测 45/45 命中）；
       `test-verify-firmware-fd.py` 增加 3 个用例（共 18 项通过）。
     - 新增 `scripts/repack-muyu-uefi-boot.py`（配 `test-repack-muyu-uefi-boot.py`，3 项通过）：给定 24A446
       v0 镜像和新的 `SILICIUM_UEFI.fd`，保留基线 BootShim 前缀/DTB/payload，替换 FV 并重算 v0 image ID；
       已用 handoff 的 `m6e-baseline-24A446.img` 实测（自替换后大小仍为 104,767,488 B；换成本机带 GMU Pool
       的 FD 后解压校验 `GMU Pool` 45 次命中、payload 与 DTB 逐字节一致）。
     - **离线二进制修补拿到带 GMU Pool 的 24A446 FD（2026-12-16）**：GitHub 仍不可达（token 401），
       改为在 handoff `m6f-touch-frame-24A446.img` 提取出的 CI 基线 FD（sha256 `744edfd6…`，只缺 GMU Pool）
       上离线打补丁：
       - 外层 SEC TE：`gMemoryDescriptor` 在 `.data` 且表尾到段尾全是零；在 38 条表项后追加本地
         Mu-Silicium 编译出的 72 字节 `GMU Pool` 条目（与本地带 GMU 的 FD 里 38 条公共项逐字节一致），
         `.data` VirtualSize `0x1720→0x1768`，并把 `MemoryPeim` 里内联的 3 处计数改掉：排序 38→39、
         重叠校验 37→38、建 HOB/内存表循环 38→39（TE 偏移 `0x149c/0x14a8/0x1514`）；
       - FVMAIN 内 45 个模块各自内嵌同一张表；选表后是纯零填充的 `fcabe6a7`、`17f55a7f` 两个 PE32
         模块在表尾追加同一 72 字节条目（`GetMemoryMap` 的 38 计数不动，新条目在索引 38 之外，模块
         行为不变），再按 EDK2 `LzmaCompress` 重压 FVMAIN 并重建外层 FVMAIN FFS（新尺寸 + 头校验和，
         剩余空间 0xFF 填满 0x300000）；
       - 产物 `E:\muyu-work\out\SILICIUM_UEFI-gmu-pool.fd`（sha256 `4a12eecc…`）：
         `verify-firmware-fd.py --fv-config firmware/unixnu-diagnostic.toml` 全过
         （`GMU Pool` marker x2 / descriptor x2，6 个必需模块、SEC entry-arg、诊断配置匹配）；
       - 重打包 `E:\muyu-work\out\muyu-gmu-pool-24A446.img`（基线 `m6f-touch-frame-24A446.img`，
         sha256 `61854a12…`，104,763,392 B；比基线少一页是因为 gzip 后 kernel 字段 3,047,419 B 刚好落在
         3,047,424 页边界内；解压 = 112 B BootShim + 修补 FD，payload 逐字节一致）；
       - 上机：设备 `5e6fe25b` 一度在线 fastboot，但执行 `fastboot boot` 时已掉线，**尚未实机验证**。
     - 还差：在 GitHub 上重跑 `build-muyu-firmware.yml` 拿到带 GMU Pool 的 24A446 FD（或直接用该 workflow
       产出的 `SILICIUM_UEFI.fd`），然后
       `python scripts/repack-muyu-uefi-boot.py m6e-baseline-24A446.img SILICIUM_UEFI.fd new.img`，
       再 `fastboot boot new.img` 上机确认内存图里有 `GMU Pool` 预留段。
   - **本机重建方法**（2026-12-15 成功）：
     - 工具链：`CLANG_BIN=D:/Tools/android-ndk-r29/toolchains/llvm/prebuilt/windows-x86_64/bin/`（NDK
       clang 21，补了 `ld.lld.exe`→`lld-link.exe`、MinGW `mingw32-make.exe` + `libintl-8.dll` +
       `libiconv-2.dll`），PATH 前置该目录与 `D:\Tools\MinGW\mingw64\bin`、`D:\Tools\Python312`、
       `D:\Tools\Python312\Scripts`、`D:\Tools\MinGit\cmd`，并设 `GIT_PYTHON_GIT_EXECUTABLE`。
     - 命令：`python Platforms/Xiaomi/muyuPkg/DeviceBuild.py TARGET=DEBUG ENABLE_SECUREBOOT=0
       FD_BASE=0xa7100000 FD_SIZE=0x300000 FD_BLOCKS=0x300 DEVICE_MODEL=0 MAX_CONCURRENT_THREAD_NUMBER=4`。
       不加 `MAX_CONCURRENT_THREAD_NUMBER=4` 时 12 线程并发下 NDK clang 在 `FatPkg\EnhancedFatDxe\Misc.c`
       处 OOM 崩溃（`0xE06D7363`，日志里是 C++ 异常栈，单文件重编 0.3 s 通过）。
     - PostBuild 的 `FlattenPdbs` 插件会批量 `unlink` 50+ 个旧 PDB，被本机沙箱的批量删除拦截（`SystemExit: 1`），
       构建时临时把 `Mu_Basecore/BaseTools/Plugin/FlattenPdbs/FlattenPdbs_plug_in.yaml` 改名即可
       （FV 在此之前已经生成，插件只做符号拷贝，不参与 FV）。
     - 镜像组装**不能**直接用 `build_uefi.py` 的 `create_android_boot_img`：它拿 `Resources/ramdisk`
       当 ramdisk，而该文件是 5 字节占位符 `dummy`。11/27 的旧镜像实际用的是
       `Build/make_ramdisk_dt.py` 产出的 `Build/initrd.fat`（FAT12，含 `EFI/UniXNU/unixnu.toml`）和
       `Build/muyu-initrd.dtb`（`/chosen` 里补了 `linux,initrd-start/end` 与 APFS 卷哈希）。
       新镜像按同样布局重建：`SILICIUM_UEFI.fd-bootshim.gz`（1,237,919 B）+ `muyu-initrd.dtb`
       （981,384 B）= `Build/muyuPkg/muyu-kernel`，`mkbootimg.py --header_version 4 --os_version 14.0.0
       --os_patch_level 2026-02 --ramdisk Build/initrd.fat`；新镜像大小 3,702,784 B，头部除
       kernel/ramdisk size 外与旧镜像逐字节一致，ramdisk 与 `initrd.fat` 相同。
   - 产物：`D:\muyu-build\uefi-sheng\Mu-muyu.img`（副本 `E:\muyu-work\Mu-muyu-gmu-pool.img`），
     sha256 `55F66E23F400B8029418F59D93A0589A9DF7ED983B99A5F8A55D8E83314DB22D`；解压内核得到的
     `SILICIUM_UEFI.fd-bootshim` 含 `GMU Pool`，`FVMAIN.Fv` 有 45 处 `GMU Pool` 引用（已链入）。
     旧镜像保留为 `Mu-muyu.pre-gmu.img`（sha256 `CB5AB436…`）。刷入后应在 UEFI 内存图里看到
     `0xC8000000 + 0x02000000` 的 `Reserv` 段。
5. **boot-args**：uke 用 `gpu-power=9`, `gpu-metal=1`, `gpu-dcvs=1`, `gpu-preempt=2`, `fb-gpu=1`, `gpu-addon=1`。
   muyu 的 `board.toml [payload] kernel_args` 有 ~1000 字节上限，加之前先数字节；`fb-gpu=1` 依赖
   `build-macos27-legacy-display.py` 的 27 线显示后端，而那份脚本现在**硬性要求 `26C5035r`**
   （`if ARCH != 'arm64e' or BUILD != '26C5035r': raise SystemExit`），对 24A446 要另做适配。
6. **Metal addon**：`build-gpu-addon-blob.py` 打包的是 owner 自建的 `NativeAdrenoMetal.bundle`
   （turnip + metal 插件），公共 runner 产不出来，需要在能构建它的机器上产出后随 payload 走
   `gpu-addon=1` + owner trust cache。
7. **CI 构建 + 上机（workflow 已接线，待推送触发）**：`.github/workflows/muyu-macos.yml` 已支持
   `defconfig=muyu-gpu_defconfig` + `steps=kernel`：
   - 新增 `GPU_DEVICE_REF`（当前固定到 `9899ca98aa7ae7786cef83b8aa13c28097bc9ff3`，含探针落地、`/chosen/gmu-memory` 选择器、GMU Pool 补丁/验证/repack 脚本和 49 项检查），
     `Select the pinned device revision` 在 `muyu-gpu_defconfig` 时选它；
   - `Check the inputs` 里先跑 `select-muyu-gpu-board.py --no-accelerator device/board.toml`，再跑
     `select-muyu-logo-board.py device/board.toml`（顺序见 §3.1），并要求 `steps=kernel`、不传 `ipsw_url`、
     有 `MUYU_DATA_SEED_PASSPHRASE`；
   - 新增步骤 `Check the Muyu GPU port inputs`：跑 `device/scripts/check-muyu-gmu-port.py` 和
     `device/scripts/check-gpu-power-host.py --cc clang`；
   - `Report the runner toolchain` 的 logo/GPU 条件显式分组为 `logo || (gpu && kernel)`（原先靠 `||`/`&&`
     同优先级从左到右求值，结果碰巧一致但不可读）；
   - 原 `muyu-logo_defconfig` 专属的步骤（GopFramebuffer 本地模块、显示 ABI 校验、触摸输入校验、
     `--local-module driver:GopFramebuffer=…` 构建、链接后验证、加密导出）全部对 `muyu-gpu_defconfig` 同样生效。
   本机没有 macOS/Xcode，以上**还没有经过一次真实编译**。

   **2026-12-16 触发记录（fork 路径）**：新 token（`bozibz`，device flow 取得，写在 `D:\muyu-build\.gh-token`）
   对 `Echo76945/UniXNU-muyu` 只有 pull 权限，因此把该仓库 fork 到 `bozibz/UniXNU-muyu`，把 `muyu-gpu`
   分支推到 fork（`84d912a`：`DEVICE_REPOSITORY` 与设备 checkout 改为 `bozibz/UniXNU-muyu`），并给 fork
   设了 `MUYU_DATA_SEED_PASSPHRASE`（随机口令在 `E:\muyu-work\tmp\gpu_export_pass.txt`）。
   坑：**fork 里只有运行过的 workflow 才会注册**——只有 `build-muyu-firmware.yml` 有 push 触发，所以只有
   `build-muyu-uefi-fd` 出现在 Actions 里，`muyu-macos.yml` 的 dispatch 一直 404。解决：在 fork 默认分支
   `muyu-ipados27` 上给 `muyu-macos.yml` 推一个注释级改动（`7ddfc8a`），workflow 随即注册（id 456394241）。
   - `build-muyu-uefi-fd`：push 自动触发 run **49779906408**（`muyu-gpu`），产出 `muyu-uefi-fd-<run_id>-1`
     带 GMU Pool 的官方 FD。
   - `Muyu macOS build`：dispatch run **49781091872**（`muyu-gpu_defconfig`、`steps=kernel`、`xcode=26.6`、
     `runner=macos-26-intel`、`ipsw_url=""`）。`build` 作业已通过 `Check the Muyu GPU port inputs`
     （macOS runner 上 `check-muyu-gmu-port.py` 49 项 + `check-gpu-power-host.py --cc clang` 均过），
     产物为加密 artifact `muyu-m5-outputs-encrypted-49781091872-1`，用
     `openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass file:gpu_export_pass.txt` 解密。
   - 首轮失败（run 49781091872，`Build kernel` 步骤，2026-12-16）：`unixnu: Build inputs missing:
     Sm8550Platform/ShengGmu.c / ShengGpuSmmu.c / ShengGmuCommandDb.c`。原因：`Adreno740` 的依赖
     `Sm8550Platform`（catalog：`UniXNU/UniXNU-sm8550-common@a9f45dc`，`path="kits/Sm8550Platform"`）
     在设备仓库里既没有本地 `kits/Sm8550Platform`，也没有 feed 条目，于是 `components.resolve` 走 git
     回退；回退构造的 source 字典**丢了 `path`**，模块根变成 feed 仓库根，而三个源文件在
     `kits/Sm8550Platform/` 下 → preflight 报缺失。修复：设备 `feeds.toml` 增加 `Sm8550Platform`
     的 `[[source]]`（`kind="kit"`、`git=UniXNU/UniXNU-sm8550-common.git`、`commit=a9f45dc…`、
     `path="kits/Sm8550Platform"`），让 sparse feed checkout 直接落在该子目录；本地用
     `E:\muyu-work\tmp\check_gpu_preflight.py` 对 18 个选中组件做了静态 preflight 模拟全部命中。
   - 第二轮失败（run 49782484965，`Build kernel`，2026-12-16）：preflight 通过、`prepare-muyu-gmu.py` 与
     `component-Adreno740`（`build-arm-driver.py Adreno740` 编译 `NativeAdrenoService.cpp` 并归档）都过，
     在 `archive-14-build-native-adreno-kits` 报
     `ImportError: cannot import name 'native_arguments' from 'kernel_target'`。原因：固定版框架的
     `scripts/kernel_target.py`（1394 B）没有 `native_arguments()`，且 `DEPLOYMENT` 丢了 patch 位
     （27.0.1 被折成 27.0.0，和 clang `LC_BUILD_VERSION` 的 minos 不一致）。修复：设备仓库新增
     `scripts/kernel_target.py`（取自 `TongHuaQWQ/UniXNU@macos`，2518 B，带 `native_arguments` 去 bitcode
     标志与 patch 位 `DEPLOYMENT`），树组装时设备 `scripts/` 最后拷贝会覆盖 base 的同名文件。
     另注：`build-adreno740-accelerator.py`（uke 版）还 `import native_prelink`，固定版框架没有该模块；
     本次 `--no-accelerator` 不跑它，以后开 accelerator 时要一并补。
     本地静态核对：`E:\muyu-work\tmp\check_gpu_imports.py`（设备脚本覆盖 base 后的 import 全解析，仅剩
     上述 `native_prelink`）；`build-native-adreno-kits.py` 归档后要求的 8 个符号
     （`ShengGmuColdStart`/`ShengGmuBuildStartup`/`ShengGmuCommandDbInputs`/`AdrenoFirmwarePlanGmu`/
     `ArmSmmu4KAttachStreams`/`ArmSmmu4KBindMmio`/`AdrenoPM4Type7`/`NativeAdrenoGmuContextBringup`）在对应
     源码中均有定义。bootstrap pass 的内核链接失败是预期的（只用于生成 compile records 与头文件，框架继续执行）。
   - 第三轮失败（run 49787633866，`Build kernel`，2026-12-16）：`build-native-adreno-kits`（18 s）、
     `build-muyu-gop-legacy-27`（11 s，含 uke `GpuPowerProbe.cpp`）与 `build-fileset-release-reference --lto`
     全部通过，最后内核链接 9 个未定义符号：
     - `GpuPowerProbe.o` 的 7 个：`native_adreno_accelerator_allocate`/`_instance_size`（staged accelerator，
       `--no-accelerator` 未编）、`native_legacy_last_display_wait`、`native_audio_probe_stats`、
       `native_keyboard_hid_stats`、`native_cpufreq_row`、`sheng_cpufreq_poll`（uke 兄弟探针归档里才有）；
     - `libAdreno740.a` 的 2 个：`iokit_physical_descriptor_close_notify`（框架只在 `macos-27.3-26C5035r`
       profile 序列里带 `gpupool-device-pager-close.patch`）与 `native_pmap_user_mappings`（uke 设备补丁
       `patches/xnu/zzzz…uke-macos27-userland.patch` 里的 pmap 函数；两者都是 `weak_import` 且调用点有空指针
       判断，按驱动注释的"无钩子"路径回退）。
     修复：`scripts/build-muyu-gop-legacy-27.py` 的 `adreno_enabled` weak shim 段补齐这 9 个 weak 定义
     （accelerator 返回 `nullptr`/`0` → `gpu-metal` 报 unsupported；`iokit_physical_descriptor_close_notify`
     返回 `kIOReturnUnsupported` → pool view 不跟踪、页不回收；`native_pmap_user_mappings` 返回 0 →
     不计数）；`check-muyu-gmu-port.py` 的 weak shim 检查同步扩到这些名字。后续要把这两个 XNU 补丁真正
     移植进 24A446 序列（`patches/xnu-27/`），让 pool 页回收与 user-mapping 计数生效。
   - **官方 FD 已产出**（run 49779906408 `build-muyu-uefi-fd` success，2026-12-16）：artifact
     `muyu-uefi-fd-49779906408-1` → `SILICIUM_UEFI.fd`（3,145,728 B，sha256
     `edc68526778475c37793fc49e7474f31dec8b4bc5493b1d74843cc4fb687b321`）、`boot/mu-muyu-uefi-boot.img`；
     报告 `gmu_pool: marker 45 / descriptor 45 / 0xc8000000:0x02000000`，本地 `verify-firmware-fd.py` PASS。
     已解到 `E:\muyu-work\tmp\fd-artifact-49779906408\m4-firmware-run-49779906408-1\`。
   - 第四轮失败（run 49792710751，`Build kernel`，2026-12-16，head `16c4b9f`/`GPU_DEVICE_REF=0e9c62c`）：
     weak shim 生效，只剩 1 个未定义符号：`__GLOBAL__sub_I_NativeAdrenoAccelerator.cpp`（由 `GpuPowerProbe.o`
     的 `publishMetal(unsigned int)` 与它的 arm64e 认证指针 stub
     `l__GLOBAL__sub_I_NativeAdrenoAccelerator.cpp$auth_ptr$ia$18983` 引用）。原因：`GpuPowerProbe.cpp` 对该
     初始化的声明带 `__attribute__((weak))`，但在 arm64e 内核链接里认证指针 stub 仍是普通 undefined，
     弱引用没有生效。修复：`build-muyu-gop-legacy-27.py` 的 weak shim 段用同名 asm label 定义空函数
     `muyu_adreno_accelerator_static_init_stub`（`__asm__("__GLOBAL__sub_I_NativeAdrenoAccelerator.cpp")`，
     `__attribute__((weak))`）；`check-muyu-gmu-port.py` 名单加入该符号。本地 49 项检查与 preflight/import
     核对全过。注意：此 stub 使 `publishMetal` 越过"accelerator 缺失"检查（`native_adreno_accelerator_*`
     也已是非空 weak 定义），实际会走到 `OSKextLoadKextWithIdentifier` 后因 `instance_size()==0` 返回
     `kIOReturnInvalid`；仅 `gpu-metal=1/2` 时才触发。
   - 第五轮失败（run 49801679866，`Build kernel`，2026-12-16，head `c869002`/`GPU_DEVICE_REF=dcb0b32`）：
     未定义符号清零，出现 5 个重复定义（说明链接已进入真正的符号收敛阶段）：
     - `native_gpu_trace_enabled`/`native_gpu_trace_record`/`native_adreno_fences`/`native_adreno_fences_detail`：
       `libAdreno740.a[37](NativeAdrenoPublish.o)`（含 `NativeGpuTrace.inc` 的真实实现）与
       `LegacyDisplayProbe.o`（`package/LegacyDisplayProbe27.cpp` L989-1001 为"无 GPU 的 GOP 配置"准备的
       stub）重复。修复：`LegacyDisplayProbe27.cpp` 把这 4 个 stub 放进 `#ifndef MUYU_NATIVE_ADRENO`，
       `build-muyu-gop-legacy-27.py` 在 `adreno_enabled` 时给 `LegacyDisplayProbe27.cpp` 传
       `-DMUYU_NATIVE_ADRENO=1`。
     - `boot_log_export_put`：`GpuPowerProbe.o`（uke 探针自带的无 BootLog 时的兜底强定义，L114-116）与
       `libShengUfs.a[8](BootLog.o)`（`package/BootLog.c` 的真实导出实现，L193）重复。修复：
       `build-muyu-gop-legacy-27.py` 编译 `GpuPowerProbe.cpp` 时加
       `-Dboot_log_export_put=muyu_gpu_probe_unused_boot_log_export_put`，让真实 `BootLog.o` 的强定义
       供 `NativeAdrenoPublish.o` 的 `weak_import` 解析。
     - `check-muyu-gmu-port.py` 增补第 50 项检查（`#ifndef MUYU_NATIVE_ADRENO`、两个编译宏、`BootLog.c`
       的强定义），本地 `PASS: 50 checks`。
   - 第六轮失败（run 49813505316，`Build kernel`，2026-12-16，head `56b5b2e`/`GPU_DEVICE_REF=5be558f`）：
     内核链接**成功**（`LD mach.development.bcm2837.unstripped.noctf` → `STRIP`/`LIBTOOL` 全过），
     `build-fileset-release-reference --lto` 也过，失败点在 prelink：
     `ValueError: Chained fixup imports are not supported`（`kits/XnuPrelink/kc_image.py:139`，由
     `fileset_match.py:1013` 的 `native_image.fixups()` 抛出）。原因：`GpuPowerProbe.o` 里还有
     **被实际引用但未定义**的弱符号（如 `native_legacy_direct[14]`，以及可能未被归档拉入的驱动成员），
     ld64 在 `-fixup_chains` 下把未解析弱引用写成 chained-fixups **imports 表里的 weak bind**，
     而 XnuPrelink（`kc_image.py`/`fileset_emit.py`）拒绝 imports 非零的镜像（Apple 原 kernelcache 与
     此前的 logo 内核 imports 都是 0）。修复（两处）：
     - `scripts/build-muyu-gop-legacy-27.py` weak shim 段补 `volatile uint32_t native_legacy_direct[14]`
       的 weak 定义；
     - 新增 `scripts/muyu-prelink.py`（设备脚本，树组装时拷进 `tree/scripts/`）并把 `board.toml`
       `[kernel.prelink] tool` 从 `kits/XnuPrelink/emit_prelink.py` 改指向它：先解析 imports 表并拒绝任何
       非弱导入（报符号名）；`kc_image.Image.fixups()` 把 arm64e bind 站点从 rebase 表里摘掉并记录到
       `bind_sites`；`relocate_native()` 之后把这些站点写成 8 字节 0（等价于 dyld 把未找到的弱导入绑定为
       NULL）；随后原样调用 `emit_prelink.main()`。`prelink.log` 会打印导入符号名与清零站点数，便于后续在
       设备侧补齐。本地用合成 Mach-O 覆盖 imports_format 1/2/3、bind/auth_bind、强导入拒绝、普通 rebase
       与 m6e 真实 kernelcache（191,912 个 fixups、imports=0 走原实现）全部通过；`check-muyu-gmu-port.py`
       增补 2 项（共 52 项 PASS）。
   - 本地 git 访问 GitHub 需要 `-c http.version=HTTP/1.1 -c http.sslBackend=openssl`（schannel 会断），
     git 在 `D:\tools\MinGit\cmd\git.exe`（不在 PATH）。
   编过之后再按 uke 的阶段顺序上机：GMU 冷启动 → GX 上电（muyu 17 线卡在这里）→ SMMU/CP/ring → 已知图像 → Metal。
   另：离线修补的 GMU Pool 镜像（`E:\muyu-work\out\muyu-gmu-pool-24A446.img`）已实测**能正常启动到锁屏**。

   - 第七轮失败（run 50028268563，`Build kernel`，2026-12-17，head `2a1dd7e`/`GPU_DEVICE_REF=4cfde04`）：
     链接仍成功，wrapper 被调用（`muyu-prelink: 6 chained import(s)`），但导入名全是乱码，随后
     `ValueError: Chained bind to non-weak import '<乱码>'`（`scripts/muyu-prelink.py` 的 `fixups()`）。
     原因：`parse_imports()` 把 `dyld_chained_import` 的位域写错了——32 位格式（1/2）应为
     `lib_ordinal:8`（bits 0-7）、`weak_import:1`（**bit 8**）、`name_offset:23`（**`raw >> 9`**），
     之前误按 `weak = bit 23`、`name_offset = raw & 0x7fffff` 解析，导致名称偏移错位、弱位误判。
     修复：改正 format 1/2 的位域（format 3 的 `weak=bit16/name=raw>>32` 原本正确）；`fixups()` 打印
     7 字段 header 便于诊断；新增 `split_references()` 包装，跳过落在 bind 站点上的 kind 2/13
     split-segment 指针记录（避免 `relocate_native()` 的 "pointer disagrees with fixup" 误报）。
     本地合成 Mach-O（format 1/2/3、非零 name_offset、weak/auth bind、强导入拒绝、普通 rebase）
     与 m6e 真实 `kernel.macho`（191,912 fixups、imports=0）全过，`check-muyu-gmu-port.py`
     52 项 PASS。

   - 第八轮失败（run 50036425383，`Build kernel`，2026-12-17，head `1fd0a49`/`GPU_DEVICE_REF=c357888`）：
     位域修正生效，日志为纯文本：header `(0, 32, 1432, 1456, 6, 1, 0)`，6 个导入名解析正确，但全部
     `weak_import=0`（`[strong]`）：`_native_pmap_user_mappings`、`_iokit_physical_descriptor_close_notify`、
     `__GLOBAL__sub_I_NativeAdrenoAccelerator.cpp`、`_native_adreno_accelerator_allocate`、
     `_native_adreno_accelerator_instance_size`、`_sheng_cpufreq_poll`——恰好是 weak shim 里以
     `__attribute__((weak))` **定义**的 6 个符号。根因：ld64 对"引用同镜像内弱定义"不静态解析，而是写成
     weak-lookup bind（lib_ordinal 0xFD，weak_import=0），运行时再查找弱定义；prelink 没有运行时查找，
     必须静态绑到镜像内定义地址。修复（`scripts/muyu-prelink.py`）：`parse_imports()` 同时返回
     lib_ordinal；`defined_symbols()` 从 LC_SYMTAB 的 N_SECT 符号建 name→VA 表；`fixups()` 把指向镜像内
     定义的 bind 站点转成普通/带 PAC 元数据（auth、key、diversity、addrDiv 取自 bind 字）的指针条目，
     只有**未定义**的 weak import（weak_import=1）才记入 `bind_sites` 清零，真正非弱导入仍报错；
     合成测试新增弱定义解析与 auth 元数据用例、m6e 回归通过、52 项检查 PASS。

   - 首次上机（2026-12-17 20:46，镜像 run 50042830099 / `gpu-observe-50042830099\m6f-gpu-observe-24A446.img`，
     sha `98a6efd0…`，`gpu-power=9`）：成功到桌面/锁屏；GPU 日志（照片存
     `E:\muyu-work\out\gpu-bringup-20261217\`）：
     - `B s7 st0 k0/0 i5511 p5w13r1e1 r4w2v1`：GMU SMMU 上下文 Ready；
     - `C s7 f0 l2 u2/1 p00000005 o1 h505 g303`：GMU 时钟树 bring-up 成功；
     - `GPU m9 io=0 pw11 G1/0/0/0`、`D v1 m0c0330db p0 s0 x0 G1/0/0/0`：GMU 复位/idle、AOP command DB
       解析与 HFI 启动表构建成功；
     - 最后 `S nolink`：CI 无 `.cache/firmware/muyu-gpu`，三个固件槽只有哨兵、`_size=0`。
   - 本地固件注入：`scripts/build-native-adreno-kits.py` 在无固件时发射 `__DATA_CONST,__const` 槽
     （`MUYUFW_GMU_SLOT0 @0xe9e000`、`MUYUFW_SQE_SLOT0 @0xeb2000`、`MUYUFW_ZAP_SLOT0 @0xec3000`；
     布局 17B 哨兵+零填充到 bytes+1，`_size` quad 在 `align8(start+bytes+1)`）。本地副本
     `E:\muyu-work\tmp\prepare-muyu-gpu-observe.py` 加 `--inject-firmware ROLE=PATH`：在 CI 验证后、封签前
     写入 `gen71100_gmu.bin`（80680 B sha `435c7bac…`）与 `gen71100_sqe.fw`（66036 B sha `b6df660d…`）
     并写 `_size`；ZAP 本地缺（12088 B sha `463ba9b7…`），`zapAndSecure` 以 `z=-1` 快速跳过。
   - 第二次上机（2026-12-17 21:03，`gpu-observe-50042830099-fw\m6f-gpu-observe-fw-24A446.img`，
     sha `56856859…`）：**GMU 冷启动 → GX → GPU SMMU/SQE/ring/CP 全链成功**：
     - `GPU m7 G1/0/0/0>G0/1/0/1`、`P0 g0 k0 e0 t0 n0 … s0 h0 r0`、`S0 ph7 h1 f100 H1 r11 a0 c1 v0 p25`：
       固件加载/哈希/CM3/HFI 握手成功；
     - `X v0/0 o3 x3>0 c0022280 R00000001 H0`：GX 上电；
     - `Q step 1..7` → `Q s7 st0 k0/0 p5e1 r4v1 n1`：GPU 自身 SMMU 上下文/缓冲区成功；
     - `C6 sent …` → `C10ok R1 I100000 F0 r1c/1c m1c/2 s400`：CP_ME_INIT 与 CP_MEM_WRITE 被 GPU
       执行并回写 scratch（`0x5e9a740`）；
     - 之后心跳 `H0/H2/…/H12 R1 I0 F0 r3c/3c f7 g1 s400 G0 q5 u0` 稳定，系统正常到锁屏
       （`desktop-2.jpg`），`R/W` 探针读写测试与 `P published (console skipped)` 正常。
     剩余：ZAP 固件（退出 secure mode）与 accelerator/Metal 发布路径（`gpu-metal=1/2`，需去掉
     `--no-accelerator`、补 `native_prelink`、生成 24A446 `ioaccelerator-base-abi`）。

### 3.9 锁屏 “Enter Passcode” 消失：把自研 AppleKeyStore 链入 24A446 内核（2026-12-17）

上机到锁屏后，屏幕停在 “Enter Passcode / iPad requires your passcode after restarting”，密码键盘
无人能输入。根因不是 Data seed，而是 **24A446 的 muyu-gpu 内核根本没有链入自研 AppleKeyStore**：

- 第 9 轮产物 `kernel.macho` 中 `sheng-aks` / `AppleKeyStoreState` / `NativeKeyStoreEvents` /
  `native_keyevents` / `native_keystore` / `native_aks` 全部 0 次；`AppleKeyStore` 38 次全是原生 kext
  字符串。`board.toml` 的 `sheng-aks=1`、`sheng-aks-sls=0` 因此空转。
- libaks 拿不到 `AppleKeyStore` 服务，判定设备有密码，PreBoard/SpringBoard 要求输入密码。
- 17 线能到桌面是因为 `LegacyDisplayProbe.cpp` 的 late probe 调用了 `native_keystore_probe()`，且
  `build-native-legacy-display.py` 把 `KeyStoreProbe.cpp` 与 `AppleKeyStoreState` 组件编进 display archive，
  boot args 带 `offline-key-events=1`；27 线的 `LegacyDisplayProbe27.cpp` 与
  `build-muyu-gop-legacy-27.py` 三样都没有。

修复（本轮）：

- `package/KeyStoreProbe.cpp`：补 `native_aks_device_id()`，从 ADT `/chosen/unique-chip-id`（8 字节）
  取稳定的软件包装身份，跨重启不变以保住 keychain（软件身份，不是硬件数据保护）。
- `package/LegacyDisplayProbe27.cpp`：`native_legacy_display_late_probe()` 开头调用
  `native_keystore_probe()`（`native_keyevents_probe()` 在 `offline-key-events=1` 时注册 `AppleKeyStore`
  IOService，按 `sheng-aks=1` 对 libaks 如实回答“无 keybag、无密码、未锁定”）。
- `scripts/build-muyu-gop-legacy-27.py`：把 `kits/muyu/KeyStoreProbe.cpp` 与
  `component:AppleKeyStoreState` 产出的 `build/native-keystore-events/AppleKeyStoreState.o`
  （objcopy 去 `__DATA,__mod_init_func`、globalize `__GLOBAL__sub_I_NativeKeyStoreEvents.cpp`）
  编进 `libNativeLegacyDisplay.late.a`；`component:AppleKeyStoreState` 在 archives 顺序上先于
  display archive。
- 组镜像时追加 boot arg `offline-key-events=1`（`prepare-muyu-gpu-observe.py --extra-arg`，现有
  payload 的 `unixnu.toml` 两个入口都没有它；`sheng-aks=1` / `sheng-aks-sls=0` 已在）。这不是禁用
  bootargs，只是打开 keystore 服务的开关。

## 4. 风险

- **OS ABI 不同**：uke 现在是 macOS 27.3（26C5035r），muyu 是 iPadOS 27.0.1（24A446）。内核侧驱动
  （GMU/CP/SMMU/ring）与系统版本关系不大，但 `AGXAccelerator` / `IOMobileFramebuffer` 的 prelink 绑定
  是按 kernelcache 的原始地址对的，24A446 要重新审计（见 §3.1）。
- **muyu 17 线的老结论**：GX rail 在 17 线上卡在 `gpu_cc_gx_gdsc` 的 `CFG_GDSCR` bit16 不置位
  （`porting.toml` id=gpu）。uke 的 cliffs 序列（`GpuPowerBoard.h` 的 `0x9034`、RPMh ARC voter）
  是否能在 muyu 上过去，**没有验证过**；这是移植后第一个要上机回答的问题。
- **热**：muyu 没有 thermal zone、没有 DVFS、`wdt=-1`。GPU 起来后功耗显著上升，测试必须有人看着、间歇进行。
- **GMU 池地址**：`0xc8000000 + 32 MiB` 目前是沿用 uke 的假设，要和 muyu 的 `reserved-memory`（UEFI/ABL
  的实际占用）核对后才能写进 ADT/UEFI。
