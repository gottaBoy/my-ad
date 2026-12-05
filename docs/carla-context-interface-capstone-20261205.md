# 公共 Context 接口局部收口

日期：2026-12-05，本机 Track B，任务 `task_ba65fb6bec40` /
dispatch `ctx_6d0bc25b85e5`。工作区
`/home/my/orca/workspaces/my-ad/carla-ue-compile-plan` 保持基点
`ea48a520ea2112f50da0e9b890c0e1752fd5754c`，没有合入新 main。
实际时钟 `2026-12-06T02:52:38+08:00` 对应太平洋时间
`2026-12-05T10:52:38-08:00`。

本轮闭合了所选 native Vulkan/default-context 分支的两个公共方法正文：
RHISetGPUMask 仅 ensure GPU0；SetExecutingCommandList 保存一个 raw command-list
指针，不增加引用、校验 caller authority 或延长寿命。
已定位的 breadcrumb reader 会解引用该指针。
核心 Execute/Translate 尾部没有显式清空它，但本轮没有证实 post-delete
解引用路径，不能把这件事升级为确认 UAF，也不能宣布完整寿命安全。

这是一份局部分支 capstone，只新增本报告。冻结 `505c929` 六文件与 ledger、
[aea079d](carla-compute-bootstrap-callgraph-20261205.md)、
[5e1e9fc](carla-immediate-contexts-callgraph-20261205.md)、
[f28e98b](carla-command-list-inline-callgraph-20261205.md)、
[64bcf68](carla-bypass-context-getters-callgraph-20261205.md)、
[ea48a52](carla-device-context-lifetime-callgraph-20261205.md)
旧报告均保持原字节。没有改生产 API、overlay、G/H/W/owner 或 root main。

## 唯一新增来源

```text
/home/my/workspace/autodrive/my-ad/third_party/unreal-engine/Engine/Source/Runtime/RHI/Public/RHIContext.h
regular, 34123 B
SHA256 16ea11b69cb8bd3b5ed12a6a5b347877735a1a260c7b92e9f1694929b9cd3d56
[dev,ino,size,mtime_ns,ctime_ns]
[66306,8390294,34123,1789280036093931053,1789280036093931053]
```

先逐组件 no-follow/stat 并核对固定 size/metadata，再以 O_NOFOLLOW 打开。
只完整首读和最后核验各一次；首末内容及读取前后 metadata 一致。
没有读取其他 ORIGINAL，也没有自动追 include。

首读与固定 UE `5502950e1644fc3863fbd7274150d36c7ff3523c`
同路径 Git blob 逐字节相同：

```text
Git blob object: 9124d8a08424d8aaf08849077cba9e21f2769f23
Git blob body: 34123 B
Git blob SHA256: 16ea11b69cb8bd3b5ed12a6a5b347877735a1a260c7b92e9f1694929b9cd3d56
```

实际命令均 exit 0：

```sh
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine cat-file -s 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/RHI/Public/RHIContext.h
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine cat-file blob 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/RHI/Public/RHIContext.h
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine rev-parse 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/RHI/Public/RHIContext.h
```

Git 正文只读取一次，最多接收 34124 B 检测超限，实际为 34123 B，独立计账。
没有用 Git 版本覆盖 ORIGINAL，也未将这份相等推广为整个引擎/目标 cohort 相等。

## 接口的实际行为

RHIContext.h `234` 定义 IRHIComputeContext；
`596` 的 IRHICommandContext 继承它。
以下是这份实际正文，不是测试 shim 的代替实现：

| 锚点 | 正文与含义 |
| --- | --- |
| `366-369` | RHISetGPUMask 只 `ensure(GPUMask == FRHIGPUMask::GPU0())`；没有保存 mask 或读取 Device |
| `371-374` | RHIGetGPUMask 返回 GPU0 |
| `496-498` | private 的 ExecutingCmdList 初始化为 nullptr |
| `502-506` | getter 仅 check 非空，然后返回 `*ExecutingCmdList` |
| `509-512` | virtual setter 仅把 InCmdList 赋给该字段；接受 nullptr，可用于显式清空，但本身不自动清空 |
| `514-519` | WITH_RHI_BREADCRUMBS 下声明 ShouldEmitBreadcrumbs |

