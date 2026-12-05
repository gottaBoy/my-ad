# T7/T7.5 独立代码审查

日期：2026-12-05。本机本地审查，未执行真实构建。
审查对象为作者最终提交
`43528369a459782978d7f38895773f02cf5fdb23`，包括 `f2d074f`、
`e667666`、`4adbf27053124c9c521826850d2b6cc1e8a1e029` 的相关实现。
仅将它相对 `098f8eac15347429def8cb0b1c29a8914aa57c7e` 的 12 个文件
作为 T7 改动；先读了协调者 `c21ac45` 的剩余契约和检查点审查。

## 发现一：P2 主 UBT 退出不等于其进程组已结束

位置：`scripts/carla/isolated_build_task.py:880-889`、
`1228-1235`。

`run_build()` 只在直接子进程 `poll() is None` 时向进程组发送 SIGKILL。
如果主 UBT 已退出，但同组后代关闭了继承的 stdout/stderr 后继续运行，
函数会返回原始退出码，未收回该后代。T7 新失败出口随后以“所有受控后代已经
收回”为前提，调用 `retain_failed_products()` 改写三个派生目录。
这时仍可能存在写入者，不能把清理后元数据检查等同于进程组停止证明。

独立确定性 Python fixture 让主进程先等待后代就绪，再退出 7；
后代持有自身 pipe 的写端并阻塞读取，stdout/stderr 指向 DEVNULL。
真实 `run_build(profile=COMPILE_LINK_PROFILE)` 返回 7 后，
该后代仍是非 zombie 活进程，PGID 等于已退出主进程 PID。
验证结束在 `finally` 中杀死本次专用进程组，没有让其继续运行。
没有 sleep、资源耗尽或真实 UBT。

这段启动器行为继承自基线，并非 T7 新引入的旧 profile 回归；
但它是 T7 新“先收回进程、再统一清理”路径尚未满足的具体集成前提。
bootstrap 和 link 自己的 runner 已无条件清理专用进程组，主 UBT 也须有同等
策略及“leader 已退出、后代仍活着”的回归。仅检查直接子进程退出不够。
协调者已有相关安全加固时，集成必须保留并验证，不能以作者分支字节覆盖。

## 发现二：P2 未审 SDK 可以越过 bootstrap 闭包门槛

位置：`scripts/carla/ue_private_link_ubt.py:947-1002`，尤其
`971-977`；执行入口为 `1112`、`1139-1142`。

`offline_closure()` 解析 Project 后未校验其 `Sdk` 属性，也没有封存或拒绝
该 SDK 引入的隐式 props/targets。它拒绝若干显式 Import/Target/源项和
外部 packageFolders，却会把 `<Project Sdk="Unreviewed.Custom.Sdk">`
当作可执行闭包。MSBuild 的 SDK 是隐式导入/解析入口，不能由
`--no-restore` 或项目文件本身的 hash 代替其执行依赖授权。

先用只有 inert project/assets 的小 fixture 确认真实闭包函数接受该 SDK。
随后复用既有 synthetic bootstrap fixture，仅替换 SDK 属性并保留原
ProjectReference，真实 `build_private_ubt()` 越过未修改的闭包检查，
启动了一个 Python 协议子进程；真实 validator 返回 `PRIVATE_UBT_BUILT`。
源 treatment 和子程序沿用 fixture 的明确模拟，没有运行 MSBuild。
该复现证明的是执行门槛缺口，而非真实未知 SDK 已安装或已执行。

当前真实 UE 项目的源项/package gate 仍会阻止实际 bootstrap；
完整 SDK/package/source 闭包也确实被报告为待完成。问题在于这个待完成条件
没有在执行门槛中完整 fail-closed：其他独立阻塞消失后，未知 SDK 可以通过。
至少拒绝未知 SDK；已知 SDK 的真实隐式闭包未封存前也应保持明确 INCOMPLETE。
增加未知 SDK、SDK version/属性式 SDK、隐式导入未封存的预执行负测。
本审查未修改 E3 或任何 API。

## 发现三：P3 private provenance 的 dotnet 字段未校验

位置：`scripts/carla/ue_private_link_ubt.py:1201-1241`。
创建端在 `1135`、`1189-1190` 记录并核对 dotnet identity，
但验证端只要求顶层存在 `dotnet` 字段，随后完全不使用其内容。

