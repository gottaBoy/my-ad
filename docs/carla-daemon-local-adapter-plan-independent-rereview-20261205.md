# Daemon local adapter 计划窄复审

**原P2内存正文契约：CLOSED；原P3双device共同限额：CLOSED。未发现新的具体P1/P2/P3。**
关闭仅针对计划契约，不表示L0已实现，也不授予L1-L3或P/F执行权限。

审查日期2026-12-05，America/New_York。
任务 `task_51d02804458e` / dispatch `ctx_c4f520149dbd`。
精确修订 `2e9fef8aedec3f0a9a05ee139d0969f56ff4e830`，
文件 `docs/carla-daemon-local-adapter-plan-20261205.md`，
45671B / SHA256 `356f546c0baee1e4aa12fa0414ab64066a83b098ac06150c83cb31c6b357f67d`。
相对初版 `fbeea3744db56dbc4e980e0336e843bde9745344` 为+178/-15。
原发现报告 `19a9bc94a99d192f4220893a0d7a143e8adf9f90` 原文保留；
没有把初版缺口改写成历史上已通过。

## P2关闭依据

修订第95-108行明确L0只冻结纯内存签名，不冻结或执行L1-L3 I/O接口；
四个输入现在完整列为：

```python
RecordCodec.reparse(
    receipt: bytes,
    raw_refs: tuple[tuple[str, str, int, str], ...],
    raw_blobs: dict[str, bytes],
    expected_profile: LocalProfile,
) -> ParsedPacket
```

第111-167行已经补足原发现中缺失的正文来源和有界次序：

- profile是源码固定P_V1/F_V1精确enum实例，不是字符串、mapping或授权pin。
- receipt先查精确bytes和64KiB上限；refs为精确外层tuple、至多128项，
  每项精确四元素tuple，leaf先查精确内建类型，bool不能冒充整数。
- basename为至多64字符的固定ASCII名，kind与名字逐项对应，SHA为64位小写hex；
  重复ref、角色混配、跨phase或扩展index均拒绝。
- raw_blobs必须是精确dict[str,bytes]，拒绝子类、自定义reader对象及缺/多正文；
  每份实际len受对应stream cap限制，HEAD合计仍受512KiB约束。
- 第143-152行要求在decode/hash/正文复制、拼接或按声称长度分配前，
  检查实际类型、每份len、键集合和聚合计费；
  checked-add真实正文、receipt及有界ref编码预留不得超P4MiB/F8MiB，
  原leaf/HEAD/metadata/reserve额度仍逐项扣账。
- 第153-161行才解析有界receipt并重算实际len/SHA、ref编码和派生计数，
  对齐已执行/partial/NOT_EXECUTED、原exit/exception及observed/retained/probe/EOF。
  JSON重复键、非有限数、float/bool伪整数、结构界限、状态或授权变造必须拒绝。
  已尝试且需保留的空流显式传b""，未执行槽不伪造正文或exit0。

因此原“同一ref却看不到X/Y正文”的静态反例不再成立：
实际正文现在通过raw_blobs显式进入纯函数；同receipt/ref由X换Y，
必须在len/SHA/内容重放绑定处拒绝。
若连同receipt/ref一同换成另一份自洽数据，也只得到另一份UNVERIFIED结果，
不会由内部自洽认证物理来源。

第140-157、212-215行禁止Path/fd/callable/plugin、环境/文件或fallback；
缺正文在函数内有界拒绝。第163-165行将inode/dev/uid/ownership及未保留binary
stream-hash限定为描述，不声称重新hash未提供的binary。
第169-182行把取得held-fd snapshot及实际身份绑定归L1/L3，
以仅L3的`LocalCaptureValidator.reparse_owned`替代隐含文件读取接口。
原`LiveRecordValidator.reparse(receipt, raw_refs, expected_profile)`已不再作为有效接口保留。

第534、541-545行还明确未来X/Y、缺/多/变造正文和全I/O哨兵验收，
禁止以mock返回正文代替显式bytes输入。
这已经关闭原计划的数据依赖缺口；本轮没有实现或运行codec来宣称测试通过。

## P3关闭依据

第455-482行现在给出唯一共同算法：

