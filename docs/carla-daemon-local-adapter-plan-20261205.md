# daemon local adapter：具体实现与分阶段验收计划

实际日期2026-12-06，Asia/Tokyo；文件名按任务保留20261205。
任务 `task_77b50faadbee` / dispatch `ctx_2b3233b486f6`。
本机工作区 `/home/my/orca/workspaces/my-ad/carla-ue-worker-wiring`，入场干净，
HEAD `655d8ea3e2c15f3ebcba555f8c4b71097095b9e8`。
仅cherry-pick `475ddcb4d84078e63da776da20fd2c39656e7f7b` 的单一新增独审报告，
本地为 `9ef7ea7`，随后只新增本计划，不改既有代码/报告/Makefile/封存输入，不push。

**本文件不授权实施、安装、实际P/F或production capture。**
本轮没有运行checker、测试、Docker、socket、系统来源或任何live探测。
原源及宿主来源读取0B，旧I/O历史不重置。
后续每个代码阶段仍须具体派发、独立审查；P和F分别需要独立的一次执行决定。
GPU/CARLA/runtime继续PAUSED，T7.5和整体16项仍OPEN；本计划不增加主验收完成数。

## 已有证据分层

[最后独审](carla-daemon-fixture-counter-independent-rereview-20261205.md)关闭的是
**有限SYNTHETIC协议**中的P2-1；1f4b960关闭P2-2/P3。它们不证明本机来源或真实采集。

| 层次 | 已有事实与界限 |
| --- | --- |
| A | 固定packet及诊断parser已交付；hash/结构检查不等于image可load/create或daemon语义已认证 |
| B | [准备module](../scripts/carla/observe_daemon_fixture.py) exact SyntheticIO、默认PLAN_ONLY、execute/PausedLocalAdapter拒绝；有限协议已完成上述独审闭环，不可把真实transport塞进此类 |
| root固定fake入口 | 协调者提供50方法/0skip/1.802s/exit0；本任务未复跑，不改称live PASS |
| root计划入口 | 首次-I导致同目录import失败：make2/python1；只改Makefile为-E -B -S后exit0/PLAN_ONLY，module未改；这是调度者提供的导入/默认入口结果 |
| 首次真实metadata | 固定旧attempt仅执行一次，CLI exit1/INCOMPLETE，HEAD1、copies0；控制原退出均0及ordinary rm成功，不是14份metadata取得或新cohort认证 |

首次失败的未认证header是Docker29.2.1/Linux、advertised1.53，旧unversioned
27.5.1 parser在cohort处拒绝HTTP200。[已有兼容报告](carla-metadata-first-failure-compatibility-20261206.md)
没有认证实际binary/build/store/错误映射。本计划不接触该已删除ID或旧attempt，
不通过换header/白名单重解释旧raw。

冻结B module为44463B /
`19f510adaf99aad66ed660f52246701651e1805b95b4da3c90899c550e2bc7a0`；
B tests为56980B /
`9652210cf5f00acaffd0e4a7582160fc8254365fa5a5b4343bb23666bf2e09cb`。
[A module](../scripts/carla/daemon_semantics_fixture.py)为22936B /
`d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd`。
这些身份及所有旧报告保持原字节。

## 现成锚点与复用界限

| 精确现有锚点 | 可借用 | 不能据此声称已交付 |
| --- | --- | --- |
| B `Context:166`、`command:199-235`、`environment:145-153` | 固定run/目录字符串、P5/F14 argv和已审环境处理的纯函数 | 实际owned目录、执行同一binary、真实CLI格式或权限 |
| B `SyntheticIO:260-328`、`_Flow:645-799` | 状态/预算规格与回归oracle | 用FakeIO替换local adapter，或搬用预知脚本容量计算作streaming先验保证 |
| B `execute:337-338`、`main:980-985` | 保持原样 | 安装pin或接live模式 |
| A `request_head:390-396`、`parse_observation:467-501` | 固定/v1.53 request和实际保存raw的诊断解析 | header完整不等于transport/来源完整；返回的transport_complete/timed_out仍为None |
| inventory `EvidenceIO:44-91`、`RawVerificationReader:94-113` | 原deadline贯穿和先预留后读的参考模式 | 直接套用旧预算/生产parser/profile |
| inventory `InventoryDocker.call:218-254` | 先登记原退出None、finally保留raw的参考 | 它只允许旧7槽，不能承载新P5/F14 |
| inventory `persist_result:550-615` | 保留原错误/不覆盖旧证据的设计经验 | O_TMPFILE成功发布兼容性；首次真实失败并未到达成功分支 |

