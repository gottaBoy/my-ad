# CarlaUnreal Game 编译上下文只读审计

日期：2026-12-03，Asia/Shanghai。位置：this machine (local)，用户指定的
本地 DGX Spark 工作区。依据已提交的
[target profile plan](carla-target-profile-plan-20261203.md)，结果为
**READ_ONLY/STATIC，CONTEXT_OBSERVED；目标 compile profile 与 binary binding 均为 UNKNOWN。**

本轮缩小了“实际保存了哪套目标上下文”的未知范围：读取的是
`CarlaUnreal / LinuxArm64 / arm64 / Development / Game` 的 VulkanRHI
response 与 definitions，没有使用 UnrealEditor definitions。
它没有证明这些当前中间文件产生了指定诊断 binary，也没有证明目标有效宏值。
`profile_enabled`、`engine_integration`、`gpu_runtime_tested`、
`carla_runtime_accepted`、`fault_reproduced` 全部为 false。

## 输入与读取收据

证据原根目录为 `/home/my/workspace/autodrive/my-ad`，与本交付所在 Orca
worker checkout 分开；该原根目录全程只读。
[JSON 清单](../config/carla/bridge-target-compile-audit-20261203.json)
逐项保存 F01-F24 的原根相对路径、大小、完整 SHA256 和身份记录。
共选择 24 份文件，每份小于 2 MiB，最大为 F13 的 192128 bytes。

每次读取均检查原根以下路径组件不含符号链接，leaf 为普通文件，以
`O_RDONLY|O_NOFOLLOW` 打开；比较路径读取前、fd 读取前后、路径读取后的
device/inode/mode/size/mtime/ctime，并对实际读取的全部字节计算 SHA256。
24 份文件的检查均一致；这只是各文件读取一致性，不是历史构建的原子快照。
后续重复读取也仅使用同一组文件，未增加选定文件数。
交付复核再次以有界读取检查全部 24 份文件，身份与 SHA256 均与收据一致，
合计 969568 bytes；JSON 解析、显式宏及缺席项、link 输入、两 receipt 唯一
结构差异和有限日志缺席项的断言通过。此验证不改变 profile/binding 的 UNKNOWN。

起点严格为：

```text
third_party/carla/Unreal/CarlaUnreal/Intermediate/Build/LinuxArm64/arm64/CarlaUnreal/Development/
  VulkanRHI/VulkanPipeline.cpp.o.rsp                 F01
  VulkanRHI/VulkanDebug.cpp.o.rsp                    F02
  VulkanRHI/VulkanRHI.Shared.rsp                     F03
  VulkanRHI/Definitions.VulkanRHI.h                  F04
  Engine/SharedDefinitions.Engine.Cpp20.h            F05
```

F01/F02:70-72 都依次引用 F03、`Engine/SharedPCH.Engine.Cpp20.h.gch`、
F04；F04:3 包含 F05。另读到的文本 PCH wrapper F22:1-3 包含 F05 和
`Runtime/Engine/Public/EngineSharedPCH.h`。未读取 `.gch` 或该传递头，
不能假设当前 F05 等同于 PCH 保存的状态；`#pragma once` 与 PCH 导入状态
也不能靠重新读到同名头文件消除疑问。参数中的
`-fpch-validate-input-files-content` 不证明历史编译确实执行或验证成功。

只将 `/workspace/carla`、`/workspace/unreal-engine` 映射到已知原根下的
`third_party/carla`、`third_party/unreal-engine`。sysroot、`/artifacts`、
系统 include、编译器路径只作为参数文本，没有任意跟随。没有执行
response、日志中的命令、编译器、预处理器或构建系统，也没有实现宏求值器。

## 宏与来源

下表“显式”只描述当前文本；“源码条件”不是预处理器有效值。
源码路径的公共前缀为
`third_party/unreal-engine/Engine/Source/Runtime/`，精确路径与 hash 见 JSON。

