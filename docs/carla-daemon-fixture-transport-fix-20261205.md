# B 准备代码：wire、聚合预算与环境预检修正

实际日期2026-12-06，Asia/Tokyo；文件名沿任务指定20261205。
任务 `task_f2439259ccad` / dispatch `ctx_d532b1307fbd`。
工作区 `/home/my/orca/workspaces/my-ad/carla-ue-worker-wiring`，
入场干净，候选基线 `3b47a24bc3b787e454ecd0f5770629e07fef4b6d`。
仅cherry-pick独审 `53f6c5da629358eecaf65a31ee98cefb65f997ba`
的唯一新增报告，本地为 `395b9e7`；没有合整个root历史。

随后只改 [B module](../scripts/carla/observe_daemon_fixture.py)、
[B tests](../tests/test_carla_daemon_fixture_transport.py)，新增本报告。
[原实施报告](carla-daemon-fixture-transport-implementation-20261205.md)、
[原独审报告](carla-daemon-fixture-transport-independent-review-20261205.md)及A/计划/
旧metadata生产helpers/config/Makefile/所有使用输入原字节保持不变。
我是修正作者，不承担本次代码的独审；下面为作者实现与回归证据，待原独审者复核。

没有运行真实transport、系统来源、P/F或production capture。
没有Popen/socket/Docker/systemctl/dpkg/proc/bin/package/SDK/NuGet/旧attempt访问，
没有native/UE/.NET/link/CARLA/driver/GPU、安装下载或系统修改。
只有指定repo文件、已审报告和一个明确/tmp负例文本的只读，及纯fake/内存测试。
默认PLAN_ONLY、execute无条件PAUSED、live pin None没有改变。
T7.5及live/runtime仍OPEN/PAUSED。

## P2-1：先闭合 Python 输入与 wire 域

此前samples内浮点或超范围整数能在fake dispatch后进入raw；
entry_as的大整数也能进入raw，而冻结A reader不能读取这些值。
现在对来自Python的结构入口先做 `_wire_structure`：

- 只允许None/bool、冻结范围内的真实int、str、dict、list/tuple；
  float/nonfinite、任意object、不合法key在任何dispatch前明确拒绝。
- 与冻结reader保持depth≤20、dict/list≤128、key≤128字符、整数范围
  `[-A.MAX_INT, A.MAX_INT]`；另限制单结构4096节点、合计65536字符，
  防止Python alias/cycle或宽结构在序列化前展开。
- 深度按完整raw嵌入位置计算：samples从depth4开始，request/policy从depth3开始。
  不是仅检查局部子树20层后，再把它放进更深的envelope。
- 构造SyntheticIO时预检每个Result.samples和可选Event.request；
  exception也要求None或精确枚举str，不能用自定义相等对象混过类型检查。
  生成请求在invoke前再检查，policy在phase准入前检查。
- `as_entry`只接受None或0..A.MAX_INT的真实int，并保留原pair/顺序约束。
  `2**63`明确拒绝，不放宽A reader、不转成字符串、不截断，也不设置真实rlimit。
  F先完成本身的输入与容量准入，才重放外部P证据。

所有stream正文仍是不透明bytes，按原cap保存base64前缀；
正文内坏JSON由原parser拒绝，不会把未解析正文当成raw结构float。
能够表示但语义错误的结构仍可产生INCOMPLETE原账。
例如at_ms=False保留原rc=-9，随后monitor拒绝，Evidence可独立重放；
这不是把bool转成合法时间或把错误改成成功。

新增回归：

| 输入 | 修正后的结果 |
| --- | --- |
| 原C:P2 rc=-9，sample at_ms=0.0/NaN | SyntheticIO构造期PreparationError，exchange调用数0，原Result未改 |
| sample device>A.MAX_INT、负整数越界 | 同样零dispatch拒绝 |
| entry_as=(2**63,2**63) | P/F入口零dispatch拒绝，不截断 |
| entry_as=(A.MAX_INT,A.MAX_INT) | 有界正常P及自身validator通过，证明没有误拒范围端点 |
| request内float/bool key、深/宽结构、exception object | 零dispatch拒绝 |
| 完整raw深度20的语义坏sample | rc=-9的INCOMPLETE可重放 |
| 完整raw深度21 | 零dispatch拒绝 |
| wire合法但at_ms=False | 保留原rc=-9与False，INCOMPLETE可重放 |

A JSON reader与packet没有改一字节。

## P2-2：阶段总预算在零 dispatch 准入

选用任务允许的有限SyntheticIO脚本预拒绝方案，不新增真实streaming adapter。
`SyntheticIO.admit_phase`在第一项exchange之前：

1. 要求fresh脚本及本phase固定key集合，不允许已使用实例重入或跨phase事件。
2. 覆盖全部可能固定槽、reader和HEAD，而非仅已有脚本条目。
   没提供的事件按MissingEvidence失败行计入，给缺证错误尾部也预留空间。
