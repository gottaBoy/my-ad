# Immediate context 与 command list 调用图独立局部审查

日期：2026-12-06。任务 `task_b544ae82611c` / `ctx_e80f9566f167`。
两份精确文档未发现具体 P1/P2/P3。它们共同支持下述条件化源码结论，
不构成新 API/code 候选，也不关闭完整 T8/T7、bootstrap 或 runtime。
GPU/CARLA 保持 PAUSED。

## 可以成立的结论

### 初始化位置不等于录制命令的执行位置

固定 ORIGINAL `VulkanRHI.cpp:911-924` 的 InitInstance 在
`!GIsRHIInitialized` 分支调用 Device->InitGPU；`:1146-1147`
再调用 InitPreRHIResources 并设置 GIsRHIInitialized。
外层 Init 的 stereo、memory/pool/log 尾部还在其后（:561-593）。
结合既有已审 lifecycle 成功路径，这个 InitPreRHIResources **调用点**
在完整 Init 返回及同代 publication 前；原引擎自身没有 G publication。
这没有把默认关闭 treatment 写成已经运行。

RenderResource.cpp:125-128 的实际先后为 Get、SCOPED_GPU_MASK、
InitializeImmediateContexts。CPP 的后续链确实是
InitializeImmediateContexts:1298-1327 → SwitchPipeline:392-398 →
Base ActivatePipelines:237-390 → Base EnqueueLambda。
检查了完整选中方法的分支与 lambda 正文，不是只认证四个函数名。

首份报告的“publication 前”必须按调用源位置理解；
第二份报告已明确收窄实际 getter 执行结论，二者不应合并成
“所有录制命令都在 publication 前执行”。

### 合法稳定 bypass 的同步分支

H 指 RHICommandList.h，CPP 指 RHICommandList.cpp。
Base 的具名 EnqueueLambda（H583-593）在 IsBottomOfPipe 为真时直接调用，
否则分配 TRHILambdaCommand；无名称重载 H595-599 显式转发到 Base。
ActivatePipelines 是 Base 成员，不能用派生类同名 overload 替代它。

H646-659 给出：
IsExecuting=bExecuting，Bottom=Bypass() || IsExecuting()，Top=!Bottom。
配合 CPP239 的 `IsTopOfPipe() || Bypass()` contract，
可得到下列局部条件，而不必执行或假造 Bypass 的定义：

| 条件/最小反例 | 实际局部结果 |
| --- | --- |
| GDynamicRHI为空 | CPP1322 不进入 SwitchPipeline，无此 getter 边 |
| ActivePipelines已为Graphics | CPP242-246 直接返回，不新建 lambda |
| 合法、predicate稳定、Bypass=true且需切换 | Base EnqueueLambda同步调用，执行位置是当前调用线程 |
| Bypass=false且bExecuting=false | Top为真，录制而不在此调用 getter |
| Bypass=false且bExecuting=true | 机械分支会inline，但ActivatePipelines contract不成立；不作为合法初始化/重入授权 |
| Graphics context slot已有值 | CPP312-318跳过getter，仍可执行后续mask/list设置 |

关闭 check 不会补足非法 bExecuting 分支的协议。
对于录制分支，CPP877-885 的 Translate 还可能先把已有 translate context
写入 slot，因此在录制点为空也不能推导 replay 必然重新取得 context。
当前没有该命令完整 submit/replay caller、prerequisite 和线程选择的证明。

Bypass 在 H702 只有声明；H5676 include 的 inl 未读取。
CPP1457-1512 的 LatchBypass 配置与 flush 路径不能替代该 getter 的定义，
也不证明本机实际 bypass 值。合法且稳定的条件不能删除。

### Get、构造状态与具体 getter

H5431-5442 的 Get 经过 IsInRenderingThread 的 check，再返回
GRHICommandList.CommandListImmediate；检查不切换线程。
predicate 本身及目标 DO_CHECK 未展开，不能从名字推断物理 render thread。

实际构造链 H4550-4560 → H3453-3455 → H2613-2615 → CPP135-145 →
H1358-1367 保留 bImmediate=true、初始 Current/InitialGPUMask=All。
H1210-1235 初始 contexts/raw aliases为空、bExecuting=false、
bAllowParallelTranslate=true、ActivePipelines=None。
这些是 fresh 构造状态，不是进入 callback 时从未被修改的保证。

