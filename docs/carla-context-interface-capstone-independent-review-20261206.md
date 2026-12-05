# 公共 Context 接口 capstone 独立局部审查

日期：2026-12-06。任务 `task_083650ee6ca2` / `ctx_3b82c467410c`。
精确研究报告未发现具体 P1/P2/P3。
native base 接口、所选 replay 内 reader 和核心尾部未显式 reset 的限定结论有源码支持；
没有建立 post-delete reader，不能认证 UAF、必须修的生产缺陷或完整寿命安全。
完整 T7/T8/T9、source-to-binary 和真实 runtime 仍 OPEN，GPU/CARLA PAUSED。

## 完整 Reader 身份

已补齐作者只定位1444表达式、未提取完整函数壳的缺口。
来源为此前已认证并再次完整核对的197847 B缓存：

```text
RHI/Public/RHICommandList.h
SHA256 0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06
完整函数行段：1442-1445
Bytes：137，包含最后 LF
SHA256：e4af36bfd45cd8f9f55965d1f4daaa11968ee67c7f305f67181f284160322c61
外层条件：1437 的 #if WITH_RHI_BREADCRUMBS，1446 的 #endif
```

精确函数内容：

```cpp
inline bool IRHIComputeContext::ShouldEmitBreadcrumbs() const
{
	return GetExecutingCommandList().CPUBreadcrumbState.bEmitBreadcrumbs;
}
```

1433另有同名friend声明，它给予成员访问，不建立对象寿命。
作者4878 B窗口未命中不能作为函数不存在的证据；本次从完整已认证cache
定位实际inline定义，未重读ORIGINAL头文件或扩展include。
137 B成品位于本次缓存的`ShouldEmitBreadcrumbs-definition.txt`，
修正receipt SHA256为
`774d52375326298070966de270ab8d35909c3836cc7a387681f9127f7d6e14c6`。

## 接口与实际 Receiver

新RHIContext.h的完整相关方法支持报告描述：

- :366-369的virtual RHISetGPUMask仅ensure等于GPU0，不存mask或读取Device；
  :371-374返回GPU0。没有求值目标ensure宏或FRHIGPUMask::All的实际配置。
- :496-512初始化raw ExecutingCmdList=nullptr；getter只check非空后返回引用；
  setter仅赋指针，接受nullptr，没有AddRef、owner/generation或阶段保护。
  非空检查不能证明指向对象仍存活。
- :596的IRHICommandContext继承IRHIComputeContext。
  已认证VulkanContext.h:23、:300-304的两native类沿此继承，
  完整头没有这两个override名称；所选native对象使用base实现的结论成立。
- ENABLE_RHI_VALIDATION :455-475另有WrappingContext和highest/lowest选择；
  实际target宏、返回receiver和validation override未闭合。
  native分支的结论不能自动认证所有wrapping对象。

这是具体函数缺少哪些保证的源码事实，不否认外围可能已有保护。
本次不提出清空binding、延长所有权或变更G/H/W/Construction/API。

## Replay 顺序与寿命边界

RHICommandList.cpp完整ActivatePipelines:237-390在:346设置mask、
:347绑定当前ExecutingCmdList，之后才进行可选breadcrumb fixup。
RHICommandList.h:3171-3223的Begin/EndBreadcrumbGPU通过各自lambda调用context hook。
VulkanRHI.cpp:1260-1355的完整native hook在WITH_RHI_BREADCRUMBS下调用
ShouldEmitBreadcrumbs，再按marker/dump/profiler条件工作。
新完整reader确实解引用command list成员；不再只是保存raw地址的声明。

在所选合法replay期间，执行中的command list仍在；
宏、pipeline、模式和receiver前提不能省略，函数名或逻辑线程标签不是物理线程观测。
没有把所有marker/profiler/helper的传递sink扩为已证明范围。

完整Execute:400-431只置bExecuting并遍历ExecuteAndDestruct，
没有显式解绑；完整Translate:877-936补入已有contexts、执行、保存context，
最后delete CmdList，也没有显式解除或恢复binding。
对完整79966 B核心CPP的定点检索确认唯一SetExecutingCommandList出现于347。
这仅限定该文件的显式调用，不排除其他TU、用户命令、override或外围协议。

因此在没有其他setter且native context继续存活的条件下，
核心尾部可以留下已删除command list的地址。
保存地址不等于其后实际解引用；当前已定位reader在replay内，
没有具体post-delete读取调用链，故不确认UAF或必须立即修的生产bug。
反过来，不能据“只读在此处见过”宣布所有未来消费者安全。

完整Finalize:938-985将保存的contexts交给:959的RHIFinalizeContext虚调用，
随后记录平台command lists。其选定平台和必要wrapping消费者的正文未知，
仍是明确post-replay frontier；没有猜文件或沿include自动读取。
RHI/Device lease与会被Translate删除的command-list对象是两种寿命，
前者不能代替后者的拥有引用或合法绑定读取阶段。

此前关于Device/context删除先后、合法最后清理与新admission、
flag=false后的清理尾部、bypass同步与recorded执行阶段差异继续保留，
本轮不重读这些ORIGINAL或将局部SOURCE PASS升级为target宏/运行通过。

## 四项验收与两条 TODO

报告实际有四项局部验收，范围合理：
源码顺序SOURCE PASS、native方法SOURCE PASS/LIMITED，
返回/replay绑定寿命OPEN、未确认新缺陷/compute factory/全T8保持OPEN。
“PASS”明确是选定源码分支结论，不代表完整callback/registry/plugin或实际引擎通过。

