# B 派生 observed 计数窄修正

实际日期2026-12-06，Asia/Tokyo；文件名沿指定20261205。
任务 `task_9ab656051226` / dispatch `ctx_27cab71f0030`。
本机 `/home/my/orca/workspaces/my-ad/carla-ue-worker-wiring`，入场干净，
基线 `bcef5754c4f15c373997e7616bcd6bdaf8f2f0ad`。
仅cherry-pick原独审者报告
`1f4b9601f1bcc3106996eadfe3a6c1680ef3efc4`，本地为 `f9cf15c`，
没有merge整个root或作者其他工作。

只在 [B module](../scripts/carla/observe_daemon_fixture.py) 增加六行准入检查，
在 [B tests](../tests/test_carla_daemon_fixture_transport.py) 增加计数回归，
新增本报告。没有改A三文件、原B实施报告、首轮独审、首轮修正报告、
此次复审报告、计划/旧metadata/production helpers/config/使用输入或ORIGINAL。
我仍是实现作者，本报告不代替原审查者的定点独立关闭。

**本轮原源读取0B**：没有读取ORIGINAL/引擎源、宿主source/bin/proc/package、
SDK/NuGet、旧attempt或实际daemon来源；也没有读取/tmp probe。
只读指定repo代码/报告与Git对象。没有真实Popen/socket/Docker/systemctl/dpkg、
P/F/production、native/.NET/UE/link/CARLA/driver/GPU、安装下载或系统修改。
外层Python/timeout与Git是授权工具，被测接口仍只有SYNTHETIC内存脚本。
live pin None、execute无条件PAUSED及四个权限false保持不变。

## 残留与修正

[精确独立复审](carla-daemon-fixture-transport-independent-rereview-20261205.md)
对候选bcef575确认：

| 项目 | 独审原状态 | 本轮范围 |
| --- | --- | --- |
| P2-1结构/派生wire域 | 部分修复，OPEN | 只修observed派生和残留，待原独审定点确认 |
| P2-2阶段字节容量 | CLOSED，有限SyntheticIO范围 | 不修改原字节容量算法或结论 |
| P3环境预检 | CLOSED | 不修改实现或结论 |

原触发只改正常P的C:P2：rc=-9、observed_stdout=A.MAX_INT。
单条值合法，但八项fake调用之后receipt写入
`9223372036854779667 = MAX_INT + 3860`，
自身validator因JSON integer range失败。这不是实际读了巨量数据。

现在在 `SyntheticIO.admit_phase` 原有全phase循环中：

```python
observed_totals = {"stdout": 0, "stderr": 0}
# 对每个可能执行key的规范record：
for stream in observed_totals:
    count = record[stream]["observed_bytes"]
    need(count <= fixture.MAX_INT - observed_totals[stream],
         "phase " + stream + " observed counter before dispatch")
    observed_totals[stream] += count
```

每项已由 `_raw_record` 限定为0..MAX_INT的真实int。
先比较剩余额度，再加法；中间累计值也不产生域外结果。
stdout/stderr分别约束，没有把两个独立wire字段合并成一个更严格的总量。
不截断、不饱和、不转字符串、不放宽冻结A reader。

循环仍覆盖原固定全phase集合：P10种可能操作、F47种可能操作，
包括未提供事件的MissingEvidence默认零计数、错误/异常/截断、
source end和cleanup尾部。不是只计算正常前缀或已执行子集。
F自身准入仍先于外部P证据重放，因此超限F没有任何exchange。
失败为dispatch前明确PreparationError；不会等finish丢账或补空receipt。

接受后，实际记录是该有限集合的子集；各observed计数非负，
异常处理只改变complete等状态、不改observed计数。
所以finish的原stdout/stderr各自sum不超过准入总量，均≤MAX_INT。
不需要改变既有receipt/raw schema或其收尾sum实现。
正常P/F四份输出因此逐字保持原身份。

## 其他派生整数审计

本轮逐项查看finish与raw中的加法/sum，没有无关重构：

