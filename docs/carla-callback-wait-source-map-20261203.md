# Callback 等待模型：源码映射与真实接入 Gates

日期：2026-12-03，America/New_York。Placement：this machine (local)，用户指定的
本地 DGX Spark workspace。结论：**STATIC_REVIEW_ONLY；真实 bridge 未实施，
callback/owner safety gates 未闭合，profile_enabled=false。**
`engine_integration`、`gpu_runtime_tested`、`carla_runtime_accepted`、
`fault_reproduced` 均为 false。

## 证据来源与本轮范围

本报告承接[callback wait 契约](carla-callback-wait-contract.md)、
[cache/callback 审计](carla-bridge-cache-audit-20261202.md)、
[owner 审计](carla-bridge-owner-audit-20261202.md)和
[owner CPU 模型结果](carla-owner-protocol-results-20261203.md)。
只新增本说明，不改模型、数据、测试、契约、待办或旧报告。

固定来源仍为
[cache receipts](../config/carla/bridge-cache-audit-20261202.json) 的
`audit_kind=cache-callbacks` 和
[owner receipts](../config/carla/bridge-owner-audit-20261202.json) 的
`audit_kind=owner-lifecycle`。下文 `cache-NNN`、`owner-NNN` 都是这两份
JSON 中既有 findings；`*-open-NNN` 是其既有 unknowns，不作为 finding 型
`source_refs`。引用定位相关源码事实，不证明某个模型假设已经发生。

本轮只在已有 receipts 区间内定点复读锁、wrapper、callback、allocator 和
teardown，源码 root 为：

```text
/home/my/workspace/autodrive/my-ad/third_party/unreal-engine
```

没有拓展全程序审计或复制 UE 源码正文，也没有新增 hash 协议或 validator。
本轮运行原有只读入口，exit 0：

```sh
python3 -I -B -S scripts/carla/check_bridge_source_audit.py \
  --ue-root /home/my/workspace/autodrive/my-ad/third_party/unreal-engine
```

输出 `SOURCE_AUDIT_VERIFIED`，`verified_reports=2`、`verified_files=27`、
`verified_ranges=181`；`revision_checked=false`，四个 runtime 边界仍为 false。
这只确认既有文件和区间字节在该次校验中匹配，未验证 finding 推理、
实际 binary、完整调用图或等待关系。两份 receipts 保持原样，后续仍可通过
[旧入口](carla-bridge-source-audit-validator.md)复核字节。
本轮没有运行十图模型，也没有执行或制造真实阻塞/死锁；没有编译或启动
UE、GPU/driver/Vulkan、CARLA、Docker、Craft，没有网络、安装或系统变更。

## 已观察事实、条件假设、未知项

下表路径简写：`Pipeline.cpp/.h` 为
`Engine/Source/Runtime/VulkanRHI/Private/VulkanPipeline.cpp/.h`；
`Debug.cpp`、`Memory.cpp`、`CommandWrappers.h` 在同一 Private 目录，
`Configuration.h` 为该模块 Public 下的 `VulkanConfiguration.h`。
精确路径、区间与原始字节收据以既有 JSON 为准。

