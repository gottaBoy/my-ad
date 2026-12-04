# build003：新产物的 VulkanRHI 编译上下文

2026-12-04，本机只读核对。已将本轮目标、VulkanRHI unity/response、链接路径与新产物关联到同一次保存记录；没有完成全部输入及有效宏证明。
状态保持 `BUILD_OUTPUT_PARTIAL`、`source_to_binary=PARTIAL`、`full_action_binding=false`、`cache_provenance=CACHED_UNPROVED`。
`bridge=NOT_IMPLEMENTED`；`profile_enabled`、`engine_runtime_tested`、`gpu_runtime_tested`、`carla_runtime_accepted`、`fault_reproduced` 全为 false。

## 路径和文件用途

下文路径均相对于 `/home/my/workspace/autodrive/my-ad/`，缩写只用于本文：

- `R` = `artifacts/carla-isolated-baseline/baseline-20261203T181701Z-9444b350a2e545d7aa687d8c18fd624a`
- `A` = `R/output/carla-isolated-20261204T011409Z-0c0a5b31772c484e905c6afc7b4a0138`
- `D` = `R/snapshot/carla/Unreal/CarlaUnreal/Intermediate/Build/LinuxArm64/arm64/CarlaUnreal/Development`
- `U` = `R/snapshot/unreal-engine/Engine/Source/Runtime`；`V` = `U/VulkanRHI`

| 文件 | 用途及边界 |
| --- | --- |
| `A/runner-result.json`、`A/output/stage/CarlaUnreal.target` | 实际执行/保全/产物摘要与目标回执；回执自身没有 executable digest |
| `A/output/ubt.stdout`、`ubt.log`、`ubt.json` | 实际 UBT 日志；最后一个是逐行 JSON，不是完整进程执行图 |
| `A/output/artifacts-{before,after}.jsonl` | 各 41811 项选定文件的构建前后身份，包含对象/PCH/产物摘要 |
| `D/VulkanRHI/Module.*.cpp`、`.o.rsp`、`.d` | unity 成员、编译参数和依赖路径；`.d` 不记录依赖内容摘要 |
| `D/Engine/SharedDefinitions.*`、`SharedPCH.*` | 生成宏、PCH 包装头及其生成参数；不等于完整预处理结果 |
| `D/CarlaUnreal.rsp`、`Link-CarlaUnreal.link.sh` | 链接输入与输出/后处理路径；本文只当文本读取，绝不执行 |

## 新目标与 Pipeline / Debug 归属

结构化回执声明 `CarlaUnreal / Game / LinuxArm64 / arm64 / Development`，UE 5.5.4；Executable 产品路径为 `$(ProjectDir)/Binaries/LinuxArm64/CarlaUnreal`。
runner 中实际固定 UBT argv 与此相符，cwd 为 `/workspace/unreal-engine/Engine/Source`；日志记录 clang 18.1.8。
新 stage binary 为 **196052224 B**、SHA256 `fffbd77ad2d71bb1cd0f9d992435ee8791b227b7c8a4a323018a380e8ca2ac2b`；新回执为 **75607 B**、`7c1e8dd096a729093161a732017fdb3b9f9ad1e7b5e09d43602d75ec9560a831`。
binary/stage 的匹配及静态架构沿用本轮已完成的独立核验，本文未重新读取大 binary；旧 `c9defcb3...d99a3e8` 是另一份字节，不追认其来源。

`Module.VulkanRHI.1.cpp:8` 包含 `VulkanDebug.cpp`；`.3.cpp:3` 包含 `VulkanPipeline.cpp`。
`.3.cpp.old` 与 before 清单一致：513 B、`56a2ca40dffab13739e77cc84f989f5ea64f80160ad5581fc8a71f56839c22f7`；本轮 569 B 版本唯一新增一行 Pipeline include。
`ubt.log:2975` 记录该更新；`:4173-4178` / stdout `:602-607` 记录四个 unity Compile 和 Link，JSONL 第 4167 行记录 `.3` 动作。
`.1.cpp.d:2705` 列 Debug；`.3.cpp.d:2622` 列 Pipeline；两者均列实际 PCH、definitions、Linux platform 和 configuration/wrappers 头。

