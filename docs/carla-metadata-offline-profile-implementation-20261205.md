# Metadata 离线 profile：实现与学习记录

实际日期：2026-12-06，Asia/Tokyo；文件名沿用本次指定的20261205。
任务 `task_b380d3d339ea` / dispatch `ctx_7256c49f8bb7`。
本机实际 checkout 为
`/home/my/orca/workspaces/my-ad/carla-ue-worker-wiring`。

这是新增的纯离线代码，不是生产29.2.1兼容开关。
候选解析始终为 `PARSED_ONLY / SEMANTICS_UNVERIFIED`，
build/capture/production 三个授权值始终为 false。
真实 daemon 来源、live 语义 fixture、新 capture 和 T7.5 均未验收。

## 起点与文件

开始时工作区干净，HEAD 为 `f4206eb68da548b2af96c22452c667c96c3ff566`。
只 cherry-pick 指定独审
`6bc144d30d973d8a890b47f5f73bfb6e37ae3af7`，本地提交为
`f385989`。该提交只新增独审报告；没有合整个 root `eac970b`，
也没有改作者原报告或 f4206eb 的历史内容。

本次实现只新增三份文件：

| 文件 | 如何产生、如何读 |
| --- | --- |
| `scripts/carla/metadata_parent_profile.py` | 依据已审方案手工写入；从 profile 常量、四个公开操作、raw replay 顺序阅读 |
| `tests/test_carla_metadata_parent_profile.py` | 真实失败常量与独立合成 fixtures；先读文件顶部的来源标签，再读正例与变造拒绝 |
| 本报告 | 记录接口、身份、实际执行和仍然无权推导的结论 |

没有额外 fixture 文件；没有改 Makefile、旧 parser、inventory、runner/task、
catalog、registry、schema1 或 capture 路径。root 负责后续测试接线与独审集成。

## 两个明确 profile

调用者必须传入精确 profile ID，不能由响应头自动挑选：

| 显式 ID | 请求和解释 |
| --- | --- |
| `docker-27.5.1-linux-parent-head-schema1` | builder/parser/schema1 validator 直接委托原 helper |
| `docker-29.2.1-linux-v1.53-parent-head-schema2-offline` | 候选固定 `/v1.53` builder、新 schema2、离线未验证状态 |

候选绑定 Linux、官方 upstream commit
`6bc6209b88a7a834c91f77d848e025c79e0227a1`、
`request_policy=fixed-full-id-v1.53-archive-parent-index`、
requested API `1.53`、advertised API `1.53`、
Server `Docker/29.2.1 (linux)` 和 Ostype `linux`。
这只是固定待验证的文本契约，不是把 header 当作实际 daemon binary attestation。

builder 的两个参数只允许调用者预先给定的完整小写64 hex容器身份和
0..40的整数 index；bool/float index、短ID/name/注入均拒绝。
ID是待绑定的预期身份，不从响应推断，也不让这个纯函数取得访问容器的权限。
parent path 始终取旧 helper 的固定41项，host 是原固定 `docker`；
没有 version/path/host 参数。候选只给原请求增加固定的 `/v1.53` 前缀，
不增加一个请求、不降级、不重试。

legacy 则仍是原 unversioned request 与27.5.1/advertised1.44..1.47。
旧 row/manifest 不添加新字段、不重新解释或升级。
测试对41个 index、四个旧API正例分别比较旧/新入口的序列化输出，
并对完整 schema1 before/after 输出做逐字节比较。
legacy 本身没有新授权含义；这里保留的是原解析行为，不把 schema1 的普通
row 包装成候选 schema2 或新的 capture 成功结果。

## 接口与证据结构

```python
build_request(profile, identifier, index) -> bytes
parse_head(profile, identifier, index, request, response) -> dict
candidate_evidence(profile, identifier, before, after) -> dict
validate_evidence(profile, data, identifier) -> dict
limits() -> dict
```

candidate envelope 的 builder 也要求显式候选 profile，并先重放全部raw。
legacy schema1 不通过它构造；需要验证旧对象时直接调用显式 legacy validator。
没有 main、capture CLI、生产执行参数、任意文件路径或动态 plugin API。
模块只用标准库和已批准的纯 `ue_private_link_ubt`，
不 import inventory/runner/task，没有显式 import-time I/O。

每个候选 row 包含：

- 固定 schema2/profile/upstream/platform/request policy/requested API。
- `PARSED_ONLY`、`SEMANTICS_UNVERIFIED` 与三个 false 授权字段。
- 固定 parent index/path、完整 request/response 的规范 base64。
- decoded stat、daemon 的 Server/advertised API/OS。
- 实际 request bytes、response bytes、decoded stat bytes。

