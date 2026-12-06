# H接线：现有组件怎样进入UE提案

H已经把现有组件接到真实UE源码的提案位置，并通过两路独立审查。原始引擎
没有应用这份补丁，完整UE编译尚未通过；CPU代码和选定片段通过，不能代表
CARLA或GPU已经跑通。

## 先解决了哪个冲突

旧A提案在wrapper调用前直接提交Token，调用后标记返回。新W服务需要自己
管理这对操作。如果原样叠在一起，一次创建会提交两次，生命周期就不正确。

H只让W管理服务路径的提交/返回。外层函数构造一个 `Call`，其中放着真实
W Permit，然后把同一个Call显式传给每一层：

```text
G父任务许可：先保护包含Gate的RHI对象
  -> RHI外层取得owner Token并获首次访问许可
  -> 构造Call，其中绑定W Permit
  -> manager -> GetOrCreate -> CreateFromShader
  -> wrapper入口，尚未取得GraphicsCreateLock
  -> 捕获V Snapshot -> W执行一次完整原body -> consume
  -> 原caller记录结果、处理handle、发布map，释放局部guard
  -> 构造返回引用、清理局部引用
  -> Call析构，完成Permit并离开其scope
  -> Token最后析构，释放owner活动计数
```

cache hit（缓存命中）虽然不进入backend，也必须持有这段外层保护。
H的Call析构会完成这条无backend路径，不要求制造一次driver调用。

## 几个词怎样理解

| 词 | 本次含义 |
| --- | --- |
| wrapper / body | wrapper是调用包装层；body是原有同步函数正文，包含诊断和真实dispatch路径 |
| Call | 调用方的一次接线上下文，通过参数明确传递，不能复制或移动 |
| Permit | W服务对同一个owner Token的同步借用，管理提交、消费与完成 |
| Execution | 内部栈上执行凭证，只在已获W授权的worker或原线程fallback期间存在 |
| typed TLS | 与具体服务/队列类型和实例关联的线程本地身份，不靠可能复用的保存thread id |
| RAII / destructor | 作用域退出时自动清理；Call声明得早，后声明的局部对象先清理，Token保留到最后 |
| join-before-retire | 先真正等线程退出和调用scope排空，再取得销毁owner的许可 |

Call不是一个可由用户设置的“我是worker”布尔开关。内部Execution核对确切
Context、原body函数指针、caller或真实服务线程身份，并只允许一次body进入。
回调递归、外来线程、另一个Context、重复或直接伪造body进入都不能借此
绕过准入。它仍不是防御任意恶意C++/UB的安全边界；含有它的对象必须有效，
Call绑定的Token必须属于这个实际owner。

## 回退与结果

capture不支持或明确的预接受Declined，可以持有原输入和有效Permit在caller
执行一次原body。不能从已经移动的Snapshot重建fallback。任务已接受就必须
consume；Rejected/Unknown、poison或已提交调用不能再回退/重试。

H保留实际VkResult与VkPipeline，包括错误时返回的非空handle。原caller先
Record真实结果，device loss或success/null再进入显式fatal containment，
不能当作正常发布；其他错误继续原来的invalid路径。整个引擎的错误handle
清理策略仍需实际构建与运行配置证据，CPU ledger不替它作结论。

## 退出时的顺序

```text
G停止新的父任务登记
 -> 已接受调度完成登记 -> 原PSO/task排空 -> 父任务scope全部结束
 -> RHI Shutdown
 -> Context关闭W、排空、真实join、等待Permit scope
 -> 锁内交接cache自持引用，锁外释放pipeline/shader/module引用
 -> 推进真实flush并等待外部最后引用完成析构、通知和deferred enqueue
 -> resource lease计数为零
 -> owner Gate退休
 -> 活设备资源清理 -> Device本体 -> RHI/instance尾部
 -> G授权实际删除RHI
```

服务Context在RHI构造中早于Device工作准备，并保持到Device/instance回调
之后。不能先退休内部Gate再等排队父任务，也不能为了退出而提前finish Token。
直接Destroy先到仍遵守A的明确拒绝策略，没有被改成假成功退出。

## 文件怎样产生，有什么用

| 文件 | 用途与范围 |
| --- | --- |
| [共用接线头](../scripts/carla/carla_ue_compute_context.h) | 手工实现的同一份Context/Call/Execution，提案与CPU测试共同使用，不新增队列 |
| [W服务头](../scripts/carla/carla_compute_worker.h) | 同一队列、Permit和真实Linux pthread启动/join；与CPU测试共用，不新增队列 |
| [A/H六文件提案](../scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch) | 临时选定副本生成的真实源码差异；默认关闭，启用分支仍有无条件#error |
| [源码检查器](../scripts/carla/check_owner_adapter_patch.py) | 核对原始身份、默认/owner-only分支、完整wrapper正文及接线形状；只在临时副本应用 |
| [canonical fixture](../tests/carla_ue_compute_context_fixture.cpp)和[测试](../tests/test_carla_ue_compute_context.py) | 真实CPU线程、同一H/W/V/G代码、假typed wrapper和确定性交错 |
| [选定源码测试](../tests/test_carla_ue_compute_context_source.py) | 从实际补丁结果提取完整wrapper和外层/manager函数，配小型shim编译，并核对G/B/H组合 |
| [实施报告](carla-ue-compute-wiring-20261205.md) | 记录源码身份、实际命令、审查、一次flags整理和剩余条件 |

