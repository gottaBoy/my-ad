# CARLA 完整实现与验收清单

日期：2026-12-05。主线基点 `48a1b33`。
目标是在本机 DGX Spark 上，从固定本地 CARLA/UE 源码获得原生 ARM64 构建，
在明确的地图、车辆、传感器和客户端场景中运行并重复验收。
Waymax 数据实验不代替这份 CARLA 验收。

当前原有21项主验收关闭5项、开放16项。本页细化这16项，不另加一个完成百分比。
有些项已有代码和CPU证明，缺的是实际引擎验证；有些仍存在实现缺口。
最新C/meta完整兼容492项、构建链460项分别通过；B随后聚焦6项通过。
这三次验证不能合并为一次运行或真实CARLA场景数。

## 完成判定

只有下面四层均有同版本证据，才能说本机目标完成：

1. 依赖和构建：固定源码、SDK、package、私有UBT、编译参数、链接输入输出都可追溯。
2. 代码和生命周期：实际入口、资源尾部、初始化、设备替换、回调和关闭协议覆盖目标运行范围。
3. 原生程序：完整CARLA目标在ARM64上编译和链接通过，运行时依赖、跨模块ABI/TLS正确。
4. 端到端功能：下方功能矩阵实际通过，原始退出、失败、资源监测和重复运行证据保留。

只覆盖部分compute路径不能声称所有CARLA功能兼容。
目标地图、模块、插件、传感器集合须形成固定功能清单；目标范围中的未知项仍保持开放。
已有default-off和编译阻断不直接删除：解除条件、确切处理字节和新构建输入必须独审。

## 16项主验收

| 主项 | 还要完成的具体工作 | 当前状态 | 关闭所需证据 |
| --- | --- | --- | --- |
| T3 | 冻结新输入后，实际构建CarlaUnreal/LinuxArm64/Development的NoLink目标 | 旧E5 exit6；新源码未实际通过 | 新独立attempt、实际退出0、原始日志、资源及输入保全 |
| T4 | 核验六个选定TU及PCH来源、有效宏、头文件和编译输入输出 | 取证代码已实现，真实成功证据缺失 | 实际rsp/工具/hash/PCH producer与宿主复核均通过 |
| T5 | 用新输入确认FTCHARToANSI等实际阻塞已消除，处理后续真实错误 | StringCast等窄修正/独审/CPU已通过 | 对应真实编译通过；新发现必须修复、回归和独审 |
| T7.2 | 取得真实最终链接rsp、工具、输入、ELF、map/cref、线程符号解析和原始退出 | helper/协议测试已实现 | 实际链接与宿主证据复核通过，不忽略未解析符号 |
| T7.4 | 冻结最终源码/补丁/宏/ABI/工具版本，准备全新独立输入并链接 | 旧catalog不代表当前版本 | 所有canonical及传递依赖一致，新准备/链接/独审通过 |
| T7.5 | 完成metadata入口，实际小样本采集，封存source/SDK/package闭包与私有UBT DLL | 首次采集exit1/复制0文件；离线B已闭环，实际adapter/来源语义未证 | 真实可用性、离线工具构建、DLL来源和私有调用路径通过 |
| T8.1 | 将真实pthread启动/join错误处理带入最终引擎构建 | 代码、CPU、独审已通过 | 同版UE编译链接及真实关闭路径成立 |
| T8.2 | 枚举目标producer/module/plugin入口，保护首次全局/对象读取，补初始化期间授权链 | 选定普通入口已覆盖；bootstrap/外部入口未闭合 | 固定范围调用图、必要真实源码修改、故障/重入测试和独审 |
| T8.3 | 补公共getter、返回引用、外部资源最后引用与extended-lifetime释放条件 | 选定compute lease/cache/drain已实现 | 返回后直到析构/延迟删除入队尾部均有合法寿命，正常场景不靠泄漏绕过 |
| T8.4 | 完成全部目标初始化阶段、替换、部分销毁、失败策略及静态Device代次 | 首批Construction/stage代码已合入；Pipeline P2已关闭 | 每条目标路径有合法清理或明确不可恢复策略，正常初始化/替换/退出真实通过 |
| T8.5 | 补实际callback/log/allocator等待图、线程约束和重入协议 | 状态修正已合入；传递sink及有效宏仍有未知 | 源码/配置与实际执行一致，无未解释的同步等待环或越权回调 |
| T8.6 | 完成真实VkResult/非空错误handle的保存、交接、最后清理与设备丢失策略 | CPU ledger及选定资源路径已覆盖 | 一次执行、原结果保留、正确归属与实际资源尾部验证 |
| T8.7 | 将入口、资源、callback与同一W服务组合，确认join先于退休/销毁 | 选定CPU/源码组合已通过 | 全部目标入口及关闭路径同版通过，无detach、超时逃逸或接受后重试 |
| T8.8 | 验证canonical安装、跨模块backend/TLS、可见性、ABI、PCH及完整补丁组合 | host DSO/模式修正及独审已合入；UE模块未知 | CPU共享库探针、真实目标参数/符号及同版UE编译链接均通过 |
| T9.1 | 完成默认关闭的端到端验收入口、固定场景、指标、限额、失败保留和CPU编排测试 | 产品五触发与测试隔离组合均复审闭环；独立入口29项CPU通过，真实绑定未完成 | 未满足T7/T8或暂停状态时可靠拒绝；真实适配和输出校验有测试 |
| T9.2 | 按固定A/B/A及CARLA功能矩阵执行真实验收，保存退出与重复结果 | PAUSED，未执行 | 用户明确恢复运行后，完整矩阵与资源/保全均通过 |

