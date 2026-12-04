# UE compute 接线提案 H

日期：2026-12-05，Asia/Tokyo。位置：本机 DGX Spark 工作区。
Orca 子工作树 `/home/my/orca/workspaces/my-ad/carla-ue-compute-context`，
分支 `gottaBoy/carla-ue-compute-context`，明确从本地 `main`
`3209de9b41f7c193e08199e74631335d2e653c4c` 创建。
实现前阅读了能力补齐计划、W/V/G 实施报告和 A 原有六文件提案。

交付的是可复用接线代码和真实源码的 **PROPOSED_UNAPPLIED** 修改。
ORIGINAL 未应用补丁，完整引擎 bridge 仍为 **NOT_IMPLEMENTED**，
UE 为 UNBUILT；profile、engine/runtime、GPU、CARLA/product、
fault_reproduced 全部 false，TSAN 为 NOT_RUN。
不能用命令行或环境变量启用本提案；两个 profile 都默认 0，
启用分支仍有无条件 `#error`。

## 文件与创建方式

| 文件 | 用途 |
| --- | --- |
| `scripts/carla/carla_ue_compute_context.h` | 一个 RHI 私有接线状态，拥有实际 W service；`Call` 拥有实际 W Permit；私有作用域验证完整 wrapper 的一次进入 |
| `scripts/carla/carla_compute_worker.h` | 只增加 `Service::on_worker_thread() const noexcept`，直接委托已有 core 的 typed TLS 身份；队列和协议不变 |
| `scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch` | 更新 A 六文件提案，加入构造、显式 Call 传播、真实 wrapper 接合和 join 顺序 |
| `scripts/carla/check_owner_adapter_patch.py` | 保留 owner-only 检查；`wire_service` 给出可阅读的窄 H 变换；检查实际应用结果、完整 wrapper body 和关闭形状 |
| `tests/carla_ue_compute_context_fixture.cpp` | 同一 H/W/V/G/owner 实现的 CPU 原生 fixture，使用有类型的假完整 wrapper |
| `tests/test_carla_ue_compute_context.py` | 8 个方法；真实线程、fallback、结果、父任务/发布寿命、实际 allocation-null 和可执行负测 |
| `tests/test_carla_ue_compute_context_source.py` | 7 个方法；提取实际已补丁文本编译、分支/缓存命中、fatal containment、负测及 G/B/H 组合 |
| `tests/test_carla_owner_adapter_patch.py` | 既有负测继续作用于 worker-disabled 的原同步提案；同时检查最终 H 提案 |

手工代码用 `apply_patch` 创建。补丁从临时选定源码 Git 副本机械生成；
没有复制另一个 Gate、队列或 owner controller，没有修改原始 UE。
`wire_service` 不是启用器，也不把 checker 成功等同于引擎编译成功。

## 一次 compute 的路径

`FVulkanDynamicRHI` 仍声明原来的 Gate/Producer。新增的
`TUniquePtr<carla_ue::ComputeContext>` 在 Device 指针之前声明，
在 RHI 构造函数初始化列表中创建，早于 `CreateInstance/SelectDevice`。
公开头只前向声明状态；完整 Vulkan/W/V 头留在私有源文件和私有 pipeline 头。
析构函数仍在有完整类型的 `.cpp` 中定义。状态不能移动、重置或提前删除。

```text
G 外部父 Permit：先 enrollment，再取得实际 RHI 指针
  -> FVulkanDynamicRHI::RHICreateComputePipelineState
     Token 先声明 -> first_access
     -> Call(context, Token)，内部构造真正 Service::Permit
        -> manager RHICreate...(Call&)
           -> GetOrCreate...(Call&)
              -> cache hit：无 backend，Call 析构执行一次 Permit.finish
              -> serialized / ordinary CreateFromShader(..., Call&)
                 原 module 引用、cache guard、布局/输入仍留在 caller
                 -> NONSHIPPING CreateComputePipeline(..., Call&)
                    -> Call.invoke：capture 实际 V Snapshot
                       -> W submit -> worker commit -> 私有 Execution
                       -> 原完整 wrapper body，进入检查在 GraphicsCreateLock 前
                       -> wrapper 返回 -> W backend_returned -> consume
                       或：
                       capture/preaccept Declined -> W fallback_with
                       -> caller commit -> 私有 Execution -> 原完整 body 一次
                 -> 原 caller Record / 结果处理 / map publication / guard 清理
     -> RHI 返回对象构造、局部 RHI ref 清理
     -> Call 析构：Permit.finish / Permit 析构
     -> Token 最后析构，才释放 owner active
  -> G 父任务结果消费和外层 task/local scope 清理
```

