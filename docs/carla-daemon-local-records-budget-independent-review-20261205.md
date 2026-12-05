# L0 records 预算与失败收尾独立审查

实际日期2026-12-06，文件名沿任务指定20261205。
任务`task_ac8fd2d88fd6` / `ctx_58c79d73067a`，第二位独立审查者。
发现两项相关 P2：已接收的共享manifest行数超界无法生成失败receipt；
manifest源行没有纳入共同normal/logical entry预算。
建议修正这两项后再接受本候选为L0-only；未发现另一个I/O或授权升级问题。
codec完整协议及唯一完整42方法由另一位审查者负责，本报告没有重复该套件。

## P2-B1：合法单份 manifest 的组合会使失败收尾本身不可重放

位置：`scripts/carla/daemon_local_records.py:574-593`、
`:788-808`、`:923-936`、`:958-963`，以及`:382-390`。

两个manifest各自允许最多512行。PhaseBudget只按stream metadata、raw和保守
base64成本接收正文；encode把两份单独合法的manifest都标记
MANIFEST_UNVERIFIED，最后调用reparse才检查共享manifest_lines<=512。
该检查不因budget.stopped或ERROR而变成可表示的有界失败状态。

实际纯内存API复现：

```python
def manifest(count, target):
    return b"".join(
        b"0" * 32 + b"  " +
        (target if i == 0 else ("usr/share/item-%03d" % i).encode()) + b"\n"
        for i in range(count)
    )

b = PhaseBudget.for_phase(LocalProfile.P_V1)
# feed只是循环调用实际open_stream/reserve_read/commit_read；正文已由调用者提供。
feed(b, "source-docker-ce.md5sums.raw", manifest(257, b"usr/bin/dockerd"))
feed(b, "source-docker-ce-cli.md5sums.raw", manifest(256, b"usr/bin/docker"))
RecordCodec.encode(b)                    # RecordError("shared-manifest-lines")
b.fail("SHARED_MANIFEST_LINES")
RecordCodec.encode(b)                    # 同一RecordError，仍没有packet
```

实际接收正文27182B、normal_used=64454B、stream entries=2，远低于P正常区。
两个target唯一、路径规范、每份都在单文件/单份行数界内；
257+256=513只在最终共享计数拒绝。
已commit正文仍在budget内，没有被删除，但公开encode无法返回一份带原refs/ERROR
且可被实际reparse接受的INCOMPLETE receipt。
这违反已审计划第233-255行“更早停于有界INCOMPLETE、失败尾部不能finish丢账”的要求。
本次断言两次真实RecordError，未用替代reader或复制作者判据代替API。

窄建议：把共享源行/正常entry准入前置到有界源清单处理，或为已接收的超界正文
定义可重放的明确partial/invalid失败事实，使ERROR收尾仍能保留全部已commit raw。
不能删除正文、把已知行数伪改成512、放大预算或以空receipt绕过。
正常拒绝与“已发生数据的失败封存”需要区分；修正后以513行实际bytes再验证
正常停止及带ERROR的encode/reparse。

## P2-B2：源行与 normal entry 预留没有共同扣账

位置：`daemon_local_records.py:261-277`、`:286-295`、
`:708-727`、`:788-808`。

_room限制P normal<=504 / F<=496，但entries只来自open_stream的一项、
reserve_capacity显式描述；独立解析出的manifest_lines仅检查另一条<=512，
没有加入normal entry或共同512。
已审计划第250-253、496行明确正常源行/采样和收尾共享原logical额度。
当前reader会重建上述分离计数而接受它，不是仅writer忘记检查。

实际另一API组合：

```python
b = PhaseBudget.for_phase(LocalProfile.P_V1)
feed(b, "source-docker-ce.md5sums.raw", manifest(512, b"usr/bin/dockerd"))
b.reserve_capacity(entries=503)
b.fail("STOP")
packet = RecordCodec.encode(b)
result = RecordCodec.reparse(*packet, LocalProfile.P_V1)
```

实际receipt1862B，成功重放为INCOMPLETE_UNVERIFIED，
`budget.entries=504`、`counts.manifest_lines=512`、`tail_entries=1`。
共同normal源行/预留若按已审契约扣账，远不止504；
连单份512源行+stream描述+ERROR也已不能保留P8收尾entry的原分配。
这里没有增加主机文件或物理记录；问题是声称原logical/source-row预算成立的内存账
未把这些类别合并，不是检测到磁盘文件超过512。

窄建议：统一定义并独立重放“正常entry包含哪些源行/事件/永久容量”的计数，
为manifest行实际扣除剩余normal额度，和P8/F16收尾分配共同检查。
如果意图改成“manifest所有源行仅计一个stream entry”，须先由协调者明确修订
原源行契约，不能把当前单独512行检查当作已证明原504/496界。
与B1同时修复时仍要保留超界后的原始失败账，不因早停而丢已传入bytes。

## 其他预算与收尾结果

以下为本轮实际API或静态最坏schema核对，未发现另一具体问题：