## 可执行顺序

1. 先完成metadata验收；`1f2ee31` 的原发布触发和JSON限额P3已复审关闭，
   最终final叶身份修正 `8876d30` 已复审关闭并合入，首次固定采集已经执行并失败归档。
   原raw绑定和source期限等结论保留，不能因新增问题回写原结论。
2. 首次固定采集exit1，首个HEAD因未审Docker29.2.1/API1.53拒绝；先做只读语义兼容方案，
   不直接放宽白名单或重跑，详见[实际结果](carla-metadata-capture-result-20261205.md)。
   固定14/41/82以及120秒预算不变；未知Docker/文件系统语义保留INCOMPLETE。
3. 用实际结果确定下一份精确source/SDK/package输入；246 seeds等仍是提案。
   新复制白名单、SDK输入和任何第39次evaluation调用均需具体边界审查，不能自动扩展。
4. 并行补T8.2/3/4初始化入口、T8.5回调与T8.8跨模块标记；跨组件API先统一。
5. 源码/工具/宏/ABI满足后，冻结新catalog和canonical传递闭包，准备全新输入。
6. 实际编译、修正、编译证据和最终链接按依赖推进；每个新错误独立回归、复审。
7. 编码T9.1并做CPU/协议测试；真实T9.2仍保持暂停，不能由测试开关或JSON字段绕过。
8. 恢复真实运行后执行完整矩阵和重复对照，全部通过才关闭总目标。

```mermaid
flowchart TD
  A[元数据最终修正与复审] --> B[小样本真实采集]
  B --> C[源码 SDK package 私有工具闭包]
  D[入口与初始化授权] --> G[最终同版本输入冻结]
  E[回调与跨模块 TLS ABI] --> G
  C --> G
  G --> H[真实编译与编译取证]
  H --> I[严格最终链接]
  F[默认关闭验收入口与CPU测试] --> J[真实运行验收]
  I --> J
  K[用户明确恢复GPU运行] --> J
  J --> L[完整功能矩阵与重复结果通过]
```

## 端到端功能矩阵

运行前将确切版本、地图/资源、actors、ticks、传感器参数和资源上限冻结。
先用本地小地图、少量对象和有限帧；这里列的是验收要求，不是已运行结果。

| 能力 | 最低验收 |
| --- | --- |
| 原生启动及依赖 | ELF为AArch64，固定runtime/动态库来源，进程就绪且无未解释崩溃 |
| 客户端/RPC | 版本握手、world/settings读取、受控超时、连接失败事实保留 |
| 世界与tick | 同步模式、固定步长、frame/timestamp连续，暂停/步进设置正确恢复 |
| 地图与场景 | 目标地图及资源可加载，道路/坐标/生成点和目标OpenDRIVE接口有效 |
| 车辆与行人 | 生成、控制、位姿变化、碰撞与销毁；目标行人行为和物理路径有效 |
| 交通与环境 | 目标Traffic Manager/交通灯及天气等接口按冻结功能清单验证 |
| 相机 | 目标RGB、深度、语义/实例等传感器各自验证内容、尺寸、frame和坐标关系 |
| 点云与其他传感器 | 目标LiDAR/semantic LiDAR、雷达、IMU/GNSS及事件传感器各自验证输出 |
| Python/API兼容 | 目标脚本可通过固定ARM64客户端调用；不能只接受服务端启动 |
| 故障与退出 | timeout、断连、初始化失败、设备错误保留原始事实；正常退出、重启和资源释放有效 |
| A/B/A重复 | 对同场景的固定control/treatment/control记录差异，实际有效宏和二进制分别绑定 |