| 大文件身份：仅引用已保存清单，未重新 hash | before → after |
| --- | --- |
| `.3.cpp.o` | 5321416 B / `42c5eee6662e421bf8d361ee091391c6b2d9b319173d055e7f14d597f1cab9d9` → 7872048 B / `06121a5d6489970821e22f14a169979d5cd17eca9e6838ca8c377504a16a5dac` |
| `.1.cpp.o` | 两次均 3658728 B / `093b2518a59c5738969da5d9cee96defdd1ed2f5690c64b26590202a8858de8f`；相同 hash 不证明未重新编译 |
| `Engine/SharedPCH.Engine.Cpp20.h.gch` | 278235920 B / `7215db66ff4178d2ad145e8f601f0bee49fa2fb5ebc02c0faad4574cfa91d61d` → 278236028 B / `11a5ac35650c7627871717aeb0345813e1997cfe90c1240f1b505554744a33bd` |

## 实际参数与宏：文本、条件和有效值分开

`.1/.3.cpp.o.rsp:45-78` 保存 `-O3`、`-fno-exceptions`、`-target aarch64-unknown-linux-gnueabi`、v23 sysroot、`-std=c++20`、`-fpch-validate-input-files-content`，以及输入、`.d`、输出 `.o` 路径。
它们 `:70-72` 引用 `VulkanRHI.Shared.rsp`、**`SharedPCH.Engine.Cpp20.h.gch`**、`Definitions.VulkanRHI.h`；不是 `Project.ValApi` PCH。
Definitions `:3` 与 PCH 包装头 `:2` 都引用 `SharedDefinitions.Engine.Cpp20.h`；PCH 的 `.gch.rsp:198-200` 指向该包装头和同一 `.gch` 输出。

| 问题 | 本轮保存文本/源码条件 | 尚不能推出 |
| --- | --- | --- |
| Game / Development | shared definitions `:3-4,46-47,59-75`：`IS_PROGRAM=0`、`UE_GAME=1`、`WITH_EDITOR=0`、`UE_BUILD_DEVELOPMENT=1`、LinuxArm64/Game | 整棵 include/PCH 的最终宏状态 |
| 日志与 trace events | `.o.rsp:52-53` 明确 `USE_DEBUG_LOGGING=0`、`USE_EVENT_LOGGING=0`；shared `:26-27` 为 `UE_TRACE_ENABLED=1`、force=0 | 不能把 event logging=0 当成 UE trace 或 debug callback 关闭 |
| CPU trace | `Trace/Config.h:12-56` 的 trace 派生；`CpuProfilerTrace.h:14-34` 默认按 trace 与非 Shipping 控制，还要求运行时 channel 开启 | 未启动程序，未观察 trace channel、事件或线程 |
| debug / validation | Linux platform `:8-11`：dynamic loading=1、dump=0、Development debug 支持=1；configuration `:22-40` 按 Game/Development 条件允许 debugging，validation 默认 `UE_BUILD_DEBUG ? 2 : 0` | 默认 validation=0 不证明运行时未启用；`Build.h:10-21` 的其它配置默认值仍是条件文本 |
| dump / tracking / wrappers | configuration `:47-85`：dump/image/buffer tracking 默认 0，经 OR 派生 wrap/command wrappers；wrappers `:13-42` 决定动态 API 导入或包装分支 | 有 `#ifndef` 覆盖和传递头，未取得完整有效宏展开，不能给 wrappers 实际状态盖 PASS |
| allocator / callback | configuration `:68-78,255-286` 的 LLM/custom allocator 默认链与 null 分支；Debug `:204-233` 在扩展/函数可用时注册真实 callback，create/destroy allocator 为 null | allocator null 不表示没有 debug callback，编译能力不表示运行激活 |

