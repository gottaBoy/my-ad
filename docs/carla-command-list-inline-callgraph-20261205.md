# Command list inline 条件与初始化调用边

日期：2026-12-05，本机 Track B，任务 `task_f8ff24e95824` /
dispatch `ctx_1bc4bbd62fce`。工作区
`/home/my/orca/workspaces/my-ad/carla-ue-compile-plan` 的基点保持
`5e1e9fc9e052752a147a968423ae260dd50d8cab`，没有合入新 main。
一次实际时钟观察为 `2026-12-06T01:44:06+08:00`，
对应太平洋时间 `2026-12-05T09:44:06-08:00`。

本轮闭合了 Base EnqueueLambda 的直接调用/录制条件、Get 的实际转发、
immediate 构造参数链、GPU-mask 作用域及 lambda 的正常 replay 析构尾部。
结论有所收窄：**在合法且模式稳定、需要填充空 context slot 的 bypass 路径，
context getter 同步发生在 InitPreRHIResources 的调用线程和 publication 前；
录制路径只在这里保存命令，
getter 的实际执行阶段、线程和是否需要再次取 context 仍需 replay 调用者约束。**
因此不能把所有录制工作的执行都叫作 pre-publication，也没有证明间接到达
compute shader/pipeline factory。

本轮只新增本报告。`505c929` 六输出及原 ledger、
[aea079d 调用图](carla-compute-bootstrap-callgraph-20261205.md)、
[5e1e9fc immediate-context 报告](carla-immediate-contexts-callgraph-20261205.md)
均冻结；不改 API、生产代码或作者旧报告。新头文件读取权限只用于下列固定来源，
没有继续追 include 闭包。

## 新来源身份与 Git 比较

唯一新增 ORIGINAL 正文：

```text
/home/my/workspace/autodrive/my-ad/third_party/unreal-engine/Engine/Source/Runtime/RHI/Public/RHICommandList.h
regular, 197847 B, cap 262144 B
SHA256 0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06
[dev, ino, size, mtime_ns, ctime_ns]
[66306,8390291,197847,1789280036093931053,1789280036093931053]
```

首读前逐组件 no-follow/stat，正文以 O_NOFOLLOW 打开；
首读与最后一次核验的完整 hash、读取前后 metadata 都一致。
首读还与固定 UE commit
`5502950e1644fc3863fbd7274150d36c7ff3523c` 同路径的 Git blob 逐字节比较：

```text
Git blob object: 3164591bd3d028861c93362c4e86d184c49869d7
Git blob body: 197847 B
Git blob SHA256: 0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06
Original == Git blob: true
```

使用的确切 Git metadata/body 命令为：

```sh
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine cat-file -s 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/RHI/Public/RHICommandList.h
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine cat-file blob 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/RHI/Public/RHICommandList.h
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine rev-parse 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/RHI/Public/RHICommandList.h
```

三者均 exit 0。blob 正文只读取一次，先核对 size，随后最多读取 197848 B
以检测超限，实际得到 197847 B；它独立计账，没有加进 ORIGINAL 累计。
没有用 Git 版本替换 ORIGINAL，也未读取 dirty Pipeline。

## Get、构造参数与初态

以下 H 行号为新头文件，CPP 行号沿用上轮已验证的
`RHI/Private/RHICommandList.cpp` 缓存。

| 锚点 | 实际正文 | 含义与限制 |
| --- | --- | --- |
| H `5431-5435` | Get 先 `check(IsInRenderingThread())`，再调用 Executor::GetImmediateCommandList | 检查没有切换线程；未展开该 predicate，也未求值 DO_CHECK，不能按函数名认定物理 render thread |
| H `5437-5442` | Executor getter 返回 `GRHICommandList.CommandListImmediate`；其自身 thread check 被注释 | 找到 upstream 的显式 global/member 读取；更早的 IsInRenderingThread 内部访问仍未知 |
| H `4550-4560` | immediate 构造传 `FRHIGPUMask::All(), true`，并按宏设置 breadcrumb/stat 初态 | 是实际构造体，不从类型名字推断 ready |
| H `3453-3455,2613-2615` | FRHICommandList、FRHIComputeCommandList 逐层传递同一 bImmediate | 没有在两个接口层把 true 改成 false |
| CPP `135-145` | Base 构造生成 FPersistentState(InGPUMask,bImmediate)，再复制到 PersistentState，CommandLink 指向 Root | 补齐参数到成员的真实边 |
| H `1358-1367` | FPersistentState 初始化 bImmediate、CurrentGPUMask、InitialGPUMask | fresh immediate 初态为 true/All/All |
| H `1210-1235` | context/raw alias 初始为空，bExecuting=false，bAllowParallelTranslate=true，ActivePipelines=None | fresh 初态不等于进入本次 InitPreRHIResources 时从未被修改 |

