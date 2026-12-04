# CARLA Owner：Device 与 RHI 清理阶段

日期：2026-12-04，America/New_York。位置：this machine (local)，用户指定
的本地 DGX Spark workspace。工作树从 `091b90d` 开始；已读取主工作区
`ac12234` 提交的下一轮实现清单，以及 owner adapter 实施、学习、计划和
owner/cache/source 审计。本报告对应工作项 A，不包含其它 worker 的实现。

本次修改同一个 canonical owner 组件和未应用的六文件 UE 提案。正常
Shutdown 的前置资源清理、Device 本体销毁、RHI/instance 尾部现在分别记账；
只有三段全部返回且没有失败，才能进入 `Closed`。直接 Destroy 先发生时，
在任何 Device 本体修改前记录不可恢复原因并终止，不再先销毁本体，再等
Shutdown 碰到一个不能解释的“已关闭”状态。

| 边界 | 本次状态 |
| --- | --- |
| canonical 组件的有界 CPU 验证 | PASS |
| ORIGINAL 身份、可应用性、临时六文件副本的 hook 检查 | PASS |
| 新实现的独立人工 review | `ctx_9e93036d04c3` 已完成，未发现具体正确性问题，详见文末集成记录 |
| 补丁应用到 ORIGINAL / build003 | UNAPPLIED |
| 完整 UE 编译、链接、有效宏/include 路径 | UNBUILT / UNPROVEN |
| 真实跨线程 bridge / `bridge_enabled` | NOT_IMPLEMENTED / false |
| `profile_enabled`、`engine_runtime_tested`、`gpu_runtime_tested` | false |
| `carla_runtime_accepted`、`fault_reproduced` | false |
| ThreadSanitizer | NOT_RUN，未放宽限制 |

## 为什么不能直接补一次 Shutdown

本次实际读取 ORIGINAL 的六个补丁输入，以及两个必要的小范围下游文件。
以下行号都是未应用补丁时的 ORIGINAL 行号：

| 真实源码 | 对退出顺序的约束 |
| --- | --- |
| `VulkanRHI/Private/VulkanRHI.cpp:603-678` | Shutdown 先可选保存 cache，再 Prepare、清缓存、释放 render resources、sampler、ray tracing 和 pending deletes；随后 Destroy/delete Device，最后释放调试 callback、instance、console commands、library 和可选日志尾部 |
| `VulkanRHI/Private/VulkanRHI.cpp:1999-2004` | SavePipelineCache 经 `GVulkanRHI->Device->PipelineStateCache` 取 manager，不能在本体已退休后再做 |
| `VulkanRHI/Private/VulkanDevice.cpp:1288-1409` | Prepare 等待设备空闲并使用 context；Destroy 释放 pending state，删除 context/cache/manager，最后销毁 VkDevice；单纯 host token 排空不等于 GPU 空闲 |
| `VulkanRHI/Private/VulkanDevice.cpp:254-261` | 析构 fallback 会直接 Destroy，不先 Prepare，不能假设它已走正常前置清理 |
| `VulkanRHI/Private/VulkanRHI.cpp:829-842`、`VulkanDevice.cpp:1174-1264` | SelectDevice 的退出分支可保留空 Device；VkDevice 创建早于 context/manager 初始化完成，非空 handle 不等于完整对象可供正常清理 |
| `RenderCore/Private/RenderResource.cpp:115-120,447-451` | 全局释放会遍历资源并调用各自的虚函数 ReleaseRHI；例如 texture 释放 RHI 引用，不是一个无害的标志写入 |
| `VulkanRHI/Private/VulkanPipeline.cpp:1190-1227` | manager 析构会删除 layout 和 cache；其局部 cache 锁不能替代整个 owner 寿命 |
| `RHI/Private/DynamicRHI.cpp:423-449` | 正常 RHIExit 先 PSO shutdown 和 flush，再 Shutdown/delete RHI；这条正常链不能证明任意直接 Destroy 同样具备前提 |

因此，若本体先销毁，后续 Prepare/cache save/sampler 操作会访问已清掉的
资源，ReleaseRHI 还可能触发依赖存活 Device/context 的释放。直接跳过整段
资源释放，也没有证明外部仍持有的 RHI 资源已经消失。独立执行 instance
尾部同样不能解决这两种问题。当前没有覆盖全部 producer、资源及部分初始化
路径的恢复契约，所以本实现选择在破坏本体之前拒绝这条顺序。

