# Device Context 成员、初始化与返回寿命

日期：2026-12-05，本机 Track B，任务 `task_ded0a0d58627` /
dispatch `ctx_ee00be0ddcfb`。工作区
`/home/my/orca/workspaces/my-ad/carla-ue-compile-plan` 的基点保持
`64bcf68fdc828b7c258ca094d63d22b7494f5c42`，没有合入新 main。
时钟观察 `2026-12-06T02:28:53+08:00` 对应太平洋时间
`2026-12-05T10:28:53-08:00`。

本轮闭合了 Device::GetImmediateContext 的真实字段读取，以及 immediate、
独立/别名 compute、worker contexts 的分配和正常删除顺序。
getter 返回 Device 所拥有对象的引用，不增加独立拥有引用。
Device 仍然存活也不足以证明该引用有效：Destroy 先删除 immediate context，
后面还要删除其他 managers 和 native device。
因此返回后的整个使用尾部必须受原有生命周期协议保护；本轮不新增 API。

本次只新增本报告。冻结 `505c929` 六文件及 ledger、
[aea079d 调用图](carla-compute-bootstrap-callgraph-20261205.md)、
[5e1e9fc context 报告](carla-immediate-contexts-callgraph-20261205.md)、
[f28e98b inline 报告](carla-command-list-inline-callgraph-20261205.md)、
[64bcf68 Bypass 报告](carla-bypass-context-getters-callgraph-20261205.md)
均保持原字节。G/H/W/owner/Construction/Parent、生产 overlay 和 root main 未改。

## 来源与身份