完整 envelope 另绑定固定 image ID、预期 container ID、source root、
固定 limits、before/after两组各41行，以及从raw重新计算的计数。
`requested_api` 不与 daemon 的 `advertised_api` 混为一个“协商结果”。
这里没有构建、复制、控制命令或14份metadata可用性的观察。
limits 里的14等是未扩大生产上限的描述，不是本次取得14份文件。

新 schema2 不能送入旧 schema1 validator；旧 schema1 不能送入候选 validator。
验证不根据 schema 或头部自动切换 profile。
候选字段多/少、类型改变、成功字符串改造、任一授权改 true 或数字0，
都会被精确字段/类型比较拒绝。

## 有界解析与重放

候选 HTTP/base64/JSON/GoMode 结构解析与显式 profile 检查是两个内部步骤。
HEAD 只接受有界完整HTTP/1.1 direct200、最多100行、合法ASCII header，
大小写不敏感的重复 header 拒绝；不接受 redirect、chunk/body、
非零/非规范 Content-Length、截断或额外终结后的正文。
未知 header 可以在既有总界限内保留，但不会参与自动 cohort 推断。

raw response最多16KiB；decoded stat最多8KiB。
base64必须合法且 re-encode 与原字节相同，包含 padding bit 的规范性检查；
JSON拒绝重复字段、NaN/Infinity、extra字段和异常深度。
stat必须恰好五字段；size/mode必须真实int，bool/float不视为int。
GoMode只允许directory位和普通0777权限，不接受symlink/special/setuid等额外位；
basename匹配固定路径、linkTarget为空，mtime须符合有时区格式且为有效时间。
这没有承诺所有祖先无symlink、原子快照或实际 Linux 权限/身份正确。

```text
显式 profile + 预期 full ID + 固定 index
  -> 精确 request bytes
  -> 有界 HTTP/base64/JSON/stat
  -> 固定 candidate Server/API/OS 检查
  -> 只产生 PARSED_ONLY / SEMANTICS_UNVERIFIED

schema2 完整验证
  -> 固定 top-level identity/status/flags/limits
  -> 每行 bounded canonical base64 -> 按预期ID/index重新构造请求
  -> 从 raw 重新 parse -> 所有 retained row 字段与重放结果逐字/逐类型比较
  -> before/after stat 和 daemon 必须相等
  -> 重算82 HEAD及各项raw/stat byte计数 -> 与保存counts精确比较
```

JSON evidence 本身最多4MiB。
完整表只接收两组各41行，不允许少行、插行、重排或换index/path。
候选 envelope builder 也走相同重放；不会用调用者给的parsed计数制造成功。
收尾增加编码前的base64字符长度检查，避免过长字符串先分配ASCII编码buffer；
测试故意令decoder不可调用，确认factory在进入decoder前已拒绝6000字符request。

raw/parsed一致性不等于来源认证：如果一套全新synthetic raw及所有parsed字段都
合法一致，它仍只表示离线语法通过。没有外部可信封存或daemon来源，纯parser
不能区分一套协调伪造的规范合成数据与真实运行记录，因此永不输出CAPTURED、
VERIFIED或执行授权。这里不新增签名、旧attempt重封或成功profile。

固定描述仍是14 metadata、41 parents、82 before/after HEAD、38 evaluation、
7 control、同一120秒、单metadata64KiB/合计1MiB、raw160MiB、
metadata16MiB、payload128MiB、16384条目和PAX64KiB。
本模块只对自己重放的HEAD计数/大小检查并描述这些上限，
没有替代生产collector对control/copy/PAX/总deadline的实际共享记账。

## 真实失败与合成样本严格分开

本任务只读取原attempt获准的一个叶：

```text
/home/my/workspace/autodrive/my-ad/artifacts/carla-private-ubt-metadata/carla-private-ubt-metadata-20261205T165927Z-7cc0320efe824ea0aa9fc5a898d25e7b/package-parent-before.json
```

先逐组件O_NOFOLLOW打开目录，再no-follow stat普通叶/807B，
从held目录FD no-follow打开叶，核对fd与预读元数据及完整SHA：
`730d86a78042abec7940a002b8b71d19b8386d451cc0b070a469cf089727d698`。
实际 evidence 读取合计只有807B，低于本轮1MiB；
未读另外两叶或control，不list/glob/scandir目录，未写attempt。
源读取只用于生成测试常量，标准测试不读取attempt。

测试顶部 `REAL_RECORDED_FAILURE` 保留原请求/响应，分别确认 SHA：
`d72155bb1da2273d69fd235a93f5bae049ab1d69cc64b1ff7b1ff3c76f81922f`、
`727479a1c44b3568a786ac7b3ecb1079377e87230a116da2fb337267971c462d`。
原unversioned29 raw在原函数及legacy委托仍报同一个cohort错误，
在versioned候选入口则先因请求不符拒绝。
没有改它的header来冒充真实成功。

