# Compute eager 调用与排队寿命追踪

任务 `task_6696bdcfaa9a` / `ctx_2108f06ff27f`，本机 Track B。
资料日期沿用 2026-12-05。一次实际观察为
`2026-12-06T00:49:41+08:00`，即 `2026-12-05T08:49:41-08:00`。
分支保持在冻结交付 `505c9296710c4e81a43cbfd61ceadae2e42555bf`，没有合入新 main、
改动其六文件或修改 G/H/W/owner/API。本次只新增这份调用图报告。
原 [entry 交付记录](carla-compute-entry-implementation-20261205.md) 与
[冻结读取 ledger](carla-compute-entry-read-ledger-20261205.json) 原样保留。
目标沿用 CarlaUnreal/Game/LinuxArm64/Development 的常规 Launch 渲染分支；
实际宏、插件集合和配置有效值没有由本次源码阅读认证。

原始源码证明正常 Launch 的已定位 eager caller 位于 RHIInit 返回之后。
在已审 G/lifecycle treatment 的对应成功分支中，publication 被插入在该返回前，
故这条链位于 publication **之后**，不能拿它作为必须新增 pre-publication
Construction 传播的依据。G publication 不是原始引擎代码自带的动作；
当前提案默认关闭、有 unconditional compile block，尚无该启用分支的运行证据。
SharedCode 的两个 archive 实现也已找到真实 compute 创建分支。
这些是固定源码的局部顺序结论，不证明全部 registry/plugin 没有 bootstrap producer，
不证明本机实际执行过这些分支，也不关闭整个 T8。

## 启动顺序

以下行号来自实际 ORIGINAL，内容身份见后表。

| 顺序 | 实际调用与条件 | 与授权的关系 |
| --- | --- | --- |
| 1 | `LaunchEngineLoop.cpp:3286-3290` 在 PreInitPreStartupScreen 调用 `RHIInit(bHasEditorToken)` | 这是选定正常渲染启动的 RHI 初始化入口 |
| 2 | `DynamicRHI.cpp:273-408` 的非 NullRHI 成功路径创建 RHI、调用 Init、核对 GIsRHIInitialized；已审 G 在该检查后发布，已审 lifecycle 在同一位置改为同代 Construction.publish | 成功返回这条路径前已完成 G publication；失败/NullRHI不据此获得许可 |
| 3 | `LaunchEngineLoop.cpp:3304-3312` 按 cooked-data 条件初始化 shader code library | 在 RHIInit 返回之后 |
| 4 | `:3384-3415` 完成 shader types/delegate 阶段后，在 `AllowGlobalShaderLoad()` 为真时调用 `CompileGlobalShaderMap(false)` | 已定位的 eager caller 不是 Init/InitPreRHIResources 内的回调 |
| 5 | `ShaderCompiler.cpp:5056-5261` 的 CompileGlobalShaderMap 在新建 map 分支内加载/校验全局 shader；`:5247-5250` 仅当 `GCreateShadersOnLoad && Platform == GMaxRHIShaderPlatform` 时调用 BeginCreateAllShaders | 条件成立时使用 publication 后的普通入口；不是无条件启动行为 |
| 6 | `GlobalShader.cpp:613-619` 遍历 SectionMap，调用每个 `GetResource()->BeginCreateAllShaders()` | 找到了实际上一级 caller，而非只看到方法声明 |
| 7 | `ShaderResource.cpp:544-555` 排队或 inline 执行 Resource->GetShader 循环，后续到具体 compute factory | 路径在下文展开；排队返回不等于任务完成 |
| 8 | Launch 的早期 movie 分支 `:3432-3439` 或通常分支 `:3901-3908` 才调用 PostInitRHI、InitRenderingThread | 两种直接调用点都在上述 CompileGlobalShaderMap 之后 |

`LaunchEngineLoop.cpp:6949-6972` 的 PostInitRHI 调用 RHIPostInit；
`DynamicRHI.cpp:410-421` 再调用实际 RHI PostInit。
`RenderingThread.cpp:835-847` 的 InitRenderingThread 调用 StartRenderingThread，
`:602-675` 的后者按 GUseThreadedRendering/GIsThreadedRendering 条件返回或启动线程。
源代码直接调用点的顺序不等于所有模块都没有提前启动线程；
未枚举的 module/delegate、实际宏和启动参数仍是范围边界。

