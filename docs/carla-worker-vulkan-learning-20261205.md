# Worker 与 Vulkan 适配：怎样读这次进展

本轮将真实的CPU专用线程、对象准入和Vulkan参数类型接在了一起。测试中的
wrapper仍是假后端，真实UE调用入口尚待接线，不能理解成GPU或CARLA已跑通。

## 把一次调用拆开看

```text
G：父任务先取得外部许可，再读取已发布的RHI对象
    -> owner Token：首次读取Device/manager/layout之前取得许可
    -> W Permit：绑定本次外层Token，再捕获输入
    -> V Snapshot：复制entry/subgroup，保留真实类型的handle和参数
    -> W：同一套队列交给真实std::thread，执行一次wrapper
    -> Ticket.consume：调用方接收实际返回值和handle
    -> 调用方发布或清理结果，finish Permit，最后释放Token/父任务scope
```

G是“在读取包含Gate的对象之前保护它”；owner Token是“保护内部对象访问”；
W Permit管理这次同步调用在线程间的交接；V Snapshot管理输入指针图的副本。
它们不能互相替代。G提案只覆盖选定compute入口，应用/插件、直接getter和
返回对象最后引用等寿命仍有未决条件。

W确实创建专用原生线程；V确实使用本地真实Vulkan声明。测试通过注入的
typed fake wrapper返回结果，不加载Vulkan库，不接触设备或驱动。

## 新文件怎样产生，有什么用

| 文件 | 用途 |
| --- | --- |
| [外部父任务组件](../scripts/carla/carla_parent_admission.h) | 单槽控制器明确接收对象所有权；先关闭新登记，再等已接受调度和执行scope，最后授权精确删除 |
| [父任务提案](../scripts/carla/patches/ue-rhi-parent-admission-default-off.patch) | 三个真实RHI源码文件的未应用补丁；默认关闭、启用编译阻断，部分delta只编码变更而非完整源码 |
| [共用线程服务](../scripts/carla/carla_compute_worker.h) | 从旧bridge mock提取唯一队列/完成核心，旧facade和新typed Service共用，避免两份实现漂移 |
| [真实类型适配](../scripts/carla/carla_vulkan_compute_adapter.h) | 保留VkDevice/cache/module/layout、完整wrapper指针及VkResult/VkPipeline；深拷贝并重绑受支持输入 |
| [线程测试](../tests/test_carla_compute_worker_native.py) | 真实线程、准入、poison、取消确认、发布/退出顺序和abandon保留的有界验证 |
| [类型测试](../tests/test_carla_vulkan_compute_adapter.py) | 用11份固定本地声明检查参数、移动、准确结果、fallback、取消和排队poison |
| [父任务原生测试](../tests/test_carla_parent_admission_native.py)和[补丁测试](../tests/test_carla_parent_admission_patch.py) | 同一控制器的确定性交错和选定真实hook/片段检查，不是完整UE编译 |

实现以手工代码和临时选定源码副本中的补丁生成；原始UE和build003产物保持
不变。CPU测试的可执行文件在临时目录生成并清理；旧runner另保存固定输入、
编译/进程/maps等证据，新增canonical依赖也必须进入其快照。

## 三个容易误读的行为

`submit`按值接收Snapshot，拒绝前可能已经移动它。只有明确的预接受
Declined才允许持有效许可用原始输入 `fallback_with` 在原线程执行一次；
不能继续使用已移动的Snapshot，Rejected/Unknown或已提交调用不能重试。

VkResult不是简单的“0/1布尔值”。适配层保留实际status和pipeline handle，
包括非零compile-required和错误时返回的非空handle。调用方仍须按原责任
清理非空handle；不能为了报错方便直接写成null而泄漏。设备丢失用真实的
`VK_ERROR_DEVICE_LOST=-4` 分类，旧mock的数字不被当成真实Vulkan状态码。

丢弃已接受Ticket不能变成“任务安全取消”。该任务和借用对象会保留，
退出也可能持续等待；专门的负测命中原有10秒测试进程限额并验证没有
伪造安全销毁。它是失败保留验证，不是库提供10秒后恢复或强行释放的能力。

## 审查实际修了什么

W首次review发现旧facade的TLS退出回调会与控制线程join互等。修正把真实
worker身份检查放在外层shutdown锁之前；实际回归要求回调进入并正常返回，
真实线程join完成后才清理资源。另一个问题是必需头缺失时测试被SkipTest；
现在明确失败，两个头分别缺失的负测也检查不会启动编译。

两项修正已独立复审，core/Service和owner头字节未变。V的最终14项依赖
复验因此保持精确字节适用范围；主工作区还会以本仓库W头运行组合套件，
不继承作者工作树的include覆盖变量。

G的语义审查无具体阻塞。格式整理只改变补丁表示：三份实际应用源码的
完整字节保持相同，特殊构造函数段使用紧凑Git delta而非完整源码literal。
源码没有被格式化，checker也没有为此弱化。

## 学习和验证命令

```bash
make carla-parent-admission-check
make test-carla-parent-admission
make test-carla-compute-worker
make test-carla-vulkan-adapter
make test-carla-compat
```

前三组集中测试各有范围，完整兼容数量不与作者/reviewer重复运行相加。
实际主工作区组合结果记录在[能力计划](carla-capability-completion-plan-20261205.md)。
`make -n`仅显示命令，不计为测试执行。原生子进程保留2 affinity CPU、
1GiB AS、core0和原CPU/wall/file限额，TSAN未运行。

## UE接线还差什么

旧A提案在wrapper前直接commit Token，W要求自己管理commit/returned。
H阶段需要在捕获前建立caller Permit、显式传到真实wrapper边界、保留
完整原body，并以真实服务线程身份避免自排队；服务还须在正确owner时机
构造，在三阶段清理之前join和排空，不能执行两次commit。

这些接线会以默认关闭、启用阻断的真实源码提案交付。之后仍须核对实际
callback/日志锁序、返回引用清理、完整有效宏和新副本的引擎构建证据。
CPU组件通过不解除GPU/CARLA运行暂停，也不证明历史驱动故障已修复。

后续H接线已交付、两路审查通过并合入，见
[H接线学习说明](carla-ue-compute-wiring-learning-20261205.md)。
共用W增加只读线程身份访问器，新头19284字节及其V依赖已重跑；本文件前文
关于“W修正时头未变”的描述保留为那个检查点的历史。H仍是未应用提案，
完整UE翻译单元和真实运行没有因此通过。