3. 对原cap下的stdout/stderr规范record计算实际base64/JSON长度，
   加上完整row metadata、固定request/argv、policy与AS。
   PID用最大10位、full-ID用64位占位；HEAD完整request的长度/SHA字段宽度固定。
   三个时间戳按A.MAX_INT宽度估计，覆盖虚拟时钟最多100×600000ms的实际宽度，
   也覆盖异常边界complete从true变false多出的1B。
4. 加raw wrapper/comma及完整64KiB receipt预留，
   要求总上界≤原P4MiB/F8MiB；没有提高任何阶段/单流预算。
5. P的可变Info投影另限规范JSON≤32KiB，剩余32KiB留给固定宽度source/package/
   slot/error/counter等receipt字段，防止UTF-8输入转ASCII转义后撑爆小receipt。
   这是准入容量检查，也在dispatch前拒绝，不在收尾补空账。

reader请求构造抽成同一个固定helper，准入上界和实际流程使用同一字段/路径表，
避免另造一个会漂移的通用argv/path接口。
这个准入是保守的：即使某个早期错误本来只会消耗小前缀，只要整份给定脚本的
潜在输出不能留足空间，也会在零dispatch拒绝。不会先运行后丢失整份原账。
原finish预算检查仍作为防御保留，没有catch后制造空/成功receipt。
真实adapter未来仍需自己的streaming/发布预算实现，不能把内存预估当作其交付。

精确复现原聚合构造：

- 两manifest各1MiB，保留正确目标MD5条目，追加不跟随的合法长路径行；
  更新source size/SHA/MD5，直接 `parse_sources` 仍通过。
- setup/source_begin/source_end/info各补合法JSON空白到64KiB，
  version到256KiB；10个operation的stderr各64KiB。
- 新测试先确认每个单流在cap内，再调用真正P入口；
  结果为 `phase capacity before dispatch`，adapter.calls精确为空。

另测F8MiB聚合准入，整个SyntheticIO.exchange装哨兵：
容量拒绝前没有F调用，也没有P证据重放的exchange调用。
该F用例证明保守容量准入，不宣称其填充正文是能跑完的实际daemon成功输出。
另测≤64KiB的UTF-8 Info在规范JSON转义后大于32KiB，准入先拒绝。
缺失事件失败尾部则仍返回有界、可重放的INCOMPLETE，后续未执行slot保持None。

## P3：环境先限额，再序列化

`_environment_size`先验证精确dict/str类型、输入条目≤128，
再检查单key/value长度≤65536、共享字符数≤65536。
NUL检查分别扫描key/value，不再构造k+v。
在已限制的字符范围内计算JSON字节成本：引号/反斜线/短控制转义2B，
普通ASCII1B、其他BMP/控制字符6B、非BMP12B，另计quotes/colon/comma/braces。
超过64KiB立即PreparationError，尚未进入serializer。
只有通过这些预检才运行精确canonical并核对字节数。

固定覆盖清除/固定值加入后再次做相同检查；输出mapping允许输入128项加5个固定项，
不会为了简化误拒原本合理的128-key输入。
HOME/home/CODEX_HOME值及存在性原样保留，过大显式输入只拒绝，不改写/清空。
不读os.environ，不输出任何秘密值或在错误文本中附原值。

serializer禁止哨兵覆盖：

| 显式输入 | 在serializer前拒绝 |
| --- | --- |
| HOME为65537个ASCII字符 | 是 |
| 单key为65537字符 | 是 |
| 128键累计字符/字节超限 | 是 |
| 32768个引号 | 是，2B转义成本 |
| 11000个需六字节转义的控制字符 | 是 |
| 6000个非BMP字符 | 是，12B转义成本 |

合理有界正例同时保留：40000 ASCII、5000非BMP、引号/反斜线/换行/tab、
中文以及128个输入键；不破坏原mapping，三个HOME类变量值/存在性保持。

## 实际验证与历史

本次没有重跑旧3b47a24完整30方法或旧/tmp runner。
原独审结果仍按[其原报告](carla-daemon-fixture-transport-independent-review-20261205.md)
保留，不能改成“历史已通过”，也不与作者方法数相加：

| 历史独审，候选3b47a24 | methods/skip | 原结果 | 秒 | exit |
| --- | --- | --- | ---: | ---: |
| 独审运行原作者完整模块 | 30/0 | PASS | 0.955879 | 0 |
| samples/AS/env三项负例 | 3/0 | 2 ERROR、1 FAIL | 0.015393 | 1 |
| 聚合预算负例 | 1/0 | ERROR | 0.085484 | 1 |

四项负例都是缺陷复现。原作者首轮/后续结果仍在原实施报告，未改写。
本修正新回归不能倒算成当时这些probe已经成功。

本次每轮专用外层wrapper，wall20s、CPU10s、AS1GiB、最多2 affinity CPU、
core0、file16MiB；保留更紧继承，不在setUpModule永久改共享解释器。
实际打印affinity `[0,1]`及上述soft/hard：

