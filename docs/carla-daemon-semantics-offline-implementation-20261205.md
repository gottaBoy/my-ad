# daemon 语义 fixture：纯离线 A 实现

实际日期：2026-12-06，Asia/Tokyo；文件名按任务指定保留20261205。
任务 `task_18b82c85bd01`，dispatch `ctx_df83c9fa4b1a`。
本机工作区 `/home/my/orca/workspaces/my-ad/carla-ue-worker-wiring`，
分支 `gottaBoy/carla-ue-worker-wiring`，起始 HEAD
`70e67b49cf6f7f76d07b35198330175c826a4cfd`，起始工作区干净。
只新增本报告、一个 module、一个测试文件；无 fixture 静态文件，无其他 worker，
不合 root、不 push。旧方案/报告以及9599b7b的 module/tests 保持原样。

本次实现的是计划 A 的数据准备与离线诊断，不是 P/F 执行器。
没有 Docker/socket、daemon 来源读取、image load/container create、HEAD 实发、
系统修改、下载、安装、SDK/package/NuGet/third_party/旧 attempt 读取，
也没有 XML/.NET/UE/compiler/link/CARLA/RPC/GPU 操作。
生产14 metadata、41 parents、82 HEAD、38 evaluations、120s预算均未使用或扩大。
整体 T7.5/T7/T8/T9 与 live runtime 仍 OPEN/PAUSED。

## 三个文件怎么用

`scripts/carla/daemon_semantics_fixture.py` 是纯标准库 module，没有 CLI、
capture 开关、任意路径参数、进程/网络入口或 import-time 主动 I/O；
也不 import 旧 inventory/runner/task/helper。所有公开操作只处理普通内存 bytes：

| API | 输入与结果 |
| --- | --- |
| `generate_packet()` | 固定生成 `Packet(archive, plan)`，两字段都是 bytes |
| `read_archive(archive)` | 独立从原始头/数据重算并返回固定计划对象 |
| `validate_packet(packet)` | 独立读取 archive，逐字核对规范 plan |
| `request_head(container_id, index)` | 仅生成固定 `/v1.53` request bytes，不发送 |
| `parse_observation(..., origin=...)` | 检查一条固定 phase/index/path 的 request/response |
| `build_observations(..., origin=...)` | 由固定26对 raw 构造规范 envelope |
| `validate_observations(..., container_id=..., origin=...)` | 使用外部给定身份与 origin，重放全部 raw 再逐字绑定 |

`tests/test_carla_daemon_semantics_fixture.py` 用独立手工头布局重建同一个固定归档，
再以标准库 tarfile 的结构 reader 检查类型；两者都不解包。
测试中的全部 HEAD 是明确的 **SYNTHETIC**，不存在本次真实 daemon 成功样本。
测试只把普通 archive/plan 临时文件写入两个私有临时目录，比较后自动删除。
本报告帮助读者核对字节身份、理解测试结果与后续边界。

## 封存的实际字节

以下由本次实际执行产生，不是预填 hash，也没有真实 image load 结果：

| 内容 | bytes | SHA256 |
| --- | ---: | --- |
| 外层 archive，A | 20480 | `57dd6fd42950900d245ca908258f75488dcda1d777fdecb18c51bdeaa44290c8` |
| config，C | 541 | `7f6ad43dc488137cc4b3576d7156093395a86ad8a7a6ea3f4656158860efa630` |
| layer，D / DiffID | 10240 | `659d92fecdcbfbf4524971ad00d77aa6efb4d488b12dc34ee5048c06497c9570` |
| `fixture-plan.json` bytes | 14226 | `8a742df86c1fcebde9c272e5c378f479c85a984a92e28a6f1fa4fb7a3c61aa0a` |
| 最终 synthetic envelope | 44586 | `751f9db0aa2e9a42de45a4dcbbe44376db42d5cf877cc695b68ed436b4b58531` |

manifest 为121B。期望 ConfigID/image ID 为
`sha256:7f6ad43dc488137cc4b3576d7156093395a86ad8a7a6ea3f4656158860efa630`；
这里只证明 config 的 SHA，不证明某个 daemon 接受它作为 image ID。
额外有界身份探针输出：
`two_generations_equal True independent_reconstruction_equal True`；
最终测试也从独立重建逐字比较完整 archive。

layer 恰好原计划10节点：两目录、两个普通文件、五 symlink、一个 FIFO，
顺序、name/type/mode/link/payload、uid/gid0、空 uname/gname、T0全部固定。
普通文件只有 `abc\n` 与 `plain\n`，无执行位。
FIFO/symlink 只存在于 tar 记录；宿主未创建这些节点。
config 固定 Linux/arm64、User1000:1000、空 Env、null Entrypoint、
单 DiffID、固定 history/labels。Cmd 声明的
`/__carla_fixture_must_never_execute__` 在 layer 中不存在；
既未执行，也不能据此证明未来 create 会成功。
外层只有 manifest、`<C>.json`、layer.tar 三个 regular0600条目，无 tag。