目标中某项缺失就保持开放；不能用另一种模拟器或模拟driver输出代替。

## 多agent文件归属

| 角色 | 当前实际任务与状态 | 文件边界 |
| --- | --- | --- |
| A：元数据修正/复审 | L0 v2修正 `c951cd9` 已交付；codec/预算复审 `ctx_00038c22ec9c` / `ctx_4d4dff12b7df` | 作者最终56项纯内存通过，4P2/1P3待独立关闭；候选未合入，L1-L3及真实P/F未交付或获准 |
| B：入口/初始化 | native `7e70edc`、父gate修正 `ae7f863`、复审 `678ef8d` 已合入 | 原P3独立关闭，主目录9项mock通过；SOURCE_NATIVE_PARTIAL，UE/ABI/传递consumer仍开放 |
| C：跨模块与回调前提 | 最终实现 `98a2e31`、复审 `bd0abd4` 已合入 | W/唯一CPP新pin接线已完成；UE统一宏/安装/ABI仍开放 |
| D：默认关闭验收入口 | 产品实现/独审、测试隔离 `31db8af` 与组合独审 `98f33ce` 已合入 | 主线独立入口29方法/3.617秒通过；产品五触发与测试污染触发关闭，真实server/地图/cohort未绑定 |
| 协调者 | 总清单、接口决定、独审派发、合并、Makefile、学习记录、最终输入冻结 | 不覆盖作者分支或既有使用输入；继续安排传递callback与后续依赖任务 |

每路交付代码、确切身份、实际命令/结果、失败历史和仍未知范围，再由另一位agent独审。
同时最多约四个活动agent（含协调者）；后续任务随槽位释放继续派发，不重复开工作区。

三路实际复用 `carla-isolated-review`、`carla-ue-compile-plan`、
`carla-ue-worker-wiring`，没有因任务历史记录很多而再开大量工作区。

以下保留各候选交付时的历史状态；当前合入状态以本节表格和末尾集成记录为准。
B已合并主线计划，并提出具体callee读取问题；协调者只批准三个确切RenderCore路径，
仍守本任务42去重文本/4MiB边界，不能将旧历史ledger缺口说成已恢复。
B另获准读取两个确切Shader来源和一个ShaderResource.cpp候选，并实施Lease身份后的
Device Ready检查，保留合法最后清理。C已复现跨DSO的六guard绕过；
唯一provider方案已获准，仍待最终代码、正负探针与独审，不表示真实UE模块已修复。
A复审实际69方法通过、无skip、55.528秒；两个新增close-tail触发仍报成功，
所以只合入[审查报告](carla-private-ubt-metadata-publication-final-review-20261205.md)，
窄修正继续，测试通过不等于最终采集gate关闭。
B随后报告readiness新overlay的6项方法通过、无skip、8.723秒，尚待交付/独审；
已找到具体shader创建链，prepublication可达性未证明，继续定点追两个获准来源。
这些结果不改变原16项开放计数，也不将尚未审查的代码合入主线。
A尾部新修正只加6行生产检查，作者22项通过、无skip、37.892秒；
C交付默认0/共享1的W接线和唯一provider，作者新DSO7项通过、无skip、60.542秒，
另15项相邻回归通过、无skip、25.150秒，分别记录不相加。
两路当前都在独审；W新字节会影响lifecycle/entry checker依赖，root统一精确pin和CPP闭包，
不能直接使用旧checker成功认证新W或将混用0/1模式列为受支持配置。
最新两份独审各发现P2：metadata在正常close后未重新绑定final完整状态；
W将ON/TYPO标识符当0静默选旧TLS。两路已交原作者修正，不回写前序已关闭触发。
D只因B/C已经交付而满足排队依赖，绝不表示这些有问题的候选已获运行许可。
它复用干净 `carla-ue-compute-context`；有不相关修改的旧E3工作区完整保留。
A最新3行生产修正比较close后final的完整状态，作者24方法通过、无skip、41.385秒；
C最新私有stringify/static_assert只接受展开后单个0/1，作者9方法通过、无skip、67.567秒，
含16个无warning的真实编译拒绝与5个ELF对照。旧legacy/mixed raw bypass仍不支持。
两路候选均未合入，P2结论须待独审；D继续默认关闭编排实现。