独立 fixture 先成功生成并验证 synthetic private provenance，
再把该字段改为 `{"bytes": true, "sha256": "not-a-tool-hash"}`，
更新 proof descriptor 后，真实 `validate_private_ubt()` 仍接受。
这会让 malformed/伪造的 bootstrap 工具来源进入被称为已验证的记录，
也可被 host fallback 标成 private provenance verified。
它没有证明实际错误工具执行或 LINK_PASS 绕过。

应检查精确字段/数值类型，并将其与已独立记录的固定 image dotnet 工具身份
绑定；只重新计算 proof 的 hash 无法校验字段语义。增加该字段的 bool/float、
错误 hash 和与原工具身份不符的负测。

## 次要问题：P3 补丁文件未通过默认 diff 空白检查

`scripts/carla/patches/ue-private-link-ubt-20261205.patch:4` 等 context 行
含 literal space-before-tab，第 10 行等为空白 context 行。
实际运行 `git diff --check 098f8ea 43528369` 返回 2，列出这些错误；
与实现报告第 265 行所说的通过不同。

这是补丁 artifact 的仓库空白/记录问题，不是源语义或适用性错误。
默认 `git apply --check` 和 apply 已独立通过。修订 artifact 表示时需要同步其
固定 hash/catalog/helper pins，保留应用后源字节和默认 whitespace policy；
不能简单修改 context 字节破坏补丁，或排除路径来声称检查通过。

## 原共享保留 P2：本次精确版本已关闭

重建了协调者原始触发：selected 100 B、private 800 B、link 400 B、
raw exit 31 B，`DERIVED_BYTES=1024`、`MAX_JSON=32`。
真实 budget 先拒绝，真实 `preserve_partial()` 后总量为 **991 B**；
private 800 B 和 raw exit 原始 31 B 均保持。此前的 1331 B 漏计已修正。

另外选跑了真实三目录保留方法的 bootstrap/E3/link 出口、已封存 private/
selected 来源、unsealed bulk 和 mandatory-over-capacity 负测。
统一保留会先计算 mandatory 量，只裁减未验收 bulk；必要记录本身超过容量时
明确抛出 `DERIVED_FAILURE_RETENTION_IMPOSSIBLE`，没有假称 bounded。
这项关闭不消除发现一的进程组先决条件，也不代表实际 OOM 场景已执行。

## 其余实现核对

- schema 3 明确区分 compile-only treatment 与 link execution；旧 schema 1/2
  不自动升级。两个最终产物在 selected-scan 前按精确路径遗漏；
  runner 拒绝已有 attempt 和 before-inventory 中的旧最终产物。
  选定映射/freshness/旧默认参数测试通过，未重复完整准备。
- 相邻 helper/catalog/patch 复制到固定 readonly task 包，源/副本身份和边界前后
  复核保留。E1/E3 helper 与静态 treatment catalog 对基线字节不变。
  独立 isolated Python 加载检查通过。
- 三份真实 UBT 源共 337478 B；两份固定 Git blob 与固定 HEAD/path 完全匹配，
  第三份如实是 dependency snapshot。生成 treatment/patch hash 与 catalog 匹配，
  仅在临时选定源副本默认 apply，输出精确匹配 treated hash。
  strict unresolved、direct clang action、post-build suppression 和固定私有
  DLL/root 变换确实存在；本审查没有用 C# 编译验证 API/输出布局。
- header、两个精确 image archive 及 14 metadata copy/HEAD 使用同一预算对象和
  120 秒截止；raw 160 MiB、metadata/padding 16 MiB、64 KiB PAX、payload
  128 MiB 和计数不能逐 stream 重置。选定第二 stream 超限负测通过。
  固定 metadata index、单 basename、严格 no-follow/集合 seal 不开放任意路径。
- 声明 union 精确为 824466 B / SHA256
  `35ad8f17e6367c4c482382e0f7ddaeae1624ee811504345ad511de733ac7e082`：
  11 projects、123 packages、4094 listed paths、1139 roles、75 edges，
  14 metadata paths、41 ancestors、最多 82 HEAD；`build_authorized=false`。
  只读声明不是 package 可用性或完整闭包权威。
- HEAD 固定 socket/full container ID/path，严格检查 HTTP、重复 header/JSON、
  canonical base64、Go ModeDir 高位、无 linkTarget，以及窄 daemon/API cohort。
  测试替换 socket，不发真实请求。该 stat 不含 inode/ctime，代码未宣称原子快照。
  XML metadata 只读检查与执行闭包分开，拒绝已测试的 task、property function、
  DTD/entity、新 import；没有执行 XML。
