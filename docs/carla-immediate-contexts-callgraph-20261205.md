# Immediate context 的 pre-publication 调用边续查

日期：2026-12-05，本机 Track B；任务 `task_3d095e6b9bbf`，
dispatch `ctx_6860c6d1868f`。工作区为
`/home/my/orca/workspaces/my-ad/carla-ue-compile-plan`，基点保持
`aea079d9fec4d1fbb4afcb3de44cc0b89b052f64`，没有合入新 main。
实际一次时钟观察为 `2026-12-06T01:22:43+08:00`，
即美国太平洋时间 `2026-12-05T09:22:43-08:00`。

这次把已定位的 `RenderResource.cpp:128` 调用继续追到真实 context 取得分支：
`InitializeImmediateContexts -> SwitchPipeline -> ActivatePipelines -> EnqueueLambda`，
再到两个 RHI virtual getter 及 context 设置尾部。它确实处于所选初始化路径的
publication 前，但本次没有证明它到达 compute shader 或 pipeline factory。
Vulkan 头文件只给出 getter override 声明，没有给出函数体。
因此不据此扩展 Construction、改接口或宣布 bootstrap 已支持。

这里只新增这份中文报告。冻结的 `505c929` 六文件、原 ledger 与
[前一调用图报告](carla-compute-bootstrap-callgraph-20261205.md) 保持原样。
前一报告为 18081 B，SHA256
`c801283e2501c816a4bbc7377938cef679e17a607c1be0e139d6423e90102bb0`。
本次没有修改 G/H/W/owner、生产 overlay/checker、catalog 或 root main。

## 所处初始化阶段

固定源 cohort 沿用已核对的 UE
`5502950e1644fc3863fbd7274150d36c7ff3523c`。
本次新增读取的完整内容身份见后表，没有替换 ORIGINAL。

前一报告和
[已审 lifecycle 记录](carla-initgpu-lifecycle-implementation-20261205.md)
给出的局部顺序是：

1. `VulkanRHI.cpp:911-924` 调用 Device InitGPU；已审 lifecycle treatment
   根据真实完成阶段进入 Device Ready。
2. `VulkanRHI.cpp:1146-1147` 调用 InitPreRHIResources，随后设置
   GIsRHIInitialized。Init 的 stereo、texture pool、memory/log 尾部还要继续。
3. 已审 treatment 只在完整 Init 成功返回后发布同一代 Construction。
   所以本次追踪的函数调用发生在 publication 前；原引擎自身没有 G publication。

这说明的是调用源位置及已审默认关闭 treatment 的顺序，没有证明实际执行。
Device 在进入 callback 前为 Ready，也不自动证明任意 getter/虚调用的全部
最小依赖、线程和返回寿命都满足。此前的 normal Launch eager shader 链位于
RHIInit 返回后，不能代替本次 context 边的证明。

## 实际函数体与首次访问

所有下列新 CPP 行号来自固定
`Engine/Source/Runtime/RHI/Private/RHICommandList.cpp` 的保留缓存。
`RenderResource.cpp:123-142` 的已保留正文先取得
`FRHICommandListImmediate::Get()`，建立 `SCOPED_GPU_MASK`，
然后在 `:128` 调用 InitializeImmediateContexts，再遍历 Pre/Default registry。
Get 和该宏在此之前的内部访问没有由本次打开的 CPP 闭合；
不能把下面的方法内访问说成整条启动链的首次访问。

| 锚点 | 实际正文行为 | 能证明的边界 |
| --- | --- | --- |
| `:1298-1303` | 两个 `check(Contexts[Graphics/AsyncCompute] == nullptr)`，再调用 Bypass | 方法文本最先出现的对象成员读取表达式是两个 context slot；没有求值目标宏，不能保证 check 在实际配置中执行 |
| `:1305-1317` | 仅在 Bypass 分支、相应宏开启时，从 GRHICommandList 复制 breadcrumb/stat 字段到当前对象 | 这是正文中可见的显式 global 读取；Bypass 本身更早，定义未读，故不宣布它是绝对首次 global 读取 |
| `:1320-1326` | GDynamicRHI 非空才 `SwitchPipeline(Graphics)`；注释允许在 RHI 尚未初始化时调用并保留空 contexts | 非空检查不证明 GIsRHIInitialized、Device Ready 或对象寿命授权 |
| `:392-398` | 检查单 pipeline/None，保存 ActivePipelines，调用 ActivatePipelines，返回旧值 | 这是状态切换入口，没有 compute factory 调用 |
| `:237-278` | 检查 IsTopOfPipe 或 Bypass、AllowedPipelines；若 ActivePipelines 已相同则直接返回；否则更新状态和可选 breadcrumb command | 不是每次调用都进入 context getter；辅助方法和初态定义仍未闭合 |
| `:280-390` | EnqueueLambda 捕获 NewPipelines、bSinglePipeline 及可选 Command；实际 context 获取与后续使用发生在 lambda 内 | 调度点的 GDynamicRHI 非空不等于 lambda 执行时的寿命证明；inline/记录执行语义未知 |