不import完整inventory：其23-31行在module加载时执行runner并加载private helper，
会扩大依赖与I/O集合。新方案只复用上表明确的纯B/A API，另写受控local接口。
没有为此读取未授权的runner/private依赖或修改旧helpers。

root固定 `scripts/carla/run_cpu_checks.py:28-38` 设置AS1GiB及CPU/affinity/core/file，
`:40-45`从固定suite名装载测试。它只适合后续CPU/private-temp/短child单元测试；
**live P/F入口不得挂在该runner之下**，不能让Go CLI继承新增hard1GiB，
也不能从收紧父进程另找executor恢复上限。

## 文件归属与最窄优先项

以下都是未来候选新文件，本任务不创建。每一行单独实现commit、报告、独审后才前进。
原B/A与生产helpers保持冻结；root负责之后的固定测试/Makefile接线。

| 阶段 | 作者文件范围 | 产物/API与检查 |
| --- | --- | --- |
| L0，最先派发 | `scripts/carla/daemon_local_records.py`；`tests/test_carla_daemon_local_records.py`；新实现报告 | 新record codec、checked counters、流预算/失败尾部、不可续期deadline值；只内存/mock，不调用任何I/O |
| L1 | `scripts/carla/daemon_local_files.py`；`tests/test_carla_daemon_local_files.py`；新报告 | component nofollow、held fd、stream hash、owned workspace/config、no-replace publisher、两device采样接口；仅mock/private temp普通文件 |
| L2 | `scripts/carla/daemon_local_transport.py`；`tests/test_carla_daemon_local_transport.py`；新报告 | 固定ChildSpec、selector stdout/stderr pump、owned child终止/reap、AF_UNIX接口；mock socket，另限额短固定Python child |
| L3 | `scripts/carla/observe_daemon_local.py`；`tests/test_carla_daemon_local_prepare.py`；新报告 | P/F真实步骤协调、raw独立validator、code pin与默认入口；完整流程仍只fake I/O，pin None |
| P | 不在代码阶段里自动执行 | 上述精确cohort独审后，root另决定一次P，封存来源raw/receipt；不自动F |
| F | 不在P的成功分支里自动执行 | P来源与可信发行映射独审后，root再决定一次F；不自动production |

**可立即派发的下一任务只做L0。** 输入为本计划、冻结B/A常量及规范内存chunks；
新增上述三个L0文件，不读系统/原源、不启动child/socket、不生成fixture archive。
验收必须包括阶段预算刚好边界/+1、base64/metadata成本、失败预留、
MAX_INT checked-add、不可表示值、部分流/None/负信号/异常和raw重放。
L0不得以“未来需要流”打开任何执行入口或新增live pin。

## 共享接口与新记录域

候选API在L0先冻结签名；后续文件只实现这些接口，不由JSON提供对象或plugin：

```python
PhaseBudget.for_phase(phase)                 # P或F；固定byte/entry/leaf配额
PhaseDeadline.from_start(start_ns, phase)   # 单一monotonic起点，无renew
budget.reserve_read(stream_id, requested)   # 在read之前；包含编码/metadata/失败余量
budget.commit_read(reservation, data)       # checked-add；真实读取量，不猜总输出
OwnedWorkspace.create(profile, run, ...)    # 只从固定root派生；不收用户path
FixedReader.open(file_id, ...)              # 四源/packet枚举；不是任意路径
LocalTransport.command(slot, owner, ...)    # 只收slot及本次认证ID
LocalTransport.head(phase, index, owner, ...)
LiveRecordValidator.reparse(receipt, raw_refs, expected_profile)
```

`profile`只从新cohort中受审源码常量取得，不是外部数据授权对象；
primitive测试可注入mock或private-temp capability，CLI/schema不提供此入口。
Input mapping仅是待验证证据/参数，不能构造任意argv、path、clock、backend或permission。
固定argv仍由冻结B.command生成；目录/context由固定root和一次validated run生成。

新schema建议 `carla-daemon-local-capture-v1`，与B的synthetic schema完全不同：

- fake测例标为SYNTHETIC_TEST；受控实际执行记录标为LIVE_CAPTURED_UNREVIEWED。
  origin是采集程序标记，不是密码学来源认证；任意自洽JSON不能自授真实身份。
- 每事件有phase/slot/ordinal、原始request/argv、kernel执行身份引用、
  start/deadline/end整数ns、raw文件ref/bytes/SHA、原rc可None/负信号、
  spawn/EOF/timeout/truncated/exception、owned child回收和daemon effect状态。
- `daemon_effect`与`client_state`分开：REAPED只说明本次client被回收，
  不代表daemon端load/create/rm被取消或完成。
