# CARLA Bridge 能力补齐计划

记录日期：2026-12-05。
起点 `b27147c`：三阶段清理与producer证据已合入，完整兼容374项通过；
callback修复已经独立审查，无正确性阻塞，已以 `c61a918`、`0da43ec` 合入。
真实跨线程引擎bridge仍未接入，GPU/CARLA验收暂停。

## 当前剩余待办

用户新要求的[完整实现TODO、依赖与多agent分工](carla-full-completion-todo-20261205.md)
覆盖全部16项开放验收及CARLA端到端功能矩阵；后续按这份总图推进。

最新可勾选清单见 [剩余 TODO](carla-remaining-todo-20261205.md)。
E5 已结束：新准备通过，真实 NoLink 因 `FTCHARToANSI` 未定义失败，
UBT/task/container 退出均为 6，未 OOM；宿主 CLI exit 1，来源/封存保全与清理通过。
[完整执行报告](carla-ue-compile-execution-20261205.md) 已以 `a837596` 合入。
本次 T1/T2 通过，T6 归档完成，T7.1/T7.3 代码与组合门槛现也关闭；
21 项中仍有 16 项开放。T3/T4/T5 不能因保留了一份失败报告而关闭。
旧 `866f4c4` 的已使用副本不再重封、修复或重建，也不认证当前新源码。

资源 lease/wake、引用尾部与 cache/flush drain 以 `d6797bc` 合入，
独审 `5345dba` 无具体发现并完成最终输入直接验证。
资源集成时完整兼容 466 项通过、无 skip，111.293 秒；
再合入 callback 转换修正及 setup 回归后，该阶段完整兼容
**471 项通过、无 skip，112.501 秒**。不与作者/独审重复运行相加。
InitGPU 首批代码复审合入后，最新 `make test-carla-compat` 实际
**483 项通过、无 skip，130.378 秒**，包含两个新模块和全部旧模块。
本次C/meta集成组合实际492项通过、无skip、197.021秒；
构建链460项通过、无skip、130.733秒。B随后聚焦6项通过/9.055秒，分别记账。
T9准备代码集成后，新独立入口28项通过、无skip、3.622秒，不与旧组合相加。
测试隔离修正后最终T9独立29项/3.617秒，metadata独立16项/4.572秒均无skip，
同样分别记账；旧28保留历史，不与新29相加。
纯A离线fixture新入口21方法/0skip/0.295秒，独立结果，不代表新增真实场景通过。
首批线程修正 `42f37f7`、`188421a` 及首 include `f5993ac` 保留。
全部提案仍 default-off、UNAPPLIED，最终同版本 UE compile/link 尚未通过。

本轮复用既有工作区，当前状态如下：

| 工作 | 当前任务 | 状态 |
| --- | --- | --- |
| T7 工具/链接与独审修正 | L0候选 `dd7fc38`，codec/预算独审 `ctx_7583e18fa7f4` / `ctx_58c79d73067a` | 作者42项纯内存通过、待双路独审，候选未合入；L1-L3及真实P/F/production未获准 |
| T5 实际 callback 转换错误 | 实现 `1b0f429`，独审 `1c46440` | StringCast 修正及 setup 回归已合入；最终新 cohort 实际编译仍待完成 |
| T8.4 InitGPU/bootstrap/分阶段清理 | 最终实现 `0453bfb`，复审 `e2d0b3d` | 首批生命周期代码已合入，原P2独立复审关闭；整项T8.4及最终引擎验证仍开放 |
| T8入口/bootstrap | native `7e70edc`、修正 `ae7f863`、复审 `678ef8d` 已合入 | P3独立关闭，主目录9项mock通过；SOURCE_NATIVE_PARTIAL，原7方法证据保留，真实UE/consumer仍开放 |
| T8跨模块/回调前提 | C实现 `98a2e31`、复审 `bd0abd4` | 模式P2关闭，主线host组合492通过；最终UE安装/宏/ABI仍未通过 |
| T9.1默认关闭验收入口 | 产品实现/独审与测试隔离组合独审 `98f33ce` 已合入 | 产品五触发/测试污染触发关闭，独立入口29项通过；真实版本/地图/服务端/cohort未绑定 |

完整初始化、真实 callback/extended-scope、未知 producer/getter/graphics、
最终工具与源码 cohort、实际链接仍开放。文件归属及验收见
[剩余实现契约](carla-remaining-implementation-contract-20261205.md)。
GPU/CARLA T9 的真实运行保持暂停。

## 可交付能力

| 项目 | 实现内容 | 状态 |
| --- | --- | --- |
| B收尾 | StringCast 修正与 setup 回归经独审合入，CPU通过；新 UE 输入实际编译待验证 | INTEGRATED_CPU_VERIFIED |
| G外部寿命与父任务 | 已审资源及Construction合入，同一State/队列；最新完整兼容483项通过，覆盖仍PARTIAL | INTEGRATED_PARTIAL |
| W专用线程服务 | 已审查版本及 Linux pthread 启动/join 修正已合入；新 cohort 尚待引擎编译链接 | INTEGRATED_CPU_VERIFIED |
| V真实类型适配 | 独立审查及最终14项依赖复验通过，以`7bab766`、`8ae3a7c`合入 | INTEGRATED_CPU_VERIFIED |
| H真实UE协议接合 | 两路审查通过，以`1cf41a5`、`866f4c4`合入接线提案与验证整理；完整UE未构建/应用 | INTEGRATED_PROPOSED |
| T7受控链接流程 | schema3/private/link/失败保留代码与修正复审已合入，相关409项通过；实际工具及链接未通过 | INTEGRATED_PROTOCOL_VERIFIED |
| I集成与审查 | C++兼容483项、构建流程409项分别通过、无skip；入口及学习记录已补齐，不累加方法数 | CHECKPOINT_COMPLETE |
| E完整引擎接入 | 实际编译因 VulkanDebug.cpp 的未知 FTCHARToANSI 类型 exit6；报告已合入，原始来源/封存/清理通过，修正后的新 cohort 待实际验证 | REAL_COMPILE_FAILED_PRESERVED |
| F运行验收 | GPU A/B/A和CARLA RPC/tick/传感器/退出 | PAUSED |

本轮交付真实可复用C++组件与调用适配，不用新的独立模拟队列替代实际接合。
CPU验证可以运行真实线程和真实类型，但注入的driver/backend仍是假实现，
不加载驱动、不称为GPU成功。UE提案仍未应用且保持启用分支编译阻断。

## 关键验收

G的保护必须早于读取原始对象指针/虚表，物理删除也遵守同一外部控制。
已经接受的父任务在关闭登记后保留许可到执行、结果处理和外层清理完成；
不能在RHIExit开头先退休内部owner而拒绝排队父任务。发布身份、拒绝、
未消费/异常遗弃及关闭失败不得伪装成对象已安全删除。具体真实请求入口
和未穷尽的应用/插件范围仍要列明，不能凭组件接口声称全程序安全。

W只维护一份队列/完成实现；既有mock转为调用该核心或直接扩展同一实现，
保留17场景契约与runner源码快照完整性。worker使用一次授权的backend决定，
完成前不得释放借用对象；原调用方负责消费与发布。关闭等待外层token并join
后才允许三阶段清理。禁止detach、超时强制返回、worker递归fallback或重试。

V不重写VulkanABI，不把真实handle无条件强转成mock数字。使用已有本地头，
不链接或解析Vulkan动态库。实际输入校验、快照移动重绑、原allocator/cache/
flags/subgroup/entry及VkResult/输出handle精确保留须由编译与负测验证。
worker执行原wrapper完整body前不得持有其诊断锁，真实callbacks仍有未决前提。

## 分工与执行边界

