# CARLA 剩余待办

完整16项的实现内容、依赖、agent分工和端到端矩阵见
[完整实现与验收清单](carla-full-completion-todo-20261205.md)；
本页继续保留原21项验收计数及逐次证据历史。

最新：A最终metadata实现/复审以 `6c3c2ed` / `9734c3e` 合入；
C最终W/provider实现/复审以 `98a2e31` / `bd0abd4` 合入；
B PARTIAL Ready与各调用图已保存，两续报告独审以 `4c74484` 合入；
Bypass/Device报告独审以 `6d3c118` 合入，无具体发现；
公共context收束独审以 `4fc814a` 合入，未修改生产API；
作者已核对固定七源ORIGINAL身份并交付native CPU组合 `a29fe15`，
最终7方法/0skip/3.382609804秒通过；独审报告以`3ccc6b0`保存；
父限额门槛修正`c831125`已交付，作者9项纯mock通过，
原审查者复审`529d3ec`确认P3 CLOSED；
native/修正/复审以`7e70edc`/`ae7f863`/`678ef8d`合入，主目录mock入口9项/
0skip/0.092秒通过，未重跑native。
独审正式7方法也通过；这是SOURCE_NATIVE_PARTIAL，不执行UE目标或GPU，也未确认UAF。
D准备实现 `a723703`、最终独审 `828409e` 已合入，五个具体触发复审闭环；
测试隔离 `31db8af` 与固定入口组合独审 `98f33ce` 已闭环，
主目录最终29项/3.617秒通过；没有执行完整test-local或真实CARLA。
首次metadata采集exit1：未审Docker29.2.1/API1.53语义阻断；
离线实现/独审 `b61e53b` / `a0ac91e` 已合入，主目录16项/4.572秒通过；
只解析不授权，生产兼容未修改；夹具计划 `4e059c9` 独审 `ctx_9fe1911979e2`，
纯离线A实现/独审 `27ae62e` / `06f7961` 已合入，主目录21方法/0.295秒通过；
计划三发现修订/复审 `24fba3e` / `5283d34` 已合入，文本层关闭；
固定observer/state-machine初始实现、两轮修正、最终独审已分别以
`13dd120`/`fe4cf4d`/`8f75a4b`/`6db33bf`合入，三发现独立关闭；
主目录固定fake入口50方法/0skip/1.802秒通过，计划入口exit0/PLAN_ONLY，
四个执行权限false。只验证有限合成协议，真实adapter仍有实现缺口，
真实P/F未执行或获准。下阶段待审计划以`c062000`保存，
独审`4e76d21`发现计划P2正文输入契约与P3双device共同限额，
修订已以`ce33b73`保存，最终复审以`f3b0be1`保存，两发现在计划层面独立关闭；
纯内存L0候选`dd7fc38`已交付，作者最终42方法/0skip/exit0，
unittest0.087秒、wrapper0.161秒分别记录；codec/预算独审报告已以
`3f063b5`/`7ad6b38`保存，发现4项P2/1项P3；
v2修正`c951cd9`已交付，作者最终56方法/0skip/suite0.330909秒/raw0，
codec/预算复审`ctx_00038c22ec9c`/`ctx_4d4dff12b7df`进行中，
五项尚未独立关闭，候选未合入；旧42通过及各失败历史分别保留。
L1-L3仍未实施，不运行真实来源/daemon。
原30/41/50及各缺陷exit1历史分别保留。
这些是任务状态，不是通过证据；21项仍关闭5项、开放16项。
B已提出实际callee和getter阶段缺口，获准定点读取及新overlay的Ready检查。
C已在host共享库复现backend marker分离和六guard绕过，唯一provider/W窄修正获准实施；
该发现尚未修正验收，不能从483项单进程/组件组合推断跨DSO正确。

更新日期：2026-12-05。本次 E5 执行 Agent 为 `ctx_999b3dc6b05b`，
复用 `carla-ue-compile-plan` 工作区。真实新副本准备已通过：
`2026-12-05T18:09:47+08:00` 退出 0，耗时 4895 秒，
actual run 为 `baseline-20261205T084812Z-d4702f2c765e4af3bfa6652e1752a46e`。
准备 receipt/overlay 及文件大小已由协调者独立核对，完整 hash/source 校验由准备器完成。
同一次固定 runner 的真实编译已失败：UBT/task/container 退出均为 6，
具体 clang 错误为 VulkanDebug.cpp 的未知类型 `FTCHARToANSI`。
最终宿主报告已交付并以 `a837596` 合入：CLI exit 1，
ORIGINAL/seal 保全通过，owned container 已停止并移除。
InitGPU 合入前，主线资源与转换修正集成完整兼容 471 项通过、无 skip，112.501 秒。
InitGPU 复审合入后，最新完整兼容一次483项通过、无skip、130.378秒。
本次C/meta完整兼容一次492项通过、无skip、197.021秒；
B后来加入的6项在新cohort下单独通过、无skip、9.055秒，不伪称一次498组合。
T7 执行/证明代码和复审已合入，准备至链接的八模块组合
409 项通过、无 skip，96.748 秒；两个结果各自记录，不相加。
新metadata/design纳入后，构建链实际460项通过、无skip、130.733秒。
T9独立新入口实际28项通过、无skip、3.622秒；不是与旧套件合成的一次运行。
测试隔离修正后最终T9独立入口29项/3.617秒，metadata独立入口16项/4.572秒，
均无skip；各次独立记账，不将旧28、29、16或旧大套件相加。
新纯A独立入口21方法/0skip/0.295秒，仅验证离线packet和合成重放，同样不相加。
本清单随实际结果更新，不用任务启动回执代替通过证据。
当前metadata各项P2/P3对最终 `8876d30` 均有复审闭环，已审代码合入。
首次实际固定采集已按提交的执行前记录执行一次，exit1/INCOMPLETE、复制0文件；
fresh容器从未启动且已移除，详见[实际结果](carla-metadata-capture-result-20261205.md)。
完整T7.5/source/SDK/package/privateDLL/link仍开放，GPU继续PAUSED。
入口代码已合入，真实可用性仍未通过；下方保留各候选交付时的历史复审记录。
用户已要求全部实现；具体文件归属、固定链接接口和运行前提见
[剩余实现契约](carla-remaining-implementation-contract-20261205.md)。

