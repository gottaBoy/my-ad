# InitGPU 构造期生命周期实现记录

日期：2026-12-05；本机工作区 `carla-ue-compile-plan`，任务
`task_6d948794aa9b` / dispatch `ctx_e4d0c4591890`。
本分支合入已有 main 依赖后的基点为 `98a06e4`，保留 E5 报告。
本次交付是新 canonical G、默认关闭的六文件源码 overlay、checker 和 CPU native
fixture。它实现了实际初始化链的构造授权、早期部分清理和不可恢复阶段的保留，
尚未完成全部 T8.4，也没有执行 UE 编译、链接或 GPU/runtime。

## 实际入口与所有权

原始 UE 位于 `/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`，
HEAD 仍为 `5502950e1644fc3863fbd7274150d36c7ff3523c`。
以下行号均指该固定 ORIGINAL，overlay 只应用于临时选中副本：

| 实际锚点 | 原有行为与本次处理 |
| --- | --- |
| `VulkanRHI.cpp:523-559` | RHI 构造函数先 `CreateInstance`、`SelectDevice`；完整对象返回前不采用 Construction。原构造失败、fatal 和不完整 context 构造不属于可恢复采用。 |
| `DynamicRHI.cpp:285-355` | 完整 `PlatformCreateDynamicRHI` 返回后、`Init` 前，通过原 G Controller 采用唯一所有权；初始化完成后才发布。 |
| `VulkanRHI.cpp:561-599` | 新虚入口 `CarlaInitializeConstruction(Construction<FDynamicRHI>&)` 显式传入 private `CarlaInit`；保留整个原 Init 和 stereo、texture pool、memory/log 尾部。 |
| `VulkanRHI.cpp:911-1149` | private `CarlaInitInstance` 显式把同一 Construction 传给 Device；保留 platform handlers、能力设置、pre-resource callbacks 和 `GIsRHIInitialized` 的原顺序。 |
| `VulkanDevice.cpp:1101-1285` | 从实际 InitGPU/CreateDevice 函数生成构造期 helper；每个实际调用完成后才记录阶段，不从 manifest 推断就绪。 |
| `VulkanDevice.cpp:254,1293-1406` | 部分对象不再进入原 Destroy 的无条件成员解引用；已完整初始化对象仍走原有销毁链及已审 W/resource/owner 约束。 |

`Construction<T>` 复用同一 State、controller identity、计数器和 generation。
`adopt_for_construction(unique_ptr&)` 仅成功时转移所有权并预留一次 generation；
move-only token 的 `access/snapshot/borrow_resource/publish/fail` 核对线程、
确切 owner/Key 和 Constructing 状态。成功发布保留同一 generation，
所以合法构造期 resource lease 不因发布立即失效。
原 `publish(unique_ptr&)` 的 portable 调用行为保留并有回归。

构造期间的 public enroll 拒绝；即便普通 parents/resources 都为零，construction
仍是一项独立生命周期义务。close/retire 将其变为 sticky Failed 并立即拒绝清理，
不会等待自己的 token。失败、遗弃或 token 析构只撤销义务并保留 adopted raw
owner；Construction/State 析构不隐式 delete。没有已证明的整对象 abort/rollback
协议，所以早期 Device 清理成功也不表示可以删除 RHI、发布、重新采用或恢复运行。
已有 lease 在 Failed 下保留最后清理权限，不增加新 admission。

G 新增真实依赖 `carla_parent_admission.h -> carla_compute_worker.h ->
carla_owner_admission.h`，复用 W 已有 `detail::in_backend()`。
实际 worker 及调用者 fallback 的 BackendScope 内，新的采用和 Construction
访问、借用、发布、fail 均拒绝；仅 fail-retain 的析构 bookkeeping 可发生。
检查位于任何 owned Device/member 访问或新 admission 之前。
没有新增 TLS、registry、queue、全局 readiness bool 或存放 stack token 的 RHI 成员。
legacy enabled `Init/InitInstance/InitGPU/CreateDevice` 入口在工作前 abort。

## 实际阶段与清理界限

