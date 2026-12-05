# 运行前提 T8：实际线程启动修正

日期：2026-12-05，本机 DGX Spark。工作树沿用
`/home/my/orca/workspaces/my-ad/carla-ue-compute-context`，没有另建 worker/worktree。
先读协调者 main `098f8eac15347429def8cb0b1c29a8914aa57c7e` 的剩余契约、
TODO、W/H、H 报告、producer/callback 源码说明和 isolated-build 契约，再以
`6a5f4db` 将 main 合并到本分支。唯一冲突是 H 报告的追加集成历史，保留双方内容；
合并后相对 main 没有代码差异。没有修改 main 或正在使用的 E5 执行文件。
Orca 派发 pane 仍附着 `carla-ue-worker-wiring`，实际执行不在该目录：
本次 `exec_command(workdir=...)` 的 `pwd -P` 和 `git rev-parse --show-toplevel`
都返回 `/home/my/orca/workspaces/my-ad/carla-ue-compute-context`。
没有更名 workspace；执行目录与分支均按实际记录。

## 第一项实际实现

Linux 的 canonical `Queue::start_locked()` 改用现有系统 `pthread_create`，
不是另一条队列。该 API 用返回的错误码表示创建失败，不需要 C++ exception。
`__linux__` 分支包括 DGX Spark，不限定模拟器或 fixture。

```text
caller 持同一 Permit -> submit -> nothrow Job allocation
 -> pthread_create
    非零：没有 queued_、没有 accepted Ticket、没有 backend commit
          -> Declined -> 原 permitted caller fallback_with 一次
    零：记录 worker_started_ -> 发布唯一 waiting slot
        -> 原 worker loop / TLS / commit / backend_returned / consume
 -> close
 -> 已创建的 worker 以 pthread_join 恰好一次，返回零才发布 joined_
    未创建过 worker 时关闭无需 join，不使用失败的 handle
 -> 全部 Permit scope 退出 -> owner retire -> 三阶段清理
```

`pthread_t` 只在创建成功后用于 join；未成功的输出不是有效 worker handle。
创建在 queue mutex 内，真实新线程先等待同一 mutex；成功前不发布任务。
shutdown 的 close 同步排除之后的 startup，原 shutdown mutex 序列化 join，
不持 queue/Permit/Gate mutex 跨 join。非零 join error 保留未 joined/sticky failure，
不会伪造成功或继续 owner retirement。没有 detach、timeout-return、强制释放、
同一接受请求重试或新队列。新的独立 caller 操作可以在先前启动失败后再次启动；
原失败调用只 fallback 一次。

worker 本体仍使用原 `run()`，在实际线程中设置
`std::this_thread::get_id()`，读取仍由 queue mutex 同步。
真正授权仍检查原 typed TLS `current_queue()==this`，不比较可复用 thread id。
TLS 保持到 thread-exit destructors，退出回调 self-join 拒绝仍在 shutdown mutex 前。

其他平台的 exception-enabled 分支保留 std::thread/catch。
其他 no-exceptions 平台没有已审 error-returning launcher，明确预接受 Declined，
不再尝试可能 terminate 的 std::thread constructor。
这没有承诺修复 Gate/snapshot 分配、mutex/CV 初始化或其他标准库无异常失败。

## 文件与验证方式

| 文件 | 实际用途 |
| --- | --- |
| `scripts/carla/carla_compute_worker.h` | 同一共享 core 的 Linux start/join 和其他平台保守路径 |
| `tests/carla_compute_worker_fixture.cpp` | 原有 Observer 新增 commit/fallback commit 计数，协议不变 |
| `tests/carla_compute_worker_start_fixture.cpp` | 复用实际 canonical fixture、legacy facade，link-wrap pthread API；没有模拟 queue |
| `tests/test_carla_compute_worker_start.py` | 同一 API 边界的异常开启/关闭两种 C++ 原生配置 |
| 本报告 | 实际命令、失败修正、输入身份和 T8 分项边界 |

