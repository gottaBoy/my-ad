# Daemon local adapter 计划独立审查

审查日期2026-12-05，America/New_York。
任务 `task_5eb9f00bb27f` / dispatch `ctx_3e6420aaf70d`。
精确候选 `fbeea3744db56dbc4e980e0336e843bde9745344`，
唯一新增计划 `docs/carla-daemon-local-adapter-plan-20261205.md`，
33856B / SHA256 `12105ab1ba68da991bda418f6d5c296487ef42aec19ebe80e27a0f9d95d9e7d5`。
本轮只静态审查，未运行测试/checker、导入候选/helper或执行P/F。

## 发现

### P2：L0要求独立重放raw，却没有可在纯内存中取得正文的输入契约

位置：计划第70、77-81、85-97、108-128、406行。

计划要求L0只内存/mock、不做I/O，同时在L0冻结共享签名，验收包括raw重放。
但唯一列出的重放接口是
`LiveRecordValidator.reparse(receipt, raw_refs, expected_profile)`；
第113-114行明确正文存普通raw文件，ref只绑定basename、inode、size和SHA，
第126行也把ref定义成owned输出的basename。签名及其说明没有独立的有界内存正文输入，
也未说明此接口只归L3、L0另有纯内存validator。

这会产生实际实施分歧：

- 只给上述三个参数、严格不读文件，validator只能校验调用者自称的ref字段，
  不能重新解析未提供的CLI/HTTP/source正文或复算真实bytes/SHA。
- 依据basename打开文件补正文，会把L1文件读取权限夹带进L0，
  与第77-81行及本轮授权边界冲突。

静态反例不需要任何文件实验：两份外部正文X/Y不同，但调用者传入同一receipt和
声称属于X的ref；没有正文输入的纯函数两次参数完全相同，无法判断实际给了X还是Y。
hash/ref自洽不能解决正文未进入函数的问题。这里不是要求L0认证宿主inode，
而是要求其纯重放接口确实能拿到被重放的有界字节。

影响：下一任务按第85行直接冻结当前签名，会使L0实现者在越界I/O和不完整重放之间
自行选择；已有“只内存”总则不能代替具体数据依赖。
这是尚未实施计划的接口缺口，不是声称现有B代码已经进行了文件读取。

窄修订建议：

1. 给L0显式data-only输入，例如固定basename到真实bytes的精确内存mapping，
   单份和聚合长度先检查，键集合、bytes精确类型及缺失/多余对象全部校验；
   不用任意reader callable、Path、fd或plugin补洞。
2. 让L0只从该mapping复算ref的bytes/SHA、raw解析、计数/原exit和receipt绑定；
   inode/ownership字段只能作为待验证描述，结果不认证真实来源。
3. 把“从held fd取得并绑定普通文件内容”的逻辑留在L1/L3，
   或将当前LiveRecordValidator明确归L3，另列L0纯内存签名。
4. 明确缺正文只返回有界拒绝，绝不尝试filesystem fallback；
   L0用全I/O哨兵验证零文件/时钟/环境/limits/child/socket操作。

无需为此新增任何路径读取或真实动作。

### P3：两device的free-loss缺少共同阶段扣账规则

位置：计划第133-138、363-369行。

计划保留每阶段P8MiB/F64MiB growth，并要求同st_dev去重、
两个device时分别保存baseline和样本；但没有明确两device的free-loss如何共同
与这一个阶段限额比较。逐device各检查一次同样的8/64MiB，是当前文字允许的
一种直接实现，却会扩大阶段上限。

纯算术反例：

- P的两个不同device各损失5MiB，各自小于8MiB，但合计10MiB；
- F各损失40MiB，各自小于64MiB，但合计80MiB。

本轮没有观察实际磁盘变化；上述是未定义合并策略可导致的错误实现，
不是已发生预算越界。其级别较低，因为L1尚未派发且仍有独审门槛，
但应在计划中固定，避免把“两个baseline”实现成“两份阶段额度”。

窄修订建议：明确每device分别满足256GiB reserve，同device只计一次；
对不同device给出一个共同阶段free-loss算法，例如
`sum(max(0, baseline_available_i - current_available_i))`与唯一P/F限额比较，
或给出同等保守的明确规则。定义可用字节单位及checked-add，
一个device未知/漂移即停止，不能由另一device空闲增加抵消；
最终两device样本仍占原byte/entry预算。
这可以先以固定内存样本定义/审查，不能借此开始fstatvfs或系统探测。

未发现其他具体P1/P2/P3。上述两项均交原作者修计划，本审查不改候选。

## 能否只派发L0