实际顺序为：features/extensions probe -> vkCreateDevice -> graphics/compute/transfer
queue -> platform/formats -> DeviceMemory/Memory/Fence/Staging -> 可选 crash marker ->
RenderPass -> 可选 DescriptorCache -> DescriptorPools Init -> Bindless Init ->
Pipeline manager -> Immediate context -> 独立 Compute context 或 alias ->
worker contexts -> 可选 validation cache -> Chunked cache -> Pipeline InitAndLoad ->
default sampler/texture -> 可选 raytracing compaction -> PostInitGPU。
Device helper 在读取阶段成员前先验证同一 Construction、Owner、Device、Key；
begin/complete 验证最小前置阶段、无重入及实际调用返回。
`RenderPassManager` 在 enabled 分支初始化为 nullptr；default-disabled 分支保持原文。
驱动返回成功却给出空 Device 的异常契约被明确保留为 Failed，不继续建 queue。

只在无 live resource、无 opaque active call、尚无已构造 Pipeline manager、
且尚未进入成功 context 的情况下，实际早期失败可清理已完成对象：
Bindless Deinit/delete -> DescriptorPools/DescriptorCache -> RenderPass ->
crash buffer/allocation -> Staging -> deferred clear -> Fence -> Memory -> DeviceMemory ->
transfer/compute/graphics queues -> vkDestroyDevice。
这些操作保持设备和其依赖在需要时仍存活；仅对成功完成的 manager Init 执行 Deinit。
清理后指针置空、Device 置空；重复 rollback/Destroy 不重复释放。
重复 rollback 也拒绝后来仍持有的 resource lease。
`null-Pipeline` 仍在该边界内；Pipeline 构造成功后的 `null-Immediate1` 已移出。
helper 先检查 manager 指针和 Pipeline completed bit，任一表明 manager 存在时，
直接 Failed/保留全部依赖，不进入 Pipeline 析构，也不清理其下游依赖。
Construction 不授予真实 A/H manager 析构所需的 inner owner retirement 权限。

`VulkanRHI.cpp:433-483` 的真实 context 构造函数会在 pending state/temp allocator
完成前 submit command buffer。因此 opaque 构造/manager/driver 调用尚未返回、
Pipeline manager 已构造、context 已完成并可能提交工作、存在 resource lease、
或 RHI callback/tail 失败时，
一律保留 owner 和依赖；不把 stage counter 清零后宣称恢复成功。
原 VERIFY/fatal/noreturn 路径仍终止，no-exception fixture 以 SIGABRT 验证这一点。
原始 Memory/DeviceMemory 析构的空 Deinit 尾部和 queue 的简单析构已定点阅读；
未假设任意 manager 的未完成构造都能调用完整析构。

完整初始化后的顺序仍为：停止并 join W -> 释放 pipeline/shader cache 自持引用 ->
drain 外部 resource/deferred enqueue -> owner retirement/idle -> 原 Destroy。
没有丢弃已接受的 resource work、在 cache/layout 锁下等待、用 timeout 绕过依赖，
或重置全局变量来令测试通过。

## Bootstrap 尚未证明

固定源码的 `FVulkanPendingComputeState` 构造体为空；default texture 初态路径是
transfer/clear，不能据此虚构一个 InitGPU compute-shader producer。
`RenderResource.cpp:123-166` 的 `InitPreRHIResources` 会调用任意 `InitRHI`，
但其具体 shader producer 和最小就绪条件尚未定位到受支持的显式授权链。
本次不改 H/resource factory 签名，不把 Construction 伪装成 Executing parent，
不向 callback/backend 赋予 mint 权限。原 public compute/module bootstrap 路由继续拒绝。
`bootstrap_factory_supported=false`。
独立 `FVulkanDynamicRHI::PostInit()` 的 raytracing 初始化、其他 graphics/raytracing
及静态 Device/插件/callback sinks 没有被本次 native 成功覆盖。

## 组合与身份

[checker](../scripts/carla/check_initgpu_lifecycle_patch.py) 只接受固定六份 ORIGINAL
身份，按顺序用默认 git apply 和确切六个 `--include` 路径组合以下完整 artifacts：

| 输入 artifact（scripts/carla/patches/） | Bytes | SHA256 |
| --- | ---: | --- |
| `ue-rhi-parent-admission-default-off.patch` | 9388 | `2673940f291f5622f31dd0809b7fa315c5cd5721c5228cb71c52acf738c7c737` |
| `ue-vulkan-owner-admission-default-off.patch` | 10304 | `34717bac9dcc0849f057c7d925321410e67c67b08daa7e5e389e856757eb1e2e` |
| `ue-compute-resource-lifetime-default-off.patch` | 12636 | `18395bd6e48a6366fea41c9b18b1858d27090df4792206856dce2ac6593b28e3` |