局部调用图如下。虚线没有被当成已闭合调用边：

```text
InitPreRHIResources                              [publication 前]
  -> InitializeImmediateContexts
     -> GDynamicRHI 非空时 SwitchPipeline(Graphics)
        -> ActivatePipelines
           -> 状态已相同：返回
           -> EnqueueLambda
              -> Graphics context 为空时：
                 AllowParallelTranslate()
                   ? GDynamicRHI->RHIGetCommandContext(Graphics, All)
                   : ::RHIGetDefaultContext()
                       -> GDynamicRHI->RHIGetDefaultContext()
              -> Context->RHISetGPUMask(...)
              -> Context->SetExecutingCommandList(...)
              -> 可选 breadcrumb begin/end
                   ... getter 的 Vulkan 函数体、context 下游尚未闭合
```

## Getter、分支与尾部

`ActivatePipelines:310-325` 的 Graphics 分支只在对应 Context 为空时取 context。
单 pipeline 情形随后把同一指针写入 GraphicsContext 和 ComputeContext。
字段类型或名字中的 Compute 不等于创建 compute shader/pipeline。
此次入口明确传 Graphics；同一函数 `:328-341` 的 AsyncCompute case
是另一分支，不能据其存在说本次初始化选择了它。

默认分支的全局 wrapper 已在旧缓存中：
`DynamicRHI.h:1426-1429` 直接转发到
`GDynamicRHI->RHIGetDefaultContext()`。
同一头 `:853` 与 `:862` 是两个纯虚声明；
对 RHIGetCommandContext 的注释要求平台实现对 parallel worker/render thread
调用线程安全。这是接口契约，不是本次实际线程或该实现已满足契约的证据。

此次获准重读的 `VulkanDynamicRHI.h:197-198` 确认：

```cpp
virtual class IRHICommandContext* RHIGetDefaultContext() final override;
virtual IRHIComputeContext* RHIGetCommandContext(ERHIPipeline Pipeline, FRHIGPUMask GPUMask) final override;
```

两者均为 out-of-line 声明。本次没有据此指定或读取一个猜测的实现文件。
先前历史记录中的 `Private/VulkanCommandList.cpp` 为 ENOENT，
不能把它当作本次 getter 的实现来源或自动改读别的同名路径。

lambda 在取得指针后 `:345-347` 调用 RHISetGPUMask、SetExecutingCommandList；
启用 breadcrumb 时 `:349-386` 还可沿 EndBreadcrumbGPU/BeginBreadcrumbGPU
调用下去。当前三个函数体没有直接调用 RHICreateComputeShader、
RHICreateComputePipelineState 或 PrecacheComputePipelineState。
这是已完整选中函数体的局部事实，不能排除上述 virtual/helper 的间接调用。
也没有把 Registry 的未枚举 subclass 推广成无 producer 证明。

InitializeImmediateContexts 自身没有直接线程断言；SwitchPipeline 也不直接
创建线程。真正的执行位置可能由 EnqueueLambda 决定。没有读取
EnqueueLambda、Bypass、IsTopOfPipe、AllowParallelTranslate 和构造初态定义，
所以本次不能判定这个启动点必然 inline，或必然在哪个线程执行 lambda。

同样，看到 context 返回并被保存在命令列表中，不能证明返回尾部有引用持有、
关闭同步或 generation 保护。这三个正文的 capture 没有显式 Construction/Parent；
整个引擎外围协议和 context 清理尾部尚未闭合，故没有据此确认 UAF，
也没有用临时 enroll 后返回 raw pointer 的办法宣称安全。

## 精确后续边界

