# Compute entry 就绪边界与实际 producer 记录

日期：2026-12-05；本机 Track B，
`task_d023255f3428` / `ctx_713c3ea21e22`。
起始工作树干净，安全合入已审 main `27b0c41`，本地依赖基点为
`d7cfd1ccdbc36980cc37a74d8d2ec6c0823f9a08`。
本次是明确的 PARTIAL checkpoint：交付一个实际 getter 的最小就绪修正、
真实组合 factory/析构尾部的有界 native 回归，以及被固定来源支持的调用图。
没有完成所有 T8.2/T8.3/T8.4，也没有把新的运行开关打开。

## 本次修正

已有 resource 提案的 `FVulkanDynamicRHI::GetCarlaComputeDevice(Lease)` 只检查
`Lease.access()==this`，随后返回 Device。G 的 Construction 现在能显式借用资源
Lease，而 Lease 只保留对象寿命，不证明 Device 或 managers 已初始化。
因此，持有早期 Construction Lease 的内部调用可通过该 getter 取得部分 Device，
再经实际 `FVulkanDevice::GetCarlaComputePipelineCache(Lease)` 返回未就绪的 manager。
原来的普通已发布 Parent factory 已有外部 Lease，本次不重构它。

获协调者 `msg_09aa72b50aad` 批准，新 default-off entry overlay 只在现有 getter 中
补充下列顺序，不改 G/H/W/owner、签名、State、generation 或 queue：

```cpp
if (Lease.access() != this) { std::abort(); }
if (!Device || Device->CarlaGpuState != FVulkanDevice::ECarlaGpuState::Ready) {
    std::abort();
}
return Device;
```

实际源码由 [checker](../scripts/carla/check_compute_entry_patch.py) 生成：
Lease 身份先于任何 Device 成员读取；空 Device 短路，不读取其阶段；
只使用已审 lifecycle 的实际 Ready 阶段，不另加全局 bool 或权限 token。
RHI 是原有 Device friend，所以不需要新增共享接口。
Ready Device 上已有 Lease 在 G Closing/Failed 中仍可完成最后清理；
没有以 G 状态一概撤销最后清理权。

此函数仍返回 raw pointer，调用者必须保留传入的 Lease 至全部使用结束。
本次没有临时 enroll 后丢弃保护，也没有宣称任意外部调用者都遵守该约定。
新 getter 校验保护实际 compute factory、resource destructor 和 manager getter
所经过的选定路径；原 `FVulkanDynamicRHI::GetDevice()`、
`FVulkanDevice::GetPipelineStateCache()` 及其他 raw/direct/returned-ref 外部入口
没有被本次完整枚举或修复，保持开放。
Ready 的 Construction Lease 可以通过内部 getter；这不授予 public Parent
admission，也不新增 bootstrap factory 调用链。

新宏 `CARLA_COMPUTE_ENTRY_AUTHORITY` 默认 0；enabled 分支无条件 `#error`，
并要求已审 lifecycle/resource 输入。禁用分支 token 与原组合完全等价。
启用检查没有被静默删除，最终版本冻结与实际 UE 编译仍需另行处理。

## 实际调用图

以下是完整身份被固定的局部正向调用证据，不是全程序无 producer 声明。

1. `VulkanRHI.cpp:561-599` 的 Init 调用 InitInstance，之后保留 stereo、texture pool
   与 memory/log 尾部；`:911-924` 先调用 Device InitGPU；
   `:1146-1147` 再执行 InitPreRHIResources，最后设置 GIsRHIInitialized。
   `:595-601` 的 PostInit 另调用 Device InitializeRayTracing；其完整下游不在本次闭包。
2. `RenderResource.cpp:123-142` 的 InitPreRHIResources 先初始化 immediate contexts，
   再遍历 Pre/Default registry，对每个 Resource 虚调用 InitRHI。
   `:170-195` 的 InitResource 在 GIsRHIInitialized 为 false 时把对象注册进该列表。