## 已完成的起点

- [x] G/W/V/H 的 CPU 组件、真实类型适配及 UE 接线提案已合入。
- [x] E1/E2/E3 准备、隔离构建与编译取证代码完成，独审发现均修复并复审关闭。
- [x] 主目录五组组合测试 316 项通过，无 skip。
- [x] 固定源码与 catalog 身份匹配，真实输入计划 `PLAN_ONLY` 无错误。

`PLAN_ONLY` 表示已经知道需要选哪些输入、预计占多少空间，
还不表示这些文件已经复制和完整校验。
本次选中 539931 项，预计 allocation 226425032704 B，约 226.4 GB。
执行时仍重新核对来源和剩余空间。

## 本轮继续执行

| 编号 | 待办 | 状态 | 完成证据 |
| --- | --- | --- | --- |
| T1 | 从固定 ORIGINAL 准备全新副本，保留原始与处理后两份清单 | 已通过，4895 秒 / exit 0 | schema 2 / `ISOLATED_BASELINE_PREPARED`，来源、独立 inode、完整哈希及 overlay 通过；不宣称 atomic snapshot |
| T2 | 核验固定隔离容器及真实镜像 builtin 头来源 | 本次通过；254 文件的 task/host identity 相同，宿主最终复核无错误 | 固定镜像和容器配置匹配；有界 tar 提取、host 副本 seal、task 实际镜像树复核通过 |
| T3 | 执行 CarlaUnreal / LinuxArm64 / Development 的 CPU `-NoLink` 构建 | 本次 BUILD_FAILED：UBT/task/container 均 exit 6，未 OOM | 原始 UBT/container 退出码、日志、动作与资源监测记录；不能只凭日志标签判成功 |
| T4 | 对六个实际 TU 及其 PCH producer 取得编译、宏和 include 证据 | 本次没有 E3 成功证明，六 TU 标签不作通过依据 | 真实 rsp/工具/输入/输出身份、producer 重放、五宏一致和 canonical/Vulkan 头来源齐全，host 独立复核通过 |
| T5 | 根据真实诊断做必要修正并复审 | 首 include 与转换修正 `1b0f429` 已合入，独审 `1c46440`；CPU 完整兼容471项通过，最终新输入验证未完成 | 明确错误、窄修正、对应回归及独审；变更执行字节后重新冻结，不沿用已构建副本冒充新输入 |
| T6 | 归档结果和学习说明，提交并推送 | 本次失败执行报告 `a837596` 已合入，随本次集成记录推送 | 可定位的新 baseline/attempt、命令/退出、资源与原始输入保全结论、通过范围和剩余限制 |

- [x] T1 完整新副本准备通过。
- [x] T2 本次真实镜像 builtin 来源校验通过。
- [ ] T3 真实 UBT NoLink 构建通过。
- [ ] T4 六 TU/PCH 证据及 host 复核通过。
- [ ] T5 本轮实际阻塞已修复、复审及验证通过；无实际阻塞时标记不适用。
- [x] T6 本次失败执行报告已合入并推送；不代表构建通过。

以上及后续共 21 个验收项，关闭 T1/T2/T6/T7.1/T7.3 五项，仍有 16 项开放。
这个计数包含实验归档，不能换算为 CARLA 能力完成百分比。

T3/T4 的最高验收状态为 `COMPILE_ONLY_PASS_PARTIAL`：
表示本次固定处理输入通过了所声明的编译证据门槛。
`-NoLink` 不执行最终 CarlaUnreal 目标链接，不代表已经得到可运行的 CARLA。
如果任何一步失败或超限，保留日志、原始退出和部分证据，标记未完成；
不把失败改记成功，不自动扩预算或反复重建同一副本。

固定约束继续为构建 2 CPU/jobs、32 GiB memory/memory-swap、4h 总时限，
256 GiB 磁盘预留及 64 GiB 增长监测阈值；其他取证/日志限额见执行前记录。
不会因执行任务继续而修改 ORIGINAL、旧 build003、系统配置或运行生成的目标。

## CPU 编译之后

以下能力尚未完成，也不包含在本轮 NoLink 通过结论内：