| 数字 | 具体粗上界及依据 |
| --- | --- |
| observed stdout/stderr | 各自≤9223372036854775807，由新准入不变量保证；不生成两stream合并值 |
| retained stdout | P≤2818048B；F≤3964928B，按固定key各自stdout cap相加 |
| retained stderr | P≤655360B；F≤3080192B，10或47项×65536 |
| operations/event_index | P≤10/index≤9；F≤47/index≤46，固定key且不重复 |
| commands_attempted | P≤5；F≤14 |
| HEAD条数/request bytes | P0；F≤26，request和≤26×512=13312B |
| logical_records，包括失败后收尾 | P≤1736；F≤6250，即操作数×(1+121 samples)+4 files+512已验证manifest行；正常准入仍另受512逻辑预算 |
| elapsed/start/end ms | 粗界P≤6000000；F≤28200000，即10/47项×duration cap600000；远小于MAX_INT |
| deadline ms | P≤60000；F≤120000，原不可续期截止和90+30预留不变 |
| source file size sum | 四个file cap合计194MiB=203423744B，且原检查≤200MiB |
| manifest临时行和 | 两个≤1MiB正文，粗界≤2097152行；通过parser后行和≤512才加进logical |
| observations_bytes | 冻结A envelope上界1MiB |
| raw/receipt bytes | 原P4MiB/F8MiB、receipt64KiB及聚合预留不变 |

这些固定有界值都不能达到wire整数边界，无需改写它们的算法。
raw内逐项sample/AS/observed等仍走上一轮已通过的类型/嵌入深度/整数预检。
新检查只补上“单项合法但派生和不合法”的空隙。

## 新回归

新增9个方法，不读取或分配与巨量observed值对应的流：

| 回归 | 断言 |
| --- | --- |
| 原独审stdout触发，rc=-9/observed=MAX | 精确counter错误，adapter.calls=[]，exchange哨兵调用数0，原rc/值未改 |
| stderr MAX加source end一个真实保留字节 | 总量MAX+1，零dispatch拒绝，覆盖收尾 |
| P/F两phase、两stream跨两个事件相加越界 | 各项合法但和超限；含P5/F14，均在任何exchange前拒绝 |
| P两stream分别刚好MAX、MAX-1、1000000 | 10项假操作后有界INCOMPLETE，自身validator通过，None rc及原计数保持 |
| F同样三个合法总量 | 47项假操作后可重放INCOMPLETE，cleanup/source尾部原账保持 |
| stdout与stderr同时各为MAX | 两个独立字段均可表示并可重放，不错误合并为2×MAX |
| 调整后合法总量的原-9失败路径 | 仍是八项fake调用；原单条计数和-9保存，实际子集和<MAX，可重放 |
| 缺失事件为零与潜在cleanup预留 | 仅setup=MAX可重放；再提供P5非零尾部即零dispatch拒绝 |
| F14 cleanup为KeyboardInterrupt/rc=None，stderr阶段和MAX | 原异常/None/计数保留，source end不执行，可重放INCOMPLETE |

拒绝测试不只捕获任意异常：匹配
`phase <stream> observed counter before dispatch`，
同时断言adapter.calls为空以及全SyntheticIO.exchange哨兵未调用。
合法端点测试直接断言receipt的原数字，不靠截断或成功标记通过。

## 实际执行与历史

所有测试使用专用父wrapper：wall20s、CPU10s、AS1GiB、最多2 affinity CPU、
core0、file16MiB，并保留更紧继承；没有在shared setUpModule设限。
实际打印 `[0,1]`，CPU(10,10)、AS(1073741824,1073741824)、
core(0,0)、file(16777216,16777216)。

| 本轮作者执行 | methods/skip | 结果 | monotonic秒 | raw exit |
| --- | --- | --- | ---: | ---: |
| 9项计数回归及2项正常P/F定点 | 11/0 | PASS | 0.347478 | 0 |
| 最终完整新transport模块，仅一次 | 50/0 | PASS | 1.786787 | 0 |

本轮没有测试失败；两个运行有重叠，不能相加成61个独立方法。
完整新模块是原41加9个新方法，只有50/0作为最终模块方法数。

以下仍是原候选的独审历史，不改写、不与作者数相加：

| 1f4b960复审，候选bcef575 | methods/skip | 原结果 | 秒 | raw exit |
| --- | --- | --- | ---: | ---: |
| 完整原作者模块 | 41/0 | PASS | 1.456851 | 0 |
| 派生计数独立probe | 1/0 | ERROR，JSON integer range | 0.009857 | 1 |

旧首轮30PASS及四个probe exit1、首轮作者失败均留在原报告；
本次新回归不能回填为历史已通过。
本轮没有运行旧完整41模块或/tmp probe，触发仅依据精确报告复制到当前新测试。