未选中的其他 artifact 路径没有在本次独立重应用。
本次 P2 修正后的 overlay 为 9132 B /
`e8fe4b4f30afda70d387b015a28f9aaa4ddee93dff728d4ca9581616fc4ffe89`；
只含六个确切 target 的 binary delta，限制 artifact 64 KiB、每个 delta 128 KiB，
拒绝 extra/duplicate/literal/文本或增删改名段，然后应用保存的原始字节副本。
最后一个 binary separator 后使用与 G 相同的固定 trailing comment 表示：
`# End of selected CARLA InitGPU lifecycle proposal.`。
checker 同时固定完整 artifact 的 bytes/SHA 和 separator/trailer，注释不属于 treated 源。
checker 比较完整预期 token/default-disabled 等价和首个 textual include；
这是一种选中源码形状检查，不是 C++ 预处理器或完整调用覆盖证明。

| ORIGINAL（Engine/Source/Runtime/ 下） | Bytes | SHA256 |
| --- | ---: | --- |
| `VulkanRHI/Private/VulkanDevice.cpp` | 64358 | `1e5fd5522e7ba12eeeac6ad5ea7a13bbe25859756701927a0102e2e0a2eaf3b7` |
| `VulkanRHI/Private/VulkanDevice.h` | 17895 | `5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1` |
| `VulkanRHI/Private/VulkanRHI.cpp` | 88265 | `4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd` |
| `VulkanRHI/Public/VulkanDynamicRHI.h` | 24591 | `05628e683a745a39cd6910dd797ed87cb5c1f0a4687f8d73de114d01ec4bfde1` |
| `RHI/Private/DynamicRHI.cpp` | 34272 | `bbae01d79f0474b1eac43b7164b94b8c062e19b9492c1305263b59d1850a5b5f` |
| `RHI/Public/DynamicRHI.h` | 67725 | `9e47fb56ce09392c6de43059439f90396bd912f994fb7af342c0d95f7bf1d2a9` |

| 六份 treated 输出（同上根） | Bytes | SHA256 |
| --- | ---: | --- |
| `VulkanRHI/Private/VulkanDevice.cpp` | 92815 | `c2f6aa4882c5c662252b5cd697d38495bafddfdfb5700f24849fd3ab7b66c252` |
| `VulkanRHI/Private/VulkanDevice.h` | 20184 | `3239d62b3b052e3902809e3250549d55f26a7a027bc3708c9dec70c86ccaab5c` |
| `VulkanRHI/Private/VulkanRHI.cpp` | 105709 | `e6086f68c30ebb6432c7a19db4dcb84e0936c1b99b76e7be3c89b5e2acccd2bc` |
| `VulkanRHI/Public/VulkanDynamicRHI.h` | 27070 | `8ebbbc70c4edbff90c4014a352ce7cc64cbb8034a7fe24fb13d9164b078757a7` |
| `RHI/Private/DynamicRHI.cpp` | 37692 | `3e27288dd95c544abe21373f161287ccebc1ea8b67f0249fbf03b178deee8207` |
| `RHI/Public/DynamicRHI.h` | 71025 | `c7f4ad473e6bd437847886caa2c63bfd80cf96671eac603bb485a64a12d24f65` |

checker 同时 pin 并在结束重新核对以下 canonical closure。
未来 source/compiler/package cohort 必须携带这些实际字节，不能只增加 G include。
旧 E5 catalog/runner 没有修改；本次并未完成最终 cohort 的 staged 编译或包验证。

| canonical（scripts/carla/） | Bytes | SHA256 |
| --- | ---: | --- |
| `carla_parent_admission.h` | 26481 | `0f82d7589003c9fe8546a5ee4d27d1aec1ec96deee644abe09bf3b2b0b2c9717` |
| `carla_compute_worker.h` | 20420 | `81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8` |
| `carla_owner_admission.h` | 19128 | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |
| `carla_ue_compute_context.h` | 7051 | `86a99e40c201eb67a1a147250a63fc14b4969c14b1a8a6cdd0f12a1c9b4b0023` |

