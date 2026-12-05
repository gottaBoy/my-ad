# T9 三项 P2 修正独立复审

日期：2026-12-06。任务 `task_b486ef293f12` / `ctx_c20bc403f408`。
原三个具体反例在精确候选 b3746a0 上已关闭；另发现两项相邻 P2，
均用禁止 Popen 的夹具复现，不能据正常进程回归通过关闭。
公开入口仍为 PLAN_ONLY / PAUSED，未发现 CPU 失败记录升级成 CARLA/GPU 成功的路径。

## 新发现

### P2-R1：stop 内部中断或信号错误仍跳过终止与回收尾部

位置：`scripts/carla/runtime_acceptance_supervisor.py:220-271`，特别是
`:231`、`:238`、`:247`、`:252-265`；
`scripts/carla/runtime_acceptance_plan.py:625-639`。

外层编排现在正确隔离 server.stop 异常，随后尝试 raw_exit/evidence。
但实际 supervisor.stop 的 finally 仍只记 wall/log 并关闭管道和 selector。
在 TERM 后的 `_drain` 抛 KeyboardInterrupt，或 `_signal` 的 killpg 抛
PermissionError 时，后面的有界 KILL、最终 poll/reap、group absence 和 stop
字段均被跳过。raw_exit 已改为 WNOWAIT 观察，不会代替遗漏的回收。

独立复现经过完整 `_run_fixture_aba` 和真实 stop helper：
使用无进程 ProcessServer 适配、一个始终存活的 ignore-term 模型，
实际 waitid/getpgid/getsid/killpg 均由 mock 提供，所有 Popen 被禁止。
分别在 stop 内部 drain 中断及 TERM 信号失败，两种结果均为：

```text
signals attempted = [(Popen-owned group, SIGTERM)]
process.poll calls = 0
supervision.server_exit = None
supervision.stop_exit = None
supervision.reaped = False
supervision.group_absent = False
stdout/stderr closed = True
leg statuses = [FAIL, NOT_RUN, NOT_RUN]
```

失败被外层诚实记录，validator 保留 CPU HARNESS_FAIL，也拒绝 CARLA_RECORDED。
这没有误报总体通过，但没有完成所声明的独立进程清理尾部。
作者 `test_review_p2_cleanup_interrupts_preserve_all_independent_tails`
中的 server-stop 注入在原 stop **返回之后**；该测试不能覆盖这里的中断。
本次没有启动真实中断进程、异常死组长或孤儿；上述为实际 helper 控制流证据。

实用修复：在 stop 内部对 drain/信号/等待故障分别记账，并保证后续独立的
授权终止、可行的 reap 与最终事实采集仍在原剩余期限内尝试。
先保留失败，再关闭最后仍需使用的流/selector；不能因外层已经捕获异常就认为
子进程已回收。权限/身份/期限不足时保留 None 与未确认状态，不续开预算、
不杀无归属进程、不执行下一条 A/B/A。

### P2-R2：外部 reap 后会把未知原始退出写成零

位置：`scripts/carla/runtime_acceptance_supervisor.py:133-147`、
`:252-264`、`:273-276`。

`_peek_exit` 遇到 ChildProcessError 正确撤销组信号归属并记失败，
但其后 stop 无条件调用 Popen.poll。当前 Python 的真实 `_internal_poll`
在 waitpid 返回 ECHILD、无法取得子进程 wait status 时，按其 API 内部回退
将 returncode 置0。这里没有将这个合成值与实际内核退出状态区分。
stop 随后写 server_exit=0/reaped=true；若组已消失，还返回 stop_exit=0。
group-ownership 错误仍在，总体编排仍应失败，但原始退出事实已经被改造。

独立复现没有 fork/Popen：用真实 Popen 类的 `__new__` 建立无进程对象，
用实际 `_internal_poll` 方法，唯一 waitpid 回调抛
`ChildProcessError(errno.ECHILD, ...)`；waitid 同样抛 ECHILD。
mock 组已消失，有限模拟时钟，不发送任何信号。
观察到：

```text
group-ownership / ChildProcessError retained = True
nonzero signals = []
stop return = 0
raw_exit() = 0
record.server_exit = 0
record.reaped = True
record.group_absent = True
record.stop_exit = 0
```

