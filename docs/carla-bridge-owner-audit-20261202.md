# UE Bridge Owner/Lifecycle：本机只读审计

日期：2026-12-02，America/New_York。Placement：this machine (local)，用户指定的
本地 DGX Spark workspace。结论：**STATIC_REVIEW_ONLY；真实 bridge 未实施，
owner-admission safety gate 仍为 UNKNOWN，不能据此启用 bridge。**

最关键的发现是：现有 cache read lock 不保护整个 device/manager/layout
寿命。manager 析构先删除 layouts，之后才取得 cache exclusive guard。
而 compute wrapper 被调用前，外层已经访问 layout 和 module；只在 wrapper
增加队列，不能补齐这些访问的寿命保护。另有 bindless layout owner 和直接
`FVulkanDevice` 析构进入 `Destroy()` 的路径，也必须纳入 stop/drain/join。

## 输入和证据边界

按已提交的[审计契约](carla-bridge-source-audit-contract.md)、
[bridge 设计](carla-vulkan-bridge-design.md)和
[已完成 CPU mock 记录](carla-bridge-cpu-results-20261202.md)开展。
mock 的 17 场景、fake handles 和 generation 只验证模型，不证明真实 UE
owner、driver TLS 或运行时线程安全；本轮没有重新构建或运行 mock。

只读已有 UE root：

```text
/home/my/workspace/autodrive/my-ad/third_party/unreal-engine
```

本轮只读 `git rev-parse HEAD` 观察为
`5502950e1644fc3863fbd7274150d36c7ff3523c`，与任务给定观察一致。
HEAD 不包含本地修改，也不是实际生产 binary 身份。

机器可读收据为
[bridge-owner-audit-20261202.json](../config/carla/bridge-owner-audit-20261202.json)：
18 个普通源码文件，24 条 findings，8 个非空 unknowns，4 个
`NOT_IMPLEMENTED` proposals；103 次 evidence 引用，对应 68 个不同区间。
其中逐文件记录实际 bytes 与完整 SHA256，逐区间记录完整 SHA256。
区间全部为 1-based inclusive、最长 72 行；按原始 bytes
`splitlines(keepends=True)` 后拼接计算，不转换编码或换行。
没有把 UE 源码正文复制进交付。

下文文件名的规范路径统一以 `Engine/Source/Runtime/` 开始：

| 简称 | 目录和文件 | 实际 bytes |
| --- | --- | ---: |
| VulkanRHI.cpp | `VulkanRHI/Private/VulkanRHI.cpp` | 88265 |
| VulkanDevice.cpp | `VulkanRHI/Private/VulkanDevice.cpp` | 64358 |
| VulkanDevice.h | `VulkanRHI/Private/VulkanDevice.h` | 17895 |
| VulkanPipeline.cpp | `VulkanRHI/Private/VulkanPipeline.cpp` | 139283 |
| VulkanPipeline.h | `VulkanRHI/Private/VulkanPipeline.h` | 22959 |
| VulkanResources.h | `VulkanRHI/Private/VulkanResources.h` | 41105 |
| VulkanShaders.cpp | `VulkanRHI/Private/VulkanShaders.cpp` | 31490 |
| VulkanDescriptorSets.h | `VulkanRHI/Private/VulkanDescriptorSets.h` | 32238 |
| VulkanDescriptorSets.cpp | `VulkanRHI/Private/VulkanDescriptorSets.cpp` | 47250 |
| VulkanMemory.cpp | `VulkanRHI/Private/VulkanMemory.cpp` | 192128 |
| DynamicRHI.cpp | `RHI/Private/DynamicRHI.cpp` | 34272 |
| DynamicRHI.h | `RHI/Public/DynamicRHI.h` | 67725 |
| PipelineStateCache.cpp | `RHI/Private/PipelineStateCache.cpp` | 149906 |
| RHIResources.h | `RHI/Public/RHIResources.h` | 178441 |
| RHICommandList.cpp | `RHI/Private/RHICommandList.cpp` | 79966 |
| RenderingThread.cpp | `RenderCore/Private/RenderingThread.cpp` | 58759 |
| RenderResource.cpp | `RenderCore/Private/RenderResource.cpp` | 18988 |
| ShaderPipelineCache.cpp | `RenderCore/Private/ShaderPipelineCache.cpp` | 82498 |

