# daemon fixture B：固定流程与假传输准备实现

实际日期2026-12-06，Asia/Tokyo；文件名保留任务指定20261205。
任务 `task_9591aa42b968` / dispatch `ctx_d2427aef72d8`。
本机 `/home/my/orca/workspaces/my-ad/carla-ue-worker-wiring`，分支
`gottaBoy/carla-ue-worker-wiring`，入场干净，HEAD为
`5ff7ba8d2d681324faf06a1f2289678c8de3ddc6`。
仅cherry-pick原独审者复审 `5f79d454a788a26f9aff36aac74836ed3b727c7c`
的单一新报告，本地为 `b9547ad`；其原文未改。
随后只新增本报告、准备module和新测试，不merge root、不push、不改Makefile。
我是实现作者，本报告不是对自己代码的独立审查。

**本次没有真实P/F、Docker、系统来源读取或production capture。**
只运行纯CPU假传输测试；没有Popen/socket、Docker/systemctl/dpkg调用、
proc/binary/package/SDK/third_party/旧attempt读取、安装、下载、
native/.NET/UE/link/CARLA/RPC/GPU操作。
所有source tuple、file identity、CLI结果、HTTP和磁盘样本均为
**SYNTHETIC / UNVERIFIED**，不能用于真实来源认证。
T7.5及整体目标仍OPEN，live/runtime保持PAUSED。

## 文件与入口

[准备模块](../scripts/carla/observe_daemon_fixture.py) 是可执行的固定状态机，
不是新一轮计划。它只接受精确的 `SyntheticIO` 内存接口：

| API/类型 | 用途 |
| --- | --- |
| `Context(run)` | 验证UTC格式日期加32hex run；由固定根派生owned leaf/config/name/sealed路径 |
| `command(context, phase, slot, container_id)` | 唯一argv生成器，只接受P1-P5/F1-F14及认证full-ID |
| `Result` / `Event` / `SyntheticIO` | 有限假传输与reader脚本；有界bytes、原退出、异常、超时/截断、时长、磁盘样本 |
| `simulate_provenance(...)` | 独立运行P5固定流程，返回内存 `Evidence(receipt, raw)` |
| `ProvenanceInput(...)` | 显式P receipt SHA、原P context/env/AS输入；不是live授权pin |
| `simulate_fixture(...)` | 先验证A与外部P绑定，再运行F14及26HEAD，不由P自动调用 |
| `validate_evidence(...)` | 从raw重新解码、重放固定流程并逐字绑定整个receipt/raw |
| `plan_only()` / `main([])` | 只输出PLAN_ONLY表/false权限，不构造packet或目录 |
| `main(["--execute"])` | 无条件输出PAUSED、exit3；其他参数也不能开启执行 |
| `execute()` / `PausedLocalAdapter.exchange()` | 无条件在I/O前抛PausedError |

`_LIVE_REVIEW_PIN`初始None，没有JSON/ENV/CLI setter。
即便Python测试临时替换该属性，也不能越过无条件拒绝分支。
没有任意argv/path/plugin/backend入口；非SyntheticIO实例在流程开始前拒绝。
模块不import os/subprocess/socket/resource/platform，不读取环境、cwd或时钟，
也不打开任何源文件。Context只派生字符串，不创建目录。
import-time检查禁止主动文件、环境、平台和transport探测；普通Python加载依赖
不等于本模块执行来源探测。

[新测试](../tests/test_carla_daemon_fixture_transport.py) 运行同一个canonical流程，
以虚拟时长和固定返回值驱动正常/失败分支，不sleep、不消耗系统资源制造失败。
默认PLAN_ONLY不生成archive；只有B的测试在内存调用冻结A生成packet供完整验证，
没有落盘、解包、宿主link/FIFO或image load，没有重跑A原21方法。

## 固定操作表与reader

依据[已复审计划](carla-daemon-semantics-fixture-plan-20261205.md)和
[原样复审报告](carla-daemon-semantics-fixture-plan-independent-rereview-20261206.md)：

| P槽 | 固定动作 |
| --- | --- |
| P1 | systemctl docker.service MainPID |
| P2 | 固定Docker version JSON |
| P3 | 固定info投影，仅DockerRootDir/Driver/DriverStatus |
| P4 | dpkg-query精确docker-ce、docker-ce-cli两包 |
| P5 | 同P1，要求本阶段PID稳定 |

