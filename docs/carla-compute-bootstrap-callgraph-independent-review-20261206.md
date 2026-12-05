# Compute bootstrap 调用图独立局部审查

日期：2026-12-06。任务 `task_80eb65ba1e6f` / `ctx_790a692e6690`，
本机 `carla-isolated-review`。未发现这份文档存在需要阻止交付的具体 P1/P2/P3。
正常 Launch 的选定 eager 链、两个 archive dispatch 和有条件的 deferred cleanup
描述得到所引源码支持。此结论仅限下述分支，不能关闭 T7/T8、bootstrap 全图、
最终宏/ABI/DSO、编译链接或运行验收；GPU/CARLA 继续 PAUSED。

## 结论成立的条件与反例边界

### 正常 Launch 与 publication

报告第13-20、28-51行的局部顺序成立：

1. ORIGINAL `Launch/Private/LaunchEngineLoop.cpp:3289` 调用 RHIInit，
   返回后才按 cooked-data 条件调用 code library 初始化；`:3405-3409`
   在 AllowGlobalShaderLoad 为真时调用 CompileGlobalShaderMap(false)。
   bool 重载经 ShaderCompiler.cpp:5274-5276、:5268-5272 转到带 Platform 的实现。
2. `RHI/Private/DynamicRHI.cpp:275-322` 的首次非 NullRHI 创建分支先创建对象、
   调用 Init 并检查 GIsRHIInitialized。已审 G 补丁在该检查后插入 publish；
   lifecycle checker 的 `propose` 第302-312行将 Init 改为显式 Construction
   初始化，并在同一位置把旧 publish 改为 `CarlaConstruction->publish()`。
   初始化 helper 第344-357行还要求实际初始化完成才将其阶段置 Ready。
   这支持“该成功 treatment 分支返回后再进入选定 eager caller”。
3. canonical G 的 Construction::publish 第216-227、242-248行验证有效
   Construction，并由 Constructing 转为 Open；它自己不宣布 Device 阶段成功。
   因而这里需要 lifecycle 成功条件，不能只凭一个 publish 字符串推出就绪。
4. ShaderCompiler.cpp:5093 的新建 map 分支中，加载/VerifyGlobalShaders 之后，
   `:5247-5249` 仅在 GCreateShadersOnLoad 且平台等于 GMaxRHIShaderPlatform
   时调用 FGlobalShaderMap::BeginCreateAllShaders。
   GlobalShader.cpp:613-619 再逐 section 调用 Resource 方法。
5. 两个直接 PostInitRHI/InitRenderingThread 点在 Launch 的
   `PLATFORM_SUPPORTS_EARLY_MOVIE_PLAYBACK` 分支 :3432-3439 及其互补分支
   :3901-3908，均在上述直接 eager 调用点之后。

以下是实际检查过的旁支，不能从上面顺序删除：

- `DynamicRHI.cpp:275` 在 GDynamicRHI 已存在时跳过创建/Init/新增 publish 所在块。
  RHIInit “返回了”本身不构成通用 publication 证明。报告限定了对应创建成功分支，
  本审查也不为预先存在的 RHI 补造 publication。
- 不可渲染的 InitNullRHI 与创建失败后的 NullRHI fallback 是另一路；
  已审 G 明确不接管 NullRHI。它们不因正常分支的论证获得 Parent 权限。
- ShaderCompiler.cpp:5060-5068 的 server-only / 不渲染且非 commandlet 会提前返回。
  ODSC 路径 :5083-5090 若已经提供 map，或原 map 已存在，也可跳过 :5093 的块。
  GCreateShadersOnLoad 源默认值0及其 cvar（:510-515）不能当作实际配置值。
- 无 cooked cache 且不允许编译时，:5223-5242 请求退出/报 fatal；
  不是继续获得有效 shader 的成功路径。:5252-5259 的 recursive shader 队列
  有另一组条件，不能被缩写成 GCreateShadersOnLoad 的无条件一部分。
- 启动点之前仍有模块、HMD、delegate 等调用。两个直接启动线程点的位置不证明
  所有模块均未提前启动线程。缓存中还可见 ShaderCompiler.cpp:4208、:5311、
  :5437 的其他 CompileGlobalShaderMap 调用；本次不为其全部 caller 排序。