测试没有编译完整CreateFromShader、完整Shutdown TU、UE类型/头或所有宏分支。
真实片段外的shader/module/layout准备等由明确的shim代替，日志/ensure/stackwalk
也没有作为真实UE后续路径运行。二进制patch段只有紧凑delta，不含完整UE
源码literal；默认应用方式和最终源码字节经过核对。

## 怎样学习和验证

```bash
make carla-owner-adapter-check
make test-carla-ue-compute-context
make test-carla-compat
```

第一个命令仍返回 `OWNER_ADAPTER_PATCH_CHECK_PASS`，现在同时检查A/H。
必须一起看 `patch_applied_to_original=false`、`full_ue_build=UNBUILT` 和
`profile_enabled=false`，不能只读PASS。

H集中套件是15个方法：8个canonical、7个选定源码方法；一个方法可能运行
多个场景或预期失败进程。作者定向93项包含旧owner/W/V/G方法，不与主线
完整兼容数量相加。实际主线结果见[能力计划](carla-capability-completion-plan-20261205.md)。

H 首次集成时主工作区完整兼容实际 **447项通过、无skip**（81.892秒），包含此前
432项和H15项；六源码身份/临时补丁检查通过。这不是447次引擎或GPU场景。

两路审查分别看接线/线程/寿命和真实源码/构造/组合，均无具体正确性阻塞。
其中发现guard-only负测flags与统一报告不一致，已改为同样的BUILD_FLAGS、
NDEBUG/no-exceptions/no-RTTI并保留原始历史，7项源码检查复验通过。
原生子进程仍使用2 affinity CPU、1GiB AS、core0和原CPU/wall/file界限，
没有TSAN结果，不把预期编译失败或abort误记成引擎运行通过。

下一步E验证实际UE头/include、target-wide宏与公开类布局，以及固定新输入
上的完整翻译单元编译。现有build003副本已经被使用，不能重签成未使用副本
或直接覆盖重建。实际callback锁序、完整producer/ref尾部、部分初始化、
完整构建来源及GPU/CARLA运行验收仍分别开放。

## 线程启动修正之后怎样读结果

首批 T8 实现以 `42f37f7`、`188421a` 合入，最新主线实际运行
`make test-carla-compat` 为 **454 项通过、无 skip，95.623 秒**。
其中新增五个线程启动/join 方法和两个选定源码方法，不是七次完整引擎运行。
具体实现、原始失败与修正过程见
[线程启动修正记录](carla-runtime-prerequisite-implementation-20261205.md)。

可以把启动过程想成先向系统申请一名工人，再把任务放进唯一的待办位置：

```text
pthread_create 返回错误
 -> 工人没有创建，不接受任务
 -> 原调用方仍持有许可，在原线程执行一次原操作

pthread_create 成功
 -> 真正的 CPU 线程接收任务
 -> 原调用方消费结果并完成清理
 -> pthread_join 返回成功
 -> 才能确认工人已退出，并继续退休和销毁

pthread_join 返回错误
 -> 尚不能确认退出
 -> 保持失败状态，拒绝继续销毁
```

测试在实际 pthread API 调用处返回固定错误，正常分支仍启动真实线程。
这验证程序遇到错误会怎样处理，没有通过耗尽本机线程来制造故障。
UE 部分初始化检查同样只是失败时终止；完整 InitGPU 回滚还没有实现。

E5 的新副本已经准备完成，后续真实构建结果仍待交付。
它使用旧冻结版本，不能证明刚合入的新线程代码已经通过 UE 编译或链接；
后续需要冻结最终版本并准备新的独立输入。CPU 测试、完整编译、最终链接、
GPU/CARLA 运行是四种不同证据，阅读报告时分别确认。

## 为什么函数结束后还要保护资源

创建函数返回一份 shader/pipeline 引用后，其他对象仍可能持有它。
最后一份引用释放时，析构还会通知 cache、访问 Device 并登记延迟删除。
函数结束不能代表这些访问已经结束；因此 resource lease 留在实际对象中，
直到最后的基类/成员析构尾部才归还。关闭时先释放 cache 自持引用，
再推进删除并等外部引用，避免 cache 自己持有资源却又等资源归零的循环。

资源实现 `d6797bc` 已独审，原控制器 G、服务 W 和上下文 H 仍共用同一套协议。
可从这三个命令观察声明范围：

```sh
make carla-compute-resource-check
make test-carla-compute-resource
make test-carla-compat
```