`GCreateShadersOnLoad` 的源码默认值为 0（ShaderCompiler.cpp:510），
console variable 为 `r.CreateShadersOnLoad`。配置可以改变有效值；
本次没有读取实际配置来把默认值冒充运行值。
CompileGlobalShaderMap 对 dedicated server/不可渲染且非 commandlet 有提前返回
（`:5060-5068`）；缺少 cooked global cache 且不能编译时会退出/报 fatal
（`:5223-5242`），没有伪造正常初始化。
`:5252-5259` 还有单独的 recursive shader 分支，受编译状态和
GRHISupportsMultithreadedShaderCreation 条件控制，亦位于本次已定位的调用之后。

## 真实 Resource 与 factory 链

```text
Launch::CompileGlobalShaderMap(false)                 [RHIInit 成功返回后]
  -> CompileGlobalShaderMap(Platform, TargetPlatform, refresh)
     -> FGlobalShaderMap::BeginCreateAllShaders       [有条件]
        -> Section -> FShaderMapResource::BeginCreateAllShaders
           -> GetShader(index)
              -> CreateShaderOrCrash(index, required)
                 -> InlineCode::CreateRHIShaderOrCrash
                    -> RHICreateComputeShader        [SF_Compute]
                 -> SharedCode::CreateRHIShaderOrCrash
                    -> LibraryInstance::GetOrCreateShader
                       -> Library->CreateShader
                          -> FShaderCodeArchive       [loose]
                          -> FIoStoreShaderCodeArchive
                          -> native RHI library       [具体子类仍未闭合]
```

`Shader.h:2411-2514` 的 FShaderMapBase 实际以 TRefCountPtr 持有 Resource。
`ShaderMap.cpp:188-198` 的 InitResource 先 SafeRelease 旧引用，
按 Code 创建 InlineCode、BeginInitResource，最后调用虚拟 PostFinalizeContent。
`:200-217` 的 FinalizeContent 调用 InitResource；Serialize 的
`:315-364` 分别装入 SharedCode/InlineCode，随后调用 PostFinalizeContent 和注册资源。
`GlobalShader.h:179-215` 的实际 FGlobalShaderMapSection 不重写 PostFinalizeContent，
继承 FShaderMapBase 的空实现；不能推广到其他 shader-map 派生类。
此前的 ShaderMap.h 路径不存在，真正定义在这次读取的 ShaderMap.cpp 中。

具体创建/引用尾部：

- `Shader.h:397-409` 的 GetShader
  先原子读取已有 shader；为空才到 ShaderResource.cpp:557-634。
  CreateShaderOrCrash 在锁外创建、锁内发布或处理竞争，释放未采用的重复结果。
- InlineCode 实现在 ShaderResource.cpp:641-716，`:680` 为实际 compute 分支，
  之后 SetHash、AddRef，再返回已有引用。
- SharedCode 实现在 ShaderCodeLibrary.cpp:1370-1388，把索引映射后取得
  LibraryInstance 的 TRefCountPtr，再 AddRef 返回。
  LibraryInstance::GetOrCreateShader（`:1160-1208`）在 cache 锁外调用
  Library->CreateShader，锁内保留 RHIShader 的拥有引用。
- ShaderCodeLibrary.cpp:933-1002 的 library 创建有实际三分支：
  native RHI library、IoStore archive、loose archive。Public/ShaderCodeArchive.h
  `:360/416` 与 `:624/685` 确认两个 archive 继承 FRHIShaderLibrary 并重写 CreateShader。
- loose 实现为 ShaderCodeArchive.cpp:1349-1435，`:1402` 的 SF_Compute 分支
  调用 RHICreateComputeShader；先 Preload/WaitForPreload，再在创建后
  ReleasePreloadedShader，SetHash 后返回 TRefCountPtr。
