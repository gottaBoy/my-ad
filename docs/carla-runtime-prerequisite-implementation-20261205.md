# 运行前提 T8：线程启动与选定 compute 资源寿命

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

本表和“其余 T8 的具体后续”保留前两次提交时的历史边界；
本次 resource 实现后的边界以文末新矩阵为准，不把旧缺口文字冒充当前代码。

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

## 本次 T8.3 的实际资源接线

任务 `ctx_8c11b374f91c` 沿用同一分支，没有再 merge main 或创建 worker/worktree。
保留 `74fb2ff`、`58f20c3`。协调者批准的接口方向见 `msg_cd5bcdd0a4ba`：
扩展现有 G State、由已经 Executing 的父 Permit 铸造 move-only ResourceLease，
把同一父授权显式传过 H 的 virtual 边界，并接入实际资源/析构/cache 关闭路径。
这项批准是隔离实现方向，不是最终安全验收。

新的 canonical 代码仍只有现有 G/H 两个头，没有第二个 controller、请求队列、
raw-pointer registry 或新安装头。`check_compute_resource_patch.py` 是生成与核对
实际源码提案的窄 helper；`ue-compute-resource-lifetime-default-off.patch` 是
10 个 compact Git binary delta，12636 B，无 engine literal payload。
两个新 C++ fixture 和两个 Python 测试分别执行同一 canonical 协议与实际选定
UE 类/函数。它们不是另一份 queue/protocol 模型。

组合顺序是：精确当前 ORIGINAL → 已提交 G patch → 已提交 A/H patch →
新的 resource overlay。G/AH 的 target set 不相交。B Debug patch 只改
VulkanDebug.cpp，与此 overlay 的全部 target 不相交，可以放在 resource 前；
本轮重放直接验证 G+A/H+resource，不将“不相交”称为新增完整 B 编译证明。
G 的首 include 修正先独立提交为 `09cc2d3`，协调者已审并合入为 `f5993ac`，
独审记录 `98c5984`；不重放或改写运行中的 E5。

### 精确 canonical API

```cpp
Controller<T>(size_t parent_capacity = 4096, size_t resource_capacity = 65536);
ResourceLease<T> Permit<T>::borrow_resource();
T* ResourceLease<T>::access() const;
T* ResourceLease<T>::access(Key expected) const;
ResourceWake<T> ResourceLease<T>::wake() const;
void ResourceWake<T>::notify() const;
template<class Progress> bool Retirement<T>::drain_resources(Progress&&);
bool Controller<T>::cleanup_ready(const T* expected_owner) const;
ComputeContext::Call(ComputeContext&, carla_owner::Token&,
                     carla_parent::Permit<FDynamicRHI>&);
carla_parent::Permit<FDynamicRHI>& ComputeContext::Call::parent() const;
carla_parent::ResourceLease<FDynamicRHI> ComputeContext::Call::borrow_resource() const;
```

Lease 的 private 字段是同一 `shared_ptr<detail::State<T>>` 和精确 Key。
G 已独占 adopt 的真实 owner 只有 Retirement 能 delete；resource count 非零时
`cleanup_complete(true)` / `destroy()` 都拒绝，所以 lease 保留的是 owner 寿命。
Wake 只有稳定 State 和 Key，不增加 resource count、没有 pointer-fetch API，
旧代次或 Deleted 后通知无效。它不能成为新请求或新资源的授权。

只能从有效的 Executing 父 Permit 铸造 Lease；Accepted、Consumed、foreign、
stale、Failed 或资源容量已满均不能铸造。Closing 若发生在父请求接受之后，
该父请求仍可完成资源创建；关闭后不能 enroll 新请求。resource 另有固定容量，
epoch 到 UINT64_MAX 时 sticky ResourceEpochOverflow，绝不 wrap。
已有 Lease 的 cleanup access 在 Closing/Failed 仍有效；失败不撤销最后引用的
清理权，也不把 owner 标为已安全销毁。这里不承诺无异常 allocation/mutex 恢复。