最新集成在 `0151500` 完成精确W/provider依赖和runner/task pair接线，
没有修改旧catalog/E5。B随后合入并在新canonical依赖下单独6方法通过、
无skip、9.055秒；完整入口已加入B模块，但未把旧492+新6说成一次498组合。
实际验证分别是：C/meta集成完整兼容492项/197.021秒、构建链460项/130.733秒，
均无skip；两个新checker均实际PASS，metadata默认入口实际PLAN_ONLY。
首次真实小采集已在已提交执行前边界内执行，结果INCOMPLETE；
首个HEAD拒绝未审daemon语义，0文件复制、fresh容器从未启动且已移除，
详见[实际结果](carla-metadata-capture-result-20261205.md)。

调用图作者 `aea079d` 及独审 `42dfaac` 分别以 `ad5402e` / `1d53c91` 合入。
独审未发现具体P1/P2/P3，支持正常首次非NullRHI创建成功分支的publication后eager链、
两个具体archive dispatch及有条件的release/batch/cleanup/fence。
既有RHI/NullRHI/其他caller、native library、完整registry/plugin与跨队列寿命仍未知；
这次只合入文档，没有新native或引擎执行，不增加主验收关闭数。
下一步唯一追加源为RHICommandList.cpp79966B；最多两读后作者已知累计4080918B，
仍限4MiB，去重cap明确为53（新源和续报告），不扫描目录。

首次metadata失败的[只读取证与兼容方案](carla-metadata-first-failure-compatibility-20261206.md)
由作者 `f4206eb` 交付，以 `c694ddf` 保存报告；这是作者方案，不是新cohort已获准。
独审 `ctx_6f32e5255737` 复核固定上游来源、raw重放与最小离线profile/tests边界，
不执行Docker或任何采集重试，不因方案存在就修改生产parser。

T9修正的[独立复审](carla-runtime-acceptance-independent-rereview-20261206.md)
作者 `5940809` 以 `0ede196` 合入报告；候选生产代码仍未合入。
原三个具体触发关闭，但新增P2-R1/R2：stop内部中断/信号错误跳过回收尾部，
以及外部reap后Popen的ECHILD回退可能将未知退出写成0。
独审完整26方法通过/3.427秒与无进程9方法/0.519秒分别记账，重叠不相加；
后者成功复现缺陷，不是新问题已经修正。原作者继续两个窄修正，主验收计数不变。

metadata设计独审 `6bc144d` 以 `747fc9e` 合入，未发现具体取证错误；
可以实施单独的离线profile/parser/tests，但不修改现有生产入口或重解释旧raw。
实现任务 `ctx_7256c49f8bb7` 的最高成功含义仍是PARSED_ONLY/SEMANTICS_UNVERIFIED，
不授权真实daemon、新capture或构建。来源/live语义前提仍开放。
context续报告 `5e1e9fc` 以 `c63f70e` 保存，明确当前只能证明到context取得和设置路径。
下一固定header197847B追加两读后，B已知ORIGINAL累计将为4525794B；
root明确将该累计上限从4MiB扩大到5MiB，仅为此头，旧账不重置、其他源不自动授权。

T9准备代码四份作者提交以 `f77a703` / `0ee3950` / `7ba2e28` / `a723703` 合入；
最终独审 `c724986` 以 `828409e` 合入，R1/R2关闭且无新具体发现，原三触发保持关闭。
四份实现/测试/作者报告在集成时与 `aa2ec1d` 逐字节一致。
主目录实际 `make test-carla-runtime-acceptance`：28方法、0skip、3.622秒、exit0；
`make carla-runtime-acceptance-plan`：exit0，只输出PLAN_ONLY/PAUSED。
这两条独立入口不启动CARLA；真实地图/API/cohort/server与预算、完整T7/T8仍缺。
28项不与旧兼容492/构建链460/B聚焦6或作者/独审测试相加。

离线metadata最终16方法由独审一次完整通过/4.506秒；
作者/独审分别以 `b61e53b` / `a0ac91e` 合入，三个交付文件与9599b7b相同。
root新 `make test-carla-metadata-parent-profile` 实际16方法/0skip/4.572秒/exit0，
旧四helper及config相对5b5a948逐字节未变，原失败attempt仍INCOMPLETE。
两套CPU入口经 `17cef43` 固定到独立进程，拒绝任意suite、空套件、失败与skip；
未知suite实际exit2，runtime/metadata各保留20/10秒CPU及45/20秒外层wall。
T9共享unittest进程的永久资源收紧问题由 `31db8af` 修正，产品代码不变；
新增真实loader无进程回归，修复前1失败/0.012秒、修复后1通过/0.002秒均保留。
root最终29方法/0skip/3.617秒/exit0，不与先前28相加。
组合独审 `1709cb0` 以 `98f33ce` 合入，无新具体发现，共享污染触发关闭；
12独立无进程方法/0skip/0.061秒/exit0，不与root29/16或内层plan调用相加。
未执行完整test-local，只验证了针对共享loader资源不变的回归。