- IoStore 实现为 `:2315-2451`，`:2414` 是对应 compute 调用。它先借用 preload
  group；未完成且非 required 时释放借用并返回空结果，required 时等待 event。
  Shader code 和 MemMark 保持到同步 RHI 调用返回，随后 ReleasePreloadEntry。
  这些 I/O、decompression、wait/log 传递 sink 没有被本次执行或完整等待图验证。

这里正向闭合的是两个具体 archive 的 dispatch，不再把 Library->CreateShader
留成无来源的抽象边。native RHI library 分支的具体实现仍未知；
DynamicRHI.h:224 的基础实现返回 nullptr，Vulkan 还经过 IVulkanDynamicRHI
中间层，不能用基础实现或无匹配结果宣称 native 分支不可达。

## 排队与最后释放

raw capture 并不自动等于 UAF；同样也不自动证明安全。
本次已读到如下真实机制和前提：

1. Resource 的 eager 方法保存原始 this 并捕获 `[Resource]`。
   FShaderMapBase 的拥有引用在 map 存活期间维持 Resource；
   map 析构后其 TRefCountPtr 成员再执行最后 Release。
2. ShaderResource.cpp:452-465 的最后 Release 在 TryRelease 成功后依次
   BeginReleaseResource(this)、BeginCleanup(this)，不立即 delete this。
   SharedCode 的 TryRelease 还经 library ResourceLock 移除对应 raw index。
3. RenderResource.cpp:300-307 的 BeginInitResource 排队 InitResource；
   `:376-388` 的 BeginReleaseResource 排队 ReleaseResource，或暂存在批量列表。
   `:319-374` 的批量路径通过 EndBatchedRelease/Flush 真正发出命令；
   不能省略 EndBatchedRelease 就假定最后 release 已进入命令队列。
4. RenderingThread.h:356-375 的 EnqueueUniqueRenderCommand 可直接 inline，
   也可进入 render pipe/task。普通游戏线程且未开启 threaded rendering 时，
   无论命中 rendering-thread 分支还是非 threaded fallback 都直接执行 lambda；
   这不证明未知调用者一定处于该线程/模式。
5. RenderingThread.cpp:1516-1547 的实际 pipe 把命令放入受锁队列，依次调用
   Function，并立即清空函数闭包。None 模式另用 task graph；
   本次没有把 task graph 的所有依赖和跨 pipe 顺序视为已经证明。
6. `:1429-1479` 的 BeginCleanup 只登记 pending object；
   `:1314-1356` 的 FlushRenderingCommands 先取 pending 集合，再 BeginFence/Wait，
   然后删除取出的对象。FPendingCleanupObjects 析构实际执行 delete。
   这给出了正常清理协议的持活与 fence 尾部，仍依赖正确线程、队列和 batch 边界。
7. **Flush 在 `!GIsRHIInitialized` 时直接返回**，没有取集合或建立 fence。
   不能用 InitInstance 前的那次 flush 证明任意 pre-publication 工作已排空。
   StopRenderingThread 及其他 cleanup consumer 的完整调用约束也未被本次关闭。

ShaderCodeLibrary 的析构会 BeginReleaseResource、FlushRenderingCommands 后 Teardown；
SharedCode::ReleaseRHI 释放 library shader/preload 引用、调用基础 ReleaseRHI，
再清空 LibraryInstance。Launch 的正常关闭源顺序是停止 rendering thread，
ShutdownGlobalShaderMap，再 FShaderCodeLibrary::Shutdown（`:5148-5159`）。
reload/插件卸载/并发 map 替换及错误关闭还需各自调用者约束。
因此当前没有依据把 raw Resource capture 判成一个已确认 bug，
也没有把它的所有异步寿命宣布为安全。

## 授权决定与下一步

对已定位的 Launch eager 链，不增加 Construction 签名：
在已审 treatment 对应成功分支的源级顺序中，publication 后到真实
`RHICreateComputeShader`，沿既有 resource 提案
enroll 普通 Parent、首次受保护 RHI 访问、借用 Lease、
CarlaCreateComputeShader、已审 Ready getter、factory 与资源析构尾部。
最小就绪条件沿 `505c929` 的实际 Device Ready 判定；Lease 仍只是寿命保留。
它不授权 W backend 重入，也不允许回调 mint capability。
本次没有用一个新 bool、TLS、registry 或未初始化阶段替代该协议。