| 既有 finding / 定位 | 已观察事实（Observed Fact） | 条件假设（Conditional Hypothesis） | 尚未知（Unknown） |
| --- | --- | --- | --- |
| `owner-010/011`；`Pipeline.cpp:3209-3265,3329-3357` | outer create 先访问 device/layout/module，再取 cache Shared；wrapper 返回后仍记录结果、处理 invalid、绑定 layout，外层还发布 map entry。 | 候选同步 bridge 若放在 wrapper，caller 的局部 module ref、输入和 cache guard 将跨等待存活。 | 是否有真实、稳定的 outer admission 覆盖首次访问至消费、作用域退出和发布；wrapper 局部保护不能补齐此前访问。 |
| `cache-003/004`、`owner-011/013`；`Pipeline.h:550-593`、`Pipeline.cpp:3264-3343` | Global cache Shared 包围 wrapper 和结果记录；Global/Current 各有自己的 RWLock。Shared 不是 manager/device/layout 的 owner lease。 | callback 若请求同一 cache Exclusive，且 caller 保留 Shared 并同步等待 worker，才有此锁冲突边。 | 没有观察到 callback 写 cache 的链；FRWLock 的实际递归、writer 排队和平台行为不由这些 receipts 认证。 |
| `cache-010`、`owner-011`；`Pipeline.cpp:3160-3207` | 默认 map lookup 的 Read 在创建前释放，发布另取 Write；SerializeCompute 分支的 Write 覆盖整个 create 和发布。 | 在该配置下加入同步等待，并假设 callback 请求 caller 保留的 ComputePipelineLock，才可能闭环。 | callback 是否通过任何传递路径请求该锁，目标配置是否启用此分支。 |
| `cache-009`、`owner-012`；`Pipeline.cpp:310-332,423-478` | compute 的 Mixed/DriverCalls 分支取 GraphicsCreateLock，默认 direct 分支不取；graphics 的 Graphics/Mixed/DriverCalls 分支取它。当前调用同步执行，没有 bridge queue。 | 错误 hook 若在 caller 已取此锁之后排队并阻塞，而 worker 再执行需此锁的 wrapper，才产生直接环。 | 真实 hook 未实施；不能把错误 hook 位置描述成当前 UE 行为。 |
| `cache-011`；`Pipeline.cpp:69-101,867-948` | DriverCallLock 属于 FDriverCallScope；lifecycle Merge/GetData 使用它，Create/Destroy 不使用。EventLock 只包一次记录，不跨 API。 | 两把不同锁的交叉等待必须分别给出实际 holder/request 和 blocking snapshot。 | 同名 DriverCalls 开关不能证明 compute wrapper 持有 DriverCallLock，更不能证明所有 driver/cache 调用共同排他。 |
| `cache-012/013`；`Configuration.h:68-85,255-287`、`Memory.cpp:5165-5251,4847-4868` | allocator 受可 override 的宏链控制；custom 分支注册真实函数指针，Alloc/Realloc/Free 在 LLM scopes 内持 GMemMgrCS 进入 FMemory；eventual pipeline destroy 仍传原 allocator。 | 非 null callback 的传递路径若等待 caller 保留的锁或依赖该 worker，可能阻塞；需要单独证明。 | 目标 binary 的实际宏值、FMemory/LLM 传递锁序、线程约束，以及最终 destroy 时全局状态寿命。 |
| `cache-014/015`；`Debug.cpp:9-39,112-116,158-236` | 独立的 debug messenger 注册 DebugUtilsCallback；body 可调用日志宏、ensure、DumpStackTraceToLog。SeenCodes 和诊断延迟初始化状态周围未见 callback 本地锁。 | 多个 callback 实际重叠时，可变 static 存在条件性并发风险；具体 sink 若阻塞在 caller/queue 上，才可能加入等待环。 | callback 是否重叠，实际日志/诊断 sink 的传递等待和锁序。issuing-thread 注释不是本轮线程观测；callback actor 也不是额外 OS 线程证据。 |
| `cache-016`、`owner-012`；`CommandWrappers.h:13-42,773-825`、`Pipeline.cpp:817-839` | dispatch 按宏走 dynamic API 或 FWrapLayer 前后包装；shipping 有另一套直接 inline wrappers。 | 候选 worker 必须保留原 wrapper、dispatch、参数与 result，不能靠旁路符号规避 callback 问题。 | 当前 receipts 未覆盖 loader/layers/driver 的传递行为，也未把 non-shipping 候选推广到 shipping。 |
| `owner-013/018-021`；`Pipeline.cpp:1190-1227` 及 owner receipts | manager 在 cache Exclusive 之前已删除 layouts；正常 Shutdown 有更早的资源清理；device 析构可直接进 Destroy。 | closer 若持某锁同步 drain/join，而 callback 完成又需此锁，才构成 shutdown 环。 | 没有观察到这种 bridge closer 或其锁；实际稳定控制状态、全部关闭入口和无锁等待方式未实现。 |