Device/context续报告作者 `ea48a52` 以 `f15ea18` 保存，新增观察是：
getter直接借用Device持有的ImmediateContext，正常Destroy先删除context再继续Device尾部。
所以Device仍存活不单独证明借出context仍有效；这不是已确认UAF或生产API修正。
`64bcf68` 与 `ea48a52` 正在一起独审。
下一轮仅补固定RHIContext.h34123B，核对setter/command-list保存与清除contract，
并收束这条局部分支的已证/未知及最多三项具体下一TODO，不自动扩Construction。

Bypass/Device两报告独审作者 `dab0772` 以 `6d3c118` 合入，无具体P1/P2/P3；
仅闭合条件化源级结论，不证明实际UAF、完整寿命或真实引擎运行。
新[语义夹具计划](carla-daemon-semantics-fixture-plan-20261205.md)作者 `70e67b4`
以 `4e059c9` 保存，计划仍待独审。
root只批准纯离线A的固定data-only归档/独立reader/26-case诊断重放与CPU测试；
P五命令、F十四命令及26次HEAD全是未来拟议动作，没有新Docker/来源取证权限。
P/F前须明确解决HOME不可重定义、collector的AS预算不可未经验证传播到Go CLI等约束。

计划独审 `73f90b2` 以 `3d09595` 合入，发现P2-HOME、P2-CLI-AS、
P3-create UNKNOWN清理资格三项，交作者修订；它们属于尚未执行的计划。
纯A候选 `bb450e3` 已交付21方法/0skip/0.293744秒，独审前不合入；
实际离线20480B归档A为57dd6fd42950900d245ca908258f75488dcda1d777fdecb18c51bdeaa44290c8，
不表示镜像已load或daemon验证通过。
context收束报告 `3c19966` 以 `088ccec` 保存，四项局部验收/两条具体TODO待独审。
root另外只查固定UE5502950的两候选Git文件，定位VulkanCommands.cpp40780B/
d38daac1209e78bc287735be538d22906e807a1e09865a04dc3e56e11525af64：
RHIGetCommandContext:1022、RHIFinalizeContext:1049，未来可据此限定实际源码/CPU组合验证。
当前仅Git基线，不声明ORIGINAL相等、post-replay安全或实际执行。

纯A最终代码与独审分别以 `27ae62e` / `06f7961` 合入，三作者文件逐字节等于bb450e3。
独审一次完整21方法/0skip/0.292235秒并独立重建完整归档相同；
root `make test-carla-daemon-semantics-fixture` 实际21方法/0skip/0.295秒/exit0。
固定CPU入口仅增加第三个明确suite，前两项映射/资源值保持，旧生产helpers/config不变。
这21项是离线测试方法，不是21项主验收完成；没有装载image或发HEAD。
计划修订5ff7ba8及原独审5f79d45已分别以24fba3e/5283d34合入，
两P2/一P3文本层关闭，不代表CLI/proc/source或P/F真实前提通过。
capstone独审385e24e以4fc814a合入，无具体新发现，
真实ShouldEmitBreadcrumbs函数壳137B/行1442-1445已补，未据此确认post-delete reader。
下一实现仅是受限native CPU片段组合，不能代替完整UE编译/链接或真实GPU。

后续B仅新增固定provenance/fixture observer、假传输测试和报告，默认PLAN_ONLY、
--execute无条件PAUSED且真实review pin为None；P不自动F，F不自动production。
无效果proof尚未具体证明的create拒绝一律UNKNOWN，不以非零exit取得image清理资格。
此前native探针工作中收到10分钟无进展提示，root只读检查，没有停止或重启；
之后作者已正式交付下述候选，旧提示不作为编译失败证据。

两路实现交付时进入独立审查，均未合入；审查后的状态见下：

- `3b47a24` 固定P5/F14/26HEAD假传输状态机，作者最终30方法/0skip/
  0.949330秒/exit0；首轮27方法中2项失败及后续必要复验保留。
  默认PLAN_ONLY，`--execute`无条件PAUSED。真实streaming/no-follow/held-fd、
  进程watchdog/发布/磁盘与来源读取尚未实现或证明，不是已可执行的live adapter。
  原独审者的新任务 `ctx_671c139e6623` 审查精确代码与失败分支。