| F槽 | 固定动作/门槛 |
| --- | --- |
| F1-F3 | MainPID、version、info，与P的受绑定字段匹配 |
| F4 | image inspect唯一I；预存image或未分类错误即停止，不load不删 |
| F5 | image load固定sealed路径；之前/之后packet reader身份必须一致 |
| F6 | 仅完整load成功后inspect，核对I/D/config，才建立image_owned |
| F7 | 固定create argv，仅一次，进入四态判定 |
| F8 | owned full-ID inspect通过后before13 HEAD |
| F9 | 同一owned对象复验后after13 HEAD |
| F10 | 清理前再验run/image/config/never-started，才允许F11 |
| F11 | ordinary full-ID container rm，完整成功及精确输出才确认 |
| F12 | image cleanup共同门槛通过后inspect同一image |
| F13 | F12选定字段与F6相同后ordinary image rm，拒绝/未知不确证 |
| F14 | 原槽内MainPID结束关联；不能运行就记NOT_EXECUTED/None |

合计P5+F14=19个顶层命令，F8/F9之间恰好13+13=26 HEAD。
失败只跳过原槽，不dummy、不补轮询、不重发。
validator的P重放是纯内存事件解释，不重新调用实际P渠道。
P不自动F，F不自动production。

reader接口使用固定事件 `R:setup`、`R:source_begin/end`、
`R:manifest0/1`、`R:packet_before/after`：

- setup核对固定owned输出/config路径、uid1000、0700、空config、nofollow、
  以及输入AS soft/hard原值没有变化；均是显式SYNTHETIC声明。
- source只接受四个计划路径的descriptor及MainPID关联：
  `/usr/bin/dockerd`、`/usr/bin/docker`、
  `/var/lib/dpkg/info/docker-ce.md5sums`、
  `/var/lib/dpkg/info/docker-ce-cli.md5sums`；proc target必须为固定dockerd，
  proc identity必须与该binary identity相同。
- 两个manifest事件保留原始bytes，重新计算其SHA256/MD5，核对descriptor、
  exact binary条目MD5、重复target、行/路径格式和共享entry预算；
  其他manifest条目只解析，不跟随它们读路径。
  end只核对descriptor，与begin已经保留的manifest bytes比较，不再读取正文。
- source descriptor含device/inode/mode/uid/gid/size/mtime_ns/ctime_ns、
  binary SHA/MD5和fd/path稳定声明，全部类型/集合/界限受检；
  P内begin/end一致，F内一致，P/F binary与store字段一致，
  允许两个独立阶段之间PID正常更换。测试故意P12345、F23456。
- packet reader核对固定sealed路径、A/plan SHA、regular size20480、
  before/after inode身份及held-fd/nofollow声明。

**这不是实际nofollow reader的实现。**
本版不读取/保留binary正文，binary SHA/MD5与inode来自假reader descriptor；
只实际重新计算假manifest bytes的摘要及其binary-MD5关联。
源码/发行安装、真实stream hash、component nofollow、持有fd与路径身份、
`/proc/<MainPID>/exe`权限/关联、EACCES行为均尚无真实证据。
有异常、缺字段、短commit未映射或source漂移，假流程也是INCOMPLETE，
没有自动systemd属性、其他包/路径或提权替代。

## 配置、资源与时间

所有Docker槽统一argv前缀：

```text
/usr/bin/docker --config <本阶段owned leaf>/cli-config --host=unix:///var/run/docker.sock
```

环境仅来自显式传入的测试mapping，不读取os.environ。
HOME/home/CODEX_HOME值及是否存在原样保留，原mapping不改。
移除DOCKER_CONFIG、CONTEXT/HOST/TLS/TLS_VERIFY/CERT_PATH/CUSTOM_HEADERS、
DEFAULT_PLATFORM及所有LD_*覆盖；固定API1.53、PATH=/usr/bin:/bin、
LANG/LC_ALL=C、TZ=UTC。只有一个config来源，无额外config/context探测。
receipt/raw不记录敏感环境值；测试用secret sentinel检查没有输出这些值，
并在每个实际fake exchange边界断言传入的是保留后的env。
重放证明固定环境策略和请求，不能从未保存的秘密值认证真实父环境。

模块不设置或恢复RLIMIT_AS，不从降hard父进程提限，不找外部executor，
不用GOMEMLIMIT。P/F的AS soft/hard由调用者显式提供并在假setup核对原值，
不把本次纯fake wrapper的1GiB当作Go CLI适配证明。
policy明确CPU每进程P≤10s/F≤20s、affinity≤2、core0、file16MiB，
保留更紧继承；这些不是所有子进程累计配额或daemon限制。
由于真实executor未实现，本版没有宣称实际施加或测量这些live限制。

