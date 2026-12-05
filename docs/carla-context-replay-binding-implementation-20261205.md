# Context replay 绑定 CPU 组合探针

日期：2026-12-05，Track B，本机任务 `task_e126f4cdc9d5` /
dispatch `ctx_5d619be0f407`。结论为 **SOURCE_NATIVE_PARTIAL**：
固定源码的完整选中方法已经在受限、无异常/无 RTTI 的 CPU 夹具中组合执行，
7 个测试方法通过，0 failure / 0 error / 0 skip。
所选两次 breadcrumb reader 都发生在 command-list 析构之前；Translate 删除
command list 后，context 仍保存其绑定值，Finalize 后也未观察到 reset/restore。
仅保存地址不证明 UAF；本探针不解引用已删除 command list，也未发现可据此要求
修改生产 API 的确切 post-delete consumer。

## 基线与交付范围

开始时工作区干净，按授权安全合入 root
`a5fdb6295b5d97a10fb5062a0234572887091a2d`，没有冲突。
新代码依赖的 merge 是 `64e985266c0d6062c43f7c944a3bf6707262f628`，
父提交为 `3c19966` 与 `a5fdb62`，不是旧 W cohort。
只新增下列四个交付；不改 Makefile、总 TODO、overlay、生产 API 或原源：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| scripts/carla/check_context_replay_binding.py | 13701 | `8ffbcfe477c7ba07a022e713af1726be6f48c8a8cb31598db28413268d23730b` |
| tests/carla_context_replay_binding_fixture.cpp | 25476 | `b3d853301bca56b9c58249ea27b87bfb187e972396610d2a6ca4968f1a7c5914` |
| tests/test_carla_context_replay_binding.py | 13485 | `22ed72df844b8ac1feb188c33db3218683caadf8a1147025ce76e1052f4a8ee2` |
| docs/carla-context-replay-binding-implementation-20261205.md | 最终交付回执记录 | 自身完整 SHA 在提交后回执记录，避免自引用 |

冻结 `505c929` 六文件、原 ledger 与 aea/5e1/f28/64bc/ea48/3c19966
研究报告保持原字节。root main 未被本 worker 修改。
旧记录、历史 ENOENT 和早期 UNKNOWN 重复 I/O 不重写。

## 固定来源与保全