`.1/.3` 的已读 response/共享定义没有显式覆盖上述 Vulkan debug/tracking/wrapper/allocator 宏。
依赖文件现在补充了 `Private/VulkanPlatform.h` → `Private/Linux/LinuxVulkanPlatformDefines.h` → `VulkanLinuxPlatform.h` 的路径证据；没有自行实现预处理器、执行编译器或审遍所有传递定义。
因此条件链解释比旧报告更贴近本轮输入，但最终有效宏、callback/layer/CVar 激活仍具体为 **UNKNOWN**。

## 链接及原有 dirty 源码

`CarlaUnreal.rsp:235-238` 列四个 unity 对象；本轮与 `.rsp.old` 的唯一内容差异，是移除旧独立 `VulkanPipeline.cpp.o` 行。
`.rsp.old` 68515 B / `f47dc283f73199b3d1b10114f68b848a682b9dfde1e475d95da591701be78cbf` 与 before 清单相符；当前 68386 B 版本与 after 相符。
因此 Debug 经 `.1`、Pipeline 经已变化的 `.3` 进入保存的链接输入；目录中独立 Pipeline/Debug `.o` 或旧 `.o.rsp` 的存在，不能替代本轮 unity 关系。
`Link-CarlaUnreal.link.sh:6` 保存 clang++/lld、aarch64、`-Wl,@.../CarlaUnreal.rsp` 和 `-o .../Binaries/LinuxArm64/CarlaUnreal`；`:9-12` 保存 strip/debuglink/temp→最终路径的后处理。
UBT 日志有动作、更新及工具版本记录，未找到每次 compiler/link 的完整执行 argv；脚本文本不是独立观察的 exec/syscall 图，也未逐步 hash 后处理输出。

隔离与当前原始 `VulkanPipeline.cpp` 均为 139283 B、`63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`。
封存的 UE tracked patch 2218 B 保留 Task include、`TaskContextSummary` 和两个 marker 调用；当前隔离源码分别见 `:26,122-133,343,457`。
`.3.d:310,2622` 列 Task.h 和 Pipeline；但 `.d` 只列路径，不能独立证明执行瞬间读到全部这些字节。
原始 tracked 修改保全沿用 runner 的完整验证与封存摘要，不把这两个小文件的当前 hash 相等冒充又做了一遍全树验证。

## 本次读取收据

以下 37 个小证据文件共 **2790723 B**；均逐级 no-follow 打开普通文件，比较 fd 读取前后 device/inode/size/mtime/ctime，并 hash 实读完整字节，一致。
另有 8 份既有说明通过 `git show main:` 阅读（主线当时 `08a1b2a540b75d9cd6e4af4d62c05da59ea35bc8`），合计 47 个不同输入，未达 64 上限。
两份 inventory 各 9755203 B，逐行 JSON 解析、核对摘要；本次各读三遍，累计 58531218 B I/O，未扫描源码树。其余小证据含复读/复核总读取小于 8 MiB，低于 32 MiB；单文件均小于 2 MiB。
仅枚举一次 D 的 318 个直接名字以定位链接脚本；误探测的 `V/Public/VulkanPlatform.h` 不存在，随后按 `.d` 定位 Private 版本。读取一致性不是原子快照或签名来源证明。