| 宏或参数 | 实际来源与上下文 | 状态及能说明的内容 |
| --- | --- | --- |
| `UE_BUILD_DEVELOPMENT=1` | F05 `SharedDefinitions.Engine.Cpp20.h:72` | 显式定义；Game 目标的当前生成头中确有此值。 |
| `UE_BUILD_SHIPPING`、`UE_BUILD_DEBUG`、`UE_BUILD_TEST` | F01-F05 未见对应 `-D/-U` 或定义；F09 `Core/Public/Misc/Build.h:10-21,42-45` 在 `#ifndef` 下默认 0 并检查配置和为 1 | 源码条件；不能把 Shipping=0 写成已观察到的显式编译定义或 binary 有效值。 |
| `IS_PROGRAM=0`、`UE_GAME=1`、`WITH_ENGINE=1` | F05:3-4,21 | 显式定义；支持 Game engine 上下文。 |
| `WITH_EDITOR=0`、`WITH_EDITORONLY_DATA=0` | F05:46-47 | 显式定义；本证据不是 UnrealEditor 配置。 |
| `UBT_COMPILED_PLATFORM=LinuxArm64`、`UBT_COMPILED_TARGET=Game` | F05:59-60；F04:13-15 指向 CarlaUnreal / VulkanRHI | 显式定义；目标与模块身份相互一致。 |
| `PLATFORM_LINUX=1`、`PLATFORM_LINUXARM64=1`、`OVERRIDE_PLATFORM_HEADER_NAME=Linux` | F05:65,69-70 | 显式定义；未把不存在的显式 `PLATFORM_CPU_ARM_FAMILY` 值补入。 |
| `-target aarch64-unknown-linux-gnueabi`、`-std=c++20` | F01/F02:68,74；F03:204 同 target | 显式参数；response 本身不包含编译器 executable 或历史执行证明。 |
| `PLATFORM_64BITS=1`、ARM64 条件分支 | F08 `Core/Public/Linux/LinuxPlatform.h:11` 包含 F20 `Unix/UnixPlatform.h`；F20:13,37,100-103 包含 Clang 头并在 LinuxArm64 条件下配置 NEON | 源码上下文；完整平台路由与 ARM family 有效值未闭合。 |
| `USE_DEBUG_LOGGING=0`、`USE_EVENT_LOGGING=0` | F01/F02:52-53、F03:188-189 | 显式参数；它们不是 `VULKAN_HAS_DEBUGGING_ENABLED`，不能据此宣布 debug callback 被裁掉。 |
| `LLM_ENABLED_IN_CONFIG` | F19 `Core/Public/HAL/LowLevelMemTrackerDefines.h:19-24` 默认 `!UE_BUILD_SHIPPING && (!UE_BUILD_TEST || ALLOW_LOW_LEVEL_MEM_TRACKER_IN_TEST) && WITH_ENGINE` | 源码条件；允许已有构建定义覆盖。 |
| `ENABLE_LOW_LEVEL_MEM_TRACKER` | F10 `Core/Public/HAL/LowLevelMemTracker.h:10-21` 默认平台支持为 1，以 `LLM_ENABLED_IN_CONFIG && LLM_ENABLED_ON_PLATFORM` 派生；后者还依赖 `!PLATFORM_USES_FIXED_GMalloc_CLASS` | 源码条件；该头还拒绝单独预定义 ENABLE 宏。fixed-GMalloc、PCH、传递 include 未完全审清，有效值 UNKNOWN。 |
| `VULKAN_SHOULD_USE_LLM` → `VULKAN_USE_LLM` → `VULKAN_CUSTOM_MEMORY_MANAGER_ENABLED` | F06 `VulkanRHI/Public/VulkanConfiguration.h:68-78`：默认 0 → `ENABLE_LOW_LEVEL_MEM_TRACKER && SHOULD_USE_LLM` → `USE_LLM`，均有 `#ifndef` | 源码条件；无覆盖的默认路径会关闭 custom allocator，即使 engine LLM 开启也不能直接改写这个推导的前提。 |
| `VULKAN_CPU_ALLOCATOR` | F06:255-258,279-286：custom 开启时 `GetMemoryAllocator(nullptr)` 返回 `&GAllocationCallbacks`，否则为 `nullptr` | 源码分支明确；实际编译采用哪个分支 UNKNOWN。 |
| `VULKAN_SHOULD_DEBUG_IN_DEVELOPMENT`、draw markers | F07 `VulkanRHI/Private/Linux/VulkanLinuxPlatform.h:8-11` 声明 dynamic loading=1、dump=0、should debug=1、markers=`UE_BUILD_DEBUG || UE_BUILD_DEVELOPMENT` | Linux 源码上下文；F21 的平台宏路由未完整展开，不能将此表直接当有效宏表。 |
| `VULKAN_HAS_DEBUGGING_ENABLED`、`VULKAN_VALIDATION_DEFAULT_VALUE` | F06:22-40 默认 `!IS_PROGRAM && (UE_BUILD_DEBUG || (UE_BUILD_DEVELOPMENT && VULKAN_SHOULD_DEBUG_IN_DEVELOPMENT))` 与 `UE_BUILD_DEBUG ? 2 : 0` | 源码条件；无覆盖、按预期 Linux 路由的 Development Game 可以保留 debugging，而 validation 默认 0；并不等于运行时从未启用。 |
| dump/tracking → wrap → command wrappers | F06:47-62,80-85 默认 dump/image/buffer tracking=0；两类 tracking OR 后与 dump OR，传给 SHOULD_USE_COMMANDWRAPPERS，再传给 COMMANDWRAPPERS_ENABLE | 源码条件；默认 wrappers 关闭的解释依赖无覆盖。F15 `VulkanCommandWrappers.h:13-40` 按该宏选择动态 API 导入或包装分支。 |