这些旁支没有反驳报告已经限定的正常创建链，但阻止将它扩大为“所有 compute
producer 均在 publication 后”。因此对这条链不新增 Construction 签名有依据，
对真正 pre-publication caller 是否需要显式传播仍保持 OPEN。

### 两个具体 archive dispatch

报告第83-106行的虚调用链得到类声明与完整方法正文支持：

- SharedCode 的 CreateRHIShaderOrCrash（ShaderCodeLibrary.cpp:1370-1388）
  映射索引，调用 LibraryInstance::GetOrCreateShader，并为返回对象 AddRef。
  GetOrCreateShader 在读锁内获取已有拥有引用，在锁外调用
  Library->CreateShader（:1184），再持写锁发布或取得已有引用。
- LibraryInstance::Create（:943-986）按 native、IoStore、loose 条件依次尝试，
  失败仍可返回 nullptr，不是对三个后端的运行可用性认证。
  ShaderCodeArchive.h:360/:416、:624/:685 确认两个 archive 继承并 override。
- loose CreateShader（ShaderCodeArchive.cpp:1349-1433）先 preload/wait，
  必要时解压，:1402 的 SF_Compute 调用 RHICreateComputeShader。
  preload 引用在调用返回后的 :1419 释放，随后 SetHash、返回 TRefCountPtr。
- IoStore CreateShader（:2315-2449）先持有 preload group；
  `bNeededToWait && !bRequired` 在 :2352-2362 释放借用并返回空引用；
  required 分支等待 event。code/group 与局部 MemMark 保留到 :2414 的调用返回，
  :2429-2434 才释放 group。不能将这条同步调用边扩写为所有下游异步借用都安全。

这里只补齐两个具体 archive 的 dispatch。native RHI library 真实子类仍未知，
本次没有读取额外 DynamicRHI/Vulkan 接口文件，也没有据无匹配或基础默认实现
宣称 native 分支不可达。I/O、decompression、日志、allocator 和等待图仍未闭合。

### raw Resource 与最后释放

报告第110-144行保留的条件是必要的，源码没有给出无条件 UAF 或无条件安全结论：

- Shader.h:2508 的 TRefCountPtr 持有 Resource；ShaderMap.cpp:188-198 在替换时
  SafeRelease，析构 :113-128 的正文结束后成员仍按 C++ 析构规则释放。
  GlobalShaderMapSection 未覆盖 PostFinalizeContent；Shader.h:2501 的基类为空。
  这只说明所选类的实际持有关系，不证明任意调用者保持 map 不变。
- ShaderResource.cpp:544-555 的 eager lambda 捕获 raw Resource，未增加引用；
  最后 Release 在 :455-461 仅于 TryRelease 成功后先 BeginReleaseResource，
  再 BeginCleanup，未直接 delete。
  SharedCode 的 TryRelease 经 LibraryInstance::TryRemoveResource 的写锁和
  再次引用计数检查（ShaderCodeLibrary.cpp:1145-1157、:1488-1495）。
- RenderResource.cpp:376-388 可把 release 暂存在 batch，而非立即发队列命令；
  EndBatchedRelease :369-374 调用 Flush。若省略这条边，不能用之后的普通
  render fence 自动证明尚在 batch 的 release 已执行。
- RenderingThread.h:479-483 的默认 Enqueue 转到 EnqueueUniqueRenderCommand。
  :137-142 的 ShouldExecuteOnRenderThread 宏和 :356-375 的正文共同支持：
  普通游戏线程且未 threaded rendering 时直接执行；其他线程/模式可走队列。
  RenderingThread.cpp:1516-1547 的具体 pipe 按其消费数组顺序调用并清空闭包；
  None 模式另走 task graph。本次没有证明任意跨 pipe/外部生产者的全序。
- BeginCleanup 的两种条件编译实现只登记 pending；
  FlushRenderingCommands 在 :1345 取得当前 pending 集合，:1349-1350 建 fence
  并 Wait，:1353 删除这批集合；两种 FPendingCleanupObjects 析构均实际 delete。
  fence Wait 及其 game-thread 等调用条件不能省略，后来登记的 pending 也不能
  冒充已被这次取出的集合覆盖。