- 正文存为固定普通raw文件；receipt≤64KiB，ref绑定basename、inode/size/SHA。
  validator从raw重新解析CLI/HTTP/stat/Source及实际状态/计数，不信任parsed成功字段。
- A诊断用origin=RECORDED_UNATTESTED调用原parse_observation/build_observations；
  另绑定真实transport记录，绝不把A的None补成“已证明完整”。
  B.validate_evidence仍只接受原SYNTHETIC域，不升级fake replay为live proof。
- 所有capture/build/production授权字段仍严格false；
  完整P最高PROVENANCE_CAPTURED_UNREVIEWED，完整F最高FIXTURE_CAPTURED_UNREVIEWED。
  独立来源/语义接受是后续root决策，不能由字段名或hash自动产生。

L0独立reader须先限总bytes，再解码/分配；固定schema只接受精确键集合、类型和条目数。
拒绝重复JSON键、NaN/Infinity、float或bool冒充int、深度/节点/字符串超界及extra字段；
signed整数域保持冻结A的`[-MAX_INT, MAX_INT]`，计数/长度/时间则非负。
外部时间或平台字段不可表示时必须保留有界原raw并INCOMPLETE，不能放宽A/B reader。
raw refs只能指本次owned输出的固定basename，绝不接受目录分隔符、任意路径或动态索引。
完整validator重新算bytes/SHA、全部派生和与原exit/exception/observed/EOF绑定，
不得通过篡改账面`complete`或authorization字段把partial流转成成功。

## 真实流预算，不预知未来

沿用[fixture计划](carla-daemon-semantics-fixture-plan-20261205.md)的原限额：
P60s/5命令/输出4MiB/growth8MiB；F120s/14命令/26HEAD/输出8MiB/growth64MiB；
每阶段四源读/hash≤200MiB，retained复验≤16MiB，reserve256GiB，
单文件16MiB、叶≤128、逻辑记录≤512。生产14/41/82/38/120s完全独立。

真实流不能沿用B“已知整个脚本”的零dispatch容量证明。
L0应制定一个共享Budget，涵盖raw落盘、JSON/base64、receipt、metadata和失败尾部：

1. 进入阶段先在原4/8MiB中保留64KiB receipt、64KiB failure尾部及64KiB
   publisher/identity metadata；不是额外192KiB额度。正常工作不可借用。
   固定raw文件ref优先于把整份raw再base64复制；若保留A envelope重复字节也收费。
2. 源MD5清单按fstat已知size预留，最多各1MiB；binary只stream hash，不留正文。
   尚未得到size不假定小；预留失败立即INCOMPLETE，不扩大预算。
3. 每次read之前，计算stream cap、phase可保留量与编码成本，最多读32KiB；
   临近cap仅读剩余+1用于检测超限，且这个检测字节预先有位置。
   不先把communicate返回的无界输出收进内存，也不在超限后无限读取并丢弃。
   单raw leaf仍不超过原cap；若读到检测字节，prefix保留到cap，另在失败尾部
   保存该一字节及其offset，observed/retained/probe计数分开并收费。
   该记录只能是TRUNCATED/INCOMPLETE；A parser只接cap内raw，不能把检测字节删除后
   冒称完整响应，validator必须先拒绝其transport成功资格。
4. cap/预算/entry触发时停正常工作，保留已读prefix、准确observed/read bytes、
   truncation/EOF与未读未知状态，然后在原时间内终止/reap本次client。
   observed只指collector实际读到的字节；未读总量为unknown，不能写0或假称完整。
5. 所有累计值先检查 `delta <= MAX_INT - total` 再加。
   真实读取受上述有限配额限制；如果平台元数据/乘法仍无法用固定wire整数表示，
   原值只作有界raw诊断，正常数值字段为空并INCOMPLETE，不clamp或冒充合法计数。
6. 每事件一个logical record，read chunks只更新该事件计数/hash，不逐chunk无限建JSON。
   拟在512内预留P8/F16个收尾记录：含最后controller、source结束、最后两device样本、
   发布/error及in-flight child结果。正常源行/采样将耗尽余量时提前停，
   不能为了收齐矩阵借清理预留；细分计数表须在L0独审冻结。

失败尾部仍保留原错误、exit和已发生的副作用信息，不在finish丢账后造空receipt。
若磁盘写入/发布本身失败，不能保证证据持久化；必须同时返回有界内存失败摘要、
已知raw ref/临时文件身份与publication UNKNOWN，不能宣称发布完整。

## 原始 deadline 与 owned child

用`time.monotonic_ns()`在受准阶段入口建立唯一截止，不把wall clock/JSON时间当计时器。
所有子函数传同一deadline对象，不重新计算“还有一轮”：