这些文件均小于 2 MiB；JSON 小于 1 MiB；路径及父级没有 symlink。
本轮只读自检在读前、读后和整份核对结束时比较文件
device/inode/size/mtime/ctime 与内容，未观察到漂移。
它不证明整个调用方集合已经穷尽，也不证明摘要推理正确。

## 观察到的创建和调用链

| 阶段 | 实际路径、行号与含义 | JSON finding |
| --- | --- | --- |
| 创建 owners | `VulkanRHI.cpp:523-557,829-842,915-924`：构造 RHI、分配 device、调用 `InitGPU`；`VulkanDevice.cpp:1170-1177,1219-1225,1261-1264`：创建实际 device、bindless manager、pipeline manager 并初始化 cache | owner-001 |
| 普通 compute 请求 | `PipelineStateCache.cpp:3214-3259,3261-3327`：同步创建或派发 compile task；普通异步请求加入 command-list prerequisite，file-cache 不总加入 | owner-003 |
| 异步 compile | `PipelineStateCache.cpp:2937-2959,3096-3119`：任务调用 RHI，处理结果后才完成 event；background/RHI task 选择受请求类型影响 | owner-003、004、015 |
| precache 请求 | `PipelineStateCache.cpp:143-152,3957-3999`：cvar 定义、task graph、独立 pool 或同步路径；不能把 `r.pso.CreateOnRHIThread` 视为全覆盖 | owner-004 |
| RHI 到 manager | `DynamicRHI.h:1136-1140` 转发；`VulkanPipeline.cpp:3143-3207` 依次进入 Vulkan RHI、manager、`GetOrCreateComputePipeline` | owner-002 |
| 创建与借用输入 | `VulkanPipeline.cpp:3209-3265`：分配 pipeline，读取 shader/device，查 layout，取得 module ref，构造入口名和 subgroup，最后获取 cache guard | owner-010、011 |
| driver 调用 | `VulkanPipeline.cpp:423-478` 的直接/诊断两支仍为同步调用；`:817-828` 是单独的 shipping 实现 | owner-012 |
| 返回和发布 | `VulkanPipeline.cpp:3329-3357` 记录真实结果、非成功时设 invalid、绑定 Layout；`:3143-3207` 返回途中还会发布 compute map entry | owner-011 |

`GetOrCreateComputePipeline` 的普通路径会释放 map read lock 后再创建，
最后另取 write lock 发布；诊断 serialize 路径则持 `ComputePipelineLock`
write lock 穿过创建。cache hit 也会访问 manager/map。
因此 admission 若仅包围排队时间，仍遗漏 cache hit、调用前输入处理、
原线程 fallback 和调用后发布。

## 各对象究竟由谁保留

`PipelineStateCache.cpp:890-902` 的 `FComputePipelineState` 对 shader
执行 AddRef/Release；`RHIResources.h:1092-1115` 的 RHI pipeline 又持
`TRefCountPtr<FRHIComputeShader>`。这是实际 shader 引用关系。
`VulkanPipeline.cpp:3221` 的局部 module ref 则保留
`FThreadSafeRefCountedObject` module，且在 worker 严格同步返回前必须保持。
`VulkanResources.h:118-171`、`VulkanShaders.cpp:322-347,559-583`
说明 module map 在临界区下取引用或创建，purge 只释放 map 的引用
（owner-005、006）。

这些 refcount 不等同 device 引用。module 析构经静态 raw `Device` 访问
deferred queue，shader 析构也访问其 raw device 的 factory
（`VulkanShaders.cpp:257-262,559-583`，
`VulkanResources.h:118-171,246-279`，owner-007）。
device 更换、地址复用和最后 module ref 的释放顺序仍需证明。