3. `RenderResource.h:122` 的基础 InitRHI 是空体。`Shader.h:335-506` 的
   FShaderMapResource 和 `:608-623` 的 InlineCode 不重写 InitRHI；
   `ShaderCodeLibrary.cpp:286-316` 的 SharedCode 同样不重写。
   因而这三个确切候选在该虚回调中继承空体。这个结论依赖实际基类/派生类定义，
   不只是一次没有搜索命中；其他 registry subclass 仍未知。
4. 实际另一路 producer 存在于 `ShaderResource.cpp:544-555`：
   BeginCreateAllShaders 把原始 Resource 指针捕获到 ENQUEUE_RENDER_COMMAND，
   循环调用 GetShader。`Shader.h:397-409` 的 GetShader 先原子读取已有指针，
   为空才调用 CreateShaderOrCrash；`ShaderResource.cpp:557-634` 在锁外调用虚拟
   CreateRHIShaderOrCrash，再在锁内处理竞争、发布一个指针并释放重复创建结果。
5. InlineCode 的具体实现为 `ShaderResource.cpp:641-716`，其中
   `:680` 的 SF_Compute 分支实际调用
   `RHICreateComputeShader(ShaderCodeView, ShaderHash)`。
   该函数 `:711-715` 设置 hash、AddRef 后返回；不是无寿命的裸返回声明。
6. SharedCode 的具体虚调用在 `ShaderCodeLibrary.cpp:1370-1388`：
   它把 ShaderMapIndex/ShaderIndex 映射到 library index，调用
   LibraryInstance::GetOrCreateShader，再 AddRef 返回。
   `:1160-1208` 的 library cache 在锁外调用 `Library->CreateShader`，
   在锁内保存 TRefCountPtr 并处理重复创建。
   该 library 的实际子类/具体 Vulkan factory 尚未闭合。
7. `ShaderCodeLibrary.cpp:1244-1258` 的 PreloadPackageShaderMap 创建/注册 SharedCode，
   调用 BeginInitResource 并 AddRef；预加载代码与创建 RHI shader 不是同一动作。
   `:1429-1485` 的 ReleaseRHI 按 shader/library 释放，再清空 LibraryInstance；
   library 析构 `:1005-1021` 会 BeginReleaseResource、FlushRenderingCommands、Teardown。
   这些真实引用、锁与排队边界必须在后续授权协议中保留。

尚未找到目标本地 CARLA/UE 启动范围内调用 BeginCreateAllShaders 的确切 eager caller，
也未证明上面 producer 在 pre-publication 的 Init/InitPreRHIResources/PostInit
阶段实际可达。原始 Resource 指针跨排队的 caller-held lifetime 仍未闭合。
因此没有为它创建虚假的 Executing Parent、TLS bootstrap context、stored stack
Construction 或 backend mint 权限，也没有把未知插件视为已覆盖。
下一步应先固定真实 eager caller 和 library 具体子类/目标功能列表；
只有得到明确的最小阶段及调用者寿命后，才提出单独的 Construction 显式传播接口。

候选路径的不存在事实也保留：RenderCore/Private/ShaderMapResource.cpp、
Public/ShaderMapResource.h、Public/ShaderMap.h 均在获批后的 no-follow stat 返回 ENOENT，
没有读取文本或自动替换/目录扫描。
Shader.cpp 是实际读取的候选，但 producer 实现在后来获批的 ShaderResource.cpp；
RHIResources.h 的一次精确 FRHIShaderLibrary 声明提取返回 ValueError，未自动续找。

## 输入与输出

组合顺序固定为 G -> A/H -> resource -> lifecycle -> 新 entry overlay。
所有补丁完整 bytes/SHA 被 pin，默认 git apply/check 仅作用于临时选中副本。
entry overlay 只有 `VulkanRHI/Private/VulkanRHI.cpp` 一个目标，不修改其他已审提案。
binary delta 保留分隔行和固定 trailing comment，默认 whitespace policy 无豁免。

