# CARLA Bridge：下一轮多 Agent 实现清单

日期：2026-12-04，America/New_York。起点为 `091b90d`：ARM64 基线已生成，
原生 owner/admission 组件已验证，六文件 UE 提案未应用、未编译；
起始时最近一次完整兼容测试为349项通过。真实跨线程 bridge 仍未实现。
当前A/B/C合入后完整兼容检查为396项通过、无skip；后续G/W/V继续实现。

## 需要实现的事项

| 编号 | 实现项 | 本轮分工/状态 | 验收条件 |
| --- | --- | --- | --- |
| A | 正常 Shutdown、直接 Destroy、重复/并发关闭的清理协议 | REVIEWED_INTEGRATED | 独立审查通过，以`8337eae`合入；三阶段/粘滞失败已实现，直接Destroy先到仍明确拒绝 |
| B | debug callback 共享状态的并发修复与传递路径 | REVIEWED_INTEGRATED | `c61a918`、`0da43ec`已合入；格式修正后源字节不变，主工作区补丁检查通过，sink未知保持 |
| C | 真实 producer、父任务完成和 token 前对象寿命 | INTEGRATED_PARTIAL | 独立审查通过，以`1a86e26`合入；主工作区校验与20项测试通过，仍不证明全程序寿命 |
| D | 真实同步 worker 服务与原生准入组件接合 | DEPENDS_ON_A_B_C | 复用既有队列/快照/完成协议，不另造队列框架；真实结果与handle、消费、fallback及join完整 |
| E | 默认关闭的真实 UE 接入及独立副本编译 | DEPENDS_ON_D_AND_BUILD_EVIDENCE | 明确有效宏、共用头/include路径、同次源码/动作/产物身份，原始引擎不被写入 |
| F | GPU A/B/A 与 CARLA RPC/tick/传感器/正常退出 | PAUSED | 另行授权和维护窗口，实际无device loss/host故障，不能以CPU结果替代 |
| R | 独立审查、集成验证、学习记录、提交推送 | COORDINATOR | 实际实现交独立review；失败修正与回归保留，合并后运行适当检查并记录 |

本轮先交付 A/B 的可复用实现和未应用补丁，以及 C 的具体源码证据。
这不预先保证所有剩余条件能靠本轮静态工作关闭。存在未解决的寿命、
回调、失败清理或编译前提时，保留明确阻断，不删除启用分支的编译阻断。

## 实现要求

A 沿用 `carla_owner_admission.h` 和六文件提案，不新增平行 owner/queue
框架。必须识别“device本体已经销毁”和“整个RHI退出已完成”不是同一个状态。
不能在直接Destroy之后继续使用已释放的SamplerMap、context或pipeline
manager；也不能跳过FRenderResource释放就宣称完整退出。无法安全恢复的
路径给出显式失败处置及后续所需条件，不能猜测成功。

B 只修明确可见的共享可变状态，不给整个callback加跨日志锁。unique filter
的决定、可重入日志、诊断模式初始化及不支持的消息bucket必须有明确规则。
真实UE补丁引用与原生测试相同的实现时，保持一份canonical源；若只编译选定
真实函数/小型shim，明确其编译范围，不当作完整引擎已通过。
继续保留allocation callback与debug messenger的区别和传递sink未知项。

C 追踪普通同步/异步PSO、precache/file-cache、直接RHI调用、正常退出、
render线程配置切换和直接Device析构。重点回答Gate成员可被访问之前，
`FVulkanDynamicRHI`/`FVulkanDevice`对象本身由谁保持有效。源码搜索范围
与读取限额须明确；没有穷尽应用/插件就标记coverage incomplete。
已存在的task drain不自动证明未来worker已join或新producer已停止。

## 执行边界与文件分工

三个agent使用独立Orca工作树。A独占原owner组件、六文件提案和相应检查器；
B独占新增callback实现/补丁/测试/说明；C独占新增producer说明与只读证据。
协调者负责Makefile、总待办、学习入口和最终集成，避免同时编辑同一文件。

原始 `third_party/unreal-engine` 和build003已使用副本保持只读。补丁只在
临时选定文件副本上应用，不下载/安装、不跑Docker/Craft、不预处理或编译
引擎、不启动生成的CARLA/UE/Vulkan/驱动/GPU、不修改系统。允许既有本机
GCC编译有界CPU fixture；最多2 affinity CPU、1 GiB AS、core0、原有
CPU/wall/file限制并保留更紧继承限额。TSAN无结果记NOT_RUN，不放宽限制。

每个agent提交自己负责的实现/测试/报告到worker分支，不自行合并或推送。
回报具体commit、实际命令/数量/skip、源码身份与未决条件。完成后再安排
独立审查；主工作区合入后记录本轮实际验证，不复写历史执行结果。

## 实际派发

计划先以 `91c73d9` 提交，随后三项并行启动均返回 `ready`：

| 项目 | Dispatch | 独立工作树 |
| --- | --- | --- |
| A | `ctx_f8282cbc2272` | `/home/my/orca/workspaces/my-ad/carla-lifecycle-integration` |
| B | `ctx_c79b303d49c9` | `/home/my/orca/workspaces/my-ad/carla-callback-state` |
| C | `ctx_bbe784bdd8c3` | `/home/my/orca/workspaces/my-ad/carla-producer-lifetime` |

Run 为 `run_078db6d5540a`。派发成功仅表示任务已送达，不是实现或验收通过。

## C 路首轮交付