Call 是显式参数，从外层穿过三个 manager 方法到真实 wrapper；
它包含 caller 的同一个 W Permit，不能复制或移动。worker 不取得原 module
引用/cache guard 的所有权，也不重新加解这些 caller guard。
缓存命中不调用 Token 的 backend 转移；Call 析构仍正确完成 Access 阶段。

只有 W 执行新服务路径的 commit/returned。worker-disabled、owner-enabled
分支保留 A 原有的同步 commit/wrapper/returned。两者不会同时执行。
同时关闭两个 profile 时，六文件 token 序列与精确 ORIGINAL 相同；
shipping 的原 wrapper 分支没有删除，也没有宣称 shipping 覆盖。

## Wrapper 身份、fallback 和结果

原 NONSHIPPING wrapper 的函数名在服务分支变为同步 helper，原 body 的所有
分支、语句、诊断、mixed lock、driver-entry、既有 dispatch 都保持原顺序。
唯一插入是 body 的首条授权检查。服务入口在任何 GraphicsCreateLock 之前
捕获 V 的实际 VkDevice/cache/info/allocator/完整 helper 指针。

私有栈上 `Execution` 只由 Context backend 或经 W 授权的原 caller fallback
建立。它记录具体 Context、确切 body 指针、caller 身份及一次进入状态。
worker 路径还检查实际 service 的 typed TLS；不以可复用的保存 thread id、
用户 bool 或 `in_backend` 单独授予权限。直接/伪造 body 进入、重复进入、
递归 invoke、错 service 的 Call、外来线程 invoke 均被拒绝。
这不是防御任意恶意 C++/UB 的安全边界；Call 构造的前提仍是本 owner 已
first_access 的 canonical Token，真实提案只有外层入口负责这样绑定。

capture 不支持、disabled/full FIFO、start preflight、nothrow allocation-null
等预接受 Declined 都保留原输入，通过 `fallback_with` 原 caller 调用一次。
submit 按值接收快照，decline 后不能使用已移动快照。Rejected、accepted
后的终态、Unknown 和 poison 都没有 fallback/retry/new-device 路径。
H 的同步 invoke 不暴露 Ticket/cancel；W/V 相邻测试覆盖取消后必须先 consume
以及 Unknown 的原实现。running deadline 仍只有 W 的诊断语义。

实际 VkResult 和 VkPipeline 原样返回，含错误加非空 handle。
真实 wrapper 先检查输出槽没有已有 handle，避免静默覆盖；结果先交回原 caller，
原 Record 在 containment 前执行。device lost 已由 W poison；lost 或
success/null 随后显式 abort，阻止 map publication 和假成功 RHI ref。
无实际结果/Rejected 则在 wrapper 入口 abort，不制造 VkResult。
其他错误继续原来的 SetValid(false) 路径，非空 handle 留在原 Pipeline 对象；
完整引擎的错误 handle 清理、日志/callback 可重入条件仍须审查。

## 关闭与组合

```text
G close 新 parent enrollment
 -> drain_scheduling -> 原 PSO/task shutdown/flush -> drain 全部 parent scope
 -> exact retained RHI::Shutdown
    -> Context::shutdown_and_retire
       W close -> 排空 accepted jobs -> 真 join -> 全部 Permit scope 排空
       -> A Gate.retire
    -> begin/end rhi_device_cleanup
    -> Device::Destroy，原 A bodyRunning / 失败 ledger / nested reservation
    -> begin/end rhi_tail -> finish
 -> G cleanup_complete(true) -> G 授权实际 delete RHI
 -> 私有 Context/Service 析构（已 join，已无 Permit）
```