最终实际完整命令：

```sh
timeout --signal=KILL 20s python3 -B -c 'import os, resource, sys, time, unittest, hashlib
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
    p=TransportTests.provenance
    values=[(len(x),hashlib.sha256(x).hexdigest()) for x in (p.receipt,p.raw,f.receipt,f.raw)]
    assert values==[(4635,"11fd5a341e452b53b5f9488ec35e506b481bf5ecd9dacb3513e9c8f9220d43aa"),(18218,"15d31f46c7a8605a6631712f6dc41662de3a0d7f211cd591e9ead9227881eee8"),(10365,"dc2261ae9dac889d288dedb451812d0652aea8bb03509ff2086aba14fe2d7e47"),(88309,"142d01f35c31947b988c92b6c2f3d0caea6a95c31d7b1c3744513150b8fecb09")]
    print("NORMAL_P_F_UNCHANGED",values,flush=True)
sys.exit(not result.wasSuccessful())'
```

定点轮相同wrapper，用显式11方法列表替换suite，不是额外完整运行。
正常P/F输出同时实际核对如下，与最初B及上一轮候选逐字相同：

| 输出 | bytes | SHA256 |
| --- | ---: | --- |
| P receipt | 4635 | `11fd5a341e452b53b5f9488ec35e506b481bf5ecd9dacb3513e9c8f9220d43aa` |
| P raw | 18218 | `15d31f46c7a8605a6631712f6dc41662de3a0d7f211cd591e9ead9227881eee8` |
| F receipt | 10365 | `dc2261ae9dac889d288dedb451812d0652aea8bb03509ff2086aba14fe2d7e47` |
| F raw | 88309 | `142d01f35c31947b988c92b6c2f3d0caea6a95c31d7b1c3744513150b8fecb09` |

## 身份、保全与下一步

| 修正文件 | bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/observe_daemon_fixture.py` | 44463 | `19f510adaf99aad66ed660f52246701651e1805b95b4da3c90899c550e2bc7a0` |
| `tests/test_carla_daemon_fixture_transport.py` | 56980 | `9652210cf5f00acaffd0e4a7582160fc8254365fa5a5b4343bb23666bf2e09cb` |

本报告自身bytes/SHA在worker_done外部给出，避免自嵌循环。

| 冻结文件 | bytes | SHA256，前后相同 |
| --- | ---: | --- |
| 本次独立复审报告 | 16409 | `095c52f999029cd886a83f3dd8788fa55edb26d7f6dd80b2ee89ffdefee5e9ea` |
| 首轮修正报告 | 14595 | `32bf0616d5da97cd68bc3915f001c064da9983b38b0f2d5d697536b37a03b347` |
| 首轮独审报告 | 9904 | `9b7d3c7f32699582eab830014fdae5f5d5174f43d65220af745aac2552f11370` |
| 原B实施报告 | 20785 | `ef4c5afa3779e369a0454420b4da7df3f85729a6cfa315a538888910dccac467` |
| A module | 22936 | `d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd` |
| A tests | 32751 | `f6af4586990b13b772e7a453cb8b3b8dce3e53a6e3ddc6f4deef94cbfa09114c` |
| A实施报告 | 17160 | `d3de5dfbce8ed962fd4b811f01b78561884e268f26e5ac0a0bd3d25b7276b6d4` |

实际Git status/show-stat/cherry-pick、指定代码/报告sed、单文件rg数值审计、
sha256sum/wc均exit0。对bcef575选择A三文件、原B实施/独审/修正报告、
metadata module/tests、private/inventory/runner/task及Makefile的diff为空，exit0。
复审原文另与1f4b960精确diff为空，exit0；计划/配置/其他tracked输入无修改。
默认whitespace、补丁反向只读检查、本地链接与最终干净状态随交付确认。
只提交B两文件及本新增报告，不改旧失败记录，不接Makefile，不push或合main。

本轮作者回归支持上述计数修正，P2独立关闭仍由原审查者下一次定点复审决定。
已关闭的结构/嵌入深度保护、P2-2/P3、UNKNOWN/ownership、
原P60s/F90+30/120s和默认PAUSED均由完整50方法覆盖，未放宽。
真实adapter及P/F依然未交付、未获准；16项整体开放验收、
生产14/41/82/38/120s不扩大，live/runtime保持PAUSED。