linker `--wrap=pthread_create` 到达 production core 实际调用的 API 符号，
只在该边界返回确定的 EAGAIN/EPERM/EINVAL。不是 `inject_start_failure()` bool，
不耗尽系统线程或改变系统限额。未故障的调用经 `__real_pthread_create` 创建
真正 joinable 线程，join 也经过 `__real_pthread_join`。
这验证返回错误策略，不声称本次真实内核发生了资源耗尽。

新 fixture 对每种返回错误确认没有 accepted Ticket/backend/commit/完成事件，
保持有效 owner Token；实际 caller fallback 有且只有一个 commit/执行/结果消费。
同时验证 foreign service/caller 和 fallback recursion 拒绝、close/destructor 不 join
失败 handle、后续独立请求正常启动、真实 worker id、成功 join 一次、重复关闭不重复 join。
既有场景复用到新的 pthread core：队列满、取消/先 consume、接受后 drain、
recursive callback、native TLS exit callback、join 后线程 ID 复用。
legacy facade 的 OS-start error 也走同一个 core 和原 fallback。

新测试编译两种配置，均有 `BUILD_FLAGS`：
`-std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread
-fno-elide-constructors`；无异常配置再加 `-fno-exceptions -fno-rtti`。
legacy facade 本身既有 try/catch，按既有 contract 只在 exception-enabled 配置链接；
canonical typed service 两种配置均执行 startup success/error。
现有 native helper 保持最多 2 affinity CPU、AS 1 GiB、core 0，
compile wall/CPU/file 45s/35s/64 MiB，run 10s/5s/4 MiB，保留更紧继承限额。

实际运行：

```text
python3 -B -m unittest -v tests.test_carla_compute_worker_start
  Ran 3 tests in 7.242s，OK，0 skipped
python3 -B -m unittest -q tests.test_carla_compute_worker_start \
  tests.test_carla_bridge_cpu_native tests.test_carla_bridge_cpu_runner
  Ran 50 tests in 26.063s，OK，0 skipped
```

之前组合运行 W/H/V 时，新 start-test 的 no-exceptions 编译误链接 legacy
try/catch，setUpClass 失败；其余 W 7/H 8/V 14 方法实际全通过，无 skip，
但该次整个命令为 FAILED，不记为组合通过。
修正按上面的既有 facade contract 分开链接后，新三方法和后续五十方法通过。
不能把这些重复运行相加为一个更大的套件。

## 输入身份

首次线程实现的 canonical W 为 20420 B，
SHA256 `81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8`。
以下依赖此时未改：

| 输入 | SHA256 |
| --- | --- |
| H 6210 B | `296f67af924f03f1da275fa21482b0ae47d4a2c921f052bb03ba8944c18cd90b` |
| owner 19128 B | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |
| V | `24380f1ffec5f7dbe0227ed06ea5f5f75ecd6c15e3b2324b0616587b961e0354` |
| G | `6cb15d6aaa0066abf51d787f547de0c1119f558fcbcccba8ff0b6f647b1f40a5` |
| A/H patch 10083 B | `0e39bfba999d09dad7bd10285fc85ef76c3eded23d0d83615e7f8d70e573c53f` |

E5 正在使用旧 source commit `866f4c4` 的固定输入。
它的 prepare/build 结果不能认证这里的新 W；后续由协调者冻结新 catalog/cohort，
独立复审后对同一最终输入重新编译/链接。本分支没有修改 E1/E2/E3/T7 helper、
catalog、Makefile、原 receipt 或 build003。

## T8 证据矩阵

路径均相对于 ORIGINAL 的 `Engine/Source/Runtime/`，行号指原始字节；
提案锚点是 canonical checker 的明确函数，不把提案称作已运行 UE。