H 的 parent()/borrow_resource() 只允许原调用线程，backend TLS 中拒绝。
保留原两参数 Call 给既有 portable/CPU 接口；新实际资源路径必须用三参数版本，
缺父授权不能走 resource factory。输入 raw shader 仍要求调用者先持有合法 RHI ref；
本实现不能让已经悬空的 C++ 参数重新有效。

### 实际 UE 接线与顺序

DynamicRHI.h 新 virtual 明确接收同一 Permit：
`CarlaCreateComputePipelineState(FRHIComputeShader*, Permit<FDynamicRHI>&)`、
`CarlaCreateComputeShader(TArrayView<const uint8>, const FSHAHash&, Permit<FDynamicRHI>&)`，
以及 `CarlaDrainComputeResourcesForShutdown(Retirement<FDynamicRHI>&)`。
不支持它们的 RHI 默认 abort，不猜 RHI ref。global compute shader wrapper
先 G enroll/access，再读 GDynamicRHI/virtual 调用；原先无父授权的 Vulkan compute
virtual 和旧 compute module GetOrCreateHandle/CreateHandle 明确 fail-closed。
pre-publication InitGPU/bootstrap shader creation 因而仍不支持。

Vulkan 的 GetCarlaComputeDevice、Device::GetCarlaComputePipelineCache 和 manager
入口先核对真实 owner/generation，再读各自的 Device/manager 字段。
pipeline outer/三个 manager 路径还核对输入 shader 的 ResourceAuthority，
在 ResourceCast、shader key/metadata 或 FRHI shader AddRef 前拒绝 foreign shader。
compute GetLayout/GetHandle/Bind 通过自身 Lease 验证 owner；调用者仍须持有该 ref，
这不能代替对所有 public raw getter/插件调用的覆盖。

```text
global shader / G-retained pipeline call
  -> 同一 G accepted Parent.access（含任务 scheduling/consumer 尾部）
  -> parent ResourceLease 验证 owner + shader 所属代次
  -> A Token.first_access -> H Call(context, Token, Parent)
  -> checked manager -> factory / cache hit
  -> 原 W/V worker 或获授权 caller fallback（commit/returned 唯一仍归 W）
  -> 精确 VkResult/handle -> map/RHI ref/local guard -> Parent consume/tail
  -> resource Lease 独立留在返回对象中，跨越 Parent 退出

RHIExit: G close -> scheduling drain -> 原 PSO shutdown/flush -> parent drain
  -> 检查 game/render affinity 和真实 extended-lifetime count
  -> Context shutdown/drain/真 join
  -> swap 掉 owning pipeline/shader cache refs（锁内仅 swap，锁外 release）
  -> 提取并锁外 release shader 的 owning Module refs
  -> G drain_resources：
       锁内先记 epoch -> 锁外原 ImmediateFlush(FlushRHIThreadFlushResources)
       -> 锁内原子核对 count/epoch，必要时 CV wait；无 polling/新队列
  -> 外部最后 Release：先复制 Wake，再 atomic decrement/MarkForDelete
       -> 只用局部 Wake 通知；之后绝不再访问 this/member/virtual
  -> 实际 DeleteResources/析构/manager notify/deferred enqueue 全结束
  -> resources == 0 / cleanup_ready -> A retire/三阶段 -> Device clear/delete
```

实际类序不能简化：`FVulkanComputePipeline` 第一基类为 FVulkanPipeline，
第二基类为 FRHIComputePipelineState。C++ 逆序析构先释放 FRHI compute shader，
再进入 FVulkanPipeline；Lease 是第一基类的第一个成员，因此最后才释放。
shader 的 Lease 是 FRHIResource 的第一个成员，TVulkanBaseShader 的 Vulkan
shader base、FRHI shader data 和 FRHIResource 析构尾部均仍持有 owner。
Module 的 Lease 是 FThreadSafeRefCountedObject 之前的 private 第一基类，
连 refcount base 的析构检查也先于 Lease 释放。

