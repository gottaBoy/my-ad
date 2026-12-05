# InitGPU 生命周期 P2 修正独立复审

日期：2026-12-05；本机 `carla-isolated-prepare`。
任务 `task_4059bcf7e60e` / dispatch `ctx_030e0b83caf0`。

## 结论

原独审 `90f6207b1e41559e6528191f96f9d0907b74768b` 中的 Pipeline manager
早期回滚析构授权 P2，在精确修正
`7ffe3f80cdd6072379271f05566b9962a0faa3a0` 上关闭。
本次五文件增量未发现新的具体正确性问题。
这只接受该路径的明确 Failed/保留行为，不表示初始化恢复、整个 T8.4 或引擎运行通过。
原报告和原始 SIGABRT 发现完整保留，没有修改历史结论。

## 原发现如何关闭

修正位置为最终 `scripts/carla/check_initgpu_lifecycle_patch.py:158-180`；
生成后的 `VulkanDevice.cpp:1404` 起对应同一回滚条件。
在任何 RollingBack/Deinit/delete 之前，现在同时检查：

```cpp
PipelineStateCache != nullptr || CarlaGpuHas(ECarlaGpuStep::Pipeline)
```

任一条件成立便将 `CarlaGpuState` 置 Failed 并返回 false；
早期清理中原先的 `delete PipelineStateCache` 已删除。
因此成功构造 Pipeline 后的首个 Immediate 分配失败不再尝试执行未获授权的析构，
也不清理 manager 所依赖的 Device、queues、memory/fence/staging 或其他 managers。
原有 active opaque call、resource count 和已完成 Immediate 的保留检查不变。
重复回滚在 Failed 状态继续返回 false，没有新事件、删除或重新授权。

`tests/carla_initgpu_lifecycle_fixture.cpp:569-572` 的析构现在先记录入口，
编译真实来源提取的守卫，再记录授权通过；predicate 来自未改动的 canonical owner，
不是恒真替身或 fixture 自造状态。
第 662-679 行的 `null-Immediate1` 路径明确检查：

- Failed，native Device 非空，未提交工作，ImmediateContext 为空。
- Pipeline/Bindless/descriptor/RenderPass、三个 queues、已初始化
  DeviceMemory/Memory/Fence/Staging 均保留。
- Pipeline 析构入口和授权计数均为零，inner Gate 仍 Open，真实 predicate 为 false。
- 两次额外 rollback 不改变事件或 live 集合，owner 没有删除。

第 684-685 行仍执行 Construction.fail、拒绝 publish 和新 enroll；
第 848-852 行在 capability 析构后还验证 construction count 为零，
但 manager/native Device/owner 仍保留。没有跳过原触发场景，
也没有将 retained ownership 写成 recovered engine。

实际运行的正常/alias 对照在第 599-606 行经过既有完整关闭协议，
验证 manager 析构入口与授权各一次；`null-Pipeline` 仍在
第 626-640 行的合法早期 rollback 集合中，验证 RolledBack、Device 清空、
所有叶节点释放和 Pipeline 析构零次。
没有合成 owner retirement/cleanup bits、弱化 A/H 守卫或修改 G/W/H/owner API。

## 来源、补丁和完整字节

本次以 `2a82e584dae75c52d2d00ad45b23361ff84447d8` 为比较基点；
其父为初始 `1190c022db5c1387ac684b7fa16f3167a12cf5c9`。
精确增量只有 checker、lifecycle patch、native lifecycle fixture、
lifecycle Python test 和作者报告五文件。
reviewer 起始 HEAD 为原独审 `90f6207`，工作区干净；
从 Git 对象导出所需 16 文件到 `/tmp/carla-initgpu-rereview-CntrJv`，
没有用可变作者 checkout 或作者 proof JSON 代替实际验证。