| 编号 | 后续待办 | 当前边界 |
| --- | --- | --- |
| T7 | 实现固定最终链接 profile、证据和回归，核对 `std::thread`、pthread、libc++/ABI 实际解析 | 最终实现 `881e7cf`、复审 `145a9fb` 已合入，原发现逐项关闭，409 项组合通过；真实闭包/工具/链接待完成 |
| T8 | 分项实现真实运行前提，先修复无异常线程启动失败 | 资源及InitGPU首批代码已合入，复审 `e2d0b3d` 关闭原P2；最新主线完整兼容483项通过，整项仍未完成 |
| T9 | 实现 GPU A/B/A、CARLA RPC/tick、传感器和退出验收入口 | 入口代码可准备；真实 GPU/生成目标执行仍为 `PAUSED` |

- [x] T7.1 固定 link 枚举及 schema 3：treatment/execution 映射、旧最终产物排除和 attempt 拒绝的代码/独审/组合回归通过。
- [ ] T7.2 实际 final-link response/工具/输入输出/未解析符号与 map/cref 证据，严格 host 复核；36 个 E3、1 个链接重放及 1 个 bootstrap 顶层调用共享 16 GiB。
- [x] T7.3 旧 profile、新 profile 实际 helper 加载与失败/伪造输出负测通过；属于协议测试，不是实际 UE 链接。
- [ ] T7.4 最终源码 cohort 冻结、新独立输入、实际链接通过及独审结论。
- [ ] T7.5 私有 UBT 工具源补丁、离线构建与来源封存：严格解析未定义符号、直接 clang++ 链接、不执行自定义 poststeps。
- [ ] T8.1 真实线程启动 API 失败策略，无异常构建和 join/关闭回归；代码/CPU 测试/独审通过，仍待最终 cohort 编译链接。
- [ ] T8.2 producer/调度入口与外部对象首次读取覆盖。
- [ ] T8.3 getter/返回引用及调用方清理尾部寿命。
- [ ] T8.4 部分初始化、设备替换与销毁失败路径。
- [ ] T8.5 实际 callback/log/allocator sink 与等待图。
- [ ] T8.6 错误 VkResult/handle 保留与清理策略。
- [ ] T8.7 单一队列/Context/Permit 及实际 join-before-retire 组合。
- [ ] T8.8 canonical/提案/编译链接输入同版本核对、组合回归与独审。
- [ ] T9.1 默认关闭的固定验收入口与 CPU 编排/拒绝条件测试。
- [ ] T9.2 GPU/CARLA 真实验收，保持暂停，未执行。

每项只有对应实现和明确证据都交付后才能勾选。只形成方案、报告一次失败，
或通过相邻组件的测试，都不能替代这项完成。

T7 的当前实际约束：固定 UBT 会忽略共享库未解析符号，并生成 shell 链接/
post-build 动作。它不能仅凭去掉 NoLink 就通过严格链接验收；
T7.5 已作为明确代码任务追加，旧工具 cohort 在此前保持未完成。
T8.1 已有实际 canonical 代码和作者 CPU 测试；其余 producer、引用尾部、
部分初始化、callback 等具体源码缺口仍按契约分项推进，不自动勾选。

T8 的新部分初始化/Shutdown containment 也只关闭其已测试路径；
完整 InitGPU rollback、裸 getter/resource 最后引用等没有因此完成。
T7 私有工具的根目录/child DLL 路径、38 个派生/工具调用及三个 image stream 的
共享预算已经明确，真实离线 package 闭包尚待封存。
单份 assets 的 114 package/3764 listed files 只是初步集合，
传递到八个 shared project 的 union 仍在核对，不当作实际包已可用。
T8 下一实际代码任务针对 compute 资源最后引用与 cache drain/Device 销毁顺序，
首批审查没有替这些路径作通过结论。
resource lease/wake 与 RHI Release 的接口方向已批准进入隔离实现，
并明确延迟删除队列推进、先取 epoch 再等待、扩展寿命门槛与 raw map 非拥有关系；
接口决定没有关闭 T8.2/T8.3/T8.6 的代码或真实验证项。

资源作者已以 `f89e6b3` 交付九文件实际实现：同一 G 的 lease/wake、H parent
传递、pipeline/shader/module 析构尾部保护、owning cache refs 的锁外释放及
真实 flush progress 接线，现以 `d6797bc` 合入。协调者核对四份最终文件 identity、
干净状态及 W/V/owner/AH 五份依赖对 `58f20c3` 不变。
最终 source 四方法通过是明确标注的固定缓存重放，不冒充新 ORIGINAL 取证；
此前最终十六方法组合曾有一项 checker ERROR，已单独修正并复验 source。
独审 `ctx_ca937e20b80b` 已返回，报告 `f3874a1` 以 `5345dba` 合入：
最终直接入口 11 方法通过、15.019 秒，另三个 G/H 兼容方法通过、4.275 秒，
均无 skip/无 reader 替换，未发现具体正确性问题。
主线随后把两个新模块纳入完整兼容入口，466 方法通过、无 skip，111.293 秒。
完整 InitGPU/bootstrap/replacement、真实 callback/log/allocator 等 sink、
extended-lifetime 调度及未知 producer/getter/graphics 仍未完成。