前一报告的顺序仍适用：所选 Vulkan InitInstance 完成 Device InitGPU，
在已审 lifecycle treatment 的成功路径中 Device 已到 Ready，再调用
InitPreRHIResources；之后才设置 GIsRHIInitialized、完成 Init 尾部并 publication。
这里是源码调用顺序，默认关闭 treatment 没有被实际执行。

## Inline 的确切条件

H `646-659` 的实际定义为：

```cpp
bool IsExecuting() const { return bExecuting; }
bool IsBottomOfPipe() const { return Bypass() || IsExecuting(); }
bool IsTopOfPipe() const { return !IsBottomOfPipe(); }
```

H `583-599` 的 **Base** EnqueueLambda 在 IsBottomOfPipe 为真时直接
`Lambda(*this)`，否则 ALLOC_COMMAND 一个
`TRHILambdaCommand<FRHICommandListBase,LAMBDA>`。
ActivatePipelines 是 Base 成员，其实际无名称重载再转发到该 Base 重载；
不能误用 FRHICommandList/FRHIComputeCommandList 的同名接口重载替代分析。

`Bypass()` 在 H `702` 只有声明。本头末尾 H `5676` 实际 include
`RHICommandList.inl`，本轮没有打开该下一候选，因而没有补齐 Bypass 的定义。
CPP 缓存 `1457-1512` 的 LatchBypass 有 command-line/cvar/thread 条件，
并可能经 ImmediateFlush 更新模式；这不足以替代缺失的 Bypass getter，
也没有观察本机实际参数、配置、宏或初始 latch 值。

结合上轮 CPP `237-398,1298-1327`，在同一次调用的 predicate 值稳定、
对象满足原有 contract 的条件下：

| 条件 | 这个调用点的行为 | 执行位置 |
| --- | --- | --- |
| GDynamicRHI 为空 | InitializeImmediateContexts 不调用 SwitchPipeline | 此边没有 context getter |
| ActivePipelines 已为 Graphics | ActivatePipelines 提前返回 | 此边没有新 lambda/getter |
| 要切换 pipeline，Bypass=true | EnqueueLambda 直接调用 lambda | 同一调用线程，仍在 InitPreRHIResources/所选 publication 前 |
| 要切换 pipeline，Bypass=false 且 bExecuting=false | 录制 lambda | 此处不执行 getter；实际阶段/线程取决于提交和 replay |
| Bypass=false 且 bExecuting=true | Base 分支机械上会 inline，但 ActivatePipelines 的 `IsTopOfPipe() \|\| Bypass()` contract 不成立 | 不把它列为合法初始化或重入授权；关闭 check 也不会补足协议 |

这张表没有假定每次调用都需要 getter。lambda 的 Graphics 分支还检查 Context
是否为空；已有 context 可直接复用。CPP `877-885` 的 Translate 还会把 translate
job 已有 Context 写入空 slot，因此录制命令在 replay 时也可能跳过 getter。

H `461-497` 的 AllowParallelTranslate 在 bAllowParallelTranslate=false、
PersistentState.bImmediate=true、lock fence、tracked access 或部分 bundle
条件下返回 false。真实 immediate 构造参数链证明其 bImmediate=true；
因此在这个状态保留的 immediate 对象/合法移交副本上，
Graphics 空 context 选择 `::RHIGetDefaultContext()`。
不能只因 Base 函数也有 RHIGetCommandContext 分支，就说该 immediate
同步路径调用了 parallel context getter。完整提交/重置协议未在本轮关闭，
故没有把任意未知 replay 对象无条件当成这份 immediate 状态。

对于 inline，能够确定的是「当前调用线程同步执行」及 Get 的实际 predicate 检查。
当前启动调用者是否在物理 game/render/RHI thread、IsInRenderingThread 在启动期
如何判定、Bypass 的有效值，没有用字符串断言或注释冒充实际线程观测。
对于录制路径，能确定的调用尾部见下节，具体 task 选择仍保留。

## 保存、Replay 与指针寿命

H `361-380` 的普通 TRHILambdaCommand 以值成员拥有 Lambda，构造时 forward；
ExecuteAndDestruct 先调用 Lambda，正常返回后显式执行 Lambda 析构。
H `426,565-579` 的 ALLOC_COMMAND/AllocCommand 从命令列表 MemManager 分配，
递增 NumCommands，并接入 Root/CommandLink。
这补齐了 closure 的正常保存与销毁边，没有凭 raw capture 直接判定 UAF。

