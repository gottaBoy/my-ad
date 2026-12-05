# InitGPU 构造期生命周期独立审查

日期：2026-12-05。本机 reviewer 工作区 `carla-isolated-prepare`。
审查任务 `task_7a6c901e6274` / dispatch `ctx_d90c746caab9`。

## 发现与结论

### P2：早期回滚删除 Pipeline manager 时不满足已有 A/H 析构授权

位置为最终修正版本
`scripts/carla/check_initgpu_lifecycle_patch.py:154-172`，尤其第 172 行生成的
`delete PipelineStateCache; PipelineStateCache = nullptr;`。
对应已有约束位于 `scripts/carla/check_owner_adapter_patch.py:372-375`、
`scripts/carla/carla_owner_admission.h:471-477`。

触发条件：Pipeline manager 已成功构造，随后首个 Immediate context 的分配返回
nullptr。新增 helper 清除 active stage，scope 进入 `CarlaRollbackInitGPU`；
普通 parents/resources 都为零、Immediate 尚未 completed，因而允许删除 manager。
但 manager 的真实组合后析构函数首先执行：

```cpp
if (!Device->GetCarlaOwnerGate().owns_device_destruction()) { std::abort(); }
```

该 Gate 与 RHI 捕获的是同一既有 inner Gate。构造期尚未进行 owner retirement，
它仍是 Open，而 `owns_device_destruction()` 要求 Closing、当前退休线程、
retirement_ready、RHI device cleanup Complete 和 device destruction Running。
G 的 Construction 授权没有建立这些 inner A/H 条件。因此这里必然 abort，
不会完成后续 Bindless/descriptor/RenderPass/manager/queue/native Device 清理，
也不会到达 RolledBack。完整初始化入口本来就对初始化失败终止进程；
本发现针对新增 helper 所宣称支持的早期清理及其与既有析构协议的冲突，
不是声称该分支已被实际 UE/GPU 执行。

当前 fixture 的 `tests/carla_initgpu_lifecycle_fixture.cpp:278-283` 仅将
Pipeline manager 实现为无该守卫的 Leaf；同文件第 615-621 行却把 Immediate1
列为必须成功 RolledBack 的场景。标准 11 项通过不能证明这个组合条件。

独立复现脚本为 `/tmp/carla-initgpu-manager-review.py`。脚本从最终 Git 导出加载
真实 helper/header；按 no-follow reader 核对固定 VulkanPipeline.cpp 的
139283 B / `63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`，
仅在临时副本默认应用既有 A/H 与 resource patch 的该路径，提取真实完整析构体，
确认上述守卫在 DestroyCache 前。随后只给已有 typed fake manager 增加 Device
指针和 out-of-line 析构，并原样插入这个真实首部守卫；其他真实生命周期正文、
canonical G/W/owner 和测试控制均不变。这里没有声称编译了整个真实 manager 析构。

两种配置各一次有界 GCC 编译成功；每种配置的结果均为：

| 场景 | 退出与输出 |
| --- | --- |
| `normal` | 0，`SELECTED_INITGPU_CPU_PASS` |
| `null-Pipeline` | 0，`SELECTED_INITGPU_CPU_PASS` |
| `null-Immediate1` | -6 / SIGABRT，stdout/stderr 均空 |

共 2 次成功编译、6 个场景进程；其中 2 个 SIGABRT 是本次冲突复现，
不是既有测试期望的安全拒绝成功，也不是 UE/GPU 结果。
建议保留既有 manager 析构保护：若该阶段没有独立证明的 construction cleanup
授权，则在删除前明确进入 Failed/保留依赖；或者设计并审查窄 construction 清理协议。
回归需要纳入真实析构首部约束，不能通过弱化既有正常关闭守卫来消除失败。
该 P2 在 `2a82e584` 中仍未关闭。

### 包装阻塞已由精确修正关闭

