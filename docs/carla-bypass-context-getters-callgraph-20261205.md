# Bypass 与 Vulkan context getter 续查

日期：2026-12-05，本机 Track B；任务 `task_a5eb9e8fb255` /
dispatch `ctx_3332b7a60e8b`。工作区
`/home/my/orca/workspaces/my-ad/carla-ue-compile-plan` 保持基点
`f28e98b9cc435bbb99ba6eb55888d154a27764b8`，没有合入新 main。
实际时钟观察 `2026-12-06T01:59:42+08:00` 对应太平洋时间
`2026-12-05T09:59:42-08:00`。

本轮找到了真实 Bypass/IsImmediate 定义，也在固定 VulkanRHI.cpp 中找到了
RHIGetDefaultContext：它返回 `&Device->GetImmediateContext()`。
另一个 RHIGetCommandContext 没有在这份固定 CPP 中定位到，未自动换路径。
这些事实进一步收窄了 pre-publication 调用条件，没有证明间接 compute factory、
完整 context 寿命或实际引擎执行成功。

本次只新增本报告。冻结 `505c929` 六输出及 ledger、
[aea079d 调用图](carla-compute-bootstrap-callgraph-20261205.md)、
[5e1e9fc context 报告](carla-immediate-contexts-callgraph-20261205.md)、
[f28e98b inline 报告](carla-command-list-inline-callgraph-20261205.md)
均保持原字节；不修改 G/H/W/owner/Construction/Parent/API 或生产 overlay。

## 两份获准来源

ORIGINAL 根为
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`。
以下 metadata 按整数保留，顺序为
`[dev, ino, size, mtime_ns, ctime_ns]`。

| 相对 Engine/Source/Runtime 的路径 | Bytes / SHA256 | Metadata |
| --- | --- | --- |
| `RHI/Public/RHICommandList.inl` | 6905 / `4ecbdaf1308b5f4b1e4e53a74a688def7876de6ac158790ed001f44359e0a26f` | `[66306,8390292,6905,1789280036093931053,1789280036093931053]` |
| `VulkanRHI/Private/VulkanRHI.cpp` | 88265 / `4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd` | `[66306,8393775,88265,1790831566907249649,1790831566907249649]` |

两源都先逐组件 no-follow/stat，再以 O_NOFOLLOW 打开。
inl 为 regular 且小于 128 KiB，Vulkan CPP 匹配冻结 size/hash/metadata。
各自只完整首读一次、最后核验一次；首末内容与读取前后 metadata 全部一致。
没有替换 ORIGINAL，也没有重新读取 dirty Pipeline。

inl 首读还与固定 UE commit
`5502950e1644fc3863fbd7274150d36c7ff3523c` 的同路径 Git blob 逐字节比较：

```text
Git blob object: b9d029f43568a804f75e9bad1891bc631fdba37b
Git blob body: 6905 B
Git blob SHA256: 4ecbdaf1308b5f4b1e4e53a74a688def7876de6ac158790ed001f44359e0a26f
Original == Git blob: true
```

实际 Git 命令均 exit 0：

```sh
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine cat-file -s 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/RHI/Public/RHICommandList.inl
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine cat-file blob 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/RHI/Public/RHICommandList.inl
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine rev-parse 5502950e1644fc3863fbd7274150d36c7ff3523c:Engine/Source/Runtime/RHI/Public/RHICommandList.inl
```

blob 正文只读一次，最多接收 131073 B 以检测超限，实际为 6905 B；
Git 正文独立计账。Vulkan CPP 按既有冻结 pin 接收，本轮没有另读它的 Git blob，
也没有从 inl 的 Git 相等推广成整个引擎与 Git pristine 相等。

## Bypass 的实际定义

inl `16-19` 的 IsImmediate 直接返回 PersistentState.bImmediate。
inl `27-34` 的 Base Bypass 为：

```cpp
#if CAN_TOGGLE_COMMAND_LIST_BYPASS
    return GRHICommandList.Bypass() && IsImmediate();
#else
    return false;