虚拟阶段时钟从0开始，只由假Result.duration_ms前进；硬截止在阶段建立时固定，
P60000ms，F120000ms；F正常工作截止90000ms。
每次exchange前夹紧到原截止：普通操作≤10s、load≤30s、HEAD≤2s；
F10-F14每项≤5s且不越过115000ms，最后5s留给end source/报告收尾。
end source reader仍受原120000ms限制，不重新起计时器。
假的迟到结果即使rc0也不能通过，保留原时长/返回并INCOMPLETE。
这是确定性的协议时间证明，不是实际monotonic clock/kill/reap/wall watchdog实现。

磁盘样本也完全是假值：固定artifacts根与/var/lib/docker共享一个去重device，
free≥256GiB，P增长≤8MiB/F≤64MiB，样本首尾覆盖调用时长、间隔≤1s，
device在阶段内不可漂移。真实两个文件系统/其他device组合未实现为local reader；
不能据此认证本机磁盘布局、储备或daemon开销。
实际load的daemon不受collector AS/CPU或never-started memory/pids限制。

## 所有权、四态与失败

固定create argv包含计划的pull=never、linux/arm64、runc、uid1000:1000、
readonly、network/ipc none、private cgroupns、cap-drop ALL、
no-new-privileges、restart no、no-healthcheck/log none、pids16、
memory/swap64MiB、cpus2、core0/fsize16MiB与本次run/A/I/owner labels。
不允许任意命令、mount/device/端口、TTY/stdin、entrypoint或Cmd覆盖。
inspect复验镜像I/D/Linux/arm64/无tag/digest、A固定config，
容器则核对同一ID/run/image/name/config/HostConfig、零mounts、created、
Pid/ExitCode/RestartCount0、未启动时间和所有running/paused/dead等false。

四态均有明确名字：

| 状态 | 本版转移及效果 |
| --- | --- |
| CREATE_NOT_ATTEMPTED | 初始值；若F7前deadline已到，保持此值，不能伪造一次dispatch |
| CREATE_UNKNOWN | F7通过deadline检查、即将进入exchange才设置；超时/断开/非零/信号/异常/无有效完整ID均保留此态 |
| CREATE_OWNED_FULL_ID | 只有F7 rc0、完整无超限/异常/迟到且精确64hex+LF成功输出 |
| CREATE_REJECTED_NO_EFFECT | 有枚举但本版没有proof classifier，任何CLI错误都无法进入它 |

UNKNOWN跳过F8-F13，保留image及可能迟到效果；不会按name找ID、
image inspect/rm试探、retry/force/prune。
F7原错误stdout中可能出现的候选ID仍在raw，不升级成owned ID。
load失败/超时也保留load_unknown；只有F6完成归属认证才清除此标记。
image未明确owned，不进入create或image cleanup。

image cleanup只在：

```text
image_owned AND (
    create_state in {NOT_ATTEMPTED, REJECTED_NO_EFFECT}
    OR (create_state == OWNED_FULL_ID AND container_removed_confirmed)
)
```

F10复验失败、F11不确认，均不允许F12/F13。
F12身份漂移或F13引用冲突/超时/输出不匹配均不标清理完成。
先前失败不会被成功清理洗掉，receipt仍INCOMPLETE；
完整正常假流程最高也只是CONFIRMED_SYNTHETIC/SYNTHETIC_UNREVIEWED。
F14/source end不确认时也不变成“来源稳定/cleaned成功”。

## 原始证据与重放

`Evidence.receipt`≤64KiB，`Evidence.raw`为独立规范JSON事件账；
合计P≤4MiB/F≤8MiB。raw逐事件保存固定request/argv、start/deadline/end、
stdout/stderr原始base64/bytes/SHA/observed bytes、rc（可None/负信号）、
complete/timed_out/truncated/exception、磁盘样本、AS与环境策略。
未执行slot的argv/result为None，绝不补0或假成功。
KeyboardInterrupt在exchange边界真实抛出/捕获，并保留假partial bytes及原异常种类；
OSError等也不会变成正常发布。

有超限时只保留前缀，明确记observed_bytes与truncated，不能称完整raw。
命令stdout一般≤64KiB，version≤256KiB，stderr≤64KiB；
两个manifest stdout各≤1MiB；source descriptor≤64KiB。
四源file size cap仍128/64/1/1MiB，总≤200MiB；manifest共享≤512行，
正常接受的源entry与事件/sample也共享逻辑512预算。
JSON复用冻结A严格reader，depth20、对象/list≤128、真实int、
duplicate/float/nonfinite拒绝；raw events≤100、samples≤121。
HEAD仍request512B/response16KiB/stat8KiB、最多26条，
26×(512+16384)=439296B<512KiB，不扩大生产输入。

