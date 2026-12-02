# UE Bridge：Pipeline Cache 与 Callback 只读审计

日期：2026-12-02，Asia/Shanghai。位置：用户指定的本机 local DGX Spark
workspace。结论为 **STATIC_REVIEW_ONLY**；真实 bridge **NOT_IMPLEMENTED**，
候选功能默认关闭。`engine_integration`、`gpu_runtime_tested`、
`carla_runtime_accepted`、`fault_reproduced` 均为 false。

已审创建点的 cache `flags=0`，符合[既有设计](carla-vulkan-bridge-design.md)
所要求的 initial internally synchronized cache profile 的源码前提。
这只回答创建 flags，不能推出完整接入安全：已有 shared guards、
diagnostic locks 与 callbacks 各自保护不同状态，队列也不能覆盖所有 cache
用户。owner/teardown、目标 binary 身份、callback 重入等 gates 仍开放。

## 输入与证据边界

遵循已提交的[固定契约](carla-bridge-source-audit-contract.md)，仅只读已有
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`。本工作树无需
拥有 UE checkout；没有下载、复制引擎或写第三方文件。只使用本地源码读取、
有目标的 `rg`、Git 身份/差异读取和 SHA256 计算，没有编译、启动
UE/CARLA/Vulkan/driver/GPU、Docker/Craft，没有网络、安装或系统设置变更。

观察到 UE Git HEAD 为 `5502950e1644fc3863fbd7274150d36c7ff3523c`。
对 `VulkanPipeline.cpp` 的定点 `git diff` 显示另有 16 行本地新增：
task-context include/helper 及两个 diagnostic marker 的调用。
本报告审核工作文件字节，不把 HEAD 当作 pristine source 或实际 binary 身份。
该文件当前为 139283 bytes、SHA256
`63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`；
`VulkanPipeline.h` 为 22959 bytes、SHA256
`b522f53f92ac8d858958f34f9a3fb3a52c4900a6a2a1a7629c072a83f184d593`。

机器清单位于
[bridge-cache-audit-20261202.json](../config/carla/bridge-cache-audit-20261202.json)，
严格使用契约字段和 `audit_kind=cache-callbacks`。收录 14 个 source files、
17 项 findings、78 次 evidence 引用、8 项 unknowns、3 项 proposals，
全部是允许的 `Runtime/VulkanRHI` 普通源码文件，每个小于 2 MiB；
每条 evidence 为最多 120 行的 1-based inclusive 区间，含实际 file/range
SHA256。行区间按原始 `source_bytes.splitlines(keepends=True)` 切分并拼接，
没有转换编码、CRLF、补换行，也没有将 UE 源码片段复制进仓库。
下文短文件名均相对于 `Engine/Source/Runtime/VulkanRHI/`；完整路径、
bytes/hash 和精确区间以 JSON 为准，`cache-NNN` 可对应 findings。

搜索限定在已有 `Runtime/VulkanRHI`、`Runtime/RHI`、`Runtime/RenderCore`
源码，针对 cache API、`CarlaCacheLifecycle`、guard/flags、allocator 宏与
debug callback；展开实际调用路径涉及的文件和窄区间。该范围内搜索没有发现
`VK_PIPELINE_CACHE_CREATE_EXTERNALLY_SYNCHRONIZED` 的使用。
这不是 exhaustive call graph：目录外插件、第三方 headers/spec、
loader/layers/driver、动态配置及运行中的调用者均未审；无命中不能证明不存在。

## Cache 创建与使用者

`Public/VulkanCommon.h:127-136` 的 `ZeroVulkanStruct` 设置 `sType` 并清零
剩余字节。下表中的 zero flags 来自 helper 和后续未赋 flags 的已读区间，
不是根据变量名猜测，也不是 pipeline-create flags 的值（cache-001/002）。

| Cache / 创建点 | 实际创建参数与用户 |
| --- | --- |
| `GlobalPSOCache` | `Private/VulkanPipeline.cpp:1229-1262` 的 Load 可从文件建立 cache，已有 handle 时创建临时 source、merge 后 destroy；`:1316-1322`、`:1365-1372` lazy 创建。均 zero flags。compute 始终用 Global；普通非 precompile graphics 可用 Global。 |
| `CurrentPrecompilingPSOCache` | `:1417-1424` open 时空建，之后 Load 可 merge 文件；非 chunk precompile graphics 选择它（`:2423`）。同为 zero flags。完成时可 save，再 merge 到 Global、destroy Current 并置 null（`:1471-1505`）。 |
| 临时 merge source | Load 的 `:1258-1261` 与目标相同 initial blob，zero flags，函数内 create -> merge -> destroy，没有长期共享发布。 |
| graphics `LocalPipelineCache` | `:2502-2510` 为 LRU size 计量创建，zero flags；供该次 graphics 创建、query，之后在目标 cache Exclusive 下 merge 并 destroy（`:2532-2572`）。 |
| save-error replacement | `:1541-1544` 在 `VK_INCOMPLETE` 或 `VK_ERROR_OUT_OF_HOST_MEMORY` 分支 destroy/recreate，同为 zero flags，保留在原 cache Exclusive scope。 |
| chunk cache | `Private/VulkanChunkedPipelineCache.cpp:458-471` 新建；`:741-750` 从 blob 恢复，均 zero flags。chunk graphics probe/create、save/query、evict/reinstate、shutdown 是独立用户。 |
| Android remote blob | `Private/Android/VulkanAndroidPlatform.cpp:1654-1665` 显式 `flags=0` 后创建本地返回 cache。仅枚举该平台分支，没有声称 Linux 运行它。 |

`Private/VulkanPipeline.h:553-577` 的 `FScopedRWAccessor` 在构造/析构时
取得/释放原 `FRWLock`；`Get()` 返回 cache handle 的引用。每个
`FPipelineCache` 含自己的 lock，Global 和 Current 的锁互不相同。
`Shared` 允许读者并行，排除同一个 cache 的 `Exclusive`；因此它可以排斥
handle 重建/销毁的相应临界区，但不能把多个 compute/graphics creator 串行化，
更不能延长持有 lock 的 manager 对象、device 或 layout 寿命（cache-003）。

| Host use | 真实 guard、范围与 queue 关系 |
| --- | --- |
| compute create | `VulkanPipeline.cpp:3264-3343` 的 Global Shared 覆盖诊断、wrapper 调用及结果记录。`:3221` 保留 module 引用；entry/subgroup 为调用方栈内容。候选 hook 仅在 `:423` non-shipping wrapper entry。 |
| compute diagnostic query | `:3301-3315` 在 wrapper entry 之前两次 GetData，仍持 Shared。即使未来 hook 入队，query 也在原调用方；Shared 不保证两次查询间内容冻结。 |
| graphics 普通 / precompile | `:2423` 选择 cache；`:2524-2528` Shared 下创建并记录。与候选 compute queue 并行存在。 |
| graphics local-size path | `:2504-2518` create/local query，`:2545` size query；`:2565-2571` 目标 Exclusive 下 merge，然后 destroy 局部 source。局部 source 的顺序使用来自局部所有权。 |
| graphics diagnostic snapshot | `:364-408` 在 graphics diagnostic branch 的 `GraphicsCreateLock` 内两次 GetData；不能覆盖所有外部 query/create。 |
| file load / merge | `:1231-1261` 目标 Exclusive，temp source 局部使用后 destroy。 |
| precompile completion | `:1486` 可先 Save Current；`:1495-1500` 按 Global Exclusive -> Current Exclusive 顺序 merge/destroy/null。 |
| save / query / replacement | `:1509-1544` 按 cache Exclusive -> `GraphicsPSOLockedCS` -> `LRUCS`，query 数据、存文件或重建；与 compute queue 无关。 |
| manager cache destroy | `:1215-1224` 两个 cache 分别 Exclusive，但 `:1201-1210` 已先 DestroyCache 和删除 layout/descriptor layouts；cache guard 不等于 owner admission。 |
| Android service merge | `:2310-2354` 可选 initial query 与目标 merge 使用传入 `PipelineLock` Write；局部 source destroy；由 chunk graphics 平台分支调用。 |

现有源码根本没有真实 bridge queue。表中的“queue 外”指将来只 hook
compute wrapper entry 时仍不会被该 FIFO 覆盖的操作。graphics、load/merge、
save/query、replacement、destruction 和外层 compute diagnostics 不会因此
自动变成单线程。

## Chunk 与锁的实际含义

chunk callback 参数只携带 cache handle 值和 lock 引用
（`Private/VulkanChunkedPipelineCache.h:32-46`），没有 lifetime lease。
`VulkanPipeline.cpp:2383-2389` 的 `CreateIfPresent` 在 ReadOnly 下加
`VK_PIPELINE_CREATE_FAIL_ON_PIPELINE_COMPILE_REQUIRED_BIT_EXT` 真实尝试
graphics 创建，不能当作无副作用 query；`:2411-2415` 实际 create 同样 ReadOnly。
这是 pipeline-create flag，与 cache synchronization flag 不同（cache-007）。

`Private/VulkanChunkedPipelineCache.cpp:462-463,488-492,654-655,672-673`
的 `PipelineCacheObjLock` Write 与 `CacheStateLock` Write 分别保护对象
创建/evict/load/reinstate 和状态；`:548-549,685` 明确说明 individual PSO
创建使用 read guard，把内部并发交给 driver。
`ChunkedPipelineCacheLock` 只保护 manager map（`:884`），不保护每个 chunk。

最后一个 pending compile 可在 `CacheStateLock` Write 中触发 save
（`:562-588`）；无参 save 取 `ArchiveMutex`（`:759-767`），实际
`GetData` 在 `:847-849`，下层保存函数不取 cache-object Exclusive，
`:834` 的注释还明确允许同时添加 cache 内容。不能将这个注释升级为
所有路径都持有 cache read guard 的证明：实际 callback 的 guard 已在
`VulkanPipeline.cpp:2416` 结束；save 处本身没有重取该 guard（cache-008）。
这并非证明运行中已发生违规，而是后续仍须核对 query 规则、状态不变量和
shutdown quiescence，不能凭注释宣称 complete exclusion。

`CreatePSO` 放开 manager lock 后使用 chunk，`:926` 注释要求 shutdown 时
不存在 PSO create tasks；`Shutdown:1213-1223` 重置 impl，
chunk 析构 `:443-448` 直接 destroy handle，析构体未取得对象锁。
这是对外部 owner/quiescence 的依赖，不能把 map lock 当成 bridge stop/join。

## Diagnostic Locks

三组现有锁不能合称一个共同排他策略（cache-009/010/011）：

| 锁 | 它实际覆盖什么 |
| --- | --- |
| `GraphicsCreateLock` | `VulkanPipeline.cpp:310-332`：graphics 在 SerializeGraphics、SerializeMixed 或 SerializeDriverCalls 开关下取锁；`:423-465`：compute 只有 Mixed 或 DriverCalls 分支取相同锁，默认 direct branch 无此锁。它不覆盖全部 cache merge/query/destroy。 |
| `ComputePipelineLock` | `:3160-3207,3359-3367` 默认保护 compute map lookup/insert/remove，创建在锁外；SerializeCompute 开关使 Write 覆盖整个 outer create。它不能与 graphics 共用，且 future caller 在等待 worker 时会保留 Write guard。 |
| `DriverCallLock` | `:69-101` 的可选 `FDriverCallScope`；lifecycle `Merge/GetData:927-948` 取它，`Create/Destroy:908-924` 不取。compute/graphics diagnostic wrappers 仅因该开关选择 `GraphicsCreateLock`，已审 body 并未实例化这个 scope，两个 lock 不同。 |
| lifecycle `EventLock` | `:867-900` 只保护一次文本 append/event number，API 前记录返回即释放、API 后重新记录。日志排序不是跨 driver call 的互斥。 |

`SubmittedCache:135-138` 仅在 diagnostic branch 可因
`CarlaVulkanSubmitNullPipelineCache` 改为 null；默认 direct branch 直接传原
cache。initial profile 不能用该开关替代实际 cache，同样不能改 allocator 或
pipeline flags。Shipping `:817-839` 另有 direct inline wrappers；
`VulkanResources.h:94-116` 的 shipping `FDriverCallScope` 为空实现。
本轮不主张 shipping coverage。

据已读创建点，initial internally synchronized creation premise 成立。
若将来出现 `EXTERNALLY_SYNCHRONIZED` cache，现有 Shared、compute FIFO、
GraphicsCreateLock 或 DriverCallLock 的任意一个单独都不能证明全用户共同排他。
必须另外审 all users、目标 API/extension 的 host synchronization 规则与
lock order，初始 profile 应拒绝该变体；本轮没有修改 flags 或加锁。

## Allocator 与 Callback

`Public/VulkanConfiguration.h:68-85,255-287` 的宏链为：
`VULKAN_SHOULD_USE_LLM` 默认0，`VULKAN_USE_LLM` 默认结合
`ENABLE_LOW_LEVEL_MEM_TRACKER`，custom manager 默认取 `VULKAN_USE_LLM`。
这些定义都允许已有编译定义 override。
custom manager 关闭时 `VULKAN_CPU_ALLOCATOR=nullptr`，开启时调用
`GetMemoryAllocator(nullptr)` 返回 `&GAllocationCallbacks`（cache-012）。
未审实际编译参数，所以“默认0”不是实际 binary 无 callback 的证据。

`Private/VulkanMemory.cpp:5165-5251` 的 custom 分支注册
Alloc/Realloc/Free 及 InternalAllocation/InternalFree notifications。
`pUserData=nullptr` 仍然存在真实函数指针；Alloc/Realloc/Free 在
LLM scopes 中取 `GMemMgrCS` 并调用 FMemory/修改全局统计。
两个 notifications 执行 check。GMemMgrCS 仅保护这里的内存账本，
没有证明 FMemory/LLM/logging 传递路径的 thread affinity、锁序或重入约束。
pipeline owner 析构只是 deferred enqueue（`VulkanPipeline.cpp:1104-1129`），
最终 deletion 在 `VulkanMemory.cpp:4854-4864` 仍传
`VULKAN_CPU_ALLOCATOR`。allocator/global state 寿命必须覆盖 eventual destroy，
不能在 create job 完成时即视为无关（cache-013）。

validation/debug messenger 与 allocation callbacks 是两类机制。
`VulkanConfiguration.h:22-40` 按 build 宏控制 debugging/validation 默认值；
`Private/Linux/VulkanLinuxPlatform.h:8-22` 在 Debug/Development 支持
debugging 和 draw markers。`Private/VulkanLayers.cpp:281-334,387-450`
还允许外部 layers、validation 命令行/CVar、debug-utils extension 激活。
因此 null allocation callbacks 并不能排除 validation callback。

`Private/VulkanDebug.cpp:204-236` 真实注册 `DebugUtilsCallback`，
`pUserData` 由 zero-init 为 null，messenger create/destroy 使用 allocator null。
这两个 null 都不是“不执行 callback”。`Private/VulkanRHI.cpp:824-826`
setup；`:648-660` 在 device 销毁后、instance 销毁前 remove（cache-014）。

callback body 中可见以下约束与风险（cache-015）：

- `VulkanDebug.cpp:24-31,112-116` 会走 UE_LOG、debug output 或 ensure。
- `:158-174` 的 `SeenCodes` 是可变 static `TStaticArray<TSet>`，
  Contains/Add 周围未见 callback 本地锁；unique filter 在 `:9-13` 默认1。
- `:184-196` 的 static pattern 与 plain resolved flag 延迟初始化也没有本地锁，
  匹配后会 DumpStackTraceToLog。
- `:177-182` 注释称 messenger 在 issuing thread 执行。这是源码对预期行为的
  陈述，不是本轮的线程观测。

若多个 Vulkan 调用线程同时进入相关 mutable static，存在条件性并发风险；
本轮没有观察 callback 是否实际重叠，也未证明 logging/ensure/stack trace
的传递 sinks 不会等待阻塞的 caller。mixed create lock 只覆盖部分创建，
其它 Vulkan API 也可产生 callback，所以它不能作为 callback 全局同步证明。
已读 body 未见直接重新提交 bridge，但没有完整传递调用图，不能宣称无重入。
worker callback 不能等待 caller 保留的 ComputePipelineLock Write、
cache Exclusive、teardown lock 或自己的 queue，否则可能形成等待环。

dispatch 也要按实际配置保留：
`Private/VulkanCommandWrappers.h:13-42` 可直接引入 VulkanDynamicAPI；
开启 wrappers 时 `:773-825` 先后调用 FWrapLayer 并转发原 API 参数/result
（cache-016）。loader/validation layers/driver 行为未包含在这些 receipts 中。
另寻 Vulkan symbol 或绕过 UE dispatch 不能替代该路径。

## 提案与后续 Gates

JSON 的三个 proposals 全部 **NOT_IMPLEMENTED**；本轮没有实现 hook/service，
没有更改 UE、validator、owner report 或契约。候选继续默认关闭：

1. **Source/profile gate**：固定目标 binary 与当前源码 hashes，核对 macros、
   layers/CVars/命令行、实际 cache flags 和 allocator。只考虑 non-shipping
   compute wrapper entry，位于 GraphicsCreateLock 之前；initial profile
   保留原 handle、dispatch、flags、allocator 和 mixed diagnostic 配置，
   排除 null-cache/preload/其它混合干预。
2. **Owner gate**：独立证明 outer operation 从首次 layout/module 使用起，
   到结果消费及同步 fallback 后，均排除 manager/layout/device teardown；
   admission 关闭、drain/join 和 device generation 必须先于销毁。
   cache Shared 不替代它。具体 owner 结论归另一份独立审计。
3. **Cache gate**：原调用方保留和释放原 guard，worker 只接收 handle 值，
   不重取/释放 caller cache/map guards。global/current/chunk 的 queue 外用户、
   两次 GetData 的增长/返回值、precompile merge、save/replacement、
   chunk shutdown 假设仍需检查；外部同步 cache profile 暂不支持。
4. **Callback gate**：initial profile 只接受原 allocator 已为 null；
   non-null 在有效 owner admission 下保留原线程路径。validation/debug
   callbacks 仍须独立审日志、ensure、stack trace、静态状态、thread affinity
   与重入；未满足就保持 profile 不可启用，不能静默关闭 validation 来改变对照。
5. **CPU/failure gate**：补实际锁关系、callback 递归及 caller-held guard 的
   deterministic 负测和可用 sanitizer；维持既有 1 GiB AS hard limit。
   [CPU mock](carla-bridge-cpu-results-20261202.md) 的17场景只证明 fake backend
   模型；其 non-null allocator 拒绝和 recursive-submit 测试没有执行真实 callback。
6. **Runtime/product gate**：GPU 仍 PAUSED，后续须独立授权与 maintenance
   window，再做同输入 disabled/enabled/disabled、实际 driver thread 记录、
   cache/binary/env provenance、无 device loss/host fault 和正常退出。
   CARLA RPC/tick/RGB/LiDAR/帧对齐/持续运行仍 NOT_ACCEPTED。

机器清单保留 8 项非空 unknowns：目标 build 身份、范围外用户及 API 规则、
owner/query/chunk quiescence、external-sync 扩展、callback static/sinks、
非 null allocator、跨等待锁序与真实 runtime/TLS/device-loss 根因。
receipt hash 一致只证明引用字节可复核，不能证明这些语义结论或运行安全。
独立 receipt checker 由 validator agent 实现，本工作树未创建替代工具，
也不把缺失 validator/另一份报告视作通过；协调者集成后仍需运行契约入口。
本 worker 已执行标准库 `python3 -B -m json.tool`，JSON 语法检查 exit 0；
结束前再次读取的 14 个 source SHA256 与清单一致，UE HEAD 也未变化。
这两项检查不替代契约规定的独立双报告、路径/漂移/区间校验。