layout 有两条路径（owner-008、009）：

| layout 类型 | 建立/使用 | 销毁 |
| --- | --- | --- |
| non-bindless | `VulkanPipeline.cpp:2632-2647` 在 `LayoutMapCS` 下查找或创建；`VulkanShaders.cpp:637-675` 创建 Vulkan pipeline layout | manager 的 `VulkanPipeline.cpp:1190-1227` 删除 wrapper；wrapper 析构 enqueue，稍后 queue 调实际 destroy |
| bindless | `VulkanDescriptorSets.h:928-963` 从 device 的 bindless manager 取共同 layout；`:866-869` 返回该 handle；`VulkanDescriptorSets.cpp:597-617` 创建 | `VulkanDevice.cpp:1385-1411` 调 Deinit；`VulkanDescriptorSets.cpp:304-315` 直接 destroy |

`FVulkanPipeline` 只借用 Layout，析构明确不拥有它
（`VulkanPipeline.cpp:1094-1129`）。`FindOrAddLayout` 返回后 map 锁已经释放，
不能据此证明后续借用排除了 manager 析构。

## 观察到的退出链

以下为契约白名单内的源码链，顺序来自函数调用正文：

1. `RHIExit()`：`DynamicRHI.cpp:423-449` 先
   `PipelineStateCache::Shutdown()`，再 flush RHI thread，随后
   `GDynamicRHI->Shutdown()` 和 delete。
2. PSO shutdown：`PipelineStateCache.cpp:4256-4302` 等待普通及 precache
   tasks，清 caches、关闭 file-cache manager 和 precache pool。
   `:1491-1557,811-836` 展示已登记 maps 的等待；
   `:2114-2151` 展示 precache 等待时会释放其锁。
3. Vulkan shutdown：`VulkanRHI.cpp:603-674` 可能先保存 cache，再
   `PrepareForDestroy`、释放缓存状态和 render resources、flush pending deletes，
   然后 `Device->Destroy()`、delete device、destroy instance、卸载 Vulkan library。
4. Prepare：`VulkanDevice.cpp:1288-1291` 只有 `WaitUntilIdle()`；
   `:1405-1411` 是 `vkDeviceWaitIdle` 与 fence-status 刷新。
5. Destroy：`VulkanDevice.cpp:1293-1366` 开始处理 validation cache、
   pending state、descriptor managers、contexts、render-pass manager，
   再删除 pipeline manager。`:1385-1411` 清 deferred queue、销毁 bindless
   manager，之后才销毁 Vulkan device。
6. manager 析构：`VulkanPipeline.cpp:1190-1227` 移除 delegates、
   `DestroyCache()`、删除 LayoutMap/DSetLayoutMap，最后才取得两个 cache 的
   exclusive guard 并 destroy cache。

另一个必须覆盖的入口是 `FVulkanDevice::~FVulkanDevice()`
（`VulkanDevice.cpp:254-261`）：当 device handle 非空时直接调用 `Destroy()`，
不先进入 `PrepareForDestroy()`。只在 Prepare 加 stop/join 会遗漏此路径
（owner-021）；这不是对异常退出或部分初始化安全性的通过判断。

补充只读定位曾查看白名单外的
`Engine/Source/Runtime/Launch/Private/LaunchEngineLoop.cpp:5148-5152,5224-5226`，
看到正常退出中先调用 `ShutdownRenderingThread()`，后调用 `RHIExit()` 的线索。
**该文件未收入契约收据，其调用顺序不计入已验证证据，不能用于关闭全程序
producer-quiescence gate。** 本次没有扩大契约或声称穷尽应用/插件调用方。

## 现有 barriers 能说明什么