- `a29fe15` 固定七源的真实setter/getter/reader、Execute/Translate/finalize/submit
  与typed fake leaves组合，作者最终7方法/0skip/3.382609804秒/exit0；
  9正向场景exit0、Graphics合约负例raw-6、6CLI拒绝exit2分别记录。
  首次TOptional替代实现编译exit1与7817B诊断保留。
  两个选定reader均在CmdList析构前；析构后保留绑定值不等于UAF，
  没有析构后解引用。独审任务为 `ctx_8bb98587608f`。

下一步先审查、修正具体发现，再合入与接线；不从假传输或native片段通过自动进入
P/F、production capture、UE编译/链接或GPU运行。21项仍关闭5项、开放16项。

两路独审已完成并保存，发现均交回原作者修正：

- [B传输独审](carla-daemon-fixture-transport-independent-review-20261205.md)
  `53f6c5d`以`e7dabf5`保存：P2-1接受的结构值可生成自身不能重放的失败Evidence；
  P2-2合法单流聚合超限后抛异常，没有返回失败Evidence；
  P3环境64KiB检查晚于完整分配。原30方法通过，四项独立缺陷probe均保留exit1，
  不是修正已通过。修正任务`ctx_d532b1307fbd`只改离线准备模块/测试及新报告。
- [native独审](carla-context-replay-binding-independent-review-20261205.md)
  `bca0868`以`3ccc6b0`保存：P3父测试类漏查CPU/FSIZE和硬限额。
  独审正式7方法/0skip/3.390577017秒/exit0；两项无进程方法复现门槛缺口，
  不否定正式入口的受限运行。修正任务`ctx_f95930943cf5`仅改测试门槛及新报告，
  用纯mock回归，不重读ORIGINAL或重跑native。

这四项审查发现尚未独立关闭；候选代码继续不合入。真实adapter与实际编译/运行
依然是另外的开放验收，修正通过也不自动解除PAUSED。

native父gate修正`c831125`已交付，仅改测试文件并新增修正报告；
作者9项纯mock方法/0skip/0failure/error/raw0，unittest0.091秒。
全部soft/hard与affinity在目录创建前只读核对，新增ORIGINAL读取0B、
无native重跑；旧正式7方法不能合成“16项native通过”。
该交付时P3待独立关闭，现有结论见下一段。
B传输两P2/一P3继续由`ctx_d532b1307fbd`修正，主验收计数不变。

原审查者[定点复审](carla-context-replay-parent-gate-independent-rereview-20261205.md)
`529d3ec`已确认原P3 CLOSED、无新具体发现；固定9方法与独立两触发分别通过，
不相加。native初始候选、父gate修正和复审分别以`7e70edc`/`ae7f863`/`678ef8d`
合入，最终各文件与已审身份相同。
root新增固定suite `context-replay-parent-gate`，只加载mock类；
`make test-carla-context-replay-parent-gate`实际9方法/0skip/0.092秒/exit0。
另两个独立入口是`test-carla-context-replay-binding`与
`carla-context-replay-binding-check`，本轮只`make -n`检查命令，未执行。
本轮新增ORIGINAL0B，未重跑native或完整test-local。整体仍5关闭/16开放，
当前传输两P2/一P3保持待修；未解除P/F、production、UE或GPU执行前提。

B修正`bcef575`现已交付：先校验完整wire结构与AS范围，
有限SyntheticIO脚本在零dispatch阶段核对含base64/metadata/receipt尾部的共享容量，
环境在完整序列化前核对字符与转义成本。作者最终新模块仅一次41方法/
0skip/1.467207秒/exit0，另外12与5定点运行分别记账不相加。
原正常P/F四份receipt/raw字节身份未变，原独审缺陷probe exit1历史保留。
原审查者复审`ctx_83b033c4b0fc`进行中，两P2/一P3仍待独立关闭；
初始B与修正继续不合入，真实adapter仍未交付，主验收计数不变。

原审查者[复审报告](carla-daemon-fixture-transport-independent-rereview-20261205.md)
`1f4b960`以`76ec6db`保存：P2-2共享字节预算与P3环境预检CLOSED；
P2-1的samples/AS原触发已修，但派生observed计数仍可超出wire范围，整体保持OPEN。
单条`observed_stdout=MAX_INT`在正常P脚本汇总后为9223372036854779667，
超过MAX_INT，返回的INCOMPLETE无法由自身validator读取。
独审41方法/0skip/1.456851秒/exit0，旧触发4方法与边界2方法分别通过；
新增计数probe1方法/ERROR/exit1是缺陷复现，不算通过。
原作者任务`ctx_27cab71f0030`只修有限脚本准入中的派生计数上界，
覆盖stdout/stderr、P/F、合法端点与失败尾部；不放宽A整数范围或真实执行权限。
当前该B模块只剩一项P2待独立关闭，完整主验收仍5关闭/16开放。