- F正常工作到start+90s，F10-F14仍各≤5s，最迟到start+115s，
  最后5s留source结束与报告/FD收尾；总截止start+120s不变。
- P总60s不变；首版拟收紧正常工作到45s，最后15s分给P5及source/报告收尾，
  属待L0独审的更紧分配。不能因此保证5槽必能完成，超时仍INCOMPLETE。
- 每普通command≤10s、load≤30s、HEAD≤2s，且夹紧原工作/清理截止。
  command自身cap包含终止/reap时间，拟提前2s停止pump：
  1s TERM宽限、余下≤1s KILL/wait；5s清理command也不能另加2s。
- SIGTERM/SIGKILL只发给本次创建并仍由Popen对象持有的client，
  不使用kill命令、按名字/PID扫描或向daemon/container发signal。
  已poll/wait确认退出后不再signal；没有成功spawn时rc保持None及原异常。
- EOF、pipe关闭、client退出、reap分别记录；没有wait确认不能写REAPED/0。
  即使client被杀且回收，daemon迟到效果仍可UNKNOWN，进入原保守清理分支。

L2采用单一selector loop管理当前child的stdout/stderr、socket和磁盘tick，
不新增线程queue/外部executor。每次wait夹紧到最近deadline/tick；
非阻塞read避免一条大流饿死另一条。不要持publisher/source锁等待child退出。
若内核I/O或client无法在期限内确认关闭，保持cleanup UNKNOWN并报告已知对象；
不伪造硬实时/不可中断内核故障恢复保证，不续期或偷跑其他命令。

## 固定命令与 AF_UNIX

P仅原P1-P5，F仅原F1-F14及固定26HEAD；cleanup消耗原槽。所有Docker命令始终使用
唯一`--config <本次owned空目录>`、`--host=unix:///var/run/docker.sock`，
固定DOCKER_API_VERSION1.53。保留继承HOME/home/CODEX_HOME值及存在性，
按已审环境策略清除context/TLS/host/custom-header/LD等覆盖，不读取用户Docker配置、
不dump环境秘密。没有额外version/context/config/来源探测。

为使下轮实现可逐槽比对，以下是唯一argv词元模板，均由冻结B.command产生；
展示的引号仅用于说明一个词元，不经过shell：

```text
S = ["/usr/bin/systemctl", "show", "docker.service", "--property=MainPID", "--value"]
B = ["/usr/bin/docker", "--config", <Context.config(phase)>,
     "--host=unix:///var/run/docker.sock"]
V = ["version", "--format", "{{json .}}"]
N = ["info", "--format",
     '{"DockerRootDir":{{json .DockerRootDir}},"Driver":{{json .Driver}},"DriverStatus":{{json .DriverStatus}}}']
Q = ["/usr/bin/dpkg-query", "--show",
     "--showformat=${Package}\t${Version}\t${Architecture}\t${Status}\n",
     "docker-ce", "docker-ce-cli"]
```

Q的format词元包含实际TAB/LF；不是字面反斜杠转义的另一种格式。
`I="sha256:"+C`；C为冻结config SHA，full-ID仅取本次已认证F7的64个小写hex。

| 槽 | 精确argv组合与条件 |
| --- | --- |
| P1 | S，开始MainPID |
| P2 | B+V |
| P3 | B+N |
| P4 | Q，只两包 |
| P5 | S，结束MainPID |
| F1 | S，开始MainPID |
| F2 | B+V，与受审P一致 |
| F3 | B+N，与P的固定root/driver一致 |
| F4 | B+`["image","inspect",I]`，仅另审已证明的明确NotFound允许继续 |
| F5 | B+`["image","load","--input",Context.archive,"--quiet"]` |
| F6 | B+`["image","inspect",I]`，F5完整成功后核对owned身份 |
| F7 | B+下列固定create词元，仅一次 |
| F8 | B+`["container","inspect",full-ID]`，认证后before13 HEAD |
| F9 | B+`["container","inspect",full-ID]`，认证后after13 HEAD |
| F10 | B+`["container","inspect",full-ID]`，仅OWNED并复核清理资格 |
| F11 | B+`["container","rm",full-ID]`，仅F10认证后 |
| F12 | B+`["image","inspect",I]`，仅共同清理门槛满足 |
| F13 | B+`["image","rm",I]`，仅F12匹配后 |
| F14 | S，结束MainPID |

F7固定词元为：