| 机制 | 观察到的保证 | 本次不能由此推出的保证 |
| --- | --- | --- |
| PSO task drain | 等已登记 cache entries 的 completion；同步桥接可让父 task 保持未完成，直到调用和消费结束 | 所有 producer 均已关闭、所有直接 RHI 调用均登记、未来 bridge native thread 已 join |
| `ImmediateFlush` | `RHICommandList.cpp:1148-1160,1254-1274,1329-1351,1545-1571` 等 submission completion/events 和 outstanding tasks | 任意独立 CPU worker/driver call 的全局 fence |
| render/RHI thread stop | `RenderingThread.cpp:709-758,778-801,243-252` flush 后等待其 RHI/render thread 退出；`:1314-1356` 展示 render flush/fence | 新 worker 自动被 join；`:714-717` 的未启用 threaded rendering 分支直接返回 |
| stop delegate | `RenderingThread.cpp:737` 广播；`:803-826` 配置切换也会 stop/restart render threads | device 永久退休，或仅靠这个 delegate 即可完成永久 stop |
| `vkDeviceWaitIdle` | Prepare 确实调用它并刷新 fence | host admission 已关闭、pipeline creation/callback 已结束 |
| cache shared guard | `VulkanPipeline.h:542-590` 的单 cache RWLock，允许 Shared 用户并行 | layout/device/manager teardown exclusion；析构在取 exclusive 之前已删 layouts |
| deferred deletion | `VulkanMemory.cpp:4746-4775,4833-4877` 使用 frame/fence 和 CS；`VulkanDevice.h:202-228` 的 Clear 强制删除 | CPU worker 已停止读取 handle；延迟删除不是 owner lease |
| shader file-cache shutdown | `ShaderPipelineCache.cpp:746-753,1639-1679,1550-1572,594-618` 等 NextPrecompile task 和已移交读/fetch 请求 | 所有 PSO driver create 均已完成；不能代替 RHI PSO drain |

`VulkanPipeline.cpp:2581-2609` 的 `DestroyCache` 假定 compute pipelines 已删除，
直接 reset map；pipeline 析构则会经
`VulkanDevice.cpp:1479-1495`、`VulkanPipeline.cpp:3359-3367` 通知 contexts
并在 compute lock 下移除 entry。这进一步说明原路径依赖上层 quiescence，
局部 map lock 不是 owner 退休协议（owner-023）。

这些观察没有证明现有 UE 在原有同步执行方式下发生了竞态；它们说明新增
跨线程桥接不能自行把原有局部 guard 升格为完整寿命保证。

## 候选接入，均未实施

以下对应 JSON 的四条 `NOT_IMPLEMENTED` proposals，不是已经存在的
`DeviceLease` 或其它 UE bridge API。

**Outer admission。** 候选边界在
`FVulkanDynamicRHI::RHICreateComputePipelineState`
（`VulkanPipeline.cpp:3149`）解引用 manager 之前。控制状态必须归属于寿命
长于 raw device/manager 的稳定 RHI 生命周期对象，不能先访问即将销毁的
Device 再尝试“拿保护”。内部 `CreateComputePipelineFromShader:3209`
可作为检查点，必须早于 `:3211-3221` 的分配、layout/module 访问。
active-call 计数覆盖 cache hit、原线程 fallback、等待、结果记录/消费、
module/cache 作用域退出及 `GetOrCreate` 的 map 发布。
owner mutex 只用于检查/计数，不能持有它跨 worker 等待。

**Stop/drain/join。** 候选永久 stop 放在
`FVulkanDynamicRHI::Shutdown:603` 的开头，早于 cache save、Prepare 和
resource release；在同一 admission 决定点关闭新调用，排空已接受工作、
等待所有 outer operations 退出、join，之后继续原 teardown。
`FVulkanDevice::Destroy:1293` 入口需要覆盖直接析构的幂等保护；
manager 析构只应验证服务已经 Joined。等到 `:1364` 才 stop，device
的其它成员已开始被删除。drain/join 时不得持有 worker 或 callback 所需锁。
正常 `RHIExit` 的父 PSO drain 可以保留，但不免除 producer quiescence
和 admission-closed 失败语义的证明。