**没有观察到 `callback -> ComputePipelineLock`、`callback -> cache write`
或 `callback -> 某个会等待 caller 的 log sink` 的完整 UE 调用链。**
直接看到日志宏/ensure/stack-trace 调用，不等于已经审清 concrete sink。
这些回边只能用于诊断条件风险；既不能报告已发现真实 UE 死锁，也不能因
未见直接调用而宣称完整传递路径不存在。

## Wait-For Graph 的含义

`A -> B` 是此时 A 必须同步阻塞等待 B 的 **blocking wait**，
不是任意 eventual completion 或 async causal dependency。
输入必须明确假设：所有 dependencies、holders、requests 在同一
**simultaneous snapshot** 共存，holders 在对应等待期间持续持锁
（**retained locks**）。snapshot analyzer 无法从 finding 文本推断这种
时间共存关系；源码 `source_refs` 本身也不能证明它。

以 `caller-compute-lock` 为例：候选 caller 持 Write 并等 worker；
worker 必须等本次 callback 返回才能完成；再额外假设 callback 必须取得
caller 仍持有的锁，就有如下条件环。三条边都属于候选同步 bridge 的假设，
虚线特别标出没有实际调用链证据的锁请求：

```mermaid
flowchart LR
    C["caller: retained ComputePipelineLock Write"]
    W["worker: synchronous job"]
    B["callback: logical phase"]
    C -->|"hypothesis: blocking wait"| W
    W -->|"hypothesis: callback must return"| B
    B -.->|"conditional conflicting request"| C
```

callback 可在 worker 所在 OS 线程上同步执行；拆成逻辑 actor 只为表达
完成依赖，不表示新建了线程。锁也不是图节点：按 shared/exclusive 冲突，
从 requester 向 holder 派生等待边；exclusive 请求与 shared/exclusive
holder 冲突，shared 请求只与 exclusive holder 冲突，冲突 self request
形成 self edge。无冲突的局部锁不产生该边。

若 caller 在等待前已经释放锁，该 snapshot 必须删除对应 holder；
若 caller 只是安排 async work 而不阻塞，必须省略 `caller -> worker`。
两种变化都可断开这里假设的环，剩余图仍要依据 coverage/unknowns 分类。
**这不是建议释放真实 UE caller guard**：其资源/cache 保护需求没有因此
消失，任何实际调整都需另行证明寿命和同步正确。

冻结的 `shared-read-compatible` 只表示简化模型中 Shared/Shared 不冲突，
假设没有 active/pending writer，也没有 writer preference、公平性或未来
调度带来的额外等待。真实 FRWLock 在 pending writer 下能否继续授予 Read，
或 callback 的实际递归 ReadLock 是否允许，均未认证。
这个 case 不是“callback 可以安全重取 caller 的 cache guard”的许可；
候选 worker 不应自行重取或释放 caller 的 guards。

分类严格限定在声明的 snapshot：有环先报 `CYCLE` 并保留 unknowns；
无环但覆盖不足或 unknown 非空报 `UNKNOWN`；只有在声明模型完整且无
unknown 时才是 `SAFE_IN_MODEL`。后者不能升级为 UE safety 或 profile enable。

## 十个冻结案例到既有 Findings

下表按契约固定顺序列出 **expected**，不是本轮模型执行结果。
每行条件都继承上述 mandatory synchronous waits、retained-lock
simultaneous snapshot 假设；不存在的 bridge 行为不记作 observed fact。
source refs 说明来源关联，不证明模型中的 callback request 或时间共存。