#endif
```

已有、这次完整 hash 仍匹配的 RHICommandList.h 补齐其余两层：

- `:431` 定义 `CAN_TOGGLE_COMMAND_LIST_BYPASS` 为
  `!UE_BUILD_SHIPPING && !UE_BUILD_TEST`。
- `:5214-5221` 的 Executor::Bypass 在该宏开启时返回 bLatchedBypass，
  关闭时返回 false。
- `:5272` 的 bLatchedBypass 初始为 false；`:5280` 的 executor
  实际持有 CommandListImmediate。
- 已定位构造参数链及 `:1358-1367` 的 PersistentState 构造，
  令 fresh immediate 的 bImmediate 为 true。

所以 Base Bypass 不是另一个环境开关，也不是只看命令列表名字。
它在宏关闭时恒为 false；宏开启时还要求 executor latched 值为真且对象为 immediate。
初始 false 不证明 InitPreRHIResources 时仍为 false，必须考虑此前合法模式切换。
本任务没有实际求值 target 宏、命令行、cvar 或 latch 值；
Development 目标名称本身没有被当作宏 cohort 认证。

旧可靠 CPP 缓存的本次定点片段补齐模式写入：
`RHICommandList.cpp:1276-1283` 在 EnableBypass/DisableBypass flags 下，
先要求带 FlushRHIThread，再设置 bLatchedBypass；`:1295` 随后调用
CommandListImmediate.InitializeImmediateContexts。
上轮已保留的 LatchBypass `:1457-1512` 根据 game-thread/cvar/separate-RHI-thread
条件构造 flags，并走 ImmediateFlush，而非直接在该函数赋值。

这里能确认源码规定的 flush 边界，不能证明所有未枚举 caller 都遵守串行约束，
也没有枚举 bLatchedBypass 的所有可能写入或证明其普通 bool 在非法并发下安全。
下面的稳定模式推导仍要求没有并发或重入的模式切换，且对象满足原有使用 contract。

## 这个调用点何时执行 Getter

结合前两报告已固定的真实函数体：

```text
Vulkan InitInstance
  -> Device->InitGPU()
  -> InitPreRHIResources
     -> immediate Get / 可选 GPU-mask 作用域
     -> InitializeImmediateContexts
        -> GDynamicRHI 非空时 SwitchPipeline(Graphics)
           -> ActivePipelines 不同才 ActivatePipelines
              -> Base EnqueueLambda
                 -> Bottom: 同步执行 lambda
                 -> Top: 保存 TRHILambdaCommand，等待 replay