没有先 retire inner Gate 再等 worker。没有锁跨越 H 的 wrapper callback 或 join，
没有提前 release token 来解开关闭。Device direct-first 路径保留 A 的显式拒绝
和 sticky failure，manager destructor 保留 `owns_device_destruction` 检查。
这仍不证明 direct destroy 可以正常恢复完成整个 RHI 尾部。

推荐应用顺序为已提交 G、已提交 B、更新后的 A/H。G 三个 RHI 文件、B 的
VulkanDebug.cpp、A/H 六个 VulkanRHI 文件互不重叠。新测试实际在十文件临时
副本以 G/B/H 和 H/B/G 两种顺序执行默认 `git apply --check`、`git apply`，
最终完整字节一致；没有修改 G 的 compact delta 或 B 补丁。

## 实际验证

最终实际命令：

```text
python3 -B -m unittest -q \
  tests.test_carla_ue_compute_context tests.test_carla_ue_compute_context_source \
  tests.test_carla_owner_adapter_patch tests.test_carla_owner_adapter_native \
  tests.test_carla_owner_protocol tests.test_carla_compute_worker_native \
  tests.test_carla_vulkan_compute_adapter \
  tests.test_carla_parent_admission_native tests.test_carla_parent_admission_patch
  Ran 93 tests in 48.143s
  OK，0 skipped
git diff --check
  PASS，默认规则，无路径排除或策略修改
```

93 = 新 H 15 + owner patch 7 + owner native 15 + owner protocol 24 +
W 7 + V 14 + G native 5 + G patch 6，不与早期运行相加。
W header 改变已通知 coordinator；这里 V 全部 14 方法确实针对新字节重跑。
主线完整兼容套件和独立审查留给 coordinator，未更改 Makefile。
这次历史 93 方法中的 guard-only expected-error 编译只使用了
`GXX -std=c++17 -c ... -o ...`，没有 NDEBUG/no-exceptions/no-rtti；
它仍经过同一个有界 native_command。其余 fixture 编译的 flags 不受此差异影响。
下文 P3 修正记录单独验证完整 flags，不把新结果追认或累加到这次历史运行。

canonical fixture 的确定性 CV 分别停住 wrapper、原 caller 发布作用域和 G
已消费但未析构父 Permit，证明这些阶段不能提前 retire/delete；
实际 join 必须早于全部三个清理阶段。routes 覆盖 worker、disabled、
start-preflight、allocation-injection、capture-decline；另一个编译实际覆盖
`new(std::nothrow)` 返回 null。exact-results 包含普通错误/非空、loss 和 fatal null。
FIFO/cancel/Unknown 的完整 W/V 场景随上述相邻方法一起运行。

选定源码编译使用临时已补丁文本的完整 compute wrapper body、实际服务 wrapper、
外层 RHI 入口、manager 转发和完整 GetOrCreate 两条分支。实际 CreateFromShader
只提取服务调用、原返回 Record 和 containment 段；shader/module/layout 创建、
其捕获前诊断、实际 UE 类型/头、其余 CreateFromShader body 和整个 Shutdown TU
没有编译，用明确的小 shim/caller guard 代替。8 次实际调用（worker/fallback、
serialized/ordinary、mixed diagnostic/direct 的组合）及 8 次 cache hit 通过。
这不是完整 UE/ABI/有效宏编译；leaf 是有类型的 CPU 假函数，没有驱动。

可执行负测拒绝失去原 fallback 输入、unsafe body bypass、W commit 擦除或重复、
wrapper lock 提前；缺 Permit 的实际片段不能编译；移除编译 stop、丢失传递、
提前退休等源码负测必须被 checker 拒绝。loss/null 两个选定源码子进程必须
停止且不输出 PASS，启用 guard 的独立 host 片段必须 `#error`。