| 冻结 scenario / expected | 既有 finding 型 source_refs | 已观察事实 | 使模型成立的条件假设 | 未知及结论边界 |
| --- | --- | --- | --- | --- |
| `independent-callback-lock` / `SAFE_IN_MODEL` | `cache-015`、`owner-012` | callback body 有诊断调用；当前 wrapper 同步，无 bridge。 | caller 等 worker，worker 等 callback；callback 只请求无人持有的局部锁；模型中其余等待全部显式且完整。 | 这个独立局部锁是 fixture 假设，没有证明真实 callback 仅依赖它或无传递 sink。 |
| `shared-read-compatible` / `SAFE_IN_MODEL` | `cache-003/004/015`、`owner-011` | caller cache Shared 覆盖实际 wrapper；callback 的传递锁未知。 | 同步等待时 caller 保留 Shared，callback 仅请求同一锁 Shared；排除 active/pending writer 与 writer preference 等额外边。 | 不认证真实递归 ReadLock、公平性或隐含 writer；也不证明重取 guard 的实现合法。 |
| `caller-compute-lock` / `CYCLE` | `cache-010/015`、`owner-011/012` | SerializeCompute 的 Write 覆盖 outer create；默认分支没有这段跨 create 持锁。 | 该配置下 caller 保留 Write 同步等 worker，worker 等 callback，callback 请求该 ComputePipelineLock。 | 最后一条锁请求及真实 bridge 均未观察到；这是配置相关的条件环。 |
| `cache-write-upgrade` / `CYCLE` | `cache-003/004/015`、`owner-011` | Global Shared 覆盖 wrapper；同一 cache 的 Exclusive 与它冲突。 | caller 保留 Shared 等 worker，worker 等 callback，callback 必须取得同一 cache Exclusive。 | 没有观察 callback 写 cache；名称中的 upgrade 不证明实际同线程升级或任何原子升级语义。 |
| `wrapper-lock-before-enqueue` / `CYCLE` | `cache-009/011`、`owner-012` | diagnostic compute wrapper 可能取 GraphicsCreateLock。 | 错误 hook 在 caller 已持 GraphicsCreateLock 后入队并同步等待，worker 执行需同一锁的 body。 | 真实 hook 未实现；冲突锁是 GraphicsCreateLock，不能替换为独立 DriverCallLock。 |
| `shutdown-lock-across-drain` / `CYCLE` | `owner-013/018/019/020/021`、`cache-015` | owner 清理有正常 Shutdown 和 direct Destroy；device idle 不是 host drain/join。 | closer 持抽象 teardown/admission 锁同步等 worker，worker 等 callback，callback 又需该锁。 | 这是错误实现的假设，没有真实 closer 持此锁跨 drain 的证据；现有模型 mutex 不是 UE 中已实现的 owner gate。 |
| `recursive-worker-wait` / `CYCLE` | `cache-015/016`、`owner-012` | 已读 callback body 未见直接 bridge submit，当前也无 bridge queue。 | worker callback 同步等一项只能由本 worker 执行的新工作；该依赖在本次 callback 返回前不能满足。 | self/phase cycle 来自假设，未观察到实际递归提交；未见直接 submit 不等于传递无重入。 |
| `unknown-log-sink` / `UNKNOWN` | `cache-013/015/016` | body 可触发日志、ensure、stack trace；allocator 可进入 FMemory/LLM。 | 已声明的同步等待子图无环，但 concrete sink 的锁/等待依赖保留为 unknown。 | 不能凭子图无环排除 sink 等 caller、teardown 或 queue；也不能凭日志调用虚构已存在的回边。 |
| `null-allocator-debug-unknown` / `UNKNOWN` | `cache-012/013/014/016` | allocation callbacks 与 debug messenger 分开注册；debug create 的 allocator null 与 pUserData null 不取消函数指针。 | 即使目标原 allocator 已为 null，debug/validation/layer 的未知等待仍保留。 | 宏默认值不是 binary 证据；null allocator 不能清空 debug unknown 或将 profile 升为安全。 |
| `external-cache-users-unknown` / `UNKNOWN` | `cache-003/004/005/006/007/008/009/011/016/017` | graphics、merge/query/save/replacement/destroy、chunk 等有各自 guard；compute 外层 GetData 在 wrapper 前。 | 候选 compute FIFO 仅串行其实际接受的 compute jobs；其余 cache 用户保持 queue 外，覆盖不完整。 | FIFO 不是所有 cache 用户的同步证明；也不能据此支持 externally synchronized cache 或关闭 owner/query/chunk unknowns。 |

