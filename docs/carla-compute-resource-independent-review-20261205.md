# Compute 资源寿命独立审查

日期：2026-12-05，本机本地。
对象为精确提交 `f89e6b35386dec3d04bb34625f10df0463ff70b2` 的九个 owned 文件。
先读协调者 main 的剩余实现契约及作者报告的资源章节。
`74fb2ff`、`58f20c3`、首 include 修正 `09cc2d3` 只作为已审依赖，
不把此前主线或并行 T7 工作重新算作资源实现。

## 结论

本次范围内未发现具体正确性问题。
最后一版标准入口的直接验证缺口已由本次精确 Git export 验证补齐：
7 core + 4 source 方法直接运行全部通过，无 skip、无 source-reader 替换。
这不是完整 UE 生命周期、实际渲染调度或 GPU 验收。

## Canonical 协议

`carla_parent_admission.h:55-92` 在原 G State 内加入 resource count/epoch，
没有第二个 controller 或队列。默认 parent 4096、resource 65536；
各自到容量时拒绝，resource epoch 到最大值后保留 sticky failure，不 wrap。
`Permit::borrow_resource()`（205-212）只接受同一 State/Key、Executing、
Open/Closing 的有效父许可；Consumed、Failed、过期或空许可不能新建 lease。
Closing 不撤销已接受父调用完成创建的权利，也不开放新 enrollment。

ResourceLease 为 move-only。它保留 State 中 adopted owner 的独立计数；
移动不重复计数，释放在同一 mutex 内减计数并推进 epoch。
其访问在 Closing/Failed 仍允许既有最后清理，Deleting/Deleted 或错误 Key 拒绝。
ResourceWake 只保存稳定控制状态和 Key，没有指针访问/借用 API，
不增加资源计数；旧 generation/Deleted 通知不能影响下一代。

`Retirement::drain_resources()`（311-337）在锁内先读 epoch，锁外调用 progress，
再持同一 wait mutex 核对 count/epoch 后 CV wait。最后 Release 位于 flush 后、
wait 前时也不会丢失唤醒。没有 polling、新队列或超时伪完成。
unsupported progress 保留 sticky failure，不授权 delete。
`cleanup_ready()`、`cleanup_complete(true)` 和 `destroy()` 均要求资源为零；
实际 UE Shutdown 另要求完成 resource drain。controller/permit/resource 各自包含
对象和线程使用前提，没有声称 Gate 或 wake 能修复已悬空的 C++ 对象。

H 的新三参数 Call 只保存同一父许可引用；
`parent()`/`borrow_resource()` 限原 caller，backend TLS 中拒绝。
原两参数 Call 保持有效，缺父许可时不能用新资源工厂。
真实 outer/manager 先取得并验证 lease、owner 和输入 shader 的 ResourceAuthority，
之后才访问 Gate、Device/manager getter、Vulkan cast、shader key/metadata。
输入 raw shader 仍需 caller 预先持有有效 RHI ref。

## 实际析构与引用图

核对实际选定 class declaration，而非仅用简化 Asset 推断：

- FVulkanComputePipeline 的基类顺序是 FVulkanPipeline、
  FRHIComputePipelineState；逆序析构先释放 FRHI compute shader 引用，
  再进入首 pipeline base。首成员 lease 最后析构，覆盖 notification、
  deferred pipeline enqueue 和其余成员尾部。
- compute shader 的 lease 位于 FRHIResource 首成员，晚于 Vulkan shader base、
  FRHI shader data 及 resource 析构体释放。CarlaAuthority 指向该稳定成员，
  没有用可重绑 static Device 为旧 shader 授权。
- Module 的 private 首 lease base 晚于 FThreadSafeRefCountedObject 析构；
  selected compute module 使用实例 Device。未选 graphics/raytracing 的原 static
  Device 路径仍明确未认证。
- FRHIResource::Release 在 ref 仍有效时先复制 wake，再 atomic decrement /
  MarkForDelete；发布到删除队列后只用局部 wake，不再读 this/member/virtual。
  lease 直到实际析构、manager notification 和 native deferred enqueue 尾部才释放。

原 pipeline/ShaderMap 为 raw index，不能将 Reset 当作减引用。
提案使 compute pipeline map 真正 owning，并为 shader factory 添加 owning
TRefCountPtr 侧表；原 ShaderModules 的 owning refs 也单独提取。
关闭在锁内 swap/reset 索引，在锁外 Empty 实际 owning refs；
NotifyDeleted/OnDelete 只移除仍指向自身的 alias，没有额外 Release raw entry。
新 module/manager helper 保留输入 owner/generation 检查。
ordinary error/non-null handle 精确保留，最后走原 enqueue 一次；
未新增 vkDestroy、伪造 VkResult 或清空错误 handle。

## 关闭与真实 Flush 约束

实际路径保持 G scheduling/parent drain，再 W shutdown/真实 join，
然后释放 cache/module owning refs、progress-driven resource drain，
最后 A retire/三阶段和 Device 删除。progress 调用没有跨 G/controller、
cache/module/map 或 queue mutex。

直接核对了 RHIResources.cpp 的 MarkForDelete/Gather/Delete 和
RHICommandList.cpp 的 Submit、ImmediateFlush 及原删除 while-loop：
Submit 要求 rendering thread，FlushRHIThreadFlushResources 加入 flush/delete flags；
extended queue 只有 `GRHIResourceLifetimeRefCount == 0` 才被收集。
测试提取该完整 ImmediateFlush 体、policy assignment、affinity statement 和
删除循环，保留 FRHICommandListExecutor friend 作用域，未公开私有删除方法。
真实 GPU submission、task graph 和 command-list 调度仍是显式 shim。

