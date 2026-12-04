# 默认关闭的 UE Owner Admission 接入计划

日期：2026-12-04。承接 [build003 编译上下文](carla-vulkan-build003-context-20261204.md)。
新 ARM64 产物已保存且窄编译上下文经审查；完整宏/action/cache 来源仍未证明。
本阶段推进可复用的原生准入组件与真实源码接入补丁，尚未实现跨线程 Vulkan bridge。

## 待办与交付

| 步骤 | 状态 | 交付与验收 |
| --- | --- | --- |
| 1. 固定接入范围 | COMPLETE | 沿用 owner 协议与源码审计，先保护外层调用，不另造队列 |
| 2. 实现原生 owner/admission 组件 | IN_PROGRESS | 同一份 C++ 头供补丁与 CPU 测试使用，关闭/poison/generation 语义明确 |
| 3. 生成真实 UE 默认关闭补丁 | PENDING | 覆盖外层 compute、正常 Shutdown 与直接 Destroy，默认分支保留原路径 |
| 4. CPU 与补丁验证 | PENDING | 确定性交错、失败路径、临时源码副本应用核对；不执行 UE/Vulkan |
| 5. 独立审查与学习记录 | PENDING | 审查实际实现，区分 CPU 结果、未应用补丁与尚未完成的 runtime |
| 6. 提交并推送 | PENDING | 仅提交本阶段实现、测试和说明，不提交本地源码或构建产物 |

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