字段的注释是「正在向此 context replay 的 command list」。
getter 的非空检查不检查对象仍存活、generation、线程、owner 或执行阶段。
setter 也不建立 Parent/Construction/resource lease。
这些是本函数体缺少的保证，不是对所有外围 caller 已有保护的否定。

本轮完整 hash 匹配的 VulkanContext.h 表明：
FVulkanCommandListContext 继承 IRHICommandContext，
FVulkanCommandListContextImmediate 再继承它；
这两个具体 native 类没有声明 RHISetGPUMask/SetExecutingCommandList override。
配套固定 VulkanRHI.cpp 也没有这两个定义。
因此所选具体 native Vulkan 对象使用上述 base 实现。

ENABLE_RHI_VALIDATION 分支在 RHIContext.h `455-475` 还允许 WrappingContext，
并区分 highest/lowest level context。实际 target 的宏、wrapper 返回对象和所有
validation override 没有由本轮认证，不能把 native 分支结论推广为全部 receiver。
ensure GPU0 也不等于已验证 FRHIGPUMask::All 在实际宏/配置中是什么值。

## Breadcrumb 的真实读取链

RHIContext.h `340-343` 在 WITH_RHI_BREADCRUMBS 下声明两个 pure virtual hook。
VulkanContext.h `78-79` 给出 final override；
VulkanRHI.cpp `1260-1317,1319-1355` 提供实际函数体，二者都调用
ShouldEmitBreadcrumbs，后续按各自宏/状态进入 marker、dump 或 profiler 路径。

固定 RHICommandList.h 完整缓存的索引在 `1444` 找到真实表达式：

```cpp
return GetExecutingCommandList().CPUBreadcrumbState.bEmitBreadcrumbs;
```

因此存在实际的 command-list 成员读取，不再只看到一个 raw 字段。
本轮选定语义片段保留了此表达式/行号和声明，没有提取 ShouldEmitBreadcrumbs
完整函数壳；完整头文件缓存仍存在。下面记录的补充固定片段定位没有命中，
不把它写成完整函数提取成功。

已选路径的正向顺序为：

```text
ActivatePipelines 的 lambda
  -> Context->RHISetGPUMask(...)
  -> Context->SetExecutingCommandList(&ExecutingCmdList)
  -> 可选 breadcrumb fixup
     -> Begin/EndBreadcrumbGPU 的 lambda
        -> native RHIBegin/RHIEndBreadcrumbGPU
           -> ShouldEmitBreadcrumbs 的已定位 reader
```

RHICommandList.cpp `346-347` 的绑定在其后 breadcrumb fixup 之前。
RHICommandList.h `3184-3195,3211-3222` 的 hook 调用在各自 lambda 内。
在已定位的合法 replay 路径，command list 在这些命令执行时仍存活；
这是所选正向调用顺序，不是所有 marker/profiler/transitive sink 的完整证明。
宏关闭时该 breadcrumb 路径不编译，也不等于所有其他 getter caller 都不存在。

## Replay 结束时的已证与未证

RHICommandList.cpp `400-431` 的 Execute 先置 bExecuting=true，
遍历命令并调用 ExecuteAndDestruct。完整选中函数体中没有
SetExecutingCommandList(nullptr) 或配对恢复。

`877-936` 的 Translate 会补入 context、执行 CmdList，
把用过的 contexts 留在 translate state，再 `delete CmdList`。
这个完整尾部也没有显式解除绑定。
本轮完整 hash 匹配的整个 79966 B 核心 CPP 中，
唯一出现的 SetExecutingCommandList 调用是 `347` 的非空绑定。
这只限定该文件的显式调用，不排除其他 TU、虚拟 override 或用户命令做额外动作。

