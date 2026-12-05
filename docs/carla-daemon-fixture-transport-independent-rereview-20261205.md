# Daemon fixture B 窄修正独立复审

审查日期：2026-12-05，America/New_York。文件名沿任务指定20261205。
任务 `task_02f827ca0e65` / dispatch `ctx_83b033c4b0fc`。
独立复审精确候选 `bcef5754c4f15c373997e7616bcd6bdaf8f2f0ad`，
初始B为 `3b47a24bc3b787e454ecd0f5770629e07fef4b6d`；
原独审 `53f6c5da629358eecaf65a31ee98cefb65f997ba` 原文与失败历史保留。
作者修正报告及其41方法结果是参考材料，不计作本次独立执行。

## 发现与结论

| 原发现 | 本次状态 | 结论 |
| --- | --- | --- |
| P2-1：接受的结构值产生不可重放Evidence | **OPEN，部分修复** | samples/AS原触发及完整raw深度边界已修；新增派生计数溢出复现，仍能返回自身validator不能读取的INCOMPLETE |
| P2-2：单流合法但阶段聚合收尾丢回执 | **CLOSED，限有限SyntheticIO接口** | 固定全phase容量在零dispatch预拒绝，含缺证尾部；P4MiB/F8MiB/receipt64KiB未提高 |
| P3：环境先序列化后检查64KiB | **CLOSED** | 单项、总字符及JSON转义成本先检查，随后才序列化；合理Unicode/128键及HOME类变量保持 |

有一个具体P2残留，归入原P2-1未闭合范围；未发现其他具体P1/P2/P3。
本候选不能按“三发现全部关闭”批准。这个结论只涉及已交付的纯synthetic协议，
不是对未授权live adapter能力的要求。

### P2-1残留：合法单项observed计数相加后超出冻结wire整数域

位置均为候选精确源码 `scripts/carla/observe_daemon_fixture.py`：

- 第393-400行：单项`observed_bytes`允许达到`fixture.MAX_INT`；
- 第278-308行：容量准入计算字节长度，没有约束派生计数的整数和；
- 第782-786行：直接相加各行`observed_bytes`，将超范围整数写入receipt；
- 第789-793行：只检查receipt/phase字节数，仍返回Evidence；
- 第942行：validator首先用冻结A reader读取receipt，拒绝超范围整数。

冻结A `daemon_semantics_fixture.py:139-164` 的整数范围未变，仍为
`[-MAX_INT, MAX_INT]`，其中`MAX_INT=9223372036854775807`。
新增`_wire_structure`检查单项输入，未覆盖生成的receipt计数。

独立内存复现只在正常P脚本上改一项，不分配或读取巨量数据：

```python
events = T.script("P")
events["C:P2"] = replace(
    events["C:P2"], returncode=-9,
    observed_stdout=b.fixture.MAX_INT)
adapter = T.synthetic(events)
evidence = b.simulate_provenance(
    adapter, T.P_CONTEXT, inherited=T.ENV, entry_as=T.ENTRY_AS)
b.validate_evidence(
    evidence, T.P_CONTEXT, inherited=T.ENV, entry_as=T.ENTRY_AS)
```

SyntheticIO和phase准入都接受；实际fake调用为：

```text
R:setup, C:P1, R:source_begin, R:manifest0, R:manifest1,
C:P2, C:P5, R:source_end
```

实际返回及失败：

```text
status                         INCOMPLETE
C:P2 raw returncode             -9
C:P2 stdout observed_bytes      9223372036854775807
receipt observed_stdout_bytes   9223372036854779667
receipt bytes                   3619
raw bytes                       15326
validate_evidence               PreparationError:
  invalid bounded JSON: JSON integer range
```

该和比MAX_INT大3860；各单项仍是允许范围内的真实int。
raw保留了原-9和截断信息，receipt字节预算也未超，但validator不能读取receipt。
独立probe为1方法/0skip/1 ERROR，raw exit1，未把这个缺陷复现记为通过。
它证明当前有限fake接口的输入域与派生wire域仍未闭合，
不声称真实daemon曾输出如此大的流，也不涉及实际来源或权限升级。

窄建议：沿现有有限脚本准入，在任何exchange前，对所有可能被保留行的stdout和
stderr observed计数分别计算有界总和并明确预拒绝超MAX_INT脚本；
或另行审查能够忠实表示溢出的错误协议。
不要放宽A reader、截断真实计数、把错误改成成功，或在收尾抛异常后补空账。
补充两stream的总和边界、合法端点和失败尾部回归后再复审此P2。
本独审没有修改作者代码或其测试。

## 原触发及相邻保护