| 项目 | 已有实际实现/锚点 | 仍缺的具体代码或证据 |
| --- | --- | --- |
| T8.1 | 本次 Linux `Queue::start_locked/shutdown/run_native`，真实 API 返回错误与线程 success/join CPU 验证 | 独立 review、最终 UE 新 cohort 编译/链接；其他平台 launcher；无关 allocation/mutex 失败不在此恢复范围 |
| T8.2 | G `propose` 在 DynamicRHI.h:1136 的 global compute 前 enrollment；PSC:3232/3261、2018/3940 的正常/graph/pool/precache 保留父 Permit | 有界选定路径以外的 plugin/direct manager 调用尚未全部纳入；不能称全程序 producer closure |
| T8.3 | H 外层 VP:3149 先 Token/Call，再 Device，覆盖 map publication、RHI ref 构造/local guards；G 父 Permit 覆盖 caller/task tail | VulkanDynamicRHI.h:265 的 raw GetDevice、Device.h:483 的 raw GetPipelineStateCache、VP:1104/1125 和 Shaders.cpp:259 的最后引用析构仍无外部 borrow authority |
| T8.4 | Context 在 RHI 构造早于 SelectDevice，G 只在成功初始化后 publish；本次新增构造 null 检查、正常 join/retirement 后的 partial cleanup sticky 拒绝与 AlreadyClosed 回归 | VulkanRHI.cpp:829 SelectDevice 可以 null-return；Device.cpp:1174 CreateDevice 先于 manager/context 初始化，1285 PostInitGPU 才返回；完整 partial-init/replacement rollback 仍缺阶段账本 |
| T8.5 | H helper 第一条授权检查早于 VP:440 GraphicsCreateLock；W 拒绝 backend recursion/self join；V nonnull allocator capture decline 原 caller | VP:3166 caller Write 和 3264 cache Shared 跨 worker wait；debug/log/ensure/stack/FMemory/LLM/layer 的传递等待仍未证明，原 guard 不可擅自释放 |
| T8.6 | W/V exact VkResult/handle；H Record 后 loss/success-null abort，不 publish 假 ref；原 VP:3345 SetValid(false) | ordinary error/non-null 最终经 VP:1104 deferred deletion，需要 Device 和 caller 引用尾部安全；不能凭 CPU ledger 声称实际 driver handle 清理已验收 |
| T8.7 | G drain_scheduling/PSO flush/drain -> H shutdown_and_retire -> W join/Permit scopes -> A 三阶段；新增真实 join-error 与 fail-closed retirement child | 全部实际 getter/producer/partial-init 仍是组合前提；选定片段编译不是整个 Shutdown TU/runtime 证明 |
| T8.8 | 新 W identity、legacy snapshot runner 和 H/V dependent CPU checks | coordinator 最终冻结/独审、实际同 cohort TU/PCH/final-link；旧 E5 不能转认新输入 |

以下记录本次追加的窄接线修正与选定源验证。
ORIGINAL 补丁保持 UNAPPLIED，完整 UE bridge NOT_IMPLEMENTED/UNBUILT，
profile/runtime/GPU/CARLA/product 均 false，TSAN NOT_RUN，实际运行阶段仍暂停。

## 追加的 T8.4 实际失败边界

原始 `VulkanRHI.cpp:559-560` 构造尾部直接执行 CreateInstance/SelectDevice；
CreateInstance 的错误分支可 RequestExit 后 return（:805-813），SelectDevice
在没有物理设备时同样 return（:829-842）。继续返回一个缺失 Instance/Device 的
C++ 对象不能成为初始化成功的证明。`InitInstance:912-924` 随后会调用
`Device->InitGPU()`；`Shutdown:603-620` 甚至在原 check(Device) 前可能 SavePipelineCache。

默认关闭的服务提案因此增加三个实际检查，全部位于原六文件中的 VulkanRHI.cpp：

1. CreateInstance 返回后检查 Instance 非空，才允许进入 SelectDevice。
2. SelectDevice 返回后检查 Device 非空，才允许构造函数正常完成。
3. Shutdown 先真正 shutdown/join Context，再通过原 serialized retirement 和
   AlreadyClosed 分支；在获授权的退役作用域中才检查
   Device/GIsRHIInitialized。缺失或尚未初始化时记录 sticky IncompleteCleanup，
   然后 abort；不进入 rhi_device_cleanup、SavePipelineCache 或 Device 解引用，
   不伪造初始化成功或资源清理完成。