CPP `400-431` 的 Execute 在遍历之前设置 bExecuting=true，
通过 iterator 调用每个命令的 ExecuteAndDestruct。
CPP `877-936` 的 Translate 先补入已有 contexts、重置 ActivePipelines，
执行 CmdList，再把使用过的 contexts 保存到 translate state，最后 delete CmdList。
CPP `507-559` 的 TaskPipe::Enqueue/Close 有任务链与 event；
本轮选中片段没有闭合 `EnqueueTranslateTask` 的完整 thread 选择正文、
该具体命令的 submit caller 和全部 prerequisite。
因此没有从 Execute 的 crash-context 线程标签或 TaskPipe 注释倒推实际执行线程。

在 WITH_RHI_BREADCRUMBS 分支，上轮实际 ActivatePipelines 会按 IsTopOfPipe
选择 MemManager 内的 Command 或栈上 LocalFixup。
现在可解释其局部配对：predicate 稳定时，Top 对应录制且保存分配的 Command；
Bottom 对应 inline，栈 LocalFixup 在同步 lambda 返回前仍在。
没有证明跨调用模式切换、非法并发或不返回的 fatal 路径也满足这个推导。

这些 closure/命令列表尾部不会自动拥有 GDynamicRHI、Device 或 native context。
普通 Lambda 的现有 capture 没有显式 Construction/Parent；
Get 返回的是 global 内对象的引用，FRHIScopedGPUMask 也只保存引用和旧 mask。
相邻的 ScopedExtendResourceLifetime 是另一个 helper，
不能把它的资源保留行为自动加到本调用链上。
现有证据没有证明 context 最后清理与 G 退休的完整互斥，也未确认实际 UAF。

## GPU Mask 作用域

H `5001-5026` 定义了实际 SCOPED_GPU_MASK：
WITH_MGPU 为真时构造 FRHIScopedGPUMask，否则宏为空。
构造先 GetGPUMask 保存旧值，再 SetGPUMask；析构恢复旧值。
GetGPUMask 在 H `711` 读取 PersistentState.CurrentGPUMask。

H `3254-3278` 的 SetGPUMask 只有新旧值不同时才更新。
WITH_MGPU 下，Bypass 为真就遍历 Contexts，仅对非空 Context 调 RHISetGPUMask；
否则录制 FRHICommandSetGPUMask。fresh All mask 与作用域要求的 All 相同时无变化。
本轮没有把 fresh 初态当作进入 callback 前未被修改的保证。

因此 InitPreRHIResources 的 context 初始化之前，可能已经有这个作用域的成员读取，
也可能有 mask 命令；不能再把 InitializeImmediateContexts 的 slot check
称为整条链的最早对象读取。恢复旧 mask 发生在整个作用域结束时，
也没有额外延长 RHI/context 的所有权。

## 未闭合的精确来源

下一固定来源候选是实际 include 指向的：

```text
/home/my/workspace/autodrive/my-ad/third_party/unreal-engine/Engine/Source/Runtime/RHI/Public/RHICommandList.inl
```

它的类型、大小、metadata、SHA 本轮均未观察；不声称 Bypass 定义已在该文件找到。
下一任务可先申请仅对此路径逐组件 no-follow/stat，
再据实际大小确定 Bypass/IsImmediate 等必要定义的固定正文预算；
不能因头文件有 include 就自动读正文或换路径。

Vulkan 两个 getter 的可靠现有证据仍是上轮
VulkanDynamicRHI.h `197-198` 的 final override 声明。
本轮没有新的、身份已匹配的实现正文可用，没有重扫缓存树、ORIGINAL 或插件目录。
getter 定义、返回 context 的具体设置/最终清理和最小 Device 依赖仍未闭合；
不猜实现文件，也不复活历史 ENOENT 的 VulkanCommandList.cpp。

本轮尚无新增证据证明该局部链间接进入 compute factory。
目标 registry/subclass/plugin、所有 caller、实际宏和最终 cohort 仍 OPEN。
没有据当前条件表提出 Construction/Parent/context API 改动。

## 累计账与实际检查

全部累计保留，不因新 dispatch 归零：

| 口径 | 本轮与累计 |
| --- | --- |
| 显式 ORIGINAL | 旧 4130100 B + 新头两读 395694 B = **4525794 B** |
| 经授权 ORIGINAL 上限 | 5 MiB = 5242880 B，余 **717086 B**；余额不授权其他正文 |
| Git blob 正文 | 独立一次 **197847 B**，不混入 ORIGINAL |
| 本 dispatch ORIGINAL + Git | **593541 B**，低于 768 KiB = 786432 B |
| 本 dispatch 固定源缓存读取 | 新头两个定点块 60000+70000 B；旧 CPP 前缀 62000 B；合计 **192000 B** |
| 以上三种正文合计 | **785541 B**，即使把上述缓存正文也合计，仍低于 786432 B，余 891 B；不再读源缓存 |
| unique 文本 | 旧 53 个 + 新头 + 本报告 = **55 个**；本报告以外为 2503469+197847 = **2701316 B**，加本报告仍由最终验收核对小于 unique 4 MiB |