- **明确反例条件：GIsRHIInitialized=false 时，Flush 在 :1316-1319 立即返回。**
  此时没有取 pending、没有 fence、没有删除集合。报告没有把这次早期 flush
  当作 InitInstance/pre-publication 排空证明，这一点正确。

LibraryInstance 析构 :1005-1021 的 game-thread 检查、release/flush/teardown 顺序，
SharedCode::ReleaseRHI :1429-1485 的引用释放、清空 LibraryInstance 及可能的 delegate，
以及 Launch :5148-5159 的 rendering shutdown/global map/library 顺序均吻合。
完整关闭消费者、reload、并发替换、资源 registry 与插件的 caller 条件仍未知。
RenderResource.cpp:128 的 InitializeImmediateContexts 及 :134-136 的虚调用
确实是后续需要追踪的 pre-publication 边；本次未沿边扩大读取范围。

## 精确交付身份

开始时工作区干净，HEAD 为上一份 T9 审查提交
`eff4853c188331cdf82930fd5276e2919e395e93`。本次只用 git show 读取不可变对象，
没有合入候选或 root，没有改上次 T9 报告。

| 对象 | 身份 |
| --- | --- |
| 被审提交 | `aea079d9fec4d1fbb4afcb3de44cc0b89b052f64` |
| 直接父提交 | `505c9296710c4e81a43cbfd61ceadae2e42555bf` |
| 被审文件 | `docs/carla-compute-bootstrap-callgraph-20261205.md` |
| 实际大小/SHA256 | 18081 B / `c801283e2501c816a4bbc7377938cef679e17a607c1be0e139d6423e90102bb0` |
| root 依赖参考 | `664336804743d549004c3f6e0af00676c6e48370` |

diff-tree 确认候选仅新增上述报告。对父/候选逐字节比较，冻结六文件均未改变，
合计71701 B，不是重新生成或运行六项输出：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `docs/carla-compute-entry-implementation-20261205.md` | 14776 | `ceb05dbe3601c08222f5d947d01cae326941c5093d8d8abfd433967a1018a41e` |
| `docs/carla-compute-entry-read-ledger-20261205.json` | 18973 | `80fbb4455d0243ea3dbf75bec0a6a193bfe303bbca523b345ae3617610889f94` |
| `scripts/carla/check_compute_entry_patch.py` | 10966 | `0aee81461f7c7bedcf926a2edd76a9f6650c76d05b8b6d0a9c7cf07ba1bebea6` |
| `scripts/carla/patches/ue-compute-entry-authorization-default-off.patch` | 835 | `a7b66ab09c1914eb8fea640395a5a6dec3445371dc658e8964dadfb5ce5b8c95` |
| `tests/carla_compute_entry_fixture.cpp` | 15933 | `877ac217b9998f2518834b79f7fe7d2b286f087e58c21368a89717bf204f2452` |
| `tests/test_carla_compute_entry.py` | 10218 | `ab58aefb79deafc20715e92ae1e2ad26effb48d1af07bfc13e3fa42e0ff51e07` |

另以 ast.literal_eval 读取 root lifecycle 的固定 CANONICAL_INPUTS 字典，核对
五份 Git blob；未 import 或执行 checker。G/owner/H 为旧 ledger 对应身份；
root 的 W 为21699 B /
`8a7dad2dc6b06675e5041a1430ff335f238c4d9c3347b5d5658728b1e9463933`，
provider 为464 B /
`ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e`，
均匹配 root 的新 pin。G/A/resource/lifecycle 四个补丁的完整大小/SHA也匹配冻结
entry 记录。本报告不把旧 W cohort 与 root 新 cohort 混写为实际 target 通过。

## ORIGINAL 读取账