### USTAR 字节的处理

实际只读 probe 对 `TarInfo.tobuf(USTAR_FORMAT)` 的512B头发现：
未使用的 devmajor/devminor 字段是16个 NUL，而计划指定各7位八进制零加NUL。
生成器继续用结构化 TarInfo 生成头，只把这两个固定字段规范为
`b"0000000\0" * 2`，把 checksum 暂置8空格求 unsigned sum，再按
6位八进制/NUL/空格写回。其余字段不改，产物符合原计划的唯一表示；
没有默许第二种 NUL-only 表示或改变计划格式。

reader 不调用生成器重新 dumps tar 来验收：它逐512B核对 checksum、
每个八进制字段的位数/字符/NUL、USTAR magic/version、保留字段、uid/gid/T0、
路径、type、数据与补零，再比对固定10/3条目集合、顺序、payload。
独立计算 A/C/D，检查 ConfigID 文件名、rootfs DiffID 和规范 JSON manifest。
拒绝重复/额外条目、PAX/GNU/longname/base256、hardlink/设备/外层link、
路径穿越/绝对路径、可执行普通文件、非零 padding、截断/超限。
独立测试重建器不用 TarInfo 或生产 serializer，因此能发现双方编码不一致。
标准库 tarfile 检查进一步独立确认10节点的2目录/2文件/5symlink/1FIFO。

plan 包含13个原始头的 base64、节点字段与 payload SHA、13个 HEAD case、
A/C/D/size/预算和三个严格 false 授权字段。
源码身份放在本报告及 Git 提交外部绑定，plan 只声明
`EXTERNAL_REVIEW_ONLY_NO_EXECUTION_AUTHORITY`，避免源码自嵌 hash 循环。
报告自身 bytes/SHA 随交付消息在报告外给出。

## 26 条观察的含义

固定 `/v1.53`，`Host: docker`，`Connection: close`；
container ID 必须64位小写hex，index必须真实int0..12，phase只能before/after。
这是离线语法与绑定检查，不证明该 ID 的所有权、fresh/never-started、零mounts。
后续 P/F 状态机仍必须另行证明这些事实。

每轮13路径的顺序与模式如下，随后原顺序再做after13：

| index | path | 严格契约 |
| ---: | --- | --- |
| 0 | `/fixture` | 200，Go目录位+0755，size只记录有界观察 |
| 1 | `/fixture/dir` | 200，Go目录位+0750，size只记录有界观察 |
| 2 | `/fixture/dir/child.txt` | 200，regular0640，size4 |
| 3 | `/fixture/plain.txt` | 200，regular0600，size6 |
| 4 | `/fixture/leaf-link` | 200，Go链接位+0777，size9，target `/fixture/plain.txt` |
| 5 | `/fixture/ancestor-link` | 200，Go链接位+0777，size3，target `/fixture/dir` |
| 6 | `/fixture/ancestor-link/child.txt` | 200，regular0640，size4，basename child.txt |
| 7 | `/fixture/dangling-link` | 200，Go链接位+0777，size13，target `/fixture/absent-target` |
| 8 | `/fixture/loop-a` | 400..599且无stat，`UNCLASSIFIED_LOOP` |
| 9 | `/fixture/loop-b` | 同上，独立raw |
| 10 | `/fixture/missing` | 404且无stat，`NOT_FOUND` |
| 11 | `/fixture/plain.txt/child.txt` | 400..599且无stat，`UNCLASSIFIED_ENOTDIR` |
| 12 | `/fixture/pipe` | 200，Go FIFO位+0600，size0 |

目录size允许0..2^63-1，不猜0/4096；非目录size严格固定。
stat只允许name/size/mode/mtime/linkTarget五键，拒绝bool/float冒充int、
重复/额外JSON键、非有限值与不合法mode/target/basename。
mtime必须RFC3339且代表T0；允许合法offset和零小数，不丢掉原mtime文本。
before/after同case的原stat字段（含mtime原文本）、daemon、status、分类必须相同。
Date可以变化，原始HTTP字节仍完整保留。没有 inode/uid/gid 或原子快照证明。

