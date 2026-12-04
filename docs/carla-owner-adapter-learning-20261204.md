# Owner Adapter：这次做了什么，怎样学习

日期：2026-12-04。先记住结论：可复用的 C++ 准入组件已实现并经 CPU 验证；
真实 UE 接入补丁已写出并通过应用检查，但没有应用或编译，更没有启动 GPU。
跨线程 Vulkan bridge 仍未实现。

## 从一个具体问题开始

假设线程 A 正在创建计算管线，要读取 device、manager、layout 和 module。
同时线程 B 开始退出，准备删除这些对象。如果 A 还在使用，B 就不能删除。

这次的组件记录“还有多少个外层调用没有结束”。它不负责生成图像、修复驱动
或执行 Vulkan。它提供的保护顺序是：

```text
调用 A：取得 token -> 获得首次访问许可 -> 读取对象/创建/命中缓存
        -> 消费结果并发布 -> 构造返回值、清理局部对象 -> 释放 token

退出 B：关闭新准入 -> 等现有 token 全部释放 -> 取得销毁凭证
        -> 活设备资源清理 -> Device本体销毁 -> RHI/instance尾部 -> 全部结束
```

这里的“发布”是把已创建对象加入原来的 map 等结构，不是发布到网络。
token 必须覆盖 cache hit（缓存命中）和 fallback（原线程回退），因为这些
路径也会读取对象。`finish()` 标记处理完成，token 析构才减少活动计数；
因此返回值构造和局部对象清理仍处于保护范围。

## 为什么退出要分三段

后续生命周期实现已以 `8337eae` 合入，仍属于未应用的UE提案。
“Device本体已销毁”不能直接等同于“整个RHI退出完成”：

| 阶段 | 做什么 | 需要哪些对象仍有效 |
| --- | --- | --- |
| 活设备资源清理 | 保存cache、Prepare、释放render resources/sampler、flush pending deletes | Device、manager、context仍存活 |
| Device本体销毁 | 清理context/manager/cache，最后销毁VkDevice | 前置资源清理已完成 |
| RHI/instance尾部 | delete Device，移除callback，销毁instance、console/library等尾部 | Device本体已完成，RHI与instance尾部按原顺序处理 |

同一组件给每段分别记录 `Pending -> Running -> Complete`。只有三段都完成、
没有活动token或未结束嵌套凭证，整体才允许成为 `Closed`。失败时保留首次
原因及已执行进度，不把“本体已结束”冒充“全部成功”。

如果直接Destroy先到，当前提案会在本体修改之前拒绝，记录
`DirectDestroyBeforeRhiCleanup`，并走显式进程终止处置。这是未证明能恢复的
顺序，不是已经修复直接析构。不能事后重做cache save/Prepare，也不能跳过
外部资源释放就宣称正常退出。完整源码解释见[三阶段记录](carla-lifecycle-integration-20261204.md)。

## 关键词对照

| 词 | 中文及本次含义 |
| --- | --- |
| owner | 负责对象寿命的一方，例如拥有 layout 的 manager |
| admission | 准入，决定一个外层调用能否进入 |
| token | 调用凭证，持有期间计入尚未完成的调用 |
| first access | 首次访问许可，在解引用真实对象之前与关闭竞争 |
| producer | 请求来源；本组件支持关闭指定来源，真实调用方是否覆盖完整仍须证明 |
| generation / identity | 代次/身份，防止旧调用进入另一个对象的控制状态 |
| poison | 中毒标记，禁止新的 backend 决定；不撤销已提交调用的真实结果 |
| backend commit | 决定执行一次底层调用，之后不能因关闭再执行一次或猜测结果 |
| drain | 排空，等待已接受的调用完成并释放凭证 |
| retirement reservation | 退休/销毁凭证，排空后允许指定线程执行退出操作 |
| leader / nested | 关闭主导者/同线程嵌套关闭，例如 Shutdown 内再调用 Destroy |
| unapplied / unbuilt | 补丁未应用/完整引擎未构建，不能理解成已经进入 CARLA |

## 先分清三种竞态

| 先后关系 | 允许发生什么 |
| --- | --- |
| 关闭先于首次访问许可 | 不读取对象，不调用 backend，不回退，不编造结果 |
| 首次访问许可先于关闭 | 已受保护的调用可继续完成；退出线程等待 token |
| backend 已提交后发生 poison | 该调用继续传播实际结果；禁止新的 backend 决定 |

这些先后关系在测试中用条件变量和事件固定，不靠反复运行碰运气。
组件的 mutex 只保护决定点和计数，不持锁执行 backend、回调、发布或销毁。
这不能证明真实 UE 调用者没有持有其它会引发回调死锁的锁。

## 文件怎样产生，有什么用