G独占新增外部控制组件/父任务提案/测试；W独占已有bridge执行核心和其新
owner接合API、必要的runner快照适配；V独占新增真实类型适配层/测试；
B作者只整理自己已交付的文件。共享接口变动先发协调消息，不互相编辑。
协调者负责Makefile、总计划、历史/学习入口和最后组合。

原始UE、CARLA和已使用build003副本保持只读，不重签或修复历史清单。
补丁仅在临时选定文件副本应用。允许有界本机GCC CPU编译/运行，沿用
2 affinity CPU、1GiB AS、core0及CPU/wall/file限制，保留更紧继承限额。
本轮不运行引擎预处理/构建、Docker、Craft、Vulkan/驱动/GPU、网络安装或
系统修改；完整引擎构建须先形成可复核的新输入和明确接入条件。

每项实际运行、失败、修正、skip和范围分别记录。独立审查后合并，合入前
CPU通过不改变profile/runtime false，未实现项不自动勾选完成。

## 实际启动与审查依据

callback独立审查 `ctx_b530c9b4f3be` 回执 `msg_e6828c8511eb` 无具体正确性
阻塞；9项定向测试、7个canonical及8个真实选定callback场景通过、无skip。
24份源码/592656字节/59个区间身份经复核，传递sink未知项保留。格式整理
不得改变实际应用后的源字节、默认分支或启用阻断。

计划以 `c48f4a7` 提交后，以下3项并行派发均返回ready：

| 项目 | Dispatch | 工作树 |
| --- | --- | --- |
| B收尾 | `ctx_9141dc38c323` | `/home/my/orca/workspaces/my-ad/carla-callback-state` |
| G | `ctx_3ec99ee0f783` | `/home/my/orca/workspaces/my-ad/carla-parent-admission` |
| W | `ctx_7d9ae177e7a4` | `/home/my/orca/workspaces/my-ad/carla-compute-worker` |

Run仍为 `run_078db6d5540a`。V在B收尾释放并发槽后启动，协调者先确认W
服务接口以避免写出第二份队列；这不是把V默认为已实现。所有交付独立review
后合入，上一轮374项是历史检查点，不提前声称覆盖本轮未交付代码。

## W 向 V 提供的接口方向

W通过 `msg_036196879173` 回报正在稳定如下接口，尚未交付或验证：

```text
Service<Snapshot, Backend, Classifier>
Backend(const Snapshot&) noexcept -> BackendReply<ExactResult>
Classifier(const ExactResult&) noexcept -> Healthy / Poison / Fatal
bind caller-retained owner Token -> Permit
submit(Permit&, Snapshot&&) -> Ticket -> consume()
fallback(Permit&, snapshot 或原调用方 callable)
```

Snapshot与ExactResult保留其实际C++类型；service不包含Vulkan。V可以传递
真实VkDevice/cache/module/layout及VkResult/VkPipeline，无须将它们改成
mock数字或增加另一条队列。Permit必须在输入捕获之前绑定，owner token
保留到结果消费/发布和调用方清理结束。

V的具体实现规格已准备；随后W以 `msg_1e8d873279ed` 确认实际头文件可读：
`/home/my/orca/workspaces/my-ad/carla-compute-worker/scripts/carla/carla_compute_worker.h`。
`Service::Permit(service, token)` 在first_access后、capture前构造；结果
发布/清理后调用 `permit.finish()`，Permit先于原Token析构。取消任务必须
先consume Cancelled再fallback，不在handoff期间修改/移动Token。
关闭API为 `shutdown_and_retire(gate)`，先join/排空permit再退休Gate；
外部父任务关闭/排空仍是它的先决条件。该头文件仍是worker未提交代码，
不是独立审查通过的API。

## B收尾完成与V实际启动

B收尾 `7819213` 确认原/新patch实际生成的源文件完全相同：172268字节，
SHA256 `2f88db81da10bcee141be23183de4ddccc0dc4d4bb038b6daf24f98001ff233f`；
五份语义代码不变。22项集中测试通过、无skip，默认规则的工作/暂存/提交
空白检查均通过，没有排除patch或更改仓库策略。原始执行和格式失败历史保留。
协调者将原实现/整理分别以 `c61a918`、`0da43ec` 合入。

V以 `ctx_218dc7949294` 实际启动，工作树为
`/home/my/orca/workspaces/my-ad/carla-vulkan-compute-adapter`，已通过
`msg_5c35e8612793` 收到W实际接口说明，W也收到V启动消息 `msg_7ae1a2eb6222`。
最终集成编译使用实际canonical服务，不写另一份队列。G、W、V均在进行，
其未交付代码不提前计入测试或真实能力验收。

主工作区 `make carla-callback-state-check` 已实际通过，仍为
UNAPPLIED/UNBUILT/bridge NOT_IMPLEMENTED；集中套件已接入Makefile。
文件说明与边界见[callback学习记录](carla-callback-state-learning-20261205.md)。

## B 主工作区验收

实际执行：

```text
make carla-callback-state-check
  CALLBACK_STATE_PATCH_CHECK_PASS, 1 source / 169810 B
make test-carla-compat
  Ran 396 tests in 37.629s
  OK, 0 skipped
make -n test-carla-callback-state
  命令接线正确；dry run，不算另一次测试执行
```

协调者另外独立比较旧/新patch临时应用结果，172268字节及hash完全一致，
五份语义代码与原已审查提交字节一致；24份sink源码/592656字节hash及59个
区间位置匹配，no-follow/final drift核对通过，原始源码不变。
收据区间是位置而非区间hash证书；该核对不升级成完整callback安全证明。
53个本地文档链接、默认规则空白检查通过。

396项包含B的22项和已有374项，不与worker/reviewer重复运行累加。G/W/V
尚未合入的代码不计入该结果，仍未应用引擎补丁、编译UE或启动GPU/CARLA。

## G/V交付与协议接合缺口

V以 `09a2353a4e5523a21449632b05fa6d7d39e326be` 交付四个新文件，真实类型
快照保留VkDevice/cache/module/layout、完整wrapper指针和VkResult/VkPipeline，
使用11份本地声明头共1088432字节。14项有界测试通过、无skip，使用实际W
服务，没有测试替代队列或驱动调用。原型中 `submit` 实际按值接收Snapshot，
预接受拒绝可能消耗已移动快照，因此原输入仍存活时以 `fallback_with` 执行
原调用方路径，不误用已移动对象。

V的最后一次通过绑定W头19107字节、SHA256
`4e59542ad50f1b40548d0f5419c3eea5befadb3388c4fbe0aa93fbd143c6be14`；
owner头19128字节、`f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72`。
W当时未提交/未独立审查。W随后回报服务API未变，但队列内部线程身份与
self-join保护更新为19206字节、
`827dac549912173a75e100d88393bbe8eaa6834bd81d64a80b61d316ec0a065b`。
必须在W最终提交后复跑依赖验证，不能把此前14项通过追认到新字节。

V还明确定位实际UE接线冲突：A提案在wrapper前执行Token的commit，
W要求capture前构造caller Permit并由服务负责commit/returned。现有wrapper
没有Permit参数，也未接每owner服务的构造/关闭或真实服务线程identity旁路。
协调者以 `msg_78032971950f` 明确本次只接受真实类型适配交付，实际UE
wrapper/context接合仍DEFERRED/NOT_RUN；后续H必须统一提交责任和同步范围，
不能用重复commit、调用方布尔旁路或丢弃Token保护伪装成完整接入。
此区别已以 `msg_a4650c93e95f` 同步W，原始提案启用阻断保持。