| 小文件路径 | B | 本次 SHA256 |
| --- | ---: | --- |
| `A/runner-result.json` | 58859 | `bc1cde3e4f6b1ad9a4a06e84c990952d01e3b905e0db983b61070d66f71fac3f` |
| `A/output/stage/CarlaUnreal.target` | 75607 | `7c1e8dd096a729093161a732017fdb3b9f9ad1e7b5e09d43602d75ec9560a831` |
| `A/output/ubt.stdout` | 32735 | `76456477514a2ba9a54c774c9cea4d155858a4ff8d14d3a88eb7da5c0ee87edf` |
| `A/output/ubt.log` | 242331 | `05a6da74206d1152170d3360e28f04e6f58716d18049607444f3f5e3cece4933` |
| `A/output/ubt.json` | 944977 | `e86294d5ab4fbefd3edb6dd969ca81bee96b9a88be2698ec6497fdb7e5ea3dea` |
| `D/VulkanRHI/Module.VulkanRHI.1.cpp` | 525 | `7eda7afe975390a9135cc19c0f0c83af728affa956931eaf808fd6569542f103` |
| `D/VulkanRHI/Module.VulkanRHI.2.cpp` | 572 | `ab3ae46f9cc329bd0ec507286e17f499db7ea02d23277416c1c467c63845616c` |
| `D/VulkanRHI/Module.VulkanRHI.3.cpp` | 569 | `5b726ff5dc91c36d83574b149b22956bd5b363bb67d52c29de12f4710eec58ff` |
| `D/VulkanRHI/Module.VulkanRHI.4.cpp` | 740 | `f9c75aaaabb49f8b1d4a3208154530618b97a3dd3a402b5199f049821be98d2f` |
| `D/VulkanRHI/Module.VulkanRHI.3.cpp.old` | 513 | `56a2ca40dffab13739e77cc84f989f5ea64f80160ad5581fc8a71f56839c22f7` |
| `D/VulkanRHI/Module.VulkanRHI.1.cpp.o.rsp` | 2652 | `2ce3ae080d63e3938ac8eafdb6d01b9dd77e2da40a1887d0c5cb4f7eb735723e` |
| `D/VulkanRHI/Module.VulkanRHI.3.cpp.o.rsp` | 2652 | `97b2ca68ddeef68f003585559991e741650aa2fd17eff80b9403e86a582551a8` |
| `D/VulkanRHI/Module.VulkanRHI.1.cpp.d` | 282107 | `ceba24dfc851e249ccfaaabe6671c607c7541a3adc2021e0d15a1f307b0600a8` |
| `D/VulkanRHI/Module.VulkanRHI.3.cpp.d` | 276688 | `3fa474496bdf7df3e3bf1564dc3ee6cfab8c70b22e02dd44b652bf8565dcea56` |
| `D/VulkanRHI/VulkanRHI.Shared.rsp` | 12912 | `a3cc21581a406a1986f9829456d810f1e6414e763c76a39cd643aaa6986af9a8` |
| `D/VulkanRHI/Definitions.VulkanRHI.h` | 950 | `b59b3ca0524b27c3dc74f8ce94aedb10945a6ca597d6c9d0b40173d0a0d90071` |
| `D/Engine/SharedDefinitions.Engine.Cpp20.h` | 5255 | `e62a3c74b40bd4621d1c8c4931ae95b2782e25a52fdc78b5038771b6fa981ed7` |
| `D/Engine/SharedDefinitions.Engine.Project.ValApi.Cpp20.h`（非上述引用） | 5360 | `d0eabda569d1f90d0c8d4efa9453677861eaa662421b5e0f7cfdbf792e1394a2` |
| `D/Engine/SharedPCH.Engine.Cpp20.h` | 413 | `0d93ed57824d1d604ab42a66f72f74e5f94ea7295f748fd9872deaa041f88d48` |
| `D/Engine/SharedPCH.Engine.Cpp20.h.gch.rsp` | 12493 | `d322b8d38f2822dceaf0385d5aea36e73a3ad6310064492eb129d7ac30b4bc59` |
| `D/CarlaUnreal.rsp` | 68386 | `7f7cfdfed447ea256993c3699faaa101af473aaa6bf8c9a383df4bc6ab6b0906` |
| `D/CarlaUnreal.rsp.old` | 68515 | `f47dc283f73199b3d1b10114f68b848a682b9dfde1e475d95da591701be78cbf` |
| `D/Link-CarlaUnreal.link.sh` | 3553 | `ed79a0cfdae3c2a35859247e3cdd7270291898b016d91bd8801835868876ac30` |
| `V/Private/VulkanPipeline.cpp` | 139283 | `63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952` |
| `third_party/unreal-engine/Engine/Source/Runtime/VulkanRHI/Private/VulkanPipeline.cpp` | 139283 | `63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952` |
| `V/Private/VulkanDebug.cpp` | 169810 | `e3f74ff5c5d132e396b7ec822bea0482fe0bf00b8b657e9373c2fe0a378fd254` |
| `V/Public/VulkanConfiguration.h` | 8099 | `6d689ab03baf5fff1145b8ddc76df2d20b192747398c5b2c2bf86c222878dacb` |
| `V/Private/Linux/VulkanLinuxPlatform.h` | 2111 | `afc095f49fa42deecf4b104bb015017f710452f52e42c09028644e9864dd0a03` |
| `V/Private/VulkanRHIPrivate.h` | 34302 | `cd7f03e743bb4d6f3143c5c3339f283b11f6fee2d31cbc0f476206dede2fc57b` |
| `V/Private/VulkanCommandWrappers.h` | 129658 | `f48aac5067168bc7ea6209535742fd0fec771d27aa92106414537e63bfee1bdf` |
| `V/Private/VulkanPlatform.h` | 163 | `a8944ff0bd52c929460880f173ab383b2b96e62527bc908f04d46d54d670f90c` |
| `V/Private/Linux/LinuxVulkanPlatformDefines.h` | 99 | `76a3be3deff3832393cf1fc02a6e37059b849659e00362ffbe52516abed3d16f` |
| `U/Core/Public/Misc/Build.h` | 17518 | `8002ea12094ab8ad8f61303e54a473e1cda68bad5ca741f4b2632c2e4e57ad4a` |
| `U/TraceLog/Public/Trace/Config.h` | 3562 | `467c162c604c0c054c08b1e4e8b9a7cac8f79dc22f3aa653a8f66d018956bd6c` |
| `U/Core/Public/ProfilingDebugging/CpuProfilerTrace.h` | 21331 | `c9ef5e0d4003f3444ff52ee97331a4bfb08ef4991e1fe6f7226e6ab4850b92d1` |
| `U/Core/Public/Async/Fundamental/Task.h` | 23922 | `6abfb13de9e5a759c1ef8b158487b5d0c83693531a6b076173f7826021435921` |
| `R/source-identity/ue-tracked.patch` | 2218 | `606731afc4300360c80f94a038bda40cb5f1a3c4400a001444b5ea15acd4ed36` |

