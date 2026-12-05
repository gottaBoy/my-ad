# Compute entry 部分就绪保护独立审查

日期：2026-12-05；本机 `carla-isolated-prepare`。
任务 `task_badeb4455e6b` / dispatch `ctx_f3b27f29f139`。

## 结论

对精确 PARTIAL checkpoint
`505c9296710c4e81a43cbfd61ceadae2e42555bf` 未发现具体正确性问题。
可接受此版本声明范围内的受保护 getter 就绪检查及有限 CPU/来源证据；
不接受完整 T8.2/T8.3/T8.4、bootstrap producer、全 getter/引用图或实际 UE/runtime。
新的 C marker/pin/cohort 集成仍是独立后续义务，未把待集成身份差异列成新增 bug。

## 范围与依赖

交付父提交为 `d7cfd1ccdbc36980cc37a74d8d2ec6c0823f9a08`，
作者合入的已审 main 为 `27b0c41`。相对父提交仅新增任务所列六文件：
entry checker、entry artifact、native fixture、Python test、实现报告和读取 ledger。
G/H/W/owner、既有 API/checker/patch 均无修改。

reviewer 起始 HEAD 为 `afe8dbc8790f3c6beba1f603865ec3c2ea0a6bb5`，工作区干净。
从精确 Git 对象导出有限所需输入到 `/tmp/carla-compute-entry-review-4WfJES`，
没有混用作者可变 checkout 或新 marker cohort，也没有修改原审查报告。

| 新输入/输出 | Bytes | SHA256 |
| --- | ---: | --- |
| entry checker | 10966 | `0aee81461f7c7bedcf926a2edd76a9f6650c76d05b8b6d0a9c7cf07ba1bebea6` |
| entry artifact | 835 | `a7b66ab09c1914eb8fea640395a5a6dec3445371dc658e8964dadfb5ce5b8c95` |
| native fixture | 15933 | `877ac217b9998f2518834b79f7fe7d2b286f087e58c21368a89717bf204f2452` |
| Python test | 10218 | `ab58aefb79deafc20715e92ae1e2ad26effb48d1af07bfc13e3fa42e0ff51e07` |
| read ledger | 18973 | `80fbb4455d0243ea3dbf75bec0a6a193bfe303bbca523b345ae3617610889f94` |
| treated VulkanRHI.cpp | 106294 | `258571f2a2c2bd1534dab7dece83681798cd55a92357b1cd775e4748f32c5a41` |

完整组合顺序为 G -> A/H -> resource -> lifecycle -> entry，四份既有 artifact
沿用已审精确 hash，lifecycle 为9132 B /
`e8fe4b4f30afda70d387b015a28f9aaa4ddee93dff728d4ca9581616fc4ffe89`。
canonical 仍一致固定为 G26481 B/`0f82d758...9717`、
W20420 B/`81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8`、
owner19128 B/`f4be7561...ad72`、H7051 B/`86a99e40...0023`。
实际 checker 前后校验上述完整 canonical 身份，没有放松旧 pin。

## 就绪与寿命语义

entry checker 第82-103行生成唯一实际生产修改：
`FVulkanDynamicRHI::GetCarlaComputeDevice(Lease)` 先核对 `Lease.access()==this`，
再短路检查 Device 非空及已有 `CarlaGpuState==Ready`，最后返回 Device。
空/foreign Lease 在 Device 首读前拒绝；空 Device 不读阶段；Fresh/Failed Device
不返回 manager。实际 Device header 已有 `friend class FVulkanDynamicRHI`，
没有依赖 fixture 中公开字段来掩盖真实访问控制问题。

Lease 保留对象而不保证初始化的区别得到保留：
Ready Construction Lease 可以取内部 Device，不因此获得 Parent admission 或新 factory
授权。返回值仍是 raw pointer，调用者必须持有 Lease 到使用尾部；
这不是任意 raw getter/返回引用调用者都已遵守协议的证明。

组合后的实际 manager getter 先经 `CarlaComputeResourceDevice(Lease)` 校验确切
Device，再返回 PipelineStateCache；该 helper 先核对持活 Owner/接口，再调用本 getter。
实际 compute shader entry 先拒绝 W backend，借用 Parent 的 ResourceLease，
核对 owner 后才取 Device/factory。完整 CreateShader 模板在 code/key/map 访问前
再次校验 compute Device；资源绑定和拥有引用保持原顺序。

