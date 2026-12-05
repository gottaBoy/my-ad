# Context replay 父进程门槛窄修正

日期：2026-12-05，本机 Track B，任务 `task_e4021fb82ee9` /
dispatch `ctx_f95930943cf5`。本轮只验证父资源门槛：
**PARENT_GATE_MOCK_ONLY，9 methods / 0 failure / 0 error / 0 skip，raw exit 0**。
没有重跑 native 七方法、默认 checker、旧 suite 或 source-native 编译。
作者交付修正，P3 是否独立关闭仍由原审查者定点复审决定。

## 基线与精确范围

开始工作区 clean，HEAD 为
`a29fe15c97fc56a6751b085265c43737d04f8d53`。
只 cherry-pick 指定独审
`bca0868c92e0c7e181a576a002b219cb17511cb3`，本地生成
`76ad7c29cd16e1da37ddf69d20f83e34b9e71600`，没有冲突，
只新增该独审报告，没有 merge root 或其他工作。

本轮修正 commit 只含：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| tests/test_carla_context_replay_binding.py | 19496 | `0ab93d2ad2ff33d35a6cce2aec38e6e964150260962a4fba1aabe6ce790f6ead` |
| docs/carla-context-replay-parent-gate-fix-20261205.md | 最终回执记录 | 最终回执记录完整 SHA，避免自身 hash 自引用 |

旧 test 身份为 13485 B /
`22ed72df844b8ac1feb188c33db3218683caadf8a1147025ce76e1052f4a8ee2`。
checker、fixture、作者实施报告、独审报告、冻结六输出、canonical、旧 ledger
都保持原字节；不改 Makefile、生产 API、ORIGINAL 或 root main，不 push。

## 缺口与门槛行为

独审指出旧 setUpClass 只检查 affinity 数量、AS soft 和 CORE soft，
漏掉 CPU、FSIZE 及所有 hard 值。两种真实 setup 的纯 mock 复现分别为：

```text
affinity={0,1}
AS=(1GiB,1GiB), CORE=(0,0), CPU=(-1,-1), FSIZE=(-1,-1)

affinity={0,1}
AS=(1GiB,-1), CORE=(0,-1), CPU=(35,-1), FSIZE=(64MiB,-1)
```

旧实现能进入 mock read_sources 哨兵；这是保留的历史失败事实。
正式 main 会先限制专用进程，因此原正式七方法结果仍有效。
本轮不重写旧报告，也不把旧七方法冒充新版本的整套 native 结果。

新 setUpClass 在创建任何目录之前先要求非空 affinity 且最多两个 CPU，
然后逐项读取下表 soft/hard：

| 项目 | soft 与 hard 必须同时满足 |
| --- | --- |
| RLIMIT_AS | 有限非负整数，均不超过 1073741824 B |
| RLIMIT_CORE | 均为 0 |
| RLIMIT_CPU | 有限非负整数，均不超过 35 s |
| RLIMIT_FSIZE | 有限非负整数，均不超过 67108864 B |

同时拒绝缺失/不完整 pair、None、RLIM_INFINITY、负值、
任一超过上界的值或 soft 大于 hard。允许相等和更紧继承。
此逻辑只调用 sched_getaffinity/getrlimit，不调用任何 setter，
不设置或恢复共享解释器的资源、环境或 affinity，也不刷新累计 CPU 预算。
通过后才执行原 mkdtemp/source/package/build 路径。

## 纯 mock 证据

新增独立 `ContextReplayParentGateTest`，9 个方法调用真实
`ContextReplayBindingTest.setUpClass`，未复制出一个替代门槛。
affinity/getrlimit/NATIVE 仅在各次调用的 ExitStack 中 mock，退出即恢复；
合法输入在 mock mkdtemp 的专用 Accepted 哨兵处停止。
拒绝输入要求抛出 bounded-parent AssertionError，并断言 mkdtemp 未被调用。
两条独审触发均改为拒绝，不再抵达 read_sources。

| 新方法 | 覆盖 |
| --- | --- |
| test_review_infinite_cpu_and_file_rejected_before_directory | 独审第一例 |
| test_review_unbounded_hard_limits_rejected_before_directory | 独审第二例 |
| test_each_missing_infinite_negative_or_wide_soft_limit_rejected | 四资源分别单独 None / infinity / -2 / maximum+1 |
| test_each_missing_infinite_negative_or_wide_hard_limit_rejected | 四资源分别单独 None / infinity / -2 / maximum+1 |
| test_missing_or_incomplete_limit_pairs_rejected | 四资源分别 None / 空 pair / 单项 / 三项 |
| test_empty_missing_or_excess_affinity_rejected | 空、缺失、三个 CPU |
| test_exact_limits_and_two_cpus_accepted_at_directory_sentinel | 相等上界、两个 CPU 接受 |
| test_tighter_soft_hard_and_single_cpu_accepted_without_writes | 更紧 soft、更紧 soft/hard、单 CPU 接受 |
| test_inverted_soft_hard_pair_rejected | 三个非零资源分别 soft>hard 拒绝 |