计数修正`655d8ea`现已交付，仅在module增加六行分stream准入累计，
加计数回归及新报告；stdout/stderr分别按MAX_INT剩余额度检查，
覆盖全phase、缺证与cleanup尾部，拒绝发生在任何exchange前。
作者11定点方法/0skip/0.347478秒通过；最终新模块仅一次50方法/
0skip/1.786787秒/exit0，两个运行不相加。正常P/F四份字节身份不变，
旧计数probe ERROR/exit1与冻结报告/A/生产输入保持。
原审查者复审`ctx_6780c8083c11`进行中，P2-1仍未独立关闭，
B代码继续不合入，真实adapter/P/F与主验收边界不变。

最终[计数独立复审](carla-daemon-fixture-counter-independent-rereview-20261205.md)
`475ddcb`确认P2-1残留CLOSED、无新具体发现，原P2-2/P3关闭保持；
独审完整50方法/0skip/1.779894秒/exit0，窄计数7方法另记。
初始B、第一轮修正、计数修正、最终复审分别以
`13dd120`/`fe4cf4d`/`8f75a4b`/`6db33bf`合入，既有失败报告原文保留。
root新增固定suite `daemon-fixture-transport`，
`make test-carla-daemon-fixture-transport`实际50方法/0skip/1.802秒/exit0；
`make carla-daemon-fixture-transport-plan`最终exit0/PLAN_ONLY、全部权限false。
计划入口首次因root使用`-I`移除脚本目录而make exit2/Python exit1，
仅改Makefile为`-E -B -S`后通过，没有改已审module或把失败回填成功。

本阶段关闭的是有限SYNTHETIC准备协议的三发现，不是T7.5或真实daemon语义。
下一任务`ctx_2b3233b486f6`只编写实际采集adapter的具体分阶段实现边界，
列streaming/子进程回收、held-fd来源、发布/磁盘与接线测试；
新增原源/系统来源读取0B，不写代码或执行P/F。计划须独审后再实施具体代码，
不因B通过打开pin或重跑production。主验收仍5关闭/16开放。

实际adapter作者[待审方案](carla-daemon-local-adapter-plan-20261205.md)
`fbeea37`以`c062000`保存，33856B/
12105ab1ba68da991bda418f6d5c296487ef42aec19ebe80e27a0f9d95d9e7d5。
方案提出L0纯内存记录/预算/deadline，L1文件身份与发布，
L2固定child/socket传输，L3流程接线；P/F各自仍是后续独立阶段。
作者只做5本地链接/19commands/预算算术及空白检查，无测试或真实探测。
原审查者任务`ctx_3e6420aaf70d`静态审查协议、预算与失败边界，
只新增独审报告；当前L0也未派发，不将保存待审方案当作实施许可。

计划[静态独审](carla-daemon-local-adapter-plan-independent-review-20261205.md)
`19a9bc9`以`4e76d21`保存：P2是L0只内存却只有raw文件引用、没有显式正文输入，
会导致无法独立重放或误入文件读取；P3是双device没有明确共用阶段free-loss额度。
原作者任务`ctx_11b6dceb1b12`只修计划：补有界data-only正文mapping与无I/O校验，
固定同device去重、不同device正损失checked-add共用P8MiB/F64MiB、
各device独立满足reserve。未运行任何测试/checker或真实磁盘操作。
两发现尚未独立关闭，L0-L3均未实施，主验收计数不变。

作者计划修订`2e9fef8`以`ce33b73`保存为待审版本，
45671B/356f546c0baee1e4aa12fa0414ab64066a83b098ac06150c83cb31c6b357f67d。
明确L0四输入：receipt bytes、固定ref tuple、精确dict[str,bytes]、
固定profile enum；缺正文只能内存拒绝，实际文件身份归L1/L3。
双device按st_dev去重、各自reserve，共同checked-add正loss，
对唯一P8MiB/F64MiB比较；静态拒绝向量/合法边界及6本地链接通过。
原审查者复审`ctx_c4f520149dbd`进行中，只有文档/静态检查，
P2/P3仍待独立关闭，L0代码尚未派发。