提案在 cache release/wait 前及 progress 内拒绝错误 affinity 或非零 global hold，
不清零真实全局状态，不把不支持的完整 shutdown 记为成功。
旧 compute/module/rebuild 和未 publication shader 路径明确拒绝。
这不解决合法 extended scope 的全部跨线程调度，也不关闭其余资源图。

## 直接验证

固定导出目录为 `/tmp/carla-resource-review-L5S84Z`。
代码/测试/依赖均来自精确 Git；未使用作者的 cached-source replay，
未替换 read_sources、snapshot_declarations、生成逻辑或断言。
`-S` 仅排除 ambient site package，仍是直接标准 unittest 入口。

```text
PYTHONDONTWRITEBYTECODE=1 python3 -B -S -m unittest -v \
  tests.test_carla_compute_resource tests.test_carla_compute_resource_source
Ran 11 tests in 15.019s
OK，0 skip
```

该次有 4 次成功 GCC 构建和 1 次预期 guard 编译错误。
执行共 54 次：core 两配置 14 次；source 两配置 40 次，其中 16 次成功场景、
16 次预期 SIGABRT 拒绝、8 次错误 CLI。预期错误/abort 只证明拒绝路径，
不记为 UE 或 GPU 成功。core 的 unsupported 场景保留失败 owner，不称安全清理。

另直接运行以下三个既有方法：

```text
tests.test_carla_parent_admission_native.ParentAdmissionNativeTest.
  test_deterministic_parent_and_exact_deletion_outcomes
tests.test_carla_ue_compute_context.UeComputeContextTest.
  test_worker_fallback_capture_decline_preflight_and_scoped_authority
tests.test_carla_ue_compute_context.UeComputeContextTest.
  test_external_parents_and_consumed_scope_before_join_and_three_stages
Ran 3 tests in 4.275s
OK，0 skip
```

这组为 2 次成功 GCC 构建、23 次场景执行，核对原 G 父协议及 H 两参数 Call
的必要兼容范围。未重复整套 W/V/H/G 或作者早期 36 项运行。

所有 native command 保留既有最多两 affinity CPU、AS 1 GiB、core 0、
compile wall/CPU/file 45s/35s/64 MiB、run 10s/5s/4 MiB 及更紧继承值。
NDEBUG/always-on checks 保持；两配置包含 no-exceptions/no-RTTI。
未运行 sanitizer、未放宽限制。本次没有测试 setup/error 修正或被隐去的失败。

还直接运行：

```text
PYTHONDONTWRITEBYTECODE=1 python3 -B -S \
  scripts/carla/check_compute_resource_patch.py
COMPUTE_RESOURCE_PATCH_CHECK_PASS，12 sources / 860290 B
git diff --check f89e6b3^ f89e6b3
PASS
```

默认 git apply/check 在 G、未改 A/H 后应用 overlay；
disabled tokens、default 0、无条件 enabled #error 和 hook mutation 检查通过。
12 份 treated 输出 hash 与作者表一致，未向 ORIGINAL 应用补丁。

## 身份与范围

验证后 export 仍匹配：

| 输入 | Bytes | SHA256 |
| --- | ---: | --- |
| G | 21222 | `72f84e36f8dae729e40c7d2066d12fba1f4e9d22a953323bac43b8d1029e83b4` |
| H | 7051 | `86a99e40c201eb67a1a147250a63fc14b4969c14b1a8a6cdd0f12a1c9b4b0023` |
| checker | 36901 | `e79a55027ce7bd54ebf905499ea4a570932a8b0b7d31f18f3438297ee3c43569` |
| overlay | 12636 | `18395bd6e48a6366fea41c9b18b1858d27090df4792206856dce2ac6593b28e3` |

W、V、owner、A/H checker/artifact 均与 `58f20c3` 完整字节相同；
G artifact 与 `09cc2d3` 的已审 first-include 修正相同。
实际 shader class 选择为 Private/VulkanResources.h；没有将
Public/VulkanShaderResources.h 的 metadata 当作该类。

ORIGINAL 读取只涉及 12 patch inputs、3 proof inputs 和 11 Vulkan 声明，
26 个去重小文件共 2058227 B，含重复检查的原始读取共 6795326 B；
编译器只读临时声明快照。选定文本/声明读取保持在本次限额内，
没有 engine/artifact/package 扫描或 PCH/object/binary rehash。

仅新增此中文审查文档，未改 main/作者实现、T7、E5、catalog、ORIGINAL、
旧 receipt/build003 或已用 snapshot。无 Docker/socket/HEAD/extraction/.NET、
UE translation-unit compiler/preprocessor、驱动/GPU、安装、网络或系统配置变更。

完整 InitGPU/bootstrap/replacement、实际 callback/log/allocator 等待图、
extended scope 调度、未覆盖 producer/getter/graphics/raytracing、全目标 ABI/宏
及同最终 cohort 的真实 UE compile/link/runtime 仍未验收。
E5 已报告的 FTCHARToANSI 编译失败属于另一固定 cohort，不能认证本提交。
提案仍 default-off、UNAPPLIED/UNBUILT，bridge NOT_IMPLEMENTED，
profile/runtime/GPU/CARLA/product 接受为 false，TSAN NOT_RUN。
