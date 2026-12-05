# Daemon fixture 计划修订独立复审

审查日期：2026-12-05，America/New_York；文件名沿指定20261206。
任务 `task_ee5d3e582f6f` / dispatch `ctx_29002ef2eeae`。

## 结论

原独审 `73f90b2171295367022c057f501c053a86eaec8a` 的两项P2与一项P3，
在精确计划修订 `5ff7ba8d2d681324faf06a1f2289678c8de3ddc6` 上均为
**CLOSED（计划文本层面）**；未发现新的具体矛盾。
这使修订可作为后续B实现的评审输入，不是B代码、P/F或production执行批准。

| 原发现 | 本次结论 | 修订锚点 |
| --- | --- | --- |
| P2-HOME | CLOSED | 第235-254行；逐槽B测试要求第512行附近 |
| P2-AS/CLI作用域 | CLOSED | 第398-438行及第448-454行 |
| P3-create UNKNOWN清理资格 | CLOSED | 第326-364行、F7-F13表和第460-472行 |

真实CLI适配、proc权限、拒绝无效果类别的具体证据及B实现均未验证；
不把这些尚需证据的运行门槛写成已经通过。

## 环境修订

全文有效规则现在保留HOME/home/CODEX_HOME的值及存在/不存在状态，
不重定义、重定向或清空。唯一Docker配置来源是
`--config <owned-empty-config-dir>`，同时固定`--host=unix:///var/run/docker.sock`；
不混用DOCKER_CONFIG，明确清除其继承值及context/TLS/host/custom-header等覆盖。
P2/P3和F2-F13全部Docker槽（包括失败清理）共用该规则。

私有目录限定在本阶段owned输出leaf的cli-config/内，
0700、空、不得symlink或foreign复用；不另发context/config探测命令。
只构造本次client环境，不改调用者环境，不读取用户配置或打印敏感值。
新B要求逐槽断言HOME/home/CODEX_HOME不变，涵盖实现时的作用域边界。
原“HOME与DOCKER_CONFIG都指向临时目录”的赋值要求已从有效正文删除。

## 资源修订

第404行表格与第423-438行现在一致：
P/F collector及CLI executor/client保留各自入场RLIMIT_AS soft/hard，
不新加统一hard1GiB，也不提高、解除更紧继承或通过外部executor绕过。
从已降hard父进程给child恢复上限、GOMEMLIMIT替代或新增reader角色均未被授权。
入场限制不适配只能保留实际失败/INCOMPLETE。

1GiB仅继续用于已独立授权的纯A CPU测试；本复审没有运行A。
CLI是否能在实际入场限制下适配仍未知，修订没有声称它已失败或通过。
RLIMIT_CPU已改为每个collector/client/control进程的上限，
不再可被解释为全部子进程累计CPU或daemon配额。
affinity/core/file的作用域、保留更紧继承、原绝对wall和独立流/磁盘计数也明确。
既有daemon及never-started容器的资源范围保持分离。

这关闭了计划给CLI施加未经验证新AS约束的问题；
未来B必须以假资源/子进程接口验证入场soft/hard和更紧值不会被提高，
不能把文档规则当成实际CLI运行证据。

## create 与清理状态

第334-337行四态的定义完整，且第341-347行给出了转移边界：

- NOT_ATTEMPTED必须证明F7未发出且无请求在途；发出前立即转UNKNOWN，
  之后不能退回NOT_ATTEMPTED。
- REJECTED_NO_EFFECT必须有原F7在原deadline内完整终结，
  以及未来B独审证明的封闭无效果类别；普通非零、4xx/5xx、无ID都不够。
  本计划没有预认任何具体拒绝为无效果。
- OWNED_FULL_ID要求原F7完整成功及本次full-ID/run/image绑定；
  F8/F10仍需认证对象/never-started，不能仅凭ID删对象。
- timeout、连接断、截断、无完整ID、不匹配或未证明无效果的拒绝保持UNKNOWN，
  不靠迟到推测、补查、name搜索、重发或第二次create消除。

image_owned又必须先有F4明确此前不存在、F5完整成功和F6精确匹配；
仅已知I或不确定load不是所有权。
第349-364行共同必要门槛明确为：
image_owned，且create未尝试/有已审无效果证明，
或OWNED_FULL_ID后F10认证且F11 ordinary full-ID rm已完整确认。
F13还要求F12匹配，不能只使用该布尔必要门槛作为完整执行授权。

UNKNOWN明确跳过F10-F13并保留image及run/name/I/任何候选ID，
不image inspect/rm试探引用。OWNED但rm未确认同样不能进入F12/F13。
第460-472行失败章节与命令表一致：unknown load也不能建立owned或进入F7、
F12/F13，不再保留旧版“F12检查未知load结果”的分支。
F12自身不能成为未知效果探针，F13退出未知仍INCOMPLETE。
旧“从未成功create”的模糊资格已删除。

