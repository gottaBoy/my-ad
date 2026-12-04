# E 下一步：真实 UE 编译验证

2026-12-05，Asia/Tokyo；本机 DGX Spark。本文只交付计划，没有准备/复制输入、应用源码补丁、启动 Docker、执行预处理器/编译器/UBT/UHT 或运行产物。

下一实现只扩展现有三个 baseline 脚本，增加固定 `ue-gbh-compile-only-20261205` profile：在**全新独立输入**中组合 G/B/H、放入六份 canonical 头、统一目标宏，执行 CarlaUnreal Game / LinuxArm64 / arm64 / Development 的**全目标 `-NoLink` 编译**。它验证真实类型、模板、完整 translation unit 和目标内配置一致性；不验证最终线程库链接、运行时锁序或 GPU。默认关闭编译不能充当此处理组成功，runtime 与产品 `profile_enabled` 始终 false。

## 已冻结的起点

实际主目录是 `/home/my/workspace/autodrive/my-ad`，不是派发文本拼接出的 `my-ad42b4291`。源码输入固定为这里的 `third_party/{carla,unreal-engine}` 和 `artifacts/carla/cmake-ue-arm64`；头文件与提案来自 Git 对象，不能读活动作者工作树。

- 主线依赖提交固定为 `866f4c431ff3af6ef715850aa0c086093d5fed98`，含 H 合入 `1cf41a591d21987319c7f85fd2370905fb6a0bb1`；作者 H 为 `64a28936b34e4d6f1f46d3b55c071f956357dfe1`，flags 修正为 `268c8b099868b9a3888977c54a36bdbb1bc0c818`。H 两路审查无具体阻塞；flags 修正只改 guard 负测及报告，没有移除任何启用 `#error`。
- ORIGINAL UE HEAD 为报告所记 `5502950e1644fc3863fbd7274150d36c7ff3523c`；必须保留 dirty `Private/VulkanPipeline.cpp` 的 139283 B / `63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`，不能以 Git pristine 文件代替。真正执行前重新匹配固定所选源身份，漂移即停止。
- 旧 R 为 `artifacts/carla-isolated-baseline/baseline-20261203T181701Z-9444b350a2e545d7aa687d8c18fd624a`；旧 A 为其 `output/carla-isolated-20261204T011409Z-0c0a5b31772c484e905c6afc7b4a0138`。build003 已合法修改 R/snapshot，禁止再做 pristine 校验、重封、修复、复制为本次基线或重建。其 stage 196052224 B / `fffbd77ad2d71bb1cd0f9d992435ee8791b227b7c8a4a323018a380e8ca2ac2b` 只作历史报告引用，来源仍 PARTIAL/cache 未证明。

以下均为上述主线提交的 `scripts/carla/` Git blob，本轮实际读取并计算 SHA256：

| 输入相对路径 | B | SHA256 |
| --- | ---: | --- |
| `carla_parent_admission.h` | 15761 | `6cb15d6aaa0066abf51d787f547de0c1119f558fcbcccba8ff0b6f647b1f40a5` |
| `carla_owner_admission.h` | 19128 | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |
| `carla_compute_worker.h` | 19284 | `e3f95ac8f2bb29206548935af32382171ed0835009104233be2ff4c324e5a619` |
| `carla_vulkan_compute_adapter.h` | 5541 | `24380f1ffec5f7dbe0227ed06ea5f5f75ecd6c15e3b2324b0616587b961e0354` |
| `carla_ue_compute_context.h` | 6210 | `296f67af924f03f1da275fa21482b0ae47d4a2c921f052bb03ba8944c18cd90b` |
| `carla_vulkan_debug_callback_state.h` | 4020 | `072dc17f9a7d72d3206b6ddbea11fd75d4541367959cd77d92633ce55f5104dc` |
| `patches/ue-rhi-parent-admission-default-off.patch` | 9388 | `9948d02b6cb9a077604807145bc2f1e761758d2de0f718b6b55010530cd09c96` |
| `patches/ue-vulkan-debug-callback-state.patch` | 7058 | `b0363e10c067414eb6bccfd64b204434ff20b4e9ec97e1bdb77c4cc14e425d8d` |
| `patches/ue-vulkan-owner-admission-default-off.patch` | 10083 | `0e39bfba999d09dad7bd10285fc85ef76c3eded23d0d83615e7f8d70e573c53f` |