`SYNTHETIC_CANDIDATE` 从独立fixture函数生成，使用另一个全hex测试ID、
size0和固定示例时间，覆盖全部41固定路径。
它们不是 `/root` 或任何包目录的实际观察。
新versioned规范请求不能通过旧builder/parser/schema1解释；
改变真实response但保留合成parsed字段也不能蒙混过完整raw重放。

## 实际验证

测试只执行Python纯内存操作；没有native/compiler、subprocess transport、
socket或Docker。副作用测试在执行新模块正文、reload和实际parser操作时，
把 open/os.open/Path.open/socket.socket/Popen 全部替换为立即失败，
并确认没有导入旧capture/runner/task，也没有新增执行入口。
这个测试针对显式副作用，不把Python正常import读取代码算成capture行为。

首轮没有未预期失败：

```text
tests.test_carla_metadata_parent_profile
16 methods PASS，0 skip，0 failure，0 error，4.493s，exit0
```

首轮之后只有前述编码前长度检查及对应的factory拒绝断言新增。
最终针对受影响边界与相邻路径再执行：

```text
test_retained_base64_json_and_evidence_bytes_are_bounded
test_full_candidate_evidence_replays_raw_and_exact_accounting
test_legacy_build_parse_and_full_schema1_are_exact_delegation
test_import_and_pure_operations_have_no_io_process_socket_or_capture
4 methods PASS，0 skip，0 failure，0 error，1.197s，exit0
```

不把重叠的四方法加成“20项完整套件”。
第一轮已经包括profile/schema/API混配、身份/index/path/host注入、
HTTP/status/header/base64/JSON/type/mode负例、raw/parsed/counts/flags变造、
完整before/after漂移、旧schema1精确委托和真实raw继续失败。

两个命令使用同一外层/父进程限制；首轮的完整命令：

```sh
timeout 20s env PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c 'import os,resource,sys,time,unittest,json; os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,ceiling in ((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,10),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind); bound=min([ceiling]+[v for v in (soft,hard) if v!=resource.RLIM_INFINITY]); resource.setrlimit(kind,(bound,bound))
sys.path.insert(0,os.getcwd()); suite=unittest.defaultTestLoader.loadTestsFromName("tests.test_carla_metadata_parent_profile"); print(json.dumps({"planned":suite.countTestCases(),"affinity":sorted(os.sched_getaffinity(0)),"limits":{str(k):resource.getrlimit(k) for k in (resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)}}),flush=True); started=time.monotonic(); result=unittest.TextTestRunner(verbosity=2).run(suite); print(json.dumps({"methods":result.testsRun,"skips":len(result.skipped),"failures":len(result.failures),"errors":len(result.errors),"seconds":round(time.monotonic()-started,3)}),flush=True); sys.exit(not result.wasSuccessful())'
```

最终命令保持该限制包装，仅将loader改为上述四个完整方法名的
`loadTestsFromNames`。实际affinity `[0,1]`、AS1GiB/CPU10s/core0/file16MiB；
对继承soft/hard均取更紧值，外层wall20秒。没有使用标准native helper的更宽额度。
未运行现有大套件；没有修改生产代码来配合测试。
默认 `git diff --check`、暂存后 `git diff --cached --check` 通过，无策略排除。

## 身份与旧文件保全

| 新文件 | Bytes | SHA256 |
| --- | ---: | --- |
| metadata_parent_profile.py | 10729 | `dd8c4a65e1db113dfd303ffba875ed2924c66cef89771a40054fc52068f9de78` |
| test_carla_metadata_parent_profile.py | 22046 | `5a9153d73c4fdeae3e42f98be2d9115241f50aede29feb8ce3e9476c36195da9` |

以下四份旧生产文件在修改前、定向测试后完整SHA均相同：

| 旧生产文件 | Bytes | SHA256，前后相同 |
| --- | ---: | --- |
| ue_private_link_ubt.py | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |
| inventory_private_ubt_metadata.py | 40264 | `691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d` |
| run_isolated_baseline.py | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| isolated_build_task.py | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |

`git diff --exit-code f385989 -- scripts tests config Makefile
docs/carla-metadata-first-failure-compatibility-20261206.md` 在旧tracked文件上为空；
新增文件另行明确暂存。没有改原报告或独审、旧schema/capture/registry/catalog。
没有SDK/package/NuGet/third_party正文、额外attempt文件或Docker/socket访问，
没有新cohort、capture重试、XML求值、39th evaluation、.NET/UE/link/CARLA/RPC/GPU，
没有安装/网络/系统配置操作。旧build003/E5/used inputs保持。

root需先独审并决定是否接线这份离线代码。
T7.5仍OPEN；真实daemon来源、live语义fixture和全新capture须另行批准。
此处所有授权false、SEMANTICS_UNVERIFIED和原PAUSED边界不能由解析成功解除。