HTTP必须完整CRLF头、200或400..599；redirect/其他成功码、实际body、
chunk/transfer/trailer/upgrade、控制字符、大小写变体重复header、截断/超限均拒绝。
错误HEAD的Content-Length可以非零，它表示假设正文长度，不是实际body长度；
测试用73而实际body0，绝不补写错误JSON。
header外侧合法空格按HTTP规则移除，base64内部空格、错误padding、
不同pad bits和重复stat JSON仍被拒绝。
Server必须精确 `Docker/29.2.1 (linux)`，Api-Version必须1.53；
OS来自这个固定literal，若另有Ostype则也必须linux。
这些header不是来源认证，不据它们自动选择profile或放宽语义。

envelope是独立字符串schema `carla-daemon-fixture-observations-v1`；
不扩旧 metadata whitelist/schema/parser。每条绑定请求/响应完整base64、
bytes/SHA、phase/index/ordinal/path、requested API、advertised API、
daemon/header/status/stat/分类及decoded stat bytes/SHA。
validator重新解析所有raw，然后逐字比较整个规范envelope，拒绝只修改parsed row、
raw记录/计数、身份、顺序、phase、profile、权限或状态的账面变造。
外部expected container ID和origin也是必需参数，不从响应自动信任。

本次synthetic26条共request4304B、response5394B、raw9698B。
所有标记都不授予执行权限：

- packet最高 `DATA_ONLY_PACKET_VALID`，观察最高 `SYNTHETIC` 或
  `FIXTURE_OBSERVATIONS_UNREVIEWED`；
- `capture_authorized/build_authorized/production_authorized` 严格为false，
  改成true、0或其他值会使重新验证失败；
- `SYNTHETIC` 与未来 `RECORDED_UNATTESTED` 是明确的caller标签。
  `origin_authentication=CALLER_LABEL_ONLY`；离线软件不可能从任意raw密码学证明
  “真的来自daemon”。即便调用者有意把synthetic整体重新标为recorded，
  仍只能得到unreviewed，不能获得来源/live/production证明；
- `headers_complete=true`只表示HTTP头语法完整。
  `transport_complete=null`、`timed_out=null`，纯raw无法证明采集过程的状态，
  不伪造“真实采集完成且未超时”。未来transport原退出/完整性仍是独立必要证据。

loop/ENOTDIR非200保持待分类，200直接失败；缺失或特殊节点不会成为metadata
普通目录成功，更不会解锁生产capture。

## 限额与副作用检查

exact archive20480B，同时保留总上界32768；layer10240B、outer3+inner10条；
manifest≤1024、config≤4096、plan≤64KiB；request512、response16KiB、
decoded stat8KiB、固定26条总raw≤512KiB。
另封闭observation envelope≤1MiB，低于计划单阶段8MiB输出总额，
未增大26条输入集合；无独立来源receipt或P/F控制流。
JSON限定depth20、对象/list每项≤128，int有界，拒绝float/nonfinite/重复键。
没有通用解包器、路径reader、动态plugin或自动重试。

测试用mock令 extractall/extract、os.mkfifo/os.symlink、
subprocess.Popen、socket.socket/create_connection一旦被调用即失败；
实际生成/读取/26条重放在这些mock下通过。
另在open/io.open/os.open等被禁止时执行预编译module，检查无主动import-time I/O；
没有把CPU/AS限制放进setUpModule污染后续共享discover。

## 实际命令与首轮失败

实际读取范围只有此Git checkout的已审计划、指定repo源码/测试/身份，
以及Orca orchestration skill。没有外部文献新检索、系统daemon来源或旧attempt读取。
执行过 `git status --short`、`git rev-parse HEAD`、计划的固定sed范围、
标准库TarInfo内存header probe、指定文件的`sha256sum`/`wc -c`、
`git diff --exit-code`及下列有界测试。所有身份/只读检查exit0。

测试方法没有运行Popen/socket；下面的外层timeout/父Python是授权的执行包装，
不是被测module的生产入口。最终实际命令：

```sh
timeout --signal=KILL 20s python3 -B -c 'import os, resource, sys, time, unittest, json, hashlib
for key, cap in ((resource.RLIMIT_CPU,10),(resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
    soft, hard = resource.getrlimit(key)
    bounded = min([cap] + [x for x in (soft,hard) if x != resource.RLIM_INFINITY])
    resource.setrlimit(key,(bounded,bounded))
os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])
print("bounds", sorted(os.sched_getaffinity(0)), [(key,resource.getrlimit(key)) for key in (resource.RLIMIT_CPU,resource.RLIMIT_AS,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)], flush=True)
sys.path.insert(0,"tests")
from test_carla_daemon_semantics_fixture import FixtureTests
started=time.monotonic()
result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FixtureTests))
print("elapsed_seconds",format(time.monotonic()-started,".6f"),"methods",result.testsRun,"skips",len(result.skipped),flush=True)
if result.wasSuccessful():
    print("packet",json.dumps({k:FixtureTests.plan[k] for k in ("archive_sha256","config_sha256","layer_diff_id","image_id","archive_bytes","layer_bytes","config_bytes","manifest_bytes")},sort_keys=True))
    print("plan",len(FixtureTests.packet.plan),hashlib.sha256(FixtureTests.packet.plan).hexdigest())
    print("synthetic_envelope",len(FixtureTests.envelope),hashlib.sha256(FixtureTests.envelope).hexdigest())
    print("counts",json.dumps(json.loads(FixtureTests.envelope)["counts"],sort_keys=True))
sys.exit(not result.wasSuccessful())'
```