| 最终文件 | Bytes | SHA256 |
| --- | ---: | --- |
| lifecycle artifact | 9132 | `e8fe4b4f30afda70d387b015a28f9aaa4ddee93dff728d4ca9581616fc4ffe89` |
| lifecycle checker | 30513 | `29bf230369a6e1d481a75340739e34ec104311a88ee4f78963d872fa602d0370` |
| lifecycle C++ fixture | 42241 | `1567631d5b44c8d7719f4f70066464cce5de15faa093903b5baa7a87737a900b` |
| lifecycle Python test | 14436 | `6baeb8800bbee861359efdc87c7e511ddcf63d90bc232a9a8adb6c8cd42a164b` |
| treated Device.cpp | 92815 | `c2f6aa4882c5c662252b5cd697d38495bafddfdfb5700f24849fd3ab7b66c252` |

canonical G 仍为 26481 B /
`0f82d7589003c9fe8546a5ee4d27d1aec1ec96deee644abe09bf3b2b0b2c9717`；
W、owner、H 和 G/AH/resource checker/artifact、native helper 与前版逐字节不变。
W/owner/H、这些既有 checker/artifact 和 native helper 也与 root
`989f7e9eb484dc649ed916ce3254ac98d6db929b` 无差异。

新 checker 的 `read_pipeline_source` 使用既有逐组件 no-follow reader；
`pipeline_destruction_proof` 在临时固定路径默认应用已 pin 的 A/H 和 resource
完整 artifact，核对整份处理后 Pipeline，再提取完整真实析构。
`pipeline_destructor_guard` 要求唯一真实守卫是首个非注释 token，
且位于 DestroyCache 前，最后原样输出 guard + LF 供 fixture 编译。
本次直接 checker 实际确认：

| Pipeline proof | Bytes | SHA256 |
| --- | ---: | --- |
| ORIGINAL Pipeline.cpp | 139283 | `63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952` |
| A/H + resource treated Pipeline.cpp | 149189 | `a69fee5be4fbec7535cc213401d57732b00338ec9f8177931e46f3e80a42ef31` |
| 首部 guard + LF | 78 | `4a2fa2ae9032f88a1eac91953d4572764115b5e76b1579d47e3ab40816f5572e` |
| canonical owner | 19128 | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |

原始析构起点为固定 Pipeline.cpp 第 1190 行；该路径是既有批准 proof 输入，
没有成为新增 lifecycle overlay target。完整析构体仍被保留在 checker proof 输出中；
native 只编译其首部 guard，其余 manager 清理仍是 typed leaf。
删除、注释、换用较弱 predicate、false 条件或把守卫移至 cleanup 后的负例均实际拒绝。

默认 policy 独立检查：

```sh
git show --format= --check 7ffe3f80
git diff --check 1190c022^ 7ffe3f80
```

均 exit 0。没有 exclusion 或 whitespace config waiver。
`/tmp/carla-initgpu-p2-byte-rereview.py` 从精确 Git 对象取得旧 patch，
在两组固定六源临时副本默认执行 `git apply --check` 和 `git apply`；
旧/新两组均成功。该脚本对六份完整结果作 byte comparison，确认只有 Device.cpp
改变，并断言其完整差异精确等于上述 guard/delete/comment block 的替换。
其他五输出字节和原独审表中的 bytes/SHA 全部不变，没有隐藏 binary delta 修改。
最终源码 default-disabled token 等价、unconditional `#error` 和 profile default 0
由直接 checker 及 source negative 方法再次验证。

## 本次独立执行

在最终精确导出中运行以下标准测试入口，未替换 source reader：