shader/module 析构与 cache release 的提取正文也经过人工阅读：
shader 先走其 ResourceLease 回取同一 Device，再清理 modules/factory raw-map key；
module 在 native deferred enqueue 时仍持同一 lease，不借静态新 Device 为旧对象授权。
本次没有改这些既有尾部。新 getter 不因 G Closing/Failed 一概拒绝：
只要原 Lease 仍有效且实际 Device Ready，最后释放/入队可完成。
native normal/Failed 场景均实际验证资源数归零前不删除 owner；
Failed 场景故意保留 adopted owner/Device，没有假装完成退休或恢复。

early/partial/null、foreign、wrong-thread Construction mint、abandon 和 stale-key
检查均有实际拒绝观察。stale 场景是旧 generation 已真实退休/删除并替换后，
旧 key 的 Parent 准入被拒绝、派生为空 Lease；不是声称持活的合法旧 Lease 可同时
允许 owner 删除。wrong-thread 测试约束 Construction mint，不把普通 ResourceLease
的合法跨线程最后清理错误地改为创建线程绑定。
W worker 与 caller fallback 均使用真实 Service/BackendScope、有效 Executing Parent，
在 owned Device 读取前拒绝；本单可执行文件证据不证明跨 DSO 的 marker。

## 完整源码、artifact 和 ledger

独立探针 `/tmp/carla-compute-entry-independent-probes.py` 默认应用全部精确 base
artifact 和新 entry artifact，比较完整 bytes，确认仅 VulkanRHI.cpp 改变；
该文件也逐字节等于 checker 生成的完整提案，其余16个 source/proof 输入字节不变。
启用后的完整 getter 精确等于旧 getter 插入两行 readiness comment/check，
Lease 检查在前，没有移入 factory 后才验证。

默认 `git apply --check/apply` 实际通过。独立负例还确认截断、额外尾行、
非选中 target、literal、delta 内容漂移和超16KiB输入均在调用 git 前拒绝。
完整 artifact hash、单 target、binary framing、固定 trailer 一同固定接受范围，
没有借 wrapper、whitespace 豁免或泛化路径应用补丁。

以下默认命令均实际 exit0：

```sh
git show --format= --check 505c9296
git diff --check 505c9296^ 505c9296
```

default-disabled token 等价、完整预期 token、首个 VulkanRHIPrivate include 和
enabled unconditional `#error` 经标准入口再次验证。source negatives 包含删除
Lease/null/Ready 判断或后移身份判断；profile 默认0，未开启任何实际运行。
token/brace 提取器是固定来源的有限检查，不是 C++ AST、预处理或全调用图证明。

独立 ledger 方法只按已批准精确路径读取，实际核对：

- 18个去重引擎文件/1279322 B，全部 bytes/SHA 和当前
  dev/inode/size/mtime_ns/ctime_ns 与提交 ledger 一致。
- 17个仓库依赖/309726 B，全部与本精确 Git revision blob 的 bytes/SHA 一致；
  author checkout 的仓库 inode/time 仍是历史记录，未拿 reviewer export inode 代替。
- 三个 metadata-only 候选经逐组件 no-follow stat 仍 ENOENT，没有读取正文或自动换路径。
- semantic ranges 均落在相应实际文件范围内；单独记录的越界请求不是成功读取。

总量35个既有文本/1589048 B，新增六交付文件后仍在42 unique/4MiB约束内。
完整 hash/read/composition 不等于逐行语义审查，空 ranges 项保持固定输入用途；
没有重建旧 InitGPU 历史 ledger 或把该新 ledger 当成全程序 producer 闭包。

producer 证据的选中正文支持：
RenderResource 的基础 InitRHI 为空；三个确切 ShaderMapResource/InlineCode/
SharedCode 候选未重写该回调。另一路 BeginCreateAllShaders 捕获 raw Resource
排入 render command，经 GetShader/CreateShaderOrCrash 到 InlineCode SF_Compute
实际创建 compute shader。SharedCode 经 library cache 虚调用 CreateShader，
具体库子类仍未知。锁外创建、锁内发布、重复对象 Release/AddRef 的尾部可见。
这些是局部正向调用边；checker 明确返回 prepublication_caller=UNPROVED、
eager lifetime 未闭合、library factory subclass=UNPROVED、
registry_subclasses_closed=false，未将未找到 eager caller 写成不存在 producer。