资源集中入口包含 11 个方法；主目录资源集成时完整入口实际为
466 项通过、无 skip、111.293 秒。检查器的 PASS 同时保持
default-off、UNAPPLIED/UNBUILT 和 runtime false，不能只看 PASS 单词。

另一次真实 UE 编译读取的是旧冻结 `866f4c4`：
它因 callback setup 的 `FTCHARToANSI` 未定义而 exit 6，最后完整保全并清理。
此前 CPU 测试没有编译那段 setup，所以 CPU 通过与真实构建失败可以同时成立。
新修正使用实际支持的具名 `StringCast<ANSICHAR>`，
增加旧块编译失败、新块/寿命/容量验证，经独审后以 `1b0f429` 合入。
纳入新的 setup 模块后，最新完整入口实际为 471 项通过、无 skip、112.501 秒；
前面的 466 项是资源刚合入时的历史版本，不与新结果相加。
这仍不是新版本完整 UE 编译通过；下一份实际证据必须来自新冻结的同版本输入。

[执行报告](carla-ue-compile-execution-20261205.md)、
[资源独审](carla-compute-resource-independent-review-20261205.md)和
[转换修正独审](carla-callback-string-conversion-independent-review-20261205.md)
分别记录这三种范围，不能把次数相加当成更多 CARLA 场景。

## 链接流程测试怎么看

受控 link profile、私有 UBT 来源/失败保留代码已以 `881e7cf` 合入，
原独审发现经 `145a9fb` 复审关闭。可以运行：

```sh
make test-carla-final-link
make test-carla-build-pipeline
```

第一个入口运行 link/private/修正三个测试模块；
第二个加入准备、旧构建、诊断与 E3，主目录实际 409 方法通过、
无 skip、96.748 秒。它使用合成协议子进程，不启动真正 .NET、clang/UE、
Docker 或 GPU。不要把这个数字与前面的 471 项相加。

schema 3 是准备记录的结构版本，区分“对源做何处理”和“执行哪种固定流程”。
response file 是 `.rsp` 参数文件；link map/交叉引用说明链接输入和符号来源。
现在代码会验证这些证据并拒绝伪造，但实际 SDK/package 闭包、私有 DLL、
最终同版本输入和真正 UE 链接仍要取得真实结果。
后续 metadata-only 工具先核对固定镜像中的少量元数据，
不把“声明需要某包”当成“该包实际存在且可安全构建”。

## 为什么测试通过后还会发现问题

本次 InitGPU 独审有一个具体例子：先创建Pipeline管理器，再创建第一个
Immediate context；后者分配失败时，新增代码尝试删除前者、撤销初始化。
这叫回滚（rollback），并不是所有“已经创建成功”的对象都可以随时删除。
真实管理器的析构函数（destructor）还会检查设备是否进入合法退休/销毁阶段；
当前只有构造授权（construction authority），没有退休授权（retirement authority）。

原测试把管理器简化成没有这道检查的模拟对象，所以11项测试可以通过。
独审补入真实析构守卫后，两种CPU配置都触发abort，暴露了组件之间的协议冲突。
作者已交修正 `7ffe3f8`，在缺少合法销毁授权时标记失败并保留管理器和依赖，
同时保留更早阶段已经证明合法的清理，不绕过原析构保护。
12项作者测试通过后，原审查者又运行5项定向方法，关闭该P2；
最终实现以 `0453bfb` 合入，复审报告以 `e2d0b3d` 合入。
这仍是部分能力，未运行UE或GPU。
具体反例、对照和验证范围见[独审报告](carla-initgpu-lifecycle-independent-review-20261205.md)。

元数据入口独审还展示了证据绑定（evidence binding）：原始tar相当于收到的包裹，
复制文件是拆出的内容。分别证明两者的hash正确，还要核对“这个文件确实来自这个包裹”。
独审让原始tar和复制文件包含不同XML，旧验证仍接受，说明中间的关联检查缺失。
修正须从保留的原始tar重新只读解析，逐项核对成员内容和实际文件。

共享期限（shared deadline）也必须贯穿最后复验：假设总预算120秒，
到第121秒才做完最终hash，就应保留证据并报告未完成，不能因清理已经完成而报成功。
这两项修正已由 `f9b312d` 交付并经独立复审关闭；
[元数据独审报告](carla-private-ubt-metadata-independent-review-20261205.md)
保留了具体反例，真实镜像采集仍未执行。

这次[复审](carla-private-ubt-metadata-independent-rereview-20261205.md)还发现报告发布问题：
先检查最终文件不存在，再重命名临时文件，中间仍可能出现另一份文件，
普通重命名会覆盖它。临时文件也可能被替换，最终发布的就不是已验证的内容。
所以还要绑定临时文件身份，并用不覆盖已有目标的发布操作；这项新P2正交作者修正。
另一个P3会把两个JSON哈希显式限制到4MiB，使实际配置上限与预留说明一致。

