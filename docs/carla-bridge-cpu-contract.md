# Bridge 纯 CPU Mock 实施契约

日期：2026-12-02，Asia/Shanghai。本轮承接
[bridge 静态设计](carla-vulkan-bridge-design.md)，验证可移植 C++ 的所有权、
队列和失败语义。真实 UE/Vulkan bridge 仍未实现；不加载 GPU/驱动、不启动
CARLA/UE、Docker 或 Craft，不安装依赖，不改第三方源码。

## 分工与交付

| 任务 | 交付范围 | 验收证据 |
| --- | --- | --- |
| 原生实现 | `scripts/carla/bridge_mock/{bridge.h,bridge.cpp,probe.cpp}`；原生测试 | 真实 C++ 线程与 fake backend；确定性同步测试 |
| Runner 与校验 | `scripts/carla/run_bridge_cpu_mock.py`；runner 测试；使用说明 | 固定构建与场景、独立原始输出检查、失败记录与资源边界 |
| 独立审查 | 按已有设计审查实现与测试 | 明确代码位置、缺口和修复建议，不把 mock 当作真实驱动 |
| 主工作区集成 | Makefile、待办、结果记录 | 主工作区实际执行、组合回归、提交与推送 |

两个实现任务使用同一份下述命令/JSON 契约。工作树从已提交计划建立，
实现过程中的问题与真实运行结果另行记录，不预先标记完成。

## 原生命令

仅依赖已有 Linux C++17 编译工具和标准库。三个源文件编译成单个
`bridge_cpu_mock`；不包含 Vulkan/UE 头文件，不使用真实设备或动态驱动库。
所有 handle、状态码和 backend 都是明确的测试替身。

```text
g++ -std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread bridge.cpp probe.cpp -o bridge_cpu_mock
bridge_cpu_mock SCENARIO
```

只接受以下 17 个固定场景。`driver_calls` 计数为 fake backend 的总调用，
包括明确的调用方 fallback；`fallback_calls` 为其中在原调用方路径执行的数量。

| SCENARIO | 必须验证的行为 | driver_calls | fallback_calls |
| --- | --- | ---: | ---: |
| `snapshot-move` | entry/subgroup 深拷贝，移动后指针重绑，原数据改变不影响快照 | 1 | 0 |
| `unsupported-inputs` | 未支持的链、specialization、allocator、derivative 等在发布前拒绝 | 0 | 0 |
| `disabled-fallback` | 关闭 bridge 时原线程只调用一次 | 1 | 1 |
| `startup-failure` | 注入线程启动失败，接受任务前 decline，原路径调用一次 | 1 | 1 |
| `allocation-failure` | 注入快照分配失败，接受前 decline，原路径调用一次 | 1 | 1 |
| `queue-full` | 一项运行、一项排队，第三项拒绝并 fallback，前两项各执行一次 | 3 | 1 |
| `completion-visibility` | 发布与完成后的值对等待方可见，真实线程身份与资源寿命正确 | 1 | 0 |
| `spurious-wakeup` | 无完成状态的通知不能提前消费或释放资源 | 1 | 0 |
| `cancel-queued` | 队列取消先赢，移除并确认后 fallback，worker 不得再次执行该任务 | 2 | 1 |
| `deadline-running` | 执行先赢，超时仅诊断，调用方保持等待及所有权，不 fallback | 1 | 0 |
| `recursive-submit` | backend 内递归提交在接受前拒绝，不递归排队或死锁 | 1 | 0 |
| `owner-shutdown` | 关闭 admission 后拒绝新调用，已有任务消费前阻止资源销毁 | 1 | 0 |
| `generation-poison` | stale generation 拒绝；一次模拟 device loss 后禁止新 backend 调用 | 1 | 0 |
| `result-propagation` | 四次：success/handle、非零 status、error/非空 handle、success/null invariant | 4 | 0 |
| `worker-exception` | 接受后 backend 异常标记 unknown/fatal，无猜测结果或 fallback | 1 | 0 |
| `consume-once` | 同一完成结果只能消费一次，不重复调用或释放结果 | 1 | 0 |
| `joined-shutdown` | 两项已接受任务排空并 join 后才允许资源销毁 | 2 | 0 |

场景内使用 mutex/CV/latch 控制交错，不用 sleep 或随机调度证明竞争结果。
需要模拟通知、启动/分配失败等时使用局部明确的测试注入点。固定队列上限，
不产生 detached 线程、不强杀线程、不在 worker 中重新获取/释放调用方 guard。
owner admission 覆盖提交、执行和消费；generation 与 poisoned 状态在同一
受保护的 admission 逻辑中判定。队列锁和完成锁不同时持有。

### 独立审查补充

以下要求细化原设计，保持 17 个场景的命令、JSON 和计数不变：

- 调用方在构造快照之前取得 outer-operation admission，直到结果消费或
  同步 fallback 完成后才释放。disabled、分配失败、queue-full 等 fallback
  同样保留 module/layout/cache/device 的有效期；不得只计算已入队任务。
  补一个 latch 控制的 fallback 与 shutdown 竞争测试。