- P/F固定4/8MiB中先扣192KiB，normal3997696/8192000B；
  三pool分别64KiB，normal不能借。永久capacity与pending reservation共同计费。
  exact/plus-one、短读、非法commit及重复同stream预留的拒绝不先破坏原pending/cost。
- 检测byte预付后使新工作停止，另一stream既有pending仍可实际commit。
  复现保留65536B prefix、probe=5a、observed65537、offset65536、total=null，
  以及并行stderr的`b"err"`，实际encode/reparse为不完整且四授权false。
- fail取消尚未提供bytes的pending，不能再commit旧token；observed仍0、total仍null，
  并明确INCOMPLETE。L0没有参数中未提供的外部读事实，
  该结果不能证明外部没有收到数据；调用者已经得到chunk时应先commit，
  不能把cancel/fail解释成外部已读bytes免费消失。
- stream512B元数据、`n+4*ceil(n/3)`保守重复编码成本与probe+16收费持续保留。
  固定52份HEAD最大raw为439296B，连每stream一个probe为439348B，低于512KiB；
  没有伪造一个不存在的第53个合法HEAD来做全局+1。
- 7类tail最大数字/状态及64个非BMP exception的实际编码均<=975B。
  P各行969/886/924/940/942/886/897B；
  F各行975/886/924/940/942/886/903B（按TAIL_ORDER）。
  failure pool已保留65536时写这些tail仍保持同一高水位，
  不把重复编码当成额外分配，也未借出normal额度。

### 完整 receipt 的独立保守包络

没有把作者43500B示例当最坏证明。本轮另外构造封闭schema编码上包络：
所有固定stream/ref均出现，按每种cap选择EOF/probe组合中最长的完整stream描述
（包含短数字与null的长度比较），
每parsed用384B最大JSON片段、14 command/26HEAD的时间取19位、
command/HEAD exception取64安全ASCII、7tail取上述非BMP最大字段、
128capacity行各取比可共同实现还宽的7/3/3位数值。
计数和正常预算字段使用保守较长表示。该包络故意忽略互斥和聚合配额，
因此不声称它是合法packet或通过reparse；只作序列化长度上界。

| 部分 | P B | F B |
| --- | ---: | ---: |
| command数组 | 5100 | 14286 |
| HEAD数组 | 2 | 26358 |
| 7tail数组 | 6452 | 6464 |
| capacity数组 | 2305 | 2305 |
| 完整schema包络（含refs/manifests/budget/counts等） | **16520** | **59930** |

F59930<65536，余5606B；当前关闭schema的receipt预留有支持，
未来加字段/扩大parsed或异常域不能沿用此结论。
独立实际复杂F packet使用82流、128capacity、MAX_INT末端时间、
最长正常exception和全部tail，receipt46388B，实际encode/reparse通过且仍
INCOMPLETE_UNVERIFIED。这份实际例子与上述保守包络分开，均不修复B1/B2。
7*1280+128=9088B及7entry<=P8/F16的tail本身足够，
缺口在正常源行/失败封存集成。

## Deadline 与设备

PhaseDeadline使用严格非bool整数和checked起点加法，冻结起点无renew/reset。
本轮在MAX_INT允许的末端start核对COMMAND10s、LOAD30s、HEAD2s、
CLEANUP5s、FINAL5s均夹紧原normal/cleanup/end；
P45/60/60、F90/115/120上界不延长，cutoff-1返回cutoff，cutoff返回None，
bool/float/负数/溢出拒绝。实际event的late由固定slot映射重算，
不以实际clock或调用者晚标记授予执行权限。

DeviceBaseline的六原向量通过所选实际方法：
逐device `f_bavail*f_frsize` checked-multiply、reserve256GiB、
共同sum正loss，增加不抵消另一盘、去重、缺失/漂移/时序/overflow边界由源码支持。
baseline是冻结值对象，无更新API，权限始终false。

同device矛盾样本的行为单独验证并界定：
两根st_dev相同，ARTIFACTS无loss而DOCKER_DATA声称loss20MiB时，
返回devices=1/loss0/within=true，只取固定首根代表。
这与当前报告已披露的首根算法及计划“同device只采首个代表一次”一致，
不是两个样本冲突被认证为真实磁盘一致。
L1若实际给两根独立且矛盾的可用值，必须仍遵守代表采样/身份协议；
本L0没有fstatvfs、物理磁盘或独占增长证明。

## 无 I/O 与精确对象

本轮使用固定Git archive的四份正文在内存编译/exec，
A/B/L0模块应用层import也处于I/O哨兵下；Python工具先装载stdlib。
所有probe成功/失败路径封锁open/Path/fd/stat/fstatvfs、
真实clock/环境/limits、Popen/socket、目录扫描/创建；
仅unittest自己的时长通过独立time命名空间可用。
没有给L0 clock fallback。退出后实际父环境对象、资源、affinity均未改变。
stdlib/Python loader/Git工具本身的源码读取不冒称不存在，
不属于L0取来源或执行真实P/F。