原 ComputePipelineEntries/ShaderFactory::ShaderMap 都是 raw map，不能把 Reset
当作 Release。提案只把 compute pipeline entries 改为 owning TRefCountPtr；
shader factory 保留 raw index，另持有必要 compute owning refs。
shutdown 锁内 swap/raw-index Reset，锁外释放实际 owning refs；不对 raw entries
额外 delete/Release。shader 的 ShaderModules 本来就是 owning TRefCountPtr map，
先提取再锁外释放。NotifyDeleted/OnDelete 只移除仍指向自身的 entry，避免旧对象
误删同 key 的其他 entry。runtime RebuildCache 的原路径没有这套 handoff，
在本 profile 明确拒绝；没有试图在持 map lock 时等最后析构。

选定 compute Module 用 instance Device 和对应 Lease，不读写静态 Module::Device。
其他 graphics/ray-tracing module 仍是原路径，静态绑定/replacement 未在此闭合；
它们不能因 compute instance lease 已实现而被宣称安全。

RHICommandList.cpp:1091 的 Submit 要求 rendering thread；:1186 的实际
`bIncludeExtendedLifetimeResources = (GRHIResourceLifetimeRefCount == 0)` 表明
正的 global lifetime hold 会让 delete queue 保留资源，而且不会自动发本 Lease wake。
因此本提案在 cache release/wait 之前，以及每次 progress 内，显式拒绝非
game+render 可用线程或非零 global count，记录 sticky cleanup failure，保留 owner
并 abort；不清零真实 global、不假装 flush 全部成功。尚未实现跨线程调度或绑定/
释放所有真实 extended-lifetime scope。普通 error/non-null handle 仍进原 deferred
enqueue，未清空 handle 或加 vkDestroy；loss/success-null containment 保持。

### 测试范围与真实命令

core fixture 执行 canonical G/W/owner 和真实 native worker；选定源 fixture 从
临时应用后的完整 class declaration/base/member 和函数体生成 include。
它实际编译 FRHIResource、FRHIShaderData/Shader/ComputeShader/ComputePipelineState、
FVulkanShader/TVulkanBaseShader、FVulkanPipeline/ComputePipeline、Module 和真实
FThreadSafeRefCountedObject；使用真实 factory template、析构、cache helper、
manager 路径、global shader wrapper、RHIExit progress 片段。最后增加了固定
RHICommandList.cpp 的完整 ImmediateFlush body、原 extended-policy assignment、
Submit 的 affinity statement 与原 resource deletion while-loop。
实际 FRHIResource::MarkForDelete/GatherResourcesToDelete/DeleteResources 也被编译。

UE containers/lock wrappers、shader input decoding 与 shader 构造解析、pipeline
factory 的 layout/create-info 后半段、command-list task/GPU submission 和 typed fake
Vulkan leaf 均是显式 host shim。不是完整 UE TU、ABI、真实队列调度或 driver。
完整 wrapper/W/V 路由已有相邻 H source 测试，本 fixture 的注入 full_wrapper
只验证同一 typed Service、真实 worker/caller identity 和结果账本。

两配置均用 `BUILD_FLAGS`
`-std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread`，
加 `-fno-elide-constructors`；第二配置再加 `-fno-exceptions -fno-rtti`。
source fixture 另有 `-Wno-sign-compare -Wno-enum-compare -Wno-unused-parameter`。
guard-only 预期失败编译使用相同 BUILD_FLAGS 加 `-fno-exceptions -fno-rtti -c`。
均用原 bounded helper：最多 2 affinity CPU、AS 1 GiB、core 0，
compile wall/CPU/file 45s/35s/64 MiB，run 10s/5s/4 MiB，无 sanitizer 放宽。