分阶段方向可行，但**本版不宜原文直接派发“冻结全部共享签名”的L0**。
先补上P2中的显式内存正文契约，再把P3的共同限额作为后续接口约束，
即可只派发 `daemon_local_records.py`、其固定测试和新实现报告：
纯codec、checked counters、不可续期deadline值、reservation状态及有界内存重放。
这个判断不是代码实施授权；由root在修订后决定具体任务。

L0验收还须将计划第140-161行的机制落实成可算账的契约：

- 192KiB来自原4/8MiB内部；正常工作不可借用receipt/failure/metadata三个64KiB预留。
- 每read前预留raw、编码、ref/事件metadata及检测字节成本；
  reserve/commit/未读取消、EOF/partial和失败收尾的状态转移有明确上下界。
- cap内prefix、cap外检测一字节、实际已读observed、未读总量unknown分别表示和收费，
  A envelope重复保留也收费；不能用删除检测字节后的prefix证明完整传输。
- P8/F16收尾entry和64KiB failure尾部目前是提议值；
  L0交付须给精确schema及最坏字节/记录表，覆盖in-flight结果、
  controller/source末尾、最后两device样本和publication失败。
  第161行已明确该表须在L0独审冻结，本审查未将提议值当作已证明充分。
- 当正常预算不足，允许在原限额内有界INCOMPLETE，不能要求完整矩阵必成；
  不能靠finish捕获后补空账，也不能把内存预估搬作真实流先验保证。

L1的private-temp普通文件/hardlink和错误注入、L2的固定短child及mock socket、
L3的新schema协调和全I/O哨兵都必须另派发、另独审。
本轮与L0均不许可这些实际I/O；socketpair/私有server也未自动包含。
本报告不因需要补证据而自行运行任何实验。

## 其余静态核对

### 已保持的边界

计划明确保持B exact SyntheticIO和独立新记录域，不把真实transport塞进B。
SYNTHETIC_TEST/LIVE_CAPTURED_UNREVIEWED及hash只是标签/描述，
不是来源或执行权限；未来L0精确schema仍应拒绝授权伪造，
不能把自称LIVE解释为已获许可，四个授权字段也不能由输入变成true。

第381、432-437行要求无pin先于环境、limits、时钟、文件、child和socket拒绝，
默认/import无I/O，通用execute无条件PAUSED；P不自动F，F不自动production。
独立P/F源码pin初始None，不能由JSON/env/CLI替换。
这仍是待实现规范，不是本轮实际入口哨兵测试通过。

单monotonic起点、P45+15的更紧分配、F90+30及最后5s保持原绝对截止。
command cap包含TERM/KILL/reap，清理5s槽不能再借2s；
client退出/REAPED不等于daemon取消或完成。
selector公平、非阻塞和disk tick仍受调度/内核行为影响，
计划第188-189行已明确UNKNOWN而非硬实时保证，不要求实现不可能的强恢复。

固定P5/F14、19顶层commands、两轮26HEAD和顺序/argv与冻结B一致。
HEAD错误Content-Length不用于补body，未知格式/timeout/截断不得变为目录成功；
loop/ENOTDIR仍为有限UNCLASSIFIED，不升级成全tree安全。

HOME/home/CODEX_HOME值及存在性保持，唯一--config/固定--host，
不混入DOCKER_CONFIG或未知覆盖。live AS保留入场soft/hard，
与纯CPU1GiB runner分开，不从tight parent找executor提限。
per-process CPU/affinity/core/file未被解释为daemon或累计child成本。

四源固定、proc terminal-link特例、stream hash及retained复验都未扩大路径或额度；
未知权限和实际来源映射仍INCOMPLETE。
CLI held-fd执行是未来Linux/Python兼容性门槛，不是已有实证；
固定packet held fd及前后path观察也不能单凭描述声称CLI已消费同一对象。
L1/L2/L3须明确这些实际绑定所依赖的可信sealed输入稳定期与失败规则，
不能将尚待实现/验证的关联写成来源PASS。
本审查不另要求对特权恶意daemon、全SBOM或任意宿主修改者的防御。

普通O_EXCL/hardlink no-replace发布、文件/目录fsync和close错误尚须L1实现及独审；
部分发布、原error和有界内存摘要保持UNKNOWN，不能用新协议名代替真实兼容证明。
UNKNOWN create不清理F10-F13，owned full-ID及ordinary cleanup门槛保持。
CLI NotFound/null/[]/load/rm、短commit及package/build到upstream关联仍未知，
不能用常量或额外live探测兜底。

### 锚点和算术

只文本核对inventory，未import。
`inventory_private_ubt_metadata.py:23-31`确实在模块加载时执行runner并取private helper，
因此计划禁止直接import完整inventory有实际依据；
其EvidenceIO、RawVerificationReader、7-slot控制及发布代码只能作设计参考。
没有跟随runner/private依赖。

