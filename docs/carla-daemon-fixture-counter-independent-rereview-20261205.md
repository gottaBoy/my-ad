# Daemon fixture B 派生计数独立复审

**原P2-1残留：CLOSED，限已交付的有限SYNTHETIC协议。未发现新的具体P1/P2/P3。**
原P2-2/P3的CLOSED结论保持；这不是整体16项验收、来源或live执行许可。

审查日期2026-12-05，America/New_York；文件名沿任务指定20261205。
任务 `task_8391d0317983` / dispatch `ctx_6780c8083c11`。
精确候选 `655d8ea3e2c15f3ebcba555f8c4b71097095b9e8`，
计数修正前候选 `bcef5754c4f15c373997e7616bcd6bdaf8f2f0ad`。
本报告独立于作者报告；作者50/11方法结果不计入本次执行。

## 关闭依据

候选 `scripts/carla/observe_daemon_fixture.py:286-295` 只增加六行：
两个stream各自初始化累计值；对完整phase key集合的每个规范record，
先比较 `count <= MAX_INT - total`，再相加。
没有截断、饱和、改字符串或放宽冻结A JSON reader，也没有修改finish来事后补空账。

不变量具体成立于以下代码约束：

1. 第399-406行的`_raw_record`要求真实bytes；显式observed走非负真实int且
   `<=MAX_INT`的`integer`检查，并要求不小于原bytes长度。
   隐式observed是非负`len(bytes)`；MissingEvidence默认两stream长度均为0。
2. 第280-282、348-358行覆盖整个固定phase集合，拒绝跨phase事件。
   P为5 commands+5 readers=10；F为14 commands+7 readers+26 HEAD=47，
   包括source_end、cleanup、未提供事件和可能不执行的失败尾部。
3. 第293行在加法前检查剩余额度；由零开始归纳，每一步累计值都在
   `[0,MAX_INT]`。stdout/stderr各有独立累计值，不把它们相加后误拒。
4. 第316-328行每key最多exchange一次；实际保留rows是这个集合的子集。
   第711-713行的KeyboardInterrupt/OSError处理只替换exception和complete，
   不改变stdout/stderr、observed字段或duration。其他partial/timeout/truncated
   状态也不增加observed值。所有项非负，所以任何实际保留子集的和不超过准入总和。
5. 第788-792行原receipt四个stream计数仍按保留rows求和；新不变量直接保证
   observed的两个结果处于冻结wire整数域，不依赖最后的字节预算检查掩盖溢出。
   F入口第856行先完成`_Flow`及准入，再在第861行开始外部P重放。

`_result_record`、`_Flow`和实际调用固定表的其余代码逐字未变。
证明适用于当前有限内存脚本接口，不把此准入推论成真实streaming或来源保证。

## 独立触发与边界

使用精确Git导出的候选实际module、固定脚本构造和冻结A依赖。
独立probe自行按Result字段计算总量，未调用作者新增`observed_total`测试helper；
接受结果必须经过实际`validate_evidence`重放，并从raw各行重新求和对照receipt。

| 独立检查 | 实际观察 |
| --- | --- |
| 原C:P2 rc=-9、observed_stdout=MAX | 明确`phase stdout observed counter before dispatch`，exchange调用0，adapter.calls=[]，原Result和数字不变 |
| stderr=MAX，再给source_end一个保留字节 | 计数恰为MAX+1，明确stderr counter错误，零exchange拒绝 |
| P/F各自跨两个事件、分别测stdout/stderr越界 | 均零exchange拒绝；P5/F13等潜在清理尾部已计入 |
| 超限F在外部P重放前拒绝 | exchange与`validate_evidence`双哨兵均未调用 |
| P/F两stream同时各为MAX、MAX-1或1000000 | 6组均返回可重放INCOMPLETE；两独立计数准确等于目标，分别保留10/47项原账，source_end原None退出保留 |
| 合法全脚本总量MAX，C:P2为partial及-9 | 实际8项子集，原单条observed与-9/complete=False未改，INCOMPLETE可重放 |
| F14为KeyboardInterrupt或OSError、rc=None，stderr总量MAX | 两异常均保留原None、异常及计数；source_end不执行，receipt计数仍准确且可重放 |
| 实际MissingEvidence事件 | 只有setup时继续记录缺失C:P1，原None/异常、两stream零计数保留，INCOMPLETE可重放 |
| 只有setup的observed=MAX | 单行INCOMPLETE计数MAX且可重放；再提供潜在P5非零尾部立即零dispatch拒绝 |

这里的MAX都是`9223372036854775807`；没有分配、读取或发送与该数字对应的巨量流。
超过总量时采用任务允许的保守脚本预拒绝；即使某条尾部因早期失败本不会执行，
也不会先dispatch再丢整份Evidence。
合法但语义上失败的计数仍如实记录，没有被改成成功、None或较小数值。