1. 两个固定根先各保留身份，按精确非bool、非负且≤MAX_INT的st_dev分组；
   同device只用固定根顺序的首个held dirfd取得一份可用值，扣账一次，
   两根身份仍分别复验，不同device最多两个。
2. available固定为`f_bavail*f_frsize`，单位byte。
   前者为非负真实int，后者为正真实int，二者≤MAX_INT，
   先检查`f_bavail <= MAX_INT // f_frsize`再乘；不换f_bfree、不clamp负数。
3. 每device的入场baseline和当前available各自≥256GiB；
   baseline只建立一次，不能重设恢复额度。
   每项`loss=max(0, baseline-current)`，再checked-add所有正loss，
   与唯一P8MiB/F64MiB比较。另一盘增空闲不能给其他盘负扣账。
4. 当前device集合必须与入场一致，样本齐全且未过期；
   非整数、不可表示、权限未知、漂移、缺样本或reserve不足都停正常工作并INCOMPLETE。
5. 最后最多两device样本仍占原byte/entry与P8/F16收尾提案；
   L0仅验证传入内存样本算术，真实fstatvfs仍属L1且未经本轮授权。

第487-494行六个静态向量均与规则一致。本轮只对固定整数求值，
baseline取257GiB，因此以下当前值也都满足256GiB reserve：

| 静态向量 | 正loss共同和 | growth结果 |
| --- | ---: | --- |
| P两个不同device各损失5MiB | 10485760B > 8388608B | 拒绝 |
| F两个不同device各损失40MiB | 83886080B > 67108864B | 拒绝 |
| P同device两个根，按代表样本计5MiB | 5242880B | 满足 |
| P一盘增空闲5MiB，另一盘损失9MiB | 9437184B > 8388608B | 拒绝 |
| P两个不同device各损失4MiB | 8388608B | 满足边界 |
| F两个不同device各损失32MiB | 67108864B | 满足边界 |

这里的同device向量只对去重后的代表损失求值，
没有执行采样或一个候选分组实现。真实device布局、权限及采样兼容性仍未知。
原两盘各获一份额度的实施歧义已经消除，P3可在计划层面关闭。

## L0派发判断与保留门槛

现在可以支持root下一步**明确且仅派发纯内存L0**：
新`daemon_local_records.py`、对应固定测试及实现报告，
范围为codec、checked counters、deadline整数值、预算reservation和显式正文重放。
本复审自身不实施、不派发、不运行该代码。
L0没有private-temp普通文件、held fd、真实时钟/环境/limits、短child或socket权限；
L1、L2、L3仍须各自具体派发和独审。

第227-253行保持192KiB从原4/8MiB内部扣除，正常工作不能借用；
receipt/failure/metadata各64KiB及P8/F16收尾entry明确仍是提案。
L0必须交付精确schema、最坏byte/entry表及reserve/commit/取消/失败状态转移，
覆盖in-flight原结果、controller/source末尾、最后两device样本、publication失败。
不能把本次关闭说成这些提案已证明充分：
若表示不下，只能更早停于有界INCOMPLETE或收紧正常输入，不提高原预算。
检测一字节、raw prefix、实际observed、未读unknown和A envelope重复计费保持区分。

新域及来源仍明确UNREVIEWED/UNVERIFIED；第188-215行不把自称LIVE或hash当授权，
四个live/capture/build/production字段严格false。
B exact SyntheticIO、A reader及旧schema继续冻结，没有把fake重放提升为来源认证。
第566-571行继续要求pin None先于环境/limits/时钟/文件/child/socket拒绝，
默认/import无I/O、通用execute无条件PAUSED，P不自动F、F不自动production。

其余原deadline/argv/UNKNOWN门槛未被本次修订改变：
P5/F14/26HEAD、P60s及45+15收紧、F90+30/115s后最后5s、
client终止/reap不等于daemon取消、UNKNOWN不清理F10-F13。
HOME类变量、唯一config/host、AS入场限制与CPU测试1GiB分离仍在。
真实来源/CLI格式、held-fd执行、packet实际消费、发布/磁盘兼容性依旧UNKNOWN，
不是本轮关闭项；不增加系统来源渠道或真实探测来补证。