T7 新的传递声明报告 `4adbf27` 在作者分支，824466 B，
列出 11 projects、123 package/version、4094 路径和 1139 角色；
状态仍为 `DECLARED_ASSET_UNION_INCOMPLETE`，不是离线依赖已可用。
固定 14 个 package import 元数据的有界复制/封存代码已批准实现，
实际提取和私有工具 bootstrap 尚待独审与最终输入冻结。

协调者对 `e667666` 复现一项 P2：
final-link 失败保留未扣除 private-ubt 占用，缩小预算的临时 fixture 清理后
仍留 1331 B，超过 1024 B 上限。已交 T7 作者修正三目录共享清理及回归；
此前 168 项通过不替代该修正。[检查点审查](carla-final-link-checkpoint-review-20261205.md)
记录精确范围、复现和未验收项。
作者最终 `4352836` 已交付 task 层共享清理及 OOM/host monitor kill 后的宿主保留。
独审已对该版本关闭原容量 P2：原触发清理后 991 B，private 800 B 和 raw exit
31 B 保持。另发现进程组先决条件及 SDK 执行门槛两个 P2，不能据此宣布 T7 完成。
仅在精确容器已停止并移除、路径身份保持后清理，旧 proof 无法验证时保留原字节
和 INCOMPLETE 诊断；这项补充不提前关闭 T7。

T7 最终作者组合为 208 方法、无 skip、45.670 秒：
139 build + 15 link + 54 private/union/metadata/retention。
这是合成 Python 协议测试，没有实际 Docker/HEAD、提取、.NET、UE 或链接执行。
协调者已核对四份最终源码的大小/SHA256 和作者干净状态，符合交付身份。
复用 `carla-isolated-prepare` 工作区的独审 `ctx_8ad0f67c0c77` 已返回，
覆盖整个 T7 delta、原共享清理复现和宿主异常终止分支。
实现仍留作者分支；诊断器哈希登记、主线集成待独审和 E5 退出。
真实 metadata/package 可用性、source/SDK/package 闭包及 relocation、
私有 DLL 来源和最终同版本 UE 链接仍是后续实际工作，未以交付回执关闭。

独审作者 `de09fee` 已以 `38babed` 合入
[完整 T7 审查](carla-final-link-independent-review-20261205.md)，待修正项为：

- P2：主 UBT 退出后仍可有同 PGID 活后代，统一失败清理前缺少无写入者证明。
- P2：Project SDK 未校验，未知 SDK 可越过闭包门槛启动合成 bootstrap。
- P3：private proof 的 dotnet identity 字段未作语义和固定镜像工具来源核对。
- P3：私有补丁 context 违反默认空白规则，作者的干净工作区检查不能替代完整 delta。

修正任务 `ctx_2dc1c56ebcb6` / `task_7e9ba000e626` 已复用原 T7 工作区派发，
要求确定性回归、保留原始退出、SDK 未封存前拒绝执行、dotnet 来源绑定、
补丁应用后源码不变及默认完整 delta 检查，随后独立复审。
审查 28 项聚焦检查包含缺陷复现，其通过不表示这些新增问题已修正。

作者已以 `949dd6f2a1db811ace83151184fb7c92ff82cb1e` 交付对应修正，
包括已批准的新 E3 partial-mutation gate、固定 attach-origin 和标准 compact patch。
完成的四组运行覆盖 122 个不同方法：55/52/15/3 方法分别通过，
其中三项 gate 方法重叠，不能把它们记作一次 122 项组合通过。
若干较大 harness 运行 exit 137、原因未定，保留 INCOMPLETE，不记通过或产品 OOM。
协调者已核对七份候选源码/artifact/catalog 的大小与 SHA256、作者干净状态，
没有合入未复审的执行文件或更新诊断 pin。
复审 `ctx_f31e81b5ef33` 已返回，作者 `64c538b` 以 `145a9fb` 合入：
两个 P2、两个 P3 对精确 `949dd6f` 均关闭，无新具体发现；
31 项聚焦方法通过、无 skip，9.266 秒。
实现五提交以 `2d846f5`、`a5ef9aa`、`78121e6`、`8c371ac`、`881e7cf` 合入。
诊断器只新增 `881e7cf` 的精确 runner/task hash pair，历史 pair 保留。
主目录 `make test-carla-build-pipeline` 实际 409 方法通过、无 skip，96.748 秒，
覆盖准备、旧构建、诊断、E3、新 link/private 与修正八模块。
据此关闭 T7.1/T7.3；T7.2/T7.4/T7.5 的真实输入、工具与链接门槛不变。

下一项 `ctx_88445f905afc` / `task_fc90a89b6fa5` 已复用原 T7 工作区启动：
实现不需要新 UE 大副本的固定 metadata-only 入口，随后取得真实 image package
可用性及 source/SDK/package freeze/relocation 依据。
当前只授权入口实现/fixture；新入口须提交审查后才做第一次实际停止容器采集，
不运行 .NET/UE/GPU，不放开任意 root/SDK/cache 复制或未知 SDK。