| 输入（scripts/carla/patches/） | Bytes | SHA256 |
| --- | ---: | --- |
| `ue-rhi-parent-admission-default-off.patch` | 9388 | `2673940f291f5622f31dd0809b7fa315c5cd5721c5228cb71c52acf738c7c737` |
| `ue-vulkan-owner-admission-default-off.patch` | 10304 | `34717bac9dcc0849f057c7d925321410e67c67b08daa7e5e389e856757eb1e2e` |
| `ue-compute-resource-lifetime-default-off.patch` | 12636 | `18395bd6e48a6366fea41c9b18b1858d27090df4792206856dce2ac6593b28e3` |
| `ue-initgpu-lifecycle-default-off.patch` | 9132 | `e8fe4b4f30afda70d387b015a28f9aaa4ddee93dff728d4ca9581616fc4ffe89` |
| 新 `ue-compute-entry-authorization-default-off.patch` | 835 | `a7b66ab09c1914eb8fea640395a5a6dec3445371dc658e8964dadfb5ce5b8c95` |

唯一新 treatment 输出 VulkanRHI.cpp 为 106294 B /
`258571f2a2c2bd1534dab7dece83681798cd55a92357b1cd775e4748f32c5a41`；
其 ORIGINAL 88265 B /
`4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd`。
checker 对其余输入逐项核对完整预期 token，未作其他生产变更。
ORIGINAL UE HEAD 为 `5502950e1644fc3863fbd7274150d36c7ff3523c`；
dirty Pipeline 保持 139283 B /
`63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`。

沿用的 canonical G/W/owner/H 分别固定为：

| canonical | Bytes | SHA256 |
| --- | ---: | --- |
| G | 26481 | `0f82d7589003c9fe8546a5ee4d27d1aec1ec96deee644abe09bf3b2b0b2c9717` |
| W | 20420 | `81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8` |
| owner | 19128 | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |
| H | 7051 | `86a99e40c201eb67a1a147250a63fc14b4969c14b1a8a6cdd0f12a1c9b4b0023` |

C 的 shared-backend-marker 新 W/provider 交付是另一个 cohort，本次没有读取、
混用或删除旧 pin。root 独审后须统一新 W/CPP/宏和本 checker/lifecycle 依赖；
本次单可执行文件的真实 worker/fallback 测试不证明跨 DSO marker 合一。

| 本次新文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/check_compute_entry_patch.py` | 10966 | `0aee81461f7c7bedcf926a2edd76a9f6650c76d05b8b6d0a9c7cf07ba1bebea6` |
| `tests/carla_compute_entry_fixture.cpp` | 15933 | `877ac217b9998f2518834b79f7fe7d2b286f087e58c21368a89717bf204f2452` |
| `tests/test_carla_compute_entry.py` | 10218 | `ab58aefb79deafc20715e92ae1e2ad26effb48d1af07bfc13e3fa42e0ff51e07` |
| `docs/carla-compute-entry-read-ledger-20261205.json` | 18973 | `80fbb4455d0243ea3dbf75bec0a6a193bfe303bbca523b345ae3617610889f94` |

## 实际验证

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/carla/check_compute_entry_patch.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v tests.test_carla_compute_entry
```

checker 实际返回 `COMPUTE_ENTRY_PATCH_CHECK_PASS`，exit 0。
最终 unittest 为 **6 methods PASS / 0 skip / 8.958s，exit 0**。
共 4 次成功的有界 host GCC 构建：新/旧 getter 各 normal 和 no-exceptions/no-RTTI，
全部使用 NDEBUG；另有 1 次预期失败编译验证 unconditional enabled guard。
30 个 native 场景进程中，6 个普通成功 exit 0、18 个经过拒绝 sink 的观察 exit 90、
6 个旧 getter 无拒绝对照 exit 92。没有跳过 early/partial/null 场景。

native 编译实际组合后的 protected getter、manager getter、compute shader entry、
完整 CreateShader 模板、真实 lease binding 方法、FVulkanShader 析构、
module 完整类声明/析构，以及实际 cache/module extraction、释放尾部。
shader code 反序列化、UE map/locks/refcount、shader 构造及 Device 是显式 typed shims；
不是完整 FRHIResource/UE 类、真实 Vulkan 声明、driver 或 InitGPU 执行。
测试置 Ready 只是在核对该实际阶段判定，不代替前一 lifecycle 实际阶段验证。