```text
python3 -B -m unittest -v tests.test_carla_compute_resource \
  tests.test_carla_compute_resource_source tests.test_carla_parent_admission_native \
  tests.test_carla_compute_worker_start tests.test_carla_compute_worker_native \
  tests.test_carla_ue_compute_context
  较早 proposal：36 PASS / 0 skip / 52.816s
  当时未有最终 foreign-shader 检查及真实 flush-loop 提取，不把它称最终全组合通过

python3 -B /tmp/carla-resource-final-verify.py
  最终 canonical/overlay，cache replay：16 methods / 18.564s / FAILED
  core 7 + 既有 G native 5 + source 3 方法通过，1 checker 类型 ERROR，0 skip
python3 -B /tmp/carla-resource-final-verify.py --source-only
  checker 类型修正后：4 PASS / 0 skip / 8.735s
  再增强真实 flush 片段后首次编译：0 methods，setUpClass ERROR（friend scope）
  将提取的 delete loop 放回 FRHICommandListExecutor friend scope 后：
  最终 4 PASS / 0 skip / 8.822s
git diff --check
  PASS（暂存前/后默认规则，无排除）
```

后面的命令是明确标注的已固定 selected cache 重放：缓存 index 保存精确
G+A/H baseline，逆向应用旧 G/AH 得到身份相同的 ORIGINAL bytes，再应用新 G/AH
与最终 resource artifact。proof files/十一份 Vulkan 头也从已验证缓存按 SHA 复制。
重放只替换测试的 source reader/snapshot 输入，不替换任何 guard、生成逻辑、
native execution 或断言，输出标为 PREVIOUSLY_PINNED_SELECTED_CACHE_REPLAY；
不冒充新增 ORIGINAL drift 取证。可复现的已提交标准入口仍为上面两个新 unittest
module 和 `python3 -B scripts/carla/check_compute_resource_patch.py`，它们固定读取
ORIGINAL；最终 checker CLI 的直接 ORIGINAL 重读没有在收尾时再次执行。

最终 source 的每个配置执行 8 个成功场景、8 个预期 SIGABRT 拒绝场景及 4 个
错误 CLI 输入；两配置合计 40 次有界执行。验证 external ref 跨 create-return/
close、cache-only 无循环、flush 后 wait 前最后 Release 的确定性交错、shader cache
同代 alias、同地址新代替换、stale wake、ordinary error/non-null 恰好一次 enqueue、
pipeline notification 在 native enqueue 之前、真实 base/member 析构顺序、
checked layout 在 Closing 仍有效、nested backend 无 parent mint/再提交权。
拒绝 foreign getter/shader、consumed parent、未保护旧入口、未 publish 的 shader、
extended hold、wrong affinity 和 rebuild。core 另测 bounded resource capacity、
部分构造 scope release、epoch overflow 和 unsupported progress 的 sticky retention。
这些子进程不是 runtime、GPU 或 TSAN 结果。

开发时的 fixture 编译失败曾由缺少 shim 声明、提取器把默认 `{}` 当 body 引起，
已修正为明确的 function-body anchor。第三个 layout getter 属于 graphics，
一次范围断言发现后把 mutation 限定到真实 compute class 区域。
收尾的 checker ERROR 来自动态加载的两份 CheckError class identity，规范为
resource checker 的异常类型；未改 G/W/H 行为。后续真实 flush-loop 编译发现
私有 Gather/DeleteResources 只能从 friend scope 访问，因此保持其真实 friend
类作用域，而没有公开方法或改实际 FRHIResource 权限。失败运行均未记为 PASS。
暂存后默认 whitespace 检查发现新测试的一处行尾空格，已删除；只改变测试文件
字节，不改变字符串值、生成片段、canonical/patch 或执行语义。

### 本轮来源与冻结输出

本轮只研究选定源码，12 份 patch inputs 共 860290 B；新增选择的三个 patch
inputs 和三个 proof inputs 如下，其余九份沿用 G/AH 精确身份。
Public/VulkanShaderResources.h 4170 B /
`ff6f141176966d1c12a76bd044551a2801d38829dff890a5cc8fffba80a7a374`
只含 packed shader metadata，实际 class 在 Private/VulkanResources.h。
没有在该 public metadata 文件伪造 class 接线。