### P2-1已修部分

候选第94-121行递归预检真实类型、整数域、每容器128项、key128字符、
4096节点、65536总字符以及完整raw嵌入深度20。
第273-275行在SyntheticIO构造时检查Result及可选Event.request；
第403-422行检查exception精确枚举和samples；
第156-162行将AS限定为None或冻结整数域内真实int。
policy和实际request也在第645、685行检查，没有放宽冻结A reader。

本次独立回归确认：

- 原C:P2 `at_ms=0.0`以及NaN均在SyntheticIO构造期拒绝，exchange为0，
  原Result.returncode仍为-9，未把非法样本转换为整数。
- 原`entry_as=(2**63,2**63)`在P和F均零exchange拒绝，原pair不变。
  完整41方法还覆盖合法MAX_INT端点、异常对象、非法request类型及宽/深结构。
- raw整体深度20的语义错误sample返回可重放INCOMPLETE并保留-9；
  深度21零exchange拒绝，不是仅从samples局部树根计20层。
- wire合法但语义错误的`at_ms=False`仍保留False和-9，
  返回INCOMPLETE且validator可以重放，没有冒充合法时间或成功。

这些具体旧触发可关闭；上述派生计数新触发使P2-1整体仍OPEN。

### P2-2容量修正

第343-375行的phase keys、reader request与实际第728-735行共享固定构造。
P为5 commands+5 readers；F为14 commands+7 readers+26 HEAD。
没有增加槽位/重试，也不以脚本仅有的条目代替整个可能执行集合。

第278-308行准入为所有固定key计入现有事件或MissingEvidence默认行：
原cap下stdout/stderr的规范base64记录、request、AS、policy、三个时间戳、
raw envelope和分隔符均纳入。source PID按最大10位、container full-ID按64位；
HEAD request记录长度固定。时间戳用MAX_INT宽度保守估算，实际虚拟时钟受事件数
及duration每项600000ms约束，足以覆盖异常处理将complete改false多出的字节。
缺失事件失败尾部也预留；不是catch后丢原账再造空receipt。

另预留完整64KiB receipt；P可变Info规范投影在序列化后至多32KiB，
其余source/package/slot/policy/issue字段有固定schema与长度上界，
没有把原始任意Info整体复制到receipt。F只比较Info，不将该可变投影复制进derived。
字节容量与上面P2-1整数计数的表示问题分别判断。

原聚合触发由独立probe重新构建：两份manifest各1048576B，保留正确目标MD5行，
追加合法未知ASCII路径；source size/SHA/MD5重新绑定，直接parse_sources通过。
setup/source_begin/source_end/info各65536B，version262144B，
10个operation的stderr各65536B；每单流合法。
现在`phase capacity before dispatch`明确拒绝，adapter.calls=[]，exchange哨兵未调用。

F8MiB定点也零exchange拒绝，外部P validator哨兵证明没有在F自身容量拒绝前
偷偷重放外部P。构造`_Flow("F",...)`已移到packet/P验证之前。
完整41方法同时通过Info转义后大投影预拒绝、缺失事件失败Evidence独立重放、
截断/timeout/原exit保留等覆盖。
本次未发现仍能因阶段字节容量而在finish丢失Evidence的具体触发，
在明确允许的保守有限脚本预拒绝方案内关闭P2-2。
这不证明任何真实streaming、held-fd、发布或watchdog实现。

### P3环境修正

第124-153行先验证精确dict/str、128个输入键、单key/value长度、
共享字符数、NUL和JSON转义编码成本，再调用canonical；
没有旧`k+v`临时拼接。输出加入固定环境项后再检查，允许最多128+5项。
ASCII、引号/反斜线/短转义、BMP和非BMP成本与ensure_ascii规范JSON一致。

独立serializer哨兵确认原`{"HOME":"x"*65537}`、128键聚合、
32768引号、6000非BMP字符都在serializer前拒绝且不改原mapping。
5000非BMP字符、128个合理键仍可接受；输入合限但固定增项导致输出超限也拒绝。
完整41方法还覆盖长key、控制字符、中文、引号/反斜线/换行/tab、
HOME/home/CODEX_HOME值与存在性保持及不泄露秘密。
本次未改实际进程HOME或AS，不读取os.environ。

## 实际执行

测试使用最小不可变Git export
`/tmp/carla-daemon-b-rereview-Dvi4tq`，仅候选B module/tests/修正报告及冻结A module。
没有cherry-pick候选或merge作者/root历史，没有用作者工作区可变文件代替Git对象。
Git export使用指定路径的`git archive ... | tar -x -C ...`；
这是源码导出，不是装载/提取生成的fixture tar/image。

