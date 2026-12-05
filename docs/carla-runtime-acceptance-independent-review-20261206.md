# T9 PARTIAL 默认关闭准备独立审查

日期：2026-12-06。本报告仅审查准备代码、记录校验与固定 CPU 夹具，
没有执行 CARLA、RPC、GPU 或真实服务器。结论为三项 P2 待修；
当前公开入口的 PLAN_ONLY / PAUSED 边界没有发现具体绕过。
本报告不关闭完整 T9.1、T9.2、T7/T8 或源码到二进制绑定。

## 发现

### P2：清理阶段 KeyboardInterrupt 可跳过停服及原始退出采集

位置：`scripts/carla/runtime_acceptance_plan.py:502`、
`:539`、`:610`。

运行正文捕获了 KeyboardInterrupt，但最外层 finally 先直接调用
`adapter.cleanup(...)`。其中 `_cleanup_call` 以及其他清理捕获只处理
Exception；传感器 stop、destroy、恢复 settings 或相邻调用中的中断可以直接
退出这个 finally，后面的 server.stop、raw_exit 和 evidence 均不会执行。
这也使注释所述各清理调用独立尝试不成立。

实际使用现有 API/Server 内存夹具，将 Actor.stop 改为抛出 KeyboardInterrupt。
`_run_fixture_aba` 传播中断；server 只有 start/ready、没有 stop 事件，
raw_exit 从未被调用，三个 actors 仍在，同步模式也未恢复。
这次复现禁止所有 Popen，没有启动进程或真实 API。

实用修复：用独立 finally 保证一次客户端清理中断不能阻止 server stop、
原始退出与监督事实采集。把中断保留为失败，继续尝试独立的 owned actors/
settings 清理；不得把中断转成通过，也不得自动开始下一条 A/B/A。
server.stop 或证据采集自身被中断的尾部也需要同样的失败保全。

### P2：记录校验未验证 settings 值类型，可接受不可能的成功记录

位置：`scripts/carla/runtime_acceptance_plan.py:298` 与 `:720`。

实际采集的 `_settings` 严格要求五个 bool、合法有限数值和整数 max_substeps；
`validate_result` 却只比较原/恢复快照、检查原字段集合，以及覆盖三个同步字段
后比较 applied 快照，没有执行同样的值类型检查。

从完整有效的 CPU 结果出发，同时修改 A1 的 original_settings、
applied_settings、restored_settings：

- `max_substeps=True`；
- `substepping="not-a-bool"`。

两个子场景重新编码后，各自以新的预期 descriptor 调用实际 validator，
均返回 `RECORDED_CPU_FIXTURE_VALID` / `observed_outcome=HARNESS_PASS`。
`runtime_acceptance` 仍为 false。这是语义校验缺口，复现显式更新外部传入的
测试 pin，**不是**声称能绕过已有外部固定哈希。

实用修复：提取或复用不依赖 CARLA 对象的严格 settings-map 校验，分别校验
original/applied/restored，再验证恢复与固定字段关系。保留
fixed_delta_seconds 可为 None 的合法原设置，不让 Python bool 充当整数。

### P2：组长已经退出但进程组仍在时，固定监督器不发送清理信号

位置：`scripts/carla/runtime_acceptance_supervisor.py:184`，
特别是 `:192`、`:196`；固定后代正文位于 `:235` 至 `:245`。

TERM 与 KILL 两处均只由 leader.poll() is None 触发。若组长已经退出、
`_alive()` 仍确认组存在，stop 只等待到期限，然后返回 stop_exit=124、
group_absent=false，整个分支不会发送信号。固定 descendant 在 fork 后进入
无限 pause 分支；正文没有给它显式的有限退出条件，而父方 waitpid 只在
正常 TERM handler 内。不能把父方 alarm 声明当作这条后代分支已经有界回收。

为避免制造孤儿，本次只用实际 stop helper 的无进程控制流夹具：
poll/returncode=7、_alive=True、有限模拟时钟、拦截 killpg。
结果是 stop124、reaped=true、group_absent=false、发送信号列表为空。
这证明具体分支，不是一次真实孤儿进程数量或持续时间测量。
当前实现诚实报告清理失败，A/B/A 不会继续；没有发现此分支误报成功。

实用修复：先使固定后代自身有限且可由父方回收，再覆盖组长意外退出后的 owned
group 清理路径。清理必须仍受原期限和已证明的 session/group ownership 约束，
不能根据 readiness 提供的 PID 授权杀其他进程；身份不确定时保留失败及原始退出。
不需要为此引入通用任意进程树执行器。

## 源码与边界核对

审查使用已有 `carla-isolated-review` 工作区，开始时干净，起点为
`22eed896f32ecd695281e5fed27bf0ad158f70ad`。只将两个指定作者提交应用为本地
`c18d34c38b365dd6705d898b0e69df46bbf4e950`、
`cc134de7e79d5298d6b97621b726d6ead26d1612`，没有修改生产代码。

作者精确提交：