原 `1190c022` 的默认 `git show --format= --check` 实际 exit 2：
patch 第 159 行 `new blank line at EOF`，不能批准该旧字节。
补充提交 `2a82e584dae75c52d2d00ad45b23361ff84447d8` 只改 patch/checker/
lifecycle test/report 四文件。独立核对默认：

```sh
git show --format= --check 2a82e584
git diff --check 1190c022^ 2a82e584
```

两者 exit 0，没有修改 whitespace policy 或使用排除规则。
`/tmp/carla-initgpu-packaging-review.py` 分别在两组固定六源临时副本执行默认
`git apply --check` 和 `git apply`，均 exit 0，并逐字节比较六份最终输出。
新 patch 精确等于旧 patch 加固定 trailing comment，六份源码全部相同。
新增完整 artifact identity 校验在应用前执行；separator/trailer、额外 target、
重复段、literal、delta 大小与 hash 漂移负例也已通过标准入口。

## 精确范围与身份

初始实现为 `1190c022db5c1387ac684b7fa16f3167a12cf5c9`，其父提交
`98a06e4fe5543164b53306c879982b84cad9753f` 是作者合入 main 的依赖基点。
最终审查版本为上述 `2a82e584`；相对依赖基点仍只有交付的九个路径。
没有把作者 ancestry 中的其他 main 改动作为新增 T8.4。

reviewer 起始 HEAD 为 `64c538ba18c969b6edb23d23e8bb651718e24697`，工作区干净。
没有 cherry-pick 实现，而是从精确 Git 对象导出所需文件至
`/tmp/carla-initgpu-review-ssKnWW`；没有读取可变作者实现文件来代替交付内容。
已读 root `145a9fb` 的 remaining implementation contract；收到后续主线
`ec06322e3c6152482c25dc0b82d66edfec03c0e4` 身份后，又核对下列 W/owner/H、
G/AH/resource checker/artifact 及 native helper 与最终交付无差异。

| 最终组件 | Bytes | SHA256 |
| --- | ---: | --- |
| canonical G | 26481 | `0f82d7589003c9fe8546a5ee4d27d1aec1ec96deee644abe09bf3b2b0b2c9717` |
| canonical W | 20420 | `81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8` |
| canonical owner | 19128 | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |
| canonical H | 7051 | `86a99e40c201eb67a1a147250a63fc14b4969c14b1a8a6cdd0f12a1c9b4b0023` |
| lifecycle artifact | 9147 | `af26c39ed7f402fcd6efe5742b31b4de896a2a73c5e6627d2026e5aa0a06fb96` |
| lifecycle checker | 27220 | `9deadafcecc836e5d8af7708574ae9748e8e927d895c27478e3fb9cb5982926d` |
| lifecycle Python test | 13099 | `e5ea0bcff0257cafb779e4ae82bf2faff4d416694bd0b755bdec693239a8eeb7` |

组合依赖仍为固定 G artifact 9388 B /
`2673940f291f5622f31dd0809b7fa315c5cd5721c5228cb71c52acf738c7c737`、
A/H artifact 10304 B /
`34717bac9dcc0849f057c7d925321410e67c67b08daa7e5e389e856757eb1e2e`、
resource artifact 12636 B /
`18395bd6e48a6366fea41c9b18b1858d27090df4792206856dce2ac6593b28e3`。
本次没有修改这些文件，也没有更改任何 frozen cohort/catalog/diagnostic registry。

独立默认 apply/check 和 checker 返回的六输出如下，且与旧 overlay 实测逐字节相等：