这使用实际 Popen 的 ECHILD 分支，不是仅手写一个返回0的假 poll。
未产生真实 externally reaped child；不把它当作孤儿/真实异常进程实验。

实用修复：失去 wait ownership/status 后建立 sticky UNKNOWN/失败，
不要从 Popen 的 ECHILD fallback 取得“原始0”。
保留最后一次确实取得的 waitid 状态；没有实际状态则保留 None，
stop 不能因合成0改为成功。仍须拒绝失去归属后的组信号，沿用原期限与失败记录。

## 原三个 P2 的精确结论

| 原发现 | 原触发复审结果 | 保留边界 |
| --- | --- | --- |
| sensor stop 的 KeyboardInterrupt 跳过所有清理/停服 | CLOSED：原 stop 中断后继续独立 destroy、settings、server stop/raw/evidence，A1 FAIL，B/A2 NOT_RUN | 实际进程 stop 内部故障仍有 P2-R1，不能扩大为所有进程中断均已安全回收 |
| coherent reseal settings 值类型伪造成功 | CLOSED：max_substeps=True、substepping 字符串均拒绝；合法原/恢复 delta=None 通过 | 只证明固定 settings-map 协议，不证明真实 CARLA 配置/物理行为 |
| 已死组长但 owned group 尚在时不发清理信号 | CLOSED：实际 `_peek_exit` 经 WNOWAIT 保留组长锚点，TERM→KILL 走已证明的 Popen group，raw7 与 stop124 保留 | 只对无进程分支及正常真实固定模式复核；外部 reap 的 UNKNOWN 保全仍有 P2-R2 |

settings 修正位于 plan.py:298-318、:707-709、:736-741：
三份 snapshot 分别校验精确键和严格值类型，只有 fixed_delta_seconds 可为 None；
非空 delta、substep capacity 及固定应用字段另行核对。
原两个语义负例显式以新 descriptor reseal 后仍拒绝，
没有把这个语义验证误写成绕过外部 pin 的测试。

组归属修正的正向证据：

- start 以实际 Popen.pid 核对 PGID/SID 三者相同，不读取 readiness 数字来授权杀进程。
- 独立死组长模型使用实际 `_peek_exit`，核对每次 waitid 参数精确为
  P_PID、该 Popen.pid、WEXITED|WNOHANG|WNOWAIT，最终只调用一次 poll；
  在 signals 完成前不回收身份锚点。
- 错误 SID、缺 wait ownership、原期限已过的模型均不授权信号。
  预先退出0和7的作者分支回归也独立执行，保留原值和强制清理失败状态。
- 固定 descendant 自身 alarm=1s、sleep0.2s 后 _exit；正常 live 父方在 finish
  中 waitpid。真实验证只用这些固定、自身有界模式，没有实际异常死组长分支。

## 精确源码与历史

开始时已有工作区干净，HEAD 为
`42dfaac61f521fa86620e06fd08dfd695a644e37`。
只 cherry-pick 指定 `b3746a0ec796691b2982b2784383135cfb2488c5` 为本地
`c8742ae`，没有冲突、没有编辑作者生产代码或 root。
此前两份候选2b9d990/f0bf47d和原独审已在本分支，不再次应用。