每次调用均以失败哨兵禁止并断言未调用：
C.read_sources、C.prepare、build_prepared、builtins.open、os.open、
Path.open、Popen、socket、setrlimit、prlimit、sched_setaffinity、
putenv/unsetenv、环境映射的 setitem/delitem。
未创建真实目录、未准备 package、未读取原源、未创建回归内部子进程或 socket，
未写真实资源/affinity/环境；LAST_AUDIT 保持同一对象。
被测门槛没有额外命令、路径或执行入口。

原 main 仍只装载原 ContextReplayBindingTest；没有将本轮 mock 结果计入
旧 native 方法数，没有在共享 unittest 进程中运行 main 或修改其环境。

## 唯一测试执行

固定 supervisor 只启动一个专用 Python 子进程，复用仓库已有 `limits`，
在 preexec_fn 施加 file 16 MiB / CPU 10 s，AS 1 GiB、core 0、最多两个
affinity CPU，保留更紧继承。subprocess.run 的外层 wall timeout 为 20 s。
启动环境固定 PATH/LANG/LC_ALL/TZ/PYTHONDONTWRITEBYTECODE，不继承 LD 注入项。
这些限制只设置在专用测试子进程，不修改共享父解释器。

实际子进程 argv 为 `/usr/bin/python3 -B -c <固定脚本>`；
完整脚本/argv 逐字保存在下面 JSON receipt。
脚本先输出实际 resource/affinity，再只装载：

```python
suite = unittest.defaultTestLoader.loadTestsFromName(
    "tests.test_carla_context_replay_binding.ContextReplayParentGateTest")
result = unittest.TextTestRunner(verbosity=2).run(suite)
```

实测外层 profile：

```text
affinity [0,1]
AS     soft=1073741824 hard=1073741824
CORE   soft=0          hard=0
CPU    soft=10         hard=10
FSIZE  soft=16777216   hard=16777216
wall timeout 20 s
```

首轮且唯一测试执行结果：

| 指标 | 实际值 |
| --- | --- |
| 方法数 / failure / error / skip | 9 / 0 / 0 / 0 |
| unittest 显示运行时间 | 0.091 s |
| 含模块载入和方法执行的脚本计时 | 0.150050523 s |
| supervisor 启动至回收计时 | 0.202246818 s |
| 专用子进程 raw exit | 0 |
| stdout / stderr | 327 B / 1801 B；stderr 为 unittest 正常逐方法输出 |
| owned children reaped | true |
| native 编译或运行 | 无 |
| ORIGINAL 正文读取 | 0 B |

保存的原始证据：

```text
/tmp/carla-context-replay-parent-gate-20261205.json
/tmp/carla-context-replay-parent-gate-20261205.stdout
/tmp/carla-context-replay-parent-gate-20261205.stderr
```

没有 timeout、137、失败或重试；不会把预期门槛拒绝当 native crash。
唯一真实 Popen 是授权的外层固定测试进程启动，
回归内部 Popen 被 mock 禁止；完成后 waitpid 确认无 owned child。

## 静态检查与保全

实际 `python3 -B -c` AST 定点比较 exit 0，输出 `AST_TARGETED_PASS`：
14 个旧定义保持一致，包括原 native helpers、main，
以及 ContextReplayBindingTest 除 setUpClass 外的全部方法。
新 setup 没有 setrlimit/prlimit/affinity/environment setter 属性调用。
AST 检查只读 repo test 和 Git 中旧 test，不运行 native 或读取 ORIGINAL。

`git diff --check` exit 0，默认 whitespace 策略无 waiver。
`git diff --exit-code 76ad7c2 -- . ':(exclude)tests/test_carla_context_replay_binding.py'`
在新增本报告前 exit 0，证明除 test 外所有已跟踪内容未改；
新增本报告后的两文件 scope、staged check、commit check 与 clean status
在最终交接回执固定。

再次核对以下保全身份：

| 保持不变的交付 | SHA256 |
| --- | --- |
| 原 checker | `8ffbcfe477c7ba07a022e713af1726be6f48c8a8cb31598db28413268d23730b` |
| 原 fixture | `b3d853301bca56b9c58249ea27b87bfb187e972396610d2a6ca4968f1a7c5914` |
| 原作者实施报告 | `b6117e5acf86a74ac3a2d472cb5f54feb1f330503710d41bbc8da40271ab7f63` |
| 本地 cherry-pick 的独审报告 | `9a8f5a5d1a76aeffe3f31552daae054b9a73492fe2997ca6d54d504c50848bbf` |

ORIGINAL 本轮授权与实际新增均为 **0 B**。
监督历史已知 **7865762 B / 8388608 B** 保留，余 **522846 B**
不授权重跑 948462 B 的 source suite；未读取 package 全文。
旧 UNKNOWN 重复 I/O 仍 UNKNOWN，不重置旧 ledger 或源去重集合。
本轮只读 repo 测试/helper、精确独审与派生 receipt；不将此类读取计为原源读取。

本修正仅交付父门槛和纯 mock 证据，待原独审者定点复审及 root 协调集成。
真实 UE 宏、ABI/DSO、线程/queue tail、bootstrap producer、driver/GPU 与整体寿命
仍按旧报告 OPEN；没有扩大生产 14/41/82/38/120s，
没有 UE/UBT/.NET/Docker/SDK/package/native 编译、系统来源探测、安装下载，
没有改生产 API、dirty Pipeline、旧 build003/E5/catalog 或 root 接线。