## 槽位、deadline 与来源门槛

静态检查确认P1-P5、F1-F14及13固定path顺序没有变化；
两轮26 HEAD，顶层命令上限5+14=19。跳过只记未执行，不填dummy命令，
不追加控制调用、重试或轮询。普通rm、不force/prune、不对container stop/kill均保留。
client超时仍不证明daemon取消，未知/部分输出/原始exit及cleanup未知必须保留。

P60秒、F120秒、F正常90秒/收尾30秒原absolute deadline未续期。
清理5×5+报告/FD至少5=30秒；实际不足就INCOMPLETE。
实现仍须逐动作夹紧原截止、计入client收尾/reap/最终发布，不能因为单操作上限之和
较大就续时间或保证收齐矩阵。未完成F14/PID或来源核对否决语义接受。

算术仍为HEAD raw上限439296<524288 B、四来源194≤200MiB、
两阶段180秒、400+32=432MiB内容上界、输出12MiB和增长72MiB。
这些不包括CLI内部不可见I/O或daemon全局成本，没有升级为硬配额证明。
生产14/41/82/38及原120秒完全独立、未扩大。

第229-233行明确proc readlink/open尚未知；
EACCES/EPERM/不能关联均P INCOMPLETE，不提权/exec或扩proc范围。
systemd替代只是另审proposal，不自动启用或增P槽。
有限可信本地daemon模型不变，既不靠header/HTTP200认证来源，也不新增
全SBOM、可复现daemon或抗特权daemon要求。

## 身份、命令与静态结果

精确计划：
`docs/carla-daemon-semantics-fixture-plan-20261205.md`，
42493 B / `05a35798b3948451a84ce571fb4c6225dfa1f5873391f4b2d446f0d7eb9f0e61`。
起始reviewer HEAD为 `342fce8971edae8494f775f04c5e3109d4ed1d4c`，干净；
全程只读Git对象，不merge/cherry-pick修订。

原独审12320 B /
`06708f87fd9d4735eba6b4b1d79b2671ae911c207440b07a03c07865453b5d13`
与候选中的原文diff为空。
bb450e3的A三文件到本修订diff也为空；没有重跑21方法、重建archive或重算归档hash。
342fce8的A独审结论是既有独立记录，不冒充本次新验证。

实际命令包括status、cat-file size、精确show/diff/hash/nl、默认
`git show --format= --check 5ff7ba8d`（exit0），以及：

```sh
git show 5ff7ba8d:docs/carla-daemon-semantics-fixture-plan-20261205.md | \
  timeout --signal=KILL 20s env PYTHONDONTWRITEBYTECODE=1 \
  python3 -I -B -S /tmp/carla-daemon-plan-rereview-static.py
```

该脚本只读stdin文档并做regex/整数/必要门槛真值表，不import A/B/transport。
实际exit0，输出P5/F14/19顶层/13路径/26 HEAD、4态16行必要门槛真值表，
UNKNOWN在所有image_owned/rm_confirmed组合下均无image清理资格，
raw上限439296，static_checks=PASS。
这不是实现测试、unittest、假transport或live通过记录。

正文读取保守计费：diff按旧30958+新42493 B计，
新计划另外按完整show/hash/check/静态stdin/nl五次计，
加原独审SHA复读12320 B，显式总计298236 B。
为Git内部stat/相同blob比较、自建静态脚本与本报告读取消耗另预留512KiB，
本轮repo正文上界822524 B，小于2MiB。
全文show输出有一次工具截断；完整changed diff及随后明确锚点/静态输入校验
补足检查，没有把截断输出当成完整人工阅读。

没有Popen/socket/Docker/systemctl/dpkg/proc/binary/SDK/third_party/UE/GPU动作，
没有系统来源读取或真实操作验证猜测，没有archive/image生成。
只新增本复审文档，原计划及全部旧报告保持。

## 后续仍需审查

B尚须实现并通过假transport独审：逐槽环境与config目录、资源继承、
四态转移、封闭无效果证据、迟到效果、原始raw/退出/来源/发布绑定、
ordinary rm未知与原deadline所有失败路径。
没有具体无效果证明的类别一律UNKNOWN，不以“后续会证明”先开删除权限。

root据此再决定B；P来源动作、P结果及固定tuple、F单次live及结果仍分别未授权。
真实CLI适配/proc权限/daemon来源与live语义不因三项计划CLOSED而关闭。
T7.5/全局目标保持OPEN，GPU/CARLA保持PAUSED；
production/capture及14/41/82/38/120秒边界不变。
