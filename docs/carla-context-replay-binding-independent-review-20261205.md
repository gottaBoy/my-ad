# Context replay 绑定 native 组合独立审查

日期沿任务文件名为2026-12-05；本次交付处于12月6日工作记录。
任务 `task_4fe73e8262da` / `ctx_8bb98587608f`。
发现一项 P3：测试类的未受限父进程拒绝条件不完整。
未发现所选真实方法组合、删除顺序或CPU部分结论的具体P1/P2。
建议先补该窄拒绝条件，再以 **SOURCE_NATIVE_PARTIAL** 合入；
本轮正式main的受限执行结果有效，不是UE/driver/GPU或完整寿命验收。

## P3：测试类漏检父 CPU、FSIZE 和硬限额

位置：`tests/test_carla_context_replay_binding.py:100-114`。

`setUpClass`只验证affinity数量、AS软值和core软值，
没有检查CPU、FSIZE，也没有验证AS/core的硬值。
因此一个已有2CPU/AS软1GiB/core软0、但CPU和FSIZE无限的共享父解释器，
会越过“run the fixed module entry in its bounded parent”检查，
创建attempt并进入ORIGINAL来源读取。
仅软值受限而硬值无限也能越过该检查。
这不满足本任务“父模块不受限应明确失败”的边界。

独立两个无进程方法分别给出：

```text
affinity={0,1}
AS=(1GiB,1GiB), CORE=(0,0), CPU=(-1,-1), FSIZE=(-1,-1)
以及
AS=(1GiB,-1), CORE=(0,-1), CPU=(35,-1), FSIZE=(64MiB,-1)
```

都调用真实setUpClass，并在mock的read_sources哨兵处退出，
证明确已进入加载阶段。Popen/socket、真实setrlimit/affinity写入均禁止，
mkdtemp也为mock，没有实际目录、ORIGINAL读取或native执行。
**2 methods / 0 skip / 0 failure/error / 0.000s / exit0**表示缺口成功复现，
不是缺口已经修复。

正式`main:266-276`会先用既有limits收紧父进程，native_command还会收紧子进程，
所以该问题没有使本轮正式编译/运行超限，也没有把结果改造成GPU证明。
窄修正应只在测试类加载前检查全部父soft/hard约束：
至多2CPU、AS1GiB、core0、CPU35s、file64MiB，接受更紧继承；
不在共享setUpClass中写/恢复资源，不刷新累计CPU预算。
补两条禁止Popen/source-read的回归即可，不需要重读原源或重跑整个native套件。

## 方法组合审查

候选checker按固定七源完整hash读取后，从buffer提取39定义，
34函数/方法与5类型，另有56B字段片段。测试准备包的39条function_pins逐项与
候选报告标签/大小/SHA一致，所有生成fragment由固定完整source重新提取后逐字节比较。
`verify_package`只读准备副本，没有再次打开ORIGINAL。

完整保留的关键控制流包括：

- base字段、mask、getter/setter、ShouldEmitBreadcrumbs及两层GetPipeline；
- Base EnqueueLambda、分配/链表接入、ActivatePipelines、SwitchPipeline；
- 实际Execute与Translate，包括真实`delete CmdList`；
- 核心EnqueueTranslateTask/Finalize/Submit，包括`delete this`及completion；
- native default/deferred getter、finalize、submit，包括`delete PlatformCmdList`；
- native Begin/End breadcrumb、实际SafePointSubmit及Device字段getter。

ShouldEmitBreadcrumbs仍为137B含末LF /
`e4af36bfd45cd8f9f55965d1f4daaa11968ee67c7f305f67181f284160322c61`。
没有删改setter、非空check、owning delete或为通过而插入reset/restore。
五个负例删除三个owning delete、删除reader check或替换setter均被完整fragment比较拒绝。
这类负例是打包完整性验证，不是C++或真实引擎安全证明。