所以可以证明：在没有其他 setter 调用、且 native context 继续存活的所选普通路径，
核心尾部本身不会结束最后一次绑定，字段可能继续保存已删除 command list 的地址。
保存这个值本身不等于已经解引用。
当前已定位的 breadcrumb 读取在 replay 内；尚未建立一个实际 post-delete reader
从该地址继续读取的调用链，因此没有确认 UAF，也没有确认必须立即修的生产缺陷。

具体剩余边不是泛指全引擎：
`FTranslateState::Finalize`（同一 CPP `938-959`）在后续任务中把保存的 contexts
交给 `GDynamicRHI->RHIFinalizeContext(...)`。
其选定平台实现及可能的 wrapping override 是否在 replay 后读取当前 command-list
绑定，本轮没有正文证明。已有
`Engine/Source/Runtime/VulkanRHI/Public/VulkanDynamicRHI.h:199`
是该 final override 的声明来源；具体定义路径未定位，不能猜文件或扫描整个模块。
这阻止的是「post-replay 绑定尾部安全」验收，不影响前面已定位的赋值/删除顺序。

也不能把 RHI 生命周期 lease 当作 command-list 对象的拥有引用。
前者保护 RHI/Device 的 owner/generation；这里的字段指向另一种、会被 Translate
删除的对象。要解决返回寿命，必须分别满足 Device/context 不销毁和 command-list
绑定只在合法阶段被读取，不能用一个 ready bool 或新 TLS 抹平两者。

## 与 Bootstrap 的关系

此前固定局部顺序保持：Device InitGPU 的成功阶段到 Ready 后，
InitPreRHIResources 初始化 contexts，再完成 Init 尾部及提案 publication。
合法稳定 bypass 需要空 context 时同步走 default getter；
录制路径在此保存命令，实际 replay 阶段/线程依赖 submit/模式/prerequisite。
Device::GetImmediateContext 的字段建立点、别名和 Destroy 删除点见前报告，
本轮没有复读这些 ORIGINAL 或改动已审阶段策略。

本轮两个公共方法只做所述 mask 检查和 pointer bookkeeping，
没有提供新的 compute factory 证据。
pre-publication 的确切 compute shader/pipeline producer 仍未闭合；
不能先扩 Construction、让 callback/backend mint authority、
新造全局 bool/TLS，或把尚未枚举的 registry/plugin 声称为全部安全。
原有 Closing/Failed 中合法最后清理与新 admission 的区别仍要保留；
GIsRHIInitialized=false 不能抹去 Device 尚在的合法清理尾部。

## 缓存、账目与实际检查

新缓存为
`/tmp/carla-context-interface-20261205-zn8fu9ex/RHIContext.h`，
完整 hash 匹配首读。
本轮只使用下面五份固定旧源缓存，均完整 hash 和读取前后 metadata 匹配：

| 旧缓存 | Bytes / SHA256 |
| --- | --- |
| RHICommandList.cpp | 79966 / `8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99` |
| RHICommandList.h | 197847 / `0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06` |
| VulkanRHI.cpp | 88265 / `4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd` |
| VulkanContext.h | 15355 / `4885b50ff1226fa96965266dc05d2105b10d08339af65fc797cbb23fe796ca26` |
| RHICommandList.inl | 6905 / `4ecbdaf1308b5f4b1e4e53a74a688def7876de6ac158790ed001f44359e0a26f` |

确切路径/metadata 在
`/tmp/carla-context-interface-cache-analysis-20261205.json`。
此外对同一 command-header 缓存只补读 offset 45000、4878 B，
片段 SHA256 为
`aa5652cc156c1bbe555cefdc0191eb8343ce58c469231f38183e6a020f159cd7`。
已知 reader anchor 没有落入该片段，`anchor_found=false`，
没有猜行号、重试、读完整头第二遍或扩大预算。
这项定位未完成，命令本身 exit 0；旧缓存额度至此用满后停止源缓存读取。

