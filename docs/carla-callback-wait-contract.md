# Callback 与调用方持锁等待：CPU 分析契约

日期：2026-12-03，America/Los_Angeles。承接
[源码审计](carla-bridge-source-audit-results-20261202.md)与
[owner 模型](carla-owner-protocol-results-20261203.md)。
本阶段实现小型、可复核的 wait-for graph 分析，并整理源码到模型的对应关系。
不再重做已有生命周期模型；不修改、编译或启动 UE，不调用 GPU/Vulkan/驱动、
Docker、CARLA 或 Craft，不安装下载，不放宽既有测试资源限额。

## 要回答的问题

调用方等待 worker，同时 callback 等待调用方仍持有的锁，就可能形成等待环。
本模型检查**明确声明的假设图**，不推断真实 callback 必然取得某把锁，也不把
源码未见直接调用当成完整调用图证据。

源码对应说明单独记录：哪些持锁/调用关系已观察，哪些 callback 依赖只是
条件假设，哪些路径仍未知。优先引用既有 `owner-*` / `cache-*` finding ID；
既有收据校验器负责检查原始源码字节，本模型不扩张或重写旧审计 JSON。

本轮结束时汇总真实接入仍缺的条件，不用模型 PASS 自动启用 bridge。

## 模型与分类

图节点是逻辑执行主体（actor），可表示 caller、worker、callback、
closer 等阶段；它们不一定是一一对应的 OS 线程。边 `A -> B` 表示 A 正在
强制阻塞等待 B 推进，且 A 在这段等待中保留快照列出的锁。
它不是“最终完成在逻辑上依赖 B”的一般异步因果关系。
callback 运行在 worker 上时仍可用逻辑阶段表示同步依赖链，
不能称为已观察到新的线程。

每个 case 只描述一个同时成立的阻塞快照：dependencies、holders 和
requests 必须在该等待点共存，holder 在对应等待期间不释放该锁。
不能把不同时间的持锁记录与后来才发生的等待拼接成环。
如果 caller 先释放锁再等待 worker，等待快照中必须移除该 holder；
如果 caller 只登记异步 completion、继续运行而不等待，就不加入该阻塞边。
各场景 assumptions 应明确这些同刻、持锁和同步等待前提；
源码说明不得把未观察到的前提写成真实 UE 事实。

锁快照描述 actor 已持有的 shared/exclusive 模式和其它 actor 请求的模式。
锁冲突规则固定：

- shared 请求只与 exclusive holder 冲突。
- exclusive 请求与 shared/exclusive holder 均冲突。
- 本模型锁不支持重入；冲突的 self request 形成 self edge。
- shared/shared 相容不产生等待边；未持有的独立锁也不产生等待边。
- 不模拟升级原子性、公平性、writer preference 或未来调度；这些未知行为
  不能仅靠一张无环快照宣称已安全。

先加入明确的同步阻塞依赖边，再按冲突规则加入 requester 到 holder 的边。
只在声明的节点/边中找有向环，返回一个真实的环见证（含首尾重复节点），
不得用超时、真实阻塞线程或刻意造成进程死锁来判定 CYCLE。

分类按以下顺序：

1. 有环：`CYCLE`，即使同时有 unknown；保留所有 unknown，不升级为完整图。
2. 无环但 `coverage_complete=false` 或 unknown 非空：`UNKNOWN`。
3. 无环且在该假设模型中覆盖完整、unknown 为空：`SAFE_IN_MODEL`。

`SAFE_IN_MODEL` 不等于 UE 安全。未知路径不得默认当作不存在。
所有报告固定 `profile_enabled=false` 和 engine/GPU/CARLA/fault 四个 false；
模型没有可启用真实 bridge 的选项。

## 固定数据格式

数据文件为 `config/carla/bridge-callback-waits-20261203.json`，顶层仅含：

```text
schema_version = 1
scope = {model_only: true, engine_integration: false, gpu_runtime_tested: false,
         carla_runtime_accepted: false, fault_reproduced: false}
cases = [10 个固定场景]
```

每个 case 只含：

```text
scenario: 固定名称
actors: 1..16 个唯一非空名称
dependencies: 0..32 个 {waiter: actor, dependency: actor}
locks: 0..16 个 {name: 唯一名称,
                 holders: 0..16 个 {actor: actor, mode: shared|exclusive},
                 requests: 0..16 个 {actor: actor, mode: shared|exclusive}}
coverage_complete: bool
unknowns: 0..16 个非空说明
assumptions: 1..16 个非空说明
source_refs: 1..16 个 {audit_kind: owner-lifecycle|cache-callbacks, finding_id: 既有ID}
expected: SAFE_IN_MODEL|CYCLE|UNKNOWN
```