本轮选定的修正思路是匿名临时文件（unnamed temporary file）：
先持有文件描述符（file descriptor，FD）并验证内容，再用不覆盖的硬链接
（hard link）赋予最终文件名，避免从一个可能被替换的临时文件名取内容。
这只是已批准进入实现和测试的方案；不支持、发生冲突或验证失败时报告未完成，
失败标记存在时也不能把最终JSON里的success字段单独当成通过。

## 完整实现从哪里看

[完整实现与验收清单](carla-full-completion-todo-20261205.md)逐项解释现有16项
开放验收：还缺什么代码、需要什么真实证据、先做哪一步、由哪位agent负责。
同时列出CARLA客户端、地图、车辆/行人、传感器、tick和退出等最终功能矩阵。
三路ready和一项pending表示工作已经分配，只有具体交付、独审和对应实际验证通过，
才能逐项关闭；当前学习实验/CPU组件通过不等于完整CARLA已经运行成功。

新一轮共享库探针又说明一个范围差异：多个.cpp编进同一个程序能共享标记，
不代表多个.so共享库在所有可见性配置下也共享它。
C实际复现了模块A已进入backend、模块B却看到未进入的情况，导致权限检查漏掉拒绝。
当前正实施唯一导出存储方案，仍待新探针和独审；原483项结果保留其原验证范围。

独审又发现模式校验的具体陷阱：`#if`中的未定义ON/TYPO被当作0，
结果开关拼错时反而静默使用旧TLS。修正需要实际编译拒绝这类输入，
不能只测试整数2。另一条metadata修正也要在正常close之后复核最终文件身份，
因为目录仍相同不代表叶节点仍是刚才验证的对象。

## 新集成入口与结果

metadata最终修正及复审、W共享标记及模式校验、getter Ready保护已经审查合入。
可以从这些命令学习：

```sh
make carla-private-ubt-metadata-plan
make test-carla-private-ubt-metadata
make test-carla-backend-dso
make carla-compute-entry-check
make test-carla-compute-entry
```

第一个只输出计划；JSON里的attempt路径是将来要生成的名称，不表示已经采集或建目录。
metadata测试使用协议替身和小临时文件；DSO测试只加载自己构建的CPU共享库。
entry检查在临时副本组合真实补丁，同时明确bootstrap/raw getter覆盖仍为false。

主目录C/meta完整兼容492项通过、无skip、197.021秒；构建链460项通过、
无skip、130.733秒。B在此后合入，新依赖下单独6项通过、无skip、9.055秒。
这不是一次498项组合，也不与旧483/409或作者/独审次数相加。
W/CPP已在检查器中固定精确身份，未来UE所有consumer/provider仍必须统一mode1，
完成唯一安装/导出和真实ABI/链接验证；单独更新头文件hash不代表引擎已经接好。

下一步的真实小采集与这些测试分开：
[执行前记录](carla-metadata-capture-preflight-20261205.md)只允许固定14个镜像元数据文件，
容器不会启动，不执行XML或工具，不复制完整UE。
任何实际不支持或失败都按原样记录，成功也只是可用性观察，不是完整CARLA通过。

这一次真实执行现已完成，结果为INCOMPLETE：首个HEAD回应的新Docker语义尚未审查，
所以0个元数据文件被复制；容器没有启动且已移除。
可以接着读[实际结果与文件用途](carla-metadata-capture-result-20261205.md)，
学习为什么“HTTP200”“Docker命令退出0”和“整个任务成功”是三个不同判断。
本次没有重试，也没有因此改动驱动或运行GPU。

另一个已独审的进展是[正常启动调用图](carla-compute-bootstrap-callgraph-20261205.md)：
选定首次RHI创建成功分支先完成初始化与发布，之后才有条件创建全局shader。
因此不能只看到“启动时创建shader”就认定它发生在发布之前。
但这不包含全部插件、已有RHI、资源注册和重载路径；
[独审](carla-compute-bootstrap-callgraph-independent-review-20261206.md)明确列出了这些边界。
下一条要追的是InitializeImmediateContexts的真实实现，而不是先增加一套授权接口。

停服记录也要分清“已确认退出0”和“没有拿到退出状态”：
后者应保留未知，不能当作成功。新[T9复审](carla-runtime-acceptance-independent-rereview-20261206.md)
用不启动进程的夹具发现，Python的ECHILD回退可能生成0；程序还需保存自己真正观察到的状态。
同样，“外层捕获了停服异常”只说明编排能继续，不证明内部已经终止并回收子进程。
这两个相邻问题已交作者窄修正，原来三个具体触发的修复结论保留。

元数据的下一步是单独实现已独审的离线版本profile：
profile像一份明确的解析契约，分别说明请求发什么版本、响应声明什么版本、字段如何核对。
旧证据仍按旧契约读取，不能套上新契约就把旧失败改成成功。
新解析器即使通过合成数据测试，也只证明“能按格式读懂”，实际daemon语义还需另行验证。
[设计独审](carla-metadata-first-failure-compatibility-independent-review-20261206.md)和
[context续查](carla-immediate-contexts-callgraph-20261205.md)分别保留了当前可证明与未知范围。