| Runtime 下路径 | Bytes | SHA256 |
| --- | ---: | --- |
| `VulkanRHI/Private/VulkanDevice.cpp` | 92813 | `aa91715482bf349b5355e4f699f0a353840a37102b7ece67a71ff6ae56999a22` |
| `VulkanRHI/Private/VulkanDevice.h` | 20184 | `3239d62b3b052e3902809e3250549d55f26a7a027bc3708c9dec70c86ccaab5c` |
| `VulkanRHI/Private/VulkanRHI.cpp` | 105709 | `e6086f68c30ebb6432c7a19db4dcb84e0936c1b99b76e7be3c89b5e2acccd2bc` |
| `VulkanRHI/Public/VulkanDynamicRHI.h` | 27070 | `8ebbbc70c4edbff90c4014a352ce7cc64cbb8034a7fe24fb13d9164b078757a7` |
| `RHI/Private/DynamicRHI.cpp` | 37692 | `3e27288dd95c544abe21373f161287ccebc1ea8b67f0249fbf03b178deee8207` |
| `RHI/Public/DynamicRHI.h` | 71025 | `c7f4ad473e6bd437847886caa2c63bfd80cf96671eac603bb485a64a12d24f65` |

## 其他语义审查

未发现第二项具体新问题。G 的新 capability 复用同一 State，采用成功才交出
unique_ptr 并增加 generation；move-only、creator thread、exact owner/Key、
单个 construction obligation 和 Constructing 状态共同约束访问。
publish 在同代转 Open；fail/abandon/close/retire 保留 adopted raw owner。
零 parents/resources 不会删除活 construction，也不会同线程等待其自身。
cleanup_ready/leader/cleanup_complete/destroy 均包含 construction 为零条件。
已有 resource lease 在 Failed 下仍能做最后清理，旧 publish 路径保持。

G 现在显式包含 W 再包含 owner；新路径在进入任何被保护对象访问前检查已有
`in_backend()`。两个 TU 中的实际 W worker 和同线程 fallback 均被测试拒绝，
backend abandon 仅记账保留，不授权访问或删除。
该证据不能外推到 UE shared-library/DSO TLS 合一。

源码提案在完整 RHI C++ 构造返回后、Init 前采用 Construction，显式经新虚入口、
private CarlaInit/CarlaInitInstance 传至 Device；没有把 stack capability 留在成员。
完整原 Init 尾部被保留，旧 enabled 无参数入口在工作前拒绝。
RenderPassManager 的 nullptr 初值、分配后的检查、stage completed 记录和
opaque active call 的保留条件可见；已提交 context 或 callback/tail 失败不被
伪称为可恢复 Device。P2 之外，未发现 stage 顺序/重复释放的具体反例。
完整初始化关闭仍沿 W join、cache 自持引用释放、resource drain、inner owner
retirement/idle、原 Device Destroy 链执行，未弱化 G parent 作用域。

默认关闭 token 等价由完整预期提案比较验证，新宏仍为 default 0，启用分支有
无条件 `#error`，并要求 resource/parent/service 和 nonshipping。
这不是已启用引擎功能。checker 的 token 比较也不是 C++ parser/预处理器证明。

## 独立执行与计数

以下命令在最终精确导出中执行，全部设置 `PYTHONDONTWRITEBYTECODE=1`，
使用 `python3 -B -S`，不替换 ORIGINAL reader：

```sh
python3 -B -S -m unittest -v \
  tests.test_carla_initgpu_construction tests.test_carla_initgpu_lifecycle
python3 -B -S scripts/carla/check_initgpu_lifecycle_patch.py
python3 -B -S /tmp/carla-initgpu-manager-review.py
python3 -B -S /tmp/carla-initgpu-packaging-review.py
```

最终直接入口为 11 methods PASS / 0 skip / 15.027s，exit 0。
checker exit 0，返回 `INITGPU_LIFECYCLE_PATCH_CHECK_PASS` 及上述精确身份。
11 方法展开为 148 个 native 场景进程：
94 个正常 exit 0、46 个预期 core-0 SIGABRT、8 个 CLI exit 2。
有 4 次成功 GCC 构建，另有 1 次验证 unconditional guard 的预期编译错误。
这些计数来自本次方法实际覆盖的固定循环，不与作者 14.851s/15.013s 结果累加。

针对改变的 canonical G，额外运行既有：

