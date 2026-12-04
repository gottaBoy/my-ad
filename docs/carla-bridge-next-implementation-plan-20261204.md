# CARLA Bridge：下一轮多 Agent 实现清单

日期：2026-12-04，America/Los_Angeles。起点为 `091b90d`：ARM64 基线已生成，
原生 owner/admission 组件已验证，六文件 UE 提案未应用、未编译；
最近一次完整兼容测试为349项通过。真实跨线程 bridge 仍未实现。

## 需要实现的事项

| 编号 | 实现项 | 本轮分工/状态 | 验收条件 |
| --- | --- | --- | --- |
| A | 正常 Shutdown、直接 Destroy、重复/并发关闭的清理协议 | 生命周期 agent，IN_PROGRESS | 区分 device 销毁与 RHI/instance 后续清理；真实源码补丁、共用原生代码和确定性负测一致 |
| B | debug callback 共享状态的并发修复与传递路径 | callback agent，IN_PROGRESS | 处理 SeenCodes 和诊断初始化，不持新锁进入日志/ensure/stack trace；保留真实未决 sink，不静默关闭回调 |
| C | 真实 producer、父任务完成和 token 前对象寿命 | producer agent，IN_PROGRESS | 有界核对实际调用/退出链，逐项给出已覆盖/未覆盖及文件身份；不以一个producer变量冒充穷尽 |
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