| 本次执行 | methods/skip | 结果 | monotonic秒 | exit |
| --- | --- | --- | ---: | ---: |
| 首轮新边界及正常P/F定点 | 12/0 | PASS | 0.196043 | 0 |
| 修正嵌入深度后的定点 | 5/0 | PASS | 0.057734 | 0 |
| 最终完整新transport模块，仅一次 | 41/0 | PASS | 1.467207 | 0 |

这些运行有重叠，不能相加为58个独立方法；最终模块为41方法/0skip。
本次新测试没有失败退出；另有一次报告路径size查询误用20261206后缀，exit128，
根据提交stat的真实20261205文件名修正后size/read/cherry-pick均exit0，
不把该失败查询算作成功读取。

最终完整命令如下；定点轮使用同一wrapper，只把suite改为显式方法名列表：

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
    hashes=[hashlib.sha256(x).hexdigest() for x in (p.receipt,p.raw,f.receipt,f.raw)]
    assert hashes==["11fd5a341e452b53b5f9488ec35e506b481bf5ecd9dacb3513e9c8f9220d43aa","15d31f46c7a8605a6631712f6dc41662de3a0d7f211cd591e9ead9227881eee8","dc2261ae9dac889d288dedb451812d0652aea8bb03509ff2086aba14fe2d7e47","142d01f35c31947b988c92b6c2f3d0caea6a95c31d7b1c3744513150b8fecb09"]
    print("NORMAL_P_F_RECEIPT_RAW_BYTES_UNCHANGED",hashes,flush=True)
sys.exit(not result.wasSuccessful())'
```

四个正常receipt/raw SHA与原交付逐字相同，说明准入修正没有重写正常协议输出。
原30方法继续覆盖UNKNOWN/no-effect无proof/ordinary cleanup/原deadline/None与信号/
KeyboardInterrupt/权限伪造/default PAUSED等，本次完整41方法包含它们及11个新方法。
A原21方法没重跑，历史归档hash没改。

## 读取范围与身份

独审聚合负例只读：
`/tmp/carla-daemon-b-aggregate-negative.py`。
先lstat确认普通文件3769B、mode0100664、device66306/inode268821，
再O_RDONLY|O_NOFOLLOW打开，核对fstat与lstat身份及前后size/mtime/ctime，
读取上限65537B，验证UTF-8无NUL。实际3769B /
`7afd44bec017de31aee4976a81767ce5a0adbb284baa725beea33000ce5894bf`。
没有执行它，没有跟随其旧export import路径，也没读其他/tmp probe或系统来源。
精确构造已复制为本次新测试并绑定当前修正module。

本次其余实际命令：git status/show-stat/cat-file-size/cherry-pick、指定新旧源码/报告
sed范围、sha256sum/wc、精确Git diff；除上述错后缀查询外均exit0。
没有目录扩大、旧大suite、真实transport或native操作。

| 修正文件 | bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/observe_daemon_fixture.py` | 44110 | `d9ea1942f413c86459fe40cc007a17b4ecd62b2fd25f2244a85c2c2331b26876` |
| `tests/test_carla_daemon_fixture_transport.py` | 48420 | `8cff65b8784ba42a074f086b2d260b0896d9dc362fd68ff047d8e81a369c4670` |

本报告最终bytes/SHA在worker_done外部给出，不自嵌hash循环。

| 冻结文件 | bytes | SHA256，前后相同 |
| --- | ---: | --- |
| 原B实施报告 | 20785 | `ef4c5afa3779e369a0454420b4da7df3f85729a6cfa315a538888910dccac467` |
| 原B独审报告 | 9904 | `9b7d3c7f32699582eab830014fdae5f5d5174f43d65220af745aac2552f11370` |
| A module | 22936 | `d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd` |
| A tests | 32751 | `f6af4586990b13b772e7a453cb8b3b8dce3e53a6e3ddc6f4deef94cbfa09114c` |
| A实施报告 | 17160 | `d3de5dfbce8ed962fd4b811f01b78561884e268f26e5ac0a0bd3d25b7276b6d4` |

相对3b47a24对A三文件、原B实施报告、旧metadata module/tests、
private/inventory/runner/task、Makefile的精确Git diff为空，exit0。
旧计划/计划复审/config/其余tracked输入也无变更；
基线到当前name-status只有允许的独审新报告与B两文件修改，提交再新增本修复报告。
独审原文另与53f6c5d精确diff核对，交付whitespace/本地链接结果随worker_done。

## 后续

三项发现已作上述窄修正并通过作者回归，仍待原独审者定点复核，
不由作者宣称独立关闭、不自行合root或接Makefile。
真实adapter依然未交付，nofollow/streaming/held-fd/发布/watchdog/磁盘和本机来源、
CLI/Go/proc权限/实际语义等仍未经实现或实证。
本次容量准入仅适用于有限SYNTHETIC脚本，不能冒充真实捕获的streaming预算。
所有live/capture/build/production权限仍false，UNKNOWN/owned cleanup/
原P60s与F90+30/120s规则不放宽。
生产14/41/82/38/120s、ORIGINAL/build003/E5/catalog/使用输入不动，
不运行P/F或capture，不打开pin。