| 口径 | 本轮与累计 |
| --- | --- |
| 旧显式 ORIGINAL | 4911350 B，保留 |
| 新 header 首末两读 | 68246 B |
| 最终显式 ORIGINAL | **4979596 B** |
| ORIGINAL 5 MiB 上限 | 5242880 B，余 **263284 B**，不授权其他来源 |
| 独立 Git blob | 34123 B，一次 |
| 本 dispatch ORIGINAL + Git | 102369 B |
| 五旧缓存完整读取 | 388338 B |
| 补充旧缓存片段 | 4878 B |
| 旧可靠源缓存累计 | **393216 B**，等于获批 384 KiB，不再读取 |
| 新源缓存 | 34123 B |
| 全部 engine 正文 | **529708 B**，小于 1 MiB |
| unique 文本 | 旧 59 + 新 header + 本报告 = **61**；unique 4 MiB 不变 |

本报告以外 unique 内容为 2776654+34123 = 2810777 B，
最终 size 和总量由文档验收记录。
旧历史重复 I/O UNKNOWN 保留，派生 JSON 解析不冒充再次打开 ORIGINAL；
未测量的工具内部/磁盘物理 I/O 不伪称已恢复。
历史 ENOENT、dirty Pipeline 和旧报告中的失败观察均不重置。

仓库参考只读了现有
[Python suite](../tests/test_carla_compute_entry.py)
（10218 B / `ab58aefb79deafc20715e92ae1e2ad26effb48d1af07bfc13e3fa42e0ff51e07`）
和 [fixture](../tests/carla_compute_entry_fixture.cpp)
（15933 B / `877ac217b9998f2518834b79f7fe7d2b286f087e58c21368a89717bf204f2452`），
本次参考输入 26151 B，另计于 1 MiB repo 参考额度。
没有运行其 import、native_command、编译或测试。
已有 suite 的 Ready/Failed 最后清理、early/foreign/stale/wrong-thread、
worker/fallback 用例不能自动代表本轮 replay-binding 组合已通过。

主要新语义范围为 RHIContext.h
`234-242,340-374,455-528,596-605`；
固定旧 CPP `237-431,667-706,877-1010,1180-1327`、
command header `3118-3228` 与 reader 索引 `1444`、
Vulkan CPP `1260-1355,1652-1655`、
Vulkan header `23-37,76-84,197-225,300-304`、inl `16-34`。
完整 hash 不等于逐行语义审查。

| 实际检查/生成输出 | Exit / 结果 |
| --- | --- |
| `python3 -B -c` no-follow 首读/Git 比较；`/tmp/carla-context-interface-first-20261205.json` | 0，CONTEXT_INTERFACE_FIRST_ORIGINAL_AND_GIT_PASS |
| 六份源缓存身份和选定片段；`/tmp/carla-context-interface-cache-analysis-20261205.json` | 0，CONTEXT_INTERFACE_CACHE_IDENTITIES_AND_SECTIONS_PASS |
| 固定 reader 片段；`/tmp/carla-context-interface-reader-chunk-20261205.json` | 0，anchor 未命中，未当作完整函数提取通过 |
| 最后完整核验；`/tmp/carla-context-interface-final-20261205.json` | 0，CONTEXT_INTERFACE_FINAL_ORIGINAL_PRESERVED |
| 仓库参考读取；`/tmp/carla-context-interface-repo-reference-20261205.json` | 0，READ_ONLY，未执行 native helper |
| 生成 JSON 的文本断言；`/tmp/carla-context-interface-assertions-20261205.json` | 0，CONTEXT_INTERFACE_PARTIAL_TEXT_ASSERTIONS_PASS，24 项 |
| 第一次文档验收；`/tmp/carla-context-interface-document-verification-20261205.json` | 1，第 17 行断言把 Markdown 分隔行算入验收项；stdout 为空 |
| 文档计数诊断；`/tmp/carla-context-interface-document-diagnostic-20261205.json` | 0，确认实际为 4 项；不重读引擎来源 |
| 修正后的文档验收；`/tmp/carla-context-interface-document-final-20261205.json` | 0，排除分隔行，确认 4 项局部验收和 2 条 TODO |