```sh
env PYTHONDONTWRITEBYTECODE=1 python3 -B -S -m unittest -v \
  tests.test_carla_initgpu_lifecycle.InitGpuLifecycleTest.test_actual_complete_stage_sequence_alias_context_and_shutdown \
  tests.test_carla_initgpu_lifecycle.InitGpuLifecycleTest.test_actual_null_allocation_rollback_or_submitted_work_retention \
  tests.test_carla_initgpu_lifecycle.InitGpuLifecycleTest.test_real_pipeline_destructor_guard_rejects_weaker_or_late_authority \
  tests.test_carla_initgpu_lifecycle.InitGpuLifecycleTest.test_disabled_equivalence_guard_order_and_meaningful_source_negatives \
  tests.test_carla_initgpu_lifecycle.InitGpuLifecycleTest.test_artifact_rejects_extra_duplicate_literal_and_oversized_sections
```

实际为 **5 methods PASS / 0 skip / 9.802s，exit 0**。
其中两种构建均使用 NDEBUG，第二种同时使用 no-exceptions/no-RTTI；
正常与 alias 共 4 个 native 进程，15 个 null 点各两配置共 30 个 native 进程。
34 个进程全部 exit 0，输出固定 PASS；`null-Immediate1` 在两配置均包含于该 30 项，
其 exit 0 表示 harness 验证 Failed/完整保留成功。
实际有 2 次成功有界 GCC 构建，另有 1 次 guard 测试要求的预期编译错误；
没有 SIGABRT、setup failure 或 skip，没有实际 UE 编译。

另实际执行：

```sh
env PYTHONDONTWRITEBYTECODE=1 python3 -B -S scripts/carla/check_initgpu_lifecycle_patch.py
env PYTHONDONTWRITEBYTECODE=1 python3 -B -S /tmp/carla-initgpu-p2-byte-rereview.py
```

均 exit 0，分别返回 `INITGPU_LIFECYCLE_PATCH_CHECK_PASS`、
`ONLY_EXPECTED_ROLLBACK_BLOCK_CHANGED_DEFAULT_APPLY_CHECK_PASS`。
前者包含本报告的完整 canonical/artifact/treated/Pipeline proof 身份；
后者包含完整六输出 hash、`other_five_byte_identical=true` 和唯一 Device diff。
未重跑未改动的 construction/G/W/resource 广泛套件，没有将作者
12 方法/15.726s、原独审执行或作者旧版 SIGABRT 比较累计为本次结果。

全部 native 调用复用未改动的既有 helper：
最多 2 affinity CPU、AS 1 GiB、core 0；编译 45s wall / 35s CPU / 64 MiB 文件，
运行 10s wall / 5s CPU / 4 MiB 文件，保留更紧继承限制。
GCC 使用既有 C++17/O2/g/NDEBUG/Wall/Wextra/Werror/pthread 和局部既有 shim 警告抑制；
没有增加资源额度或调用实际引擎工具。

## 保全与未验收范围

本次 UE 正文仍仅固定六源、Queue.cpp、Pipeline.cpp，共 8 个去重路径、
442676 B；测试/直接 checker/独立 byte comparison 重复读取合计 2346055 B。
六源及 Pipeline 在入口前后核对内容和 dev/inode/size/mtime/ctime，
Queue 使用固定 hash 与稳定 FD 读取，未见漂移，没有新增源路径或扫描。
没有重新读取广泛目录补齐作者旧 42 项 ledger 的历史缺口。

只新增本复审文档；原报告、作者/root production、ORIGINAL、build003、
E5/receipt、catalog、used snapshot 和 diagnostic registry 均未修改。
没有 Docker/socket/network、抽取/完整准备、.NET、UE 编译/预处理/链接、
生成目标、driver/GPU/runtime、安装或系统配置操作。

完整初始化失败入口仍 fail/abort；保留资源不是自动重试、整对象回滚或成功退休。
没有新增 bootstrap compute producer 或 H/factory 签名；完整 T8.4、
opaque/callback/allocator/扩展调度、graphics/raytracing/static graph、
target-wide macros/PCH/ABI/DSO TLS、同一最终 cohort 的 UE compile/link/runtime
仍未验收。`proposal=UNAPPLIED`、`ue_build=UNBUILT`、
`bootstrap_factory_supported=false`、bridge/profile/runtime/product flags 保持原状态。