- `unsupported-inputs` 的 0/0 指快照/dispatch 层的拒绝检查；另外测试持有
  有效 admission 的外层安全 decline 只走一次原调用方路径。
  `recursive-submit` 在 backend callback 中拒绝递归，禁止该上下文再 fallback；
  它是尚未满足真实 callback 接入前提的 mock 拒绝路径。
- `generation-poison` 在返回模拟 device loss 的任务后方预先排队另一项。
  poison 后该项必须终止且不进入 backend，总计仍只有一次 backend 调用。
  此后 disabled/unsupported 路径也不能绕过 poison 再 fallback。
  “禁止新调用”的决定点是在 owner mutex 下检查并不可撤销地转入执行；
  poison 后不得再作出这样的决定。已在 poison 前跨过该决定点的调用属于
  in-flight，可能稍后进入或离开 backend，必须继续保留资源并传播真实结果，
  不能假装取消成功。另用确定性 gate 测试并发 fallback 的这个边界。
- worker 在完成锁内写入终态、通知；释放该锁是它最后一次访问 job 内容。
  取消确认采用同等所有权约束。通过外部 lifetime gate 检查最终 worker
  访问结束前，调用方不能返回并销毁资源；不在队列锁内取得完成锁。
  取消场景的资源检查使用每请求独立的 sentinel，不让其它运行任务、
  根 shared_ptr 或多余的 admission 副本掩盖被取消请求自身的寿命。
- 用 fake owner ledger 核对真实 mock 状态码及 handle：包括 error/非空
  handle 交给既有 owner 清理且恰好一次，success/null 为 invariant-fatal，
  Declined/Fatal/unknown 不得夹带猜测的 backend result。
- 所有场景断言在 `-DNDEBUG` 下保持生效，补一个强制断言失败的测试，
  证明 exit 2、stderr 有原因且 stdout 没有 PASS。

每个成功场景 stdout 必须恰为一条 JSON，stderr 为空，exit 0。字段和值：

```json
{
  "schema_version": 1,
  "status": "BRIDGE_CPU_MOCK_CASE_PASS",
  "scenario": "snapshot-move",
  "driver_calls": 1,
  "fallback_calls": 0,
  "all_workers_joined": true,
  "engine_integration": false,
  "gpu_runtime_tested": false,
  "carla_runtime_accepted": false,
  "fault_reproduced": false
}
```

场景名/计数按表变化，其余字段保持一致。整数不能用 bool、float、string
替代，禁止重复/额外/缺失字段。断言失败或无效参数 exit 2，stderr 提供失败
原因，stdout 不得输出 PASS。不能只输出这些字段而不执行对应断言。

## Runner 边界

Runner 默认运行全部场景各一次，逐个新进程，生成新的
`artifacts/carla-bridge-cpu/bridge-cpu-<UTC>-<unique>/`。保留源码快照、
源码/controller/binary SHA256、固定命令、stdout/stderr、退出码、
每场景 maps 和总结果。源码前后漂移、缺失工具、构建失败、超时、非零退出、
错误 JSON 或 GPU/驱动映射均失败，不伪造 PASS 或自动下载。

默认使用已有 GCC，固定参数，顺序编译；无需镜像和第三方 checkout。
子进程最多 2 个 affinity CPU、1 GiB AS、禁 core、CPU/wall-time 有界；
编译单文件上限 64 MiB，运行单文件/日志上限 4 MiB；保留更紧 inherited
hard limit，不设置同 UID 累计的宿主 `RLIMIT_NPROC`。
最小化子进程环境，清除 loader/compiler 注入变量。
只接受受审查的本地源文件，无任意命令、library、image 或资源扩张选项。

maps 通过测试程序自身的可选环境变量 `CARLA_BRIDGE_MOCK_MAPS` 指定输出，
程序在退出前、线程已 join 后采样 `/proc/self/maps`。仅允许新建普通输出文件，
不能覆盖已有文件或跟随符号链接，包括输出父目录的任何分量；
逐层以目录 fd 与 no-follow 标志定位再创建末端文件，失败则整个场景失败。
独立校验记录实际可执行文件身份及映射，无需声称是系统级 sandbox。

成功总状态为 `BRIDGE_CPU_MOCK_PASS`，且保留上述四个 false 的产品边界字段。
测试可用 fake subprocess 验证拒绝路径，但主工作区最终必须真实编译和跑完
17 项。ThreadSanitizer 是否能运行应单独记录，未运行/不可用不能标作通过；
其 shadow-memory 需求不能通过默默取消普通进程的资源边界来满足。

## 后续边界

纯 CPU mock 通过仍不解决 UE owner/teardown 的实际接入点、cache 共同同步、
真实 callbacks 重入、驱动 TLS 和 device-loss 根因。不会自动解除 GPU 暂停，
不会声称已经实现驱动 bridge 或 CARLA 支持。