H 报告 `git show 866f4c4:docs/carla-ue-compute-wiring-20261205.md` 已记录默认 `git apply --check`/`apply` 的 G/B/H 与 H/B/G 十文件结果相同。下一实现仍先在小型临时选定文件 fixture 验证这两序列；不修改三份提案，不使用空白豁免。选定实际源为 RHI 的 `Public/DynamicRHI.h`、`Private/{DynamicRHI.cpp,PipelineStateCache.cpp}`，VulkanRHI 的 `Public/VulkanDynamicRHI.h`、`Private/{VulkanDevice.h,VulkanPipeline.h,VulkanDevice.cpp,VulkanPipeline.cpp,VulkanRHI.cpp,VulkanDebug.cpp}`。

## 固定 treatment 的确切差异

原提案仍 UNAPPLIED、default-off、启用时无条件报错。只在新独立输入中，先按 G → B → H 组合，再把下面四条**完整单行**分别替换一次；不是从原补丁删除 guard：

```text
#error CARLA parent admission cannot be enabled: producer coverage, partial init, owner cleanup, actual worker join, callback and build gates remain unproved
#error CARLA callback state cannot be enabled: callback sinks, build/include and owner prerequisites are unproven
#error CARLA owner adapter cannot be enabled: producer/RHI lifetime, callbacks, failure policy and build profile are unproven
#error CARLA compute service cannot be enabled: includes, macros, callbacks, build and runtime gates unaccepted
```

每条替换为以下 UTF-8/ASCII、LF 字节，`<原完整单行>` 包括其尾部 LF：

```text
#if !defined(CARLA_UE_COMPILE_ONLY_20261205) || CARLA_UE_COMPILE_ONLY_20261205 != 1
<原完整单行>
#endif
```

| guard / 目标文件 | 替换后 B | 替换片段 SHA256 |
| --- | ---: | --- |
| G / `RHI/Public/DynamicRHI.h` | 249 | `1fdb0fd8e92a5b29eb68d8b432719831d9f45e28d03c9842da87ef54e11076a6` |
| B / `VulkanRHI/Private/VulkanDebug.cpp` | 205 | `0762d5bfb6ef49ca32b246233d21f206a93240fa1172a726032b9ddd20516670` |
| owner / `VulkanRHI/Public/VulkanDynamicRHI.h` | 217 | `03d0c60a7e74f674148dfe00320e216ddf0abafa9b7c2469775be666b4c2b742` |
| service / 同上 | 203 | `1c54da855585de539cf467e148b8b43c0b10f34d00caa0f689ba0a5166836821` |

保留 service 的 `!CARLA_VULKAN_OWNER_ADAPTER || UE_BUILD_SHIPPING` 报错；不增添 runtime bypass、环境开关、自动回退或 profile 自动选择。以上仅是待评审的编译处理，不表示先决运行条件已被满足。

六个头保持原字节，目标路径固定为新 `snapshot/unreal-engine/Engine/Source/<同名头>`。本地 `UEBuildTarget.cs:5314` 已把 `Engine/Source` 加入全局 include；因此无需修改 VulkanRHI.Build.cs，也不把活动仓库路径塞入 `-I`。公开 DynamicRHI 的 inline 与 VulkanDynamicRHI 的类布局必须在所有目标 TU/PCH 中看到同样定义。

新 `snapshot/carla/Unreal/CarlaUnreal/Source/CarlaUnreal.Target.cs`，在唯一 `ExtraModuleNames.Add("CarlaUnreal");` 行之前插入如下 352 B；SHA256 为 `8c2d1580ca11452e5b93bf5c1798d6b205cd9d7b27e5c6dcf79bece2c32a2b7b`：

```csharp
        BuildEnvironment = TargetBuildEnvironment.Unique;
        GlobalDefinitions.AddRange(new string[] {
            "CARLA_UE_COMPILE_ONLY_20261205=1",
            "CARLA_RHI_PARENT_ADMISSION=1",
            "CARLA_VULKAN_DEBUG_CALLBACK_STATE=1",
            "CARLA_VULKAN_OWNER_ADAPTER=1",
            "CARLA_VULKAN_COMPUTE_SERVICE=1"
        });
```