AllowParallelTranslate（H461-497）在 PersistentState.bImmediate 为真时返回false。
因此在状态保留的 immediate 对象、合法稳定 bypass、需要填充Graphics空slot时，
CPP315-317 走 ::RHIGetDefaultContext。
DynamicRHI.h1426-1429 只转发 GDynamicRHI->RHIGetDefaultContext。
不能仅因同一函数另有 RHIGetCommandContext 分支，就称这里取得parallel context。
AsyncCompute 分支也不能因为名字含Compute被冒充本次Graphics入口。

VulkanDynamicRHI.h197-198 只确认两个 out-of-line final override 声明。
本轮未读取 native getter 定义、context具体setter/清理正文，
也未新增猜测路径或扫描。接口线程安全注释是契约，不是实现或实际线程通过证据。
所选局部方法没有直接 compute factory 调用；virtual/helper 的间接下游仍未知。

### closure、replay、mask不提供外部所有权

H361-380 的普通 TRHILambdaCommand 以值成员保存 Lambda，正常 ExecuteAndDestruct
先调用再显式析构。H426、565-579 把命令接入列表；
CPP400-431 设置bExecuting并遍历执行；CPP877-936复用/提取contexts、执行并删除列表。
这支持正常执行的 closure 尾部，不证明 fatal、不返回、非法并发或所有外部寿命。

WITH_RHI_BREADCRUMBS 下，稳定Top路径分配的Command随录制保存，
Bottom路径的LocalFixup在同步lambda返回前仍在。
这个配对依赖同一调用中的稳定predicate，不是跨模式切换/重入的全局证明。

H5001-5026 的 mask作用域仅保存命令列表引用和旧mask，随后恢复。
WITH_MGPU=false时宏为空；为真且新旧mask不同时，
H3254-3278按Bypass选择即时设置已有context或记录mask命令。
因此该scope可以早于 InitializeImmediateContexts 读取成员或记录工作，
但没有取得G/Device/context的拥有引用、Construction或Parent。
相邻extend-resource-lifetime helper不能自动加到这条链。
raw capture不是已确认UAF；正常closure析构也不是完整借用寿命安全证明。

## 对象与冻结范围

本工作区开始干净，HEAD保持
`c7249862ce7fae9167d2313f6f40c87fed4e25f8`，没有合作者历史或root。

| 精确提交/文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `5e1e9fc9e052752a147a968423ae260dd50d8cab` / `docs/carla-immediate-contexts-callgraph-20261205.md` | 15195 | `d3e91c89f7cc6c6a2d8997366454d60cdd12c3f7eb1229c1eee2900e74a70787` |
| `f28e98b9cc435bbb99ba6eb55888d154a27764b8` / `docs/carla-command-list-inline-callgraph-20261205.md` | 16815 | `af7155a472a973790c27702d03ba6b7734c468d254d392662d1f66997a17ccb4` |

Git对象确认前者父为aea079d，后者父为5e1e9fc，两个diff各只新增自己的报告。
505c929冻结六文件在505/aea/5e1/f28四个commit的blob对象均相同；
aea旧图在三个后继对象相同，5e1报告在f28中不变。本地链接指向的固定Git对象存在。
这些不是生产实现或新target宏的验证；旧T9/首图独审不改。

## 读取账

六路径先逐组件no-follow stat/open并核对已知完整metadata，总大小自行复算为
**79966+197847+24591+67725+18988+88265=477382 B**，低于512KiB。
全部预检完成才读取正文。前后FD、叶子和祖先绑定无漂移，六份SHA均匹配。

| Runtime相对路径 | Bytes | SHA256 | 本轮正文来源 |
| --- | ---: | --- | --- |
| `RHI/Private/RHICommandList.cpp` | 79966 | `8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99` | ORIGINAL一次 |
| `RHI/Public/RHICommandList.h` | 197847 | `0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06` | ORIGINAL一次 |
| `VulkanRHI/Public/VulkanDynamicRHI.h` | 24591 | `05628e683a745a39cd6910dd797ed87cb5c1f0a4687f8d73de114d01ec4bfde1` | ORIGINAL一次 |
| `RHI/Public/DynamicRHI.h` | 67725 | `9e47fb56ce09392c6de43059439f90396bd912f994fb7af342c0d95f7bf1d2a9` | ORIGINAL一次 |
| `RenderCore/Private/RenderResource.cpp` | 18988 | `c7db3d363a50962e35d9db0f80df35b8be1c3f5c133f40213ae7d040b1f6dc14` | 前次独审可靠缓存 |
| `VulkanRHI/Private/VulkanRHI.cpp` | 88265 | `4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd` | ORIGINAL一次 |