唯一根：
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine/Engine/Source/Runtime`。
固定14路径全部先逐组件 no-follow stat/open，叶子检查 regular/size 和 FD 身份；
**先完成14份总大小预检，才开始任何正文读取**。每份最多1MiB，
RenderResource.cpp 另受128KiB限制。预检合计1072197 B，低于 unique 2MiB。

正文每份完整读取一次；按封存 size+1 约束读与增长探测，逐份 hash，并复核 FD、
固定叶子和祖先绑定；最后再做一轮仅 metadata 复核。前后无身份漂移。
随后所有语义查询只读临时缓存，新增 ORIGINAL 正文 I/O 为0。
本任务最终 unique 与实际累计 ORIGINAL 读取均为 **1072197 B**，未超过4MiB。
没有读取其他 third_party 文件、HEAD/.git、dirty Pipeline，也没有扫描目录。

下表路径相对上述 Runtime 根。九个新来源与报告 SHA 完全一致；
其余五份与冻结 entry ledger/pins 一致。所有条目 dev=66306、mode=33204、
uid=gid=1000、nlink=1，mtime_ns 与 ctime_ns 相等：

| 路径 | Bytes | SHA256 | inode | mtime_ns/ctime_ns |
| --- | ---: | --- | ---: | ---: |
| `Launch/Private/LaunchEngineLoop.cpp` | 230260 | `1f3908190c3ce0d3f2676a21c9dece081716a06fb0a74da7b78d4a1a8b371129` | 8158593 | 1791001982464835119 |
| `Engine/Private/ShaderCompiler/ShaderCompiler.cpp` | 219171 | `a415c6eeaf7ac7bc563c9b42270c2ea42bd4a4178d5c580d8eb1b5fd83692319` | 8153713 | 1789827652217210585 |
| `RHI/Private/DynamicRHI.cpp` | 34272 | `bbae01d79f0474b1eac43b7164b94b8c062e19b9492c1305263b59d1850a5b5f` | 8390241 | 1789280036091286766 |
| `RenderCore/Private/ShaderResource.cpp` | 25882 | `d2e0d46f0e708df511ac6f751d4662860b80897947817bed6b9ebae07f7966ed` | 8390502 | 1789280036102512653 |
| `RenderCore/Public/Shader.h` | 102106 | `8fc0057fadbfc77f01e3e2fd8b55a5d4c11d08998bb390dbbd0ab7efc303da8e` | 8390582 | 1789280036105512670 |
| `RenderCore/Private/ShaderMap.cpp` | 29989 | `f14563156aee10ecfb1f4c8d2105359e9963da9371f669fc3468a0c1e1be13bb` | 8390493 | 1789280036102512653 |
| `RenderCore/Private/ShaderCodeLibrary.cpp` | 161471 | `82a14725417252e6de86566ac8d6314b4df32be5c04153db8be597f08daaf8d7` | 8390490 | 1789280036101512647 |
| `RenderCore/Private/ShaderCodeArchive.cpp` | 94512 | `1edd6458b4ebf4d449563fce20f00008945ca4f5892b698719011263dc2e26cf` | 8390489 | 1789280036101512647 |
| `RenderCore/Public/ShaderCodeArchive.h` | 27288 | `c119dc3b1405426252184b53f654c811cc4f53241d66b623b54668d2d50a4091` | 8390584 | 1789280036105512670 |
| `RenderCore/Public/GlobalShader.h` | 18922 | `ff20cb114c704120b37ac8bef176eee93fc12cefcd01f81b059a5b832cda302c` | 8390532 | 1789280036104510600 |
| `RenderCore/Private/GlobalShader.cpp` | 27334 | `dcfc4f8d144253d325c673352ab3d5f0df6e8756f0f311ad36a6a1f01d496f55` | 8390454 | 1789280036099958303 |
| `RenderCore/Public/RenderingThread.h` | 23243 | `ba35e70355e044a5a0304e31ac1103d058be8146e0c1f7a009ed5f45bb9be485` | 8390580 | 1789280036105512670 |
| `RenderCore/Private/RenderingThread.cpp` | 58759 | `81641b4892332caa22ecee27860f07b28824b97600c666396f437dba4ab1da4f` | 8390485 | 1789280036100512642 |
| `RenderCore/Private/RenderResource.cpp` | 18988 | `c7db3d363a50962e35d9db0f80df35b8be1c3f5c133f40213ae7d040b1f6dc14` | 8390481 | 1789280036100512642 |

按表顺序，实际读取累计：
`230260 -> 449431 -> 483703 -> 509585 -> 611691 -> 641680 -> 803151 ->
897663 -> 924951 -> 943873 -> 971207 -> 994450 -> 1053209 -> 1072197 B`。

原始独立审查 ledger 位于
`/tmp/carla-callgraph-review-20261206-task80eb-mz3c0ndm/read-ledger.json`，
SHA256 `61a944f4603f3bc6f2d49d7273a75a421d4e7956e52ef1a332e8d3ef3f576ae5`。
本次没有另读 UE Git HEAD/blob；UE5502950身份来自固定内容 pin 与既有来源账，
不将它写成一次新 HEAD 核验。no-follow/metadata 前后观察也不等于原子快照或未来保全。

历史不重置：作者冻结35输入/1589048 B、六交付文件71701 B、新九来源729478 B，
以及作者本 follow-up 显式 ORIGINAL 累计3920986 B，均保留原口径；
作者更早重复读取历史不可完整恢复的限制仍在。上述1072197 B是本独审 dispatch
的新读取账，既不替换作者历史，也不与其合称同一个限额内的完整物理 I/O。
本独审已请求的仓库 Git 文本按完整 blob 长度含重复计637101 B，低于4MiB；
这不是 Git 内部解压/对象访问或物理磁盘流量测量。

## 实际验证与交付限制

实际命令/检查：

```sh
git status --short --branch
git show --format=fuller --stat aea079d9fec4d1fbb4afcb3de44cc0b89b052f64
git show --format= --check aea079d9fec4d1fbb4afcb3de44cc0b89b052f64
git diff-tree --no-commit-id --name-status -r 505c9296710c4e81a43cbfd61ceadae2e42555bf aea079d9fec4d1fbb4afcb3de44cc0b89b052f64
git show aea079d9fec4d1fbb4afcb3de44cc0b89b052f64:docs/carla-compute-bootstrap-callgraph-20261205.md | sha256sum
git show aea079d9fec4d1fbb4afcb3de44cc0b89b052f64:docs/carla-compute-bootstrap-callgraph-20261205.md | wc -c
```

以上成功退出0；另以 `python3 -I -B -S -c` 执行三段固定 Python 审查程序：

- 固定14路径 FD 读取/缓存/ledger：`PREFLIGHT_PASS`、
  `BOUNDED_SOURCE_CACHE_VERIFIED`，exit0；
- 精确 Markdown身份、九新/五旧 SHA、六文件逐字节相等及两本地文档链接：
  `DOCUMENT_IDENTITY_SCOPE_CHECK_PASS`，exit0；该段 Git blob 请求实际180456 B；
- AST 仅读固定字典、五 canonical/four patch 身份：
  `REPOSITORY_FIXED_PIN_CHECK_PASS`，exit0；该段 Git blob 请求实际146911 B。

源码的条件/类继承/成员持有/析构/调用顺序在缓存中人工审查；
这些身份程序不解释 C++，不将固定字符串或14个缓存断言当语义认证。
作者的14项 SOURCE_GRAPH_PARTIAL_ASSERTIONS_PASS 是作者历史，本次没有重跑或
把它算作自己的测试。没有运行 unittest/native/预处理器；测试方法计数不适用，
没有借用旧6方法或 T9 的22方法作为本报告通过证据。

首次仓库文件名检索将不存在的顶层 `patches` 目录列入 rg，实际 exit2；
未改用它读取任何源码，后续均使用精确 `scripts/carla/patches` Git 路径。
这不是语义验证通过，也未触发扩大扫描。

本次没有修改实现/API、root main、ORIGINAL、dirty Pipeline、旧build003/E5、
catalog/registry 或先前审查报告。只新增本报告。
没有执行 native/UE/preprocessor、Docker/.NET/SDK/NuGet、driver/GPU、实际 runtime、
网络安装或系统改变。目标宏和同版 ABI/DSO/compile-link/runtime 未被本次证明；
native library、完整 registry/plugin、callback 等待图及 bootstrap 仍 OPEN。