**Dispatch。** 仍可考虑 non-shipping
`CarlaPipelineHistory::CreateComputePipeline:423` 入口、任何 wrapper 锁之前。
caller 保持真实 module ref 和原 cache guard，worker 使用原 wrapper body、
实际 device/cache/layout/module 和原 dispatch，一次执行。
snapshot 复制入口名和支持的 subgroup 节点并重绑指针。
预接受 decline 只能在 admission 仍有效时回原线程执行一次；
owner closed/stale generation/poison 不能 fallback。
accepted job 必须等 worker 最后一次访问结束后才消费，不能超时返回、
detach、重试或编造 `VkResult`。shipping 不加入该候选覆盖。

**未来 CPU/static evidence。** 保留已有 mock 的确定性交错思路，补到真实
接入边界的检查：首次 layout/module 访问之前、disabled/queue-full fallback、
driver 返回后的 consume/map 发布、module 最后引用释放、direct Destroy、
双调用 stop，以及 bindless/non-bindless 销毁顺序。
还需证明父 PSO completion 不早于 bridge completion，cache hit 与
serialized-create 分支同样遵守 admission。静态 mutation 检查要覆盖 outer
entry 和全部 teardown，不能只匹配 wrapper 中的词法标记。
这些模型测试仍不能证明 driver callbacks 或引擎 owner 关系。

## 尚未解决的 safety gate

| Unknown | 要补的具体证据 |
| --- | --- |
| owner-open-001 | 稳定 admission 状态的归属、全部 outer 入口、原子 stop 决定点、所有返回/失败分支的计数范围 |
| owner-open-002 | 全程序 producer quiescence、异常/部分初始化/析构兜底、无 render thread 和配置切换路径 |
| owner-open-003 | admission 关闭时 UE 的真实 cancellation/fatal 集成；禁止猜结果或无保护 fallback，真实非空失败 handle 的清理责任 |
| owner-open-004 | device generation/重建约束、静态 module Device 指针、地址复用和最后引用释放顺序 |
| owner-open-005 | 与 cache-callbacks 报告联合核对 allocator/validation/debug 的重入及 wait-for/lock-order；worker 不可等待被阻塞 caller 或其锁 |
| owner-open-006 | 返回 pipeline 的后续持有、绑定、invalid 处理与最后销毁；不能用 map reset 注释替代证据 |
| owner-open-007 | 目标宏/平台/build identity、所有直接 RHI 调用方；shipping 覆盖仍未实施 |
| owner-open-008 | CPU 补充负测和可运行 sanitizer；真实 TLS/device loss/hang 及 GPU/CARLA 结果 |

特别是实际 driver call 已开始后没有 bridge 取消依据；如果它永不返回，
安全 shutdown 也可能永远等待。不能为获得“正常退出”释放仍在使用的 owner。

## 本轮核对结果

本 worker 只执行读源码、Git 身份查询、hash/JSON 自检和既有纯函数词法检查；
只写入本报告和对应 owner JSON。未修改 UE、validator、其它 agent 文件或
契约，未编译、build、启动 UE/CARLA、调用 Vulkan/driver/GPU，也没有网络、
安装、Docker、Craft 或系统变更。

| 核对 | 结果与限度 |
| --- | --- |
| owner JSON 只读内存自检 | PASS，exit 0；严格字段/类型/数量、唯一 IDs、scope、路径/父级 no-symlink、普通文件/大小、全部文件 hash、103 次区间 hash、最终无漂移 |
| 原有 `check_compute_call`、`check_wrapper` | 两个纯函数通过，exit 0；直接传入当前源码文本，无 unittest fixtures 或临时文件；只证明旧插入点形状未变 |
| 契约中的独立双报告 validator | 本 worker 未运行，由独立 validator worker 和协调者集成后核对；本地自检不冒充 `SOURCE_AUDIT_VERIFIED` |
| 引擎/运行时 | NOT_RUN；`engine_integration`、`gpu_runtime_tested`、`carla_runtime_accepted`、`fault_reproduced` 全为 false |

本次真实 bridge 的实施 gate 保持开放；hash 一致不等于并发正确，缺失或未证明
的路径没有记为 PASS。