G以 `5e4210642006ab784aedbbafcfa79def58d1ddf3` 交付七文件，控制器明确
接收单个对象的独占所有权，父任务许可在读取对象前取得；关闭新登记后，
先等待已接受但尚未完成调度/缓存登记的producer，再运行既有PSO排空，
之后等待执行/消费/外层作用域释放，再授权实际删除。worker回报26项测试
通过、无skip，三份原始源码/251903字节身份与应用检查通过，累计原始读取
含复读9470317字节。全程序producer、返回引用、直接getter、部分初始化和
真实inner worker join仍未闭合，补丁格式的既有空白例外也须收尾。

两项独立审查已实际返回ready：

| 项目 | Review dispatch | 作者工作树 |
| --- | --- | --- |
| V | `ctx_16fb35561dcc` | `/home/my/orca/workspaces/my-ad/carla-vulkan-compute-adapter` |
| G | `ctx_889d5b3f5bf9` | `/home/my/orca/workspaces/my-ad/carla-parent-admission` |

当前没有合入G/V，也没有宣称W或H完成；GPU/CARLA与完整引擎构建状态不变。

## W最终交付与V复验

W以 `ac02d5b10a2026e81a59102a92be8a36b8f53fe9` 交付九文件，一份提取的
queue/completion同时供旧facade和新 `Service/Permit` 使用，runner显式快照
两份新增canonical依赖，不从工作树外漏用头文件。worker回报90项有界
unittest方法通过、无skip；旧CLI仍17场景、23次fake backend、5次fallback。
最终W头19206字节和owner头19128字节hash与上节最新回报一致，owner未改动。
本轮尚未合入W，实际无异常线程启动失败仍可能终止的限制保留，不以注入
启动失败通过冒充该平台恢复能力。

V独立审查 `ctx_16fb35561dcc` 回执 `msg_0ebccd5b80c0` 未发现具体正确性
问题；10项定向依赖测试、8个场景及依赖/ELF检查通过、无skip，验证前后
W/owner字节稳定匹配最终hash。当时W仍是可变输入，因此这不是W完整审查，
也不代替最终提交后的整套V复验。

协调者收到W提交后，已启动：

| 项目 | Dispatch | 验收范围 |
| --- | --- | --- |
| W独立审查 | `ctx_476e4c094cd9` | 完整队列、Token交接、完成/取消/abandon、join及旧runner快照行为 |
| V最终依赖复验 | `ctx_965784a09751` | 对已提交W `ac02d5b` 全部14项重跑，记录实际hash和结果 |

G审查仍在进行，G/W/V均未合入主工作区。H仍等待审查与依赖结果，不绕过
此前记录的Token/wrapper接合冲突，不删除原始提案的启用编译阻断。

V复验随后以回执 `msg_7bb31380fc6d` 返回：全部14项通过、无skip，2.969秒。
记录提交为 `741ec46eef177d41c21fb7ace13dfe8b0e802b81`，只追加实施报告，
适配头和测试仍与已审查 `09a2353` 相同。复验前后W HEAD/干净状态均匹配
`ac02d5b`，W/owner头字节及Git blob身份相同，11份Vulkan头与两次编译依赖
闭包不变。协调者已核对该提交只改报告及空白检查通过，没有重复运行测试；
以 `msg_bbb2ac5e4037` 同步W reviewer，未将依赖复验视作W内部审查通过。

V的最终依赖条件已经补齐，主分支完整兼容仍是此前396项检查点。G/W独立
审查尚未返回，三项未合入，H实际UE接合继续等待；运行与启用状态不变。

## W 首轮审查要求修正

W独立review `ctx_476e4c094cd9` 回执 `msg_3964af307686` 返回两项：

- P2：旧 `Bridge::shutdown()` 在取得自身shutdown mutex之前只检查backend
  执行中状态；真实worker线程退出时的TLS析构回调可能再调用同一Bridge，
  堵在控制线程持有的外层mutex，而控制线程正join该worker。reviewer有界
  复现进入回调后命中原10秒wall限额，未返回。修正应在外层加锁前也检查
  共用core的真实worker线程身份，补实际legacy TLS退出回归。该边界在提取
  前也存在，不能称作已证明的新typed Service回归。
- P3：旧runner集成测试遇到必需canonical头文件缺失时执行SkipTest。
  缺实现必须失败；补两个头各自缺失的负测，不能删除真实输入来模拟。

reviewer另外8项定向方法、11个服务场景通过、无skip，包括实际nothrow分配
失败、abandon保留、snapshot-only旧17场景与资源限制检查；这些成功不能
覆盖上述明确失败条件。W/owner身份与已提交字节匹配，无原始引擎/运行修改。

两项已交回作者 `ctx_05813910159e`，修正与复审完成前W不合入。若共用core/
owner字节未变，保留V的精确依赖证据；一旦变化需再复验，不自动追认。
G审查仍待回报，H和运行启用继续等待，不把90项历史通过当作本轮完成。

## G 独立审查与格式收尾

G审查 `ctx_889d5b3f5bf9` 回执 `msg_9f32f6d5453e` 未发现单槽控制器及
选定compute范围内的具体正确性阻塞；核对独占接收/精确删除、身份与代次、
sticky失败、共享父任务scope、PSO shutdown前调度登记排空及删除前执行/
结果/成员清理排空。`cleanup_complete(true)`仍以前提中的inner清理和真实
worker join为条件，不把void Shutdown返回当成这些条件的独立证明。

reviewer实际26项方法通过、无skip（8.846秒），含21个canonical场景、
22种hook负测、选定真实片段配合fake类型的编译及预期enabled-error。
原始四份选定文件去重261476字节，累计核对含复读2184276字节，原始写入/
完整引擎/驱动运行均无。

仅剩已知补丁artifact空白格式，已派作者 `ctx_a097090826f8`：在三个临时
选定副本中验证新/旧patch应用后的完整字节相同，保留语义代码，再用仓库
默认规则通过空白检查，不使用排除路径或更改策略。G尚未合入，W仍修正中，
原始runtime/profile false和全producer/返回引用/直接getter/部分初始化
未决条件保持。

## W修正交付与G表示方式核对

W以 `55fb5bcc1a462f651549af1340e4d6a858b56418` 交付五文件修正：legacy
shutdown在外层mutex之前检查真实worker身份，probe补实际TLS退出回调正常
返回及join/资源清理顺序；必需源码缺失改为失败，并分别验证两个canonical
头缺失不能成为SkipTest。worker记录先失败后通过的回归，最终93项方法通过、
无skip（37.644秒），实际旧CLI保持17场景/23次backend/5次fallback。

typed Service/core和owner头仍与V最终复验字节一致，无新增依赖；协调者已
核对五文件差异与默认空白检查。原reviewer复审 `ctx_ab7b2e7c3168` 已启动，
尚未认定问题关闭或合入，不能将作者自检替代复审。

G作者回报尚未更改仓库文件：构造函数附近原始tab/行尾空白限制纯文本hunk
的干净context。协调者以回复 `msg_214fec8838be` 允许仅在临时选定副本研究
紧凑Git binary delta表示，必须沿用默认apply和未弱化checker、三文件应用
结果完整字节/hash一致、默认空白检查通过。禁止完整UE源码literal payload、
源码重排、仓库空白策略修改或无限扩大研究；若表示不满足这些条件，先回报
具体失败项。G语义审查结论不因格式实验升级成完整引擎或运行证明。

## W复审、G格式及主工作区集成

W复审 `ctx_ab7b2e7c3168` 回执 `msg_e60363e6b3e4` 确认P2/P3解决、无新
具体问题。实际5项定向方法通过、无skip：真实legacy TLS退出、两个缺头
负测、snapshot-only旧17场景及canonical依赖回归。保留原93项作者验证，
不将两次运行相加。core/API与owner字节未变，V最终14项依赖证明仍适用。

