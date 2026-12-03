# Callback 等待图：结果与学习记录

日期：2026-12-03，America/Los_Angeles。本阶段已完成独立审查、
固定十图分析、负测和主工作区回归。`profile_enabled=false`，真实 UE bridge
未实现，GPU 复测继续暂停。

## 这次验证了什么

wait-for graph（等待图）只描述明确声明的假设。`A -> B` 意思是 A 正在
同步阻塞等待 B 推进；所有锁占用与请求必须在同一时刻存在，holder 在等待
期间持续持锁。一般异步完成依赖不能直接画成等待边。

例如，假设 caller 持有一把写锁等待 worker，worker 同步等待 callback，
callback 又必须取得 caller 的锁，则有条件性等待环：

```text
caller -> worker -> callback -> caller
```

源码审计观察到了某些 caller 持锁区间，但没有找到完整的 callback 回锁
调用链，因此这不是已复现的 UE 死锁。若 caller 等待前已经释放锁，或只
安排异步任务并不阻塞，该假设环会断开；这也不是释放真实 UE guard 的修复建议，
因为 guard 原本承担的资源寿命和 cache 同步要求仍然存在。

## 十图结果怎么读

| 分类 | 数量 | 含义 |
| --- | ---: | --- |
| `SAFE_IN_MODEL` | 2 | 在声明完整的假设快照中无环，不等于 UE 安全 |
| `CYCLE` | 5 | 该假设快照有等待环，返回逐边可核对的闭合见证 |
| `UNKNOWN` | 3 | 已知子图无环，但未知 callback 或外部 cache 用户仍未覆盖 |

`CALLBACK_WAIT_MODEL_PASS` 表示分析器正确识别了这些预期案例，包括五个
危险模型；它不表示所有图都安全。UNKNOWN 不能通过清空未知列表升级为真实安全。
有环时优先报 CYCLE，同时保留 unknown。

两个模型内无环案例仅限独立局部锁和明确无 writer 的 Shared/Shared 快照。
五个条件环覆盖 caller compute 锁、cache Shared/Exclusive 冲突、
错误 wrapper hook 位置、关闭时持锁 drain，以及 worker 递归自等。
三个未知分别保留日志/ensure/stack trace 传递路径、null allocator 之外的
debug/validation callback，以及 compute queue 外的 cache 用户。

逻辑 actor 不必对应不同 OS 线程；callback 可以在 worker 的同一线程上执行。
简化 Shared/Shared 规则不认证真实 FRWLock 的递归、公平性、writer preference
或 pending writer 行为。

## 实际执行与文件

代码版本为 `59db7bd`。isolated CLI 在主工作区实际运行；随后通过
`tests.test_carla_callback_wait.execute("--all")` 保存了一次有资源限制的运行：

```text
artifacts/carla-callback-wait/callback-wait-20261203T140642Z-o5hR8Nbw
UTC: 2026-12-03 14:06
America/Los_Angeles: 2026-12-03 06:06
status: CALLBACK_WAIT_MODEL_PASS
cases: 10
classifications: SAFE_IN_MODEL 2 / CYCLE 5 / UNKNOWN 3
exit: 0
stderr bytes: 0
profile_enabled: false
engine_integration / gpu_runtime_tested / carla_runtime_accepted / fault_reproduced: false
thread_sanitizer: NOT_RUN
```

每个 CYCLE 见证首尾相同，所有相邻节点均由声明的阻塞边或实际锁冲突推导。
协调者另行逐边核对了本次五个见证；运行前后的输入 hash 未漂移。

| 文件 | 如何产生、有什么用 |
| --- | --- |
| `config/carla/bridge-callback-waits-20261203.json` | 人工审查的固定假设、锁快照、unknowns、finding 引用和预期分类 |
| `scripts/carla/callback_wait_model.py` | 从依赖和 shared/exclusive 冲突生成有向图，独立于 expected 标签分析 |
| `tests/test_carla_callback_wait.py` | 独立预期、环边、断链、未知优先及输入/读取失败负测 |
| 运行目录的 `stdout.json` | 实际十图分类、闭合环、保留的 unknowns 和 false 边界 |
| `stderr`、`exit` | 实际错误输出和退出状态 |
| `inputs.sha256` | 固定模型、数据、测试、契约、receipt helper 和两个审计报告的版本 |

主要输入 SHA256：

| 输入 | SHA256 |
| --- | --- |
| model 脚本 | `4bca86e0e22e6bc240c541cc293ace01f517e15d112cedff6d3432e8c8720277` |
| 固定十图 JSON | `fe6af8acd5be17558a35300ffa43c6b79bfa4a37e78c92470e0419e1f202d82f` |
| 测试 | `2e39c3af6814675552fc25d3e4dcc7bf5a1f195d65ebceb16d9f30a686878e91` |
| 契约 | `3cd4e86228925a59e7b0a202a08fa79dc4a205c5a84bbe66277711524132fd35` |

本次 `stdout.json` SHA256：
`7249d01297aaa271d115c0c2e58f615269ed906916df78466da49451feea80b3`。
helper 与审计报告仍与前轮相同；原始运行目录位于 gitignored `artifacts/`，
代码、固定数据、测试和说明进入 Git，不提交 UE 源码。

辅助测试子进程最多使用 2 个 affinity CPU、1 GiB AS、10 CPU 秒、
15 秒 wall timeout、4 MiB 文件且禁 core，保留更紧的继承限制。
普通 CLI/Make 入口本身不设置这些测试限额。没有构造真实死锁、backend
或故障线程，也没有把超时当作检测到环的证据。

## 审查与回归

契约审查补清“同步阻塞、同刻持锁”的前提。实现与
[源码对应说明](carla-callback-wait-source-map-20261203.md)经独立复核，
未发现需要修正的问题。reviewer 在有限资源下运行 9 项针对性测试通过；
主工作区新增 25 项和既有 helper 40 项共 65 项通过。

最终回归：

```text
make test-carla-compat: 332 tests，通过，无 skip
make test-waymax: 44 tests，通过，无 skip
make carla-bridge-source-audit: SOURCE_AUDIT_VERIFIED，2 报告/27 文件/181 区间
Craft manifest: VERIFIED
```

源码字节校验与 finding 引用检查是两件事：图模型只核对固定审计的 finding
存在且类别正确，不执行 finding 文字，不证明图假设或摘要语义正确。
本轮没有修改、编译或启动 UE，没有加载 Vulkan/NVIDIA 或启动 Docker/CARLA/Craft。
ThreadSanitizer 没有运行，Python 图分析不证明原生线程内存安全。

重放：

```bash
make carla-callback-wait
make test-carla-callback-wait
```

## 剩余工作集中到真实接入

本轮模型工作完成。下一步需要五类真实证据，不能靠再增加一张假设图替代：

1. 稳定 owner 控制状态的实际归属及首次 raw owner 访问前的准入边界。
2. 真实 producer 注册范围、父任务完成关系及全部正常/直接销毁入口。
3. 目标 binary、源码本地修改、编译宏、allocator/validation/layer 等配置的对应关系。
4. callback 传递路径中的实际阻塞、锁序与重入行为。
5. closed/stale/poison、取消、已接受任务失败和非空失败 handle 的真实 UE 处理。

这些条件仍未满足，真实 bridge 未接入，也没有可启用的默认实现。
GPU A/B/A、原 TLS/device-loss 根因和 CARLA 产品验收仍未通过。