本次新增 checker/fixture/test 的最终身份：

| 仓库路径 | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/check_initgpu_lifecycle_patch.py` | 30513 | `29bf230369a6e1d481a75340739e34ec104311a88ee4f78963d872fa602d0370` |
| `tests/carla_initgpu_construction_fixture.cpp` | 6324 | `dcbf94fb804c94cb79db97267d1d29a31da0e48a06c294c4d961a365922edb28` |
| `tests/carla_initgpu_lifecycle_fixture.cpp` | 42241 | `1567631d5b44c8d7719f4f70066464cce5de15faa093903b5baa7a87737a900b` |
| `tests/carla_initgpu_backend_fixture.cpp` | 1122 | `ecef89900de699bbd466e7e088a5d28c5145e450c42cd56121ca2bd28d2d126a` |
| `tests/test_carla_initgpu_construction.py` | 2358 | `ad972b67feecda680f74a4b9d30696f73f9e934f14587748ce5abb5d9cd82fc8` |
| `tests/test_carla_initgpu_lifecycle.py` | 14436 | `6baeb8800bbee861359efdc87c7e511ddcf63d90bc232a9a8adb6c8cd42a164b` |

## 实际验证

执行：

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/carla/check_initgpu_lifecycle_patch.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v tests.test_carla_initgpu_construction tests.test_carla_initgpu_lifecycle
```

checker 实际返回 `INITGPU_LIFECYCLE_PATCH_CHECK_PASS`，exit 0。
本次 P2 修正后两组测试实际为 12 methods PASS / 0 skip / 15.726s，exit 0。
测试只通过已有 `native_command` 调用 host GCC，使用 C++17/O2/g/NDEBUG、
Wall/Wextra/Werror/pthread/fno-elide-constructors；第二配置增加
fno-exceptions/fno-rtti。仅对 UE logging 被 shim 去除产生的 unused/sign 比较
诊断作局部抑制。上限保持 2 个 affinity CPU、AS 1 GiB、core 0；
compile 为 45s wall / 35s CPU / 64 MiB 文件，run 为 10s / 5s / 4 MiB，
继承更紧限制时取更紧值。没有增限、安装或 UE 进程。

测试编译选中实际 Device ctor/dtor、CreateDevice/InitGPU/helper/Destroy/idle、
Queue ctor/dtor、command-context ctor/dtor/pending-release、RHI ctor/default dtor、
完整 Init 尾部和选中 Shutdown body，声明/状态片段从 treated header 提取。
Pipeline typed leaf 现在编译从真实固定组合源码提取并核对的析构首部 guard，
通过实际 canonical owner predicate 判断权限；其余 manager 清理正文仍是 leaf。
真实 W Service worker 及调用者 fallback 与 G 的检查位于两个 TU，
验证同一 canonical backend marker；正常流程验证 join 早于 cache release、
idle 早于 native destroy。driver/manager/UE services 是显式 typed fake leaves，
不包含真实 Vulkan 声明或 driver。
InitInstance 的 platform/capability 中段是明确 opaque shim；
实际 Device 调用前缀和 InitPreRHIResources/GIsRHIInitialized 尾部被编译。
只测试 `RHI_NEW_GPU_PROFILER=1`；其他 profiler 分支没有执行证明。

覆盖包括同代发布、wrong thread/foreign/stale token、旧 publish、capacity/epoch/
replacement、构造期间零普通计数的 close/retire、failure/abandon、
backend 析构保留；15 个 null allocation 点、32 个 opaque leaf 故障点、
callback 失败、legacy/reentry/constructor/fatal 拒绝及重复清理。
source negatives 覆盖失去阶段/lease/owner/Init 尾部接线和 guard；
artifact negatives 覆盖 extra/duplicate/literal/越界 delta、缺少 separator/trailer、
错误 trailer 和额外 EOF 空行；格式仍合法但完整身份漂移时，在 git 调用前拒绝。