G以 `642e7528ebf59c0068b764486887b1456c82ac7f` 只整理patch和报告，
五份语义代码不变；默认空白检查、未更改checker及11项集中方法通过、无skip。
9388字节artifact的PSC段2230字节，只含delta3384和delta419，无literal；
full-index绑定精确原/新内容。协调者在两个独立临时副本再次应用新旧patch，
三份完整源字节及下列身份全部相同，原始源码/identity无漂移：

| 应用结果 | 字节 | SHA256 |
| --- | ---: | --- |
| DynamicRHI.h | 69443 | `7900e6cb299b09885c3e712396fb4c9f2ae2d92f542cb4c0f0be5e7a6bceab52` |
| DynamicRHI.cpp | 36481 | `2fa2436c2d3cdf5aff6a98813ca00b1a7d7c71102e136de3d89bd8f5b6a1e609` |
| PipelineStateCache.cpp | 153450 | `dac17977dbc1c2f8ab9b73e88cde21c7e0a8de9db729d3379119ff7b54a5d147` |

G/W/V共六个worker提交已分别以表内主线commit合入。协调者新增
`make test-carla-compute-worker`、`make test-carla-vulkan-adapter`、
`make test-carla-parent-admission`、`make carla-parent-admission-check`，
并纳入完整兼容入口；该入口和V集中命令清除作者worktree的include覆盖变量，
实际使用主仓库的共用W/owner头。

实际执行：

```text
make test-carla-compat          # W/V合入后
  Ran 421 tests in 56.951s
  OK, 0 skipped
make carla-parent-admission-check
  PARENT_ADMISSION_PATCH_CHECK_PASS, 3 files / 251903 B
  coverage=PARTIAL, UNAPPLIED/UNBUILT, profile/runtime false
make test-carla-compat          # 随后新增G
  Ran 432 tests in 61.712s
  OK, 0 skipped
```

432项包含此前396项、W提取/修正新增11项、V14项、G11项；不与作者93项、
V复验14项或reviewer检查重复累加。此前421项保留为中间检查点，新增G后
才再次运行完整入口。原生负测的预期拒绝/abandon超时包含在方法验收内，
不是引擎运行或库恢复通过。TSAN未运行，原资源界限不变。

学习与文件说明见[worker/Vulkan学习记录](carla-worker-vulkan-learning-20261205.md)。
H具备已审查的组件依赖，接下来实现真正UE调用边界的接线；当前仍没有
应用引擎补丁、运行UE/CARLA/Vulkan/驱动/GPU或重建已封存build003。

## H实际派发

检查点及学习记录以 `3209de9` 提交并推送后，H在明确的 `main` 基础上建立
独立子工作树，派发返回ready：

```text
dispatch: ctx_0f96ff31c897
task: task_96192d59aae0
workspace: /home/my/orca/workspaces/my-ad/carla-ue-worker-wiring
```

H负责真实六文件提案中的Permit显式传递、原wrapper body的单次执行、
每owner服务构造/关闭、join先于三阶段清理；继续默认关闭并保留启用#error。
不另造队列或修改G/B语义。若确需增加W只读线程身份访问器，必须单独说明、
测试并在主工作区重跑依赖，不能沿用变更前的字节证明。交付后再独立审查。
这次派发不表示H实现或完整引擎编译已经完成。

## H交付与两路独立审查

H以 `64a28936b34e4d6f1f46d3b55c071f956357dfe1` 交付九文件：真实六文件
提案构造每owner Context、显式传递包含W Permit的Call、在wrapper任何锁
之前捕获和交接；仅W负责commit/returned，原输入fallback仍在caller执行。
私有Execution验证确切Body/context及真实服务线程身份，body保持原完整
分支/诊断/dispatch，Call析构在返回构造和后续局部清理后完成Permit。
关闭先join/排空，再进入既有owner三阶段清理。补丁仍未应用/未编译，默认
关闭和启用#error保留，不把该提案写成已运行的engine bridge。

唯一W API变化是只读 `Service::on_worker_thread() const noexcept` 委托已有
core typed TLS。新W头19284字节，SHA256
`e3f95ac8f2bb29206548935af32382171ed0835009104233be2ff4c324e5a619`；
H共用头6210字节、`296f67af924f03f1da275fa21482b0ae47d4a2c921f052bb03ba8944c18cd90b`，
owner头未变。作者实际93项H/owner/W/V/G定向方法通过、无skip（48.143秒），
包含全部V14项对新头的重跑，不能沿用旧19206字节的验证替代它。
测试含实际临时补丁的完整wrapper和选定manager函数配合小型shim执行；
实际CreateFromShader只提取调用/Record/containment，整个Shutdown TU、
UE类型/头、完整宏和真实callback sink没有编译或运行。

两路review分别启动：

| 范围 | Dispatch | 当前结果 |
| --- | --- | --- |
| canonical接线、Permit/Execution/线程/寿命 | `ctx_d106e3a2b53b` | 回执`msg_663550374b63`无具体正确性问题；9项定向方法通过、无skip |
| 真实UE源码构造/析构、提案与G/B/H组合 | `ctx_4cea950dafc1` | 回执`msg_e8a1ace8abc6`无具体阻塞；14项方法通过、无skip；一处flags记录细节待整理 |

第一路核对精确H/W及V/G/owner字节前后一致、一次执行和结果/原输入回退、
真实父任务/发布scope、join先于清理及可执行负测；不代替第二路真实源码
审查。H尚未合入，主线432项是此前G/W/V检查点。实际完整UE/宏/构建、
callback锁序、全producer/ref/directgetter/部分初始化和GPU/CARLA仍未验收。

## H源码审查及下一步编译准备

第二路review确认Context构造早于CreateInstance/SelectDevice，析构时更早
声明的Gate仍存活；同一Call覆盖两个manager分支和返回/局部清理，W独占
服务路径commit/returned；去掉首条授权检查后完整原wrapper body相同。
join先于owner退休及全部三阶段清理，Context保留到Device/instance回调后。
实际14项方法通过、无skip（7.401秒），包含选定真实片段、fatal/锁/缺Permit
负测、owner-only/default路径、启用#error及两种顺序十文件组合。
六份原始身份和dirty Pipeline/final drift保持；21份去重原始输入1867496字节，
累计定点读取6934772字节，未执行完整UE编译或任何驱动运行。

仅一处非阻塞P3：guard-only预期编译失败命令只带C++17，没有报告统一声称
的NDEBUG/no-exceptions/no-RTTI flags。reviewer已用完整flags独立确认#error
拒绝；作者以 `ctx_77f5a991c2c9` 对齐命令和历史说明，不改变canonical代码、
W API或提案。完成后协调者核对最小差异并执行主线集成，不要求重复做整套
独立语义审查。

E编译准备以 `ctx_a8506973d4aa` 在
`/home/my/orca/workspaces/my-ad/carla-ue-compile-plan` 启动。当前只读现有
prepare/build工具、契约、目标规则和已审查输入，提出最小下一步实现方案；
明确target-wide宏/公开类布局、canonical头安装、不可重用build003已使用副本、
新输入/overlay清单和compile-only guard处理。未复制源码、启动Docker、
调用UBT/UHT或实际编译。该agent的API自动重连状态不视为任务失败或停止，
不另起重复worker。编译验证与runtime callback安全证据分别记录，不能为了
编译把未知运行条件写成通过，也不把默认关闭路径编译当作启用路径证据。

## H整理完成与主工作区验证

H作者以 `268c8b099868b9a3888977c54a36bdbb1bc0c818` 只修改guard-only负测
flags和报告，使用BUILD_FLAGS及no-exceptions/no-RTTI/no-elide-constructor。
实际7项源码方法通过、无skip（6.440秒）；其余七份H代码/提案和owner头
与原审查字节相同。协调者核对最小两文件差异后，将实现/整理分别以
`1cf41a5`、`866f4c4` 合入，不再重复独立语义审查。

