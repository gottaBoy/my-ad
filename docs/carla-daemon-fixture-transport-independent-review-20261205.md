# Daemon fixture B 准备代码独立审查

审查日期：2026-12-05，America/New_York；作者报告使用2026-12-06/Asia/Tokyo。
任务 `task_2f0a763f9562` / dispatch `ctx_671c139e6623`。

## 发现

### P2-1：接受的结构值能产生自身 validator 无法重放的失败证据

位置：`scripts/carla/observe_daemon_fixture.py:105-110`、`:282-299`、
`:582-594`、`:645-649`，以及`:821-826`。

`_result_record`只检查samples容器种类/长度，没有保证其内部值符合raw JSON语法。
invoke先把这些值写入rows，随后monitor才检查数字类型；失败会进入INCOMPLETE，
但finish仍将非法结构值原样JSON编码。validator复用冻结A的JSON reader，
禁止任何float和超过MAX_INT的整数，因此不能读取该模块自己返回的raw。

独立复现一：保留原P脚本，只把C:P2的第一个磁盘样本at_ms改为0.0，
并保留该命令原returncode=-9。SyntheticIO构造成功，实际fake调用为：

```text
R:setup, C:P1, R:source_begin, R:manifest0, R:manifest1,
C:P2, C:P5, R:source_end
```

流程返回INCOMPLETE，raw确实保存-9及at_ms=0.0；
`validate_evidence`随后报
`PreparationError: invalid bounded JSON: float/nonfinite JSON`。
因此它不是仅拒绝一个坏输入，而是发出了不可由自身协议验证的Evidence。

独立复现二：`entry_as=(9223372036854775808,9223372036854775808)`被as_entry接受。
流程执行R:setup后返回INCOMPLETE，但raw的entry_as超出A JSON整数范围，
同一validator报`invalid bounded JSON: JSON integer range`。
本例只说明公开synthetic输入域与wire域不一致，未测量或更改任何实际rlimit。

影响：失败账中的原退出仍在字节里，但统一reparse不能认证这份账；
首轮returncode类型预检的修复没有覆盖所有进入raw的结构字段。
这发生于已交付的纯fake协议，不是对尚未实现live adapter的指责。

窄修正建议：在任何fake dispatch之前，对所有将写入raw的结构值执行
有界、JSON兼容的类型/深度/整数范围预检，尤其samples；
对不可表示的AS输入先明确拒绝，或另定有界wire表示。
不要放宽冻结A的JSON reader，不要把实际AS值截断/提限来掩盖输入问题。
若选择记录非法结构而非预拒绝，必须使用明确有界、可重放的错误表示。
回归应允许“无dispatch的明确拒绝”或“可被自身validator重放的INCOMPLETE”，
不能接受先运行再输出不可验证账。

### P2-2：阶段总输出仅在收尾检查，合法单流能导致无失败 Evidence 返回

位置：`observe_daemon_fixture.py:559-594`、`:645-675`、`:706`。
每流prefix有界，但未在接纳事件时为阶段raw/receipt总预算预留空间。
finish先构造完整JSON，才检查P4MiB/F8MiB；它在_guard之外，
超限抛PreparationError，调用者得不到Evidence/INCOMPLETE receipt。

独立复现使用每份恰好1MiB的两manifest：
保留各自正确binary MD5条目，另添一个合法ASCII未知路径条目，不跟随其路径。
同时更新source descriptor的size/SHA/MD5；直接parse_sources通过。
setup/source begin/end/info补合法JSON空白到各64KiB，
version补到256KiB，10个operation的stderr各64KiB。
每流均在现有cap内，manifest共享行数也在512以内。

SyntheticIO接受后，P实际fake调用完整10项/P1-P5均执行；
最后`flow.finish`在第649行报`raw output budget`，没有返回Evidence。
这不是旧日志/实际来源丢失的声明；它证明当前synthetic协议的聚合失败保留未闭合。
per-stream cap不能代替base64膨胀、事件metadata及receipt的阶段共同预算。

建议在dispatch/接纳结果前维护原阶段共享预算和失败receipt预留，
明确已观察prefix、observed/truncated/原exit如何保留；
或对有限synthetic脚本在零dispatch时预拒绝超容量输入。
不要仅catch收尾错误后造一份缺原账的成功/空receipt，也不要提高4/8MiB来通过。
实际adapter的streaming/发布仍是以后任务，本修正只需闭合现有纯内存接口。

### P3：环境64KiB界限在完整序列化之后才检查

位置：`observe_daemon_fixture.py:94-98`。
128个mapping条目没有限制每个key/value或总字符量；
NUL检查先构造k+v，随后canonical(inherited)完整JSON/bytes分配，
最后才检查65536B。任意长str会先消耗与输入规模相称的额外分配。

独立小型probe使用`{"HOME":"x"*65537}`，给serializer装仅用于观察的立即失败marker。
预期在显然过大的输入上先PreparationError；
实际到达canonical，触发`AssertionError: oversized environment reached serializer`。
这证明检查顺序，不是一次真实OOM或实际HOME修改。

建议先限制key/value长度及保守的总输入/编码成本，避免k+v和无界JSON临时对象，
再做精确canonical字节检查。保留HOME值/存在状态的规则不变：
过大显式输入应拒绝，而不是改写/清空用户变量或记录秘密内容。

## 范围与正向核对