`validate_evidence`先严格解码raw，再用固定请求/槽位/状态机重建，
不信任摘要里的success、count、cleanup、source或授权字段。
改变raw后重算外层SHA也不能绕过argv/身份/路径/顺序/deadline检查；
summary与raw必须分别逐字相同，extra字段也拒绝。
外部P receipt SHA及原P context/env/AS输入显式传入F，P receipt本身绑定raw SHA；
它是SYNTHETIC证据的完整性绑定，不是实际可信发行、live review pin或签名。
有意重造一份内部自洽SYNTHETIC账不能证明外部事实，所有权限仍false。

A parser的headers_complete不替代B的complete/timeout/deadline/source证明。
每条HEAD先检查B transport结果再交A解析；收齐26条才构造A观察envelope并绑定SHA。
loop/ENOTDIR仍待分类；错误HEAD的非零Content-Length不会被补写成真实正文。

## 实测与首轮记录

实际最终命令（前三轮同一包装器、没有成功后的identity打印段）：

```sh
timeout --signal=KILL 20s python3 -B -c 'import os, resource, sys, time, unittest, json, hashlib
for key, cap in ((resource.RLIMIT_CPU,10),(resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
    soft, hard=resource.getrlimit(key)
    bounded=min([cap]+[x for x in (soft,hard) if x != resource.RLIM_INFINITY])
    resource.setrlimit(key,(bounded,bounded))
os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
print("bounds",sorted(os.sched_getaffinity(0)),[(k,resource.getrlimit(k)) for k in (resource.RLIMIT_CPU,resource.RLIMIT_AS,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)],flush=True)
sys.path.insert(0,"tests")
from test_carla_daemon_fixture_transport import TransportTests
started=time.monotonic()
result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(TransportTests))
print("elapsed_seconds",format(time.monotonic()-started,".6f"),"methods",result.testsRun,"skips",len(result.skipped),flush=True)
if result.wasSuccessful():
    probe=TransportTests("test_normal_F_14_slots_26_HEAD_source_restart_and_cleanup")
    f,_,_=probe.f()
    for label,evidence in (("P",TransportTests.provenance),("F",f)):
        print(label,"receipt",len(evidence.receipt),hashlib.sha256(evidence.receipt).hexdigest(),"raw",len(evidence.raw),hashlib.sha256(evidence.raw).hexdigest(),"counts",json.dumps(json.loads(evidence.receipt)["counts"],sort_keys=True))
sys.exit(not result.wasSuccessful())'
```

实际affinity `[0,1]`、CPU10/10s、AS1073741824/1073741824、
core0/0、file16777216/16777216；继承更紧时不提高。
这些限制只放外层父wrapper，不在测试setUpModule永久改变共享discover进程。

| 轮次 | 方法/skip | 结果 | monotonic秒 | exit |
| --- | --- | --- | ---: | ---: |
| 首轮 | 27/0 | 25通过、2失败 | 0.872579 | 1 |
| 修正后 | 27/0 | 全通过 | 0.913866 | 0 |
| 新增F14不足窗口回归后 | 28/0 | 全通过 | 0.952922 | 0 |
| 共享manifest entry预算与device漂移收紧后，最终 | 30/0 | 全通过 | 0.949330 | 0 |

首轮两失败均保留，不改写成PASS：

1. `test_deadline_before_create_keeps_NOT_ATTEMPTED_and_can_remove_owned_image`
   的脚本让F5结束时就到90s，实际尚未完成packet-after/F6归属，不能删image；
   修正虚拟时长使F6恰好在90s完成。协议的归属门槛没有放宽。
2. `test_strict_JSON_duplicate_nonfinite_bool_and_extra_fields`
   的非法returncode类型在exchange之后才被发现。
   现在SyntheticIO构造时预校验Result结构，非法fixture在任何dispatch前拒绝；
   正常输入的原始异常/超限则仍先记raw，再进入INCOMPLETE。

最终30方法覆盖P/F正常顺序、不同阶段PID/AS、P失败拒F、预存image、
错误A/config/owner/source/已使用容器、manifest/hash/entry预算、
截断/超限/负信号/KeyboardInterrupt、load/create未知与迟到效果、
NO_EFFECT无proof、UNKNOWN无F10-F13、普通rm不确认、F14不及deadline、
PID/file/store/device漂移、raw/账面/权限变造、禁止命令及默认/导入无副作用。
测试mock禁止真实Popen/socket、open/os.open/stat/readlink、特殊节点和extract，
并执行正常流程及重放；没有真实transport进程或系统来源读取。

