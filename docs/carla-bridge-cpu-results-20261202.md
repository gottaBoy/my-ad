# Bridge CPU Mock：实验与学习记录

日期：2026-12-02，运行目录使用 UTC。状态：审查问题已修复，
主工作区最终 17 场景与 243 项兼容测试通过。**这是 CPU mock 验收，
真实 UE/Vulkan bridge 仍未实现。**

## 这次究竟实现了什么

实现的是独立 C++ 练习程序。它使用一个专用线程和长度有限的任务队列，
把“调用方提交任务、等待结果、最后释放资源”的流程跑起来。
backend、handle 和状态码都是测试替身，没有调用真实 Vulkan 或驱动。
真实 UE/Vulkan bridge 仍为设计，没有改动 UE 调用链。

可以把调用方理解为送检人员，worker 是检验员，队列是只有一个等待位的
收件架。送检人员把材料副本和资源使用凭证交给检验流程：

- 材料副本（snapshot）：入口名称等可变内容必须复制，移动后重新绑定内部指针。
- 使用凭证（owner admission）：送检前取得，等待、结果消费和原路径处理期间
  都有效；关闭流程必须等这些操作结束。
- 原路径处理（fallback）：任务尚未被接受时，允许原调用方自己执行一次。
- 取消（cancellation）：只有尚未开始的排队任务能取消，移除并确认后才可 fallback。
- 结果消费（consume）：读取真实 mock 返回值、交接 handle，每个任务只允许一次。
- 关闭（shutdown/join）：关闭新任务入口，完成已接受任务，等待线程退出，再释放资源。

如果任务已经开始，超时只是诊断信号，不能让调用方提前返回、释放材料或重复执行。
这里验证的是程序的生命周期规则，没有模拟驱动崩溃或 GPU 故障恢复。

## 场景怎么读

每个场景启动独立进程。名称来自[固定契约](carla-bridge-cpu-contract.md)，
通过表示该场景内的检查成立，不表示整个自动驾驶系统通过。

| 场景 | 检查的问题 |
| --- | --- |
| `snapshot-move` | 原始材料改变或副本移动后，worker 是否仍读到正确副本？ |
| `unsupported-inputs` | 不支持的输入是否在发布任务前拒绝？ |
| `disabled-fallback` | 功能关闭时是否在调用方执行且仅执行一次？ |
| `startup-failure` | worker 启动失败时是否在接受前回到原路径？ |
| `allocation-failure` | 快照分配失败是否不会留下半个已接受任务？ |
| `queue-full` | 队列已满是否拒绝新任务，且不重复执行？ |
| `completion-visibility` | 提交前的数据、完成后的结果是否对另一线程可见？ |
| `spurious-wakeup` | 只有通知、没有完成状态时，调用方是否继续等待？ |
| `cancel-queued` | 取消赢得竞争后，worker 是否不再执行该任务？ |
| `deadline-running` | 开始执行后是否保持等待及资源，不偷偷重试？ |
| `recursive-submit` | worker 内递归提交是否拒绝，避免自我等待？ |
| `owner-shutdown` | 已关闭入口后，是否仍等待原调用方完成消费和外层操作？ |
| `generation-poison` | 旧 generation、已失效状态和失效后的排队任务是否拒绝执行？ |
| `result-propagation` | 成功、非零状态、失败带 handle、成功却空 handle 是否如实处理？ |
| `worker-exception` | 已接受任务出现异常时，是否报告 unknown 而不猜结果？ |
| `consume-once` | 是否不能重复消费同一结果或重复清理 handle？ |
| `joined-shutdown` | 两个已接受任务是否依次完成，worker 退出后才释放资源？ |

全部固定场景共 23 次 fake backend 调用，其中 5 次是原调用方 fallback。
计数按每个场景独立核对，不能只检查总数。补充编译测试验证固定命令之外的
细节，不增加生产入口的任意命令、场景或参数。

## 首次主工作区实测

这是修复前的历史记录，后续运行生成新目录，不覆盖它。

```text
code: 7588eb3
command: python3 -B scripts/carla/run_bridge_cpu_mock.py
run: artifacts/carla-bridge-cpu/bridge-cpu-20261202T125420Z-vc739yzg
status: BRIDGE_CPU_MOCK_PASS
native_integration: PASS
cases: 17/17
engine_integration: false
gpu_runtime_tested: false
carla_runtime_accepted: false
fault_reproduced: false
```

`PASS` 说明这些 CPU 场景和入口证据检查通过。随后独立审查仍复现了 maps
父目录 symlink 问题，说明跑通正常输入不能替代负测和代码审查。

## 审查如何改进实验

| 发现 | 处理与当前证据 |
| --- | --- |
| 畸形 maps 的超大设备号和链接循环异常逸出，结果残留 `RUNNING` | runner 修复 `6dc75b3`；主工作区负测验证完整 `FAIL`、阶段、原始证据和 exit 2 |
| maps 末端 no-follow 不能阻止父目录链接 | 原生修复 `f4a1c5a`；逐层目录 fd/no-follow，六类绝对/相对父级和中间级链接拒绝且不生成目标文件 |
| 取消请求的资源检查被其它 owner 引用掩盖 | 每请求独立 sentinel，去掉多余 owner 根引用，检查最终确认、fallback、外层作用域和调用方一次销毁 |
| poison 与并发原路径调用的边界需明确 | 确定性 gate 证明：决定点之前已提交的调用保留真实 status 17/handle 1701，排队和未来调用拒绝 |

资源寿命的证据必须排除无关 shared_ptr 的干扰：只要其它地方仍持有同一个
资源，资源没有销毁本身就不能证明取消任务正确保留了它。