## 身份、静态命令与读取账

入场干净，reviewer HEAD为
`19a9bc94a99d192f4220893a0d7a143e8adf9f90`。
只cherry-pick单文件修订，本地为
`16d8517251044d19344922d9b8445feecfeec146`；
没有merge作者/root其他历史。

本轮静态命令及原退出：

| 命令范围 | 结果/exit |
| --- | --- |
| git status/rev-parse、候选stat/cat-file大小 | 入场干净、计划45671B，0 |
| git show --format= --check 2e9fef8a | 默认whitespace通过，0 |
| git diff fbeea374 2e9fef8a -- 指定计划、numstat | +178/-15，0 |
| git cherry-pick 2e9fef8a | 仅计划修订成功，0 |
| 计划SHA、指定nl/sed/rg、原独审文本/SHA | 成功，0 |
| 六条固定本地链接git cat-file -e | 全部存在，0；不跟随读取正文 |
| 固定Python整数算术 | 上表向量与预算相符，0 |
| 原独审与19a9bc94精确diff、排除计划/原独审新增后的其余tracked diff | 均为空，0 |

静态算术使用`python3 -I -B -S -c`，参数只有内建整数、固定列表及json打印，
没有读候选文件、导入候选模块或访问系统：

```text
baseline = 257 * 2**30；reserve = 256 * 2**30
各向量共同loss = sum(max(0, x) for x in 固定损失列表)
P/F正常字节 = 4/8 MiB - 192 KiB = 3997696 / 8192000
固定ref名字数 = P(5*2+2)=12；F(14*2+26*2+2)=82，均≤128
MAX_INT // 4096 = 2251799813685247
```

这些是静态字面量求值，不是候选算法测试或磁盘观察。
**本轮未运行tests/checkers，方法数、skip及测试耗时不适用。**
没有将作者或旧B50方法记录计作本轮执行，也没有构造packet、运行短child或socket。

新repo正文按每个显式管道读取整文件计费，包含只输出部分行的重复：

| 只读对象 | 单份Bytes | 次数 | 计费Bytes |
| --- | ---: | ---: | ---: |
| 修订计划：diff输入、2段nl/sed、SHA、2次固定rg | 45671 | 6 | 274026 |
| 原fbeea37计划：同一diff的旧输入 | 33856 | 1 | 33856 |
| 原独审：指定sed及SHA | 13368 | 2 | 26736 |
| 显式repo正文合计 | | | **334618** |

另给Git内部diff/cherry-pick及本新增报告的重复检查保守预留512KiB，
总上界858906B < 2097152B；不冒称物理I/O精确测量，不重置任何旧读取历史。
任务边界 `/tmp/carla-daemon-local-adapter-plan-fix-20261205.txt`
先stat为3556B普通文件，再读一次，单列不藏入repo正文账。
没有读取A/B接口或其他依赖正文，因为本次指定diff已足以判断两处契约修改。
原源、宿主source/bin/proc/package、旧attempt、ORIGINAL、SDK/NuGet/third_party读取0B。

原独审仍为13368B /
`89a6147bec45e9a9f9d1c09925d5f815fd7a9ef082bcbb09794110ec17f8ab09`，
与19a9bc94及作者修订树的精确diff为空。
初版fbeea37及其P2/P3历史由Git保留；作者修订未自宣独立关闭。
候选父到候选只有计划修改；原fbeea37到修订除计划及同字节原独审新增外无其他tracked变更。
本地19a9bc94到cherry-pick后也只有计划修改。
因此A/B代码、生产helpers/API/config、Makefile、使用输入和所有旧报告保持原字节。
本独审仅再新增本报告，不改候选或旧报告，不push。
最终report commit/bytes/SHA在worker_done外部给出。

生产14/41/82/38/120s不扩大，T7.5和整体16项仍OPEN，
runtime/CARLA/GPU继续PAUSED。
本轮没有真实Popen/socket/Docker/systemctl/dpkg/fstatvfs/source采集、
native/.NET/UE/link/CARLA/driver/GPU、安装下载或系统修改；
外层Git、固定文本读命令及Python仅为静态审查工具。