包装器实际打印affinity `[0,1]`，RLIMIT_CPU10/10s、AS1073741824/1073741824、
CORE0/0、FSIZE16777216/16777216；若继承更紧限制则保留更紧值。
各轮外层wall20s，没有扩大或永久修改调用父进程限制。

| 轮次 | 结果 | methods / skips | runner耗时 / monotonic秒 | exit |
| --- | --- | --- | --- | ---: |
| 首轮 | 20通过、1失败 | 21 / 0 | 0.286 / 0.286338 | 1 |
| 修正负例后 | 21通过 | 21 / 0 | 0.286 / 0.286191 | 0 |
| transport未知字段收紧后，最终 | 21通过 | 21 / 0 | 0.294 / 0.293744 | 0 |

前两轮是相同包装器的测试部分，没有最终identity打印段。
首轮失败方法 `test_base64_noncanonical_stat_json_duplicate_extra_and_limit`：
错误地把header尾随合法OWS当成base64内容要求拒绝，解析器已先按HTTP规则trim。
修正为base64内部空格负例；不为测试修改生产HTTP语义。
之后复查去掉了从raw臆测的complete/timed_out布尔结论，改为header完整、
transport/timeout未知，并加断言后才进行最终必要复验。
另有一次有界身份探针（同CPU/AS/affinity/core/file/wall包装）exit0，
打印两次生成与独立重建相等；不重复旧大suite或真实build。

21方法覆盖独立归档重建、标准库结构解析、checksum/字段/类型/路径/JSON/padding/
extra/duplicate攻击、全部13case、26条重放、时区、mode/size/target、
HTTP/headers/base64、原始/parsed/计数变造、before/after漂移、origin/授权伪造、
import与外部效果禁止。没有skip，不把unknown loop映射或caller标签称作真实成功。

## 新旧文件身份

| 新文件 | bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/daemon_semantics_fixture.py` | 22936 | `d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd` |
| `tests/test_carla_daemon_semantics_fixture.py` | 32751 | `f6af4586990b13b772e7a453cb8b3b8dce3e53a6e3ddc6f4deef94cbfa09114c` |

以下交付复算与开始身份相同；本次`git diff --exit-code`确认旧tracked内容未改，
暂存`git diff --cached --name-status`确认恰好指定三个A文件。
`git diff --cached --check`及三个文件的
`git diff --cached --binary -- <三个指定文件> | git apply --check --reverse`
均exit0，未修改Git默认whitespace规则，也没有实际apply或撤销内容。
没有fixture目录新增，静态fixture总bytes0。

| 保持原字节的文件 | bytes | SHA256（前=后） |
| --- | ---: | --- |
| `scripts/carla/metadata_parent_profile.py` | 10729 | `dd8c4a65e1db113dfd303ffba875ed2924c66cef89771a40054fc52068f9de78` |
| `tests/test_carla_metadata_parent_profile.py` | 22046 | `5a9153d73c4fdeae3e42f98be2d9115241f50aede29feb8ce3e9476c36195da9` |
| `scripts/carla/ue_private_link_ubt.py` | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |
| `scripts/carla/inventory_private_ubt_metadata.py` | 40264 | `691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d` |
| `scripts/carla/run_isolated_baseline.py` | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| `scripts/carla/isolated_build_task.py` | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |

## 尚待实施、评审和授权

root先独审这三个文件、从精确Git字节复建A/C/D，再负责固定suite接线。
后续来源P及transport/F必须另派有限实现/假transport负例测试，独审后再分别决定
来源只读取证与单次live fixture；本module没有执行开关可以跳过这一层。
没有认证实际daemon发行来源、binary身份、存储驱动、loader/create兼容性、
never-started/所有权、真实HEAD语义/错误映射、清理退出或transport完整性。
真实结果独审满足后，root才能另定新production profile/capture输入。
本次数据包及CPU测试不解除上述限制，不重试旧capture，不改E5/build003/冻结输入。
