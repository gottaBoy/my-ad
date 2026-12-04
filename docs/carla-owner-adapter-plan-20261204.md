# 默认关闭的 UE Owner Admission 接入计划

日期：2026-12-04。承接 [build003 编译上下文](carla-vulkan-build003-context-20261204.md)。
新 ARM64 产物已保存且窄编译上下文经审查；完整宏/action/cache 来源仍未证明。
本阶段推进可复用的原生准入组件与真实源码接入补丁，尚未实现跨线程 Vulkan bridge。

本文件保留初始准入阶段的计划与验证历史。后续三阶段退出实现已以 `8337eae`
合入，当前阶段/失败语义见[生命周期记录](carla-lifecycle-integration-20261204.md)，
并行进度见[下一轮清单](carla-bridge-next-implementation-plan-20261204.md)。

## 待办与交付

| 步骤 | 状态 | 交付与验收 |
| --- | --- | --- |
| 1. 固定接入范围 | COMPLETE | 沿用 owner 协议与源码审计，先保护外层调用，不另造队列 |
| 2. 实现原生 owner/admission 组件 | CPU_VERIFIED | 已以 `2f0e653`、`1a52667` 合入，P2修正及5项回归经独立复审 |
| 3. 生成真实 UE 默认关闭补丁 | DELIVERED_UNAPPLIED | 六文件提案已交付、可应用检查通过；启用分支编译阻断，真实树未修改 |
| 4. CPU 与补丁验证 | INTEGRATION_PASS | 修正后worker的17+33项通过；主工作区完整兼容349项通过、无skip，含新增17项 |
| 5. 独立审查与学习记录 | REVIEW_COMPLETE | `ctx_28795854c2a0` 确认P2解决、无新问题；学习说明和命令入口已补齐 |
| 6. 提交并推送 | COMPLETE | 实现、修正、命令入口和学习记录提交并推送main；不含本地引擎或产物 |

## 为什么先做它

owner 是管理 device、manager、layout 等对象寿命的一方；admission 是进入
这些对象之前的准入检查。token 记录一个尚未结束的外层调用。shutdown 先停止
接收新调用，再等已有 token 释放，才能继续销毁对象。

现有 wrapper 被调用时，外层已经读取 layout/module。把准入仅放在 wrapper
会遗漏这些读取、cache hit、fallback（原线程回退）和最终 map 发布。
已有 cache shared guard 也不保护 manager/device/layout 的完整寿命。

本阶段必须使用实际源码边界：

- `FVulkanDynamicRHI::RHICreateComputePipelineState`：首次解引用 Device/manager
  之前取得保护，保持到返回值构造、cache hit、原路径调用和结果发布结束。
- `FVulkanDynamicRHI::Shutdown`：在 cache save、Prepare 和资源释放之前关闭
  同一准入并排空已有调用。
- `FVulkanDevice::Destroy`：直接析构也进入相同的幂等关闭协议，不能假设
  必定先执行 `PrepareForDestroy`，不能用 `vkDeviceWaitIdle` 代替 host drain。

稳定控制状态不能依赖先解引用待销毁 Device。首次访问许可与关闭共享同一
原子决定点；已获许可的调用可在 Closing 期间排空，未获许可者不能访问
owner、fallback 或编造 backend result。poison 禁止新的 backend 决定，
不覆盖 lifecycle，也不能取消已经提交的调用。

## 实施边界

原始 `third_party` 和已使用的 build003 snapshot 均保持只读。交付独立补丁
与共用原生组件，在临时小副本检查补丁应用与 hook 位置；本阶段不复制全树、
不改已封存清单、不再构建 UE、不启动生成程序、Docker、Vulkan 或 GPU。
如果实际源码暴露未解决的锁序或生命周期条件，保留具体阻塞和补丁不可启用
状态，不用新的模型 PASS 取代真实证据。