新固定VulkanCommands.cpp:1022-1047在访问pool前要求Graphics，
随后按active buffer空/submitted/unbegun分支准备并开始buffer。
:1049-1058的native finalize把context放入wrapper，并由真实GetPipeline索引输出；
:1060-1090的submit按immediate/deferred分支调用实际方法和typed leaves，
最后删除wrapper。所选完整方法没有读取ExecutingCmdList。

事件的来源与限制核对：

- reader事件来自真实GetExecutingCommandList中的check指针overload，
  随后真实ShouldEmitBreadcrumbs返回成员；没有按liveness registry阻止本应发生的读取。
  夹具只比较地址，不在command-list析构后调用reader。
- `cmd.destroy`是typed command-list析构事件，由真实Translate的delete触发；
  不是完整UE command-list析构实现。platform、submit、translate事件同理由实际
  owning delete触发相应typed析构。
- command-list销毁后，观测方法只读取仍存活context中的binding值转整数与旧整数比较，
  未解引用删除对象。地址保留不能称为UAF。
- 所选真实native finalize/submit没有新增隐藏reader。
  RequestSubmitCurrentCommands、InternalSubmitActiveCmdBuffer、pool等leaf只记动作；
  其传递实现、validation wrapper及其他consumer仍未知。

## Typed leaves 与未证明项

报告对partial范围的主要披露准确：

1. FRHIComputeCommandList与Base的别名适配，不认证UE继承布局/ABI；
   source Get/static_cast在该模型中的行为不能推广为全target布局验证。
2. iterator沿真实Root/Next；真实Execute循环和lambda析构保留。
   内存、数组、optional及breadcrumb root/null模型是typed替身。
3. task pipe立即inline执行，只记录逻辑目标；不证明真实异步调度、prerequisite、
   fence、并发或实际线程。三个宏/配置分支没有从目标名推导。
4. InitGPU未编入；contexts/Device/buffer状态由fixture提供，
   不认证Ready、bootstrap producer或context创建/销毁全链。
5. All mask模型等于GPU0；check/ensure映射为fixture拒绝sink，
   原始宏及其失败策略不因此完成target认证。CPUPROFILER、dump、旧GPU profiler等
   关闭的consumer没有覆盖。
6. G头和新provider为同一次两TU编译，只验证共享marker指针及当前非backend；
   没有运行admission场景或跨DSO测试，不把RHI lease当CmdList引用。

九正例的两个reader均在`cmd.destroy`之前；
其后依次为binding值观察、native finalize/platform创建、binding值观察、
native submit/platform销毁、completion、submit/translate销毁。
“末次绑定值仍在”和“未观察到reset”只是本例观察，
不能证明未知wrapper不reset、不能确认post-delete解引用，也不授权生产修复。
原默认关闭、compile block及所有acceptance false标志保持。

## 依赖合并与精确身份

起点干净，为旧独审
`385e24e6f1021d9876ed92b1b66ed0385ced8993`。
按授权合入已发布root
`210ffc051c96065c368c6d438b6f92029040c542`，
本地merge为`c648f7b40b808962252e86b1d745d3555637a270`。

合并出现T9测试与learning的add/add冲突，先定位确认root内容精确等于此前已独审
31db8af/21b0de4共享loader修正：测试SHA
`5653dc54c3967ed2bfd81c10f245c56794034ba6b1b153aea89fa764ac732902`，
报告SHA `062530444bd04b6b454f8f26d82ea7a581d19d0d76bb9a03cd2823de31499b72`。
保留旧learning全部正文并追加已审记录、采用已审测试修正解除冲突，
最终两文件与210ffc0逐字节相等；没有覆盖任何独审报告或未提交改动。

随后仅cherry-pick候选a29fe15c为本地
`a61738eea7bd796dd928b28d2a722eee637d99db`，只新增指定四文件。