ThreadSanitizer：原生 agent 报告使用同样 1 GiB AS hard limit 构建后，
运行时 exit 66，未进入场景。普通 runner 单独记录 `NOT_RUN`。
这不是 sanitizer 通过；确定性 gate 测试也不是所有线程交错的证明。

## 修复后最终实测

代码版本 `f4a1c5a`，通过 `make carla-bridge-cpu` 实际重新编译和运行。
本次约为 2026-12-02 13:14 UTC，即 America/New_York 的 08:14。
先前运行目录未覆盖。

```text
run: artifacts/carla-bridge-cpu/bridge-cpu-20261202T131427Z-t083kyqd
status: BRIDGE_CPU_MOCK_PASS
native_integration: PASS
cases: 17/17
raw exits: 17 个 0
fake backend calls: 23
其中 caller fallback: 5
engine_integration / gpu_runtime_tested / carla_runtime_accepted / fault_reproduced: false
```

本次输入 SHA256：

| 文件 | SHA256 |
| --- | --- |
| `bridge.h` | `f5350be5afa3e18dfa6337686a514fc3fa10f381e58ffd30103bf09a1b840289` |
| `bridge.cpp` | `c4b3f03a36c9505841a663a6275131c6aa3f750a30749b72d1a393b98b6fe0a1` |
| `probe.cpp` | `96855d2e21d65639abd9e7636a036e0e6ea25e8d42ce5f1dda57b34c7bf4e24d` |
| `run_bridge_cpu_mock.py` | `712324f041f669dc00a761431ec3b64a8788b26e496a72a7c971ccc2c713428e` |

产物 `bridge_cpu_mock` 为 1498904 字节，SHA256 为
`3bf99cae5309ed5c8aa97da7a688ffcb31a5b83417dbf4195090c882f7c13275`。
源码、controller、编译器和产物身份在执行前后检查未漂移；
原始 stdout/stderr、退出码、maps、实际 device/inode 和依赖 hash 均通过校验。
采样包含预期可执行文件与标准 C/C++ 运行库，没有 GPU/驱动映射。

本次 affinity 为 `[0,1]`；子进程 AS 上限 1 GiB、禁 core；
编译 CPU/wall 上限 60 秒，单场景上限 10 秒，总 child-command deadline
180 秒。编译单文件上限 64 MiB，运行文件和日志上限 4 MiB。
父进程限额/affinity 和同 UID 的 NPROC 均未改变。

最终主工作区回归：

```text
make test-carla-compat: 243 tests，通过，无 skip
其中 bridge native 9 项、bridge runner 34 项，真实 integration 不再 skip
make test-waymax: 44 tests，通过，无 skip
validate_craft_task.py ... --root .: VERIFIED
```

原生补充编译入口同时验证独立请求寿命、取消确认、poison 前已提交的
fallback、原样保留 null cache；`-DNDEBUG` 下强制检查失败仍为 exit 2，
无 PASS。目录 fd 的 close 失败未单独注入；未知 backend 部分副作用、
穷尽交错和 sanitizer 验证仍未覆盖。

## 文件怎么产生、有什么用

入口每次创建独立的
`artifacts/carla-bridge-cpu/bridge-cpu-<UTC>-<unique>/`：

| 文件 | 产生者与用途 |
| --- | --- |
| `result.json` | Python runner 记录总状态、每场景结果、hash、限额和错误阶段 |
| `run_bridge_cpu_mock.py` | 本次 controller 源码副本，用来定位实际执行版本 |
| `build/bridge.h`、`bridge.cpp`、`probe.cpp` | 本次受检 C++ 源码副本 |
| `build/bridge_cpu_mock` | 使用本机已有 GCC 编译的程序 |
| `compile/command.json`、`stdout`、`stderr`、`exit` | 固定编译命令、输出和真实退出状态 |
| `cases/<场景>/command.json` | 该场景实际命令及工作目录 |
| `cases/<场景>/stdout`、`stderr`、`exit` | C++ 自检输出、失败原因和真实退出状态 |
| `cases/<场景>/process.json` | runner 记录的超时、退出码及原始文件位置 |
| `cases/<场景>/maps` | 程序线程已 join 后的自身映射，独立核对实际可执行文件和系统库 |
| `tmp/` | 本次编译器临时文件目录 |

先看总状态和错误阶段，再看相应原始日志。exit 0、stdout 说 PASS、
总报告说 PASS 是不同检查，runner 要求它们与文件身份共同一致。
maps 只显示采样时刻，不能证明程序过去从未短暂加载过某个库；
本项目同时依靠受审源码和固定命令，未声称系统级 sandbox。

## 重放入口与剩余工作

```bash
make carla-bridge-cpu
make test-carla-bridge-cpu
make test-carla-compat
```

前者保留实际运行记录；后两者运行测试。均使用本机已有工具和小型 CPU 工作，
不安装依赖、不启动 Docker、UE、CARLA、Craft 或 GPU，不修改驱动。
编译与运行分别有文件限额，子进程最多使用两个 affinity CPU、
1 GiB 地址空间和有限 CPU/wall time；未设置同 UID 累计的 NPROC 限额。

本轮原生修复、补充证据、真实 17 场景和统一回归已完成，代码与记录按授权
统一提交、推送。原始产物留在 gitignored `artifacts/`，源码、测试和文档
进入 Git。真实 owner/teardown 接入、
所有 cache 用户共同同步、真实 callback 重入、驱动 TLS/device-loss 根因、
GPU 复测及 CARLA 产品验收仍不在此次 mock 的通过范围内。
