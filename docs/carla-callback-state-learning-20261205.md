# Callback State：这次补齐了什么

记录日期：2026-12-05。callback是底层调用过程中执行的回调函数。
本次补齐它的消息去重状态和诊断参数发布；完整UE补丁仍未应用/未编译，
真实日志、ensure和stack trace的全部等待关系尚未证明。

## 原来为什么可能出问题

原函数通过共享集合记录“这条消息是否已经打印”。假设两个线程同时收到
相同消息，都先查询“没见过”，然后打印，最后再写入集合。除了重复输出，
共享集合本身的读写也没有这段代码内的同步。日志输出若重新进入回调，
新调用还可能在旧调用记录消息之前再次看到“没见过”。

修正先在共用原子状态中取得该消息的记录位置，决定是否打印，再调用原来的
日志。决定阶段不分配内存、不调用日志、不持跨回调锁：

```text
收到回调
    -> 保留原有消息排除和严重程度检查
    -> 对有效消息bucket进行有界原子去重，先记录再决定输出
    -> 原来的日志/低层debug输出
    -> 按不可变诊断参数判断是否输出stack trace
    -> 保留VK_FALSE返回
```

原子变量（atomic）保护的是这段状态，不是整个回调；真正日志等后续函数
仍可能持锁或等待。不能因为去重集合安全，就宣称所有回调都安全。

## 明确的容量和行为

| 项目 | 当前规则 |
| --- | --- |
| 消息分类 | 5个bucket，每类256个位置；消息保留原CRC身份语义 |
| 同一消息并发首次到达 | 一个调用先占位置，普通消息输出由该调用负责；不承诺输出函数最终一定返回 |
| 未知bucket或表满 | 不越界、不误吞新消息；未记录的消息继续打印，可能重复 |
| 暂时关闭unique filter | 继续打印，不清除历史；再开启后继续使用已有记录 |
| 诊断pattern | 最多1023个ANSI字节及NUL，setup准备后一次发布，之后不可修改 |
| pattern过长 | 明确报告可选stack参数不可用，保留validation/debug消息输出 |
| setup发布尚未完成 | 回调立即读取为“无pattern”，不等待发布者，避免新增自等 |
| 匹配pattern的重复消息 | 仍执行原来的stack诊断，不能因普通去重而静默取消 |

## 文件怎样产生与使用

| 文件 | 产生方式和用途 |
| --- | --- |
| [共用状态头文件](../scripts/carla/carla_vulkan_debug_callback_state.h) | 手工实现的唯一canonical代码，原生测试和真实补丁引用同一份 |
| [真实UE提案](../scripts/carla/patches/ue-vulkan-debug-callback-state.patch) | 对选定真实源码生成的一文件差异；默认宏为0，宏为1仍有明确编译阻断 |
| [只读检查器](../scripts/carla/check_callback_state_patch.py) | 核对真实源码身份，在临时副本应用补丁，检查默认关闭等价及选定hook顺序 |
| [原生fixture](../tests/carla_callback_state_fixture.cpp) | 测试共用状态，并编译从实际临时补丁结果提取的回调函数，日志等以明确的小型shim替代 |
| [原生测试](../tests/test_carla_callback_state_native.py)和[补丁测试](../tests/test_carla_callback_state_patch.py) | 有界GCC编译/运行、精确输出/返回值及并发重入检查、实现和hook负测 |
| [sink收据](../config/carla/bridge-callback-state-sinks-20261204.json) | 24份源码身份和59个行区间位置，记录真实日志/诊断传递路径；不是完整调用图 |
| [实施记录](carla-callback-state-integration-20261204.md) | 实际运行、字节/hash、独立审查、格式修正历史和未决条件 |

shim可以理解为测试中的简化替身：它让选定真实回调函数编译并检查输出，
但并没有执行UE真正的FString、编码转换、日志、ensure、stackwalk或messenger
注册。setup路径只做源码顺序检查，不能把它说成完整引擎编译成功。

## 怎样验证

```bash
make carla-callback-state-check
make test-carla-callback-state
```

第一个命令在主工作区实际返回 `CALLBACK_STATE_PATCH_CHECK_PASS`，核对原始
`VulkanDebug.cpp` 的169810字节及完整hash。必须同时看：

```text
patch_applied_to_original=false
full_ue_build=UNBUILT
header_include_hookup=UNBUILT
bridge=NOT_IMPLEMENTED
profile_enabled=false
```

集中套件有22个unittest方法，包含7个共用状态场景、8个提取真实回调的场景、
故意损坏实现/补丁的负测、CLI拒绝和始终有效的断言。方法数与场景数不同。
两个模块已加入 `make test-carla-compat`；本轮完整结果见
[能力补齐计划](carla-capability-completion-plan-20261205.md)。

主工作区本轮完整兼容实际396项通过、无skip，包含B的22项和已有374项。
另外核对两种patch生成的172268字节源码相同，以及24份sink源码hash与59个
区间位置匹配；这不是396次真实引擎运行，也不包含G/W/V尚未交付的实现。

原生子进程最多两个affinity CPU、1GiB地址空间、core0和原CPU/wall/file
限制，保留更紧继承限制。只编译测试程序，不加载Vulkan/UE/驱动依赖，
ThreadSanitizer未运行，不能写成sanitizer通过。

## 还缺哪些能力

这次进一步追踪的真实后续路径有具体等待：日志redirector会持有读/写或
primary锁调用sink；可选file writer可能等待写入计数；ensure的非递归
FormatMutex覆盖后续处理；Unix stackwalk还有共享的 `GHandlingEnsure`。
实际装入的GWarn/sink、CVar/setup寿命、完整allocator/LLM及层/驱动路径
仍未穷尽。

目前没有观察到完整的“callback回取ComputePipelineLock或cache Write”
调用链，不能把潜在等待画成已发生的死锁，也不能因此宣称没有死锁。
默认关闭和编译阻断会保留，直到对象寿命、worker接合、真实锁序和完整
引擎构建证据具备。GPU/CARLA运行验收仍暂停。