不新增第二个队列框架。既有 C++ bridge mock 与 Python owner/callback 模型
继续作为协议参考，本阶段原生组件应能直接用于所交付的 UE hook 补丁。
补丁默认关闭；跨线程 dispatch、真实 producer 穷尽、caller-held guards 与
callback sinks、失败 handle 清理和完整编译宏证据仍有各自验收项。

## 验证和记录

CPU 子进程沿用既有测试的资源限制：最多两个 affinity CPU、1 GiB 地址空间、
禁 core、有界 wall/CPU 时间及文件输出。保留更紧的继承限制，不为 sanitizer
放宽限额；无运行结果就记录 NOT_RUN。

重点验证首次访问与关闭的两种先后顺序、cache hit/原线程路径的 token 范围、
producer 关闭、stale generation、poison 后不新增 backend 决定、结果发布前
不得销毁、并发关闭幂等和直接 Destroy。使用条件变量或 latch 固定交错，
不用 sleep 或调度运气作为通过依据。

学习记录须解释新增文件如何产生、用途、实际执行的命令与结果；分别记录
原生组件验证、真实 UE 补丁应用检查、完整引擎编译和运行状态。本阶段即使
CPU 通过，也仍为 `bridge=NOT_IMPLEMENTED`、GPU/runtime 未验收。

## 首轮独立审查

审查回执 `msg_0ddfdf6a97b9` 指出：`Retirement::may_teardown()` 只检查历史
角色，已移动、已结束或嵌套 reservation 被遗弃后的凭证仍可返回 true。
后续 `begin_owner_destruction()` 的检查目前会 abort，未证明存在实际 UE
销毁绕过，但公共 API 的授权结果不准确，合并前必须修正。

修正要求是同步检查凭证仍有效、未结束、属于当前线程、已排空且未废弃；
内部持锁调用须共用不重复加锁的谓词，避免递归锁死。补齐上述负例及
有效 leader/nested 正例，复跑后再独立审查；首轮问题与验证历史保留。

worker 后以 `ea29eaf` 交付修正，公共方法同步调用私有持锁谓词，内部
`require_owner()` 复用同一谓词而不递归加锁。新增已移动、已结束、嵌套
遗弃、错误线程及有效嵌套/poison 的5项回归；17项新测试及33项相邻测试
通过、无skip。独立复审 `ctx_28795854c2a0` 已以回执 `msg_6f51f1957139`
确认 P2 解决、没有新增具体问题；另实际执行6个定向原生测试方法，共17次
场景运行，通过、无skip。实现及修正已分别以 `2f0e653`、`1a52667` 合入。
补丁依然未应用/未编译，启用分支仍被阻断；复审不关闭真实接入的未决条件。

入门见[学习记录](carla-owner-adapter-learning-20261204.md)，源码身份与精确
验证历史见[实施报告](carla-owner-adapter-implementation-20261204.md)。
新增 `make carla-owner-adapter-check`、`make test-carla-owner-adapter`，
两个测试模块同时纳入 `make test-carla-compat`。

## 主工作区集成验证

2026-12-04 实际执行：

```text
make carla-owner-adapter-check
  OWNER_ADAPTER_PATCH_CHECK_PASS
  source_files=6, source_bytes=357351
  patch_applied_to_original=false, full_ue_build=UNBUILT
make test-carla-compat
  Ran 349 tests in 28.742s
  OK，0 skipped
make -n test-carla-owner-adapter
  正确展开两个新测试模块；此项仅核对命令接线
```

349项包含新增17项以及已有相邻 native/protocol/callback 测试，不与 worker
的50项或 reviewer 的定向复核相加。完整兼容入口中的容器/Craft 等隔离负测
使用 fixture，不是本轮启动真实服务；仅有界原生 CPU fixture 实际编译/运行。
本轮没有应用引擎补丁、编译或启动 UE/CARLA，也未执行 Vulkan/GPU。