每个测试进程在导入测试模块之前，由专用父wrapper设置：
wall20s、CPU10s、AS1GiB、最多2 affinity CPU、core0、file16MiB，
取cap与所有有限继承soft/hard的最小值，保留更紧限制。
实际打印affinity `[0,1]`、CPU `(10,10)`、AS `(1073741824,1073741824)`、
core `(0,0)`、file `(16777216,16777216)`。
没有在共享解释器或setUpModule设限。

| 本次独立运行 | methods/skip | 结果 | monotonic秒 | raw exit |
| --- | --- | --- | ---: | ---: |
| 最终完整作者模块，仅一次 | 41/0 | PASS，0failure/0error | 1.456851 | 0 |
| 四个旧触发的修正验证 | 4/0 | PASS，零dispatch拒绝及环境serializer哨兵 | 0.150181 | 0 |
| 完整raw深度/语义错误及F准入顺序 | 2/0 | PASS | 0.063489 | 0 |
| 派生observed计数独立缺陷复现 | 1/0 | ERROR，JSON integer range | 0.009857 | 1 |

各轮存在覆盖重叠，不相加为独立方法数，不改写原30PASS和四缺陷probe exit1历史。
原报告记录的3方法2ERROR/1FAIL及聚合1ERROR原文保留；
本次旧触发检查是修正后的新执行，不把当年的失败记成通过。
作者41/12/5轮也不纳入本表。

实际完整模块命令：

```sh
timeout --signal=KILL 20s python3 -I -B -S -c 'import hashlib,json,os,resource,sys,time,unittest
for kind,cap in ((resource.RLIMIT_CPU,10),(resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind)
 bounded=min([cap]+[x for x in (soft,hard) if x!=resource.RLIM_INFINITY])
 resource.setrlimit(kind,(bounded,bounded))
os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
print("BOUNDS",sorted(os.sched_getaffinity(0)),{str(k):resource.getrlimit(k) for k in (resource.RLIMIT_CPU,resource.RLIMIT_AS,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)},flush=True)
sys.path.insert(0,"/tmp/carla-daemon-b-rereview-Dvi4tq/tests")
from test_carla_daemon_fixture_transport import TransportTests
suite=unittest.defaultTestLoader.loadTestsFromTestCase(TransportTests)
started=time.monotonic()
result=unittest.TextTestRunner(verbosity=2).run(suite)
print("RESULT",json.dumps({"methods":result.testsRun,"skips":len(result.skipped),"errors":len(result.errors),"failures":len(result.failures),"seconds":round(time.monotonic()-started,6)}),flush=True)
if result.wasSuccessful():
 f,_,_=TransportTests("test_normal_F_14_slots_26_HEAD_source_restart_and_cleanup").f()
 p=TransportTests.provenance
 values=[(len(v),hashlib.sha256(v).hexdigest()) for v in (p.receipt,p.raw,f.receipt,f.raw)]
 expected=[(4635,"11fd5a341e452b53b5f9488ec35e506b481bf5ecd9dacb3513e9c8f9220d43aa"),(18218,"15d31f46c7a8605a6631712f6dc41662de3a0d7f211cd591e9ead9227881eee8"),(10365,"dc2261ae9dac889d288dedb451812d0652aea8bb03509ff2086aba14fe2d7e47"),(88309,"142d01f35c31947b988c92b6c2f3d0caea6a95c31d7b1c3744513150b8fecb09")]
 print("NORMAL_P_F",json.dumps(values),flush=True)
 assert values==expected
sys.exit(not result.wasSuccessful())'
```

该命令最后另作正常P/F字节核对，不增加unittest方法数。
独立probe在相同限额wrapper中执行，文件
`/tmp/carla-daemon-b-rereview-probes.py`，11269B，
SHA256 `f41696b10ab8a169a91a63f040f9921a2ba8ff304715b918f678f5bfd983408f`：

```sh
timeout --signal=KILL 20s python3 -I -B -S /tmp/carla-daemon-b-rereview-probes.py old
timeout --signal=KILL 20s python3 -I -B -S /tmp/carla-daemon-b-rereview-probes.py boundaries
timeout --signal=KILL 20s python3 -I -B -S /tmp/carla-daemon-b-rereview-probes.py counter
```

独立probe只在/tmp新增，没有改候选tests或旧probe文件。
旧`/tmp/carla-daemon-b-*-negative*.py`只读以复用精确触发，没有执行或重写其旧结果。

## 身份与保全