T9准备代码已审查合入，可以从两个新入口学习：

```sh
make carla-runtime-acceptance-plan
make test-carla-runtime-acceptance
```

第一条只在内存里列出计划，实际输出PLAN_ONLY/PAUSED，不会探测2000端口。
map、vehicle、cohort与actual_server_budget为null，表示真实运行输入尚未绑定；
固定endpoint出现在计划里不表示连接过它。unresolved_bindings是保守静态列表，
当前逐项进展仍看完整TODO，不能从这份列表重新打开已复审关闭的代码触发。
第二条在独立Python进程运行CPU替身与故障测试，主目录实际28项通过、0skip、3.622秒。
它没有运行真实CARLA，也不能与旧492/460等套件次数相加。

新增文件各有分工：

| 文件 | 怎样产生、有什么用 |
| --- | --- |
| `scripts/carla/runtime_acceptance_plan.py` | 已审作者准备代码；列出固定A/B/A计划、校验记录/传感器字节与退出事实，公开执行仍PAUSED |
| `scripts/carla/runtime_acceptance_supervisor.py` | 已审固定CPU子进程替身；验证就绪/限额/原始退出/停止回收，不是通用CARLA服务器启动器 |
| `tests/test_carla_runtime_acceptance_plan.py` | 合成API、离线记录与固定CPU子进程测试；注入错误，核对失败不能伪装通过 |
| `docs/carla-runtime-acceptance-learning-20261205.md` | 作者记录具体API调用顺序、原失败、各轮修正和验证；历史结果按版本保留 |

T9的原三触发与新增两触发均已有[最终精确复审](carla-runtime-acceptance-process-tail-rereview-20261206.md)。
这只关闭五个具体问题，真实版本、地图、二进制、服务端预算以及T7/T8仍未齐备，
完整T9.1/T9.2和GPU功能矩阵继续开放。

离线metadata代码也已合入，可用：

```sh
make test-carla-metadata-parent-profile
```

主目录实际16项通过、0skip、4.572秒。`metadata_parent_profile.py`只解释固定raw字节，
把“请求指定的API版本”和“响应声明的API版本”分开核对，旧记录保持旧解释。
测试里的真实失败raw仍失败；新版本正例明确是合成数据，成功标签仍是
PARSED_ONLY/SEMANTICS_UNVERIFIED，三个执行授权都为false。
[实现记录](carla-metadata-offline-profile-implementation-20261205.md)与
[独审](carla-metadata-offline-profile-independent-review-20261206.md)说明了每个文件的来源和用途。

两个CPU测试命令现在先进入`run_cpu_checks.py`，在自己的Python进程内设置限额，
再加载固定套件。T9模块不再永久修改共享unittest进程的资源或CPU亲和性；
新增实际loader组合回归后，主目录T9为29项/0skip/3.617秒，
旧28项是前一版本历史，不相加。
[组合隔离独审](carla-cpu-suite-entry-independent-review-20261206.md)现已通过，
原共享污染触发关闭；独审12无进程方法不与root29/16相加，完整test-local未运行。
这也解释了为什么测试限制应放在独立入口：测试保护本次任务时，
不能意外改变随后其他本地测试可用的资源。

最新[Device/context续查](carla-device-context-lifetime-callgraph-20261205.md)正在独审：
Device拥有ImmediateContext，但正常销毁会先删除context，之后Device还继续清理其他成员。
因此，使用getter借来的context指针，需要保护到最后一次使用结束；
只看到Device指针非空或对象仍存活不能证明这段使用有效。
这是已定位的源级次序与待验证的保护要求，尚未确认实际悬空访问，也未修改API。
下一步核对公共context接口如何保存、清除命令列表引用，再收束这条局部分支的具体TODO。

[Bypass/Device独审](carla-bypass-device-callgraphs-independent-review-20261206.md)
现已支持上述局部源码次序；它仍没有证明实际调用者越界使用，也没有关闭全部T8。
元数据方向的下一步是[小型语义夹具计划](carla-daemon-semantics-fixture-plan-20261205.md)：
先在内存生成仅含目录、文件、链接和FIFO描述的约20KiB归档，并独立读回校验。
tar里的FIFO/link只是归档字节，不在宿主创建这些节点，也不会启动容器。
这一纯离线步骤可以实施；计划中的P来源取证和F真实HEAD是另外两项尚未获准的动作。
它们的命令表是计划，不是已经执行的日志；离线生成成功也不证明Docker语义已通过。

夹具计划独审列出[三个待修点](carla-daemon-semantics-fixture-plan-independent-review-20261206.md)：
保留HOME、分别说明Python测试与Docker CLI的资源限制、明确create“状态未知”的清理资格。
例如create超时且没有完整ID，只能记未知；它不能被当作“肯定没创建”后直接删除image。
这些都发生在计划阶段，没有执行来源取证或镜像操作。
纯离线A已由作者生成20KiB数据包并跑通21项测试，代码仍待独审。
context方向的[局部收束报告](carla-context-interface-capstone-20261205.md)给出了四项局部验收
和两条具体TODO；源码赋值/删除顺序与实际悬空读取仍需分别判断。