新增 `make test-carla-ue-compute-context`，H的8项canonical及7项源码方法
加入完整兼容入口。实际主工作区运行：

```text
make carla-owner-adapter-check
  OWNER_ADAPTER_PATCH_CHECK_PASS, 6 original sources / 357351 B
  UNAPPLIED/UNBUILT, bridge NOT_IMPLEMENTED, profile/runtime false
make test-carla-compat
  Ran 447 tests in 81.892s
  OK, 0 skipped
make -n test-carla-ue-compute-context
  命令展开正确；dry run不计另一次测试执行
```

447项是此前432项加H15项，不与作者93项或两路review重复相加。全部V14项
确实对主仓库新W19284字节重跑，H/W/owner实际hash与前文审查身份一致。
G/B/H默认apply组合、真实选定wrapper/manager片段配shim以及guard负测均
包含在结果内，整个UE翻译单元、ABI/include/宏配置和真实callback sink仍未
编译或执行。原始UE、已使用build003副本、stage和旧收据不变。

入门与文件用途见[H接线学习记录](carla-ue-compute-wiring-learning-20261205.md)，
完整源码身份和审查见[实施报告](carla-ue-compute-wiring-20261205.md)。
E下一步仍只读制定隔离编译方案，真实引擎/GPU/CARLA尚未运行。

## E 编译验证实现起点

本次更新日期为 2026-12-04，America/Los_Angeles；前文与固定 profile 名称沿用
Tokyo 的 2026-12-05。E 作者方案已返回并以 `5433adf` 合入：
[真实 UE 编译方案](carla-ue-compile-only-plan-20261205.md)。
当前工作区无真实副本准备、Docker 或引擎编译的新执行结果。

[实现接口与待办](carla-ue-compile-only-implementation-contract-20261204.md)
将工作拆为 E1 输入准备/固定清单、E2 host/task 的 NoLink 流程、E3 选定真实编译
证据三个独立修改范围。E4 集成审查后才进行 E5 全新输入的 CPU 编译，
不复用 build003。目标成功状态是 `COMPILE_ONLY_PASS_PARTIAL`，
不验收最终 CARLA 链接、线程启动错误策略或 GPU/runtime。

实际派发 E1 `ctx_b1e744acc431`、E2 `ctx_9f2b1226a805`、
E3 `ctx_f15dd54c0f70`，三组均返回 `ready`，工作树和文件归属记录在上述契约。
目前只确认启动；实现结果、聚焦测试、合并和独立审查待回报。

## E1/E2 初版主目录验证

E1 作者提交 `502a065` 以 `4cb94c5` 合入，E2 作者提交 `5f3ad84`
以 `0db625b` 合入。主目录实际执行：

- `python3 -m unittest discover -s tests -p 'test_carla*preparation.py' -q`：
  55 项通过，24.315 秒。
- `python3 -m unittest discover -s tests -p test_carla_isolated_build.py -q`：
  105 项通过，5.272 秒。
- 诊断兼容修正后，
  `python3 -m unittest discover -s tests -p test_carla_dotnet_startup_diagnostic.py -q`：
  67 项通过，1.104 秒。
- 初版两提交的 `git diff --check` 通过。

初版 E2 改变 runner/task 字节，旧诊断器的严格版本表因此拒绝 import；
这不是 .NET 或 UE 执行失败。协调者核对诊断使用的默认 command/environment、
容器配置与共享 helper 接口后，为精确 `0db625b` 源码对增加哈希记录。
空 `UE_SDKS_ROOT` 负测改用测试副本内的明确合成版本对，
不再从持续变化的当前 task 反推历史源码哈希；生产历史哈希表保持不变，
环境不相等时仍拒绝。E2 后续改变字节后须再次核对新精确版本，不能自动信任。

固定 catalog 为 18615 B /
`5663a1a99c2dfde4add82b480fae6cec7e39fd38d2b2f97d7be0c6633427d4ba`。
它说明哪些原文件、固定补丁和头文件组成处理后输入；不是编译产物。
原始复制清单保留原来源，另一个 effective 清单记录修改后可交给编译器的字节。
这些测试使用小型 fixture，不复制完整引擎、不运行 UBT 或 GPU。

E3 的 PCH 来源与镜像 builtin 依赖缺口已有
[补充契约](carla-ue-compile-pch-amendment-20261204.md)；
E2 追加实现 `ctx_16265d7acc96` 与独立审查 `ctx_08733b040a88` 已启动。
仍须完成 E3、真实 helper 组合验证和整体独立审查。
完整兼容测试的最近历史结果仍为 447 项；本轮尚未重跑整体测试，
不能将聚焦 55/105 项当作整体或 UE 编译通过。

## E1 独立审查返回

审查作者提交 `f0b8886` 以 `0280f00` 合入：
[E1 与 PCH 契约独立审查](carla-e1-preparation-independent-review-20261204.md)。
审查独立匹配 20 个 catalog Git 引用和 9 个 canonical/patch 身份，
未重复全部作者测试；窄诊断修正的两个指定测试从精确提交副本执行通过、无 skip。

发现 P2：新 schema 2 的 overlay 与 effective 行使用 Python 普通字典比较，
`true` 与 `1`、整数值浮点数与整数可被误判相等。两项微型 fixture 在更新相应
descriptor 后均被错误接受。该证据不表明处理后源码字节可以改变，也不表明能
取得编译或 runtime 通过；仍须修正严格格式校验。
已交 E1 原作者任务 `ctx_265a440b3ac1` 补类型校验与两项回归，再安排复审。

审查另明确了镜像 tar 流的待验条件：总序列化 160 MiB、
header/metadata/padding/trailer 合计 16 MiB、单 metadata 64 KiB，
只支持规定格式和字段；移除恰好一个 `include/` 后直接写入 image-builtins 根。
E2/E3 已收到更新，不增加 payload 或构建资源预算。
这份审查没有验收待完成的 E2/E3 代码，E4 与真实执行继续等待。

## E1 P2 修正主目录验证

E1 作者 `d080641` 以 `972af3c` 合入。schema 2 的 overlay/effective 行、
selection/limits/源身份采用区分布尔值、整数和浮点数的规范 JSON 比较；
descriptor 的 bytes/entries 要求精确整数。schema 1 的比较与 descriptor 行为、
固定 catalog 和 treatment 身份均未改变。

主目录实际执行
`python3 -B -m unittest discover -s tests -p 'test_carla*preparation.py' -q`：
61 项通过，29.751 秒；提交空白检查通过。
新增六个回归方法覆盖复审指出的两个 descriptor 更新后的原始复现，
以及嵌套元数据、descriptor、limits/selection 与源身份的相同类型混淆。
这不是新增处理字节的接纳证明，也没有进行完整副本准备或 UE 工具运行。

已向原独立审查者派发 `ctx_5eed20f0f275` 复核，状态 `ready`，
修正尚待复审结论。其余 E2/E3 取证实现继续；最近构建 105 项与诊断 67 项
是前述检查点结果，本次未因纯准备校验修正重复执行。

## E1 复审通过与 E2 初审

独立复审作者 `ed3169e` 以 `1f3d90b` 合入
[原审查报告](carla-e1-preparation-independent-review-20261204.md)。
原 P2 类型混淆已关闭；复审执行八个定向方法通过、无 skip，6.345 秒，
包括原两个 descriptor 更新后的复现、四个相邻类型回归、合法 schema 2 来源验证、
旧 public/post-build validator。未重复整个 61 项套件。
冻结的 catalog、profile helper 和处理后源码身份均未改变。

E1 的准备代码独立审查范围已完成；真实完整副本准备仍未执行。
审查者转入 E2 已提交初版 `5f3ad84` / 主目录 `0db625b` 的独审，
任务 `ctx_d8663b39f4b4` 已返回 `ready`。它不预先验收尚在编写的镜像提取器
或 E3 PCH 取证；这些仍需最终增量审查与组合验证。