F11 `VulkanRHI/Private/VulkanRHIPrivate.h:16-22` 明确先包含 platform，再包含
configuration，最后包含 wrappers。F21 `VulkanPlatform.h:5-7` 使用
`COMPILED_PLATFORM_HEADER(VulkanPlatformDefines.h)`；本轮没有展开其 helper、
Linux platform-defines 和所有传递 include，也未审完整 PCH 生成记录。
F01-F05 没有显式给出上述 LLM、custom allocator、debugging 和 wrapper 宏；
这个有限范围内的“未出现”不能排除其它 include 或 PCH 覆盖。

## Link、Receipt 与有限日志

F16 是同一 CarlaUnreal Development 目录的 `CarlaUnreal.rsp`。
`:235-239` 列出四个 `Module.VulkanRHI.N.cpp.o` 和
`VulkanPipeline.cpp.o`，没有单列 `VulkanDebug.cpp.o`。它是 object/library
输入清单，未见 `-o/--output` 或 build-id 参数；外层 link invocation/script
没有读取。单独存在 F02 不能证明该响应被本次 link 使用，也不能擅自认定
VulkanDebug 不在 binary 中：它可能走 unity，但本轮未读取 unity 成员关系和
对应编译上下文。

F17 为项目 `Binaries/LinuxArm64/CarlaUnreal.target`，F18 为指定 diagnostic
stage 同路径的 `.target`。结构化解析后，两者都声称 CarlaUnreal /
LinuxArm64 / Development / Game / arm64，Launch 及 Executable BuildProduct
都指向 `$(ProjectDir)/Binaries/LinuxArm64/CarlaUnreal`。只有
`/Version/BuildId` 字段不同；文件字节也不同：

| Receipt | SHA256 | receipt Version.BuildId |
| --- | --- | --- |
| 当前项目 F17 | `486ef4d9aa96006f996756b057c20bde53862e02413800b8d256ebfdd5283c50` | `22a9736d-e5cc-45e8-9f38-7932143f32e1` |
| 诊断 stage F18 | `d4112d74b2e42c474323afebb27b124e49f7b3cba12caf4752e03ff6b41e2576` | `e083e7c8-2d51-444c-ae39-b972655e30ca` |

该差异不能单独证明历史构建来源，但阻止直接把当前 receipt 当成 stage 的同一
收据。两份 receipt 都没有 executable digest；receipt BuildId 也不是 ELF GNU
build-id，不能不经关联证据就对等。