```text
["container","create","--pull=never","--platform=linux/arm64",
 "--runtime=runc","--user=1000:1000","--workdir=/","--read-only",
 "--network=none","--ipc=none","--cgroupns=private","--cap-drop=ALL",
 "--security-opt=no-new-privileges","--restart=no","--no-healthcheck",
 "--log-driver=none","--pids-limit=16","--memory=67108864",
 "--memory-swap=67108864","--cpus=2","--ulimit=core=0:0",
 "--ulimit=fsize=16777216:16777216","--name",Context.name,
 "--label","com.carla.fixture.archive="+A,
 "--label","com.carla.fixture.image="+I,
 "--label","com.carla.fixture.owner=1000",
 "--label","com.carla.fixture.run="+Context.run,I]
```

labels按key排序，动态run/name/config/archive只由同一Context和owned目录产生；
不是可编辑模板。F2-F13共12个Docker槽，F1/F14两个systemctl槽；
P五槽，所以最多19顶层命令。跳过槽保留NOT_EXECUTED/原rc=None，不补dummy命令。
这些计数不冒称CLI内部HTTP或包工具内部read次数。
P2/F2 stdout≤256KiB，其余上述command stdout收紧为≤64KiB，
所有stderr≤64KiB；任一单流满足cap也不豁免原phase共享预算。

AF_UNIX只连接固定socket literal，每HEAD独立连接；
request必须由A.request_head产生，/v1.53、固定13 path/index、同一owned full-ID。
非阻塞connect/send/recv都受同一2s及phase截止，request≤512、response≤16KiB、
stat≤8KiB，总HEAD raw≤512KiB。完整保留实际请求与收到的response prefix。
HEAD的Content-Length是无正文语义下的声明，不能按它等量等body或补JSON；
发现实际body、chunk/redirect/重复header等按A契约拒绝。
连接关闭/EOF、header完整、socket错误、timeout、额外字节分别记，不互相替代。

每轮的index从0到12，路径顺序如下；before一轮完成后须先F9认证，才可after同序一轮：

| index | 固定path | A诊断要求 |
| ---: | --- | --- |
| 0 | `/fixture` | ordinary directory0755，size仅有界观察 |
| 1 | `/fixture/dir` | ordinary directory0750，size仅有界观察 |
| 2 | `/fixture/dir/child.txt` | regular0640、size4 |
| 3 | `/fixture/plain.txt` | regular0600、size6 |
| 4 | `/fixture/leaf-link` | symlink0777、size9、target `/fixture/plain.txt` |
| 5 | `/fixture/ancestor-link` | symlink0777、size3、target `/fixture/dir` |
| 6 | `/fixture/ancestor-link/child.txt` | regular0640、size4 |
| 7 | `/fixture/dangling-link` | symlink0777、size13、target `/fixture/absent-target` |
| 8 | `/fixture/loop-a` | 非200可UNCLASSIFIED；200为失败 |
| 9 | `/fixture/loop-b` | 同上，不猜具体HTTP映射 |
| 10 | `/fixture/missing` | 404，无普通目录stat |
| 11 | `/fixture/plain.txt/child.txt` | 非200可UNCLASSIFIED；200为失败 |
| 12 | `/fixture/pipe` | FIFO0600、size0，绝不读取FIFO |

200 stat的basename/type/link/size/T0时间及合法时区表示严格按A解析；
前后同case的原stat与daemon cohort一致，错误分类/状态也不能漂移后继续接受。
这26次只观察有限path语义；不存在“error但metadata目录成功”的解释。

不把固定socket路径和Server/HTTP200当成来源认证；
不增加SO_PEERCRED、`/version`、其他endpoint或新socket路径作为默认补探。
所需端点行为仍由既定P来源关联与这一次F的有限观察支撑，
不升级为对恶意特权daemon/全部storage/plugin的防御。

## 四源、proc 与 sealed packet

L1仅按枚举访问：
`/usr/bin/dockerd`≤128MiB、`/usr/bin/docker`≤64MiB、
`/var/lib/dpkg/info/docker-ce.md5sums`与
`/var/lib/dpkg/info/docker-ce-cli.md5sums`各≤1MiB；没有glob。
P1的正整数PID只能派生`/proc/<PID>/exe`；不读proc树、cmdline、environ或其他包DB。

逐组件`openat`/O_DIRECTORY/O_NOFOLLOW并保留parent fd；
终端普通文件O_RDONLY/O_NOFOLLOW，fstat核对regular/size/身份后按≤64KiB块hash。
每块前后check deadline/预算/磁盘tick；begin/end fstat与dirfd-relative
no-follow path stat匹配dev/inode/mode/uid/gid/size/mtime_ns/ctime_ns。
EOF/size漂移失败；允许的检测额外字节也算read预算。
正文一遍≤194MiB+有限检测字节，不能阶段结束再无预算完整重hash一遍。
binary计算SHA256及安装清单关联用MD5，不保存binary正文；
原始MD5清单有界保留，仅匹配两个固定条目，不跟随其其他路径。

