# Bypass 与 Device context 调用图独立局部审查

日期：2026-12-06。任务 `task_1727402df30a` / `ctx_82433206f412`。
两份精确研究报告未发现具体 P1/P2/P3。新增来源支持 Bypass 定义、
default getter 到字段引用、context 分配/别名/删除顺序的局部结论；
不能据此关闭完整 bootstrap、T7/T8/T9、source-to-binary 或真实 runtime。
GPU/CARLA 继续 PAUSED，没有生产/API候选。

## 可成立的结论与条件

### Bypass 与切换边界

RHICommandList.inl:16-34 的完整定义支持报告：
IsImmediate直接读取PersistentState.bImmediate；CAN_TOGGLE关闭时Bypass为false，
开启时求值 `GRHICommandList.Bypass() && IsImmediate()`。
RHICommandList.h:431将宏定义为非shipping且非test；
:5214-5221的executor getter返回latched值，:5272初值为false。
表达式先访问executor，再判断immediate，不能扩写为对non-immediate完全没有global读取。
报告没有作这种扩写，也没有由Development名称认证实际宏。

可靠旧CPP完整缓存的Submit尾部:1254-1295先按FlushRHIThread等待，
在:1276-1283处理Enable/DisableBypass，要求FlushRHIThread并修改latched值，
随后InitializeImmediateContexts。ImmediateFlush:1329-1351会添加相应flags并Submit；
LatchBypass:1457-1512由thread/cvar/separate-RHI-thread条件形成flags，
有变化才调用该flush。这是受条件约束的源级切换顺序，
不证明所有caller无并发/重入、目标配置值或全局bool的任意并发安全。

结合此前已审完整Base EnqueueLambda/ActivatePipelines：
GDynamicRHI非空、需要切换、合法且predicate稳定的immediate bypass分支，
在当前调用线程同步执行lambda；Graphics空slot且immediate状态保持时，
AllowParallelTranslate=false，走default getter。
非immediate、latched=false或宏关闭的合法top路径仍录制；
slot已有值可以跳过getter，不能把调度点认作实际执行阶段。
`bExecuting=true && !Bypass()`虽可机械inline，但不满足ActivatePipelines contract，
不能获得初始化、callback或重入授权。

CPP:667-687的三个translate逻辑目标分别由executor AllowParallel和job bParallel决定；
Translate:877-936可以复用已有context、执行并保存context、删除命令列表。
报告没有把逻辑线程标签或请求目标解释成物理线程实测，
没有将publication前录制推广为publication前实际getter。

### default getter、别名与创建完成点

VulkanRHI.cpp:1652-1655的完整RHIGetDefaultContext返回
`&Device->GetImmediateContext()`；
VulkanDevice.h:452-455的完整callee返回 `*ImmediateContext`。
这两个正文均没有增加拥有引用或阶段/线程/Parent/Construction检查。
报告将它描述为Device拥有对象的raw借用正确，
没有从这两函数缺少检查推出所有外围入口都无保护。

VulkanDevice.cpp:1232-1252与:1335-1348构成具体创建/删除配对：

| 对象 | 创建条件与关系 | 正常删除 |
| --- | --- | --- |
| 主ImmediateContext | GfxQueue上完整new返回后赋值 | worker及独立compute之后delete，再置空 |
| 独立ComputeContext | family不同且async cvar非零，另new具体Immediate类型 | 仅与主指针不同时delete |
| ComputeContext别名 | 其余分支指向主ImmediateContext | 不重复delete，先清Compute指针 |
| CommandContexts workers | RHI thread cvar>1，按worker数创建，借用主ImmediateContext | 逆序delete并Reset数组，先于主context |

VulkanContext.h:34-37的context IsImmediate检查Immediate指针为空，
与command-list persistent bit的方法不同。
独立compute也用具体Immediate类型构造，不因此证明物理线程或compute factory。
RHI/Immediate/Device/Queue为raw字段（:212-215），GetDevice直接返回字段；
没有新增独立owner或generation证明。

完整InitGPU:1101-1286显示：native Device与queues、memory/fence/staging、
renderpass/descriptor/bindless/pipeline对象在主context前；Pipeline InitAndLoad、
defaults、可选raytracing、PostInitGPU仍在其后。
因此1232只建立主字段，不授权在该早期点执行任意context操作。
VulkanRHI.cpp:433-520的构造/析构还包含command manager初始化和immediate
command buffer提交，不能把未完成构造当作任意安全rollback。
本次未执行这些Vulkan调用。

### Device 存活与 context 存活不是同一事实

