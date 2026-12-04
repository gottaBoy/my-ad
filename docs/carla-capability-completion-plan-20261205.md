# CARLA Bridge 能力补齐计划

记录日期：2026-12-05。
起点 `b27147c`：三阶段清理与producer证据已合入，完整兼容374项通过；
callback修复已经独立审查，无正确性阻塞，已以 `c61a918`、`0da43ec` 合入。
真实跨线程引擎bridge仍未接入，GPU/CARLA验收暂停。

## 可交付能力

| 项目 | 实现内容 | 状态 |
| --- | --- | --- |
| B收尾 | 已审查修复和格式整理已合入；补丁/收据校验通过，完整兼容396项通过、无skip | COMPLETE |
| G外部寿命与父任务 | 稳定外部发布/删除保护；先登记父任务再调度；关闭新登记但允许已接受父任务排空 | IN_PROGRESS |
| W专用线程服务 | 从已有bridge队列复用/提取共用执行核心，接合canonical owner；真实线程、结果消费、fallback、poison、drain/join | IN_PROGRESS |
| V真实类型适配 | 使用已有本地Vulkan声明，保留真实参数/handle类型，复制受支持指针图并重绑，禁止任意loader/driver调用 | IN_PROGRESS |
| I集成与审查 | 分阶段独立review、CPU回归、提案组合检查、文件说明和学习记录、提交推送 | PENDING |
| E完整引擎接入 | 默认关闭提案的共用头/include、实际有效宏和同次输入/动作/输出身份；独立新副本编译 | DEPENDS_ON_G_W_V_AND_GATES |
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
未交付代码不计入该结果，仍未应用引擎补丁、编译UE或启动GPU/CARLA。