原复审 `1f4b9601f1bcc3106996eadfe3a6c1680ef3efc4` 中的触发曾实际执行8项，
返回receipt计数`9223372036854779667`并在validator报JSON integer range。
本轮相同原触发已在零exchange阶段拒绝，因此该残留可以关闭。
旧probe的1 ERROR/exit1原文保留，不将当时结果回填为通过。

## 其他派生整数

本次对finish/raw及直接固定依赖中的其他加法、sum和len核对了具体界限，
独立probe还从实际`_phase_keys`、`_cap`、`request_head`重算下表主要数值：

| 字段或计算 | P上界 | F上界 | 依据 |
| --- | ---: | ---: | --- |
| operations | 10 | 47 | 固定key，不能重复exchange |
| event_index | 9 | 46 | 已保留row下标 |
| commands_attempted | 5 | 14 | 固定commands集合 |
| head | 0 | 26 | 两轮各13条固定请求 |
| retained stdout | 2818048 | 3964928 | 每个固定key的stdout cap之和 |
| retained stderr | 655360 | 3080192 | 操作数乘65536 |
| logical粗界 | 1736 | 6250 | 操作数乘(1+121 samples)，再加4 files+512通过验证的manifest行 |
| elapsed/start/end ms粗界 | 6000000 | 28200000 | 操作数乘每项duration上限600000；包含迟到后才拒绝的一项 |
| deadline ms | 60000 | 120000 | 原绝对截止，F保留90+30和收尾窗口 |
| head_request_bytes | 0 | 13312 | 26乘冻结A每请求512B；实际固定26请求重算为4304B |

P stdout细分为两manifest各1MiB、version256KiB、其余7项各64KiB。
F为两manifest各1MiB、version256KiB、26 HEAD各16KiB、其余18项各64KiB。
这些是粗界，实际阶段字节准入还会拒绝部分大组合。
logical在正常流程仍另受512预算检查；即使失败后再做有限收尾，
粗界也远小于MAX_INT。

source文件size临时和由四个cap约束：128+64+1+1=194MiB=203423744B，
另有原200MiB检查；source个人identity整数仍各自受wire范围限制。
两个manifest各至多1MiB，解析前临时行数和粗界2097152，
只有通过总行数512检查后才加进logical。
冻结A `build_observations`只有26对，每request<=512、response<=16384，
临时总和也有固定粗界439296B，并受524288B总raw限制；
最终envelope<=1048576B，所以observations_bytes不能接近整数边界。
P/F raw、receipt bytes分别受原4/8MiB、64KiB及共同容量预留约束。
其余derived是固定投影、受检单项或bool，没有另一处未约束的数字总和。

这些数值界限由代码的真实类型、项数和长度限制支持，
不是只因Python任意精度加法不会溢出而宣称wire安全。
冻结A reader整数范围、结构嵌入深度、AS和samples预检全部未改。

## 本次实际执行

入场`git status --short`为空，reviewer HEAD为
`1f4b9601f1bcc3106996eadfe3a6c1680ef3efc4`。
没有merge/cherry-pick作者或root历史；使用最小不可变Git export：
`/tmp/carla-daemon-counter-review-lmkJQ4`，
仅候选B module/tests/新计数报告及冻结A module。
指定路径`git archive ... | tar -x -C ...`仅导出源码，
没有装载或解包生成的fixture archive/image。

每轮都在专用父wrapper、导入测试模块前，取cap与全部有限继承soft/hard的最小值：
wall20s、CPU10s、AS1GiB、最多2 affinity CPU、core0、file16MiB。
实际两轮均打印affinity `[0,1]`，
CPU `(10,10)`、AS `(1073741824,1073741824)`、
core `(0,0)`、file `(16777216,16777216)`。
未在shared setUpModule或共享解释器永久修改限制。

| 本次独立执行 | methods/skip | 结果 | monotonic秒 | raw exit |
| --- | --- | --- | ---: | ---: |
| 最终完整候选模块，仅一次 | 50/0 | PASS，0failure/0error | 1.779894 | 0 |
| 独立窄计数及上界回归 | 7/0 | PASS，0failure/0error | 0.218393 | 0 |

覆盖有重叠，不相加为57个独立方法；作者50/11结果不计入本表。
本轮没有测试失败。没有重跑旧41、旧30、A21或旧失败probe，
也没有改写旧历史中的41PASS、计数ERROR/exit1及更早四个缺陷probe。
本次是新候选上的修正验证，不是重命名旧结果。

完整模块实际命令：