proc exe是唯一明确允许的terminal-link关联：
保存固定proc parent/descriptor、readlink原文、open到的执行对象fstat，
只接受目标为精确dockerd且与已held binary对象一致，无deleted或path drift。
P1/P5、F1/F14及前后fd/path身份一致才形成有限关联。
权限/proc语义仍未经实证，EACCES/EPERM/ENOENT/未知一律INCOMPLETE；
不sudo、不Docker exec、不自动启用systemd其他属性，不另读proc stat来补证。
不把有限前后观察声称成抗PID复用/特权篡改的原子证明。

为防CLI pathname在hash与exec之间普通替换，L2候选执行方式为：
Docker argv[0]仍为固定/usr/bin/docker，kernel executable使用已held CLI fd，
Linux候选alias为`/proc/self/fd/<fd>`并显式pass_fds。
这是待审实现选择，不是本任务访问该路径；不在preexec_fn中临时跑任意Python逻辑。
若Python/Linux无法保证同一held inode执行或该方式不兼容，INCOMPLETE，
不静默回退到未绑定path。短child测试只验证pump，不能代替这个Go CLI兼容性；
systemctl/dpkg仍属于固定受信任工具渠道，不扩成整套binary/SBOM审计。

P的目标tuple须记录Linux/arm64、Version29.2.1、advertised API1.53、
完整发行package版本/架构/installed状态、CLI自身版本及实际Engine GitCommit；
固定源码比较对象为upstream `6bc6209b88a7a834c91f77d848e025c79e0227a1`。
可信本地package/build如何把实际短commit或发行revision关联到该对象仍未知：
仅在root明确接受本地发行记录为可信渠道、四文件MD5/SHA与该记录及proc对象一致，
且独审接受具体发行revision映射后，才足以进入本威胁模型的一次F。
若当前固定渠道不能提供这个关联，P仍INCOMPLETE，列缺失字段交独审；
不能把packet SHA、预期tuple、installed字符串或HTTP Server当认证，
也不自动补读其他package/build记录。F可以使用同版新PID，但F内PID和source必须稳定。

packet仅固定`offline-<A>/fixture.tar`及其plan：
held fd、ordinary/size20480、父链/前后path identity、完整A/C/D与A reader校验；
load之前/之后核对同一对象，fd至少保留到load结束。
不接受用户archive、任意image/tag、替换packet或重新生成不同格式来兼容。

## owned workspace、发布与磁盘

固定根仍为计划的`artifacts/carla-daemon-semantics`：
不扫描寻找替代root；基目录不可认证则停止。
阶段pin后只产生一次UTC/UUID名称，mkdirat独占创建0700 leaf与空cli-config，
EEXIST不复用/覆盖或生成第二个名字重试。核对uid1000/mode/dir inode，
保留root/leaf/config dirfd直到原错误报告和所有client/source关闭状态确认。
不改变HOME/home/CODEX_HOME，不chown或放宽权限。

publisher首版建议固定新协议 `OWNED_REGULAR_LINK_NOREPLACE_V1`：
仅普通0600 O_EXCL临时文件，写/哈希/fsync后在同一owned dirfd下
用hardlink发布固定final名（目标存在则失败），核对同一inode/内容/identity，
fsync目录后才删除本次已确认的临时名字。
不使用会覆盖目标的普通rename，不跟随旧final，不删foreign文件。
若link/fsync/close兼容性或返回未知，publication UNKNOWN，保留原错误/临时身份；
不把旧inventory O_TMPFILE协议名或其失败路径记录当成成功证明。
无覆盖发布失败时保留预留的failure槽与内存摘要；介质失败不能保证持久化。

磁盘只对证据根`/home/my/workspace/autodrive/my-ad/artifacts/carla-daemon-semantics`
及固定daemon data root `/var/lib/docker` 的held dirfd做fstat/fstatvfs，
不du/遍历daemon root；P3或F3若不是该root/overlay2即INCOMPLETE，不寻找替代：
同st_dev去重；两个device则分别保留样本和baseline，最大仅两个。
每≤1s采样，间隔>5s/未知/设备漂移停止正常工作；reserve≥256GiB，
free-loss上界P8MiB/F64MiB。采样和错误/最后snapshot也算逻辑/字节预算。
free loss可能含其他任务写入，只是保守停机指标，不伪称本次独占磁盘增长。

## 四态、真实格式未知及失败矩阵