ORIGINAL 根为
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`。
下表路径相对 `Engine/Source/Runtime/`，
metadata 顺序为 `[dev,ino,size,mtime_ns,ctime_ns]`，均按整数保留。

| 获准正文 | Bytes / SHA256 | Metadata |
| --- | --- | --- |
| `VulkanRHI/Private/VulkanDevice.h` | 17895 / `5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1` | `[66306,8393753,17895,1789280036209637749,1789280036209637749]` |
| `VulkanRHI/Private/VulkanDevice.cpp` | 64358 / `1e5fd5522e7ba12eeeac6ad5ea7a13bbe25859756701927a0102e2e0a2eaf3b7` | `[66306,8393752,64358,1789280036209637749,1789280036209637749]` |
| `VulkanRHI/Private/VulkanContext.h` | 15355 / `4885b50ff1226fa96965266dc05d2105b10d08339af65fc797cbb23fe796ca26` | `[66306,8393748,15355,1789280036209637749,1789280036209637749]` |

三者均先逐组件 no-follow/stat，以 O_NOFOLLOW 打开；
Device 两源匹配冻结 pin，Context 头为 regular 且小于 128 KiB。
各完整首读一次、最后核验一次，内容和读取前后 metadata 全部一致。
没有重读其他 ORIGINAL，没有替换 dirty 来源。

Context 头首读与固定 UE
`5502950e1644fc3863fbd7274150d36c7ff3523c` 同路径 Git blob 逐字节相等：

```text
Git blob object: 319c3369ed59794963763ff2a5f30dd347dae3a2
Git blob body: 15355 B
SHA256: 4885b50ff1226fa96965266dc05d2105b10d08339af65fc797cbb23fe796ca26
```

实际 Git 命令均 exit 0：

```sh
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine cat-file -s 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/VulkanRHI/Private/VulkanContext.h
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine cat-file blob 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/VulkanRHI/Private/VulkanContext.h
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine rev-parse 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/VulkanRHI/Private/VulkanContext.h
```

Git 正文只读一次，最多接收 131073 B 检测超限，实际为 15355 B，独立计账。
Device 两源按固定 pin 接收，没有另读其 Git blob，也没有将这一次相等推广为全树 pristine。

另一个唯一 stat 路径为 `RHI/Public/RHIContext.h`：
regular，34123 B，
`[66306,8390294,34123,1789280036093931053,1789280036093931053]`。
它的正文没有打开，SHA 没有计算；尺寸可容纳不等于获得读取权限。

## Getter 与成员关系

Device.h `452-455` 的完整 getter：

```cpp
FVulkanCommandListContextImmediate& GetImmediateContext()
{
    return *ImmediateContext;
}
```

它没有 null/阶段/线程/Parent/Construction 检查，也没有 AddRef 或拥有权转移。
这只说明本函数体的行为，外围生命周期保护仍要单独证明。
上轮已定位的 RHIGetDefaultContext 返回它的地址，因此这里返回的是同一对象。

| 字段或关系 | 实际来源与含义 |
| --- | --- |
| Device::ImmediateContext | Device.h `622`，具体 immediate 类型指针；Device.cpp `1232` 在 GfxQueue 上 new；正常 Destroy `1347-1348` delete 后置空 |
| Device::ComputeContext | Device.h `623`，base context 指针；`1234-1241` 在队列 family 不同且 async cvar 非零时单独 new，否则别名 ImmediateContext |
| Device::CommandContexts | Device.h `624`，worker 指针数组；`1244-1251` 按 RHI thread cvar/worker 数量创建，均引用主 ImmediateContext |
| Context 内的 RHI/Immediate/Device/Queue | Context.h `212-215`，均为指针；`197-200` 的 GetDevice 直接返回 Device |
| Context 的内部拥有对象 | Context.h `222,226,233-234` 为 allocator、command manager、pending states；构造/析构正文沿用上轮固定 VulkanRHI.cpp 证据 |

worker context 的构造实参为 GfxQueue 和主 ImmediateContext。
它借用主 context，Device 的删除顺序先 worker 后主 context，与这条依赖相配。
compute 别名也有配套条件：只在不同于 ImmediateContext 时单独删除，
之后清 ComputeContext，再删除主对象，避免把别名当第二个拥有者。
这里证明的是这组分配/删除源级配对，没有证明未知 caller 不会提前使用或重复删除。

Context.h `23` 继承 IRHICommandContext，`34-37` 的 IsImmediate 判断
`Immediate == nullptr`。这与 command-list 的 IsImmediate 读取 persistent bit
是两个不同方法。独立 compute context 也通过具体 Immediate 类型构造，
不能把这个指针判断、Compute 字段或 AsyncCompute 名称当作物理线程或 factory 证明。

## 初始化完成点

Device.cpp `211-225` 把 native Device 设为 VK_NULL_HANDLE，
ImmediateContext、ComputeContext 等指针设为空。
CreateDevice `391-423` 在 vkCreateDevice/check 后分别 new Gfx/Compute/Transfer
三个 C++ Queue 对象；没有专用 family 时使用 fallback family index，
不等于三个 Queue 指针互相别名。

以下为实际 InitGPU 成功路径的顺序；宏/条件分支仍保留，不把每项当成无条件执行：

| 原始 Device.cpp 锚点 | 实际完成点 |
| --- | --- |
| `1174-1186` | CreateDevice、platform/formats、DeviceMemory、Memory、Fence、Staging Init |
| `1188-1209` | 可选 crash buffer/allocation |
| `1212-1223` | RenderPass、可选 DescriptorSetCache、DescriptorPools Init、Bindless Init |
| `1225` | PipelineStateCache 构造返回；此时还没有 InitAndLoad |
| `1232` | 主 immediate context 的完整 new 表达式返回后赋值 |
| `1234-1241` | 独立 compute context 构造完成，或建立主 context 别名 |
| `1244-1252` | 可选 worker contexts 创建并加入数组 |
| `1254-1263` | 可选 validation cache、Chunked Init、Pipeline InitAndLoad |
| `1265-1277` | default sampler、default texture |
| `1279-1285` | 可选 raytracing compaction，最后 PostInitGPU |

对这个 getter 而言，第一个建立非空主字段的源级点是 `1232` 的完整构造返回；
Device 必须仍存活，且该 context 尚未进入删除。
这没有授权在这个早期点使用任意 context 命令或 compute factory：
pipeline load、defaults、PostInitGPU 等还在后面，setter 的具体依赖也未闭合。
上轮固定 context 构造还会提交 command buffer，不能把早期字段可见当成可恢复部分构造。

[已审 lifecycle checker](../scripts/carla/check_initgpu_lifecycle_patch.py)
在本分支为 30513 B，SHA256
`29bf230369a6e1d481a75340739e34ec104311a88ee4f78963d872fa602d0370`。
本次只静态读取/解析，没有运行 checker 或生成 treatment。
该代码 `148-157` 的完成判断验证同一 Construction/Owner/Device/Key，
并要求 Ready、无 active step、required completed bits、native Device 和包括
ImmediateContext/ComputeContext/defaults 在内的非空依赖。
`246,283` 的生成逻辑在真实 PostInitGPU 调用返回、阶段完成后才赋 Ready，
不是 manifest 的一个 ready 字段。

REQUIRED 含 Immediate 和 Post；Compute 独立构造是可选路径，
不能要求别名路径必须拥有独立 compute 对象。完成判断仍要求 ComputeContext 非空。
原始 InitGPU `1101-1286` 本身没有提案的 Ready stamp；
本报告分开陈述 ORIGINAL 与默认关闭 treatment，没有把后者当成已运行行为。

## 正常关闭与部分初始化

PrepareForDestroy `1288-1291` 调用 WaitUntilIdle。
后者 `1405-1411` 先 vkDeviceWaitIdle，再通过主 context 刷新 command-manager fence。
它还保留了遍历其他 contexts 的 TODO；不能据该注释或一次 native wait
宣称所有 CPU 排队、worker、resource 引用和 callback 都已安全结束。

Destroy 的实际顺序：

```text
可选 validation cache 清理
  -> ImmediateContext->ReleasePendingState()
  -> 独立 ComputeContext->ReleasePendingState()
  -> 可选 TransientHeapCache 删除
  -> FlushRHIThreadFlushResources
  -> descriptor cache/pools、default texture 清理
  -> 逆序删除 CommandContexts / 清数组
  -> 删除独立 ComputeContext / 清指针
  -> 删除 ImmediateContext / 清指针
  -> renderpass/query/pipeline managers、staging 等清理
  -> deferred/bindless/memory、queue、fence/device-memory 等清理
  -> vkDestroyDevice / native handle 置空