- final-link helper 重建 response/argv/cwd、输入、ELF 架构、线程符号/
  version-needed/provider、map/cref 和 trace，并要求 replay ELF 与新 UBT ELF
  字节相同；一个 replay 不执行输出。已测试 mapped host 和 input drift、
  raw exit/timeout/log/disk/wrong-output，不代表支持真实 UE 的全部链接形式。
- host fallback 在 exact owned container stopped 且 removed、response ID 正确、
  ancestry pins 保持后才修改。停止/移除/身份不确定时负测确认不改文件。
  无法验证的 private proof 先 no-follow/exclusive 逐字节备份到固定失败名称，
  再删除旧成功名并保留 verification INCOMPLETE；冲突不覆盖。
  map 只允许固定 source/bin/generated 范围，坏 map 保留整个固定 private 树；
  已完成 task retention 只读重计，不续开一份预算。缺失子退出仍 UNKNOWN。

## 实际验证与证据

所有运行使用精确 Git export `/tmp/carla-t7-review-H2p7eR`，不使用可变作者树。
除 12 个 scoped 文件外，仅复制未改的 E1/E3 helper/catalog 作为既有 fixture
运行依赖，没有审成新的 T7 变更。

```text
PYTHONDONTWRITEBYTECODE=1 timeout 60s python3 -B .../review_t7.py
28 methods PASS，0 skip，10.982s
14 个直接 Python 协议子进程，均已 reap
```

这 28 项包含三个独立复现方法，其“通过”表示证明了预期行为/缺陷；
不能将两个缺陷复现计为修正通过。其余 25 项为选定既有负测和协议检查。
未重复作者 208 项或全部 139 项。

另运行 `review_execution_gates.py`：两方法中进程组复现通过，
SDK 增强 fixture 首次因遗漏原 ProjectReference 而在子进程前失败。
保留原引用后仅重跑 SDK 方法，1 PASS / 0 skip / 0.043s，证明越过 bootstrap。
这两次 follow-up 共执行主 UBT 协议 parent、其阻塞 descendant、SDK 协议 child
三个 Python 进程；descendant 在审查 finally 中 SIGKILL，未运行任何生成目标。
不把重复 SDK 方法与前一命令相加冒充更大的独立套件。

所有协议 child 使用既有控制：最多两 affinity CPU、AS 1 GiB、core 0、
CPU 3 秒、file 16 MiB，既有 wall 限额及外层 timeout；未放宽限制。
真实 SDK/.NET/clang/linker、Docker/socket/HEAD、UE/UBT/UHT、GPU 均未运行。

固定源码 audit 通过：三份 ORIGINAL 源各读两次共 674956 B，
另有两个固定 Git blob 合计 317454 B；未扫描 engine、package 或 artifact 树。
仅选定文本/冻结 metadata 和小临时 fixture；没有 PCH/object/binary rehash。

四个最终 export 在验证后仍匹配：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| task | 63853 | `b5d8093331fabea8c12cb8913bd4eb9e3b1ade53e1cd15e2797222df1aa49ee1` |
| runner | 124523 | `787b0f131af98bf2191dc488470d0bd14b09a3b6f1a81231cbe9b3b16053e490` |
| private | 74730 | `7303e6d00c7358ae5078f5e920f2734fca54229bf37ebb1d83803ac862c0936c` |
| link | 43537 | `b0e92a0e5cc03ff58ac5a69d2dc9243a5a158fe0744a9b31a658d51697d414f5` |

## 剩余边界

原 shared-retention P2 对该精确 revision 已关闭；上述两个 P2 和 provenance P3
仍需修正/复审。实际 package availability、完整 SDK/source/package closure、
bootstrap、新私有 DLL、真实 final link、动态符号实际来源和最终 T8 cohort
均未验收。现有 stock/current source 阻塞保留为 INCOMPLETE，不能从合成 ELF/
managed-PE 或协议子进程推出真实工具可用。

本次仅新增此审查文档。未修改 main/作者实现、E5、ORIGINAL、build003、
已用副本/receipt、E1/E3 静态输入或诊断 registry，没有安装、下载、网络或系统配置
变更。运行/产品/GPU 接受仍为 false；协调者须在 E5 退出和修正审查后集成，
再更新精确诊断 pair 与冻结最终源码版本。