新入口已由 `1edf391` 交付；协调者默认提交空白检查 exit0，
已派发独审 `ctx_fdb174213f41` / `task_a859db3c66d1`，
复用 `carla-isolated-review`。作者177项组合和最终24项聚焦均无 skip、
分别22.893秒与7.788秒，有重叠，不相加；不是主线409项的新运行。
默认 `PLAN_ONLY` 不接触 Docker；`--capture` 的固定14文件采集尚未执行。
共享 runner 有新字节，须审查通过后才合入/登记精确诊断 pair。
246-member seed artifact 只声明未来候选及726 ancestors/1944 HEADs，
不代表包已存在、闭包完整或新采集权限。T7.5 保持开放。

metadata 独审 `e665270` 已以 `974bfed` 合入报告，两项P2尚未关闭：
原始tar只核对自身hash，未重解析并绑定到实际复制成员；
最后source/control/copy验证使用新默认hash期限，可能超出原120秒仍报成功。
修正已派 `ctx_3f2efec6bbe5` / `task_dc81627d41b6`，
要求无写入重解析、manifest/真实复制树逐项比较及最终期限回归。
独审实际178项组合通过、无skip、22.857秒；另一次计划15项的final-link
运行exit137，只有9个进度点、没有最终汇总，原因未知，不记通过或产品OOM。
新入口代码/诊断pair和真实采集继续等待修正/复审，不增加已关闭验收项。

metadata修正 `f9b312d7c88176bc8c05eac468bf0d1971b0f698` 已交付四文件，
包括只读的固定索引tar重解析、实际复制树绑定、原聚合重算和单一deadline最终发布。
作者最终57项相关组合通过、无skip/失败/错误、30.162秒；协调者默认提交空白检查exit0。
已派复审 `ctx_a52acab096e0` / `task_6e6e46e72fd6`；
两项P2保持待结论，新入口/诊断pair/实际采集仍等待验收，不新增关闭项。

复审 `46dd896` 已以 `5dd8839` 合入，原两项P2对精确 `f9b312d` 关闭。
实际57方法通过、无skip、30.370秒；另以实际helper重建三个原触发并拒绝成功。
新发现发布P2：final冲突可被普通rename覆盖，pending替换可发布未验证叶节点；
新P3：两个metadata-only inspection hash的8GiB默认cap与4MiB预留说明不一致。
已派修正 `ctx_dbd13380d363` / `task_5bbfbc62a687`；
必须保留已有final字节/inode、拒绝pending替换、绑定候选并不覆盖发布，
显式限制JSON序列化/hash，不扩预算。候选代码和实际采集继续等待修正复审。
作者匿名候选方案已由 `msg_7e02105e760d` 批准进入窄实现/fixture：
持有O_TMPFILE对象FD，再以真实不覆盖link发布，拒绝替换与冲突，
失败marker否决整体成功；unsupported时保留INCOMPLETE，不退回rename。
仅确认本机Python API可用，尚未取得最终代码/文件系统测试/独审结论。
后续作者交付 `1f2ee3129e222fe7147a07403fcd9cd658157030`：
发布/限额相关最终69项通过、无skip/失败/错误、57.200秒，
含真实临时文件系统的不覆盖/inode绑定；协调者默认提交空白检查exit0。
这只证明测试文件系统，未来attempt文件系统及实际采集仍未通过；
新修订将按精确字节再独审，代码/pair当前未合入。
最终候选复审 `dca4da0` 已以 `64cc414` 合入报告：原发布触发及P3关闭，
实际69方法通过、无skip、55.528秒；新增正常close之后marker/期限未复查的P2。
两个实际匿名文件/link的完整触发仍返回CAPTURED，故采集gate继续开放。
窄修正 `ctx_16dbabfbcba6` / `task_b7a9c9708b3e` 已ready，
只在正常关闭后、成功返回前补同一有限检查，不加预算或报告目标；候选仍未合入。
作者现交付 `7ae79ab`，6行生产增量、22项聚焦通过、无skip、37.892秒；
协调者读过精确增量并复核默认提交空白检查exit0，
复审 `ctx_eee9bb9c5180` / `task_34fc9554d458` 已ready，原P2仍待结论。

C交付 `564cc7b`：W窄改及唯一backend provider、真实共享库探针；
新7项通过/60.542秒，另15项相邻回归通过/25.150秒，均无skip，不相加。
独审 `ctx_bc80114248f8` / `task_023bd4991cb7` 已ready，尚未合入；
旧inline和混合模式的实测GUARD_BYPASS保持失败记录，不作UE可运行证明。

两路最新独审报告以 `6bd554a`、`118fd0a` 合入：跨DSO开关ON/TYPO会静默
退回旧TLS，实际两种加载均六guard bypass；metadata正常close后final普通/符号链接
替换仍可返回成功。修正分别派 `ctx_fc77207e6fc8` / `task_f50a4c1b37fd`
与 `ctx_62cbcacfd0e7` / `task_31480e5444cf`，不提前合入候选或采集。
B当前 `505c929` 六文件、6方法通过/无skip/8.958秒，当前是选定getter阶段保护，
bootstrap eager caller/raw getter/library具体实现仍开放；三种ENOENT及实际ledger保留。
D待办依赖已满足交付条件，`ctx_c7e70942328c` 已在干净旧compute-context工作区启动，
只写默认关闭编排/适配/CPU测试；已明确所有未审候选不提供runtime许可。
A final叶完整状态修正 `8876d30` 已交付3行生产增量，作者24方法通过、
无skip/失败/错误、41.385秒；复审 `ctx_678234262654` / `task_6493ab2452e7` ready。
C模式校验修正 `ee87e2f` 已交付，作者最终9方法通过、无skip、67.567秒，
包含16个移除全部warning后的非法token编译拒绝与有效0/1/alias的ELF对照；
复审 `ctx_62c6551885c3` / `task_b6b5a9b48fb3` ready。
两项P2先保留待精确复审结论，代码/主线pin/运行输入不提前更新。