这里的“终止”是启用提案中的显式进程 `std::abort()` containment。它不是
正常退出，也不是已修复直接析构；没有超时、detach、强制释放活动 token、
后台补清理或编造 VkResult。拒绝先在共享状态中留下具体原因，再在 gate
锁外记录日志并 abort；已有 void 清理函数没有可传播的成功/错误返回，本次
没有为其制造返回值。真实 fatal/logging/部分初始化策略仍需引擎集成审查。

## 同一份代码的契约

`Snapshot` 暴露三个独立的 `Pending / Running / Complete` 阶段：

1. `rhi_device_cleanup`：原 Shutdown 中从可选 cache save 到最终 pending
   deletes flush 的整段。Complete 表示原来受既有条件保护的语句返回，
   不表示本组件证明了全程序资源已被穷尽。
2. `device_destruction`：原 Device::Destroy 的正文，包含 context/manager
   清理和 VkDevice 销毁；正常路径由同线程 nested reservation 执行。
3. `rhi_tail`：从 delete Device 到完整 instance/console/library/日志尾部。

`begin_*` 返回 `Run / Done / Rejected`。仅 Device 的重复本体请求可返回
Done，调用方必须结束 nested reservation 后返回，不能重放正文。
`begin_rhi_tail()` 要求前两段已完成、没有未结束的 nested reservation；
`finish()` 现在返回 bool，leader 必须三段都完成，否则记录不可恢复失败。
补丁中的每个 finish 返回值都检查，不能吞掉失败。

`CleanupOutcome` 与 admission 生命周期分开：成功 leader finish 前始终
为 Incomplete；全段成功后为 Complete；任何失败/遗弃为 Unrecoverable，
保持 `Closing`，保留各段 Pending/Running/Complete，不提供 reset/reopen。
`cleanup_failure` 只记录第一个失败，后来的析构遗弃不能把真实原因抹掉。
follower 被唤醒后收到 Unsafe，后续 Shutdown/Destroy 也不能重试成成功。

直接 Destroy 先到会记录 `DirectDestroyBeforeRhiCleanup`，三段都保持
Pending，本体清理计数为零。即使 `GIsRHIInitialized` 为 false，也没有把
部分初始化或直接析构偷偷当成可恢复路径。前置清理正在执行时重入 Shutdown
会记录 `ReentrantRhiCleanup`，正在运行的阶段保留 Running，外层 permission
也同时失效。正常 Shutdown 先到则保留原同步顺序；其它线程的关闭请求等待
整个尾部，不在 Device 本体结束时提前拿到 AlreadyClosed。

上一轮 P2 的修正保留：`may_teardown()` 在 mutex 下检查当前线程、未消费的
leader/nested、已排空、Closing、非 abandoned；内部断言共用不递归加锁的
私有谓词。移动前的凭证、错误线程、已结束凭证、未结束嵌套导致的失败都
不能授权阶段操作。manager 析构进一步要求处于本体 Running 阶段。

真实 backend 仍在原线程同步执行一次，结果和 handle 原样传播，outer token
仍覆盖 cache hit、原路径和返回 RHI 引用构造/发布。原有 poison、producer、
generation 语义保持。原始工作、回调、析构、日志都不在 gate mutex 内运行。

这只处理已合法进入的调用。调用 Shutdown/Destroy 或读取成员 gate 时，
RHI/Device 的 C++ 对象必须有效，并保持到相关方法和等待结束；已经 delete
的对象不能再调用方法。特别是一个线程仍在 Destroy 内等待时，另一个线程
delete Device 的对象寿命不能靠 active token 计数自动证明。CPU fixture
保留自己的对象，未模拟真实 delete 与成员访问的合法性，这仍由工作项 C
给出证据，不能由本次并发测试升级为安全。

已通过 `git show 71ea33fc4488ebcf18ed5f09ee568ec2c54a2356:docs/carla-producer-lifetime-integration-20261204.md`
读取 C 的阶段性报告，并定点复看上述两个已选输入的构造片段。C 的报告当时
尚待独立审查，本次未重读其22文件集合，也未把其 coverage PARTIAL 变成
已验收。其父任务区别同样保留：关闭外部新父任务登记、等待已登记父任务与
未来 worker join，之后才能退休内层 owner。直接在 RHIExit 开头调用当前
内层 retire，会拒绝尚未到 first_access 的已登记任务，不能作为一行修复。
本次没有增加外部父任务框架。

## 文件各做什么