纯离线A已通过独审并合入，现在可以运行：

```sh
make test-carla-daemon-semantics-fixture
```

主目录实际21项通过、0skip、0.295秒；它与T9的29项、parent profile的16项分别记账。
`daemon_semantics_fixture.py`产生固定归档并独立读回核对，
`test_carla_daemon_semantics_fixture.py`验证损坏、链接/特殊节点、26条合成raw和授权伪造。
归档只有20480B，里面的FIFO/link是描述字节，不在本机创建这些节点；
测试既不load image，也不发HEAD。data-only packet有效与daemon语义通过仍是两个层次。
[实现报告](carla-daemon-semantics-offline-implementation-20261205.md)和
[独审](carla-daemon-semantics-offline-independent-review-20261206.md)保留了文件身份与独立重建结果。
[计划修订复审](carla-daemon-semantics-fixture-plan-independent-rereview-20261206.md)
现已关闭三项文字问题，真实P/F继续关闭。
下一步的B准备代码用假传输注入成功、超时、缺ID、迟到效果和清理拒绝，
验证原始事实与状态机；默认入口仍只PLAN_ONLY，执行入口仍PAUSED。
“计划文字正确”“假传输流程通过”“真实来源与HEAD通过”要分别记录，不能互相代替。

两路新代码的首轮独审已完成；native父限额P3已修正复审并合入，
B有限假传输的三发现也已全部独立关闭并合入；真实采集adapter仍未交付：

| 候选 | 文件怎么产生、有什么用 | 作者实际结果与边界 |
| --- | --- | --- |
| `3b47a24` 传输准备 | `observe_daemon_fixture.py`实现固定操作顺序、期限和清理状态；测试文件提供内存返回值，模拟超时、缺ID等失败 | 30方法通过；没有执行Docker或发HEAD，真实adapter仍未实现 |
| `a29fe15` 源码组合探针 | checker从七份固定本地源提取完整方法；C++ fixture用有类型的替代实现补足外部依赖；测试编译并运行这个小程序 | 7方法通过；执行的是部分源码组合，未编译UE或加载driver |

可以把第一项理解为用模拟回执练习一个操作流程：
如果“创建”超时而没有完整ID，就保持UNKNOWN，不能猜它没发生后继续删除image。
它验证的是程序如何处理已提供的回执，还没有向真实Docker取得回执的能力。

第二项则把真实源中的几段完整方法接成一个小程序，观察“绑定、读取、删除、提交”的顺序。
本例两个读取点都在command list删除前，删除后只比较context保存的地址值，
没有通过旧地址读取对象。因此“地址还留着”是观察结果，不能直接写成“发生了UAF”。
外部任务调度、device操作等仍由替代实现完成，真实线程、宏、ABI和传递调用尚待验证。
首轮独审找到四个具体问题，已交原作者修正：

- native测试开始前没有查全父进程限额。正式命令已经设限，但其他测试调用方式也要在
  创建目录和读取源码前拒绝缺失的限额；这次只用mock核对，不重复编译。
- B模块接受某些不合协议的结构值后，能写出自己都无法重放验证的失败回执。
- B模块单份输出都没超限，合在一起仍可能超阶段预算，最后抛异常而没返回失败回执。
- 环境输入先完整编码、之后才检查大小，检查来得太晚，需先限制输入成本。

这说明“现有测试通过”和“程序没有漏掉失败分支”不同。
独审的失败probe是问题复现证据，不能计入通过数量；修正还要由独审者再核对。
详细触发与实际退出见[native独审](carla-context-replay-binding-independent-review-20261205.md)
和[B传输独审](carla-daemon-fixture-transport-independent-review-20261205.md)。
主验收仍是5项关闭、16项开放，真实运行继续暂停。

父限额检查修正`c831125`已通过原审查者复核，P3 CLOSED并合入。
mock把“父进程限额”替换成不同的内存数值，检查不合格时是否在创建目录前拒绝；
合格时也只到模拟目录调用就停止。因此无需为这个小修正重新读取引擎源码或编译C++。
这9项与之前7项源码组合测试验证的事情不同，要分开记录，不能合称一次16项native通过。

现在可用这个独立入口学习并验证父限额检查：

```sh
make test-carla-context-replay-parent-gate
```

主目录实际9项通过、0skip、0.092秒。它使用`run_cpu_checks.py`中的固定mock类，
在专用Python进程设置两CPU/AS1GiB/CPU10s/core0/file16MiB，外层20秒；
不会创建native测试包或读取引擎源码。
新增`test-carla-context-replay-binding`和`carla-context-replay-binding-check`
分别用于源码组合CPU编译运行、源码核对与临时打包；本轮只检查了命令，
没有重新执行，它们会额外读取固定七源，不能当作上面mock入口的同义命令。
文件来源与用途见[组合实现](carla-context-replay-binding-implementation-20261205.md)、
[父gate修正](carla-context-replay-parent-gate-fix-20261205.md)和
[独立复审](carla-context-replay-parent-gate-independent-rereview-20261205.md)。
修改门槛后的完整native套件未重跑，完整test-local也未运行；原源码组合、
真实宏/ABI/调度/传递consumer的PARTIAL边界保持。

