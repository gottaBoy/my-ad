# L0 records codec 独立审查

不建议按L0-only合入当前候选：本轮发现两项P2、一项P3。
四输入和真实正文重算已实现，但漂移失败账不能编码，controller重复事实未绑定，
显式SOURCE漂移也没有反映到不完整状态。未观察到授权字段变true或真实I/O越权。

审查日期2026-12-05，America/New_York。
任务 `task_6fdd54f37b63` / dispatch `ctx_7583e18fa7f4`。
精确候选 `dd7fc38977b958c4a7ccb91c2034d3dcdb4f59cb`。
本轮主责四输入codec、独立正文重放、wire/权限和失败账；
另一路预算/deadline/device/no-I/O专项独审不能由本报告替代。
原计划/B协议关闭历史不改；以下是新实现候选的发现。

## 发现

### P2-1：已记录ERROR的合法HEAD漂移事实仍无法编码为失败packet

位置：`scripts/carla/daemon_local_records.py:782-786`、`:955-963`；
现有测试 `tests/test_carla_daemon_local_records.py:552-559`。

两个固定/v1.53请求各有完整合法200响应，唯一差别为before/after的directory size
分别1和2。两份正文都能独立由A parser解析；它们相互漂移是应保留的失败事实。
独立probe先commit四份真实bytes，再明确
`budget.fail("HEAD_DRIFT", event="after-00")`，已经停正常工作并保留ERROR。

encode仍会在构造候选receipt后调用reparse；reparse第786行无条件要求两份parsed相等，
在处理ERROR tail/不完整状态前抛`RecordError("head-drift")`，没有返回可重放的失败packet。
实际观察：

```text
budget.stopped = true
ERROR = {"code":"HEAD_DRIFT","event":"after-00","exception":null}
before-00.request.raw  = 155B
before-00.response.raw = 225B，directory size=1
after-00.request.raw   = 155B
after-00.response.raw  = 225B，directory size=2
encode -> reparse:786 -> RecordError: head-drift
```

四份prefix仍留在PhaseBudget对象里，本发现不声称它们被物理删除；
问题是公开codec不能把这些已经接纳、明确标为失败的事实封装成可重放INCOMPLETE。
调用者即使正确调用fail，也不能通过该schema交付完整失败账。
这与INVALID_HEAD/UNKNOWN_FORMAT被保留为不完整分类的处理不一致。

现有42方法中的漂移测试只断言encode抛异常，能证明没有冒充普通成功，
不能证明失败证据可编码。独立反例是1 ERROR的一部分，原exit1保留。

窄建议：继续从两份实际正文独立解析并重算漂移，绑定对应有界错误/不完整状态，
保留before/after各自stat、raw和计数。不要简单删除比较后允许UNVERIFIED，
也不要丢弃after、复制before或用空receipt代替原账。
补充“fail后仍可编码并独立重放漂移失败”的回归，由原作者修正。

### P2-2：CONTROLLER尾部可与同包P5原始PID及退出值矛盾而通过reparse

位置：`daemon_local_records.py:417-427`、`:810-838`。

尾部只做字段/类型检查；第817行起的事实交叉绑定只处理INFLIGHT，
其他kind直接continue。固定阶段的末尾controller为P5/F14，
但CONTROLLER的pid/returncode没有与包内已经提供的对应原始正文和事件绑定。

独立probe先构造五槽完整、已知parser域的P记录，P1/P5 stdout均为`b"42\n"`，
P5 returncode=0。添加合法CONTROLLER尾部
`pid=42,state=UNCHANGED,returncode=0,exception=None`并正常encode。
随后只改receipt中该尾部的pid为43、returncode为1；
两字段编码长度未变，raw_refs、所有raw_blobs、parsed和预算原样保留。
候选reparse接受，返回：

```text
P5.stdout.raw                  "42\n"
P5.returncode                  0
P5.parsed                      PARSED_UNVERIFIED / value=42
CONTROLLER                     pid=43, returncode=1, state=UNCHANGED
status                         UNVERIFIED
```

这里没有要求codec从stdout物理认证kernel退出：
主体P5的原退出值已经是同包显式事实，发现是两个重复描述内部矛盾仍被接受。
相同问题不能靠“所有数据尚未认证来源”解释成已经完成原账一致性检查。
若CONTROLLER不表示本阶段末尾controller，应明确不同语义和事件归属，
不能继续以当前无归属的UNCHANGED尾部混入固定P5/F14账。

窄建议：为CONTROLLER规定明确事件归属，绑定对应已执行槽的原returncode、
exception及可解析PID；无可用正文/未执行时只能按明确UNKNOWN规则保留描述，
不能声称与主体一致。需要描述其他未提供原文的对象时，必须区分该描述域，
不能允许它覆盖或矛盾于已提供的末尾controller事实。
补充仅改重复pid/退出字段而不改raw的拒绝回归。