| 本次拥有并修改的文件 | 用途 |
| --- | --- |
| `scripts/carla/carla_owner_admission.h` | 唯一 canonical 实现；增加阶段、结果、粘滞失败和有条件的 whole-RHI 完成 |
| `scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch` | 在真实 Shutdown/Destroy/manager 位置调用同一实现；默认 0 和启用分支无条件 `#error` 保留 |
| `scripts/carla/check_owner_adapter_patch.py` | 对六个真实输入验证身份、应用和默认关闭 token 等价；对选定清理函数增加完整 token 形状检查 |
| `tests/carla_owner_adapter_fixture.cpp` | 扩展已有 fixture，使用 Event/CV 固定交错和阶段计数；没有新队列/worker/scheduler |
| `tests/test_carla_owner_adapter_native.py` | 直接编译该头文件，核对29个启用场景、默认关闭和始终有效的失败检查 |
| `tests/test_carla_owner_adapter_patch.py` | 检查真实补丁和36种删除、移动、重复、弱化或隐藏失败的 mutation |
| 本报告 | 中文问题解释、边界、实际命令、输入身份与待关闭条件 |

手工编辑使用 apply_patch；补丁最初在只含六个选定文件的临时 Git 副本机械
生成，后续只调整补丁文本。新增 Shutdown hunk 用等字节的删除/添加对保留
上下文，避免作为仓库文本的 patch 自身出现空格后接 tab/空白行诊断；应用后
源字节和 hook 检查仍核对原样。没有第二份 owner 实现或新增辅助源文件。
未修改 Makefile、协调者计划/待办/历史、其它 worker 文件、ORIGINAL、
build003 或完整引擎副本，未 merge/push main。

## 实际验证

首轮分别运行 native 15项和 patch 7项，均 PASS、0 skipped；随后补充运行中
reservation 移动和失败原因保留断言，并修正补丁 hunk 的空白/上下文。
编辑中一次 diff 空白检查和一次 apply 上下文检查失败；都已修正，未向原始
源码应用。最终集中复跑22项通过，加上相邻33项，本次最终覆盖55个不同
unittest 方法、0 skipped；不把首轮重复运行再加进这个数目。

```text
python3 -B -m unittest -v tests.test_carla_owner_adapter_native tests.test_carla_owner_adapter_patch
  22 tests PASS (15 native + 7 patch), 0 skipped, 4.398s
python3 -B -m unittest -v tests.test_carla_bridge_cpu_native tests.test_carla_owner_protocol
  33 tests PASS, 0 skipped
python3 -B scripts/carla/check_owner_adapter_patch.py
  OWNER_ADAPTER_PATCH_CHECK_PASS
  source_files=6, source_bytes=357351
  patch_applied_to_original=false, full_ue_build=UNBUILT
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine apply --check /home/my/orca/workspaces/my-ad/carla-lifecycle-integration/scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch
  exit 0，ORIGINAL 只读检查
git diff --check
  exit 0
```

29个启用场景包括原有12项、P2的5项，以及本轮12项：本体完成后等待整个
RHI、运行中凭证移动、三阶段各自显式失败/遗弃共6项，以及重入 Shutdown、
未结束 nested、提前开始尾部、只完成本体就 finish 共4项。关闭的两种先后
均使用 gate 的 Closing/retirement_waiters 和 CV 固定，未使用 sleep 或随机
调度。部分失败时 follower 确定正在等待，验证唤醒为 Unsafe、失败原因和
阶段进度不被覆盖。fake 清理重入 snapshot 验证锁已释放。

此外有1个默认关闭场景、4个 CLI 拒绝、1个 fixture 强制失败、1个 canonical
强制 abort、3个真实阶段 API 的移动前/已完成/错误线程 abort，以及 readelf
依赖检查。最终集中复跑构建4个临时 executable，使用 `native_command` 和现有 BUILD_FLAGS：
C++17、`-O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread -fno-exceptions
-fno-rtti -fno-elide-constructors`。最多2个 affinity CPU，AS 1GiB、core 0；
compile wall/CPU/file 为45s/35s/64MiB，run 为10s/5s/4MiB，保留更紧继承
限额。没有 TSAN 尝试或限制放宽；未加载 UE/CARLA/Vulkan/CUDA/NVIDIA。

补丁负测包括既有19个单改动和2个移动改动，再增加15个清理阶段改动，共
36种：资源释放前标完成、尾部先于本体、提前 finish、本体结束后访问 context/
Prepare、重复 release/sampler/context/instance、隐去失败原因、吞掉 finish
失败、抹去阶段完成/前置条件、接受已拒绝的直接关闭等。检查器精确比较选定
函数的 token 形状，不能代替 C++ parser、真实 UE 预处理、编译、callback
传递图或 producer/object 寿命证明；mutation 通过也不意味着穷尽所有错误。

## 只读源码身份