两条TODO恰当。第一条的完整reader提取步骤已由本独审补齐，
但实际bounded native组合case尚未执行，不能借现有用例数量认证；
未来case应只在活对象上验证绑定/合法读取和析构观察，不解引用删除后的地址。
第二条先固定RHIFinalizeContext平台/必要wrapper消费者，再决定是否需要成对解除/
恢复或对象保留，避免从raw字段直接跳到未经证明的生产修复。
本次没有执行native harness、决定新API或提前完成这两条TODO。

## 精确对象与冻结范围

开始工作区干净，HEAD为
`dab0772f7c93ac6117846c7baf68948c82b98cf3`；没有merge作者/root。
被审对象：

```text
Commit 3c1996603f7fb8f32c1990f9975f37aed133fcb6
Parent ea48a520ea2112f50da0e9b890c0e1752fd5754c
docs/carla-context-interface-capstone-20261205.md
17499 B
SHA256 1af274c9476a87582a4b0c853d216ba243dd3144476c36daeda3102d698257f1
```

diff仅新增该报告；505c929冻结六文件与父/候选blob一致，
aea/5e1/f28/64/ea五份旧报告的父/候选blob一致；所有本地链接Git对象存在。
原dab0772、T9、CPU入口及所有旧独审未改。

## 来源、读取账与失败保留

唯一新ORIGINAL：

```text
Runtime/RHI/Public/RHIContext.h
34123 B / SHA256 16ea11b69cb8bd3b5ed12a6a5b347877735a1a260c7b92e9f1694929b9cd3d56
dev=66306 ino=8390294 mode=33204 uid=gid=1000 nlink=1
mtime_ns=ctime_ns=1789280036093931053
```

逐组件no-follow stat/open、固定metadata/尺寸检查后只完整读一次，
读取前后FD、叶子与祖先绑定核对；内容hash匹配。
本dispatch ORIGINAL **34123 B**，低于64KiB。
旧独审可计数原源1635104 B不重置，新增后为1669227 B；
不把跨任务累计冒充本dispatch额度或全部历史物理I/O。

第一条命令在完整缓存读取后假定ShouldEmitBreadcrumbs只出现一次，
实际有friend声明和inline定义两处，因此assert失败，**exit1**。
已读取的34123 B与384458 B旧cache/ledger全部计入，不能从失败账扣除。
没有再次读取ORIGINAL。

该次失败发生在缓存写入前，故后续从报告明确列出的固定
`/tmp/carla-context-interface-20261205-zn8fu9ex/RHIContext.h`
重新no-follow读取并以同一34123 B/SHA核验；这是author cache读取，
不是第二次ORIGINAL读取或新的source权限。
恢复命令还核验四个已审旧cache，共读取415556 B。

恢复定位器先命中friend声明，产生1433-1445/443 B的过宽片段；
其临时`CACHED_INTERFACE_AND_COMPLETE_READER_PASS`标签不作为完整函数验收。
随后仅从生成analysis.json（33515 B）选择1442-1445真实定义，
核对完整括号、末尾LF及1437/1446条件，得到前述137 B最终pin；
没有第二次重读完整header。这两项定位问题均保留，不倒写成首轮成功。

旧cache完整内容身份：

| 来源 | Bytes | SHA256 |
| --- | ---: | --- |
| RHICommandList.h | 197847 | `0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06` |
| RHICommandList.cpp | 79966 | `8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99` |
| VulkanRHI.cpp | 88265 | `4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd` |
| VulkanContext.h | 15355 | `4885b50ff1226fa96965266dc05d2105b10d08339af65fc797cbb23fe796ca26` |

本次repo/cache正文输入：失败命令384458 B、恢复415556 B、
analysis33515 B、最终core CPP/native header定位95321 B、
报告两读34998 B，共 **963848 B**，低于1MiB。
即使另保守计一份17499 B用于默认Git whitespace检查内部报告处理，
仍为981347 B。生成缓存/receipt是输出另计，不当作新ORIGINAL，
也不声称测量了Git内部/磁盘物理I/O。
不再读取来源以重复确认。

作者旧账4911350+68246=4979596 B、5MiB余263284 B；
五旧cache388338+4878=393216 B=384KiB；
engine分项102369+393216+34123=529708 B，所列算术正确。
作者更早I/O UNKNOWN及其文档计数exit1历史继续保留，不被本次结果覆盖。

## 实际命令与限制

`git show <精确commit>:<报告>`、`git show --format= --check 3c199660...`
及Git parent/diff/blob/link核对均exit0。
固定`python3 -I -B -S -c`来源/reader审查命令实际结果：

1. no-follow ORIGINAL一次读及旧cache核验后定位assert失败，exit1。
2. cache恢复核验及过宽提取，exit0；过宽片段不作验收。
3. 从派生analysis修正完整函数，`COMPLETE_READER_DEFINITION_CORRECTED_PASS`，exit0。
4. 精确对象、四验收/两TODO、冻结范围、核心单次绑定/无native override与预算算术，
   `CAPSTONE_OBJECT_SCOPE_AND_LIMITED_BINDING_CHECK_PASS`，exit0。

本轮无测试方法计数，无native/C++解析求值/宏/线程实测；
作者24项文本断言不算独立C++或运行证明。
完整选中方法及继承/调用顺序以固定正文作局部审查，
名称检索仅限定显式出现位置，不用未命中证明其他消费者不存在。

只新增本报告；不改root/作者/G/H/W/Construction/API、不清空binding。
未读其他ORIGINAL/third_party、dirtyPipeline、SDK/NuGet或未知callee，
无目录扫描/include扩展、native/UE/compiler/preprocessor/link/Docker/.NET/
CARLA/RPC/driver/GPU、网络安装或系统操作，14/41/82/38不变。