原create四态/转移保持。NO_EFFECT classifier首版仍None；
F7已进入发出边界后，timeout/连接断/非零/无完整成功ID/未知都为UNKNOWN。
不按name补ID、不image rm试探、重发、force/prune，
也没有start/run/exec/stop/kill/pull container命令。
UNKNOWN跳过F10-F13，保留image及迟到效果信息；F14只在原期限/槽允许时执行。

| 触发 | 原始证据与状态 | 后续动作 |
| --- | --- | --- |
| pin None或cohort/phase未批准 | PAUSED；无source/env/rlimit/socket/process/目录I/O | 直接返回，不执行任何槽 |
| owner/config/source权限或身份不明 | errno/partial raw；INCOMPLETE | 无fallback/提权，停止正常工作 |
| 任意child超时/截断/负信号/异常 | 原rc或None、原prefix、EOF/终止/reap分别记 | 只收本次child；daemon effect不由此取消 |
| F4既存image或NotFound格式未知 | 保留完整/有界原stdout/stderr与rc | 不load、不复用、不删除 |
| F5结果未知或F6身份不符 | load effect UNKNOWN，image不升owned | 不create，不F12/F13 |
| F7未知 | CREATE_UNKNOWN，保留run/name/I/候选ID原流 | 不F10-F13，不按name查 |
| owned ID但F10不认证、F11不确认 | container cleanup UNKNOWN | 不F12/F13 |
| F12漂移、F13引用冲突/未确认 | image cleanup UNKNOWN | 不force/retry，不洗掉之前失败 |
| F14/source end/发布deadline不足 | slot/result None/NOT_EXECUTED或原partial状态 | 不补调用、不续期、不写成功 |

只有image明确owned，且create未尝试/另审无效果证明，或owned full-ID经
同run/image/config/never-started复验后ordinary rm完整确证，才具备F12/F13门槛。
输入/输出ID、I、A/C/D、fd/source/P receipt及原argv均逐字绑定，parsed row不能替代。

实际CLI stdout/stderr格式、null/[]、load/rm输出、短GitCommit与发行映射仍未知。
尤其B的SYNTHETIC_IMAGE_NOT_FOUND marker不是实际NotFound认证：
L3可以先实现UNKNOWN分支，不能给它写“已支持”。
在P取得确切CLI版本/原始格式后，若仍缺F4认证规则，
需对该明确CLI cohort补独立格式审查；F保持PAUSED，不为试错误格式增加live探测。
P/F实际遇到未知则保留该次INCOMPLETE，不能现场改parser或自动第二次尝试。

## 分阶段测试、identity与授权门槛

| 阶段 | 可做的后续测试，均需具体派发 | 必须等真实阶段才能证明 |
| --- | --- | --- |
| L0 | 内存chunks、MAX_INT/字节/+1、encoding、None/信号/exception、raw/ref/计数/权限变造；复核无输出丢账 | 不证明真实流、系统限制或来源 |
| L1 | private temp普通文件/目录与hardlink；source替换/short read/write/fsync/link/close错误注入；特殊节点/permission/proc全mock | 四真实路径/proc权限、文件系统发布兼容性、真实disk/device布局 |
| L2 | fake socket分片/EAGAIN/EOF/timeout/body；selector饥饿/截止；短固定Python child的stdout/stderr/非零/TERM/KILL/reap | Docker Go CLI入场AS适配、held-fd exec兼容、实际socket/daemon |
| L3 | 全P/F fixture用新schema明确SYNTHETIC_TEST，拒绝把B账或自称LIVE的JSON当授权；None pin全I/O哨兵 | 不证明本机可信发行、image/store/CLI错误语义 |
| 一次P | 只有另行授权后固定5槽/四文件/proc，code/source/paths/limits/raw/receipt封存并独审 | 可信本地package/build与upstream完整/短commit映射需要独审接受；不是常量tuple |
| 一次F | P来源接受后另定F pin/输入，14槽/26HEAD/ordinary cleanup和前后source identities | 真实有限语义与清理原退出；仍非全部backend/plugin/driver运行证明 |

L1实际测试不创建宿主symlink/FIFO/device、不解包fixture；相应错误只mock。
L2不接Docker socket、不运行Docker/systemctl/dpkg；短child只允许测试中固定literal
Python fixture，无用户命令/plugin。实际AF_UNIX自建server/socketpair若后来确需测试，
先单独列精确接口/次数/私有路径并派发，不夹带在private普通文件授权内。