完整Destroy:1293-1403先ReleasePendingState，再flush；
然后删除workers、独立compute和主context，
最后仍有renderpass/query/pipeline/staging、内存/queues/fence和native销毁。
在:1347-1348删除主context之后，C++ FVulkanDevice对象确实仍继续执行后续代码。
这支持“仅保留Device不够证明借出的context引用仍有效”。
它不是已确认UAF：本轮未证明有实际caller在该区间继续使用借用引用，
也未闭合owner退休、资源drain、worker/callback与最后使用的完整同步条件。

这里还须区分外层RHI的C++ Device指针与FVulkanDevice内部的VkDevice handle。
内部handle在:1401-1402销毁/清空；正常Device析构:254-261据handle判断是否再Destroy。
这个正常配对不使Destroy成为任意partial-init或重复调用的通用清理器：
:1308仍无条件解引用ImmediateContext。

完整Shutdown先PrepareForDestroy，在原flag为true的分支:619-645
清GIsRHIInitialized、做resource/sampler/raytracing尾部并ImmediateFlush，
随后才Device->Destroy/delete/null。
因此flag=false不能单独否定全部合法最后清理，也不许可新的admission。
报告恰当地保留这些区别，没有以flag检查代替返回尾部保护。
WaitUntilIdle:1405-1411的native wait及主context fence刷新并未枚举全部CPU工作；
其中其他contexts的TODO不能充当全量quiescence证明。

### ORIGINAL 与默认关闭 lifecycle 分开

精确505c929已审checker为30513 B /
`29bf230369a6e1d481a75340739e34ec104311a88ee4f78963d872fa602d0370`，
本次只读取/静态AST，不import、运行或生成treatment。
其:148-157验证Construction/Owner/key、Ready、active-step、required bits及实际依赖，
:246的Post包装与:283的Ready赋值在真实PostInitGPU返回之后。
REQUIRED包含Immediate/Post，不要求别名路径具备独立Compute构造，
完成检查仍要求ComputeContext非空。

ORIGINAL void InitGPU没有该Ready状态。
报告没有将提案状态当成原引擎或已经运行的行为，
没有以Device非空替代context存活和完整最小阶段。
合法已接受资源的清理与新工作admission仍必须由既有协议分别处理。

## 尚未知的边

本次完整固定VulkanRHI.cpp、Device.h/.cpp、Context.h均没有
RHIGetCommandContext标识；这只是所选文件内没有定位，
不是全引擎缺失或parallel路径不可达证明。
Context.h也未定位RHISetGPUMask或SetExecutingCommandList；
没有从它们的调用名推断内部保存/清理语义。
公共RHIContext.h正文未读取，未因报告列出stat或余额而扩大授权。

完整registry/subclass/plugin/caller、实际宏/模式/thread predicate、
parallel getter、context setter/最后释放、间接compute factory及最终target
仍未闭合。closure正常保存/析构、GPU-mask scope、Device拥有关系
都不自动提供G/Device/context的全程寿命或无条件安全。

## 精确对象与冻结范围

开始工作区干净，HEAD为
`1709cb08cdcd379a7dd65d0eef64b32fe236c8f7`。
仅用Git对象读取，没有merge作者/root或改旧报告。

| 提交/路径 | Bytes | SHA256 |
| --- | ---: | --- |
| `64bcf68fdc828b7c258ca094d63d22b7494f5c42` / `docs/carla-bypass-context-getters-callgraph-20261205.md` | 18303 | `f965ed3daf8accfc595b0882f9fe0e8438f8cf457d2c17634fd35b4bc6cc5bc2` |
| `ea48a520ea2112f50da0e9b890c0e1752fd5754c` / `docs/carla-device-context-lifetime-callgraph-20261205.md` | 17960 | `914ab970e2ddad3ebfb48d7b542849034c64ace3281651e4f45db3bb68c73ead` |

前者父为f28e98b，后者父为64bcf68，各diff仅新增自己报告。
505c929冻结六文件在505/f28/64/ea各commit的blob相同；
aea/5e1/f28三份旧图在后继对象相同，64报告在ea中不变。
所有报告本地链接对应Git对象存在。旧T9/CPU入口/调用图独审未改。

## 独立读取账

根固定为root ORIGINAL的Engine/Source/Runtime。
先逐组件no-follow stat/open全部六路径，metadata/类型/尺寸匹配既有身份后，
复算 **6905+197847+88265+17895+64358+15355=390625 B**，低于512KiB，
才开始正文读取。各ORIGINAL正文最多完整一次；FD、叶子及祖先前后无漂移。