B方向已有修正候选`bcef575`，作者最终41项纯fake测试通过，正在原独审者复审。
因为这些操作回执全部提前存在内存里，程序可以在执行第一步之前，
先检查值能否写入协议、全部回执合计是否装得下、环境字符串编码是否超限。
超出界限就零dispatch拒绝，避免“做完了却写不出失败回执”。
这是有限合成脚本的检查方法；未来真实数据一边到达一边采集时，
仍需另外实现streaming、实际进程期限和文件发布，当前代码没有这些能力。
原缺陷与exit1证据保留，41项作者通过尚不能代替独立关闭三项发现。

B的[独立复审](carla-daemon-fixture-transport-independent-rereview-20261205.md)
现已关闭其中两项，但发现计数汇总还没有闭合。
可以理解为每张收据上的数都能填进表格，合计栏却可能装不下：
单条observed计数允许到9223372036854775807，多条相加后超过这个协议上限，
就会出现“回执写出来了，但校验器读不了”的情况。
这次只修改内存计数，没有真的制造巨大输出，也不修改本机限额。
原作者正在补“所有可能记录的计数合计”检查；超限应在第一项fake操作前拒绝，
原始数值不能悄悄截断。41项旧测试通过与新计数probe失败分别保留。
剩余这一项P2尚未独立关闭，真实adapter和主验收仍开放。

计数修正候选`655d8ea`已交付，作者最终50项纯fake测试通过，正在独立复审。
程序现在先为stdout、stderr各设一个合计栏，每加一条前检查剩余可表示额度。
即便某条操作最终因错误不执行，也先为所有可能的收尾记录检查计数，
防止执行到后面才发现写不出合法回执。新测试同时核对超限先拒绝、
刚好上限可保留原值，以及失败回执仍可重放；没有实际制造巨大输出。
独立审查尚未确认关闭，所以作者通过结果与P2关闭状态仍分开记录。

最终[计数复审](carla-daemon-fixture-counter-independent-rereview-20261205.md)
已确认原P2-1关闭、无新具体发现，B准备模块现已合入。可以运行：

```sh
make test-carla-daemon-fixture-transport
make carla-daemon-fixture-transport-plan
```

主目录测试实际50项通过、0skip、1.802秒，验证固定假回执、失败处理与重放；
计划入口只打印P5/F14/26HEAD及执行权限false，不创建目录、不联系Docker。
新计划入口第一次因协调者使用Python `-I`移除脚本目录而导入失败，
仅将Makefile改为`-E -B -S`保留本地模块路径后成功，已审module没有变化。
这次失败与修正已记录，不能把最终成功说成首轮就通过。

`observe_daemon_fixture.py`负责固定流程和回执，测试文件提供合成输入；
[首轮实现](carla-daemon-fixture-transport-implementation-20261205.md)、
[结构/容量/环境修正](carla-daemon-fixture-transport-fix-20261205.md)、
[计数修正](carla-daemon-fixture-counter-fix-20261205.md)说明了文件来源和用途。
下一步先写实际采集adapter的分阶段实现边界，再独审、编码和验证。
当前通过只说明“给定内存回执时，程序按规则处理”，尚不能向真实daemon取回执，
也不能证明本机来源可信或CARLA可运行。主验收仍5项关闭、16项开放。

下一阶段的[实际adapter方案](carla-daemon-local-adapter-plan-20261205.md)
已修订并通过定点复审，L0已有待审实现，其余阶段未实施：

| 阶段 | 要学和实现什么 | 仍不能证明什么 |
| --- | --- | --- |
| L0 | 纯内存记录格式、按流计费、失败预留、统一deadline | 实际读取或执行 |
| L1 | 文件描述符身份、持有文件、发布及磁盘采样 | 本机真实来源可信 |
| L2 | 固定子进程输出、回收、socket传输 | Docker/Go CLI与daemon实际兼容 |
| L3 | 将前面三层接成固定P/F流程，默认继续关闭 | P/F或production已获准 |

这是从“给定回执验证流程”走向“可靠地采集真实回执”的实施划分。
方案提出先做L0，但仍要等独审结论和具体代码任务；
本次只有链接、算术和空白检查，没有运行上述阶段的代码或真实P/F。

方案的[首轮静态独审](carla-daemon-local-adapter-plan-independent-review-20261205.md)
发现两处需补清，原作者正在修文档，仍未开始L0代码：

- L0要重算原始正文，却只收到了“文件名、大小、hash”这些引用描述。
  类似拿着书的目录而没有书页，无法核对正文；新契约要显式传入有界内存bytes，
  不能为补正文偷偷打开文件。