CPU/private-temp/短child测试继续专用父wrapper wall20s/CPU10s/AS1GiB/≤2CPU/
core0/file16MiB并取更紧继承值，不在shared setUpModule设限。
live collector与其CLI executor保留入场AS soft/hard，不加1GiB、不提高/解除更紧值、
不GOMEMLIMIT替代、不从收紧父进程恢复child上限或找外部executor逃逸。
live按原表收紧每进程CPU：P≤10s、F≤20s；最多2CPU affinity、core0、
单文件16MiB，均取更紧继承值。CPU/affinity/core/file只约束collector及本次child；
不是daemon或所有child累计配额，不能由此声称daemon CPU上界。

每阶段交付应包含：精确新文件bytes/SHA、旧B/A/生产diff不变、真实命令与原退出、
方法/skip/耗时、注入/实际区分、未确认资源、raw与派生结果重放。
独审接受后root才加固定suite或入口，不接任意test/module名。
已知导入教训：直接script入口需明确相邻纯模块闭包；root当前-E -B -S的
PLAN_ONLY成功只证明这次导入选择。不得悄悄把live入口接到AS1GiB CPU runner。

默认和import无I/O；通用`--execute`继续无条件PAUSED。
未来阶段执行只能使用新module中初始None的独立P/F受审源码pin及phase专用入口，
不接受JSON/env/CLI替换pin；没有pin先于环境/limits/时钟/文件/进程/socket读取拒绝。
P pin不包含F权限，F pin必须另绑定获独审接受的P receipt SHA、实际发行/source tuple、
固定A/C/D及新code cohort；descriptor/hash本身不赋权。
本计划不安装这些pin，不实施任何上述文件。

## 本轮只读账与交付检查

本轮已有repo正文显式读取按整文件计费，包括重复，合计**559913B**：

| 读取批次 | 正文字节 |
| --- | ---: |
| 11份允许文档，输出选定段落/heading/身份 | 179289 |
| B/A module、B tests、inventory、root run_cpu_checks，一次AST/指定段落 | 166437 |
| 关闭独审及root首次结果定点重读 | 21538 |
| inventory指定代码段重读 | 40264 |
| 最终补齐命令/路径时B module与fixture计划重读 | 86956 |
| 核对A index及原P/F资源表，A module与fixture计划重读 | 65429 |

大批输出部分被界面截断，重读已计费；没有把旧I/O历史重新置零。
所有文件先按固定列表核对普通文件/大小，没有目录扫描。
分支缺少两份root新文件，按明确路径读取：

| root固定只读文件 | bytes | SHA256 |
| --- | ---: | --- |
| `/home/my/workspace/autodrive/my-ad/docs/carla-metadata-capture-result-20261205.md` | 7135 | `28b7ebc550c64a56afcf4b4e88043ae0f57a427f1b89e1ea039ca2dca0fb69a3` |
| `/home/my/workspace/autodrive/my-ad/scripts/carla/run_cpu_checks.py` | 1794 | `5bb5ecd41fd11d9bbfe3b038aa5b32999452fc1dfd235282d355808fc6ecba2e` |

inventory40264B/SHA
`691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d`；
475ddcb关闭报告14403B/SHA
`5472704b111867b33b99ab40c3c423389970d8ee7fba826b634106615d934449`。
只AST/文本读取，没有import inventory/runner或执行run_cpu_checks。

新文档自检/哈希及Git仅新文件的重复正文按另预留768KiB保守计费，
总保守上界1346345B<2097152B；这是内部重复读的预留，不冒称精确系统I/O测量。
原源、系统来源、旧attempt和真实I/O新增额度均用0B。
实际命令仅Git status/show-stat/rev-parse/cherry-pick、固定repo文本/AST与大小/SHA、
本地链接/预算算术/default whitespace检查；无checkers/tests/live命令。
本轮后半程确切只读命令包括`git status --short`、
`git log -2 --format='%h %s'`、`wc -c docs/carla-daemon-local-adapter-plan-20261205.md`、
`sed -n '1,240p'`与`sed -n '241,480p'`读取本新文档、
`sed -n '1,260p' scripts/carla/observe_daemon_fixture.py`、
对既有fixture计划的固定关键词`rg -n -C 3`、
`sed -n '350,410p' scripts/carla/daemon_semantics_fixture.py`及
`sed -n '400,438p' docs/carla-daemon-semantics-fixture-plan-20261205.md`，
原退出均0。静态核对只读取本新文档并检查其固定repo链接存在及整数算术，
不import被规划module；`git diff --check`与staged版本检查另核对默认whitespace。
本文件最终bytes/SHA、这些检查原退出及最终干净状态由worker_done外部交付。
另一位agent独审后再派发L0，不能从本计划直接开始实现或运行P/F。