T8.4 九文件候选 `1190c022` 由作者报告六源码 checker 和11项 native 方法通过，
无 skip，14.851 秒。协调者实际默认 `git show --format= --check 1190c022`
退出2，新 patch 第159行有 EOF 空行；不排除该规则或豁免文件。
格式修正已交 `ctx_ed5d5335081f` / `task_7674d845a044`，
独立审查已交 `ctx_d90c746caab9` / `task_7a6c901e6274`，
复用已有作者/审查工作区。首批实现尚未合入主线，不新增已关闭项。
两路须核对修正后精确字节、默认应用和空白策略，且 bootstrap producer、
完整 rollback/replacement、UE DSO/TLS 和新 cohort 实际编译链接仍开放。

包装修正 `2a82e58` 已返回，只改 patch/checker/test/report 四文件；
协调者实际 `git show --format= --check 2a82e58` exit0。
作者报告完整 artifact 默认 apply/check 通过、六份 treated bytes/SHA 不变，
11 项 native 方法通过、无 skip、15.013 秒；未改 G/W/owner 语义。
最终 patch 为9147 B /
`af26c39ed7f402fcd6efe5742b31b4de896a2a73c5e6627d2026e5aa0a06fb96`。
该精确修订已转交独审；以上作者结果不替代独审或主线组合，不新增关闭项。

独审报告 `90f6207` 现以 `820fe65` 合入：默认包装/apply/六输出一致通过，
但发现P2：首个Immediate context分配为空时，回滚删除已构造Pipeline manager，
触发真实A/H析构守卫；两种配置均为SIGABRT，normal/null-Pipeline对照通过。
原fixture manager是缺该守卫的typed leaf，11项通过没有覆盖此协议冲突。
修正已派 `ctx_e61bf70dcef8` / `task_d3d1221c9129`，保留既有析构保护，
无合法清理授权时先Failed/保留manager及依赖，并补真实守卫回归。
候选代码仍不合入，待精确修订复审；T8.4不关闭，验收仍为5关闭/16开放。

P2修正 `7ffe3f80cdd6072379271f05566b9962a0faa3a0` 已交付五文件：
Pipeline已构造时先Failed/保留，不触发无授权析构；回归包含真实析构守卫，
normal/null-Pipeline对照及null-Immediate1的依赖保留/重复调用/零析构入口。
作者12项方法通过、无skip、15.726秒；协调者默认提交空白检查exit0，
已交 `ctx_030e0b83caf0` / `task_4059bcf7e60e` 原审查者复审。
原P2先保留待结论，元数据两项P2仍在作者分支修正；主线不提前合入或勾选。

复审 `89fe0b7` 已以 `e2d0b3d` 合入，原Pipeline析构授权P2对精确修订关闭，
无新具体发现；5项方法通过、无skip、9.802秒，含原反例两配置和正常/早期回滚对照。
三份作者提交以 `c498a6c`、`26fd7d9`、`0453bfb` 合入，
新检查入口实际PASS，最终九文件与作者版逐字节一致。
完整T8.4/bootstrap/replacement/DSO/ABI/宏和最终同版本UE编译链接仍未验收；
不据此勾选T8.4/T8.8，21项验收仍为5关闭/16开放。元数据两项P2仍待修正复审。
主目录实际完整 `make test-carla-compat` 一次483项通过、无skip、130.378秒，
覆盖新两个模块和旧接口/资源/关闭回归。该集成检查点仍有两个metadata P2待修；
后续复审关闭原两项并新增发布P2/限额P3，见上方最新记录。
这与16项整体开放验收分别计数，不把P2关闭换算成整项能力完成。

## 最新主线检查点

资源作者 `f89e6b3` / 主线 `d6797bc`，独审主线 `5345dba`。
实际 `make test-carla-compat` 为 **466 项通过、无 skip，111.293 秒**，
相对历史 454 项增加首 include 一方法与资源十一方法。
新的 `make test-carla-compute-resource` 和 `make carla-compute-resource-check`
入口已接入；其命令经过 dry run 核对，测试/CLI 本身分别由完整套件和独审直接执行。
这只关闭声明范围内的 CPU/选定源码证据，最终 UE compile/link/runtime 仍未通过。

其后 callback 修正以 `1b0f429` 合入，独审 `1c46440` 无具体发现，
最终直接 B 组合 27 方法通过、无 skip、7.032 秒。
新 setup 模块也接入 Makefile 后，主目录再跑完整入口：
**471 项通过、无 skip，112.501 秒**。相比 466 增加一个 B patch 负测和四个 setup 方法，
不是另一次 UE 编译。T5 的真实新输入验证仍未关闭。