root `run_cpu_checks.py:28-38`确实设置AS1GiB及其他限制，
第40-45行装载固定suite；这支持把该入口限制在未来CPU测试，
不能据此称live Go CLI适配已验证。本轮未执行/导入该runner。
root50fake/1.802s、首次-I失败及改-E -B -S后PLAN_ONLY的结果，
只按协调者给定历史分层保留，不计作本轮执行。

只用整数的静态算术输出：

```text
P正常可用字节 = 4194304 - 196608 = 3997696
F正常可用字节 = 8388608 - 196608 = 8192000
5 + 14 = 19 commands
26 * (512 + 16384) = 439296 < 524288
(128 + 64 + 1 + 1) MiB = 203423744 < 200 MiB
两device 5 MiB各自未超8 MiB，合计10485760 > 8388608
两device 40 MiB各自未超64 MiB，合计83886080 > 67108864
```

这些不是测试、真实流、磁盘或daemon观察。

## 精确读取账与命令

入场干净，HEAD `475ddcb4d84078e63da776da20fd2c39656e7f7b`。
按要求只cherry-pick单文件候选，reviewer本地为
`a9af8369cdb29fdf3c8f84c1d0f0a1b6e31a4802`；
未合作者/root其他历史。候选默认
`git show --format= --check fbeea3744db56dbc4e980e0336e843bde9745344` exit0。
五个明确本地链接用候选Git对象逐项`git cat-file -e`核对，全部存在、exit0，
没有扫描目录或自动跟随链接读取正文。

新repo正文按每个显式管道读取整文件保守计费，即使仅输出选定行：

| 对象与读取 | 单份Bytes | 次数 | 计费Bytes |
| --- | ---: | ---: | ---: |
| 候选计划，3段nl/sed、SHA、链接rg | 33856 | 5 | 169280 |
| 冻结B module，2段Git show/nl/sed | 44463 | 2 | 88926 |
| 冻结A module，指定envelope段落 | 22936 | 1 | 22936 |
| 5ff7ba8d旧fixture计划，固定关键词rg | 42493 | 1 | 42493 |
| 候选Git inventory，3段文本及SHA | 40264 | 4 | 161056 |
| root固定CPU runner，文本及SHA | 1794 | 2 | 3588 |
| 合计 | | | **488279** |

另对Git内部diff/cherry-pick检查及本新增报告重复读取保守预留512KiB，
总上界1012567B < 2097152B；不冒称物理系统I/O精确计量，也不重置旧读取历史。
指定/tmp任务边界先stat为4763B普通文件，再读一次，单列不藏入repo来源账。
原源、宿主source/bin/proc/package、旧attempt、SDK/NuGet/third_party读取均0B。

inventory在reviewer分支不在该路径：一次固定本地stat及三个sed产生ENOENT，
没有读到正文；同组最后只读CPU runner成功，因此组命令最终exit0。
保留这些失败诊断，不将其记成成功读取。
随后从允许的精确 `fbeea374:scripts/carla/inventory_private_ubt_metadata.py`
取文本成功；没有扩展到其他helper路径。

| 精确只读helper | Bytes | 本轮核对SHA256 |
| --- | ---: | --- |
| 候选Git inventory | 40264 | `691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d` |
| `/home/my/workspace/autodrive/my-ad/scripts/carla/run_cpu_checks.py` | 1794 | `5bb5ecd41fd11d9bbfe3b038aa5b32999452fc1dfd235282d355808fc6ecba2e` |

其他实际工具仅Git status/rev-parse/show/stat/diff/cherry-pick/cat-file、
指定文本stat/nl/sed/rg/SHA及固定Python整数算术，静态检查exit0。
没有运行tests/checkers，没有candidate import、AST执行、packet构造或任何child/socket实验。
外层固定Git/读命令/Python仅为静态审查工具，不是P/F执行。

候选Git中B module、B tests、A module的blob分别与655d8ea3对象相同：
`a294d0257f3720886b1c029f5ea9cd0dced4b225`、
`40e29ef5899681bba11262631ddb49f931ce08f6`、
`76d35ba60b9161177879d95822a28c26ba0cb47b`。
旧fixture计划blob与5ff7ba8d同为
`8e64878fcc0e37ef311231d82c562515f7fb18bb`。
本地475ddcb到cherry-pick后仅新增计划；作者候选父到候选也仅该新计划。
本独审只再新增本报告，不改候选、A/B、生产metadata/helpers/config/API/使用输入、
旧报告、Makefile或已封存证据，不push。
最终review commit及本报告bytes/SHA由worker_done外部给出。

T7.5和整体16项仍OPEN，runtime/CARLA/GPU保持PAUSED。
14/41/82/38/120s及P/F原限额不扩大；
任何静态结论均不授予live/capture/build/production或来源认证权限。