| 身份 | Commit |
| --- | --- |
| 最终候选 | `f0bf47d8a3140d56939722998a713e1a2914df92` |
| 直接父提交 | `2b9d990c5e2a073ada4f153fe733dc7136deadcd` |
| 上述父提交的父提交 | `a3826217b6eadb4c49ee5f844d488648fce6807f` |
| 协调者指定的契约参考 | `ccee0f5089401184022b1feb0ceb3710d88dc88c` |

读取了该契约参考中的完整 TODO 与剩余实现契约。这里不将契约参考误写成候选的
直接 Git 父提交。四个候选文件相对 f0bf47d 的 `git diff --exit-code` 为 0，
默认 `git show --format= --check f0bf47d...` 为 0。

| 实际核对文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/runtime_acceptance_plan.py` | 53875 | `df42ec57ec128ccea6b0f909d9be656d3bbc47a62b97b7a620b60da3d5f8856e` |
| `scripts/carla/runtime_acceptance_supervisor.py` | 12020 | `035e5c37fb829a5cd69709df25f7e9f5c94592a371a13ca6797f58545183bdee` |
| `tests/test_carla_runtime_acceptance_plan.py` | 33928 | `916c6ddd44f98c8329c7f683379cff9f2435d91cbbd93b957b15a0dc5f12c257` |

公开边界检查结果：

- plan 只在内存构造结果；未导入 carla、driver 或框架，未探测 endpoint。
  `--execute` 在任何工作前无条件拒绝（plan.py:192、:976）。
- `RECORDED_REVIEW=None`，`--validate-recorded` 在打开文件前拒绝；
  后续目录是固定源码路径，没有 CLI 命令、插件、backend 或任意路径权限
  （plan.py:79、:978）。
- T7 的实际 `FINAL_LINK_PASS_PARTIAL`、source_to_binary UNKNOWN、
  full_action_binding false 被识别并保持 BLOCKED；没有为 T8 伪造 READY schema
  （plan.py:197）。
- 两种监督证据 kind 均限 CPU_FIXTURE；改为 CARLA_RECORDED 不能通过这些 kind。
  readiness 从保留的原始 stdout 重解析并交叉核对 PID、限额、后代和退出。
  forced kill、非零/负退出、清理不确定、日志截断不能成为成功
  （plan.py:745）。
- recorded reader 使用外部 descriptor、固定 payload 名称和完整引用集合，
  对祖先/叶子使用 no-follow，拒绝 hardlink、特殊文件及迟到替换；
  现有相关夹具通过。哈希/结构一致性仍不是实际进程或 GPU 物理证明。
- 固定 launcher 使用当前 Python 的 `-I -S -B`、固定 runpy、环境、新 session、
  close_fds 与子限额，没有通用 CLI/执行器。信号目标取 Popen.pid，
  不从 readiness 的 child 字段取得杀进程授权。

没有重读七份外部 CARLA API 文件。仓库内签名审计声明只提供源绑定签名/默认值，
不证明 compiled API、raw wire 端序、地图、blueprint、坐标或实际版本。
source.lock 的计划版本不替代实际 catalog，更不建立最终 source/binary binding。

## 独立执行记录

### 最终完整模块

本次前段已执行最终 22 方法模块：22 methods、0 skipped、0 failure、0 error，
unittest 报时 **2.687 秒**，外层退出 0。没有再次重复整套模块。

实际外层调用为：

```text
timeout 45s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT
  -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1
  python3 -I -B -S -c <内联限定与观察包装器>
```

上式换行仅用于展示；`<内联限定与观察包装器>` 是审查命令中 Python 源码的位置，
不是产品选项，也不是声称这段展示可直接作为完整 shell 命令执行。
该包装器先保留更紧继承值并限制 affinity 为当时的 [0,1]、AS 1GiB、
CPU 20s、core0、file16MiB，再加载本工作区测试模块。实际 unittest 入口为
`unittest.defaultTestLoader.loadTestsFromModule(f)`，由 TextTestRunner 执行。
Popen 观察器只放行固定 supervisor runpy 子进程及三个固定 CLI 子进程；
killpg 观察器仅放行跟踪的 owned Popen PID，并在非零信号前核对实际 PGID/SID。
这些观察器正常委托原调用，没有把调用替换成成功或关闭测试。

观察到 12 个固定 CPU 直接子进程、3 个 CLI 子进程、3 个同组后代；
15 个直接 Popen 均已取得非空 returncode，所有停止组均确认不存在。
11 次非零组信号通过 ownership 核对。
12 个 CPU 子进程的原始退出序列为
`[0,0,0,0,0,0,0,0,7,-9,-9,0]`。
ignore-term 保留 server=-9/stop124/forced_kill=true；
crash 保留 server=-9/stop0/forced_kill=false；exit7 保留 server=7。
readiness timeout、格式错误和日志超限均为失败，未启动后续 A/B/A。
子进程资源上限为 AS1GiB、至多2CPU、CPU5s、core0、file4MiB；
继承更紧限额的测试也通过。

作者报告的最终 22/2.686s 和此前 22/FAILED/3.504s 属于作者历史，
不算本报告独立结果；此前 SIGSEGV 意图与实际 -9 的差异不改写为通过或 UE/OOM 原因。
本次没有执行那个旧实际崩溃夹具。

### 三项窄负例

最初三项独立负例为 3 methods、0 skip/failure/error、0.111s。
为留下完整可复现命令，再执行一次相同缺陷断言：**3 methods、0 skip/failure/error、
0.112s、退出0**。两次重叠，不相加；这些 OK 表示缺陷复现符合断言，
不是三个缺陷已经修复。

最终窄负例实际命令如下；Popen 被禁止，killpg 仅记录参数，从未委托给系统：

```sh
timeout 20s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c '
import copy, io, os, resource, subprocess, sys, unittest
from types import SimpleNamespace as NS
from unittest import mock
os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])
for kind, bound in ((resource.RLIMIT_AS, 1024**3), (resource.RLIMIT_CPU, 10), (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 16*1024**2)):
    soft, hard = resource.getrlimit(kind)
    hard = bound if hard == resource.RLIM_INFINITY else min(hard, bound)
    soft = hard if soft == resource.RLIM_INFINITY else min(soft, hard)
    resource.setrlimit(kind, (soft, hard))