候选：
`dd7fc38977b958c4a7ccb91c2034d3dcdb4f59cb`，
父`17371c97372cf238c6562445a575ec5213d8fefe`，
diff只新增三文件：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| scripts/carla/daemon_local_records.py | 42751 | `e6d65b79e2285703d28287d6fdff491719008a21a6ce828f38730583ba1882a6` |
| tests/test_carla_daemon_local_records.py | 36736 | `2ebd4e36260fce73878138f2239766196651254400569a0af804ae503c713064` |
| docs/carla-daemon-local-records-implementation-20261205.md | 21344 | `1cc1cf0b8d41b849e03d1315349e6ff909f45d3422747785d4e9a825fa5e2425` |

直接冻结A22936B、B44463B从同commit加载；
相对已审2e9fef8的两module diff为空。源计划45671B及最终计划独审11143B
只用于对照契约，计划CLOSED不作为本实现通过。
本工作区入场干净，保持529d3ec，不merge候选/root，不改旧报告/Makefile/生产。

## 实际命令、方法与失败历史

固定内存probe脚本：
`/tmp/carla-l0-budget-review-taskac8.py`，
最终SHA256 `af914ddee8ec03b2081331bb90ddde20c60e0eba88be1c7f6577b5d06d1263c7`。
实际命令形状：

```sh
git archive --format=tar dd7fc38977b958c4a7ccb91c2034d3dcdb4f59cb scripts/carla/daemon_local_records.py scripts/carla/daemon_semantics_fixture.py scripts/carla/observe_daemon_fixture.py tests/test_carla_daemon_local_records.py | timeout 20s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-l0-budget-review-taskac8.py
```

1. 首次wrapper运行exit1：unittest.case自身调用perf_counter被全局clock哨兵阻断，
   在第一个产品方法执行前退出，无产品预算结果；原失败保留。
   随后仅给unittest runner/case独立time命名空间，应用time仍封锁。
2. 定点组合 **13 methods / 0 skip / 0 failure/error / 0.033s / exit0**，
   wrapper含加载0.0773709159984719s。9个独立方法+4个必要作者定点方法，
   作者方法只为normal exact/+1、短读、设备向量和无I/O成功失败对照。
   两个发现方法的OK是成功复现坏行为，不是候选已修复。
3. 增加完整schema包络后，只对新增方法运行同命令并附`worst-receipt`：
   **1 method / 0 skip / 0 failure/error / 0.002s / exit0**，
   wrapper含加载0.046351010001671966s，初算F59852B。
   之后发现HEAD request的null比三位数字更长，该初算不足以当最终上界；
   独立探针改为逐stream取EOF/probe组合最长描述，只再跑同一新增方法，
   **1 method / 0 skip / 0 failure/error / 0.003s / exit0**，
   wrapper含加载0.04774652000196511s，最终F59930B。
   两次重叠不相加；没有再跑前13或完整42，也没有修改候选。

脚本收尾保留默认13与单独包络选择；新增方法前的旧脚本完整hash未另封存，
不能回填其精确身份。上面实际方法集合/结果与新增后单方法结果分别记录。
不把另一审查者完整42、作者42/10/7与本轮相加，也不说自己完整跑过新版。
父专用wrapper至多2affinityCPU、AS1GiB、CPU10s、core0、file16MiB、
wall20s，软硬均保留更紧继承；回归内部无子进程/native/socket或系统资源写。

只读工具失败另记：一次对未导出工作区路径的rg返回ENOENT/exit2，
随后精确Git导出，不据无文件推断候选缺失。没有访问其他候选路径。
候选默认`git show --format= --check`、固定diff和最后身份核对exit0。

## 读取账与剩余范围

按完整正文计费含重复，保守显式输入上界：

| 类别 | B |
| --- | ---: |
| L0 module及精确导出/索引/选段，共7次完整处理 | 299257 |
| 实施报告两读 | 42688 |
| 新tests一读 | 36736 |
| A/B纯API头段各完整计一次 | 67399 |
| 固定修订计划与最终计划独审 | 56814 |
| 四次固定archive/内存loader，各四文件146886B | 587544 |
| 合计 | **1090438** |

再为Git内部check/diff处理预留256KiB，总上界1352582B<2MiB。
probe/本新报告创建、哈希/默认空白及提交重复自检另单列512KiB保守账，
不隐藏进已有repo输入或回填旧账。
原源/宿主来源新增 **0B**，旧7865762B与旧UNKNOWN保持不变。
没有读native/ORIGINAL、旧native package、proc/bin/systemctl/dpkg、
SDK/NuGet或attempt目录，没有private temp实验。

本报告仅第二审查的预算/尾部/deadline/device/无I/O结果；
codec完整协议由另一审查者报告，未越权修改其报告或替代其唯一完整42方法。
B1/B2需作者窄修后再审；不自行修候选或以本次OK放行L0。
L1-L3、P/F、真实来源/transport与production仍未授权，
16项主验收OPEN/runtime PAUSED，14/41/82/38/120s不扩。