旧重复物理 I/O、旧 checkpoint 未恢复的重复 ORIGINAL I/O 继续为 UNKNOWN；
生成 JSON 的展示/解析不冒充再次打开 ORIGINAL，且不拿本轮可计数值覆盖旧历史。
历史 ShaderMapResource.cpp/.h、ShaderMap.h、Private/ShaderCodeArchive.h、
VulkanCommandList.cpp 等 ENOENT 观察和 dirty Pipeline 旧身份原样保留。

新头缓存为
`/tmp/carla-command-list-inline-20261205-ar6bllze/RHICommandList.h`。
定点读取 byte offset `0/127847`、长度 `60000/70000`，
覆盖 `1-1743/3871-5676` 行，含部分边界行；
最后 ORIGINAL 核验又按各块 hash 比较一致。
其余必要 constructor/SetGPUMask 片段由最终完整核验已读缓冲生成，
没有第三次开 ORIGINAL 或额外读 Git blob。

旧 CPP 使用已在上任务完整验证的固定缓存
`/tmp/carla-bootstrap-source-cache-20261205/RHICommandList.cpp`，
历史完整 SHA 为
`8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99`。
本轮只读前 62000 B，SHA256
`141af4b3a2e75fb9624ea932452d5cc9959e3bf3616fdb689a5129e56dd75d76`，
覆盖 `1-1853`（末行可能不完整）；
前后缓存 metadata 为
`[66306,268446,79966,1796490918282528368,1796490918282528368]`。
其中上轮三个函数的 raw 片段 pin 全部匹配。
没有把这次前缀验证写成当前完整 CPP/cache 重 hash 或 ORIGINAL 复读。

主要新增语义锚点为 H
`361-380,426-431,461-497,565-599,646-711,1210-1235,1321-1369,2613-2642,3254-3278,3453-3494,4550-4574,5001-5026,5431-5442,5676`；
CPP 为
`135-162,237-431,507-591,707-791,877-961,1457-1512`。
完整 hash 不等于逐行语义审查。

| 实际检查/生成输出 | Exit 与结果 |
| --- | --- |
| `python3 -B -c` no-follow 首读、Git blob 比较；`/tmp/carla-command-list-inline-first-20261205.json` | 0，`COMMAND_LIST_HEADER_FIRST_READ_AND_GIT_BLOB_PASS` |
| 有界 `os.pread` 缓存分析；`/tmp/carla-command-list-inline-sections-20261205.json` | 0，`COMMAND_LIST_HEADER_CACHE_PARTIAL_SECTIONS` |
| 最后一次完整核验；`/tmp/carla-command-list-inline-final-20261205.json` | 0，`COMMAND_LIST_HEADER_FINAL_ORIGINAL_PRESERVED` |
| 固定 CPP 缓存前缀；`/tmp/carla-command-list-inline-cpp-cache-20261205.json` | 0，`PINNED_CPP_CACHE_PREFIX_ANALYSIS_PASS` |
| 仅解析上述生成 JSON 的文本检查；`/tmp/carla-command-list-inline-assertions-20261205.json` | 0，`COMMAND_LIST_INLINE_PARTIAL_TEXT_ASSERTIONS_PASS`，16 项 |

这些内联 Python 命令的完整参数在本 dispatch 的 tool-call 中保留，没有新增脚本。
本轮上述检查没有失败；一次 JSON 展示被输出上限截断，随后只展示选定的生成片段，
没有因此重新读取来源。上轮 LF 表示比较的 exit 1 历史留在原报告，不改写成通过。
16 项文本断言没有 C++ 求值、宏求值、线程观测或引擎执行含义。

文档收尾执行默认 `git diff --check`、`git diff --cached --check`、
冻结六文件和两份旧报告的字节比较、本地链接/预算检查，
提交后执行默认 `git show --format= --check HEAD`。
最终 size/SHA、实际退出及唯一提交路径由验收 receipt 和交付消息固定。
缓存、receipts 和大日志不提交 Git。

没有 native/UE/compiler/preprocessor/link、UBT/UHT、Docker/.NET、
SDK/NuGet、driver/GPU/runtime、网络安装或系统修改。
没有 ORIGINAL/CARLA、dirty Pipeline、旧 build003/E5/used inputs/receipt、
catalog、root Makefile/TODO/contract 或 G/H/W/owner/API 写入。
生产 14/41/82/38 预算不变，默认关闭与 unconditional enabled compile block 保留；
bootstrap、UE DSO/TLS/ABI/macros/最终 cohort 和整个 T8/runtime 继续未验收。