## 几个不能合并的条件

**Null allocator 与 debug independence。** `VULKAN_CPU_ALLOCATOR=nullptr`
仅排除该参数提供的 allocation callbacks。`GetMemoryAllocator(nullptr)`
在 custom 分支反而返回真实 `GAllocationCallbacks`；
`pUserData=null` 也不等于函数指针为空。debug messenger 使用另一套
注册、build/layer/CVar/命令行条件，且其状态要活到正确的 remove/destroy
顺序。non-null allocator 的 GMemMgrCS/FMemory/LLM 与 eventual destroy
另有寿命和锁序 gate；不能用 null allocation 情况替代。

**GraphicsCreateLock 与 DriverCallLock。** 前者由部分 pipeline wrappers
使用，后者由独立 FDriverCallScope 使用；DriverCalls 开关让已审 compute/
graphics wrappers 取得的是前者。EventLock 又只是日志记录锁。连续事件
号或同一命令行开关都不能把三者变成跨 API 的统一互斥。

**Compute FIFO 与 all cache users。** 已审 cache 创建点 `flags=0`
只支持初始 internally synchronized creation premise
（`cache-001/002`），不证明完整同步、owner 寿命或 callbacks 安全。
候选 compute wrapper hook 不迁移原 caller 的两次 GetData，也不覆盖
graphics/probe、Global/Current merge、save/replacement、chunk
save/shutdown 或最终 destruction。Shared 容许并行用户，不能冻结两次
query 之间的内容；chunk manager/map 锁也不是各对象的 lifetime lease
（`cache-003/004/005/006/007/008/017`）。
initial profile 仍须排除 externally synchronized cache；扩展该 profile
必须另证目标 API 规则和所有用户的共同政策，不能靠新图或改 flags 补过。

## 实际接入的优先 Gates 与停止条件

1. **先确定 owner 状态的稳定归属。** 给出寿命先于且长于 raw device/
   manager 的控制对象及实际代码位置，在首次解引用 owner 前参与同一原子
   admission/close 决定。不能先访问可能已失效的 Device，再从其内部取得
   “保护”。既有 owner proposal 的候选是稳定 RHI 生命周期控制状态，
   outer entry 在 `FVulkanDynamicRHI::RHICreateComputePipelineState`
   （`Pipeline.cpp:3149`）解引用 manager 之前；具体状态归属仍未实现，
   `CreateComputePipelineFromShader:3209` 只能作为更内层检查点。
   覆盖 cache hit、disabled/decline、有效 admission 下的原线程
   fallback、module/cache 作用域退出、结果消费和 map 发布；区分 lifecycle
   与 poison，不能只数 queued jobs。所缺证据对应 `owner-010/011/013`、
   `owner-open-001/004/006`；现有 CPU 模型的稳定 control block 不是 UE 实现。