只在已知有限位置找到并读取 F24：
`third_party/unreal-engine/Engine/Programs/UnrealBuildTool/Log.txt`
（54700 bytes）。日志 `:1,28` 记录开始时间
`2026-10-07T13:53:27Z` 和 CarlaUnreal LinuxArm64 Development `-game`；
`:82` 记录 clang 18.1.8。`:272-276,397-399` 记录 unity 文件及 link response
更新；`:434` 记录仅将 VulkanPipeline 从 VulkanRHI unity 排除；
`:460-463,518,528-531` 记录四个 unity 和 Pipeline 编译、link、WriteMetadata
及 124.07 秒耗时。日志没有单列 VulkanDebug 编译动作，也没有最终 binary
SHA256、receipt BuildId 或内容寻址的完整编译输入快照绑定。
没有重放其中任何命令，日志里的时间和构建动作名称不是最终字节证明。

另外只做 metadata 探测的项目 `Saved/Logs/UnrealBuildTool.log`、
`Saved/Logs/Build.log` 均不存在；未扩展到 XDG、权限受限目录或全工作区查找。
项目日志目录的有限文件名/大小枚举没有作为 runtime 证据；未读大日志或 debug
文件内容。

## Null Allocator 与 Debug Callback

源码的默认 null allocation-callback 路径不能证明目标 binary 无 debug callback。
首先，custom allocator 的默认值有覆盖前提，当前 `.rsp`/definitions 也未与
历史 executable 绑定。其次，allocation callbacks 与 debug messenger 是不同接口。

F13 `VulkanRHI/Private/VulkanMemory.cpp:5165-5182` 的 custom 分支将
`pUserData` 设为 null，仍注册 Allocation/Reallocation/Free 及两种 notification
函数；`:5191-5249` 可见 LLM scopes、`GMemMgrCS`、FMemory 和统计操作。
因此 user data null 本身也不是没有 callback。

F14 `VulkanRHI/Private/VulkanDebug.cpp:22,204-236` 在 debugging 宏分支中，
按 active extension 与函数可用性创建 messenger；`:219` 明确赋值
`pfnUserCallback = DebugUtilsCallback`，`:220,233` 的 create/destroy allocator
参数同时为 null。零初始化留下的 user data 以及这两个 allocator null 均不取消
已注册函数。callback `:27-31,112-116,158-174` 还可走日志、ensure 与可变
`SeenCodes`；本轮没有据此补写真实线程安全或运行结果。

F23 `VulkanLayers.cpp:281-292,310-334,387-449` 可见外部 layers/extensions、
命令行 validation 覆盖和 debug-utils 激活路径。因此 validation 源码默认 0、
wrappers 源码默认关闭、allocator 源码默认 null 这三点都不足以推出运行时
debug callback free；是否编入、是否激活以及 callback 约束仍需目标绑定证据。

## 剩余精确缺口

待绑定的历史声明仍是：
`artifacts/carla/cooked-client-diagnostic-20261007T1400/CarlaUnreal/Binaries/LinuxArm64/CarlaUnreal`，
SHA256 `c9defcb3ee951ef3e7da09230f030921f8c1cfc99cea0a073633b9c72d99a3e8`。
本 compile 审计没有读取 binary；即使另一份审计确认其 hash，也不会自动把
当前 response、PCH 或 source 绑定到这些字节。

闭合缺口所需的证据为：

1. 同一次历史 compile invocation 的编译器身份、完整 argv/response 顺序、
   cwd/environment、所有源码/生成头/传递 include/PCH 输入及输出 object hash，
   并明确 VulkanDebug 的 unity 归属和实际 action。
2. 同一次历史 link invocation 的完整输入/输出 hash，以及最终 executable 到
   指定 c9def 诊断 stage 拷贝和对应 receipt 的绑定，解释两份 receipt BuildId 差异。
3. 与该历史 action 绑定、足以关闭 LLM/custom allocator/debug/wrappers 链的
   完整宏状态记录；当前源码默认值或未来未绑定构建不能替代它。
4. 与目标绑定的 callback/layer 配置和激活证据，以及后续获授权的
   owner/lifetime/reentrancy/lock-order 验证。

文件名、mtime、目录名、当前源码 hash 或相同 HEAD 都不能填补上述构建关联。
本轮保留已有 receipts/source/intermediates/stage/prior reports 的字节，
只新增本说明与 JSON 收据，不改变实际编译配置，不关闭 target-build gate。