| 文件 | 如何产生与用途 |
| --- | --- |
| [carla_owner_admission.h](../scripts/carla/carla_owner_admission.h) | 手工实现的共用 C++ 组件；测试直接编译它，UE 补丁引用它，避免两份实现漂移 |
| [默认关闭补丁](../scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch) | 在临时选定源码副本生成的六文件差异；描述真实外层入口、Shutdown、直接 Destroy 与 token 传递 |
| [check_owner_adapter_patch.py](../scripts/carla/check_owner_adapter_patch.py) | 检查六份本地源码身份、补丁可应用性、hook 顺序与默认关闭分支；实际应用只发生在临时副本 |
| [原生 CPU fixture](../tests/carla_owner_adapter_fixture.cpp) | 用假对象、假结果和计数器调用同一个组件，固定并发交错；不包含 Vulkan 或引擎实现 |
| [原生测试](../tests/test_carla_owner_adapter_native.py) | 用本机 GCC 编译 fixture 并运行，核对结果、失效凭证、默认关闭与始终有效的断言 |
| [补丁测试](../tests/test_carla_owner_adapter_patch.py) | 删除、移动或拆开 hook 的负测，避免检查器把明显错误的接入位置当成通过 |
| [实施报告](carla-owner-adapter-implementation-20261204.md) | 保存源码 hash、实际命令、验证范围、首次审查问题及修正历史 |

测试生成的原生可执行文件在临时目录中，测试结束后清理；单个场景的 JSON
写到 stdout。它们不是 build003 的 `CarlaUnreal`，也不会更新那份产物。

补丁尚未把共用头文件安装到 UE，也没有添加引擎 include path。其启用分支有
明确的 `#error`；仅设置宏为 1 不能启用它。当前交付用于继续审查与集成准备。

## 按这个顺序验证

先运行：

```bash
make carla-owner-adapter-check
```

本机实际返回 `OWNER_ADAPTER_PATCH_CHECK_PASS`，检查六份源码，共 357351
字节。输出中的这些字段要一起读：

```text
patch_applied_to_original: false
full_ue_build: UNBUILT
bridge: NOT_IMPLEMENTED
profile_enabled: false
engine_runtime_tested: false
gpu_runtime_tested: false
```

PASS 表示当前源码匹配且补丁的选定形状检查通过，不表示引擎已使用补丁。
源码版本变化会导致身份校验失败，需要重新审查，不能直接改 hash 追认。

再运行集中测试：

```bash
make test-carla-owner-adapter
```

三阶段实现后，该命令包含22个unittest方法：15个原生测试和7个补丁测试。
一个方法可以运行多个场景，不能把“方法数”当作“场景数”。原生验证包含
29个启用场景，以及默认关闭路径、CLI拒绝和强制失败检查。补丁负测覆盖
36种移除、移动、拆分、重复或隐藏失败的改动。

本阶段已将这两个模块加入 `make test-carla-compat`。完整命令还会检查已有
TLS、bridge mock、owner/callback 模型和本地 worker 协议；这些通过仍各有
范围，不能累计为 CARLA 产品验收。

最初准入组件合入时，主工作区完整兼容结果是349项通过、无跳过，包含当时
17项新方法；这是历史结果。三阶段实现和C路证据合入后，完整兼容测试
实际为374项通过、无skip，包含当前22项owner-adapter及20项producer证据。
详情见[下一轮计划](carla-bridge-next-implementation-plan-20261204.md)。
这些数量均为测试方法数，不是真实引擎场景数。

原生编译/运行子进程最多使用两个 affinity CPU、1 GiB 地址空间，禁 core，
有 CPU/wall/file 限制，继承更紧的限制；不加载 GPU/引擎依赖。

## 这次审查为什么有价值

首次实现的 `may_teardown()` 只记得凭证曾经是 leader 或 nested。这相当于
只检查预约单上写着“已批准”，却没有检查它是否已经使用、转交或失效。

独立 reviewer 用实际 C++ 代码证明：已移动的凭证、已经结束的 leader、
嵌套退出失败后仍存活的 leader，都可能错误返回 true。后续检查仍会 abort，
没有证明实际 UE 能绕过销毁保护，但公共 API 的授权答案不准确。

修正后，查询同时检查共享状态、当前线程、关闭阶段、排空与凭证有效性；
内部持锁检查复用私有谓词，不重复加锁。5 项回归覆盖上述情况、错误线程，
以及合法 leader/nested 在 poison 后仍可排空退出。独立复审已确认问题解决。

## 剩下怎样推进

接下来要明确真实 RHI/Device 在取得 token 前的寿命、全部 producer 的关闭、
caller-held guard（调用者持有的锁）与 callback sink（回调后续路径）的等待
关系。直接Destroy先发生目前明确拒绝，安全恢复所需的资源和部分初始化
契约仍未证明。失败handle清理、完整有效编译宏也还缺证据。

这些条件明确后，才能设计独立新副本的完整引擎编译验证，并继续接真实 worker
及其 drain/join。当前组件没有 worker，不能把“活动 token 归零”说成“真实
worker 已 join”。GPU A/B/A 和 CARLA 产品验证继续保持暂停。