| 固定Runtime来源 | Bytes | SHA256 | 本次来源 |
| --- | ---: | --- | --- |
| `RHI/Public/RHICommandList.inl` | 6905 | `4ecbdaf1308b5f4b1e4e53a74a688def7876de6ac158790ed001f44359e0a26f` | ORIGINAL一次 |
| `RHI/Public/RHICommandList.h` | 197847 | `0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06` | 前次可靠cache重hash |
| `VulkanRHI/Private/VulkanRHI.cpp` | 88265 | `4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd` | 前次可靠cache重hash |
| `VulkanRHI/Private/VulkanDevice.h` | 17895 | `5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1` | ORIGINAL一次 |
| `VulkanRHI/Private/VulkanDevice.cpp` | 64358 | `1e5fd5522e7ba12eeeac6ad5ea7a13bbe25859756701927a0102e2e0a2eaf3b7` | ORIGINAL一次 |
| `VulkanRHI/Private/VulkanContext.h` | 15355 | `4885b50ff1226fa96965266dc05d2105b10d08339af65fc797cbb23fe796ca26` | ORIGINAL一次 |

cache复用先核对前次ledger SHA
`dafbba09a97837557eca9ce259fa694388c7d20cf4174cf6ef1fb1e7be2fe42e`，
再no-follow重hash所用cache。
RHICommandList.cpp仅使用前次79966 B /
`8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99`
完整cache，未重读ORIGINAL。

本dispatch ORIGINAL **104513 B**，低于1MiB，
累计6905→6905→6905→24800→89158→104513。
既有独审1072197+458394 B历史不变，三任务可计数合为1635104 B；
不将跨任务总和冒充本dispatch读限额或全部历史物理I/O。

本次其他repo/cache正文输入：
两报告两组72526 B、checker两读61026 B、旧cache/ledger368935 B、
analysis.json三读240246 B、完整函数复核cache170518 B、
固定名称定位cache185873 B，合计 **1099124 B**，低于2MiB。
生成源cache470591 B、analysis80082 B另计；
即使保守将这些生成写量也加入仍低于2MiB，不声称是设备物理I/O测量。
首读buffer生成分析段，后续没有再读ORIGINAL正文。

独立ledger为
`/tmp/carla-bypass-device-review-20261206-task172-j0t4xhpn/read-ledger.json`，
SHA256 `176fef37387632229e254c6f62fa4c80068d19595f9158139a7b189491698dfd`。
保留六来源dev/ino/mode/uid/gid/nlink/size/mtime/ctime。
没有读取UE Git HEAD/blob、RHIContext.h、dirtyPipeline或任何其他third_party。

作者原账4716134+195216=4911350 B、5MiB余额331530 B，
以及前一轮4525794+190340=4716134 B均算术一致。
这些仍是作者分项/历史，不由本次独审重置或补成全量物理I/O。

## 实际验证

两份 `git show <commit>:<固定报告>` 和
`git show --format= --check 64bcf68... ea48a520...` 均exit0。
固定Python标准库命令（`python3 -I -B -S -c`）结果：

- 六路径预检、四ORIGINAL读取及旧cache身份：
  `SIX_FIXED_SOURCE_STAT_PASS` / `SIX_SOURCE_AND_REUSED_CACHE_IDENTITIES_PASS`，exit0。
- 三次仅显示生成分析段，均exit0。
- 精确报告身份、parent/diff/frozen-object、链接、checker静态AST及完整函数边界：
  `TWO_REPORT_IDENTITIES_FROZEN_SCOPE_AND_ARITHMETIC_PASS`，exit0。
- 固定cache中的未定位标识检查exit0；四文件RHIGetCommandContext为0匹配，
  Context.h两个setter为0匹配。未用无匹配推断其他来源不存在。

完整选中的Bypass/getter、InitGPU/Destroy/Shutdown、context构造析构及条件分支
经过缓存正文局部审查；函数提取只辅助边界与显示，不解释C++。
本轮无失败命令、无测试方法计数、无native/编译或宏求值。
作者19/25项文本断言仍仅是作者文本检查，未算作独立C++或运行通过。

只新增本报告，不改作者/root/生产/API或已有审查历史；
不扫描目录/include闭包，不自动猜callee。
没有native/UE/compiler/preprocessor/link/Docker/.NET/SDK/NuGet/
CARLA/RPC/driver/GPU、网络安装或系统操作，14/41/82/38保持。
本次研究记录的局部闭合不解除默认关闭、compile block或runtime暂停。