方案[定点复审](carla-daemon-local-adapter-plan-independent-rereview-20261205.md)
`c16448d`以`f3b0be1`保存，确认原P2/P3在计划层面CLOSED、无新具体发现。
只有静态契约/六个整数向量核对，未运行tests/checkers，不是L0实现证据。
root现已明确派发纯内存L0任务`ctx_08512b6b1f16`：
仅新增`daemon_local_records.py`、对应测试和实现报告，
交付固定schema/显式正文codec、预算reservation、deadline整数值与两device算术。
192KiB及P8/F16尾部提案仍需代码给最坏byte/entry表并独审；
L0不访问文件/时钟/环境/limits/child/socket，L1-L3另派发。
当前只有任务启动，不算通过或主验收关闭；仍5关闭/16开放。

L0作者现已交付`dd7fc38`，仅新增records module/tests/实现报告三文件，
实际实现四输入正文codec、budget reservation/probe、显式整数deadline及两device算术。
作者最终完整一次42方法/0skip/0failure/error/exit0：
unittest0.087秒、含import的wrapper0.161秒；两个定点运行另记，不相加。
七类tail提出每行1280B、合计9088B封顶与82正文F receipt43500B例子，
这些都是作者实现证据，尚未独立确认。
root派两路独审：`ctx_7583e18fa7f4`/`task_6fdd54f37b63`核codec/正文重放，
并只跑一次完整42；`ctx_58c79d73067a`/`task_ac8fd2d88fd6`核预算/
probe/tail/deadline/device/no-I/O，只做独立窄反例，不重复完整套件。
两路各交独立报告，候选暂不合入，L1-L3与实际P/F/production/runtime仍未授权。

L0两路独审现已完成，均不建议原候选合入，合计四P2/一P3：

- [codec独审](carla-daemon-local-records-independent-review-20261205.md)
  `d88a02d`以`3f063b5`保存：P2-1已明确fail的HEAD漂移仍不能编码失败packet；
  P2-2 CONTROLLER尾部可与同包P5原PID/退出矛盾；P3 SOURCE=DRIFT仍返回UNVERIFIED。
  完整42方法通过，但独立6反例为3PASS/2FAIL/1ERROR、exit1，失败原样保留。
- [预算独审](carla-daemon-local-records-budget-independent-review-20261205.md)
  `bc4a104`以`7ad6b38`保存：P2-B1两份单独合法的manifest共513行后无法封装失败；
  P2-B2有效源行未加入共同normal/logical额度，512源行加504正常记录仍被接受。
  定点13方法通过包含两缺陷的成功复现，不是修正已通过，未重跑完整42。

原作者修正任务`ctx_cd4ceb947664`已收到两路发现，限定L0 module/tests与新修正报告；
必须保留已commit原始bytes/真实计数、独立重放失败状态、绑定重复事实，
统一有效源行与事件/永久容量/收尾额度，不能删数据或扩预算绕过。
五发现待原审查者分别复核，未合入L0或推进L1-L3；主验收仍5关闭/16开放。

五项修正现以`c951cd9`交付，仅改L0 module/tests、新增修正报告，schema明确v2；
HEAD漂移可封装失败、CONTROLLER绑定原事实、tail失败独立派生，
源行与normal额度共用账，超额行只作保留原文的拒绝诊断，不冒称有效准入。
作者首5触发为3FAIL/2ERROR/raw1，修后12定点通过；
最终新模块仅一次56方法/0skip/suite0.330909秒/wrapper0.410000秒/raw0，分别保留。
513源行保留27182B、正常容量502/拒绝11；新包络P17419/F60831B，
正常P控制4701→4800B的格式变化与旧full-F例子变化均有解释，不重写历史。
原两位审查者复审任务`ctx_00038c22ec9c`/`task_bc66dcb81b7b`及
`ctx_4d4dff12b7df`/`task_efaba9b0095d`已派发，codec负责唯一完整56，
预算只做窄反例和新包络核对。五发现仍待独立关闭，当前不合入或推进真实阶段。

## 保全与记录

ORIGINAL、旧build003和已使用E5输入不修改、不重封、不重试。
GPU/CARLA运行仍暂停；本轮作者只做已批准的源码和有界CPU验证。
真实准备/编译/链接也须先满足工具和输入前提，不因为本页存在就直接运行。
沿用既有限额，不自动下载、安装、修改驱动或系统。

每次记录区分：方案、代码交付、独审、CPU通过、实际编译、实际链接、实际运行。
任务启动或测试方法数不代替任何后续层级的证据。

总览：[剩余TODO](carla-remaining-todo-20261205.md)；
具体边界：[实现契约](carla-remaining-implementation-contract-20261205.md)；
学习说明：[接线学习记录](carla-ue-compute-wiring-learning-20261205.md)。