本轮只 hash 这些字节规范，没有生成 treatment 源码。下一实现必须把原始十文件、G/B/H 应用后文件、四 guard 修改后文件、Target.cs 前后、六头及固定遗漏表的 bytes/SHA256、Git commit/blob ID 写成一个小型固定清单 `config/carla/ue-compile-only-20261205.json`，随实现提交供独立评审；目前**没有最终整文件 treatment hash**，不得凭本计划直接执行。清单只允许上述 11 个既有源/规则路径和六个新头；任何额外内容差异都需成为可审查的新固定版本。

## 接入现有准备流程

当前 wrapper **不能接受 overlay**。`prepare_baseline():748-777` 封存复制结果；`_validate_prepared_snapshot():925-980` 要求副本文件与 original 完全相等，`:992-1024` 拒绝额外文件。runner 的 `prepared_inventory():794` 又把 before 清单绑定该 manifest。事后修改/重签它们会伪造 original 来源。

最小改动顺序如下，全部在既有脚本与对应 fixture 中实现，不另建调度器：

1. `prepare_isolated_baseline.py` 增加唯一显式 profile 枚举，默认流程/schema 1 保留；新 profile 用严格 schema 2。在 `selected-scan` **之前**固定本次遗漏 `ue:Engine/Intermediate/Build/LinuxArm64`、`carla:Unreal/CarlaUnreal/Intermediate/Build/LinuxArm64`，不拷贝旧目标 C++ 对象/PCH/action cache；仍保留 UBT DLL/工具和固定外部库。遗漏及 header/patch/规则输入须先计入大小/数量/空间预算，再复制/hash，不能封存后清理旧输出。
2. 从固定 ORIGINAL 三根新建全新 `baseline-<UTC>-<uuid>`，沿用 no-follow、独立 inode、祖先身份、有限扫描和复制预算。先保留 original `source-identity/*` 与原始复制 manifest、完成其真实校验，再进入固定 overlay 阶段；此 manifest 不改写成处理后字节。只在新目录应用固定三 patch、四 guard 变换、Target 插入和六头，不执行补丁内或源文件中的脚本。
3. 另封存 `compile-input-manifest.jsonl` 和小型 overlay receipt，逐项记录 original/base digest → proposal digest → treatment digest；新头来源是固定 Git blob，不能写成 original 文件。有效文件集合必须等于 base 减固定遗漏加固定新头。准备的 schema 2 验证函数核对 original 的旧字段，另按固定变换验证 effective 输入；非 overlay 路径继续原字节相等，禁止通用“忽略不一致”。
4. `run_isolated_baseline.py:{validate_receipt,seal_preparation,prepared_inventory,execute}` 只为该枚举接收/封存新字段，把 before inventory 绑定 **effective manifest**；三原始根/cache 仍保持原路径/来源。新头/十源/Target 须加入 task 的固定取证路径，不能仅依赖目前只枚举 intermediate/plugins 的 `EVIDENCE_DIRS`。外部 cache 五库、四 `.def`/选定 include、相对插件链接和 11 个精确 image-tool 链接维持既有规则。构建后仍调用 `validate_original_sources`，核对旧源身份和全部封存摘要；不要求已编译新 snapshot 还等于构建前。

## 编译范围、命令与证据

选择全目标，原因是 G 改 public inline、H/owner 改 public RHI 布局，仅给 VulkanRHI 的单模块 `Definitions` 会产生 ODR/ABI 不一致。本次不猜 `-Module`/`-SingleFile`/action-export CLI。保留 unity/PCH，由统一全局定义在新输入中生成；不得复用旧 `Engine.Cpp20` PCH 或宏为 0 的目标对象。

本地读取确认：`CarlaUnreal.Target.cs:21-25` 是插入锚点；`TargetRules.cs:2563-2567` 为 target-wide `GlobalDefinitions`，`:2614-2646` 支持 Unique，`:2350` 明确声明 `-NoLink`。`UEBuildTarget.cs:5222` 将全局定义传入编译环境，`:2461-2472`/`:2609-2615` 随后建立 PCH，`:2789` 禁止 NoLink 的最终 metadata，`:3819` 禁止其 post-build steps。规则输入本轮为：