首批 T8 实现已由作者 `74fb2ff`、`58f20c3` 分别以 `42f37f7`、`188421a`
合入。Linux 共用 Queue 使用 `pthread_create` 返回值拒绝启动失败，
`pthread_join` 成功后才发布 joined；join 失败保持拒绝退休。
默认关闭的 UE 提案还增加构造与部分 Shutdown 的失败终止检查。
这些修正经过独审，不能据此宣布完整 InitGPU 回滚、资源最后引用或运行验收完成。

首批线程集成时主目录实际执行 `make test-carla-compat`：
**454 项通过、无 skip，95.623 秒**。
Makefile 已将五个真实线程启动/join 回归方法纳入完整入口；
源码片段套件另增加两个方法，因此相对历史 447 项增加七项。
这一次结果不与作者、审查者或历史重复运行相加。

合入后重新核对执行前记录中的六份 E5 文件，SHA256 全部不变。
E5 使用 `866f4c4` 的已封存 canonical/patch，当前主线新字节没有改写其副本；
E5 的后续结果也不能认证这里的新实现。T8.1 的最终 cohort 编译链接门槛仍开放。

E5 消息 `msg_54221085b072` 已报告真实 UHT/clang 开始：
UHT 写出 6164 次，日志列出 516 个动作、并行 2、clang 18.1.8/AArch64。
首个诊断要求 `PipelineStateCache.cpp` 首先 include `PipelineStateCache.h`。
协调者读取实际副本开头 1200 B，确认提案插入的 `DynamicRHI.h` 位于其前。
固定 UBT 通过 `Logger.LogWarning` 输出这条带 `error:` 的消息，
因此单条消息不能证明本次最终失败；原运行继续等待真实退出。
窄修正及实际应用源码的首 include 回归已通过 `msg_5e5b033ebffe`
交给当前 T8 作者，随后以作者 `09cc2d3` / 主线 `f5993ac` 交付。
协调者独立复核无具体发现，G/H 组合 16 方法通过、无 skip、14.414 秒；
另一个独立 old/new binary patch 应用探针通过，完整变化只有预期 include 重排。
E5 六份固定执行文件 hash 不变，新 cohort 的实际验证仍待完成，T5 不提前勾选。
详见 [首 include 独立复核](carla-parent-first-include-independent-review-20261205.md)。

后续阶段消息 `msg_2225e9d5a605` 已报告实际编译失败。
协调者直接读取同一 attempt 的 task-result/postbuild JSON，独立确认
`BUILD_FAILED`、`failure_stage=ubt`、UBT/task/container exit 6、
OOMKilled=false、RestartCount=0、Pid=0、Running=false。
实际阻塞为 `VulkanDebug.cpp:251:4` 的 `FTCHARToANSI` 未定义；
原 include 消息仍是独立 warning。483 个 compile 标签、0 link、33 other
均不是完成证明，source-to-binary UNKNOWN、thread linkage UNPROVEN、全部 scope false。
固定 Core StringConv.h 的实际接口为 `StringCast<ANSICHAR>`；
已有 B 测试没有编译 setup 的转换代码，后续窄修正必须补该实际 API 边界。
最终消息 `msg_0bdec98594e5` 已确认宿主收尾完成。
协调者独立读取 runner-result、复核 runner/task SHA256，确认保全、路径身份、
报告持久化、容器 stopped/removed/cleaned 全为 true，宿主 errors 为空。
254 个 builtin 文件的 host/task map 和 41110 B manifest identity 一致，T2 关闭。
转换修正 `e0cac72` 已独审并以 `1b0f429` 合入；InitGPU/bootstrap 实际源码任务
`ctx_e4d0c4591890` 已复用旧执行工作区派发，不执行新 build 或 GPU。
未覆盖、重签或重建已使用副本。

## 查阅入口