RenderResource复用前先复核前次ledger SHA
`61a944f4603f3bc6f2d49d7273a75a421d4e7956e52ef1a332e8d3ef3f576ae5`，
再独立重hash其no-follow缓存；没有把缓存读冒充ORIGINAL复读。
本dispatch ORIGINAL最终 **458394 B**，低于1MiB；累计依次为
79966→277813→302404→370129→370129→458394。
前次本审查者14源任务的1072197 B仍保留；两次可计数读取合为1530591 B，
不重置历史，也不将这个跨任务和当成本dispatch限额。

本次其余输入读取：旧cache/ledger27534 B，analysis.json三读182334 B，
新缓存CPP/H复核277813 B，两报告Git正文两组64020 B，合计 **551701 B**，
低于2MiB。缓存源写477382 B、选段analysis生成60778 B另计；
即使保守合并这些缓存写量仍低于2MiB，不声称是物理磁盘I/O测量。
首次读取后从保留buffer生成选段，后续只分析缓存，未再次打开ORIGINAL正文。

本次独立ledger：
`/tmp/carla-context-review-20261206-taskb544-b774_vb9/read-ledger.json`，
SHA256 `dafbba09a97837557eca9ce259fa694388c7d20cf4174cf6ef1fb1e7be2fe42e`。
其中保留六条dev/ino/mode/uid/gid/nlink/size/mtime/ctime及来源。
这不等于全树、Git HEAD或未来不变性证明；没有读取UE Git对象/其他third_party。

作者历史继续分开：首份图显式累计4130100 B，后续头两读395694 B，
得到4525794 B；其声明5MiB上限下余717086 B。
后续dispatch ORIGINAL+Git+指定cache三项合为785541 B，768KiB下余891 B，
所列算术正确。这个分项不是全部旧物理I/O，报告已有UNKNOWN保留；
没有用本次新权限回填旧账或自行授予余额。

## 实际验证与边界

实际执行 `git status`、两份 `git show <commit>:<精确文档>`，
以及：

```sh
git show --format= --check 5e1e9fc9e052752a147a968423ae260dd50d8cab f28e98b9cc435bbb99ba6eb55888d154a27764b8
```

均退出0。固定Python标准库审查命令（`python3 -I -B -S -c`）执行：

- 六路径预检、五份ORIGINAL一次读、一个旧cache复核：
  `SIX_ORIGINAL_METADATA_PREFLIGHT_PASS`、
  `FIXED_SIX_SOURCE_AND_CACHE_IDENTITIES_PASS`，exit0。
- 三次仅分析已生成选段的显示命令，均exit0，不新增ORIGINAL读取。
- 报告identity/parent/changed-path/frozen-object/local-link检查、
  三个完整函数raw行段pin与历史预算算术：
  `REPORT_SCOPE_IDENTITIES_AND_ARITHMETIC_PASS`，exit0。
  InitializeImmediateContexts/SwitchPipeline/ActivatePipelines三段含LF的
  1026/330/4780 B身份均与报告一致。

本轮无失败命令；没有执行native、C++解析求值器或宏/线程运行验证。
函数身份和文本断言只作来源辅助，条件/作用域/重载/正常析构结论来自完整选中正文
的局部控制流检查。作者10/16项断言及原LF失败历史不是本轮方法数或运行证明。

只新增本独审报告；不改作者报告、实现/API、root、旧T9/首图报告、ORIGINAL、
dirty Pipeline、E5、catalog/registry。不读其他来源、不扫描目录。
无native/compiler/preprocessor/UE/link/Docker/.NET/SDK/NuGet/CARLA/RPC/GPU或系统操作，
14/41/82/38保持。Bypass定义、实际线程predicate、Vulkan getter/context最后清理、
完整registry/plugin/caller和间接compute factory仍未知；最终ABI/宏/DSO/
compile-link/runtime均未认证。