ORIGINAL：
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`，
HEAD `5502950e1644fc3863fbd7274150d36c7ff3523c`。前六行由检查器 no-follow
打开、普通文件/大小界限、前后 fd metadata 和完整 SHA256 校验，保留当前
有意修改的 Pipeline 工作字节，未用 Git HEAD 的 pristine 版本替换它。
路径相对于 `Engine/Source/Runtime/`。

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `VulkanRHI/Public/VulkanDynamicRHI.h` | 24591 | `05628e683a745a39cd6910dd797ed87cb5c1f0a4687f8d73de114d01ec4bfde1` |
| `VulkanRHI/Private/VulkanDevice.h` | 17895 | `5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1` |
| `VulkanRHI/Private/VulkanPipeline.h` | 22959 | `b522f53f92ac8d858958f34f9a3fb3a52c4900a6a2a1a7629c072a83f184d593` |
| `VulkanRHI/Private/VulkanRHI.cpp` | 88265 | `4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd` |
| `VulkanRHI/Private/VulkanDevice.cpp` | 64358 | `1e5fd5522e7ba12eeeac6ad5ea7a13bbe25859756701927a0102e2e0a2eaf3b7` |
| `VulkanRHI/Private/VulkanPipeline.cpp` | 139283 | `63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952` |
| `RenderCore/Private/RenderResource.cpp` | 18988 | `c7db3d363a50962e35d9db0f80df35b8be1c3f5c133f40213ae7d040b1f6dc14` |
| `RHI/Private/DynamicRHI.cpp` | 34272 | `bbae01d79f0474b1eac43b7164b94b8c062e19b9492c1305263b59d1850a5b5f` |

共8个去重源码文件、410611B；六个补丁输入357351B。直接区域查看、SHA、
检查器和临时小副本重复读取均限定这些文件；按相关进程可能完整读取其
选定输入保守计，累计低于24MiB，未超过24文件/32MiB限额。没有全树扫描、
binary/PCH/object 重哈希、引擎 compiler/preprocessor/build、生成 UE/CARLA
执行、GPU/驱动调用、Docker/Craft、网络/安装/系统变更。尾部两个文件只
补充正常退出和 ReleaseRHI 语义，没有扩大到插件/应用穷尽审计。

## 具体还缺什么

直接 Destroy 首先必须有经证明的 producer 停止、父 task 完成、全部资源
持有/最后释放、GPU/context 等待和部分初始化策略，才能讨论可恢复实现；
当前拒绝不会替代这些证据。调用 gate 前以及整个方法/并发等待期间的 RHI/
Device 对象寿命、返回 pipeline 后续寿命仍开放。正常路径还要求原有 UE
game/render thread、设备初始化等前提；CPU 并发测试没有取消这些前提。

callback 共享状态/传递 sink、caller-held locks、失败非空 handle 的归属、
真实同步 worker 的 consume/fallback/drain/join、有效编译宏和 canonical
include 输入身份也未在此关闭。启用分支无条件编译阻断必须保留，直到独立
接入审查和独立副本编译满足所有前提。之后仍需另行授权的 GPU A/B/A 与 CARLA
RPC/tick/传感器/正常退出产品验收；本次所有运行/产品/故障标志继续为 false。

## 独立审查与主工作区合入

独立review回执 `msg_a7156848161f` 确认未发现具体正确性问题。核对覆盖第一
失败保留、阶段进度、无活动/嵌套/运行中工作才可Closed、阶段完成绑定同一
有效凭证、上一轮P2许可修正、poison与生命周期分离，以及真实Shutdown/
Destroy/manager位置和默认关闭分支。

reviewer实际运行5项定向native测试及3项patch测试，无skip，包含17种阶段/
移动hook的负测；另运行4个选定fixture场景。合计20个native场景进程，其中
3个预期在NDEBUG下SIGABRT。遵守原2CPU/1GiB AS/core0等限制，源码核对
限于8份选定原始文件及32MiB读取预算，没有原始写入或引擎/GPU运行。

协调者以 `8337eae` 合入七文件实现，`make carla-owner-adapter-check` 实际
通过，六份原始源码共357351字节身份保持，补丁只在临时副本应用。
新阶段没有放宽原资源限制或删除启用分支编译阻断。C路证据已另行合入，
仍明确外部父任务准入和物理对象寿命缺口；本实现不关闭它们。

主工作区随后实际执行 `make test-carla-compat`，374项unittest方法全部通过，
无skip，耗时31.244秒；包含当前22项owner-adapter、20项producer证据及原有
兼容测试。worker与reviewer的重复运行不加进374项，尚未合入的B路callback
实现也不计入。原生fixture保持原CPU/AS/core/时间/文件限制，没有运行引擎、
Docker或GPU，也未改动ORIGINAL/build003。