开发过程中保留的真实失败：旧 H lexer 会去掉字符串中的 `//`，本 checker 改用
已有 G tokens，未改共享 API；机械生成 patch 缺末尾空行曾遗漏最后 header，
已修正并核对六份完整输出；初版 typed shim 缺少声明曾编译失败，补足显式 leaves。
扩展 backend-abandon fixture 曾在仍持有自己 owner token 时调用 shutdown，
触发 10s 超时；修正 token 的作用域后通过，未改变 W 的等待或资源限制。
`1190c02` 的历史失败：默认 `git diff --cached --check` / root 复现的
`git show --format= --check 1190c02` 报告 binary patch 第 159 行
`new blank line at EOF`，exit 2；当时使用单文件排除或 blank-at-eof 规则排除
通过的观察保留为历史，并未满足默认 whitespace policy。
该旧 artifact 是 9095 B /
`a4333db9556acc70e73de495a96129796e3dcac16df2a71ea60fe152013d6627`。

2026-12-05 的 `2a82e584` 包装修正：保留所需 binary separator，追加固定结尾注释，
没有修改 G、生命周期源码生成规则、canonical 依赖或六份 treated 字节。
修正后默认 `git diff --check`、暂存后的默认 `git diff --cached --check`
均 exit 0，不使用 exclusion 或 config waiver。
保存的完整新 artifact 经默认 `git apply --check` 和 `git apply` 均通过；
逐项对照 `1190c02` 报告的六份 bytes/SHA 完全一致。
这次 checker/apply/输出对照记录保存在
`/tmp/carla-initgpu-packaging-20261205-check.json`，exit 0，
`same_six_treated_bytes_as_1190c02=true`。

## P2 组合协议修正

独审 `90f6207b1e41559e6528191f96f9d0907b74768b` 发现：旧 helper 在 Pipeline 已构造、
首个 Immediate 分配为 nullptr 时试图 delete manager，但真实
`VulkanPipeline.cpp:1190` 的 A/H 组合后析构首先要求：

```cpp
if (!Device->GetCarlaOwnerGate().owns_device_destruction()) { std::abort(); }
```

canonical owner.h:471-477 的真实 predicate 要求 Closing、无 abandoned/active、
retirement_ready、当前 retirement thread、RHI device cleanup Complete 和
device destruction Running。构造期 Gate 仍 Open，Construction 没有建立这些条件。
历史 11 passes 的 typed leaf 漏掉该 guard，因而没有验证这个协议组合，不能作为
旧 `null-Immediate1` rollback 合法的证据。

本次先核对 reviewer 临时导出的 16 个具体 helper/header/artifact/fixture 与精确
`2a82e584` Git 字节一致，再用已读的有界 reviewer 脚本复现。
两次 native 编译成功；每个配置（normal、no-exceptions/no-RTTI/NDEBUG）均得到：

| 场景 | 旧版加真实 guard | 修正后，同一场景仍执行 |
| --- | --- | --- |
| `normal` | exit 0 | exit 0；析构进入/授权各 1 次 |
| `null-Pipeline` | exit 0 | exit 0；合法 RolledBack，Pipeline 析构 0 次 |
| `null-Immediate1` | -6 / SIGABRT，空 stdout/stderr | exit 0；Failed/全部保留，Pipeline 析构 0 次 |

旧复现脚本自身 exit 0 只表示成功记录了两个真实 SIGABRT，不能算旧实现通过。
记录为 `/tmp/carla-initgpu-manager-old-20261205.json`。
表中新版 exit 0 是 native harness 成功验证 Failed/保留；实际 RHI 初始化失败入口
仍执行 Construction.fail/abort，不表示引擎可以恢复或继续运行。
新场景明确检查 native Device、Pipeline/Bindless/descriptor/RenderPass、三个 queues
及已初始化 memory/fence/staging 均保留，未提交工作、未进入禁止的析构，
重复 rollback 不改变事件/存活对象；token 最后析构后 construction count 为零，
但 adopted owner/manager/Device 仍保留且没有发布。
没有触发 inner retirement、伪造 cleanup-ready bits 或弱化 owner/W/H 接口。
原 resource-held、abandon、backend、正常 W join/cache/resource drain 和重复清理回归保留。

checker 新增的 proof 只在临时固定 Pipeline.cpp 副本按默认 git apply/check
组合精确 A/H 与 resource artifacts；该路径不是新增 lifecycle overlay target。
它核对完整原/处理后文件身份，提取完整真实析构，确认 guard 在所有 cleanup
代码前，再将以下原样 guard（含终止换行）交给 native fixture 编译。
predicate 来自未改动且已 pin 的 canonical owner，不是一个返回 true 的替身。
source negatives 拒绝删去 pointer/completed-bit 前置保护；guard negatives 拒绝
删除或注释 guard、换成较弱的 drained-retirement、false 条件或移动到 DestroyCache 后。