下一确定来源为
`Engine/Source/Runtime/RHI/Public/RHICommandList.h`，本次只获准逐组件
no-follow/stat。它是 regular file，197847 B，正文没有打开，
SHA 未计算，也不把 metadata 当成内容身份。需要的语义是
EnqueueLambda、Bypass、IsTopOfPipe、AllowParallelTranslate、
immediate command list 构造初态，以及 Get/相关作用域 helper 的实际定义。
当前没有这些定义的行号，因此不捏造范围。

它的一次完整读取已超过剩余 64204 B；本次不会为了定位行号而先 rg 全头，
也不会借新 dispatch 重置累计账。若继续，需要另行确定固定语义片段和预算，
或由已有可靠缓存提供带身份的片段；当前没有这样的授权。

另一个精确 frontier 是上述两个 Vulkan override 的定义及其返回 context 的
实际 RHISetGPUMask、SetExecutingCommandList/breadcrumb 下游。
本次已知声明路径和行号，但未确定函数体所在路径、大小与初始化前置阶段，
所以不自动扫描 VulkanRHI 或提出无来源的实现文件读请求。
这两处闭合后，才可能判断是否需要 context 寿命协议，以及是否真的到达
pre-publication compute factory；现有证据不支持扩大 Construction API。

## 身份、metadata 与累计账

下表 metadata 顺序为
`[dev, ino, size, mtime_ns, ctime_ns]`，均按整数保留。
路径前缀为 ORIGINAL 的 `Engine/Source/Runtime/`。

| 来源与本次权限 | Bytes | SHA256 / metadata |
| --- | ---: | --- |
| `RHI/Private/RHICommandList.cpp`，新增完整两读，cap 80 KiB | 79966 | `8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99`；`[66306,8390252,79966,1789280036091512591,1789280036091512591]` |
| `VulkanRHI/Public/VulkanDynamicRHI.h`，既有集合内追加获准两读 | 24591 | `05628e683a745a39cd6910dd797ed87cb5c1f0a4687f8d73de114d01ec4bfde1`；`[66306,8393806,24591,1789280036213972318,1789280036213972318]` |
| `RHI/Public/RHICommandList.h`，仅 no-follow/stat，mode `0o100664` | 197847 | SHA 未读；`[66306,8390291,197847,1789280036093931053,1789280036093931053]` |

CPP 的首读和最终核验一致；Vulkan 头首读/最后核验的 hash 和读取前后 metadata
也全部一致。后者的最终 receipt 为 `VULKAN_HEADER_ORIGINAL_PRESERVED`。
这是两份获准来源在这些观察点的保留证据，不是全树不变证明。
ORIGINAL dirty Pipeline 的旧 139283 B / `63500c0b...0952` 观察仅沿用历史，
本次未再次读取它，也未声称新增了当前全树核验。

新增 CPP 语义范围为 `1-69,237-398,1285-1327`；
Vulkan 头重点范围 `190-212`；旧 DynamicRHI.h 缓存补充范围为
`840-872,1420-1432`，其完整缓存仍匹配冻结身份
67725 B / `9e47fb56ce09392c6de43059439f90396bd912f994fb7af342c0d95f7bf1d2a9`。
完整 hash 不等于逐行语义审查。

原始行段包含末尾 LF 时的精确片段身份：

| CPP 函数与范围 | Bytes | SHA256 |
| --- | ---: | --- |
| InitializeImmediateContexts `1298-1327` | 1026 | `96c9cb83ff32a4e7d98b285242f4513d1026ccb9986d04be049a9bf400887154` |
| SwitchPipeline `392-398` | 330 | `334ea79cbbb277d88ebd2f5e268203a152046856791bbbd0b9cdd0b544749d43` |
| ActivatePipelines `237-390` | 4780 | `aa76384fca5b69573b9ad006240c07107e80c34976cde9b6f94ed9d6d6fb53bd` |

累计口径不重置：

- 上任务显式 ORIGINAL 累计为 3920986 B。
  CPP 两读增加 159932 B，得到 4080918 B；
  本次追加获准 Vulkan 头两读增加 49182 B，最终为 **4130100 B**。
  4 MiB 为 4194304 B，余 **64204 B**，该余额没有授权其他正文。
