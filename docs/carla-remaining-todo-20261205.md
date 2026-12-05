# CARLA 剩余待办

更新日期：2026-12-05。当前执行 Agent 为 `ctx_999b3dc6b05b`，
复用 `carla-ue-compile-plan` 工作区。最近核对为 live/working；
尚未收到完整副本准备或真实编译的交付结果。
本清单随实际结果更新，不用任务启动回执代替通过证据。

## 已完成的起点

- [x] G/W/V/H 的 CPU 组件、真实类型适配及 UE 接线提案已合入。
- [x] E1/E2/E3 准备、隔离构建与编译取证代码完成，独审发现均修复并复审关闭。
- [x] 主目录五组组合测试 316 项通过，无 skip。
- [x] 固定源码与 catalog 身份匹配，真实输入计划 `PLAN_ONLY` 无错误。

`PLAN_ONLY` 表示已经知道需要选哪些输入、预计占多少空间，
还不表示这些文件已经复制和完整校验。
本次选中 539931 项，预计 allocation 226425032704 B，约 226.4 GB。
执行时仍重新核对来源和剩余空间。

## 本轮继续执行

| 编号 | 待办 | 状态 | 完成证据 |
| --- | --- | --- | --- |
| T1 | 从固定 ORIGINAL 准备全新副本，保留原始与处理后两份清单 | 执行任务进行中，结果待回报 | 新目录真实 receipt 为 schema 2 / `ISOLATED_BASELINE_PREPARED`，来源、独立 inode、完整哈希及 overlay 校验通过 |
| T2 | 核验固定隔离容器及真实镜像 builtin 头来源 | 待 T1 | 固定镜像和容器配置匹配；有界 tar 提取、host 副本 seal、task 实际镜像树复核通过 |
| T3 | 执行 CarlaUnreal / LinuxArm64 / Development 的 CPU `-NoLink` 构建 | 待 T1/T2 | 原始 UBT/container 退出码、日志、动作与资源监测记录；不能只凭日志标签判成功 |
| T4 | 对六个实际 TU 及其 PCH producer 取得编译、宏和 include 证据 | 待 T3 成功 | 真实 rsp/工具/输入/输出身份、producer 重放、五宏一致和 canonical/Vulkan 头来源齐全，host 独立复核通过 |
| T5 | 根据真实首个诊断做必要修正并复审 | 有具体失败时执行 | 明确错误、窄修正、对应回归及独审；变更执行字节后重新冻结，不沿用已构建副本冒充新输入 |
| T6 | 归档结果和学习说明，提交并推送 | 随阶段推进，最终收尾待结果 | 可定位的新 baseline/attempt、命令/退出、资源与原始输入保全结论、通过范围和剩余限制 |

- [ ] T1 完整新副本准备通过。
- [ ] T2 真实镜像 builtin 来源校验通过。
- [ ] T3 真实 UBT NoLink 构建通过。
- [ ] T4 六 TU/PCH 证据及 host 复核通过。
- [ ] T5 当前实际失败诊断已处理，或执行报告明确记录本轮未完成原因。
- [ ] T6 实际执行报告已合入并推送。

T3/T4 的最高验收状态为 `COMPILE_ONLY_PASS_PARTIAL`：
表示本次固定处理输入通过了所声明的编译证据门槛。
`-NoLink` 不执行最终 CarlaUnreal 目标链接，不代表已经得到可运行的 CARLA。
如果任何一步失败或超限，保留日志、原始退出和部分证据，标记未完成；
不把失败改记成功，不自动扩预算或反复重建同一副本。

固定约束继续为构建 2 CPU/jobs、32 GiB memory/memory-swap、4h 总时限，
256 GiB 磁盘预留及 64 GiB 增长监测阈值；其他取证/日志限额见执行前记录。
不会因执行任务继续而修改 ORIGINAL、旧 build003、系统配置或运行生成的目标。

## CPU 编译之后

以下能力尚未完成，也不包含在本轮 NoLink 通过结论内：

| 编号 | 后续待办 | 当前边界 |
| --- | --- | --- |
| T7 | 固定最终链接验证，核对 `std::thread`、pthread、libc++/ABI 等实际解析 | 待 T3/T4 结果后形成可审查的 compile/link 配置；`thread_start_linkage=UNPROVEN` |
| T8 | 补齐真实运行前提：完整 producer 覆盖、裸 getter/返回引用寿命、部分初始化与替换、callback/log/allocator 锁序、无异常线程启动失败与错误 handle 清理策略 | 编译通过不能关闭这些问题；先确定代码与证据方案 |
| T9 | GPU A/B/A、CARLA RPC/tick、传感器和退出流程验收 | `PAUSED`，本轮不自动启动 |

## 查阅入口

- [总进展与历史](carla-capability-completion-plan-20261205.md)
- [执行前资源、源码身份和命令](carla-ue-compile-execution-preflight-20261205.md)
- [准备与构建接口契约](carla-ue-compile-only-implementation-contract-20261204.md)
- [真实 TU/PCH 取证说明](carla-ue-compile-evidence-20261204.md)
- [初学者接线学习说明](carla-ue-compute-wiring-learning-20261205.md)

实际执行报告预计命名为 `carla-ue-compile-execution-20261205.md`；
文件交付并合入后再添加可点击入口，当前不把它当作已有结果。