| 来源（Engine/Source/Runtime/ 下） | Bytes | SHA256 |
| --- | ---: | --- |
| VulkanRHI/Private/VulkanResources.h | 41105 | `0656ea5a4a74717bd1f20996e540cc04aad56ab443d3ea3e193dbf88823c65d9` |
| VulkanRHI/Private/VulkanShaders.cpp | 31490 | `0f6b4c9e84775266a6a88768ee88936b37c13b674892465a308ec4d944a3fd01` |
| RHI/Public/RHIResources.h | 178441 | `93f58630e86d71662ff7b55e7dde2785c83396a6e951a4a329d8695e62cfaf1a` |
| RHI/Private/RHIResources.cpp（proof only） | 18036 | `24f6705e6a75da141b35da12217d6753fd7da7e08a74959ec6fdc07e15e70079` |
| RHI/Private/RHICommandList.cpp（proof only） | 79966 | `8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99` |
| Core/Public/Templates/RefCounting.h（proof only） | 11503 | `7eb5eec09e0504c92374087e65ae116e0427f6b60310fab392ffb8cfd72c7cd0` |

这 16 份 selected 来源去重共 973965 B；十一份 local Vulkan declarations
共 1088432 B，编译只读临时快照。收尾复用已固定缓存，不再额外读 ORIGINAL 内容，
避免为相同测试无限重复读取；没有扩大到全树、PCH、object 或 binary 扫描。
故意 dirty 的 Pipeline.cpp 139283 B / `63500c0b...` 继续按完整既有 SHA 校验，
没有用 Git pristine 替换。G/include 修正的另外两个 G 输出字节不变。

最终 G+A/H+resource treated 输出（不是 ORIGINAL 写入）：

| 来源（Runtime/ 下） | Bytes | SHA256 |
| --- | ---: | --- |
| RHI/Private/DynamicRHI.cpp | 37228 | `a35b359fb62e84e455f05baa38882d7a2a196e8d84cc4ac2a7db932ea79896cb` |
| RHI/Private/PipelineStateCache.cpp | 153451 | `aeeb1cc3e0f139cc92ef2b006a7ed1b30ae6d6ac716782b25746e3e908d43e66` |
| RHI/Public/DynamicRHI.h | 70441 | `dfa769286e48bd778209b1852d4cd4bb5740433d66f3b04f6c9585e21ebfb102` |
| RHI/Public/RHIResources.h | 179625 | `c1f008ca8de0fd6e9d5b2888f2ccb51f8d5c900c8a47c6e3c1285623ce1b62cb` |
| VulkanRHI/Private/VulkanDevice.cpp | 65484 | `18ef694d41200594f29e8f60e79cba6055582983597cc77fbc66bc820c0b49f1` |
| VulkanRHI/Private/VulkanDevice.h | 18407 | `2804ebafb214b449732f36fc398eb143dc0e9fac0dad138f98222a1ebddb2501` |
| VulkanRHI/Private/VulkanPipeline.cpp | 149189 | `a69fee5be4fbec7535cc213401d57732b00338ec9f8177931e46f3e80a42ef31` |
| VulkanRHI/Private/VulkanPipeline.h | 25226 | `bfb0ad4c6bde6e8fbeafe2ac9b6b9d9ad42f492b80387277a98d355f0abc350e` |
| VulkanRHI/Private/VulkanRHI.cpp | 90947 | `580f62f49bc1d42bb5dd631ba334b0f93fc2d4dcc7978f10da639080fbdd6506` |
| VulkanRHI/Private/VulkanResources.h | 43512 | `026d865819ef16c5a362ec815c72a68193ab2009349bf56c3ff55d7affdbe08d` |
| VulkanRHI/Private/VulkanShaders.cpp | 37031 | `1d10b01877c98bda48e7892ac95c503ced3461eac000edbf3675bbb41a8c5f14` |
| VulkanRHI/Public/VulkanDynamicRHI.h | 26470 | `38452d2a54a56709c056a7ed03712a449966b3baa90d37ca3cc08841a82c9537` |