- 原冻结输入、六输出和前一 follow-up 的历史账保持；
  51 个去重文本增加这个 CPP 和本报告后上限为 53。
  Vulkan 头已在集合中，不重复增加 unique；stat-only 头不算读到正文。
  本报告以外的 unique 内容为 `2390227 + 18081 + 79966 = 2488274 B`；
  加本报告仍须由最终文档验收核对小于 unique 4 MiB。
- 从本次缓存整理的三条完整 Python 验证命令可精确计数
  `172282 + 79966 + 172282 = 424530 B` 缓存正文读取；
  ORIGINAL 新增为 0。缓存 sed 查询和更早重复物理 I/O
  没有完整测量，保留命令/范围与 UNKNOWN，不把这个小计冒充全部历史 I/O。
- 旧历史重复 ORIGINAL I/O 未知继续未知；先前 ShaderMapResource.cpp/.h、
  Public/ShaderMap.h、Private/ShaderCodeArchive.h 及其他历史 ENOENT 不消失。

## 实际验证、失败与交付边界

本次来源读取使用 `python3 -B -c` 内联标准库：
逐组件 `stat(..., follow_symlinks=False)`、
目录和获准正文 `os.open(..., O_NOFOLLOW)`、有界大小检查、
完整 hash/metadata 对比及缓存输出。完整内联参数保留在本 dispatch 的 tool-call；
没有新增可执行脚本。

| 实际命令/输出 | Exit / 结果 |
| --- | --- |
| 首次 CPP 读取和最后核验；`/tmp/carla-immediate-contexts-first-20261205.json`、`/tmp/carla-immediate-contexts-final-20261205.json` | 均 0，79966 B 内容和 metadata 一致 |
| 追加 stat/首读；`/tmp/carla-immediate-contexts-getter-first-20261205.json` | 0，`STAT_ONLY_AND_FIRST_VULKAN_READ_PASS` |
| 第一条缓存断言；stdout `/tmp/carla-immediate-contexts-analysis-final-20261205.json` | 1，首次片段 hash 断言失败，stdout 为空；在任何新增 ORIGINAL 读之前退出 |
| 缓存表示诊断；`/tmp/carla-immediate-contexts-body-hash-diagnostic-20261205.json` | 0，确认旧 hash 用换行连接并省略最后 LF，原始行段保留最后 LF |
| 修正后的缓存断言；`/tmp/carla-immediate-contexts-analysis-corrected-20261205.json` | 0，`IMMEDIATE_CONTEXT_SOURCE_ASSERTIONS_PARTIAL_PASS`，10 项文本断言 |
| 最后 Vulkan 头来源核验；`/tmp/carla-immediate-contexts-getter-final-20261205.json` | 0，`VULKAN_HEADER_ORIGINAL_PRESERVED`，累计 4130100 B |
| 对固定八个仓库 checker/patch 执行 `rg -n 'RHIGetDefaultContext|RHIGetCommandContext|InitializeImmediateContexts'` | 1，未匹配；没有将该结果用作引擎无调用证明 |

CPP 缓存在
`/tmp/carla-bootstrap-source-cache-20261205/RHICommandList.cpp`；
Vulkan 头缓存为
`/tmp/carla-immediate-contexts-20261205-wh5m249k/VulkanDynamicRHI.h`。
这些是本机可复核的临时证据，未提交到 Git，也不假定永久留存。
10 项断言只核对选中正文顺序、分支和声明，没有解析完整 C++、求值宏或运行引擎。
第一次表示断言失败保留为历史，没有把修正后的通过倒写成首轮成功。

文档收尾只进行默认 `git diff --check`、staged diff check、
本报告本地链接/内容检查和冻结文件的 Git 字节比较；
提交后再执行默认 `git show --format= --check HEAD`。
各命令的实际退出与最终报告 size/SHA 由交付消息及生成验收 receipt 固定，
没有在正文自嵌自身 hash。

没有运行 native fixture、GCC、UE compiler/preprocessor/link、UBT/UHT、
Docker/.NET/SDK/NuGet、driver/GPU/runtime 或网络安装；
没有 ORIGINAL/CARLA、旧 build003/E5/used snapshot/receipt、catalog、registry、
root Makefile/TODO/contract 修改。生产 14/41/82/38 既有边界不变。
默认关闭与 unconditional enabled compile block 保持；
bootstrap producer、实际 context 尾部、UE DSO/TLS/ABI/macros/最终 cohort
及整个 T8/runtime 仍未验收。