compute pipeline 另有真实 precache producer：
ShaderCompiler.cpp:4704-4806 收集 global compute shaders 后排队，
lambda 调用 GetRHIShaderBase，再调用 PrecacheComputePipelineState。
PipelineStateCache.cpp:3940-3999 支持同步或异步编译；既有 G treatment 在公共
precache 入口取得 Parent、传入 compile task，并分别结束 scheduling/consume。
本次核对了这些实际锚点，但没有证明 PrecacheComputePipelineStatesForGlobalShaders
的全部 caller 都在 publication 后，也没有执行 PSO 编译。

仍需具体后续来源，而不是扩展全局授权：

- pre-publication 的明确下一边是 RenderResource.cpp:128 调用的
  `FRHICommandListImmediate::InitializeImmediateContexts`；
  优先核对已知固定 `Runtime/RHI/Private/RHICommandList.cpp`
  （已有 proof pin 79966 B / `8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99`）
  是否定义该方法，再按其真实声明/实现提出下一精确路径，不扫 RHI 目录。
- 其后的 registry 虚调用需要目标功能清单中的具体 FRenderResource subclass。
  不能从三种 shader-map 类的空 InitRHI 排除所有启动插件/静态资源。
- native library 需要固定 IVulkanDynamicRHI/RHIShaderLibrary 的真实声明闭包；
  当前不静默读取这些额外头。
- 若日后定位到真正 pre-publication compute caller，必须先确定它在
  Device 哪个实际完成阶段执行、是否 inline、是否换线程，以及 Resource 与 code
  借用的尾部；只有这些事实足够时才提出最小 Construction/Parent 传播方案。
  当前绑定 creating thread 的 Construction 不能被塞进任意 render lambda。

## 身份与读取账

新增九个来源均先逐组件 no-follow stat/size，再完整读/hash，
读取结束复核内容及 metadata；收尾再核对一次，九个实际 Git blob 均匹配
UE HEAD `5502950e1644fc3863fbd7274150d36c7ff3523c` 的同路径。
这没有替换 dirty Pipeline；它最后仍为 139283 B /
`63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`。
下表路径均相对 Engine/Source/Runtime：

| 新来源 | Bytes | SHA256 |
| --- | ---: | --- |
| `RenderCore/Private/ShaderMap.cpp` | 29989 | `f14563156aee10ecfb1f4c8d2105359e9963da9371f669fc3468a0c1e1be13bb` |
| `RenderCore/Private/ShaderCodeArchive.cpp` | 94512 | `1edd6458b4ebf4d449563fce20f00008945ca4f5892b698719011263dc2e26cf` |
| `RenderCore/Public/ShaderCodeArchive.h` | 27288 | `c119dc3b1405426252184b53f654c811cc4f53241d66b623b54668d2d50a4091` |
| `RenderCore/Public/GlobalShader.h` | 18922 | `ff20cb114c704120b37ac8bef176eee93fc12cefcd01f81b059a5b832cda302c` |
| `RenderCore/Private/GlobalShader.cpp` | 27334 | `dcfc4f8d144253d325c673352ab3d5f0df6e8756f0f311ad36a6a1f01d496f55` |
| `RenderCore/Public/RenderingThread.h` | 23243 | `ba35e70355e044a5a0304e31ac1103d058be8146e0c1f7a009ed5f45bb9be485` |
| `RenderCore/Private/RenderingThread.cpp` | 58759 | `81641b4892332caa22ecee27860f07b28824b97600c666396f437dba4ab1da4f` |
| `Launch/Private/LaunchEngineLoop.cpp` | 230260 | `1f3908190c3ce0d3f2676a21c9dece081716a06fb0a74da7b78d4a1a8b371129` |
| `Engine/Private/ShaderCompiler/ShaderCompiler.cpp` | 219171 | `a415c6eeaf7ac7bc563c9b42270c2ea42bd4a4178d5c580d8eb1b5fd83692319` |

dev 均为 `66306`；inode、mtime_ns、ctime_ns（后两者相等）为精确整数，
不经 JavaScript 浮点数舍入：