这三处是明确的失败终止政策，不是 partial initialization recovery。
`GIsRHIInitialized` 是实际既有初始化标志，不是一个新造的 readiness manifest，
也不是允许 caller 绕过 worker 身份的 bool。正常分支仍使用原
shutdown_and_retire；原 direct-first Destroy 的 sticky rejection 不变。
完整阶段性 InitGPU rollback、崩溃后恢复和静态 Device 的 replacement 仍未实现。

实现位于 `check_owner_adapter_patch.py::wire_service` 的确切插入与 A/H artifact。
只有实际应用后的 VulkanRHI.cpp 改变；另外五份应用结果与首次 H proposal
完整字节相同，尤其完整 compute wrapper body、driver dispatch/allocator/cache/
flags/锁序和 shipping 分支没有变化。没有新宏或 include/install 接口。
最初从已补丁文本重新生成时带入两条多余空行；完整应用结果比较发现并去除，
最终只替换 artifact 的 VulkanRHI.cpp compact delta，其他五段保持原字节。

## API join 失败与真实选定路径复验

`pthread_join` 的 link wrapper 现可在真实调用边界返回 EDEADLK。
两个编译配置都验证 shutdown 为 false、joined 为 false、第二次 shutdown
不再调用 join、Gate 仍 Open、零 owner cleanup。
独立 child 在这个状态调用真正 `Service::shutdown_and_retire`，预期 SIGABRT：
`require(shutdown())` 必须停止而不能请求 Gate retirement。
core=0、原 CPU/AS/wall/file 限额保持；另一个保留状态 child 用明确 `_Exit`
结束而不把未 join 的服务标成安全析构。它输出 RETAINED，不输出 PASS。
没有资源耗尽、系统配置改变或 detached worker。

选定源码测试新增两项，仍编译相同 canonical W/H/V：

- 实际已补丁 wrapper/manager 的八次 compute 调用中，四次启用服务的启动
  真正到达 `pthread_create` 边界并收到 EAGAIN，四次 disabled 原 caller；
  全部一次 commit/一次 body/一次精确结果、八次 cache hit，并完成真实正常关闭。
  原输入地址/guard 和 callback recursion 断言继续生效。
- 从实际补丁提取构造尾部和 Shutdown 前缀，使用小型 UE 对象 shim 与明确
  abort sink。missing-instance、missing-device、partial、shutdown-null-device
  四条路径在三个 cleanup stage Pending 时终止；构造失败保留 Gate Open，
  partial Shutdown 保留 Closing/IncompleteCleanup/Unrecoverable。
  完整初始化路径真正经 Context shutdown_and_retire 后执行同一 canonical
  三阶段，再把 Device 置空、初始化标志清除后重复 Shutdown，确认 AlreadyClosed
  在任何新 Device 读取或清理之前正常返回。

第二项没有编译完整 UE 构造、InitGPU 或 Shutdown TU。abort sink 是 fixture，
不是原引擎错误处理成功；这些已标注的 CPU 结果只证明选定检查与协议接合。

```text
python3 -B -m unittest -v tests.test_carla_compute_worker_start \
  tests.test_carla_ue_compute_context_source tests.test_carla_owner_adapter_patch
  Ran 20 tests in 20.554s，OK，0 skipped
  当时 start 4 + source 9 + owner patch 7；partial 检查为首次顺序，下面修正后定向复验
python3 -B -m unittest -v tests.test_carla_compute_worker_start
  Ran 5 tests in 7.208s，OK，0 skipped
  包含两个编译配置的真实 join API error 与 shutdown_and_retire 预期 SIGABRT
python3 -B -m unittest -v \
  tests.test_carla_ue_compute_context_source.UeComputeSourceTest.test_selected_constructor_and_shutdown_reject_missing_or_partial_device \
  tests.test_carla_ue_compute_context_source.UeComputeSourceTest.test_wiring_mutations_are_rejected
  Ran 2 tests in 5.582s，OK，0 skipped
  最终 artifact；partial 检查在 serialized retirement 后、资源清理前，含 AlreadyClosed 回归
python3 -B scripts/carla/check_owner_adapter_patch.py
  OWNER_ADAPTER_PATCH_CHECK_PASS，6 sources / 357351 B
  原始 UE HEAD 5502950e1644fc3863fbd7274150d36c7ff3523c
  UNAPPLIED/UNBUILT/bridge NOT_IMPLEMENTED，profile/runtime/GPU/product 全 false
git diff --check
  PASS，默认规则；没有排除路径或更改 whitespace policy
```