## E3 初版合入与实际 Helper 加载

E3 作者 `196e87a` 以 `d5ce794` 合入：
[选定编译与 PCH 取证接口报告](carla-ue-compile-evidence-20261204.md)。
实现从实际 rsp、Definitions、unity 与 PCH producer 参数建立固定重放，
记录输入/输出/工具身份及宏/include；只有完整验证后才能写成功证据清单。
派生 PCH 与 UBT 原 PCH 的来源状态分开，后者保持 UNKNOWN，
最终线程库链接仍为 UNPROVEN。

主目录实际执行
`python3 -B -m unittest discover -s tests -p test_carla_ue_compile_evidence.py -q`：
37 项通过，11.747 秒。测试用合成可执行协议验证解析、重放、失败和 host 复核，
没有编译真实 UE。该提交的空白检查通过。

另以 `python3 -I -B -S` 实际加载 host `compile_support()`：
固定 profile 正确，加载到三份 helper/catalog 文件，固定输入 28 项，
collect/validate 两端均带批准的可选 `image_builtins` 参数。
这是实际 Python 依赖加载验证；E2 的镜像提取与完整只读 package 组合仍待交付。
尚未执行 Docker、真实 PCH producer、UBT/UHT 或 UE 编译。

E3 独审 `ctx_abad5b81eac5` 已返回 `ready`；
E2 初版独审 `ctx_d8663b39f4b4` 与镜像头追加实现 `ctx_16265d7acc96` 继续。
PCH 补充契约另明确一个逐字固定的相对 sysroot 操作数例外，
供实际 rsp 参数保真；它不允许通用相对路径归一化，仍须随 E3 接受独审。

## E2 初版独审完成

审查作者 `3715dc0` 以 `7539ca2` 合入：
[E2 初版独立审查](carla-e2-initial-runner-independent-review-20261204.md)。
对精确初版 `5f3ad84` / `0db625b` 未发现具体正确性问题，
核对了 schema/profile、effective 输入及 seals、隔离 helper、NoLink 无 stage、
原始失败退出、deadline/monitor 和构建后的原始输入保全。
四个作者文件与合入提交逐字节相同。

审查没有执行 unittest 或 fixture 子进程，也没有重复 105 项测试，
不产生新的测试通过或 skip 数。该结论只涵盖初版 delta；
E2 镜像头提取追加实现、E3 语义审查和实际执行仍需各自验收。

## 五组组合检查发现测试入口问题

主目录将以下五模块放入同一 `python3 -B -m unittest -q` 进程，
并清除上述 loader/driver 注入变量：
`tests.test_carla_isolated_preparation`、
`tests.test_carla_ue_compile_preparation`、
`tests.test_carla_isolated_build`、
`tests.test_carla_dotnet_startup_diagnostic`、
`tests.test_carla_ue_compile_evidence`。

实际结果为 247 个结果、30.977 秒、`FAILED (errors=1)`。
`test_carla_ue_compile_preparation.py:14` 的
`import test_carla_isolated_preparation as fixtures`
在 package 加载方式下报 ModuleNotFoundError，新 schema 2 的 24 项测试未执行。
这是测试模块导入入口问题；本次没有形成完整 270 项组合通过结论。
此前分别运行的 discovery 61 项、构建 105 项、诊断 67 项和证据 37 项结果
仍是各自入口下的证据，不替代组合结果。

已交 E1 作者任务 `ctx_2c43832f2d1f` 修正 repo package 导入，
验证 discovery 和 package 两入口；不能用修改 ambient PYTHONPATH 绕过。
生产 preparation、catalog 和处理后源码不需因此变更。
修正后协调者重新执行五组组合检查，E4 与真实执行保持等待。

## 组合入口修正与 E2 镜像封存合入

E1 测试修正 `e161f10` 以 `caebb45` 合入，明确从 `tests` package 导入 fixture，
没有修改 sys.path、生产 preparation、断言或 catalog。
作者分别验证 discovery/package 两入口 61 项通过。
E2 追加实现 `b8c8dac` 以 `3cf2d2f` 合入：
固定受控未启动容器的 builtin tar 提取、完整镜像树/host 副本独立封存、
真实 helper 的只读 package、seal 传递和 E3 child schema 小型组合测试已实现。
未实际提取 Docker 镜像头或运行编译器。

协调者核对新 task/runner 的默认接口与诊断器使用范围后，
在诊断器版本表登记精确 `3cf2d2f` 哈希对，历史版本保留：
runner `bd58fd0371a19d04bc7c2dc2d86d3c55bd3d0e6e3a04258b59f51d635b73a0d3`，
task `bdb148cf39b51e6ddd82f66d1bf9a9a498e44fe3287867ebbf993c7391ea315d`。
E2 最终 delta 独审任务 `ctx_969d996eadbe` 已启动，
该哈希记录也交审查者核对；不将初版审查结论套用于追加代码。

主目录重跑上述五模块同进程组合：**294 项通过，50.348 秒，无 skip**。
其中准备 61、构建 129、诊断 67、证据 37。
这次实际包含了此前导入失败未执行的 24 项 schema 2 测试，
并包含 E2 新增 24 项封存/组合测试。空白检查通过。
这是当前测试覆盖的组合证据，未执行真实完整准备或 UE 构建。

## E3 独审两项待修正

审查作者 `d7e5a6a` 以 `595ba96` 合入：
[E3 独立审查报告](carla-ue-compile-evidence-independent-review-20261204.md)。
两项具体 P2 均已通过小型 fixture 复现：

- 全目标宏检查漏掉合法的反斜线续行 directive 和宏名前注释，
  导致额外未选定目标的 macro=0 被漏报；六个选定动作的宏 dump 不能覆盖此缺口。
- 失败清理按名字顺序保留大对象，可能耗尽预算并把已经写出的 raw exit JSON
  截为零字节；状态仍失败，但原始退出证据丢失。

审查共执行十个定向/复现方法、无 skip，150 次合成 Python 协议子进程，
没有运行 clang、UE 或真实预处理器。这些复现用于证明问题，
不能计为修正后回归通过。其余类型严格性和固定 sysroot 邻近拼写负测符合预期。

E3 作者修正任务 `ctx_88e667b2069f` 已返回 `ready`，
要求补全有界 preprocessing-token 处理和优先保留原始退出元数据，再补回归/复审。
294 项现有组合测试通过与两项新缺陷未关闭同时成立；
E4 保持未完成，真实准备、PCH producer 与 UE 编译继续等待。

## E2 目录漂移审查问题

审查作者 `e9f0058` 以 `4148811` 合入：
[E2 镜像封存追加独立审查](carla-e2-builtin-followup-independent-review-20261204.md)。
发现 P2：`builtin_files()` 枚举目录后只处理已有条目，
缺少完整哈希期间的目录身份/变化元数据复核。
复现在私有小目录的 known.h 实际哈希调用中创建 unlisted.h，
本次 `check_builtin_seals()` 返回旧 seal；下一次稳定检查正确拒绝 extra。
这是首次检查的并发完整文件集缺口，没有证明端到端编译误通过或未封存依赖被接纳。

审查的一个小型自定义方法在修正 fixture 权限后复现成功、无 skip；
之前两次 fixture 权限错误没有到达复现步骤。未重复 129/294 项测试。
raw tar parser 未发现额外具体问题；作者/合入源码及诊断精确哈希对匹配。
实际镜像 archive/PCH/编译器仍未运行，不将源码审查当作真实兼容结论。