### P3：SOURCE=DRIFT仍可返回非INCOMPLETE状态

位置：`daemon_local_records.py:417-427`、`:839-849`、`:950-957`。

在完整已知P五槽记录上，独立probe添加：

```text
SOURCE = {"pid":42,"state":"DRIFT","exception":null,"sha256":"f"*64}
```

不调用额外fail时，encode和reparse均接受并返回`status="UNVERIFIED"`。
source中的DRIFT事实本身确实被保留，四个授权字段也仍false；
本发现不是声称认证来源或生产执行被打开。
缺口是已经明确记录的失败状态没有使完整性标签变成INCOMPLETE_UNVERIFIED，
而codec只将budget.stopped或ERROR kind纳入该判定。

窄建议：将明确DRIFT等失败事实纳入独立派生的不完整规则，
或强制它们带有与事实绑定的ERROR并在reparse验证，不能仅依赖调用者记得额外fail。
若刻意将顶层status仅定义为“raw parser域完整”，需先修改/审查该语义，
避免现有INCOMPLETE命名掩盖已记录的失败；当前任务要求的失败账宜直接保留不完整状态。

## 已证实的正向行为

四输入实参均来自显式内存bytes，未给codec任何reader callback：

- `_preflight:510-542`先查精确profile、receipt≤64KiB、tuple/dict≤128、
  固定name/role/phase/cap、重复ref、缺多正文、实际每份len及聚合成本，
  再允许JSON解析和hash。独立哨兵覆盖重复/缺/多、bytes子类，
  证实这些坏输入未到达_load/_sha或自定义__len__。
- `_load:129-138`限制JSON bytes，拒绝重复键、非整数/非有限数和超长整数token，
  再检查depth/nodes/string/container/wire界限；最终receipt须canonical。
- `reparse:758-759`从raw_blobs重算实际len/SHA；
  command、HEAD和manifest的parsed都从这些bytes重新计算，不直接信任parsed字段。
  同ref把42换43拒绝；连同正文/账一起改成另一自洽记录只得到UNVERIFIED，
  四个live/capture/build/production字段仍严格false。
- None/负退出/exception、partial和NOT_EXECUTED在正文与INFLIGHT存在时有明确绑定；
  UNKNOWN_FORMAT、INVALID_HEAD、INVALID_MANIFEST不被当成普通解析成功。
  本报告中的CONTROLLER缺口正是该交叉绑定未覆盖全部重复事实。
- 已支持的P域是PID、精确Server五字段版本、info投影及两包文本；
  F6/F12规范image与F7完整ID是源码明确的窄parser域。
  其他F CLI继续UNKNOWN_FORMAT，没有把合成NotFound或测试文本称为真实Docker支持。
- HEAD使用固定A request/parser，输出中没有补transport_complete=true。
  固定42覆盖26个HEAD、错误Content-Length无body、body/redirect/重复header、
  loop/ENOTDIR和manifest坏路径等；manifest不跟随路径。

这些是有限data-only域的证据，不证明源文件inode/ownership、未提供binary正文、
真实CLI/transport或宿主事件。主责之外的预算、deadline、device全面性仍由另一独审评估。

## 实际测试与失败保留

没有merge/cherry-pick作者代码。入场干净，reviewer HEAD为
`c16448dc628f1bfdff5932500db3270ac2856585`。
最小不可变Git export为`/tmp/carla-daemon-l0-review-MExVAL`，
仅本module/tests及冻结A/B两个直接依赖。
两个固定目录scripts/carla、tests在专用wrapper中加入sys.path，没有改候选导入。
Git archive只导出源码，不是生成/解包A fixture archive。
测试里的packet/helper是内存record三元组，不调用A的archive生成器或load。

每轮专用父wrapper在导入测试/候选前取cap与所有有限继承soft/hard的最小值：
wall20s、CPU10s、AS1GiB、最多2 affinity CPU、core0、file16MiB。
两轮实际打印`[0,1]`、CPU(10,10)、AS(1073741824,1073741824)、
core(0,0)、file(16777216,16777216)。
没有shared setUpModule资源写；wrapper的clock/limits操作是授权工具层，
不属于被测L0应用层I/O。

| 本次独立运行 | methods/skip | 实际结果 | unittest打印秒 / suite测量秒 | wrapper测量秒 | raw exit |
| --- | --- | --- | --- | ---: | ---: |
| 最终固定L0模块，仅一次 | 42/0 | PASS，0failure/0error | 0.087 / 0.086608 | 0.159433 | 0 |
| 新独立codec反例，首次运行 | 6/0 | 3 PASS、2 FAIL、1 ERROR | 0.014 / 0.014600 | 0.051774 | 1 |