```

RHICommandList.h `646-659` 的 Bottom 为 Bypass 或 bExecuting，Top 为其反。
ActivatePipelines 原有 contract 是 `IsTopOfPipe() || Bypass()`。
因此合法初始化不能用「bExecuting=true、Bypass=false」来绕过该 contract。

| 已满足 GDynamicRHI 非空且确需切换 pipeline 的条件 | 源级行为 |
| --- | --- |
| CAN_TOGGLE 关闭、bExecuting=false | Bypass=false，录制 lambda |
| CAN_TOGGLE 开启、latched=false、bExecuting=false | 同样录制 lambda |
| CAN_TOGGLE 开启、latched=true、bImmediate=true | 合法稳定 bypass 路径同步执行 lambda |
| 非 immediate 对象 | Base Bypass=false；不能借 executor latched=true 自动获得 inline |
| bExecuting=true、Bypass=false | ActivatePipelines 的原有 contract 不成立，不认作合法 bootstrap |

lambda 的 Graphics 分支还只在 context slot 为空时取 context。
在 bImmediate 状态保留的 immediate 对象/合法移交副本上，
AllowParallelTranslate `:461-497` 返回 false，因此该分支选择
`::RHIGetDefaultContext()`。已有 context 时可以直接复用；
录制命令在 Translate 中也可能被填入已有 context 后跳过 getter。
AsyncCompute case 或 ComputeContext 字段的存在没有证明这个入口选择了它们。

同步路径的源级调用线程约束现在更具体：
VulkanRHI.cpp `:529-530` 的构造 contract 要求 game thread 且尚未 threaded rendering；
`:913` 的 InitInstance 也检查 IsInGameThread。所选直线调用在该调用线程上进入
InitPreRHIResources；Get 另在 RHICommandList.h `:5433` 检查 IsInRenderingThread。
本次 RenderingThread.h 缓存只提供 predicate 的使用/相关宏，未闭合该 predicate
的真实定义，不能把它按名字解释为物理 render thread，也没有实际线程观测。

在所选成功且合法的 inline 路径，空 slot getter 发生在 InitPreRHIResources 内，
即 GIsRHIInitialized=true 和提案 publication 前。
在录制路径，这里只保存 closure；它的实际 replay 可能发生在其他阶段，
不能把调度点在 publication 前推广成实际 getter 也在 publication 前。
具体 submit caller、thread 选择、模式稳定和全部排队 tail 仍未穷尽。

## Default Getter、Device 与阶段

本轮固定 VulkanRHI.cpp `1652-1655` 的完整函数体为：

```cpp
IRHICommandContext* FVulkanDynamicRHI::RHIGetDefaultContext()
{
    return &Device->GetImmediateContext();
}
```

该正文直接访问当前 RHI 的 Device，没有在这里取得新拥有引用、
接受 Construction/Parent 或核对 GIsRHIInitialized。
这没有证明外围所有入口都缺保护；它说明保护不能由这四行函数体推导。
Device::GetImmediateContext 的内部定义不在本轮两源闭包，
因此不能假定它只是返回字段、会延迟创建、具有额外 guard 或拥有某个引用。

这份真实 CPP 还给出 Device 的外层创建、使用和关闭边界：

| 锚点 | 实际顺序及能证明的内容 |
| --- | --- |
| `523-557` | RHI 先把 Device 初始化为空，随后 CreateInstance、SelectDevice |
| `829-842` | SelectDevice 对无 physical-device 情形请求退出并返回；有效路径才 `Device = new FVulkanDevice(this, PhysicalDevice)` |
| `911-924` | InitInstance 在 GIsRHIInitialized 尚未为真分支中调用 Device InitGPU |
| `1146-1147` | InitGPU 调用及能力设置之后才进入 InitPreRHIResources，再设置 GIsRHIInitialized |
| `603-651` | Shutdown 要求 Device，PrepareForDestroy 后进行资源尾部，最后 Destroy、delete Device、清空指针 |

最小阶段需要分开陈述。这个实际 call site 位于完整 InitGPU 调用返回之后；
已审 lifecycle treatment 的成功分支在这里已有 Device Ready。
这比只根据 manifest 或非空 Device 宣布 ready 更具体。
但本轮没有重读 Device InitGPU/Destroy 正文，原始 void 调用返回也不替代
已审的实际阶段证明；没有据 default getter 的名字授权更早的部分初始化阶段。
其真正最小字段依赖、immediate context 的存储/别名/拥有关系，需要下一 Device 定义。

VulkanRHI.cpp `433-520` 给出了 context 自身的实际构造和析构：
保存 RHI/Device/Queue，创建并 Init CommandBufferManager；
immediate 分支在 `:466` SubmitActiveCmdBuffer，
随后才创建 PendingGfxState、PendingComputeState、TempBlockAllocator。
析构 `:496-514` 释放相应 timing、command buffer manager、allocator 和 pending state。
这是包含真实提交操作的源码路径，本轮没有执行提交，也不把部分 context 构造
当作可随意回滚。PendingComputeState 的分配不等于 compute shader/pipeline factory；
其所有嵌套构造下游没有由本次重新证明。

## 关闭阶段不能只看全局标志

实际 Shutdown 顺序为：

```text
check game/render predicate + Device
  -> Device->PrepareForDestroy()
  -> GIsRHIInitialized=false                         [原为 true 时]
  -> ReleaseRHIForAllResources / sampler / raytracing cleanup
  -> immediate FlushRHIThreadFlushResources
  -> Device->Destroy()
  -> delete Device
  -> Device=nullptr