| 精确候选文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/runtime_acceptance_plan.py` | 55385 | `63850e67f0bf35ffdd4a4d2961d369671ce9afb5c491e08943c68be4850d75fb` |
| `scripts/carla/runtime_acceptance_supervisor.py` | 14752 | `8f5abb22ccc4f329f58ea51488d06b1da2f5bc330f05fb9d518159d3a2886281` |
| `tests/test_carla_runtime_acceptance_plan.py` | 45231 | `75400e9ab771af72e6c3e2ae593fe5f29dbe4a7bb41315bc8bd1cbc628499bb0` |
| `docs/carla-runtime-acceptance-learning-20261205.md` | 28732 | `87cde72dc1055fb3c10dc2bcfed3e45a882b318e2d13a3aa1c0dcfdf2d3b918c` |

四份实际工作区字节与作者精确候选 `git diff --exit-code` 为0。
原 eff4853 T9 报告及42dfaac调用图报告相对42dfaac均无修改；
原发现、测试失败历史和读取账没有被回写。本次不新增 third_party 正文读取。

## 实际验证

先运行无进程阶段：

```sh
timeout 20s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-t9-p2-rereview-taskb486-no-process.py
```

该固定审查脚本 SHA256：
`67b594882e588e9b1bee1777ef732124042ab968449743f446c7d454a7f78eab`。
执行了作者三个原 P2 方法及六个独立方法，合计
**9 methods / 0 skip / 0 failure / 0 error / 0.519s / exit0**。
六方法包括原三个反例重建、stop 内部两种故障、
真实 Popen ECHILD 无进程分支、丢失归属/错误SID/过期拒绝。
所有 Popen 被禁，killpg 只记参数，绝不委托系统。
缺陷断言为 OK 表示问题成功复现，不表示修正已完成。

然后只执行一次最终26方法模块及正常固定模式回收观察：

```sh
timeout 45s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-t9-p2-rereview-taskb486-process.py
```

该固定审查脚本 SHA256：
`d5a33c53a4358f443065b8ea18be7e87c7e5c0775061322a90552445096f2dba`。
结果 **26 methods / 0 skip / 0 failure / 0 error / 3.427s / exit0**。
前一阶段的三个作者方法与本套重叠，不相加为35个独立产品方法；
作者的26/2.786s及更早22/26方法结果也不算本次执行。

观察器只允许固定当前 Python/runpy child 与三个固定 CLI argv，正常委托 Popen；
每次非零 killpg 仅取跟踪的 Popen group，并重新核对实际 PGID/SID。
没有改变 child 的正常运行、替换 stop 结果或进行故障下的真实杀进程实验。

实际观察：

```text
Popen total = 16 = fixed CPU 13 + CLI 3
unreaped_at_suite_end = []
observer_reaped = []
owned CPU groups absent = 13
nonzero signals verified owned = 14
raw CPU exits = [0,0,0,0,0,0,0,0,7,-9,-9,0,0]
```

四个固定后代由仍存活的父方 waitpid，stdout 原记录为：

| descendant PID | 原始 wait status |
| ---: | ---: |
| 1779865 | 15 |
| 1779867 | 15 |
| 1779869 | 15 |
| 1780040 | 0 |

前三个是正常组 TERM 时回收的原始 status15，不能写成后代正常 exit0；
最后一个是自然有限退出测试的 status0。
crash 保留 server=-9；ignore-term 保留 server=-9/stop124/forced_kill=true；
exit7 保留7。readiness/log失败仍停止A/B/A，日志上限8192B不变。
没有执行旧真实 SIGSEGV 夹具，也没有以意图替代实际退出。

父实际 affinity=[0,1]，AS软硬均1073741824、CPU均20、core均0、
file均16777216，外层wall45s；无进程阶段CPU更紧为10s、wall20s。
子 readiness 显示至多2CPU、AS1GiB、CPU5s、core0、file4MiB；
保留更紧继承限额的回归通过。所有真实会话已经结束，没有需继续拥有的测试进程。
有限模拟时钟仅用于无进程控制流，不能作为真实停止耗时或进程消失的测量。

`git show --format= --check b3746a0...` 默认空白检查exit0；
最终候选身份、原报告保全与新报告暂存空白检查另行完成。
未因工具失败重跑以抹去结果，本次两条验证命令都一次完成。

## 剩余范围

建议修复 P2-R1/R2 后再确认这份 T9.1 准备代码的相邻进程失败路径；
这是独审发现，不是新增用户许可流程。PLAN_ONLY、--execute无条件PAUSED、
RECORDED_REVIEW=None、CPU-only origin/监督kind在最终26方法中保持。
没有新增 backend/任意命令或路径权限；失败记录不能成为 CARLA_RECORDED 成功。

本次只新增本独立复审报告，不修作者代码、不自动集成root，不改已有两份审查历史。
未执行 CARLA import/RPC/server、Docker/socket、SDK/NuGet/.NET、UE/compiler/link、
driver/GPU、网络安装或系统改变；14/41/82和38次生产预算不变。
完整T9.1/T9.2、T7/T8、最终 source/tool/ELF/ABI/DSO/data cohort 与真实运行仍OPEN。