## 本次执行

在精确导出中设置 `PYTHONDONTWRITEBYTECODE=1`，直接运行：

```sh
python3 -B -S -m unittest -v tests.test_carla_compute_entry
python3 -B -S scripts/carla/check_compute_entry_patch.py
python3 -B -S /tmp/carla-compute-entry-independent-probes.py
python3 -B -S /tmp/carla-compute-entry-selected-bodies.py
```

实际标准模块为 **6 methods PASS / 0 skip / 8.961s，exit0**；
直接 checker exit0 / `COMPUTE_ENTRY_PATCH_CHECK_PASS`，返回本报告固定 artifact、
treated/canonical/proof hashes 和全部 false/UNPROVED 界限。
独立两个 ledger/full-byte/artifact 方法 **2 PASS / 0 skip / 0.224s，exit0**。
选中正文脚本 exit0，仅输出已批准固定组合函数供人工审查，前后核对输入未漂移。
不是一次8项组合结果，也未累计作者6方法/8.958s或以前兼容执行。

本次 native 共4次成功 GCC构建：新/旧 getter 各 normal、noexceptions/noRTTI，
全部NDEBUG；另1次预期 guard 编译错误。30个场景为6个普通 exit0、
18个 fixture 拒绝 sink exit90、6个旧 getter 未拒绝对照 exit92。
旧对照的 early/partial/null-device 在两配置实际暴露原行为，新版本均拒绝；
新 normal 与 Failed-tail 仍通过。没有把 exit90/92 写成引擎成功，
没有 setup error、skip 或本次未解释失败。
原 `std::abort` 未改；fixture handler 只观察计数并退出，不提供生产恢复语义。

实际片段包括 getter、manager/helper、compute entry、CreateShader 模板、
lease binding、完整 module 类声明/析构、shader/cache/module 清理正文。
UE serialization/map/locks/refcount、Device/shader 构造仍为 typed leaves，
fixture 手动设 Ready 只测试判定，不重跑或认证真实 InitGPU 阶段。
没有为未变的 G/W/resource 再跑广泛套件，未重复完整483方法。

所有 native 调用使用未改 helper：2 affinity CPU、AS1GiB、core0，
compile45s wall/35s CPU/64MiB文件，run10s wall/5s CPU/4MiB文件；
保留更紧继承限制，既有C++17/O2/g/NDEBUG/Wall/Wextra/Werror/pthread及局部unused抑制。
没有安装、增加限额或改变 warning 策略来使测试通过。

## 后续集成与保留界限

本 revision 正确依赖旧 W20420/81b15885 和已审 lifecycle。
root 后续须统一已关闭模式P2的新 W21699 B /
`8a7dad2dc6b06675e5041a1430ff335f238c4d9c3347b5d5658728b1e9463933`、
provider CPP464 B /
`ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e`、
唯一安装路径、所有参与 consumer/provider mode1、lifecycle/entry canonical pin
及新的完整 source/PCH/ABI/cohort。未更新或放松任何 pin，也未改旧catalog/E5。
旧单进程结果和旧 E5 不能认证这些新字节。

本次仅新增独审文档，保留先前报告；没有 author/root production、ORIGINAL、
build003、used snapshot、receipt、catalog、diagnostic 修改。
读取没有超过已批准 ledger，没有新增引擎/plugin/SDK/PCH/object扫描。
没有Docker/socket/.NET/实际UE编译/预处理/链接/生成目标、driver/GPU/runtime、
网络安装或系统操作；仅有有界 host GCC/native fixture。

raw legacy getters、任意 returned ref、bootstrap eager caller、SharedCode具体库、
registry/plugin/graphics图、排队caller寿命、Construction factory显式传播仍开放。
完整T8.2/.3/.4、target-wide宏/PCH/ABI/DSO、实际同版UE compile/link/runtime均未验收。
UNAPPLIED/UNBUILT、bootstrap_supported=false、profile/engine/GPU/CARLA runtime false
和运行PAUSED边界不变。