二十项之后 artifact 去除的两条空行不属于任一编译提取函数。
在提交前自查中发现 partial 检查若放在 retirement 前，会改变 AlreadyClosed
并可能在并发 Shutdown 时读取正在改写的 Device；这不是已审主线回归，
而是本次未提交初版的缺陷。最终将检查放到原退役序列之后，记录 sticky failure；
上面两个定向方法编译并验证最终 artifact、正常/partial/重复 Shutdown 和负测。
最终 setUpClass 也重新执行完整 canonical check_hooks 和六文件身份/结尾 drift 核对。
没有重复大套件或以旧运行
冒充新 W 的 UE 编译/链接证据。E5 frozen 输入和已有 SOURCE_COMMIT 不变。

最终 canonical W 保持首次线程提交 `74fb2ffe1e308beef3ecfcc16b12fde3fd81e8ae`
的 20420 B/hash 不变；H/owner/V/G 同上。最终 A/H patch 为 10304 B，
SHA256 `34717bac9dcc0849f057c7d925321410e67c67b08daa7e5e389e856757eb1e2e`；
checker SHA256 `85ca562ff4af50d7f5793ce98ae4c82cd4cc7068b565beb793575f918a0e8708`。
实际临时 VulkanRHI.cpp 为 90185 B，
`563db1e046acb3ccb9a3ab54472ee3cd8d0dfb0e2f21e828b42f7a263ee196bf`。
两个定向方法之后只把检查旁的注释从“leader”澄清为“retirement serializes”；
没有可执行 token 改变，最终临时应用和 check_hooks 再次核对。
Pipeline.cpp/Pipeline.h/其他三份输出与 H 首次报告的身份相同。
仍为三个 compact binary delta，无 literal UE 源码。

## 其余 T8 的具体后续

T8.2 的 G 提案已覆盖正常同步、graph、pool、precache、file-cache 和 global
compute wrapper 的选定路径；本次没有改 G 的 controller 或登记协议。
缺口具体包括能直接持有 `FVulkanPipelineStateCacheManager*` 并调用其 public
GetOrCreate 的外部代码，以及 `GetDynamicRHI`/platform interface 后的 raw getter。
要补齐需先固定允许的 producer/module/plugin 范围，并把同一 G permit 显式
传播到这些入口；只在 getter 内 fresh-enter 不能保住返回后的原始指针。
未知插件不能因本次有界选定搜索没有命中而视为已关闭。

T8.3 的 raw getter 和返回引用是实质性剩余实现。
`FVulkanComputePipeline::~` (:1125) 先 Device->NotifyDeletedComputePipeline，
基类析构 (:1104) 再用 Device 的 deferred deletion queue；
`FVulkanShaderModule::~` (Shaders.cpp:259) 使用类的静态 raw Device。
G compute parent 结束之后，外部 RHI ref 仍可活着。修复需要同一外部 publication
的资源 borrow/last-reference 授权，并防止 owner cache 持有资源造成永久循环；
必须决定 cache drain 与最后引用 release 的所有权顺序后才能安全改析构。
本次没有通过复制 Gate 状态或静默泄露一个 Device registry 来掩盖这个缺口。

T8.4 除本次三处 fail-closed 外，还需把 InitGPU 中每个成功阶段对应到可执行的
rollback/retirement 政策：CreateDevice (:1174)、memory/fence/staging managers、
render pass/descriptor/bindless/pipeline managers、ImmediateContext (:1232)、
default sampler/texture、raytracing、PostInitGPU (:1285)。
静态 `FVulkanShaderModule::Device` 的代次与残存资源也必须在 replacement 中处理。
G 的新 publication generation CPU 验证不能代替这些 UE 静态状态的重绑证明。