inventory SHA256：before `16d49c2c29da13c059b922450cc01511f7e0ae3d3d26bcde0d8f362b2d09ee96`；after `2e6bd065ae34be740a7c96417dde4eb7295586973c9913f1b6548316bb62937b`。

## 下一项默认关闭的 CPU 接入前提

最小实现选择是复用既有 CPU bridge/owner 模型，先做默认关闭的真实 owner/admission 适配边界与 fake-backend 负测；不是另建队列框架或重新审旧 binary。
准入必须早于首次 manager/layout/module/device 访问，并覆盖排队、结果消费及原线程 fallback；producer 关闭、drain/join、generation 和失败结果传播须与真实析构路径相接。
沿用[owner 结论](carla-owner-protocol-results-20261203.md)和[cache/callback 地图](carla-bridge-cache-audit-20261202.md)，仍须证明 caller-held guards 与 callback sinks 的等待关系；仅把 hook 放在 compute wrapper 入口不解决 owner 生命周期。
未来若要关闭宏缺口，最小补证范围为 `.1/.3` 及其实际 PCH：同次生成输入封存、有效宏记录、编译/链接及后处理输入输出身份；当前保存文本不冒充该证明。
本任务只新增本文，没有 Docker、编译/预处理、重建、生成程序/UE/Vulkan/GPU 运行、网络、系统变更或 prepared/original 写入；没有启用 profile。