已交 E2 作者任务 `ctx_a6576f744de4` 补目录及排队子目录的身份/变化元数据核对，
要求确定性的读取中新增/祖先替换回归、有界校验，并保留原资源限制。
E3 修正 `ctx_88e667b2069f` 同时进行，接口和 catalog 不因这项发现变更。
当前三项 P2 均待修正/复审，294 项既有组合通过不能关闭这些新增复现。

## E2/E3 修正合入

更新日期：2026-12-05，America/New_York。两条模型连接重试通知之后，
E2 与 E3 均已实际交付；连接通知本身不是编程语言、驱动或 UE 的执行错误。
旧协调终端已被替换，后续使用当前有效协调身份读取消息，没有重复启动作者任务。

E2 作者 `5e8295a` 以 `a264108` 合入：在有界目录遍历期间保留目录及祖先身份，
核对排队子目录、读取前后变化元数据，并在完整哈希后复核已访问目录。
这会拒绝检查期间观察到的新增/替换，不宣称获得原子文件系统快照。
作者构建测试 139 项通过、无 skip，包含十项新增漂移/替换/深目录/预算回归。
独立复审 `ctx_08a06b0207ec` 已返回 `ready`，尚待结论。

E3 作者 `eb99b77` 以 `f7ac8b4` 合入：有界扫描先处理续行、再处理注释；
失败清理先保留原始退出和必要元数据，再分配大产物空间。
作者取证测试 49 项通过、无 skip，15.109 秒；
九项修正定向测试通过，2.898 秒。原三个问题复现在修改前执行确认，
不是用修正后测试反推原始缺陷。
独立复审 `ctx_1fa87e1f9570` 已返回 `ready`，两项 P2 仍待复审关闭。

协调者发现主目录已有进程组 PID 防护与测试加固，保留为 `185fd00`，
没有覆盖或回退：只对精确整数、非 0/1 且不属于调用方进程组/会话的 PID 执行清理，
拒绝路径的 Popen mock 直接失败。六项定向测试通过，0.094 秒；
合入 E3 时相同防护逐字节一致，没有重复增加测试。
E2 production task/runner、E3 helper/tests 均与对应作者提交逐字节核对相同。

诊断器登记修正后 E2 的精确 `a264108` 源码对：
runner `bd58fd0371a19d04bc7c2dc2d86d3c55bd3d0e6e3a04258b59f51d635b73a0d3`，
task `7826724c5d7ffab4c1d5aa9b037048a0b62fef67807062681dd515f6f99ea334`。
历史哈希和诊断环境校验保留。修正后的五组主目录组合正在执行，
历史 294 项通过结果不替代本次结果；E4 与实际准备/UE 编译保持等待。

截图中的 `36 children` 已通过 Orca 工作区记录核对，是 main 的 36 个直接子工作区，
包含保留的历史实现、方案与审查分支，不表示同时运行 36 个 Agent。
本轮复用现有作者和审查工作区；没有因截图清理或删除分支、工作区或未提交内容。

## 修正后组合通过与 E2 复审关闭

主目录实际执行清除 loader/driver 注入变量后的五模块
`python3 -B -m unittest -q` 组合：
准备两模块 61 项、构建 139 项、诊断 67 项、取证 49 项，
合计 **316 项通过、无 skip，53.539 秒**。
这覆盖新增 E2 漂移回归、E3 宏/退出保留回归与已有进程组防护，
并验证诊断器接受本次精确 task/runner 哈希对。
它仍是小型 fixture/合成协议检查，没有执行真实 UE 或 Docker。

E2 独立复审作者 `6017ecd` 以 `fd39b78` 合入
[追加实现审查报告](carla-e2-builtin-followup-independent-review-20261204.md)。
原目录漂移 P2 已关闭，未发现新具体问题。八项定向验证通过、无 skip，
0.012 秒，包含独立原复现、FD 关闭/不继承，以及六个替换/迟到变更/深树/预算用例。
task 在 `builtin_files` 外的 AST 保持不变，runner 身份未变，
修正 task 与导出字节身份相符；没有重复完整 139/316 项套件。

E2 的代码审查门槛已关闭，实际镜像 archive 形式与全量提取仍未验证。
E3 两项 P2 修正的独立复审 `ctx_1fa87e1f9570` 尚待回报。
整体 E4 和 E5 保持等待，不因单组复审或组合测试通过提前运行真实编译。

## E4 门槛关闭与 E5 输入计划

E3 独立复审作者 `3ce1140` 以 `287812f` 合入：
[两项 P2 修正复审](carla-ue-compile-evidence-independent-rereview-20261204.md)。
宏扫描与退出记录保留两项 P2 分别关闭，没有新具体阻塞；
独立 12 项定向方法与 3 项重建原触发均通过、无 skip。
既有 316 项主目录组合加上 E1/E2/E3 的独审闭环，
完成 E4 的代码与 fixture 门槛，不代表实际 UE/PCH/镜像兼容已通过。

协调者复核固定脚本/catalog 哈希、ORIGINAL HEAD 和 dirty Pipeline 身份，
观察磁盘 available 1013796052992 B、RAM available 104581132288 B。
真实准备计划命令返回 `PLAN_ONLY`、无错误，
选定 539931 项、logical 225044162045 B、allocation 226425032704 B，
满足准备器的成本与预留检查。没有复制完整副本或启动 Docker。

[E5 执行前记录](carla-ue-compile-execution-preflight-20261205.md)
保留精确字节、命令、时区和结果。计划里的 manifest 仍为空占位，
生成的候选目录未创建，不能充当 prepared 输入。后续使用真正 `--execute`
返回的全新目录，保持旧 build003 与 ORIGINAL 不变。

实际执行任务 `ctx_999b3dc6b05b` / `task_b80c7c844551` 已返回 `ready`，
复用 `carla-ue-compile-plan` 工作区，按主目录 `077f3d3` 的固定执行字节工作。
先执行新准备器，成功后运行该真实新目录的 runner 计划与一次 CPU NoLink；
失败保留日志和状态，不自动扩预算或重封重建。当前只确认派发，
完整副本与编译结果仍待真实报告。GPU/CARLA runtime 继续暂停。

## 首批 T8 主线集成

作者 `74fb2ff`、`58f20c3` 在独审 `90cba05` / 主线 `2abda41` 通过后，
分别以 `42f37f7`、`188421a` 合入。Linux 实际共用 Queue 改用返回错误码的
pthread 启动；只在成功后发布任务，join 成功后才允许退休。
真实 API 边界的 EAGAIN/EPERM/EINVAL 与 join EDEADLK 被确定性注入，
正常分支仍创建和 join 真实 CPU 线程。部分 UE 初始化/Shutdown 修正采用
失败终止，不宣称恢复、完整回滚或真实 GPU 路径已验收。

协调者将 `tests.test_carla_compute_worker_start` 纳入 Makefile 的完整兼容入口。
实际 `make test-carla-compat` 为 **454 项通过、无 skip，95.623 秒**：
相对历史 447 项，新增五个 startup/join 方法和两个选定源码方法。
这是同一次完整套件结果，不与作者或独审重复运行累计。

合入后独立复核六份 E5 执行文件，与
[执行前记录](carla-ue-compile-execution-preflight-20261205.md) 的 SHA256 全部相同。
新 W 为 20420 B /
`81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8`，
新 A/H patch 为 10304 B /
`34717bac9dcc0849f057c7d925321410e67c67b08daa7e5e389e856757eb1e2e`。
E5 固定使用 `866f4c4` 中的旧 canonical/patch，不读取这些新主线字节；
因此本次集成不改变 E5 输入，其结果也不能转认本次 T8。

资源 lease/ref-tail 的真实接线继续由 `ctx_8c11b374f91c` 实现；
T7 原三目录共享失败保留的 P2 已经独审关闭，新发现的进程组/SDK 等问题已交作者修正，见
[检查点审查](carla-final-link-checkpoint-review-20261205.md)。
该检查点当时只关闭 T1；后续 E5 最终报告关闭 T2 和本次 T6 归档，
当前完整状态以顶部和剩余 TODO 为准。