T8.5 的实际等待链不能用本次线程创建成功关闭。
已保留的 caller ComputePipelineLock Write (:3166) 和 cache Shared (:3264)
跨越同步 worker wait；不能为通过测试释放原 cache/module guard。
VulkanConfiguration.h:68-85/255-287 可将 allocator 展开为实际 callbacks，
Memory.cpp:5165-5251 的 Alloc/Realloc/Free 持 GMemMgrCS 进入 FMemory/LLM。
nonnull allocator 本来就由 V capture decline，回原 caller，不改变 allocator。
Debug.cpp:158-236 的日志/ensure/stack 路径与 command wrappers:773-825 的
FWrapLayer 仍可能被真正 driver/layer 调用；B 提案修的是状态并发，未穷尽所有 sink。
还需把目标有效宏/实际 callbacks 与 FMemory/LLM、日志输出设备和 stack/ensure
的具体等待依赖绑定；未知 sink 不改记 READY，也不虚构已观察到真实 UE 死锁。

T8.6 的普通 error/non-null 保留在原 Pipeline 对象中，原 SetValid(false)
仍在 :3345-3351；其最终处理经过上述 deferred deletion 与 Device 寿命。
本次不新增 vkDestroyPipeline 或猜测 driver result，不在 wrapper 中偷偷清零
错误 handle。CPU ledger 只证明一次结果交接；实际错误资源释放还依赖 T8.3。
lost/success-null 原有显式 fatal containment 继续阻止正常 map publication。

T8.7 的单 core/Permit/G drain/H join-before-retire 在 CPU 与选定片段中保持；
新 join-error negative 进一步证明失败不发清理许可。仍须由同一最终 UE cohort
证明实际 callback/producer/ref tail 先决条件，不能从 selected Shutdown 前缀
推断整个对象生命周期都通过。

T8.8 交由协调者安排当前新 canonical/patch 的独审和最终冻结。
T7 final link、E1/E2/E3 catalog/evidence、root TODO/契约/Makefile 均未编辑。
没有在 E5 active 期间再次 merge main；后续 main 文档推进不被本分支回退。
不是全部 T8 完成，运行阶段仍 PAUSED。

## 选定来源与读取范围

ORIGINAL 路径仍为 `/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`。
A/H 六份和 G/B 四份由现有 checker 的固定身份读取验证；包括故意 dirty 的
Pipeline.cpp 139283 B、
`63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`，
没有用 Git pristine 替换。补丁只应用到小临时副本。
额外定点阅读/哈希如下，没有 full engine/artifact scan：

| 相对于 VulkanRHI 的来源 | Bytes | SHA256 |
| --- | ---: | --- |
| Private/VulkanShaders.cpp | 31490 | `0f6b4c9e84775266a6a88768ee88936b37c13b674892465a308ec4d944a3fd01` |
| Private/VulkanMemory.cpp | 192128 | `bf985e30f46377d8693f49aabf1fe82ba6f95f24bcd4c5428e143f47fd7d93a9` |
| Private/VulkanDebug.cpp（已在 B 中） | 169810 | `e3f74ff5c5d132e396b7ec822bea0482fe0bf00b8b657e9373c2fe0a378fd254` |
| Public/VulkanConfiguration.h | 8099 | `6d689ab03baf5fff1145b8ddc76df2d20b192747398c5b2c2bf86c222878dacb` |
| Private/VulkanCommandWrappers.h | 129658 | `f48aac5067168bc7ea6209535742fd0fec771d27aa92106414537e63bfee1bdf` |

连同十一份 V 的本地 Vulkan 声明，共 25 份去重小文件、2228871 B；
单文件最高 1007428 B。重复定点阅读、identity/apply 核对、CPU parser 读取
仍在本次 16 MiB 累计 source-read 界限内；H/source fixture 先复制固定十一头，
后续编译读取临时副本。没有 UE translation-unit compiler/preprocessor/UBT/UHT、
完整 preparation、Docker/Craft、Vulkan loader/driver/GPU、生成 UE/CARLA、
网络下载/安装、system config、ORIGINAL/prepared/build003/old receipt 写入。