名称最多 80 个 ASCII 字符，使用 `[a-z0-9-]+`；说明最多 2000 字符。
单文件最多 256 KiB。字段/类型严格，整数不能用 bool/float 替代；
拒绝重复 JSON keys、NaN/Infinity/float overflow、额外/缺失字段、未声明 actor、
重复 actor/lock/依赖边/holder/request、错误 mode 和伪造 source ref。
同一锁不接受多个 exclusive holder，或 exclusive/shared 同时存在的无效快照。
source refs 必须存在于固定两份审计 JSON 的 `findings` 中且类别一致；
这只核对引用，不把 finding 的文字当作可执行代码或语义证明。
数据与审计 JSON 均只读、有界且拒绝 root/父级/叶子符号链接、特殊文件和读时漂移；
可复用已有只读 receipt helper，保持该 helper 和审计文件不变。

## 固定十个场景

| 场景 | 预期 | 必须表达的假设 |
| --- | --- | --- |
| `independent-callback-lock` | SAFE_IN_MODEL | callback 只用无人持有的局部锁；其余依赖全部显式 |
| `shared-read-compatible` | SAFE_IN_MODEL | caller 的 Shared 和 callback 的 Shared 相容；仅限明确无 writer 的模型 |
| `caller-compute-lock` | CYCLE | caller 等 worker，worker 等 callback，callback 需 caller 的 ComputePipelineLock |
| `cache-write-upgrade` | CYCLE | caller 持 cache Shared，callback 请求 Exclusive |
| `wrapper-lock-before-enqueue` | CYCLE | 假设错误 hook 在 caller 持 GraphicsCreateLock 后入队，worker 又请求它 |
| `shutdown-lock-across-drain` | CYCLE | closer 持某锁等 worker，callback 完成需该锁 |
| `recursive-worker-wait` | CYCLE | worker callback 等待必须由本 worker 执行的新工作 |
| `unknown-log-sink` | UNKNOWN | 没有环的已知子图不能排除日志/ensure/stack trace 的未知依赖 |
| `null-allocator-debug-unknown` | UNKNOWN | allocator null 并不能排除 validation/debug callback |
| `external-cache-users-unknown` | UNKNOWN | compute 队列不能证明其它 graphics/merge/query/destroy 用户同步 |

十场景的 expected 集合与顺序固定。独立测试必须核对上述分类，
不能仅比较实现生成的常量或把 unknown 清空凑出 safe。

## 程序、测试和交付

入口 `scripts/carla/callback_wait_model.py --all` 只运行固定数据，无任意
命令/源码目录/图/锁策略选项；Python 标准库，不建立实际 backend 或故障线程。
`--all` 读完整数据、验证引用、分析十图后再一次输出 JSON，exit 0：

```text
schema_version: 1
status: CALLBACK_WAIT_MODEL_PASS
cases: [{scenario, classification, cycle: [actor...], unknowns: [说明...]}]
thread_sanitizer: {status: NOT_RUN, reason: 非空说明}
profile_enabled: false
engine_integration / gpu_runtime_tested / carla_runtime_accepted / fault_reproduced: false
```

无环的 `cycle=[]`；CYCLE 见证至少两项，首尾相同，每一邻接对必须为派生图
中的真实边。测试检查见证，不只检查分类。补充负测分别移除“等待前已释放”
的 holder 和“未实际阻塞”的依赖边，验证不会凭跨时刻关系误报等待环。
源码中保留一个 pure 分析函数，
供合成 fixture mutation 使用，不接受外部命令/任意文件 CLI。
任何格式、引用、读取、expected 不符均 exit 2，stderr 有原因、stdout 为空，
不得输出部分 PASS。单元测试覆盖共享相容/冲突、自环、长环、断链、未知优先、
节点输入重排、精确 schema/范围/路径/引用/漂移和 CLI 拒绝行为。
独立审查侧重误报/漏报与把未知错误升级为安全；不模拟或声称发现真实 UE 死锁。

分工：实现 agent 只拥有数据 JSON、model 脚本、单元测试、用法文档；
源码对应 agent 只拥有来源/条件假设中文说明；reviewer 先审契约，
交付后再独立审代码。协调者集成 Makefile、待办和结果记录，实际运行、
回归后按既有授权提交推送。