canonical G 为 21222 B /
`72f84e36f8dae729e40c7d2066d12fba1f4e9d22a953323bac43b8d1029e83b4`；
H 为 7051 B /
`86a99e40c201eb67a1a147250a63fc14b4969c14b1a8a6cdd0f12a1c9b4b0023`。
resource checker 为 36901 B /
`e79a55027ce7bd54ebf905499ea4a570932a8b0b7d31f18f3438297ee3c43569`；
overlay 为 12636 B /
`18395bd6e48a6366fea41c9b18b1858d27090df4792206856dce2ac6593b28e3`。
core fixture SHA `962ab81aaa39dcb65b90ffd9cf9d15ee3f58e594d2f97aaefcb99ee504419cba`，
source fixture SHA `14292ddb9a691acac10dc7aa5f46f1d4016996bc3b7697abcc458723e848d8d2`；
两个测试 module SHA 依次为
`a8e5e36977b08ac08bb8ea31cc5951e23aa3251955a7ce35ad33302ac0a63d9e`、
`5ad8e9406e07725d1604e6589692d259293a62e238df82334b896b31d5b808d4`。

相对 `58f20c3`，canonical W、V、原 owner、A/H checker 和 A/H patch 都完整字节
未变。W 仍 SHA `81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8`；
A/H patch 仍 SHA `34717bac9dcc0849f057c7d925321410e67c67b08daa7e5e389e856757eb1e2e`。
G 的 source artifact 仅有前述独立 include 修正，本 overlay 不改该 artifact。
没有修改 E1/E2/E3/T7、root contract/TODO/Makefile、catalog 或 used snapshot。

### 当前 T8 边界

| 项目 | 本次已实现与有界证据 | 仍须实现或实际验证 |
| --- | --- | --- |
| T8.1 | 原 pthread start/join 两提交保留，先前独审已通过 | 同一最终 UE cohort 编译/链接；其他平台及无关无异常失败不在范围 |
| T8.2 | selected shader global 首次访问、pipeline virtual/manager 传同一 parent，foreign shader/getter 提前拒绝 | 未枚举的插件、direct/raw public getter、graphics/raytracing producer；prepublication InitGPU compute shader 当前明确拒绝 |
| T8.3 | shader/pipeline/module 的真实 Lease 字段/base/析构、returned ref tail、cache owning refs 与 last-ref drain CPU/选定源通过 | 公共 ABI/全目标宏、一切外部 shader/ref 使用条件、其他资源图与完整对象 C++ lifetime 未证明 |
| T8.4 | 同地址新代替换/旧 wake 与原 partial containment；选定 Module 不再用静态 Device | 全 InitGPU 成功阶段 rollback、未选中 Module 静态 Device、bootstrap 和完整 replacement 仍缺实际接线 |
| T8.5 | callbacks 无 parent mint/recursive job；progress 锁外，cache owning refs 锁外 release，正 extended hold/错误线程在 wait 前拒绝 | 实际 log/ensure/allocator/LLM/layer 等 sink 的完整等待图、合法 extended hold 的跨线程释放调度仍缺 |
| T8.6 | error/non-null 精确保留，最后析构 notify→原 deferred enqueue 恰好一次，Device lease 到尾 | 实际 driver handle/delete queue/GPU 结果仍未验收，不将 CPU ledger 当 native handle 销毁证据 |
| T8.7 | G parent drain→W 真 join→实际 cache ref release→progress-driven resource drain→A retire；失败不获清理权 | 完整 Shutdown TU/callback/direct-route/所有其他资源与 affinity 前提仍待真实组合 |
| T8.8 | 新 canonical/原始与 treated SHA、默认 git apply、guard/default-disabled 等价、聚焦 native 证据 | 独立审查后 coordinator 冻结新 catalog/cohort；必须实际编译/最终链接同一版，旧 E5 不能认证本次代码 |

`CARLA_COMPUTE_RESOURCE_LIFETIME` 默认 0，enabled 无条件 `#error` 保留，
需要 parent+compute-service+nonshipping 宏，且有 FRHIResource/virtual class ABI 变化，
必须全目标统一定义；没有命令行或环境开关启用。ORIGINAL 始终 UNAPPLIED，
bridge NOT_IMPLEMENTED、UE UNBUILT、profile/runtime/GPU/CARLA/product 全 false，
TSAN NOT_RUN，运行阶段 PAUSED。不是所有 T8 完成。