producer agent 以 `71ea33f` 交付四个新文件，主工作区尚未合入。其回报
固定证据校验通过：22份源码、1710614唯一字节、83个区间、15条路径、
10个完成/退出关系；20项新测试及40项既有helper测试通过、无skip。
实际累计源码读取含复读为9396114字节，没有编译或运行引擎。

这份交付定位到具体前提：全局RHI包装器先读取 `GDynamicRHI` 和虚表，
之后才能访问对象成员Gate；仅保留Gate共享状态不能延长包含它的C++对象
寿命。普通已登记PSO父任务的完成/排空顺序有源码依据，但直接RHI/manager
调用、部分初始化、返回引用和最终析构仍缺全程序删除排他。

还必须区分“关闭新父任务登记”和“退休内部owner Gate”：已接受但尚未执行
的父任务仍须排空，不能在 `RHIExit` 开头直接退休内层Gate，使它们在进入
Vulkan时被拒绝。具体发现已通过 `msg_df9d85689f1d` 同步给生命周期agent。
独立审查 `ctx_7775ea27b22c` 随后以 `msg_af9d74238410` 确认没有具体阻塞问题，
关键语义链与固定校验器经复核；20项定向测试与一次真实根校验均通过。
其定点源码读取含复读共3285351字节；报告时区标签已按主工作区修正。

C已以 `1a86e26` 合入。协调者新增两个make入口并实际运行，证据核对22份
源码/1710614字节/83区间/15路径/10关系通过，20项定向测试通过、无skip。
完整兼容入口已加入C测试模块；本次C单独集成没有重跑上一轮349项。
入门见[producer寿命学习记录](carla-producer-lifetime-learning-20261204.md)，
完整证据见[报告](carla-producer-lifetime-integration-20261204.md)。
当前证据不升级为全程序准入/物理对象寿命或真实接入通过。

## A 路首轮交付

生命周期agent以 `94a80a2` 交付七文件修改，将正常退出分为活设备资源清理、
Device本体销毁、RHI/instance尾部；未完成阶段或失败不能成为Closed。
直接Destroy先到时，在本体修改前保留不可恢复原因并明确拒绝，不能将
Device先销毁后跳过资源清理当作正常退出。

worker实际运行22项集中测试和33项相邻测试通过、无skip；包含29个启用
原生场景与36种补丁mutation。独立审查 `ctx_9e93036d04c3` 随后以
`msg_a7156848161f` 确认未发现具体正确性问题，核对阶段/失败/许可和真实
hook；实际8项定向测试及额外4个fixture场景通过，包含预期失败进程。

A已以 `8337eae` 合入，`make carla-owner-adapter-check` 在主工作区通过，
六份原始源码/357351字节身份保持。详见[生命周期实现与审查](carla-lifecycle-integration-20261204.md)、
[更新后的入门说明](carla-owner-adapter-learning-20261204.md)。
原始引擎/产物仍未修改，补丁启用编译阻断保留；直接Destroy恢复、部分初始化、
外部父任务准入和物理对象寿命仍未实现。

## A/C 主工作区检查点

协调者实际运行：

```text
make carla-owner-adapter-check
  OWNER_ADAPTER_PATCH_CHECK_PASS, 6 files / 357351 B
make test-carla-compat
  Ran 374 tests in 31.244s
  OK, 0 skipped
```

374项包含22项当前owner-adapter和20项producer证据，以及已有兼容模块；
不与worker/reviewer的重复检查相加。C固定源码校验已在其合入时通过。
B尚未合入，未计入本轮测试；真实bridge、独立副本完整引擎编译和GPU/CARLA
运行仍未完成。原始引擎与已封存build003副本保持只读。

## B 路首轮交付

callback agent以 `8e45a21` 交付8个新文件，包含共用有界原子状态、可选真实
补丁、固定检查器、选定真实callback函数fixture、两组测试、传递sink收据
和说明。worker实际22项测试通过、无skip，7次有界GCC构建、15个通过场景
及预期拒绝负测；24份源码共592656字节、59个区间身份核对。

修正聚焦去重集合、未知bucket和诊断pattern发布；真实日志/ensure/stackwalk
仍有等待、重入和共享状态约束，不能将leaf state通过当作完整callback安全。
独立审查 `ctx_b530c9b4f3be` 已启动，B尚未合入；启用分支编译阻断、原始源码
只读及全部runtime/profile false保持。

后续独立审查回执 `msg_e6828c8511eb` 未发现具体正确性阻塞，24份源码及
关键sink链复核通过，9项定向测试及真实选定callback/leaf场景通过。
剩余补丁格式/时区整理已派 `ctx_9141dc38c323`。用户继续要求能力补齐，
新[能力清单](carla-capability-completion-plan-20261205.md)启动外部父任务寿命、
共用worker接合，并计划真实Vulkan类型适配；旧未决前提未自动关闭。

B收尾后已以 `c61a918`、`0da43ec` 合入，新旧patch应用后源字节/hash相同，
完整默认空白检查通过。`make carla-callback-state-check` 在主工作区通过，
两个测试模块已纳入完整兼容。见[callback学习说明](carla-callback-state-learning-20261205.md)。
后续G/W继续实现，V已启动，不再处于仅准备规格状态；详见新能力清单。

B合入后协调者实际完整兼容396项通过、无skip（37.629秒），原始callback
补丁检查通过，旧/新patch应用结果字节一致，24份sink源码身份/59个位置
复核通过。396项包含B22项，不将未交付G/W/V或任何UE/GPU运行计入。