普通调用通过实际 Executing Parent mint Lease；返回 shader/module 后先结束 Parent，
仍保留资源 Lease。G Closing 下 cache 释放、外部最后引用、module native enqueue
都在合法 owner 内完成，资源计数归零后才允许删除 owner。
Failed 场景同样验证 Ready Device 最后清理，但故意保留失败 owner 与 Device，
不把这种保留记成 recoverable shutdown 或完整初始化成功。
native Device 归 typed owner 所有，失败时一起保留，不留下 stack Device 悬空指针。

early/partial Lease 在读 factory/manager 前拒绝；null Device 不读阶段；
foreign owner、真实上一代签发后退休/删除并替换的 stale-key 拒绝 Parent、
错误线程借用 Construction、
abandoned Construction 均在 Device 读取前拒绝。
这里 wrong-thread 是 Construction mint 的约束，不声称普通 ResourceLease
最后清理必须绑定同一线程。
真实 W Service worker 和 caller fallback 进入 actual factory 时在 Device 读取前拒绝。
SIGABRT handler 只在 fixture 记录 counters 并用 exit 90 结束进程；
生产 `std::abort()`、owner/destructor/retirement guard 没有改变。

旧组合 getter 的对照使用同一 fixture、same canonical 和同一已审 treatment，
只省略新 overlay：early/partial 可返回 manager，null getter 可返回 nullptr，
均走到标记“未拒绝”的 exit 92；normal 仍通过。
新 source negatives 拒绝删除 null/Ready/Lease 检查或把身份检查移至返回前。
producer negatives 拒绝候选新增 InitRHI override 或改变实际 compute dispatch edge。

开发失败保留：首次 fixture 提取器错误地用顶层函数 brace 规则提取类内方法，
导致包含后续声明而编译失败；改为保留类内 method 的确切括号边界。
同时修正新 typed shim 的 move-only optional emplace、Gate generation、
write 返回值、容器方法及 GetShaderKey 声明；第二次 setup 仍缺 GetShaderKey，
补齐后才获得成功。生产 overlay/共享 helper 没有为这些编译错误改动。
首次暂存检查发现生成 ledger 多出 EOF 空行，已移除；默认 whitespace policy
最终通过，没有 exclusions 或 config waiver。

限额完全沿用 native_command：最多 2 affinity CPU、AS 1 GiB、core 0；
compile 45s wall / 35s CPU / 64 MiB 文件，run 10s / 5s / 4 MiB，
更紧继承限制继续生效。没有额外资源压力测试或预算扩大。

## 读取与边界

本次独立 [读取 ledger](carla-compute-entry-read-ledger-20261205.json) 固定每条
bytes/SHA、dev/inode/size/mtime/ctime 及实际语义行范围，另列 no-follow stat 的 ENOENT。
包含 18 份去重引擎文本 1279322 B、17 份仓库依赖 309726 B，
合计 35 份既有文本 1589048 B；新增交付六文件也计入时为 41 份，
仍低于 42 文件 / 4 MiB。整文件 hash/composition 不等于逐行语义审查；
空 ranges 的条目只属于固定输入/提取，不伪称完整语义审计。
这是 Track B 的新记录，没有补写旧 InitGPU 历史 ledger。

checker/native 固定入口前后复核实际 17 个 source inputs 和 canonical；
额外候选 Shader.cpp 在读取时前后核对。最终 ledger 对每个固定来源再核对保全。
没有修改 ORIGINAL/旧 build003/E5 输入或 receipt、catalog、root main、Makefile/TODO、
已有 G/H/W/owner/helper/patch/test。无目录/插件/PCH/object/binary 扫描，
无 Docker/.NET/UE 编译/预处理/链接/生成目标/driver/GPU/runtime/安装或网络。

T8.2/3/4 仍开放：真实 eager caller、目标 registry/plugin 图、library subclass、
raw legacy getters/任意返回引用、排队尾部寿命、必要的 construction factory
传播仍需具体来源和单独实现；完整初始化、替换、最终同版 macros/PCH/ABI/DSO/
package/UE compile-link 也尚未验收。
`proposal=UNAPPLIED`、`ue_build=UNBUILT`、`bootstrap_supported=false`，
profile/engine/GPU/CARLA runtime flags 均 false，实际运行继续 PAUSED。