精确候选 `3b47a24bc3b787e454ecd0f5770629e07fef4b6d`。
先确认工作区干净，起始HEAD `5f79d454a788a26f9aff36aac74836ed3b727c7c`；
未merge/cherry-pick整个root，测试使用最小精确Git export
`/tmp/carla-daemon-b-review-LZ9xKC`，仅B module/tests/report及冻结A module。

已读授权边界 `/tmp/carla-daemon-fixture-transport-implementation-20261205.txt`，
先stat为5338B普通文件。按它区分准备代码与live：
未实现Popen/HTTP、streaming/nofollow/held-fd、发布/watchdog/磁盘/来源读取，
是明确开放范围，本审查没有将这些未交付live能力本身列成缺陷。

| 候选文件 | Bytes | SHA256 |
| --- | ---: | --- |
| observe_daemon_fixture.py | 38836 | `0db89b49fb9a7316192ad8349caca6b4bd4c1ce152e9d450c4e72e00b7256156` |
| test_carla_daemon_fixture_transport.py | 38037 | `9b2f0f7e00a4b8d3e2059d3a085f1f66ef4f774002cb36f8ab8fac7163ce61cd` |
| 实现报告 | 20785 | `ef4c5afa3779e369a0454420b4da7df3f85729a6cfa315a538888910dccac467` |

默认PLAN_ONLY不生成packet或目录，execute和PausedLocalAdapter无条件PAUSED，
临时改_LIVE_REVIEW_PIN也不启用；只接受精确SyntheticIO，没有任意backend/argv/path。
固定P5/F14、26HEAD、config/host和无禁用命令的表格符合准备边界。
HOME/home/CODEX_HOME值与存在性保持，清除指定覆盖但不输出环境秘密；
AS仅作为显式synthetic输入，不调用setrlimit或提限。

create发出前置UNKNOWN；非零/timeout/信号/异常/无完整成功ID均不进NO_EFFECT，
本版没有NO_EFFECT classifier。UNKNOWN不进入F8-F13，保留image/load未知。
只有owned full-ID、同run/image/config/never-started复验和普通rm确认后，
才具备image cleanup门槛；未发现该正向状态机的新越权分支。

虚拟时钟保留原duration并夹紧P60s、F90+30/120s；
迟到rc0、F14窗口不足、原退出None/负信号/KeyboardInterrupt等已有覆盖。
它只是事件模型，不是实际monotonic watchdog/reap证明。
同样，source tuple/nofollow/fd/磁盘样本皆为SYNTHETIC声明，
外部P receipt pin及A hash只约束假账完整性，不认证物理来源。
四个live/capture/build/production权限始终false。

## 实际执行与失败记录

每次都在专用Python父wrapper、非setUpModule内设置更紧继承：
2 affinity CPU、AS1GiB、CPU10s、core0、file16MiB、外层wall20s；
实际完整run打印affinity `[0,1]`及上述soft/hard值。

```sh
timeout --signal=KILL 20s env PYTHONDONTWRITEBYTECODE=1 \
  python3 -I -B -S /tmp/carla-daemon-b-full-runner.py
timeout --signal=KILL 20s env PYTHONDONTWRITEBYTECODE=1 \
  python3 -I -B -S /tmp/carla-daemon-b-independent-negatives.py
timeout --signal=KILL 20s env PYTHONDONTWRITEBYTECODE=1 \
  python3 -I -B -S /tmp/carla-daemon-b-aggregate-negative.py
```

| 本轮命令 | methods / skip | 实际结果 | monotonic秒 | exit |
| --- | --- | --- | ---: | ---: |
| 最终完整作者30方法 | 30 / 0 | 30 PASS，0 failure/error | 0.955879 | 0 |
| samples/AS/env三项独立负例 | 3 / 0 | 2 ERROR，1 FAIL | 0.015393 | 1 |
| 阶段聚合预算独立负例 | 1 / 0 | 1 ERROR | 0.085484 | 1 |

四项独立负例是**缺陷复现**，不是修正验证或通过；原始异常/exit1如实保留。
没有把不同运行合成“34通过”，没有重复旧大suite/native/A21，
也未累加作者历史25/27/28/30结果。作者首轮失败和实现报告原文不改。
独立probe源码均在上述/tmp文件，可直接在同一精确export和限制下复核。

其他检查：status、精确Git show/stat/export、新文件SHA、默认
`git show --format= --check 3b47a24b`均exit0；
父到候选name-status仅三个A。
从bb450e3到候选对A三文件、metadata module/tests、旧private/inventory/runner/task、
config/Makefile的diff为空，exit0；其余既有tracked内容也无修改。
没有接入registry/catalog、改生产capture或修改任何使用输入。

## 保全与后续

只新增本独审报告，不修作者代码，不改A、计划、旧独审或旧metadata生产文件。
未读实际source/proc/bin/package、SDK/NuGet/third_party或旧attempt；
没有真实Popen/socket/Docker/systemctl/dpkg、P/F/production、native、
XML/.NET/UE/link/CARLA/RPC/GPU、安装下载或系统配置动作。
测试的manifest大路径与binary字符串均为内存合成，从未跟随或打开。
外层timeout/Python及Git是授权审查工具，不是被测transport或P/F动作。

应由原作者先修复上述纯fake协议问题并提交定向回归，再独立复审。
真实adapter、物理来源/权限、streaming/held-fd/原子发布/watchdog与磁盘采样仍OPEN，
不应通过填JSON或打开pin绕过。
T7.5及16项整体开放验收不因30项通过而关闭，live/runtime保持PAUSED，
生产14/41/82/38/120s预算不扩展。