| 本地文件 | B / SHA256 |
| --- | --- |
| Carla `Unreal/CarlaUnreal/Source/CarlaUnreal.Target.cs` | 962 / `e6850e8bd5f2ace488e92c115862c17e07a47ffba6c52d6c6f0c7546d1d96486` |
| UE `Engine/Source/Programs/UnrealBuildTool/Configuration/TargetRules.cs` | 133741 / `0165bdf58d1b7e17110ca8a141641c554cbf036120eb1e2962aaa1e5442777f2` |
| 同目录 `UEBuildTarget.cs` | 245762 / `e79283ceb59a467c1f9b8e9041b97010f77772f660af469b38f443bb2a12aa6c` |

`isolated_build_task.py:198 fixed_command(profile)` 对该固定 profile 沿用现有 argv，唯一追加 `-NoLink`：`/usr/share/dotnet/dotnet /workspace/unreal-engine/Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.dll CarlaUnreal LinuxArm64 Development -architecture=arm64 -project=/workspace/carla/Unreal/CarlaUnreal/CarlaUnreal.uproject -game -NoDumpSyms -MaxParallelActions=2 -NoUBA -NoUBALocal -NoXGE -NoFASTBuild -NoSNDBS -Verbose -Log=/output/ubt.log -NoLink`；cwd 仍 `/workspace/unreal-engine/Engine/Source`。UHT/UBT 和编译工具可以执行；`Build.sh`、生成目标、shader/device probe 均不进入命令。

task 的 `execute_task():591`、`classify():548` 与 host `validate_task_result():816` 增加仅此枚举的 `COMPILE_ONLY_PASS_PARTIAL` 分支：真实 UBT/container exit 0，加以下六个 TU 的证据，才可 task exit 0；不要求/复制 binary/target receipt，不借旧文件算成功，也不进入 `copy_stage()`。`source_to_binary=UNKNOWN`、`full_action_binding=false` 和 bridge/runtime 字段保留。

- 必须覆盖 `DynamicRHI.cpp`、`PipelineStateCache.cpp`、`VulkanRHI.cpp`、`VulkanDevice.cpp`、`VulkanPipeline.cpp`、`VulkanDebug.cpp`；header 改动由依赖/PCH 闭包验证。保存本次生成的实际 rsp、Definitions、unity 成员列表、PCH 构建 rsp/身份、工具 hash、命令/cwd/退出及对象身份。检查所有目标 compile/PCH rsp 的五宏无冲突，而非只抽 Vulkan 一个 rsp；目标未包含的插件/producer 不算覆盖。
- 现有 `log_actions():408` 仅数标签，before/after 相同 hash 也不能证明动作执行。最小补证是在同一 task、相同预算内对上述六源对应的本次实际 rsp 做**固定编译重放**（unity 去重，最多六次），明确记录这些是重放动作，不追认 UBT 全动作图。用固定 clang/GNU rsp 解析规则保留 include/define/ABI/PCH 参数，仅将 object/dependency 输出改到 `/output/selected/`，保留真实 `-c`；再以同输入生成 `-E -dM` 宏表和 `-H` include 记录，去除 `-c`/原输出与 dependency-output 选项。所有派生命令/响应前后 hash 均入证据，未知 rsp 结构失败，CLI 不接收任意命令或 source 路径。
- 必须证明六 canonical 头来自新 `Engine/Source`，V 的 `<vulkan/vulkan_core.h>` 来自同 snapshot 的 `Engine/Source/ThirdParty/Vulkan/Include`，与 [V 声明清单](carla-vulkan-compute-adapter-20261205.md) 的 11 头一致，core 为 1007428 B / `24b258dbfc5f177206fbffcf35f3a87cf756ee6f883167b92ecaeab16a5aa005`。在实际 include 顺序验证 `VK_NO_PROTOTYPES`、global Vk 类型与 `VulkanRHI::` dispatch 的兼容；不能用系统 Vulkan、fake 类型、手工 namespace 或提前强制 include V 来掩盖冲突。
- 记录实际 C++ standard、`__cpp_exceptions`/`__EXCEPTIONS`、`__GXX_RTTI`/编译 flags、libc++ include/ABI 和 PCH 上下文；不把 GCC/C++17 host fixture 当作 UE clang/Engine.Cpp20 证明。W 在无异常条件下真实 `std::thread` 启动失败可能 terminate；本次只验证代码可编译。NoLink 不解析最终 `std::thread`/pthread/libc++abi 未定义符号，必须明确 `thread_start_linkage=UNPROVEN`，后续如需链接验证须另定 compile/link 固定版本，不能声称这里已通过。