| 候选文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/check_context_replay_binding.py` | 13701 | `8ffbcfe477c7ba07a022e713af1726be6f48c8a8cb31598db28413268d23730b` |
| `tests/carla_context_replay_binding_fixture.cpp` | 25476 | `b3d853301bca56b9c58249ea27b87bfb187e972396610d2a6ca4968f1a7c5914` |
| `tests/test_carla_context_replay_binding.py` | 13485 | `22ed72df844b8ac1feb188c33db3218683caadf8a1147025ce76e1052f4a8ee2` |
| `docs/carla-context-replay-binding-implementation-20261205.md` | 23976 | `b6117e5acf86a74ac3a2d472cb5f54feb1f330503710d41bbc8da40271ab7f63` |

实际四文件与作者精确候选比较exit0。canonical W21699B /
`8a7dad2dc6b06675e5041a1430ff335f238c4d9c3347b5d5658728b1e9463933`，
provider464B /
`ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e`
均为新pin；G/owner/H也首末匹配。没有放宽hash或修改reset/API。
505c929冻结六文件及八份既有独审报告比较exit0。

## 唯一正式 Native 执行

实际命令：

```sh
env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD -u CARLA_COMPUTE_WORKER_INCLUDE PYTHONDONTWRITEBYTECODE=1 python3 -B -m tests.test_carla_context_replay_binding
```

parent exit0，**7 methods / 0 failure / 0 error / 0 skip /
3.390577017002215s**（unittest显示3.390s）。
仅此一次完整模块；没有运行默认checker或旧完整suite。
audit：`/tmp/carla-context-replay-test-gdn5n6kd`。
正式compile原exit0，3.064313893999497s，stdout/stderr均0B：

```text
/usr/bin/g++ -std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread
-std=c++20 -fno-exceptions -fno-rtti -DCARLA_COMPUTE_SHARED_BACKEND_MARKER=1
-Wno-unused-parameter -I /tmp/carla-context-replay-test-gdn5n6kd
/home/my/orca/workspaces/my-ad/carla-isolated-review/tests/carla_context_replay_binding_fixture.cpp
/tmp/carla-context-replay-test-gdn5n6kd/carla_compute_backend_marker.cpp
-o /tmp/carla-context-replay-test-gdn5n6kd/replay-noexceptions-bd6d03fab6f1
```

末项c++20为保留真实Submit指定初始化，覆盖原BUILD_FLAGS中的c++17；
没有更改提取正文。run结果：

| 场景 | raw exit | 秒 | stdout/stderr B |
| --- | ---: | ---: | --- |
| bypass | 0 | 0.003522461 | 1559/0 |
| immediate-no-emit | 0 | 0.002722442 | 1438/0 |
| deferred-null | 0 | 0.003587742 | 1615/0 |
| deferred-submitted | 0 | 0.002865899 | 1642/0 |
| deferred-unbegun | 0 | 0.002709946 | 1607/0 |
| deferred-begun | 0 | 0.002640618 | 1590/0 |
| immediate | 0 | 0.002600314 | 1562/0 |
| immediate-not-begun | 0 | 0.002699995 | 1524/0 |
| immediate-no-safe-point | 0 | 0.002537642 | 1545/0 |
| unsupported-async | -6/SIGABRT | 0.065193370 | 227/0 |

Graphics合约负例在fake pool动作前abort，未包装为native exit0。
三fixture CLI拒绝各raw2、stderr50B；
三checker CLI拒绝各raw2、stderr127/123/122B，均stdout0。
17个owned调用（1compile+10scenario+6CLI）全部receipt为
owned_children_reaped=true，最终waitpid检查无owned child，无detach、timeout或137。
没有把预期负例、六CLI调用或子场景加成额外产品方法。

parent由正式main调用既有limits，至多2affinityCPU、AS1GiB、core0、
CPU35s/file64MiB；子compile沿用wall45/CPU35/file64MiB，
run wall10/CPU5/file4MiB。软硬均取继承更紧值，不提升预算。
本次未额外实测CPU压力或timeout；P3是其父类拒绝guard不完整，
不是正式main取消这些限制。

独立仅副本审计输出
`INDEPENDENT_PACKAGE_FUNCTION_TABLE_AND_EVENT_REVIEW_PASS`，exit0：
验证全部39条定义、fragment、source、canonical及各stdout/stderr长度/事件，
新增ORIGINAL读取0。
manifest13515B /
`b7b0a8377d249d6fc5b4de78aa3740e8cf60bf75df1b9a9a794e10e744f2b30c`；
本次test-observations SHA
`fe8b2164d8d7d8c1125e1b00e76629a4f4ebdbe0cbfc5fd42e5f31c1ed312965`。
这不将生成manifest的自声明当作额外宿主/原子快照证明。

P3无进程复现的实际入口为清LD环境、`python3 -I -B -S -c`，
导入精确测试模块，mock resource.getrlimit/affinity为发现栏两组值，
mock tempfile.mkdtemp与C.read_sources哨兵，
调用真实ContextReplayBindingTest.setUpClass。
全过程Popen/socket/真实资源写被禁止；两方法按上述哨兵触发断言通过。
完整参数保留在本dispatch tool-call；没有再次编译或读取原源。

## 来源与读取账

ORIGINAL只由本轮正式test process首末读取下列七路径：
每份逐组件no-follow打开、固定size/regular/FD metadata及完整SHA匹配后使用，
末次source/canonical身份比较均true。没有用Git内容替换本机原源。

| Runtime相对路径 | Bytes | SHA256 |
| --- | ---: | --- |
| RHI/Public/RHIContext.h | 34123 | `16ea11b69cb8bd3b5ed12a6a5b347877735a1a260c7b92e9f1694929b9cd3d56` |
| RHI/Public/RHICommandList.h | 197847 | `0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06` |
| RHI/Private/RHICommandList.cpp | 79966 | `8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99` |
| VulkanRHI/Private/VulkanRHI.cpp | 88265 | `4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd` |
| VulkanRHI/Private/VulkanDevice.h | 17895 | `5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1` |
| VulkanRHI/Private/VulkanContext.h | 15355 | `4885b50ff1226fa96965266dc05d2105b10d08339af65fc797cbb23fe796ca26` |
| VulkanRHI/Private/VulkanCommands.cpp | 40780 | `d38daac1209e78bc287735be538d22906e807a1e09865a04dc3e56e11525af64` |

集合474231B，首末合 **948462B**，低于本独审1MiB；
剩余100114B不授予新的source操作，未默认再跑checker。
测试后的审查均用同package/manifest/canonical副本或仓库文本，
不按case循环开ORIGINAL。

作者旧4979596B及native阶段1937704B/累计6917300B保留，
按本次监督任务统一账加入948462B后为 **7865762B**，
低于8MiB=8388608B，余522846B，不扩生产14/41/82/38/120s。
本独审者较早任务读取历史继续保持各原报告口径，
没有把监督账回填作者2MiB任务或宣称恢复更早UNKNOWN物理I/O。
unique仅新独审报告从66至67；旧2828276B+新源40780B+三代码52662B+
作者报告23976B+本报告仍小于文本4MiB。

作者首轮TOptional编译raw1、7817B诊断及其未封存旧fixture身份限制保留；
作者后续7/3.382609804s与本次7/3.390577017s重叠，分别记账。
本次依赖merge冲突和无进程P3复现也已如实记录，
没有把工具失败改写成候选native失败，或靠重跑整套抹掉结果。

## 结论

真实片段+typed leaves的CPU组合证据可保留为SOURCE_NATIVE_PARTIAL；
建议作者补P3父限额拒绝guard后再由root集成。修正不应改原源、
放宽pin、加入liveness/reset/API或重开读取/CPU预算。

完整UE宏、ABI/PCH/DSO、实际线程调度、validation wrappers、
RequestSubmitCurrentCommands/InternalSubmitActiveCmdBuffer及pool传递consumer、
全生命周期和pre-publication compute factory仍OPEN。
未运行UE编译链接/UBT/.NET、Docker/socket、CARLA/RPC/driver/GPU、
package安装下载、真实P/F或production capture；未读dirtyPipeline、E5/catalog
或七源之外的引擎来源。只新增本报告，不push、不改候选/生产/Makefile。