```text
ShaderMap.cpp        8390493  1789280036102512653
ShaderCodeArchive.cpp 8390489  1789280036101512647
ShaderCodeArchive.h  8390584  1789280036105512670
GlobalShader.h       8390532  1789280036104510600
GlobalShader.cpp     8390454  1789280036099958303
RenderingThread.h    8390580  1789280036105512670
RenderingThread.cpp  8390485  1789280036100512642
LaunchEngineLoop.cpp 8158593  1791001982464835119
ShaderCompiler.cpp   8153713  1789827652217210585
```

主要语义范围：ShaderMap.cpp `105-260,311-392,426-456`；
ShaderCodeArchive.cpp `1-57,1341-1443,2307-2451`；
archive.h `353-440,617-709`；GlobalShader.h `154-241,270-325`；
GlobalShader.cpp `532-641,707-849`；RenderingThread.h
`64-88,132-165,219-253,295-404,433-506,565-630,657-719`；
RenderingThread.cpp `602-675,733-764,815-863,1011-1061,1307-1501,1514-1547`；
Launch `3274-3314,3380-3527,3896-3908,4412-4452,5148-5159,6943-6972`；
ShaderCompiler `4700-4820,4988-5131,5188-5356` 及具名 compile/cvar/caller 范围。
其他已批准来源的重复阅读范围保存在补充 ledger；完整 hash 不等于逐行语义审查。

四种累计口径分别保留：

- 冻结 B ledger：35 个既有输入 1589048 B；不修改或重建旧历史。
- 冻结六输出另计 71701 B，本轮新增九个引擎文本 729478 B；
  加本报告后累计去重文本为 51 个，源集合与原输出合计 2390227 B 加本报告，
  未超过获批 51 文件 / unique 4 MiB。
- 本 follow-up 的显式 ORIGINAL 完整读取（包含重复核对）依次为
  `1025605 -> 1274607 -> 1585699 -> 1623675 -> 2522537 -> 3026343 -> 3920986 B`，
  最后离 4 MiB 尚有 273318 B；不再添加 ORIGINAL 读取。
- 这不是全部历史物理 I/O：旧 checkpoint 的重复读取没有可恢复的完整累计；
  已读缓冲的查询/解析单独进行，不冒充新增 ORIGINAL 文件或重置旧集合。

新增 Private/ShaderCodeArchive.h 的 ENOENT 与此前 ShaderMapResource.cpp/.h、
Public/ShaderMap.h 的 ENOENT 均保留；没有自动替代或目录扫描。
Public archive header 是另一次明确授权后才读取。

## 实际验证与边界

本轮只执行固定读取、hash/metadata/Git blob 核对、缓存源码顺序断言和文档检查。
`/tmp/carla-bootstrap-source-assertions-20261205.json` 实际为
`SOURCE_GRAPH_PARTIAL_ASSERTIONS_PASS`，14 项断言，exit 0，断言本身新增
ORIGINAL 读取为 0。它核对上述正向调用/条件和 release/fence 顺序，
不构成完整 C++ 语义/宏求值、UE 编译或运行证明。
最终来源核对记录为 `/tmp/carla-bootstrap-final-source-verification-20261205.json`，
补充 metadata/ranges/I/O 账为 `/tmp/carla-bootstrap-ledger-20261205.json`；
对应 stat/anchor 原始输出均以 `/tmp/carla-bootstrap-` 前缀保留。

本轮没有运行 native/fixture 测试，没有把旧 6 methods PASS 重算为本轮结果；
没有新代码需要编译。默认 git diff/check 与文档本地链接检查适用于此次单文档提交。
没有执行 Docker、.NET、UE compiler/preprocessor/link、生成目标、
driver/GPU/runtime、网络安装或系统修改；没有 ORIGINAL/旧 build003/E5/catalog 写入。

冻结 B 的 source-readiness 修复、默认关闭和 unconditional enabled compile block
原样保留；C 的新 W/provider 及其依赖统一由 root 处理。
实际 target-wide 宏、ABI/PCH/DSO、package、完整 callback/registry/替换/关闭与同版
UE compile/link/runtime 均仍未验收，GPU/CARLA runtime 继续 PAUSED。