| proof 输入/派生内容 | Bytes | SHA256 |
| --- | ---: | --- |
| dirty ORIGINAL Pipeline.cpp | 139283 | `63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952` |
| A/H + resource 处理后的 Pipeline.cpp | 149189 | `a69fee5be4fbec7535cc213401d57732b00338ec9f8177931e46f3e80a42ef31` |
| 实际析构 guard + LF | 78 | `4a2fa2ae9032f88a1eac91953d4572764115b5e76b1579d47e3ab40816f5572e` |

最终 checker/apply/proof/output 记录为
`/tmp/carla-initgpu-manager-final-20261205-check.json`，exit 0。
`/tmp/carla-initgpu-manager-comparison-20261205.json` 还逐字节确认旧/新 proof
的真实完整 Pipeline 析构体和 guard 一致，并只发现 Device.cpp 的 treatment 改变。
完整新 artifact 保留标准 trailing comment，默认 git apply/check 通过；
相对 `2a82e584`，六份 treated 中只有 Device.cpp 因本次提前 Failed 而改变，
其余五份 bytes/SHA 不变，完整输入/artifact/output 身份见上表。
默认 whitespace 检查继续通过，不使用排除或 config waiver。
本次只重复读取既有六源、Queue.cpp 与已批准的 Pipeline.cpp，共 8 个去重 UE
路径、442676 B；六源和 Pipeline 的内容/metadata 在入口前后核对，Queue 沿用
固定 hash 和稳定 FD 读取，没有新增引擎路径或扫描。

## 读取记录与保全

最初是 32 份 / 4 MiB 固定小文本范围；协调者逐次批准扩展到 42 份，同一 4 MiB。
历史工具观察明确记录 `fixed-existing-text-count=41 full-content-bytes=1420206`；
随后批准的 W 为 20420 B；据此相加为 42 份 / 1440626 B。
这是一条历史节点记录及其加总，不是重新核验 42 条清单或重新扫描树的结果。
整文件 hash 读取不等于逐行语义审查；实际审查采用具体函数 sed/rg。
例如 RHI.cpp 的 `433-523,523-969,969-1120,1110-1215`，
Device.cpp 的 `211-440,440-560,1101-1408`，
Device.h 的 `538-675`，Memory.cpp 的
`530-555,591-630,733-800,1067-1110,2060-2095,2179-2238,4290-4350,4574-4640,4940-4980`，
DescriptorSets.cpp `285-420`，Pipeline.cpp `1190-1225,1327-1387`，
Renderpass.cpp `350-400`，RenderResource.cpp `123-166`，
Shaders.cpp `600-630`，Texture.cpp `840-904`，
PendingState.h `1-55`，Queue.h/cpp `1-115/1-75`；另有针对命名符号的 rg。

历史输出恢复自 `/tmp/carla-initgpu-transcript-20261205-page1.json` 和
`/tmp/carla-initgpu-transcript-20261205-recovered{1,2}.json`。
旧 cursor 及一次 fresh 分页实际返回 `source_changed`；
原页、fresh 页和错误均保留于同前缀 `page2/full{1,2}.json`，没有执行历史命令字符串。
Orca 还明确标记工具输入/输出截断：41 文件逐项列表在 Memory.h 行被截断。
因此完整 41 项逐文件 SHA/range 的历史 ledger 仍有窄缺口；
没有用新引擎读取或虚构 hash 填补，也不声称已恢复完整逐项审计。
本报告的六输入、六输出、canonical 和下列 proof 身份是实际保留的固定记录，
与未恢复项区分。