```

精确锚点为 `1307-1321,1323-1348,1350-1402`。
`1308` 的 pending-state 释放在最终资源 flush 之前，
原因是它可能持有 RHI resource 引用。
主 context 在 `1347-1348` 删除/清空，此后 Device 对象仍要运行很多析构尾部；
因此仅保留 Device 对象或看到它非空，不能覆盖借出 context 的返回寿命。
外层 RHI 的 GIsRHIInitialized=false 与 Device 尚存活的清理阶段，
继续沿用上轮已定位的 Shutdown 顺序，不能拒绝所有合法最后清理，也不能允许新 admission。

原始 Destroy 在 `1308` 无条件解引用 ImmediateContext，
并非适用于任意 partial-init 或任意重复调用的通用清理器。
原始 Device 析构 `254-261` 用 native handle 非空判断是否再调 Destroy；
正常完整 Destroy 将 handle 清空，避免该正常析构尾部再调用一次。
这不证明直接重复 Destroy 或构造未完成时也安全。
既有 lifecycle 的 fail-retain/合法 rollback frontier、
Pipeline 析构保护、W join 和资源 drain/退休顺序均保持，本轮不重做或放宽它们。

## 线程、记录与返回尾部

同步 bypass/default getter 的前提沿用前报告：
合法稳定模式、有效 RHI、确需切换 pipeline 且 context slot 为空；
所选 InitInstance 源级 contract 为 game thread。
GetImmediateContext 自身没有新线程检查，也不增加 authority。
context 内 Immediate 指针的 IsImmediate 判断不能替代这些前提。

本轮固定旧 RHICommandList.cpp 缓存 `667-687` 进一步给出录制后的条件线程选择：

| EnqueueTranslateTask 条件 | 请求的逻辑目标 |
| --- | --- |
| executor AllowParallel 为 false | GetRenderThread_Local，RHIThreadPipe |
| AllowParallel 为 true、translate job bParallel 为 false | RHIThread，RHIThreadPipe |
| AllowParallel 和 job bParallel 都为 true | AnyHiPriThreadHiPriTask，TranslatePipe |

对于保持 immediate persistent bit 的命令列表，前报告已定位 AllowParallelTranslate=false。
这张表仍没有实际求值 AllowParallel、运行时 task/thread mode、宏或 prerequisite，
也不是物理线程观测。录制发生于 publication 前，不等于实际 replay/getter 也在那里。

Translate `877-936` 可补入已有 context，执行命令后保存 context，再 delete CmdList。
此前 lambda 会调用 RHISetGPUMask、SetExecutingCommandList；
本次 Context 头没有找到它们的声明/定义，不能推断其内部是否保存命令列表指针、
何时清除、怎样消费，或由此宣布 UAF/安全。
有效返回尾部还需要同一 owner/generation 的既有保护覆盖 context 使用并阻止销毁；
fresh enroll 后返回一个失去保护的 raw 指针不能完成这个任务。
本轮没有扩 Construction、把它伪装为普通 Parent，或给 callback/backend mint 权限。

## 精确后续边界

本轮三个来源均未定位 RHIGetCommandContext。
它仍是其他 parallel 路径的具体实现 frontier；没有猜测文件、扫描目录或自动追 include。
所选合法 immediate 分支仍只分析 default getter。
Context 中的 PendingComputeState、compute 方法声明和字段名，
不能单独证明 InitGPU 中创建 compute shader/pipeline；
platform/texture/registry/plugin 的所有潜在下游也未枚举，整个 T8 继续 OPEN。

下一个已经 stat 的精确来源是：

```text
/home/my/workspace/autodrive/my-ad/third_party/unreal-engine/Engine/Source/Runtime/RHI/Public/RHIContext.h
regular, 34123 B
[66306,8390294,34123,1789280036093931053,1789280036093931053]
正文未打开；SHA 未读取
```

需要核对 IRHIComputeContext/IRHICommandContext 中
RHISetGPUMask、SetExecutingCommandList 及相关保存/清理 contract 的实际声明和正文。
这是下一来源需求，不是已找到定义的声明；未获授权前不因它小于当前余额而打开。
若这些定义继续指向其他正文，也必须先固定下一路径和预算。
当前证据不足以证明整个 context 操作链的最小可用阶段和返回寿命，
不据此提出生产 API 或 bootstrap factory 支持变更。

## 缓存与累计账

本轮新缓存目录为 `/tmp/carla-device-context-20261205-2s44qr57`，
包含 VulkanDevice.h、VulkanDevice.cpp、VulkanContext.h 三个固定副本。
缓存完整内容 hash 与首读一致。
只另外完整读取并核对两个固定旧缓存：

```text
/tmp/carla-bootstrap-source-cache-20261205/RHICommandList.cpp
79966 B / 8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99
/tmp/carla-bypass-context-20261205-ur8xj5d8/RHICommandList.inl
6905 B / 4ecbdaf1308b5f4b1e4e53a74a688def7876de6ac158790ed001f44359e0a26f
```

旧 Vulkan RHI/context 构造和已审调用者证据从前序报告/生成 JSON 使用，
没有再次打开其 ORIGINAL 或源缓存。
补充字段和 queue 片段由最后核验已读取的缓冲生成，没有第三次读取三源。

| 口径 | 本轮数值与累计 |
| --- | --- |
| 旧显式 ORIGINAL | 4716134 B，保留 |
| Device 头/CPP 两读 | 35790 + 128716 = 164506 B |
| Context 头两读 | 30710 B |
| 新 ORIGINAL / 最终累计 | 195216 B / **4911350 B** |
| ORIGINAL 5 MiB 上限 | 5242880 B，余 **331530 B**，不授予其他正文权限 |
| 独立 Git blob 正文 | 15355 B，一次 |
| 本 dispatch ORIGINAL + Git | **210571 B** |
| 旧可靠源缓存 | 79966+6905 = **86871 B**，小于 256 KiB |
| 本轮新源缓存 | 97608 B |
| 所有源缓存合计 | **184479 B** |
| 上述全部 engine 正文 | **395050 B**，小于 1 MiB |
| unique 文本 | 旧 57 + 新 Context 头 + 本报告 = **59**；Device 两源不重复增加，stat-only 文件不增加 |

本报告以外的 unique 内容为 2743339+15355 = 2758694 B；
加本报告仍由最终文档验收核对小于 unique 4 MiB。
仓库 checker 资料为上述 30513 B；
本轮 rg、三次 sed、hash 与静态 AST 各一次，按每次完整处理估计上界为
6×30513=183078 B，和 engine 正文合计上界 578128 B。
这不增加 ORIGINAL/engine-cache 计数，也不声称恢复了所有工具内部或磁盘物理 I/O。
旧历史重复 I/O UNKNOWN、历史 ENOENT 和 dirty Pipeline 旧观察全部保留，不重置账。

主要语义范围：Device.h `247-304,436-484,599-642`；
Device.cpp `211-261,381-439,1101-1411,1433-1492`；
Context.h `1-337` 中的所列声明/字段；
旧 CPP `237-398,667-706,877-936,1205-1296` 与 inl `16-34`。
完整 hash 不等于逐行语义审查。

## 实际检查

| 实际命令/生成输出 | Exit / 结果 |
| --- | --- |
| `python3 -B -c` 四路径 no-follow/stat；`/tmp/carla-device-context-stat-20261205.json` | 0，四路径 regular；未开正文 |
| 三源首读与 Context Git 比较；`/tmp/carla-device-context-first-20261205.json` | 0，三源 FIRST_BODY_READ_PASS |
| 固定缓存身份/语义片段；`/tmp/carla-device-context-cache-analysis-20261205.json` | 0，DEVICE_CONTEXT_CACHE_IDENTITIES_AND_SECTIONS_PASS |
| 三源最后完整核验；`/tmp/carla-device-context-final-20261205.json` | 0，DEVICE_CONTEXT_FINAL_ORIGINAL_PRESERVED |
| 生成 JSON 与仓库 checker 静态文本/AST literal 检查；`/tmp/carla-device-context-assertions-20261205.json` | 0，DEVICE_CONTEXT_PARTIAL_TEXT_ASSERTIONS_PASS，25 项 |

完整内联命令在本 dispatch tool-call 保留，没有新增脚本。
本轮这些检查没有失败；一次按未截断范围选择生成 JSON 得到空输出，exit 0，
随后按实际 `225-337` 范围读取生成片段，没有重新开源或把空输出当不存在证明。
25 项检查没有 C++/宏求值、UE 编译、线程实测或运行成功含义。

收尾只进行默认 git diff/staged/show whitespace 检查、
冻结六文件和四份旧报告的字节比较、本地链接/身份/预算检查，
只提交本报告；最终 size/SHA 与实际退出由验收 receipt、交付消息固定。
缓存、receipts 和大日志不提交 Git。

没有 native/compiler/preprocessor/UE/link/UBT/UHT/runtime、
Docker/.NET/SDK/NuGet、driver/GPU、网络安装或系统修改。
没有 ORIGINAL/CARLA/dirty Pipeline、旧 build003/E5/used inputs/receipt、
catalog、root Makefile/TODO/contract 或生产 API 写入。
14/41/82/38 预算、默认关闭与 unconditional enabled compile block 不变；
bootstrap、完整 context 寿命、UE DSO/TLS/ABI/macros/最终 cohort 与整个 T8/runtime 未验收。