| 精确候选文件 | Bytes | SHA256 |
| --- | ---: | --- |
| B module | 44110 | `d9ea1942f413c86459fe40cc007a17b4ecd62b2fd25f2244a85c2c2331b26876` |
| B tests | 48420 | `8cff65b8784ba42a074f086b2d260b0896d9dc362fd68ff047d8e81a369c4670` |
| 作者修正报告 | 14595 | `32bf0616d5da97cd68bc3915f001c064da9983b38b0f2d5d697536b37a03b347` |

正常P/F独立计算，与初始B交付逐字相同：

| 输出 | Bytes | SHA256 |
| --- | ---: | --- |
| P receipt | 4635 | `11fd5a341e452b53b5f9488ec35e506b481bf5ecd9dacb3513e9c8f9220d43aa` |
| P raw | 18218 | `15d31f46c7a8605a6631712f6dc41662de3a0d7f211cd591e9ead9227881eee8` |
| F receipt | 10365 | `dc2261ae9dac889d288dedb451812d0652aea8bb03509ff2086aba14fe2d7e47` |
| F raw | 88309 | `142d01f35c31947b988c92b6c2f3d0caea6a95c31d7b1c3744513150b8fecb09` |

冻结对象亦从候选Git对象核对：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| A module | 22936 | `d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd` |
| A tests | 32751 | `f6af4586990b13b772e7a453cb8b3b8dce3e53a6e3ddc6f4deef94cbfa09114c` |
| A实施报告 | 17160 | `d3de5dfbce8ed962fd4b811f01b78561884e268f26e5ac0a0bd3d25b7276b6d4` |
| 原B实施报告 | 20785 | `ef4c5afa3779e369a0454420b4da7df3f85729a6cfa315a538888910dccac467` |
| 原独审报告 | 9904 | `9b7d3c7f32699582eab830014fdae5f5d5174f43d65220af745aac2552f11370` |

`git diff --name-status bcef5754^ bcef5754`仅B module/tests及新增修正报告。
初始B到候选的额外路径只有上述三文件和原独审报告；原独审报告与53f6c5d精确diff为空。
排除这四条精确路径后，初始B到候选的全tracked diff为空，exit0，
因此A/旧metadata module/tests/private/inventory/runner/task/config/Makefile/
计划与旧复审/所有使用输入都未改。没有通用pin放宽或生产接线。

入场`git status --short`为空，reviewer HEAD为53f6c5da629358eecaf65a31ee98cefb65f997ba；
本次只在自己的工作区新增本报告，未改或删除已有文件。
`git show --format= --check bcef5754c4f15c373997e7616bcd6bdaf8f2f0ad`默认策略exit0。
其余Git show/diff/cat-file、指定/tmp边界和旧probe文本读取、
wc/sha256sum、源码export均exit0。
新增报告的`git diff --no-index --check /dev/null <report>`返回1，
没有whitespace诊断，表示两个文件有差异；不将该差异状态误报成测试失败。
本次唯一测试非零退出为上表保留的计数缺陷probe。
读取仅限指定3739B修正边界、候选/直接依赖Git对象、原独审和三个旧/tmp runner/probe，
没有扩大到生产树或宿主来源扫描。
本报告最终bytes/SHA和独立review commit由worker_done外部给出，不自嵌循环hash。

## 执行边界

默认PLAN_ONLY、所有参数入口PAUSED、execute/PausedLocalAdapter无条件拒绝、
即使临时改pin也不能开启，完整41方法验证通过。
固定P5/F14/26HEAD、唯一--config/固定--host、HOME类变量保留、
AS继承声明、UNKNOWN不清理F10-F13、owned full-ID普通清理、
迟到load未知效果、原exit/None/信号/异常、P60s/F90+30/120s等相邻保护未发现退化。
完整模块包括import无副作用以及真实process/socket/source/特殊节点调用哨兵。

全部只用SYNTHETIC内存fake；未调用真实Popen/socket/Docker/systemctl/dpkg，
未读取宿主bin/proc/package/source、SDK/NuGet/third_party、旧attempt或ORIGINAL。
没有P/F/production、native/.NET/UE/link/CARLA/RPC/driver/GPU、安装下载或系统修改。
外层固定Python/timeout与Git是审查工具，不是被测transport。

有限容量估算不是streaming实现；source tuple、磁盘样本、nofollow/held-fd等synthetic
字段不证明本机来源。真实adapter、实际权限/来源、流限额/原子发布/watchdog/CLI
适配/live语义仍未交付或验证，不能通过tuple/布尔声明/pin开启。
四个live/capture/build/production权限始终false；
生产14/41/82/38/120s和16项开放验收不变，
T7.5仍OPEN，live/CARLA/GPU保持PAUSED。本报告不授权任何真实动作。