- [总进展与历史](carla-capability-completion-plan-20261205.md)
- [执行前资源、源码身份和命令](carla-ue-compile-execution-preflight-20261205.md)
- [准备与构建接口契约](carla-ue-compile-only-implementation-contract-20261204.md)
- [真实 TU/PCH 取证说明](carla-ue-compile-evidence-20261204.md)
- [初学者接线学习说明](carla-ue-compute-wiring-learning-20261205.md)
- [本次真实执行报告](carla-ue-compile-execution-20261205.md)
- [资源实现独立审查](carla-compute-resource-independent-review-20261205.md)
- [转换修正独立审查](carla-callback-string-conversion-independent-review-20261205.md)
- [T7 实现与边界](carla-final-link-implementation-20261205.md)
- [T7 修正独立复审](carla-final-link-independent-rereview-20261205.md)
- [InitGPU 生命周期独立审查及P2](carla-initgpu-lifecycle-independent-review-20261205.md)
- [InitGPU P2修正独立复审](carla-initgpu-lifecycle-independent-rereview-20261205.md)
- [元数据入口独立审查及两项P2](carla-private-ubt-metadata-independent-review-20261205.md)
- [元数据修正复审及发布P2/限额P3](carla-private-ubt-metadata-independent-rereview-20261205.md)
- [匿名发布最终候选审查及关闭尾部P2](carla-private-ubt-metadata-publication-final-review-20261205.md)
- [关闭尾部复审及final身份P2](carla-private-ubt-metadata-close-tail-rereview-20261205.md)
- [backend DSO独审及非法模式P2](carla-backend-dso-independent-review-20261205.md)
- [backend模式P2最终复审](carla-backend-dso-independent-rereview-20261205.md)
- [metadata final叶最终复审](carla-private-ubt-metadata-final-leaf-rereview-20261206.md)
- [compute entry部分保护独审](carla-compute-entry-independent-review-20261205.md)
- [首次固定metadata采集执行前记录](carla-metadata-capture-preflight-20261205.md)
- [首次固定metadata采集实际INCOMPLETE结果](carla-metadata-capture-result-20261205.md)
- [T9默认关闭准备独审与三个P2](carla-runtime-acceptance-independent-review-20261206.md)
- [启动eager链与排队资源尾部调用图](carla-compute-bootstrap-callgraph-20261205.md)
- [调用图独立局部审查](carla-compute-bootstrap-callgraph-independent-review-20261206.md)
- [metadata首次失败只读取证及待审兼容方案](carla-metadata-first-failure-compatibility-20261206.md)
- [T9原三项关闭与新增两项进程失败路径P2](carla-runtime-acceptance-independent-rereview-20261206.md)
- [metadata兼容设计独立审查](carla-metadata-first-failure-compatibility-independent-review-20261206.md)
- [publication前context路径续查](carla-immediate-contexts-callgraph-20261205.md)
- [命令列表inline/录制条件续查](carla-command-list-inline-callgraph-20261205.md)
- [T9进程尾部最终复审](carla-runtime-acceptance-process-tail-rereview-20261206.md)
- [T9准备代码、CPU替身与失败历史学习记录](carla-runtime-acceptance-learning-20261205.md)
- [离线metadata profile实现与学习说明](carla-metadata-offline-profile-implementation-20261205.md)
- [离线metadata profile独立代码审查](carla-metadata-offline-profile-independent-review-20261206.md)
- [context两续报告独立局部审查](carla-command-list-callgraphs-independent-review-20261206.md)
- [Bypass与Vulkan default getter续查](carla-bypass-context-getters-callgraph-20261205.md)
- [固定CPU入口与共享loader组合独审](carla-cpu-suite-entry-independent-review-20261206.md)
- [Device context成员与初始化/销毁尾部](carla-device-context-lifetime-callgraph-20261205.md)
- [Bypass/Device两报告独立局部审查](carla-bypass-device-callgraphs-independent-review-20261206.md)
- [daemon语义fixture与来源取证待审计划](carla-daemon-semantics-fixture-plan-20261205.md)
- [daemon fixture计划独审与三项发现](carla-daemon-semantics-fixture-plan-independent-review-20261206.md)
- [公共context接口局部验收与两条具体TODO](carla-context-interface-capstone-20261205.md)
- [纯离线daemon夹具实现与文件用途](carla-daemon-semantics-offline-implementation-20261205.md)
- [纯离线daemon夹具独立代码审查](carla-daemon-semantics-offline-independent-review-20261206.md)
- [context capstone独审与完整reader函数pin](carla-context-interface-capstone-independent-review-20261206.md)
- [daemon fixture三项计划修订独立复审](carla-daemon-semantics-fixture-plan-independent-rereview-20261206.md)
- [native组合独审与父进程限额P3](carla-context-replay-binding-independent-review-20261205.md)
- [B假传输独审与失败证据/总预算/输入分配发现](carla-daemon-fixture-transport-independent-review-20261205.md)
- [context replay源码组合实现与typed leaves边界](carla-context-replay-binding-implementation-20261205.md)
- [父进程限额检查窄修正与纯mock说明](carla-context-replay-parent-gate-fix-20261205.md)
- [父进程限额P3定点复审关闭](carla-context-replay-parent-gate-independent-rereview-20261205.md)
- [B窄修正复审：两项关闭与派生计数P2残留](carla-daemon-fixture-transport-independent-rereview-20261205.md)
- [B固定传输准备实现与文件说明](carla-daemon-fixture-transport-implementation-20261205.md)
- [B wire/阶段容量/环境预检修正](carla-daemon-fixture-transport-fix-20261205.md)
- [B派生计数修正与上界说明](carla-daemon-fixture-counter-fix-20261205.md)
- [B派生计数P2最终独立复审关闭](carla-daemon-fixture-counter-independent-rereview-20261205.md)
- [实际adapter分阶段待审方案，L0-L3尚未实施](carla-daemon-local-adapter-plan-20261205.md)
- [adapter计划静态独审与内存契约/双device限额发现](carla-daemon-local-adapter-plan-independent-review-20261205.md)
- [adapter计划两项发现定点复审关闭，支持仅派发纯内存L0](carla-daemon-local-adapter-plan-independent-rereview-20261205.md)
- [L0 codec独审：HEAD失败封存/CONTROLLER事实/SOURCE状态](carla-daemon-local-records-independent-review-20261205.md)
- [L0预算独审：manifest共享失败封存与共同源行额度](carla-daemon-local-records-budget-independent-review-20261205.md)