ORIGINAL 根固定为
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`。
下表路径统一加 `Engine/Source/Runtime/` 前缀，元组为
`[dev,ino,size,mtime_ns,ctime_ns]`。唯一新增来源是 VulkanCommands.cpp；
其他六源已在冻结集合中。每个 package/test process 只首读整个固定 source set，
结束再完整核验一次，不按 case 重开原源。

| 来源 | Bytes / SHA256 | 首末一致 metadata |
| --- | --- | --- |
| RHI/Public/RHIContext.h | 34123 / `16ea11b69cb8bd3b5ed12a6a5b347877735a1a260c7b92e9f1694929b9cd3d56` | `[66306,8390294,34123,1789280036093931053,1789280036093931053]` |
| RHI/Public/RHICommandList.h | 197847 / `0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06` | `[66306,8390291,197847,1789280036093931053,1789280036093931053]` |
| RHI/Private/RHICommandList.cpp | 79966 / `8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99` | `[66306,8390252,79966,1789280036091512591,1789280036091512591]` |
| VulkanRHI/Private/VulkanRHI.cpp | 88265 / `4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd` | `[66306,8393775,88265,1790831566907249649,1790831566907249649]` |
| VulkanRHI/Private/VulkanDevice.h | 17895 / `5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1` | `[66306,8393753,17895,1789280036209637749,1789280036209637749]` |
| VulkanRHI/Private/VulkanContext.h | 15355 / `4885b50ff1226fa96965266dc05d2105b10d08339af65fc797cbb23fe796ca26` | `[66306,8393748,15355,1789280036209637749,1789280036209637749]` |
| VulkanRHI/Private/VulkanCommands.cpp | 40780 / `d38daac1209e78bc287735be538d22906e807a1e09865a04dc3e56e11525af64` | `[66306,8393746,40780,1790476111835859452,1790476111835859452]` |

先逐组件 no-follow/stat，目录用 O_DIRECTORY/O_NOFOLLOW，末项
O_NOFOLLOW/O_NONBLOCK，fstat 确认 regular、固定 size 后才读正文；
读取前后 fd metadata、完整 bytes/SHA 必须一致。大小异常在正文读取前拒绝。
新源 discovery receipt 为 `/tmp/carla-context-replay-discovery-20261205.json`，
逐组件类型/metadata、首末身份和 `1010-1090` 语义范围均保存其中。
新源与 root 给定 SHA 相同；root 定位的 UE
`5502950e1644fc3863fbd7274150d36c7ff3523c` blob 是
`9fbd2c3fecf97c54d0891f2d907294cec10574a8`。
本阶段 **Git blob 正文读取为 0 B**，没有把 root 的定位冒称本机重新逐字节比较，
也没有用 Git 版替换 ORIGINAL。

CLI 默认仅核对并临时复制 source/canonical、提取、再次验证原源，输出
SOURCE_PACKAGE_ONLY；不执行 native、不 apply patch。
它没有任意 source-root、command、backend 参数。
只复用 `check_compute_entry_patch.raw_method/raw_class` 的纯平衡提取 helper
及 canonical 读取 helper，没有执行会扫描其他原源的旧完整 checker。

## 编译的真实定义

共选中 **39 个定义：34 个函数/方法 + 5 个类型**，另含一个 56 B 私有字段片段。
每个定义完整保留原方法壳/控制流及尾部，只在末尾统一附一个 LF；
未切掉持有、delete、reset 或 reader。拼接 fragments 与从固定完整 buffers
重新提取的 bytes 必须完全相同。下表标签对应 checker 的 `function_pins`；
路径缩写 C=RHIContext.h、H=RHICommandList.h、R=RHICommandList.cpp、
V=VulkanRHI.cpp、D=VulkanDevice.h、X=VulkanContext.h、
N=VulkanCommands.cpp，完整路径见上表。

| 标签 / 源行 | Bytes | SHA256 |
| --- | ---: | --- |
| context_pipeline C:241 | 85 | `baa6e6ccc5867b1422837730c34106ec3b5afdea8e8327a9eaf035db618e60b7` |
| mask C:366 | 97 | `766d9f7b64dce63428314667149fcfad2bd86abe1d1a1250cdbf4dff596271d0` |
| reader C:502 | 115 | `f51f64f6e7f2c32e69b4805527a87f909e240513cc72a1efdd195335e7aeb25c` |
| setter C:509 | 108 | `9a6fdde4dfecbd9235772d0fecb4833db6198220f6d9a8c231e6163d2f204c1b` |
| graphics_pipeline C:603 | 90 | `f5aa643fb5a8f8a25357905a01c7df32dbc930e8aac5e816ef230080d1b04db9` |
| should_emit H:1442 | 137 | `e4af36bfd45cd8f9f55965d1f4daaa11968ee67c7f305f67181f284160322c61` |
| command_base H:354 | 130 | `f11db87e7e08e385030b34ee33633b9a9d2be8b3722548bd47dc91086c9ae47d` |
| lambda_command H:360 | 563 | `c8e8d8dc5ffd96b339e4cbc04b5a5d1e1660eb4151d1ce4fbcc263dfe0a248c2` |
| parallel H:461 | 1048 | `78031360eefabd365c3efec8e70d38bb426e1088a6a76357e11df72bce527c1b` |
| allocate H:565 | 374 | `78fb7997bb893972f090c31dc87597bdac94abeb692a656fd6b325cfaee11b3b` |
| allocate_typed H:576 | 118 | `afc30990378110c71e187038d7de37359921e3310307fe12a6d674205af48cad` |
| enqueue_named H:582 | 287 | `10b44938160be097da0bccf7d3f9435df6eb512d3f2531f97e6ebd4f0040602c` |
| enqueue H:595 | 184 | `7adc8b639d5b71f934ad95aeef901e6c578d2e857dba4575559f0619ad13387e` |
| is_executing H:646 | 65 | `b062bd1750afdb888c4d2ba666e913e73c1be17f21a4a77f289be21133a54adf` |
| bottom H:651 | 83 | `7e868ff16bfee53f877a09deda2609116063a9ac64b7dec85ba8781769276281` |
| top H:656 | 72 | `0bba76cd5562655933c54f5a36fdacc9cf41be3813c141e1709e16e6380c6c4c` |
| breadcrumb_begin H:3171 | 978 | `80ffe53f00bc2333f6211326219f2a8d10da17da89c55c3edac827ce5e527fb3` |
| breadcrumb_end H:3198 | 1045 | `b6131236a69fcc396d550de495f8474ff6f44589c1946b5d435fa071525dfb82` |
| compute_view H:2618 | 141 | `43965aeaee722e2b35f8c45c2c54c368780255ebb20881f524bb16fde2880247` |
| pipeline_command H:1304 | 150 | `f7eace234fb3c9f34624910b37b633fe4d5ff4a9547a6c0dfa1dcab2f1f77b8d` |
| context_immediate X:34 | 70 | `6d46d5b7b7294255b60f0144657125acfe15dfde6048d168cb833bd4e174c5a8` |
| command_buffer_manager X:131 | 100 | `04d083fa92d813866a03db26ca19237b93f655e6f7a390041da74fb35390c8b0` |
| safe_point X:261 | 179 | `25cd088a367fdf704d093b94ab0fcb1c8434ff62565504f08087f6748ce8196e` |
| immediate_context D:452 | 93 | `69d626192d0679c50cfc6817f4ac628a55bc7f70a6bf549cfdb6db0c76f0ae71` |
| platform_command N:1011 | 122 | `5beca431436e9b0326aec843442bb4ce8273d91a9b2be61adb5ef0382df10dc4` |
| platform_traits N:1016 | 121 | `8b45b157c6bfe57eac9dec798e774f3f249d4571e4ba9e990ad95029562af1d2` |
| switch R:392 | 330 | `334ea79cbbb277d88ebd2f5e268203a152046856791bbbd0b9cdd0b544749d43` |
| activate R:237 | 4780 | `aa76384fca5b69573b9ad006240c07107e80c34976cde9b6f94ed9d6d6fb53bd` |
| execute R:400 | 873 | `371da7fbf4d7c492078ce513730aa6f032a37798d85839ae31d0a8581392cc57` |
| translate R:877 | 1938 | `e57b9bea1f87cda2216cd1caa3fbabe591f22c76d8aba18c97884af135771e1a` |
| enqueue_translate R:667 | 647 | `7fdb910b8c77c5a76f12dd8abd433cb84e7fbda378c734b63cd7f47be3f5822e` |
| finalize R:938 | 1195 | `b1137872cf01e8e362f802af8f8b63e5cb7aec64961e0deb87bde303ae62b4fb` |
| submit R:987 | 2834 | `e4b829984d0c07d73846ecb96ab07f8b48061d39e30e05629ae01889e0dbcf59` |
| default_context V:1652 | 106 | `76209cdaf589b1cf41f2aa777563317eb36a29fdfa3c13ba82105647fc7a59d5` |
| native_begin V:1260 | 1557 | `1f19959a0de835eb5969dff6c15a88353036a9326e1327a4507b7c6008afe6e8` |
| native_end V:1319 | 912 | `561b21ad4f1027906fed3bab27c0470e5a4e5386fcd7ac5e50b6a79b8721f3b2` |
| get_context N:1022 | 816 | `c1ce8ee96baca13b376a7034f2b78e4be5bb7e0fe231e7edc65ca20837fb91ee` |
| native_finalize N:1049 | 407 | `b6bc19f4673a6dbb6787aa6bf94d90bc61085fb71976a2914e4ebdd1a06e794d` |
| native_submit N:1060 | 1008 | `ca601c88d6db034cda5834ccd5205008cedb1e54bb651f0e83c0d766c3f78237` |

ShouldEmitBreadcrumbs 的独立 pin 固定为含 LF 的 137 B，补齐旧 capstone
未提取完整函数壳的局限。字段片段 SHA 是
`9fb22a95432655ee0babf29f8c30cb5907e6967d53eb3cd2c8de98b8a1cff181`。
完整函数/fragment/canonical manifest 保存于
`/tmp/carla-context-replay-test-459x42hd/source-manifest.json`，
13515 B / SHA `b7b0a8377d249d6fc5b4de78aa3740e8cf60bf75df1b9a9a794e10e744f2b30c`。
主要 out-of-line 拼接 `replay_bodies.inc` 为 17403 B /
`1ccafaa50f974baba7b6b9b6b63046eea972601d84057e9ef487dd9e63651ac1`。

## 已审 canonical 依赖

| 输入 | Bytes | SHA256 |
| --- | ---: | --- |
| carla_parent_admission.h | 26481 | `0f82d7589003c9fe8546a5ee4d27d1aec1ec96deee644abe09bf3b2b0b2c9717` |
| carla_compute_worker.h | 21699 | `8a7dad2dc6b06675e5041a1430ff335f238c4d9c3347b5d5658728b1e9463933` |
| carla_compute_backend_marker.cpp | 464 | `ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e` |
| carla_owner_admission.h | 19128 | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |
| carla_ue_compute_context.h | 7051 | `86a99e40c201eb67a1a147250a63fc14b4969c14b1a8a6cdd0f12a1c9b4b0023` |

G 头实际 include，provider CPP 为第二 TU，consumer/provider 统一
`CARLA_COMPUTE_SHARED_BACKEND_MARKER=1`。
夹具只核对 backend marker 指针一致和当前不在 backend；
未执行 G/owner admission 场景，没有把 owner lease 当 CmdList 引用，
也没有用此次两 TU 编译宣称跨 DSO 证明。
输入完整复制到临时 package，测试末 canonical bytes/SHA 相同。

## 真实控制流与 typed leaves

实际组合从 SwitchPipeline/EnqueueLambda/ActivatePipelines 的原方法进入，
使用原 setter、getter、ShouldEmitBreadcrumbs、Begin/End breadcrumb lambda，
经真实 Execute 的 ExecuteAndDestruct 和真实 Translate 的 `delete CmdList`。
随后真实核心 Finalize 调 native RHIFinalizeContext，真实核心 Submit 调
native RHISubmitCommandLists；原 `delete PlatformCmdList`、`delete this` 全部执行。
夹具记录 command-list、platform wrapper、submit state、translate state
各一次析构，以及 completion dispatch。

新增来源将旧 frontier 缩小为具体方法：

1. VulkanCommands.cpp:1022 的 GetCommandContext 在访问 Device/pool 前
   check Graphics，取得 deferred context；active buffer 为空或 submitted 时
   Prepare，新 buffer 未 begun 时 Begin，然后返回 context。
2. :1049 Finalize 保存 context 到新 platform wrapper，以实际 GetPipeline
   常量方法索引 Output。它不调用 GetExecutingCommandList。
3. :1060 Submit 的 immediate 分支 RequestSubmitCurrentCommands，
   按 active/begun/outside 条件调用实际 SafePointSubmit，最后 RefreshFenceStatus；
   deferred 分支检查 upload/render pass，SubmitActiveCmdBuffer 并 ReleaseDeferredContext；
   两分支均删除 wrapper。所选完整方法本身没有 post-delete CmdList reader。

未读取的引擎类型、调度、trace、native device/buffer 操作由有名 typed leaves
代替，源码方法正文不变。下面这些限制是验收条件：

- FRHIComputeCommandList/interface view 在夹具中与 Base 别名，供原 Get/static_cast
  方法编译；不证明 UE 实际继承布局、ABI 或所有 wrapper 接收者。
- iterator leaf 沿真实 Root/Next 行走；真实 Execute 循环、真实泛型 lambda
  析构保留。未提取不在七源内的真实 iterator 实现。
- task pipe 立即 inline 执行，只记录选中的 thread enum；不证明真实线程、
  task prerequisite、fence、异步竞争或真实调度可达性。
- breadcrumb leaf 只支持本例单 root/null 图；allocator 引用用 shared ownership
  模型代替。trace/profiler 被选宏关闭，不声称覆盖其 consumer。
- context/Device/native buffer 初态由夹具提供，没编入 InitGPU，不证明初始化成功、
  Ready 阶段或 bootstrap compute factory。Bypass 模式由固定输入选择，其 Base
  adapter 使用先前已审表达式；不把该 shim 当新增真实 Bypass 提取证明。
- RequestSubmitCurrentCommands、InternalSubmitActiveCmdBuffer、pool acquire/release
  等叶子只记录动作，不捏造隐藏 reader。它们的传递调用尾部仍待源证据。
- 原 reader 中 check 的指针 overload 记录绑定地址，不增加 liveness/admission guard。
  cmd 析构后只把仍存活 context 中的绑定值转成整数比较，绝不解引用旧 CmdList。
  未观察到 reset 不能排除未知 wrapper/callee 会修改绑定。

固定宏：WITH_RHI_BREADCRUMBS=1、WITH_ADDITIONAL_CRASH_CONTEXTS=0、
CPUPROFILERTRACE_ENABLED=0、RHI_NEW_GPU_PROFILER=1、
VULKAN_ENABLE_DRAW_MARKERS=1、VULKAN_ENABLE_DUMP_LAYER=0、
VULKAN_SUPPORTS_GPU_CRASH_DUMPS=0、WITH_MGPU=0、DO_CHECK=1。
All mask 叶子为 GPU0；所有宏对应的实际 UE target 值仍 OPEN。

## 实际执行与失败历史

默认 checker 命令 `python3 -B scripts/carla/check_context_replay_binding.py`
exit 0，结果 SOURCE_PACKAGE_ONLY，保存到
`/tmp/carla-context-replay-package-cli-20261205.json`；
package 为 `/tmp/carla-context-replay-package-bahpkirz`。
该步没有 native 执行，七源集合 474231 B，首末共 948462 ORIGINAL B。

开发阶段第一次编译 **raw exit 1**，耗时 1.383942813 s，stdout 0 B、
stderr 7817 B。错误为夹具 TOptional 继承 std::optional 赋值操作引起的
operator= 歧义；没有把它归因 UE、OOM 或覆盖失败记录。
修正仅在 typed TOptional leaf，改为显式 emplace 赋值，不改变任何提取正文。
失败 receipt `/tmp/carla-context-replay-package-bahpkirz/compile-a7ccc42b42e1.json`
及同前缀 stdout/stderr 保留；外层异常输出亦保存在
`/tmp/carla-context-replay-devcompile-20261205.stderr`。
首次失败的旧 fixture 未另存完整 snapshot/hash，不能回填其精确身份。

修正后的开发编译 raw exit 0，3.072165158 s，stdout/stderr 均 0 B；
receipt `compile-f45bf1207c87.json`。同 package 的开发 immediate run
raw exit 0，0.003781649 s，stdout 1562 B、stderr 0 B，
观察保存在 `/tmp/carla-context-replay-devrun-20261205.json`。
这些开发步骤均使用准备好的副本，不再读 ORIGINAL，不是以重试抹去前一失败。

正式命令在清除 LD 注入环境后独立执行：

```sh
python3 -B -m tests.test_carla_context_replay_binding
```

parent raw exit 0；**7 methods / 0 failures / 0 errors / 0 skip**，
3.382609804 s。stdout/stderr 保存为
`/tmp/carla-context-replay-unittest-20261205.stdout` 和 `.stderr`。
该独立入口限制自己的 parent，import 不改变共享 unittest 环境/资源；
class 在未受限 parent 中会失败，不静默放宽限额。

编译器为 `/usr/bin/g++`，已记录版本
`g++ (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0`。
正式完整编译 argv 为：

```text
/usr/bin/g++ -std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread
  -std=c++20 -fno-exceptions -fno-rtti
  -DCARLA_COMPUTE_SHARED_BACKEND_MARKER=1 -Wno-unused-parameter
  -I /tmp/carla-context-replay-test-459x42hd
  /home/my/orca/workspaces/my-ad/carla-ue-compile-plan/tests/carla_context_replay_binding_fixture.cpp
  /tmp/carla-context-replay-test-459x42hd/carla_compute_backend_marker.cpp
  -o /tmp/carla-context-replay-test-459x42hd/replay-noexceptions-c063822d50cb
```

末项 std=c++20 覆盖既有 BUILD_FLAGS 的 c++17，原因是保留实际核心 Submit
的 designated initializer。正式编译 raw exit 0，3.056109646 s，
stdout/stderr 0 B。复用已有 native_command，没有新造通用执行器。
最多 2 affinity CPU、AS 1 GiB、core 0；compile wall 45 s / CPU 35 s /
FSIZE 64 MiB；run wall 10 s / CPU 5 s / FSIZE 4 MiB，保留更紧继承值。
LD_LIBRARY_PATH/LD_DEBUG/LD_DEBUG_OUTPUT/LD_AUDIT/LD_PRELOAD 与 include
注入环境清除，子进程环境由既有 helper 限制。

正式运行逐项记录如下；全部 stderr 为 0 B（CLI 拒绝另见下一段）：

| 场景 | raw exit | 秒 | stdout B | 关键分支 |
| --- | ---: | ---: | ---: | --- |
| immediate | 0 | 0.002909421 | 1562 | safe-point internal submit 1，pool release 0 |
| immediate-no-emit | 0 | 0.002779804 | 1438 | reader 仍 2，marker begin/end 均 0 |
| immediate-not-begun | 0 | 0.002544331 | 1524 | internal submit 0 |
| immediate-no-safe-point | 0 | 0.002476139 | 1545 | internal submit 0 |
| bypass | 0 | 0.003622336 | 1559 | reader 先于 Execute 的 breadcrumb walk-in |
| deferred-null | 0 | 0.003824625 | 1615 | Prepare 1 / Begin 1 / pool release 1 |
| deferred-submitted | 0 | 0.003008013 | 1642 | Prepare 1 / Begin 1 / pool release 1 |
| deferred-unbegun | 0 | 0.002763852 | 1607 | Prepare 0 / Begin 1 / pool release 1 |
| deferred-begun | 0 | 0.003329439 | 1590 | Prepare 0 / Begin 0 / pool release 1 |
| unsupported-async | **-6 (SIGABRT)** | 0.061390494 | 227 | 原 Graphics check，在 fake pool 访问前终止，fake_leaf_events=0 |

最后一例是原源合约的预期负例，不是 skip 或被包装成 exit 0 的 native run。
另六次固定 CLI 拒绝均 raw exit 2：fixture 缺参数/unknown/extra；
checker --source-root/--command/--backend。
五个片段负例分别移除 delete CmdList、delete PlatformCmdList、delete this、
reader 非空 check 或替换 setter 赋值，均被完整提取字节比较拒绝。
这些负例是 source packaging 检查，不当作 C++ 求值或 UE 成功证明。

九个正向场景都观察到两个 reader 在 cmd.destroy 之前，随后顺序为：

```text
cmd.destroy -> binding-value observation -> native finalize/platform.create
  -> binding-value observation -> native submit -> platform.destroy
  -> completion.dispatch -> submit.destroy -> translate.destroy
```

native submit 具体访问 buffer、Device label/pool 等 fake leaves 的事件完整保存在
各场景 `.stdout`。没有添加原源没有的 reset/restore 或额外 CmdList 引用。
正式 audit 为 `/tmp/carla-context-replay-test-459x42hd/test-observations.json`，
11206 B / SHA `f676378cf1a5be0a381bc4b8761a68aba927f6e266851ef7b9961246e90b09ee`；
方法计数见同目录 `unittest-result.json`。
原源/canonical 保全均 true，每个 compile/run 的 owned_children_reaped 均 true，
最终 waitpid 检查无 owned child。没有 timeout、137 或未回收进程；
未触发的 timeout 路径只记录异常/时间/回收，不承诺保存 TimeoutExpired 部分输出。

## 读取账与历史边界

| 口径 | 实际值 |
| --- | ---: |
| 旧显式 ORIGINAL 累计 | 4979596 B |
| 新源首次 discovery | 40780 B |
| 默认 checker source set 首末 | 948462 B |
| 正式测试 source set 首末 | 948462 B |
| 本阶段 ORIGINAL 合计 | **1937704 B** |
| 新显式 ORIGINAL 累计 | **6917300 B** |
| 本阶段 2 MiB 额度剩余 | **159448 B** |
| 本任务累计上限 | 7076748 B，不借 8 MiB 总上限扩用余额 |
| 本阶段 Git 正文 | 0 B |
| 新 source set 去重 bytes | 474231 B，其中只新增 VulkanCommands.cpp 40780 B |
| unique 计数 | 旧 61 + 新源 1 + 新交付 4 = **66** |
| unique bytes | 旧 2828276 + 40780 + 三代码 52662 + 本报告最终 bytes；仍小于 4 MiB |

不再运行默认 checker 或正式 suite，因为任一次再次首末读 948462 B 都会超过
本阶段剩余额度。开发编译、场景运行、后续静态检查都用已准备的副本/manifest/
repo 文件，没有再开 ORIGINAL。原源累计不因新 dispatch、临时 package 或 case 重置。

另作明确披露：设计时查看了先前可靠缓存的 RHICommandList.inl `71-120`
作为 iterator 参考（整个旧文件 6905 B），它不属于此次七个编译输入，
没有打开其 ORIGINAL，也没有提取/编译它的真实 iterator 方法。
还在固定旧缓存中以 rg/sed 定点查看过已审源；这些重复 cache I/O
未逐次完整计量，不能宣称此次所有语义参考仅限七源，或用已知 ORIGINAL
计数冒充所有物理读 I/O。repo canonical/reference 与派生 JSON/临时副本读取
分别属于非 ORIGINAL；当前完整物理 I/O 未测量。
旧历史重复 I/O UNKNOWN 继续 UNKNOWN；历史账缺口没有借本轮读取补成旧证据。

## 局部验收与后续

| 验收项 | 结果 |
| --- | --- |
| 固定 source setter/reader/Execute/Translate/native finalize-submit 的完整方法 CPU 组合 | PASS，限定宏和 typed leaves |
| 合法 replay reader 与四类 owning 删除尾部事件 | PASS，reader 均在 command-list 析构前 |
| retention/reset 与实际 consumer 结论 | 绑定值保留；所选完整方法无 reset；未确认 post-delete 解引用 |
| UE ABI/wrapper/线程/完整生命周期/bootstrap producer/DSO/driver/GPU | OPEN，输出 acceptance 标记均 false |

下一步仅三项：

1. 独审本次四文件及 source/fragment pins，核对 typed leaves 没有改变关键控制流；
   root 审后接线，worker 不改总 TODO/Makefile。
2. 若要验收 native submit 的传递寿命，先精确定位
   FVulkanCommandListContext::RequestSubmitCurrentCommands /
   InternalSubmitActiveCmdBuffer 的真实正文及实际 caller，核对是否消费当前绑定；
   当前 fake leaf 不提供这一证明，也不凭保留值先改 API。
3. 如目标最终 UE cohort 可用，再验证实际宏、validation wrapper、调度与 ABI；
   当前没有确切 pre-publication compute factory，不能先扩 Construction/Parent、
   新 TLS/global bool 或放宽 owner/退役协议。

本任务未做 UE compile/preprocess/link/UBT、driver/GPU/runtime、Docker/.NET、
SDK/NuGet/网络安装、socket/CARLA/RPC，未触碰 dirty Pipeline、旧 build003/E5/
catalog/registry。生产 14/41/82/38 边界不变，整体目标 OPEN/PAUSED。

交付前静态检查与最终 commit/file identity 由下述收尾记录和 worker_done 回执固定；
这份 native partial 结果不替代独审或真实 UE 验收。

## 收尾静态记录

以下检查均实际 exit 0，没有新 ORIGINAL 或 native 执行：

- `python3 -B -c` 用 AST parser 检查两个新 Python 文件，并解析已有 JSON，
  核对报告含全部 39 definition/source/canonical/code SHA、source set 总量、
  9 正向/6 CLI 拒绝/1 SIGABRT 及保全/回收标志，输出 `STATIC_PASS`。
- `python3 -B -c` 导入新 checker，仅调用 `verify_package` 验证正式 audit 目录
  中保存的七源、完整 fragments、canonical 副本，输出 `PACKAGE_COPY_PASS`。
- `git diff --exit-code 505c929 --` 后列冻结六文件，exit 0。
- `git diff --exit-code 3c19966 --` 后列六份既有 callgraph/capstone 报告，exit 0。
- `git diff --check` 与 `git diff --cached --check` 均 exit 0，默认策略无排除或 waiver。
- staged status 只有上列四个新增文件；提交后 `git show --format= --check HEAD`、
  clean status、四文件最终 bytes/SHA 另在 worker_done 交接回执固定。