## 资源、转换修正与 E5 最终集成

主线分别合入资源实现 `d6797bc`、独审 `5345dba`，
E5 实际失败执行报告 `a837596`，以及 callback 转换修正 `1b0f429`、
独审 `1c46440`。没有回写旧失败副本或将其结果套用于新 canonical。
协调者读取最终小 JSON 并复核 runner/task SHA256，来源、封存、报告保留与
精确 owned-container 停止/移除均通过；254 个镜像 builtin 的 host/task identity 相同。

Makefile 新增资源集中测试与只读 checker 入口，并将资源两模块、callback setup
新模块接入完整兼容。资源合入后实际 466 项通过、111.293 秒；
转换修正合入后再运行完整入口，**471 项通过、无 skip，112.501 秒**。
五项新增为一个 B patch 拒绝测试与四个 setup 方法。
两个数字是先后版本各自结果，不相加。

CPU 通过没有把 E5 的真实 BUILD_FAILED/6 改为成功。
该检查点关闭 T1/T2/T6；后续 T7 修正与 E3 清理门槛已经复审合入，
关闭 T7.1/T7.3，当前 16 项开放。T8.4 实际初始化/构造授权仍在隔离分支实现。
最终 SDK/package/源码/宏/ABI cohort 和真实新输入编译链接、GPU/CARLA 仍须各自验收。

## T7 复审合入与构建流程组合

实现末提交 `881e7cf` 与复审 `145a9fb` 对应作者精确 `949dd6f` /
复审 `64c538b`，两个 P2、两个 P3 均关闭，原容量 P2 保持关闭。
新 E3 helper 只增加获准失败清理 gate，旧 hash 的执行证据不回写；
诊断器登记新精确 pair，并保留历史版本。

主目录实际 `make test-carla-build-pipeline`：
**409 方法通过、无 skip，96.748 秒**，八个模块同进程运行，
覆盖准备、隔离旧 profile、诊断、新 E3、link/private 和修正。
该结果与 C++/源码完整兼容 471 项分开记录，不重复累加。
没有因此执行真实 Docker/SDK/package 提取、私有 .NET 构建或 UE 最终链接。

后续 `ctx_88445f905afc` 实现停止容器 metadata-only 固定入口，
复用已审 14 文件/41 ancestors/82 HEAD 和共享限额；
先交付可审代码/计划再实际采集，不为取得元数据复制新的 226 GB UE 输入。
未知 SDK、真实 source/package 闭包、私有 DLL、最终 T8 输入和实际链接仍开放。

该入口现以 `1edf391` 交付，作者报告177项组合通过、无 skip、22.893秒，
最终24项聚焦通过、无 skip、7.788秒；两次有重叠，不累加。
协调者复核默认提交空白检查通过，已复用既有工作区派发独审
`ctx_fdb174213f41`，尚未合入或登记新诊断 pair。
默认仅计划；固定14文件的实际采集仍待审查/冻结后的单独决定。
246个 package seeds、726 ancestors/1944 HEADs 只是未来建议，未扩当前权限。

metadata 独审 `e665270` 已以 `974bfed` 合入报告，发现原始tar与复制成员
未独立绑定、最终hash/source复验可能绕过原120秒期限两项P2。
作者修正任务为 `ctx_3f2efec6bbe5`；须无写入重解析原始tar并比对manifest/复制树，
全部最终复验沿用原deadline，超时不得提升成功。独审最终178项组合通过，
另一次15项计划运行exit137、未完成、原因未知，两者不合并作通过结论。
真实采集、候选代码合入及新诊断pair登记仍待修正与定向复审。

T8.4 作者 `1190c022` 报告六份选中源码 checker 通过、11 项 native 方法通过、
无 skip；这不是主线组合结果。协调者复现新 patch 第159行默认空白检查失败，
作者随后交付 `2a82e58`，保留 binary separator 并追加固定结尾注释；
协调者复核提交的默认空白检查 exit0，精确版本已转交独审，
继续检查 Construction、真实初始化/清理与旧接口兼容。
bootstrap compute producer 仍未找到，完整 rollback/replacement、UE DSO/TLS
及最终同版本编译链接未证明，T8.4 保持开放。

独审 `90f6207` 以 `820fe65` 合入报告：包装修正通过，但有一项P2。
Pipeline 已构造、首个 Immediate context 分配为空时，新增 rollback 删除 manager，
与既有 A/H 析构要求的 owner retirement 授权冲突；两种 native 配置都复现SIGABRT。
原11项直接测试和5项兼容方法通过，不覆盖这个真实析构门槛的组合。
已派 `ctx_e61bf70dcef8`，优先在无合法 construction cleanup 授权时 Failed/保留，
加入真实析构守卫回归；不得弱化正常关闭保护。T8.4 候选代码继续不合入。

作者现交付 `7ffe3f8`，已构造Pipeline的指针或completed bit任一存在时，
rollback先Failed/保留全部依赖，不调用manager析构；null-Pipeline之前的清理保留。
作者实际12项方法通过、无skip、15.726秒，覆盖真实组合析构guard和canonical predicate；
协调者复核默认提交空白检查通过，已交 `ctx_030e0b83caf0` 精确复审。
六份treated仅Device.cpp改变，G/W/H/owner未改；原P2待复审结论，整个T8.4仍开放。

复审 `89fe0b7` 现以 `e2d0b3d` 合入：原P2在精确 `7ffe3f8` 关闭，
无新具体发现；5项方法通过、无skip、9.802秒，34个native场景全部exit0。
初始实现、包装修正、P2修正分别以 `c498a6c`、`26fd7d9`、`0453bfb` 合入，
九文件最终字节与作者版一致。新 `carla-initgpu-lifecycle-check` 实际PASS，
默认空白检查通过；新两模块已加入完整兼容入口。
最终cohort/catalog没有改为新输入通过，完整T8.4/bootstrap/DSO/ABI/宏和实际UE链接仍开放。
主目录实际 `make test-carla-compat` 一次运行483项通过、无skip、130.378秒，
包含新12项和全部旧模块；不是把作者/复审执行相加。
构建流程409项的结果属于前述未改runner/task版本，不与483项累加。

metadata 两项P2修正现以 `f9b312d` 交付：原始tar通过既有严格parser只读重解析，
绑定实际复制树/manifest并重算原始输入聚合；单一deadline和本地I/O记账延续到报告发布。
作者最终相关组合57项通过、无skip/失败/错误、30.162秒；协调者默认提交空白检查通过。
精确复审 `ctx_a52acab096e0` 已复用原审查工作区启动，待结论前不合入或更新诊断pair，
不执行真实采集；两项P2及完整T7.5/closure/privateDLL/link仍未提前关闭。

metadata 复审 `46dd896` 已以 `5dd8839` 合入：上述原两项P2对 `f9b312d` 关闭，
实际57项相关组合通过、无skip、30.370秒，三个原反例均拒绝成功。
另发现发布P2：普通rename可覆盖并发出现的最终报告，或发布被替换的pending叶节点；
以及P3：两个inspection hash实际使用8GiB默认上限，与每段4MiB预留说明不一致。
已派 `ctx_dbd13380d363`，要求候选身份绑定/不覆盖发布及显式JSON限额回归。
当前未合入metadata代码、未更新pair、未实际采集，完整T7.5等边界不变。
匿名inode+内部FD固定link的窄方案现已批准实现/fixture，使用真实不覆盖发布，
任何unsupported/冲突/验证失败均保留INCOMPLETE及有界失败事实；
不增加OS绑定、能力或实际采集权限，仍待交付和精确复审。