```sh
timeout --signal=KILL 20s python3 -I -B -S -c 'import hashlib,json,os,resource,sys,time,unittest
for kind,cap in ((resource.RLIMIT_CPU,10),(resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind)
 bounded=min([cap]+[x for x in (soft,hard) if x!=resource.RLIM_INFINITY])
 resource.setrlimit(kind,(bounded,bounded))
os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
print("BOUNDS",sorted(os.sched_getaffinity(0)),{str(k):resource.getrlimit(k) for k in (resource.RLIMIT_CPU,resource.RLIMIT_AS,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)},flush=True)
sys.path.insert(0,"/tmp/carla-daemon-counter-review-lmkJQ4/tests")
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

末尾另核对正常P/F四份bytes，不增加unittest方法数。
独立probe在同样的父wrapper内执行：

```sh
timeout --signal=KILL 20s python3 -I -B -S /tmp/carla-daemon-counter-independent-probes.py
```

probe为本轮/tmp新文件，11695B，
SHA256 `59ba7b1925a4e412999e45dc0b4ed7cf2e35b694518bdf6952522e9e2b2eeb0a`；
未改作者tests或任何旧probe。

## 精确身份与保全

| 候选文件 | Bytes | SHA256 |
| --- | ---: | --- |
| B module | 44463 | `19f510adaf99aad66ed660f52246701651e1805b95b4da3c90899c550e2bc7a0` |
| B tests | 56980 | `9652210cf5f00acaffd0e4a7582160fc8254365fa5a5b4343bb23666bf2e09cb` |
| 作者计数报告 | 12349 | `2c1af1fe266925751da5f08767d2042a43b4824e3af268437a155afd88f6b60c` |

正常P/F四份输出独立计算，仍与最初B、bcef575候选逐字相同：

| 输出 | Bytes | SHA256 |
| --- | ---: | --- |
| P receipt | 4635 | `11fd5a341e452b53b5f9488ec35e506b481bf5ecd9dacb3513e9c8f9220d43aa` |
| P raw | 18218 | `15d31f46c7a8605a6631712f6dc41662de3a0d7f211cd591e9ead9227881eee8` |
| F receipt | 10365 | `dc2261ae9dac889d288dedb451812d0652aea8bb03509ff2086aba14fe2d7e47` |
| F raw | 88309 | `142d01f35c31947b988c92b6c2f3d0caea6a95c31d7b1c3744513150b8fecb09` |

下列冻结文件从候选Git对象核对SHA，与原交付相同：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| A module | 22936 | `d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd` |
| A tests | 32751 | `f6af4586990b13b772e7a453cb8b3b8dce3e53a6e3ddc6f4deef94cbfa09114c` |
| A实施报告 | 17160 | `d3de5dfbce8ed962fd4b811f01b78561884e268f26e5ac0a0bd3d25b7276b6d4` |
| 原B实施报告 | 20785 | `ef4c5afa3779e369a0454420b4da7df3f85729a6cfa315a538888910dccac467` |
| 首修正报告 | 14595 | `32bf0616d5da97cd68bc3915f001c064da9983b38b0f2d5d697536b37a03b347` |
| 首独审报告 | 9904 | `9b7d3c7f32699582eab830014fdae5f5d5174f43d65220af745aac2552f11370` |
| 上轮独立复审 | 16409 | `095c52f999029cd886a83f3dd8788fa55edb26d7f6dd80b2ee89ffdefee5e9ea` |

`git diff --name-status 655d8ea3^ 655d8ea3`只有B module/tests及新增计数报告；
module diff精确只有六行增加。bcef575到候选再多一条上轮独审报告新增，
其与1f4b960的精确diff为空。排除这四条精确路径，其余全tracked diff为空，exit0。
因此A三文件、原B/首修正/首独审报告、计划/旧复审、
生产metadata/helpers/config/使用输入/Makefile/生产API均未变。
没有通用pin放宽、生产接线或catalog修改。

默认 `git show --format= --check 655d8ea3e2c15f3ebcba555f8c4b71097095b9e8`
exit0。status、指定Git show/diff/stat、源码export、wc/sha256sum及两轮测试均exit0。
只读3361B普通文件 `/tmp/carla-daemon-fixture-counter-fix-20261205.txt`、
候选和直接冻结依赖Git对象/源码；没有扩展目录或读取任何新原源。
本轮原源、宿主来源读取均为0B。
本工作区只新增此独审报告；最终commit/bytes/SHA在worker_done外部给出。

## 保持开放

完整50方法保留原wire/深度/AS/samples、字节容量及环境预检，
也通过UNKNOWN不清理、owned full-ID门槛、原exit/异常/raw、cleanup期限、
P60s/F90+30/120s和默认PLAN_ONLY/execute无条件PAUSED/pin不可开启等相邻检查。
本次未发现这些保护退化；四个live/capture/build/production权限仍是真正false。

本次仅在内存中运行SYNTHETIC脚本及生成固定bytes；
没有被测真实Popen/socket/Docker/systemctl/dpkg/source/bin/proc/package、
SDK/NuGet/旧attempt/ORIGINAL访问，没有native/.NET/UE/link/CARLA/RPC/driver/GPU、
安装下载或系统修改。固定Python/timeout及Git只是授权审查工具，不是P/F执行。

来源tuple、packet hash、布尔声明和可重放receipt不认证本机daemon。
真实adapter、streaming/nofollow/held-fd/发布/watchdog/磁盘采样、
实际来源/权限、CLI适配和live语义仍未交付或未经验证；
本报告不打开pin、不授权P/F或capture/build/production。
原生产14/41/82/38/120s不扩大，T7.5及整体16项仍OPEN，runtime/CARLA/GPU保持PAUSED。