完整内联参数保留在本 dispatch tool-call，没有新增脚本。
24 项断言只检查选定正文事实，没有 C++/宏求值、线程观测或运行成功含义。
第一次文档验收已完成冻结六文件、五旧报告的逐字节比较及来源断言，
随后才在表格行数断言失败，顺序可从原命令与第 17 行错误核对。
修正检查只读本报告和既有 receipt，并核对 Git 提交树身份和仅此文件变更，
没有重复读冻结文件正文；不把整条首轮命令改写为通过。
收尾只执行默认 git diff/staged/show whitespace、本地链接/预算、
冻结六文件与五旧报告字节检查；最终 size/SHA/退出由验收 receipt 和交付消息固定。
只提交本报告，缓存/receipts 不提交。

没有 native/compiler/preprocessor/UE/link/UBT/UHT/runtime、
Docker/.NET/SDK/NuGet、driver/GPU、网络安装或系统修改；
没有 ORIGINAL/CARLA/dirty Pipeline、旧 build003/E5/used inputs/receipt、
catalog、root Makefile/TODO/contract 或生产 API 写入。
14/41/82/38、默认关闭、unconditional enabled compile block 及 runtime PAUSED 不变。

## 局部验收表

| 验收项 | 本轮结论 |
| --- | --- |
| 所选 bootstrap/default-context 源级顺序 | SOURCE PASS：初始化、getter、mask、binding、replay 内 breadcrumb 的顺序有实际正文；不等于实际分支/目标运行 |
| Native 两公共方法及 caller 前提 | SOURCE PASS / LIMITED：base 正文与 native 继承已闭合；实际宏/wrapper、模式、同 owner/generation/阶段与线程前提仍未实测或全枚举 |
| 返回与 replay-binding 寿命 | OPEN：Device/context 保护和 command-list 绑定是两种寿命；核心尾部无显式 reset，post-replay 虚拟消费者未闭合 |
| 必须修的新缺陷、compute factory、全 T8 | 未确认新 UAF 或必须立即修的生产缺陷；也没有完整安全证明或确切 pre-publication compute factory，registry/plugin/最终 cohort/全 T8 继续 OPEN |

## 下一实施与验证 TODO

1. 在另行授权的既有 bounded native harness 中新增一个实际组合 case：
   先限定读取当前缓存 RHICommandList.h `1436-1452` 窗口，
   提取其中真实闭合的 ShouldEmitBreadcrumbs 函数壳；窗口不足则保留结果，不自动扩读。
   组合本轮 getter/setter 与真实 Execute/Translate 片段、typed fake leaves，
   记录 bind、replay 内合法读取、command-list 析构及是否出现解除/恢复绑定。
   不解引用已经删除的地址，不用 toy stage counter 代替实际方法；
   复用现有 suite 的正常/无异常无 RTTI模式和 admission 负例边界，
   不把现有用例数量当成新组合 PASS。本任务未运行这些验证。
2. 在决定生产接口前，先固定 `RHICommandList.cpp:938-959` 的
   RHIFinalizeContext 虚拟 outbound call 对应的具体平台/必要 wrapping 实现：
   已知声明来源为 `Engine/Source/Runtime/VulkanRHI/Public/VulkanDynamicRHI.h:199`，
   定义路径尚未定位，应由协调者提供精确路径后再授预算。
   它直接阻止 post-replay reader 验收。
   只有消费者 contract 明确后，才评审是否用现有 setter 在 Execute/Translate
   加成对解除/恢复，或确实需要另一个对象保留尾部；当前事实不足以落地 authority API。
   不先扩 Construction、不造 bool/TLS、不以此开放 compute/runtime。