所有原生进程沿用 native_command：最多 2 affinity CPU、1 GiB AS、core 0，
编译 wall/CPU/file 为 45s/35s/64 MiB，执行为 10s/5s/4 MiB，
保留更紧继承限制。fixture 编译使用 C++17、NDEBUG、no-exceptions、no-rtti；
上述历史 guard-only 命令的有限 flags 例外在后续 P3 修正中补齐。
没有 sanitizer 或内存放宽。ELF/未定义符号检查没有 Vulkan/GPU/engine 或
动态解析器依赖。后续 H 编译对十一份声明一次校验读取后使用精确临时副本，
不反复读取 ORIGINAL 声明，也不使用系统 Vulkan 替代品。

早期失败记录：最初 U1/全配对文本没有足够默认 apply context；随后 U3 中
新 context 的空白检查失败，不能删除原源码空白来修复。最终三个必要区域采用
compact Git delta，其余沿用 same-byte paired context；默认 apply/空白检查通过。
最初测试 identity helper 比较 atime 导致新文件首读误报，H 改用已有 no-follow
reader 的稳定 metadata；两个 mutation binary 与目录重名导致链接失败，改名后通过。
这些失败不记为通过；历史 93 方法是上述源码/链接问题修正后的实际结果，
仍保留前述 guard-only flags 的限定。

## P3 guard 编译 flags 修正

两项独立审查均未发现具体 glue/UE patch 正确性阻塞：
canonical `ctx_d106e3a2b53b/msg_663550374b63`，
source `ctx_4cea950dafc1/msg_e8a1ace8abc6`。本次只修正 source 测试中
expected-enabled-error 命令的 flags 与报告表述不一致；不改变 guard 文本、
canonical H/W、UE proposal/checker 或其余语义。

`test_enabled_guard_is_unconditional_host_compile_error` 现在仍调用相同
`native_command(..., compile=True)`，参数为
`GXX, *BUILD_FLAGS, -fno-exceptions, -fno-rtti, -fno-elide-constructors, -c, source, -o, stop.o`。
在本机展开如下，`<temporary>` 是该次测试创建并清理的临时目录：

```text
/usr/bin/g++ -std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread \
  -fno-exceptions -fno-rtti -fno-elide-constructors \
  -c <temporary>/enabled_stop.cpp -o <temporary>/stop.o
```

实际结果仍为预期的非零 compiler exit，并包含
`CARLA compute service cannot be enabled:` 的无条件 `#error`。
编译保持最多 2 affinity CPU、1 GiB AS、core 0，
45s wall / 35s CPU / 64 MiB file 限额，保留更紧继承限制。
没有编译 UE translation unit 或改变任何宏；测试的临时 host guard 片段仍只用于负测。

本次实际执行：

```text
python3 -B -m unittest -v tests.test_carla_ue_compute_context_source
  Ran 7 tests in 6.440s
  OK，0 skipped
git diff --check
  PASS，默认规则
```

这七项还覆盖实际片段、G/B/H 组合和相邻负测；没有重跑 93/432 套件，
没有把独立 review、本次七项与历史 93 项相加。
其余七个 H delta 文件及 owner 头通过与 `64a28936b34e4d6f1f46d3b55c071f956357dfe1`
的 byte diff 核对，全部未变；尤其 H 6210 B、W 19284 B、patch 10083 B
及 owner 19128 B 的 SHA256 与下表完全一致。
本次仅修改本报告和 `tests/test_carla_ue_compute_context_source.py`。
UNAPPLIED/UNBUILT/NOT_IMPLEMENTED、全部 profile/runtime false 和下述剩余条件保持。

## 输入身份与范围

ORIGINAL 只读根为 `/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`，
HEAD 为 `5502950e1644fc3863fbd7274150d36c7ff3523c`。
六文件身份仍由 owner checker 的固定清单验证，包含故意 dirty 的
Pipeline.cpp **139283 B**、
`63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`。
没有用 pristine Git 文件替代。组合新增读取仅 G 的三文件和 B 的一个文件。
连同固定十一份 Vulkan 声明，去重共 21 份小源码，合计 1867496 B，
每份低于 2 MiB；重复核对仍受 32 MiB 读取预算约束，没有完整源码树扫描。