- 两块磁盘需要共用一份增长限额。P阶段如果每块分别损失5MiB，
  各自看都低于8MiB，合计却是10MiB，已经超限；另一块变空也不能抵消这块的损失。
  同一device只算一次，不同device的正损失要共同扣账，各自仍检查磁盘预留。

这些是未来实现的接口与算法问题，不是本机已经发生文件读取或磁盘增长。
这次没有测试、系统探测或真实P/F，方案修订还需要独立复审。

待审修订`ce33b73`已明确补充两点，原审查者正在定点复核：
L0直接接收有界内存正文，再重算hash和解析，缺正文就拒绝，不找文件补齐；
磁盘按device去重，分别保留足够空间，再将各自的正损失合并与唯一阶段额度比较。
这次只有6本地链接、固定命令数和整数向量等静态检查，
还没有L0代码或相应测试，也没有真实磁盘观察。
192KiB预留与P8/F16收尾记录的最坏schema，仍要在后续L0实现中给出并独审。

方案[定点复审](carla-daemon-local-adapter-plan-independent-rereview-20261205.md)
现已关闭两项问题，只说明接口和算法已讲清楚；L0代码任务才刚派发。
L0会把显式传入的bytes、计数和时间整数做成可运行模块，
通过模拟“读前申请额度、交回实际字节、短读/取消、失败收尾”验证记账。
时间也是传入整数，不读取系统时钟；磁盘也是传入样本，不接触真实磁盘。
实现报告还必须算出最坏情况下的错误记录大小，之后由另一位agent独审。
上述为L0派发时状态；现已交付候选，见下文。L1-L3及真实P/F仍未开始。

L0现在已由作者交付候选`dd7fc38`：module处理显式内存bytes，
测试提供chunks、时间整数和device样本，报告给出字段和最坏收尾大小。
作者最终42项通过，unittest计时0.087秒、含载入的wrapper计时0.161秒，
这两个数字量的范围不同，不能当成两次完整执行。
两位agent首轮独审发现4P2/1P3，作者已有v2修正，正在复审，主目录尚未合入代码。
看到作者提出“七类tail合计9088B”或“F receipt43500B”时，
应把它们当作需要核对的计算和实例，不能直接推断真实采集一定装得下。
L0也不证明真实CLI、文件身份、进程回收或socket行为；这些留给后续L1-L3。

两份独审指出了新的失败边界，原作者正在一起修正：

- before与after目录信息发生变化，本应保留两份原文并标记失败；
  当前即使调用fail，codec仍不能把这份失败记录打包交付。
- 主记录写PID42/退出0，CONTROLLER尾部却能写PID43/退出1而通过，重复事实没有绑在一起。
- SOURCE明确写DRIFT，顶层却仍是UNVERIFIED，已知失败没有进入“不完整”的状态。
- 两份清单各自合法，共513行时，已经收下的原文无法封装成失败回执。
- 清单有效源行还没有与其他正常记录、容量预留、收尾共用一份记录额度。

对应证据见[codec独审](carla-daemon-local-records-independent-review-20261205.md)
和[预算独审](carla-daemon-local-records-budget-independent-review-20261205.md)。
独立probe中的FAIL/ERROR，或“测试OK但成功复现错误”，都要看断言意图；
它们不能计成修正已经通过。五项仍待修正与复审，真实采集仍未开始。

作者现已交付v2修正候选`c951cd9`，最终56项纯内存测试通过，正在两路定点复审。
“实际见到的行数”和“取得正常容量配额的行数”分开记录：
例如两份清单共513行，27182B原文全部保留，其中502行取得容量、11行只作拒绝诊断，
不能把11行删掉，也不能写成513行都获准正常处理。
HEAD前后漂移也保留各自原文并明确不完整，controller重复描述则必须与主体一致。
记录结构增加了新字段，所以schema明确升级v2，旧v1由新reader拒绝，
不能把正常输出字节变化说成完全没变。
首轮五触发的FAIL/ERROR、旧42项通过、修后56项通过分别记录；
五项独立关闭尚未确认，L0代码仍未合入。

## InitGPU 新入口怎么看

```sh
make carla-initgpu-lifecycle-check
make test-carla-initgpu-lifecycle
```

第一个命令实际已返回 `INITGPU_LIFECYCLE_PATCH_CHECK_PASS`：
固定六份源码仅在临时副本应用补丁，另外核对真实Pipeline析构守卫来源。
第二个运行Construction和生命周期两个测试模块，包含有界CPU编译与模拟driver叶节点。
它们也已加入 `make test-carla-compat`；无需连续重复运行三个入口来累加通过次数。
主目录完整兼容入口实际一次运行483项通过、无skip、130.378秒；
前面的471项属于旧版本结果，两者不相加。

看到 `bootstrap_factory_supported=false`、`ue_build=UNBUILT`、
`proposal=UNAPPLIED` 和 runtime false 是当前真实边界。
“Failed且对象保留”的测试通过，表示没有越权销毁，不表示初始化成功或CARLA可运行。