- `ParentAdmissionNativeTest.test_deterministic_parent_and_exact_deletion_outcomes`：
  1 方法通过，1 次成功编译，21 个场景进程；所在首次组合命令最终失败，见下。
- `ComputeResourceTest.test_external_last_ref_and_concurrent_close`、
  `test_release_between_flush_and_wait_cannot_lose_wake`、
  `test_capacity_generation_foreign_and_partial_construction`，以及
  `ComputeWorkerStartTest.test_real_start_join_once_tls_recursion_cancel_and_accepted_drain`：
  修正导出后 4 方法 PASS / 0 skip / 13.065s，4 次成功编译、8 个场景进程。

真实准备错误保留：首次兼容组合已通过 G 方法，但 resource setUpClass 的 GCC
因 reviewer 临时导出漏带 `carla_compute_worker_fixture.cpp` 失败；
命令实际为 Ran 1 test / errors=1 / 2.162s，exit 1。
从同一精确 Git 对象补齐该已有 fixture 及 W legacy bridge 依赖后才得到上述
4 项结果。没有修改作者文件，也没有把首次失败记成通过。

合计为 16 个不同 unittest 方法通过，来自三个不同命令而非单次 16 项组合；
另有一项已解释的 export setup error。连同独立冲突复现，共 11 次成功 GCC 调用、
1 次预期 guard 编译错误、1 次 export 缺依赖编译失败，183 个顶层 native 场景进程。
其中 46 个预期 SIGABRT、8 个 CLI 拒绝、2 个发现用 SIGABRT 分别列账；
GCC 内部子进程及 fixture 内 pthread 不另冒充方法/场景数量。

所有 native 命令复用未改动的 `native_command`：最多 2 affinity CPU、
AS 1 GiB、core 0；编译 45s wall / 35s CPU / 64 MiB 文件，
执行 10s wall / 5s CPU / 4 MiB 文件，继承更紧限额时保留更紧值。
配置为 C++17/O2/g/NDEBUG/Wall/Wextra/Werror/pthread；
第二配置加 no-exceptions/no-RTTI。未放宽资源上限。

## 保全与剩余界限

当前独立读取的 UE 正文只有固定六份 ORIGINAL，加已批准 ledger 内的
VulkanQueue.cpp 和 VulkanPipeline.cpp，共 8 个去重路径、442676 B；
固定 setUp/tearDown/checker/复现/byte comparison 的重复正文读取合计
2667988 B。使用已有逐组件 no-follow reader，核对固定 bytes/SHA，
各入口前后复核内容及 dev/inode/size/mtime/ctime；未发现漂移。
未读取额外 SDK/header closure，没有 broad tree/PCH/object/binary 或包扫描。
作者旧 42 项 ledger 的未恢复逐项记录仍保留为历史缺口，没有重新扫描填补。

fixture 编译了选定实际 Device/Queue/command-context/RHI 生命周期正文，
但 manager、driver、UE service 是显式 typed leaves，InitInstance 能力中段是 shim，
只执行 RHI_NEW_GPU_PROFILER=1。P2 正说明叶节点成功不能代替真实协议组合。
没有执行 Docker、socket、HEAD 请求、抽取、完整 preparation、.NET、UBT/UHT、
实际 UE 编译/预处理/链接、driver/GPU 或生成目标；未修改 ORIGINAL、作者、
主线、旧 prepared/used snapshot 或其 metadata。

Bootstrap compute producer 尚未定位；没有 H/factory 签名扩展，也没有全量
InitGPU rollback/replacement、callback/log/allocator/extended scheduling、
graphics/raytracing/static-device 图闭包。target-wide macros/PCH/ABI/DSO TLS、
同一最终 canonical cohort 的实际 UE compile/link/runtime 仍未验收。
本次不关闭整个 T8.4；`proposal=UNAPPLIED`、`ue_build=UNBUILT`、
`bootstrap_factory_supported=false`、bridge/profile/runtime/product flags 均保持原状态。