sys.path.insert(0, "/home/my/orca/workspaces/my-ad/carla-isolated-review/tests")
import test_carla_runtime_acceptance_plan as f
t9, sup = f.t9, f.supervisor
class ReviewNegatives(unittest.TestCase):
    def setUp(self):
        self.no_child = mock.patch.object(subprocess, "Popen", side_effect=AssertionError("no process allowed in review negatives"))
        self.no_child.start()
        self.addCleanup(self.no_child.stop)
    def test_cleanup_interrupt_bypasses_server_stop_and_raw_exit(self):
        value = f.fixture_plan()
        api = f.API(value)
        server = f.Server(api)
        with mock.patch.object(f.Actor, "stop", side_effect=KeyboardInterrupt("review cleanup interrupt")), mock.patch.object(server, "raw_exit", wraps=server.raw_exit) as raw:
            with self.assertRaises(KeyboardInterrupt):
                t9._run_fixture_aba(api, server, value)
            self.assertNotIn(("stop", "control"), server.events)
            raw.assert_not_called()
        self.assertTrue(api.world.settings.synchronous_mode)
        self.assertEqual(len(api.world.get_actors()), 3)
    def test_invalid_settings_types_accepted_after_semantic_reseal(self):
        result, payloads, value, _, _ = f.RuntimeAcceptanceTest().run_fixture()
        for field, invalid in (("max_substeps", True), ("substepping", "not-a-bool")):
            with self.subTest(field=field):
                changed = copy.deepcopy(result)
                for name in ("original_settings", "applied_settings", "restored_settings"):
                    changed["legs"][0][name][field] = invalid
                data = t9.encoded(changed)
                verified = t9.validate_result(data, payloads, value, t9.identity(data))
                self.assertEqual(verified["observed_outcome"], "HARNESS_PASS")
                self.assertFalse(verified["runtime_acceptance"])
    def test_exited_leader_live_group_branch_sends_no_signal(self):
        value = sup._CPUFixtureSupervisor("descendant")
        value.started = 0.0
        value.process = NS(pid=123456789, returncode=7, poll=lambda: 7, stdout=io.BytesIO(), stderr=io.BytesIO())
        value.selector = mock.Mock()
        value.selector.select.return_value = []
        value.selector.get_map.return_value = {}
        value.record["pid"] = value.record["process_group"] = value.process.pid
        clock = iter(i/100 for i in range(1000))
        signals = []
        with mock.patch.object(value, "_alive", return_value=True), mock.patch.object(sup.time, "monotonic", side_effect=lambda: next(clock)), mock.patch.object(sup.os, "killpg", side_effect=lambda group, number: signals.append((group, number))):
            code = value.stop(0.75)
        self.assertEqual(code, 124)
        self.assertEqual(signals, [])
        self.assertTrue(value.record["reaped"])
        self.assertFalse(value.record["group_absent"])
unittest.main(verbosity=2)
'
```

## 结论与剩余范围

建议先修复上述三项具体 P2，再确认这一版 T9.1 准备能力的验收；
PLAN_ONLY 的公开默认关闭方案可以继续保留。这是代码审查结论，不是新增用户批准流程。
不得因 22 个测试通过而抹去三个负例，也不得把诚实的 stop124 当作已完成回收。

本次只新增独立报告，不改作者或 root 生产文件；原 metadata 审查历史保持。
未执行 Docker/socket、实际 CARLA/RPC、SDK/package 读取、.NET、UE、编译/链接、
GPU/driver、网络安装、系统改变或任何广泛树扫描。
当前14/41/82与第39次调用边界没有扩展。完整工具/SDK/package闭包、私有DLL、
最终同版编译链接、T7/T8以及真实 T9.2 功能矩阵仍未由本次审查证明。