```

清掉 GIsRHIInitialized 发生在 flush 与 Device 销毁之前。
已定位 Submit 尾部又会 InitializeImmediateContexts；在其 guard 和 mode
条件成立、需要空 slot 时，可能沿这里的 default getter 使用尚存活的 Device。
这不是声称每次 Shutdown flush 必然重新取 context。
它说明不能仅用该全局标志为 false 就宣布 context 无效，也不能因此取消合法
已接受资源的最后清理。实际保护还要区分新工作 admission、Ready 对象最后清理、
Device Destroy 的边界；本轮没有实现或放宽这些 API。

GetDefaultContext 返回 raw 指针本身不足以证明 UAF 或安全。
closure 的值存储、正常 replay/析构尾部已在前报告闭合，但它不自动保留
Device/native context。RHISetGPUMask、SetExecutingCommandList 的具体实现/
声明、context 最后释放和 owner 退休的完整同步关系仍未闭合，
不能用 fresh enroll 后返回无保护指针补足返回尾部寿命。

## 下一精确来源

这份固定 VulkanRHI.cpp 的完整检索没有 RHIGetCommandContext 字样，
所以本轮没有其函数体；没有据文件名认定函数一定存在，也未改读猜测实现文件。
已有 VulkanDynamicRHI.h `197-198` 仍只是两个 final override 声明。
未枚举的 registry/subclass/plugin 和所有 caller 继续 OPEN。

default getter 的下一实际 callee 已缩到 Device::GetImmediateContext。
冻结 ledger 记录的确切下一来源是：

```text
Engine/Source/Runtime/VulkanRHI/Private/VulkanDevice.h
17895 B
SHA256 5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1
metadata [66306,8393753,17895,1789280036209637749,1789280036209637749]
```

需要核对该 getter、context 成员及其拥有/别名 contract 的真实声明/定义；
这只是既有 ledger 的身份，本轮没有重新打开它，也不把 ledger 行号冒充新语义读取。
若需继续到 InitGPU/Destroy，冻结 VulkanDevice.cpp 为 64358 B /
`1e5fd5522e7ba12eeeac6ad5ea7a13bbe25859756701927a0102e2e0a2eaf3b7`，
同样没有在本轮打开。

本轮 CPP `:13` 确实 include VulkanContext.h，
故 context 类/override 的下一候选可限定到
`Engine/Source/Runtime/VulkanRHI/Private/VulkanContext.h`。
其可用可靠缓冲、当前大小/身份本轮未建立，下一任务应先限定 stat/读取预算。
公共 context 声明候选 RHI/Public/RHIContext.h 来自已保留 CPP include 证据，
也没有自动追读。以上都需要后续明确来源授权，不是本次执行许可。
目前没有足够的实际 compute producer、最小阶段与返回寿命证据来提出新 Construction
传播接口；没有把这份报告叫作 bootstrap 支持或全 T8 完成。

## 缓存、累计账与检查

本轮新缓存目录为
`/tmp/carla-bypass-context-20261205-ur8xj5d8`，
只保存两份获准来源，分别名为 RHICommandList.inl、VulkanRHI.cpp。
缓存完整 hash 与首读一致。
另外只使用固定旧缓存 RHICommandList.h、RenderingThread.h，
二者分别完整匹配：

```text
/tmp/carla-command-list-inline-20261205-ar6bllze/RHICommandList.h
197847 B / 0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06
/tmp/carla-bootstrap-source-cache-20261205/RenderingThread.h
23243 B / ba35e70355e044a5a0304e31ac1103d058be8146e0c1f7a009ed5f45bb9be485
```

旧 CPP 缓存
`/tmp/carla-bootstrap-source-cache-20261205/RHICommandList.cpp`
只用 os.pread 读取 offset 35000、长度 11000 B。
本片段 SHA256 为
`9f3f872ca4a1917492ba598cb850a95dd6b4476909b1686891c109586f02b7d9`；
用已知 InitializeImmediateContexts 行锚映射到 `1082-1368`（含部分边界行）。
缓存前后 metadata 同上轮记录：
`[66306,268446,79966,1796490918282528368,1796490918282528368]`。
沿用此前完整缓存 SHA
`8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99`，
没有声称这次又完整重 hash 或复读它的 ORIGINAL。
旧 LatchBypass/constructor/记录尾部片段还从既有生成 JSON 分析，未再打开源缓存。

| 口径 | 本轮数值与累计 |
| --- | --- |
| 旧显式 ORIGINAL | 4525794 B，保留 |
| 新 inl 两读 | 2 × 6905 = 13810 B |
| 冻结 Vulkan CPP 两读 | 2 × 88265 = 176530 B |
| 新增 ORIGINAL / 最终累计 | 190340 B / **4716134 B** |
| 已批准 ORIGINAL 5 MiB 上限 | 5242880 B，余 **526746 B**；余额没有其他正文权限 |
| 独立 Git blob 正文 | 6905 B，一次 |
| 本 dispatch ORIGINAL + Git | **197245 B** |
| 旧可靠源缓存 | 197847+23243+11000 = **232090 B**，小于 320 KiB |
| 本轮新建源缓存 | 6905+88265 = **95170 B** |
| 所有源缓存合计 | **327260 B**；即使一并计入 320 KiB 也未超 327680 B，余 420 B，不再读源缓存 |
| dispatch 全部上述正文 | **524505 B**，小于 1 MiB = 1048576 B |
| unique 文本 | 旧 55 + 新 inl + 本报告 = **57**；Vulkan CPP 不重复增加，unique 4 MiB 不变 |

本报告以外的 unique 内容为 2718131+6905 = 2725036 B，
加本报告由最终文档验收固定 size 与总数。
这些数值统计显式返回的来源/缓存正文，不是磁盘设备物理读取量；
旧历史重复 I/O UNKNOWN 继续保留。
生成 JSON 的读取/展示不冒充再次打开 ORIGINAL，历史 ENOENT、
dirty Pipeline 旧身份及旧报告的失败记录均未重置。

主要语义范围：inl `16-34,71-111`；Vulkan CPP
`1-70,433-662,820-850,911-947,1135-1149,1648-1657`；
旧 command header 的 mode/构造/排队/Get 范围见两前报告，
本轮新增关注 `5214-5221,5272-5280`；
旧 CPP 模式片段 `1276-1295`。
完整 hash 不等于逐行语义审查。

| 实际命令与生成输出 | Exit / 结果 |
| --- | --- |
| `python3 -B -c` no-follow 首读/Git 比较；`/tmp/carla-bypass-context-first-20261205.json` | 0，两源 FIRST_BODY_READ_PASS |
| 固定缓存完整身份/语义片段；`/tmp/carla-bypass-context-cache-analysis-20261205.json` | 0，BYPASS_CONTEXT_CACHE_IDENTITIES_AND_SECTIONS_PASS |
| 旧 CPP 有界 mode 片段；`/tmp/carla-bypass-context-mode-chunk-20261205.json` | 0，FIXED_CPP_MODE_CHUNK_RECORDED |
| 两源最后完整核验；`/tmp/carla-bypass-context-final-20261205.json` | 0，BYPASS_CONTEXT_FINAL_ORIGINAL_PRESERVED |
| 仅解析上述及旧生成 JSON 的文本检查；`/tmp/carla-bypass-context-assertions-20261205.json` | 0，BYPASS_CONTEXT_PARTIAL_TEXT_ASSERTIONS_PASS，19 项 |

完整内联命令参数保留在本 dispatch tool-call，没有新增脚本。
本轮上述检查没有失败，也没有候选 ENOENT/超限后自动替代。
19 项文本检查不是 C++/宏求值、配置认证、线程实测或引擎成功。
收尾执行默认 git diff/staged/show whitespace 检查、冻结文件字节比较、
本地链接与预算检查，只提交本报告；最终 size/SHA 和实际退出由验收 receipt
与交付消息固定，不提交缓存、receipts 或大日志。

没有 native/compiler/preprocessor/UE/link/UBT/UHT/runtime、
Docker/.NET/SDK/NuGet、driver/GPU、网络安装或系统修改。
没有 ORIGINAL/CARLA/dirty Pipeline、旧 build003/E5/used inputs/receipt、
catalog、root Makefile/TODO/contract 或 G/H/W/API 写入。
生产 14/41/82/38 预算、默认关闭与 unconditional enabled compile block 不变；
bootstrap、context 全生命周期、UE DSO/TLS/ABI/macros/最终 cohort 与整个 T8/runtime
继续未验收。