拟新增 CLI 仅为 `prepare_isolated_baseline.py --profile ue-gbh-compile-only-20261205 [--execute]` 和 `run_isolated_baseline.py --profile ue-gbh-compile-only-20261205 --preparation-dir <本次明确新目录> [--execute]`；无 execute 只计划。本文不是这些当前尚不存在选项的执行指令，也不新增 Makefile 或任意 path/command/executor 开关。

## 资源、验收和停止

镜像沿用缓存 ARM64 `sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064`，runc、1000:1000、只读 rootfs、drop ALL、NNP、无 GPU/设备/网络，固定三个独立 snapshot 与 task/output 挂载。CPU/jobs 2，memory/memory-swap 均 32 GiB，pids 512，core 0，总 wall 4h。该 profile 必须在 `process_fsize`、`planned_command`、create/inspect/result 校验及 host monitor 条件中明确继承 dotnet 2 TiB（2199023255552 B），不能漏掉目前仅 `profile == DOTNET_FSIZE_PROFILE` 的分支。

维持 evidence/hash/stage 每文件 8 GiB、累计 hash 600 GiB、inventory 256 MiB、JSON 4 MiB、每路日志 128 MiB，派生预处理证据也有固定输出/累计上限并计入 4h/64 GiB 增长。子进程生成文件的硬 fsize 是 2 TiB，8 GiB 只是取证验收上限。host 1s 采样、最大间隔 5s、末 64 样本，reserve 256 GiB / growth 64 GiB 是监测停止阈值，不是硬磁盘配额。`UE_SDKS_ROOT` 完全省略，不能传空值。

本轮只读观察于 `2026-12-05T02:53:04+08:00`（Tokyo 03:53:04）：同一 `/dev/nvme0n1p2` available 1010840920064 B；RAM total 128494993408 B、available 94703493120 B，swap available 3601047552 B。未跑 du/整树扫描或 Docker。它只表示当时余量，不能代替新选集复制成本加 320 GiB 的执行前检查；全目标重新生成 PCH/对象比 build003 增量重编更重，4h/64 GiB 内完成尚无证据，超限应留下 INCOMPLETE，不增加预算或降格为默认关闭证明。

下一实现的集中 fixture：旧两个 profile 行为不变；未知 profile/额外 overlay 路径、缺头或错误 commit/hash、重复/丢失 guard、目标宏冲突、混用旧 PCH、before/effective 清单不等、伪造 original 来源均拒绝；两种默认 patch 顺序同字节；去掉 marker 仍被原 guard 拒绝；NoLink 无 binary 也可在证据齐全时通过，旧 binary、NO_ACTION、只有日志标签或只有 macro=0 均不能通过；host 复核 selected 输出、真实失败/OOM/timeout/monitor 与原始源保全。

编译成功只提升本次固定处理输入的 compiler/include/macro 证据。G 的全 producer/pre-gate 对象寿命、getter/returned-ref 尾部、部分初始化/替换、callback/log/allocator 传递等待图、异常与错误 handle 清理、线程真实启动失败策略，仍是运行前门槛；不需要伪称它们已解决才能做编译，也不会因编译成功取得执行权限。真正剩余的编译选择是实际 namespace/PCH/UE STL 是否兼容；若不兼容，只提交具体诊断和窄修订，不换库、安装或重试运行。

本轮读取范围：24 份工程小文本，完整文件大小合计 860646 B，最大 245762 B；重复片段与 Git blob hash 读取保守小于 8 MiB（另读 Orca 两份技能说明）。仅三个本地规则文件直接读取 ORIGINAL，十份引擎改动源与 Vulkan 声明沿用报告/patch，没有重读；没有读取大 artifact、inventory、PCH、对象、binary 或驱动。文档检验只用 `git diff --check` 与本地链接存在性检查，不运行测试。