wrapper测量从基础stdlib导入完成后开始，包含限额设置及候选/测试加载；
suite测量围绕TextTestRunner.run。不是把作者0.087/0.161的结果算作本轮证据。
两个运行不合并为“48通过”；三个非通过方法是缺陷复现，不是修正验证。
未修probe后回填为通过，也没有重跑42或旧B50/A21。
作者报告原有10、7定点及最终42一次通过的历史未改，也不虚构作者首轮失败。

完整42实际观察到固定full-F形状receipt=43500B；只是内存示例，不是实际P/F。
原始独立失败关键栈：

```text
encode:962 -> reparse:786 -> RecordError: head-drift
controller probe -> FAIL: codec accepted contradictory duplicate controller facts
source probe -> FAIL: 'UNVERIFIED' != 'INCOMPLETE_UNVERIFIED'
```

实际命令：

```sh
timeout --signal=KILL 20s python3 -I -B -S /tmp/carla-daemon-l0-full-review.py
timeout --signal=KILL 20s python3 -I -B -S /tmp/carla-daemon-l0-codec-probes.py
```

wrapper/probe均用apply_patch新建；没有照抄作者heredoc或修改任何旧probe：

| /tmp文件 | Bytes | SHA256 |
| --- | ---: | --- |
| carla-daemon-l0-full-review.py | 1601 | `8e720ac7f59c0692b20ddf62dce93bc36043d94eb7b5a7dd8b0506e93e57f5e1` |
| carla-daemon-l0-codec-probes.py | 9277 | `165cfce1b576359e083b139c9d064ddca93ac646ab4f358966c9fed6c7f80dd1` |

Python源码/stdlib loader读取与应用层I/O明确区分。
固定42包含加载新源码时允许loader读取的哨兵和正常/失败应用路径I/O哨兵；
这个例外没有用于让codec打开正文文件。所有反例仍只传真实内存bytes。

## 身份、读取账与保全

| 精确对象 | Bytes | SHA256 |
| --- | ---: | --- |
| L0 module | 42751 | `e6d65b79e2285703d28287d6fdff491719008a21a6ce828f38730583ba1882a6` |
| L0 tests | 36736 | `2ebd4e36260fce73878138f2239766196651254400569a0af804ae503c713064` |
| 作者实现报告 | 21344 | `1cc1cf0b8d41b849e03d1315349e6ff909f45d3422747785d4e9a825fa5e2425` |
| 冻结A module | 22936 | `d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd` |
| 冻结B module | 44463 | `19f510adaf99aad66ed660f52246701651e1805b95b4da3c90899c550e2bc7a0` |

新repo正文按整文件计费，含只显示片段和明确loader的重复，保守账如下：

| 读取范围 | 计费Bytes |
| --- | ---: |
| L0 module 7个文本管道，7×42751 | 299257 |
| L0 tests 2个文本管道，2×36736 | 73472 |
| 作者报告2段及SHA，3×21344 | 64032 |
| 精确4文件Git export正文 | 146886 |
| 导出4文件SHA正文 | 146886 |
| 42 wrapper加载4文件及另一次L0源码加载 | 189637 |
| 独立probe加载L0/A/B | 110150 |
| 合计 | **1030320** |

另给Git内部检查保守预留256KiB，总界1292464B < 2097152B。
新probe/wrapper及本报告自检另列512KiB保守账，不藏入旧输入读取账。
原源、宿主source/bin/proc/package、SDK/NuGet/third_party、旧attempt/ORIGINAL读取0B；
旧读取历史不重置。
指定任务边界先stat为7263B普通文件，再读一次；未跟随额外helper或扫描目录。

候选父到候选只有三个新增文件；2e9fef8到候选另外只新增同字节最终计划复审。
排除这四条精确路径，其余tracked diff为空，exit0；
最终计划复审与c16448dc精确diff也为空。
候选A/B及B tests blob分别与655d8ea3相同：
`76d35ba60b9161177879d95822a28c26ba0cb47b`、
`a294d0257f3720886b1c029f5ea9cd0dced4b225`、
`40e29ef5899681bba11262631ddb49f931ce08f6`。
计划、A/B、原报告、生产helpers/API/config、Makefile、使用输入及封存证据未改。

默认`git show --format= --check dd7fc38977b958c4a7ccb91c2034d3dcdb4f59cb` exit0。
Git status/show-stat/cat-file/export/diff、指定文本/大小/SHA均exit0；
本轮唯一非零命令是上述独立codec反例exit1，按原样保留。
本工作区只新增本独审报告；最终commit/bytes/SHA由worker_done外部给出，不push。

问题交原作者修正并定点复审，不自行修改候选。
L1-L3、真实来源/CLI/held-fd/packet消费/发布/磁盘及一次P/F仍未实施或未授权；
不能以42项通过关闭整体16项或把data-only结果提升成live proof。
T7.5及整体16项OPEN，runtime/CARLA/GPU继续PAUSED，
生产14/41/82/38/120s保持不变。