最终固定SYNTHETIC样本身份（仅内存，不是实际P/F receipt）：

| 数据 | bytes | SHA256 |
| --- | ---: | --- |
| P receipt | 4635 | `11fd5a341e452b53b5f9488ec35e506b481bf5ecd9dacb3513e9c8f9220d43aa` |
| P raw | 18218 | `15d31f46c7a8605a6631712f6dc41662de3a0d7f211cd591e9ead9227881eee8` |
| F receipt | 10365 | `dc2261ae9dac889d288dedb451812d0652aea8bb03509ff2086aba14fe2d7e47` |
| F raw | 88309 | `142d01f35c31947b988c92b6c2f3d0caea6a95c31d7b1c3744513150b8fecb09` |

P为10个operation、5命令、0HEAD、logical36、retained stdout4259B/stderr0B；
F为47个operation、14命令、26HEAD、logical147、HEAD request4304B、
retained stdout17481B/stderr118B。正常样本observed与retained计数相同；
超限负例明确不同且INCOMPLETE。

## 文件身份与未变证据

| 新文件 | bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/observe_daemon_fixture.py` | 38836 | `0db89b49fb9a7316192ad8349caca6b4bd4c1ce152e9d450c4e72e00b7256156` |
| `tests/test_carla_daemon_fixture_transport.py` | 38037 | `9b2f0f7e00a4b8d3e2059d3a085f1f66ef4f774002cb36f8ab8fac7163ce61cd` |

本报告自身bytes/SHA在提交外部worker_done给出，避免自嵌hash循环。
没有新增静态fixture或临时源码文件；全部测试数据位于这个新测试文件。

以下交付复算与入场冻结身份相同，A的21方法/归档hash历史未改：

| 冻结文件 | SHA256 |
| --- | --- |
| A module | `d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd` |
| A tests | `f6af4586990b13b772e7a453cb8b3b8dce3e53a6e3ddc6f4deef94cbfa09114c` |
| A实现报告 | `d3de5dfbce8ed962fd4b811f01b78561884e268f26e5ac0a0bd3d25b7276b6d4` |
| `metadata_parent_profile.py` | `dd8c4a65e1db113dfd303ffba875ed2924c66cef89771a40054fc52068f9de78` |
| 旧metadata profile tests | `5a9153d73c4fdeae3e42f98be2d9115241f50aede29feb8ce3e9476c36195da9` |
| `ue_private_link_ubt.py` | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |
| `inventory_private_ubt_metadata.py` | `691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d` |
| `run_isolated_baseline.py` | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| `isolated_build_task.py` | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |

实际还执行Git status/rev-parse/show-stat、指定复审报告cherry-pick、
计划和A指定范围只读、精确sha256sum/wc；
`git diff --exit-code bb450e3 -- <A三文件>`与
`git diff --exit-code 5f79d454 -- <原复审报告>`均exit0，
旧tracked内容`git diff --exit-code`也exit0。
最终提交只包含指定三个新增文件；默认Git whitespace和本地链接交付检查
不放宽规则，结果随worker_done提供。

## 还没有实现或证明什么

下一步是独立审查本次精确代码与假流程，root再负责接线，不由作者自审放行。
真实adapter仍只有PAUSED定义，没有Popen/HTTP、no-follow/streaming/held-fd、
目录创建与原子发布、真实monotonic watchdog/终止reap、磁盘轮询或AS/CPU设置实现；
不能把SYNTHETIC reader的布尔声明当成这些物理保护。
这些缺口在任何真实执行前必须另行实现/独审/授权，不能靠填JSON打开pin。

此外仍缺本机来源可信发行/build关联、完整/短GitCommit映射、安装package版本、
真实binary SHA、proc权限与kernel executing inode关联、CLI/Go入场限制适配。
只接受synthetic marker的image NotFound classifier不是实际CLI错误认证；
实际inspect字段shape（例如null与[]）、load/rm输出格式、store分支、
data-only create、disk布局、HTTP错误映射和cleanup原退出也均未经真实观察。
不为取得成功自动放宽、改格式、降API、换镜像/路径/包或启用systemd替代。

后续先完成必要真实adapter与假transport独审，再分别决定一次P、
来源结果独审后一次F；F结果也不直接授权production。
当前所有live/capture/build/production字段严格false，原生产14/41/82/38/120s、
ORIGINAL/build003/E5/catalog/使用输入保持不变。