2. **登记真实 producer 和关闭入口。** 逐一对应普通同步/异步 PSO、
   precache/file-cache、直接 RHI 调用及配置相关入口，证明父 task completion
   不早于 worker 返回和结果消费；已登记 task drain 不能代替全程序 producer
   quiescence。正常 Shutdown 必须在 save/resource release 前关闭准入，
   direct Destroy/析构、部分初始化和 render-thread 配置切换也须有明确
   处理；既有未实施候选分别是 `FVulkanDynamicRHI::Shutdown:603`
   和 `FVulkanDevice::Destroy:1293` 的入口，不能只依赖 Prepare。
   同一关闭决定排空全部 outer operations，并在 owner 销毁前实际
   join。对应 `owner-002/003/004/014/015/016/017/018/020/021/024`、
   `owner-open-002/007`；bindless/non-bindless 两条 owner 也必须覆盖。

3. **固定 target binary 与 macro profile。** 用实际目标的 build
   provenance 绑定源码及本地修改，核对 shipping/non-shipping、平台、
   LLM/custom allocator、debug/validation、command wrappers、layers、
   extensions、CVars 和命令行。源码默认值和 Git HEAD 均不能代替 binary
   身份。候选范围仍限 non-shipping compute wrapper entry，且在
   GraphicsCreateLock 之前；保留原 dispatch、cache handle、flags、
   allocator、pipeline 参数和既有 mixed diagnostic 配置。初始只考虑原
   allocator 已为 null、cache 无 external-sync flag 的 profile；不能通过
   SubmitNullPipelineCache 或关闭 validation 改变对照输入来消除未知。
   对应 `cache-001/002/009/012/014/016`、`cache-open-001/004/006`、
   `owner-012`、`owner-open-007`。

4. **闭合 callback 的实际传递等待与锁序。** 在上述真实 profile 下，
   审 allocator/debug/validation/FWrapLayer 以及日志、ensure、stack-trace
   concrete sinks，列清实际调用、blocking wait、持锁区间、递归和线程
   约束。尤其检查 ComputePipelineLock、cache RWLock、GraphicsCreateLock、
   DriverCallLock、GMemMgrCS、teardown/admission 锁和自身 queue；证明其
   simultaneous snapshot，不拼接先后不共存的持锁/等待。解决或排除
   callback mutable static 的实际并发，真实递归 ReadLock 另行核实。
   owner gate mutex 不跨 backend/callback/drain/join 持有；callback
   递归不能进入同步自等，也不能靠 callback fallback 避开拒绝。
   将未来确定性交错负测放在真实接入边界，并保留可用 sanitizer 的真实
   状态和原资源限制。对应 `cache-010/013/015/016`、
   `cache-open-005/006/007`、`owner-open-005/008`；十个假设图不替代这些证据。

5. **定义真实 closed/failure semantics，再考虑启用。** 明确 owner 已
   closed、stale generation、poison、递归拒绝和 queued cancellation
   如何接入现有 UE 返回/取消/fatal 路径；不能伪造 VkResult 或成功/null
   handle，也不能在无有效 admission 时原线程 fallback。未 commit 的
   decline 没有 backend result/handle；已经 commit 的调用不得静默重试。
   已接受且已经
   commit 的调用必须等 worker 最后访问结束，传播一次真实 result/handle，
   明确非成功非空 handle 的清理责任，完成 consume/publication 后才退出
   owner token。并发 closer 应共享同一真实失败，不能把超时、detach、
   提前释放 owner 或伪造销毁当成功；driver/callback 永不返回时，
   安全 shutdown 也可能无法完成。对应 `owner-open-003/008`、
   `owner-011/018/020/021`；CPU fake decline、failure 和 join 结果只验证模型。

**停止条件：若下一步仍不能提供上述某个真实 gate 的具体代码归属、
实际入口/profile、传递等待证据或真实关闭失败策略，就保持
profile_enabled=false，明确记录阻塞于哪一项；再增加一张 fake graph
不能关闭真实 gate。** 完成这些静态/接入 gates 也不自动授权运行时实验；
GPU A/B/A、TLS/device-loss 根因与 CARLA 产品验收仍无本轮证据，
四个 runtime 边界继续为 false。