| 其他已保留的整文件身份（Runtime/ 下） | Bytes | SHA256 |
| --- | ---: | --- |
| `VulkanRHI/Private/VulkanGenericPlatform.cpp` | 7996 | `3e5fa706276cbefb1710aa66623066069142ad5aef704c2f59e6477beadfc2c1` |
| `VulkanRHI/Private/VulkanGenericPlatform.h` | 7425 | `34cbe4409768ad036373ed31cff5d152caaf7d63d4a1e3e4be5c501d88edded5` |
| `VulkanRHI/Private/Linux/VulkanLinuxPlatform.cpp` | 9870 | `03d4aa29626b1df30d9827cb8a1739d9729683acc10913ddfa90b9ef3c3b2381` |
| `VulkanRHI/Private/Linux/VulkanLinuxPlatform.h` | 2111 | `afc095f49fa42deecf4b104bb015017f710452f52e42c09028644e9864dd0a03` |
| `VulkanRHI/Private/VulkanDescriptorSets.cpp` | 47250 | `fd8d36b97c0e697531359a691b850fc9c4e5f77330cae0dce55f3df1c938cd8c` |
| `VulkanRHI/Private/VulkanDescriptorSets.h` | 32238 | `3ec5ab67ba71ad49f70402549a716b9bfc5deea8cef4edfdaa2bd7a0f947c51d` |
| `VulkanRHI/Private/VulkanMemory.cpp` | 192128 | `bf985e30f46377d8693f49aabf1fe82ba6f95f24bcd4c5428e143f47fd7d93a9` |
| `VulkanRHI/Private/VulkanQueue.cpp` | 6287 | `7832062214a51569141d13d5d190fb8e1cd05dc07aae23461cca2a0ec3a5a3da` |
| `VulkanRHI/Private/VulkanQueue.h` | 2038 | `37a9af844edce8d5ee9d56269a05ea8f1cccd9cd79b21eb108ee3811568dd2b4` |
| `VulkanRHI/Private/VulkanState.cpp` | 14576 | `1af7d9f82872ba2996b77641d4d9422769bef97e52d6feb3586fcb90e5e7b2be` |
| `RenderCore/Private/RenderResource.cpp` | 18988 | `c7db3d363a50962e35d9db0f80df35b8be1c3f5c133f40213ae7d040b1f6dc14` |

历史 ledger 命令可恢复的其他选中 UE 路径为 VulkanRHI/Private 下的
`VulkanMemory.h`（仅保留 33315 B 的截断行）、`VulkanContext.h`、
`VulkanCommands.cpp`、`VulkanPipeline.cpp`、`VulkanPendingState.cpp/.h`、
`VulkanRenderpass.cpp/.h`、`VulkanShaders.cpp`、`VulkanResources.h`、
`VulkanTexture.cpp`。Shaders/Resources/Texture 的 wc 观察为
31490/41105/107643 B；前两项身份另见已有 resource checker，Texture 完整历史
SHA 未恢复。不存在路径的原观察也保留：Public/VulkanGenericPlatform.h、
Public/Linux/VulkanLinuxPlatform.h、Private/VulkanCommandList.cpp 只有 rg 的
ENOENT；Private/VulkanStates.cpp 只有 wc/stat 失败，随后获准改为 VulkanState.cpp。
这些失败不是成功读到该文件。

最终 checker/native setUp/tearDown 对固定六份 ORIGINAL 的内容和元数据前后核对。
2026-12-05T21:10:28+08:00 再次观察 UE HEAD 同上、dirty Pipeline 139283 B /
`63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`。
没有 ORIGINAL、旧 prepared/E5 输入或 receipt、catalog、runner、B callback、
共享 helper/API、W/owner 或 root main 的修改；没有 artifact/tree/PCH/object/binary 扫描。

## 剩余验收界限

新宏 `CARLA_VULKAN_INIT_LIFECYCLE` 默认 0，enabled 分支仍无条件 `#error`，
依赖 resource/parent/service 和 nonshipping。新 cohort 尚待独审与协调者冻结；
不能用旧 E5 的编译结果证明本次 G/overlay。真实 target-wide macros/PCH/ABI、
canonical package closure、UE inter-module/DSO TLS 可见性与最终同版编译/链接仍待验证。
同一 native 可执行文件的多 TU marker 测试不能证明跨 shared-library 的 marker 合一。

全初始化期间的任意 callback、完整 stage rollback/replacement、提交后恢复、
构造失败和所有 graphics/raytracing/static sinks 的覆盖仍未完成。
GPU/UE/CARLA runtime 保持 PAUSED；本次 flags 均为 false，
`ue_build=UNBUILT`、`proposal=UNAPPLIED`、`bridge=NOT_IMPLEMENTED`。
CPU fixture 成功和初始化就绪判定均不构成运行许可。