| 新输入或临时结果 | Bytes / SHA256 |
| --- | --- |
| canonical H | 6210 / `296f67af924f03f1da275fa21482b0ae47d4a2c921f052bb03ba8944c18cd90b` |
| W（新增只读 accessor） | 19284 / `e3f95ac8f2bb29206548935af32382171ed0835009104233be2ff4c324e5a619` |
| owner 未变 | 19128 / `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |
| A/H patch | 10083 / `0e39bfba999d09dad7bd10285fc85ef76c3eded23d0d83615e7f8d70e573c53f` |
| 临时 Pipeline.cpp | 144363 / `119385ab91dea5427379390bb04da603473151222c6a4ad837aefc608c69c952` |
| 临时 Pipeline.h | 24147 / `ad94b238194453765a1f1b9646ee904a6d8fce7d42a11c99265c34fbf74418fe` |
| 临时 VulkanRHI.cpp | 89772 / `a62458f203fb365c5436afcfce1622bd69d654f5153b0e6cc38f1a99e14276ab` |

patch 的三个 binary section 只有 delta，没有 UE literal：
Pipeline.cpp 为 delta3633/210，Pipeline.h 为 delta789/70，
VulkanRHI.cpp 为 delta1581/42。full-index 绑定精确字节。
其余原始身份见 [A 报告](carla-owner-adapter-implementation-20261204.md)，
十一声明见 [V 报告](carla-vulkan-compute-adapter-20261205.md)，
G/B 身份见各自 canonical checker；本次已实际校验而非仅引用旧收据。

## 仍未闭合的条件

G 全程序 producer/插件覆盖仍 PARTIAL；pre-gate RHI/Device C++ 寿命、直接
getter、returned ref 后续使用、初始化未完成/创建失败和 replacement 路径仍未闭合。
私有 Context 的实际 include 路径、UE STL/宏配置、callback 不抛异常、
caller 锁与诊断 sink 等待图、真实引擎错误 handle 策略仍须独立审查。
无异常 `std::thread` 的实际 OS/内部 allocation 失败仍可能 terminate；
preflight/null 测试不证明其恢复。没有自动重试、超时返回或 detach。

未执行 UE translation unit 编译/预处理、完整 build、生成 UE/CARLA、Vulkan loader/
driver/GPU、Docker/Craft、网络安装或系统改变；没有修改 ORIGINAL、prepared、
build003、旧 receipt 或重封身份。独立新构建输入/动作/输出与 source-binary/cache
证明、真实 callback/运行 gates、GPU A/B/A 和 CARLA RPC/tick/传感器/退出仍待验收。

## 独立审查与主工作区集成

核心review `ctx_d106e3a2b53b` 回执 `msg_663550374b63` 未发现具体正确性
问题，9项定向方法通过、无skip；真实UE源码review `ctx_4cea950dafc1`
回执 `msg_e8a1ace8abc6` 未发现接线/构造/退出/组合阻塞，14项方法通过、
无skip（7.401秒）。两路分别检查所负责范围，不把选定片段推广成完整TU。

源码review指出guard-only负测的flags报告细节；上文P3整理只改测试命令和
历史说明，实际7项源码方法复验通过、无skip（6.440秒），H/W/提案代码未变。
协调者核对差异后以 `1cf41a5`、`866f4c4` 合入。

主工作区实际执行 `make carla-owner-adapter-check` 通过，六份原始源码
357351字节身份保持，补丁应用只发生在临时副本。新增
`make test-carla-ue-compute-context`；两个H模块加入完整兼容入口后，
`make test-carla-compat` 实际447项通过、无skip（81.892秒），包含H15项及
V全部14项对新W头的检查，不与作者93项和review检查相加。
`make -n test-carla-ue-compute-context` 只核对命令接线。

原始UE、build003已使用副本和产物没有改写或运行，runtime/profile仍false。
文件用途与关键词见[H学习说明](carla-ue-compute-wiring-learning-20261205.md)。
