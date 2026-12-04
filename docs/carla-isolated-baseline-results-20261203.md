# 隔离编译基线实施记录

日期：2026-12-03。当前阶段是准备输入与编译入口，不是 CARLA runtime 验收。
GPU、生成的 UE/CARLA executable 均未运行。

最新进展（2026-12-04）：第三次隔离 UBT 编译、链接和新产物保存已通过，
独立复核完成，状态 `BUILD_OUTPUT_PARTIAL`。入门先看
[第三次构建学习说明](carla-build003-learning-20261204.md)，下文保留实施历史。

## 已交付与学习入口

准备实现 `89daca8` 已以 `d3b06a2` 合入主分支。实现 agent 报告 28 项
小型临时 Git/真实复制测试通过；协调者未将这个数量表述为主工作区重跑。
独立代码审查已安排，实际大目录复制尚未执行。

| 命令 | 产生什么 | 有什么用 |
| --- | --- | --- |
| `make carla-isolated-prepare` | 在终端打印只读扫描/计划 JSON | 核对路径、缓存依赖及资源预算，不创建源码副本 |
| `make carla-isolated-prepare-execute` | 新建独立副本、清单和准备回执 | 为后续编译提供与原始文件分离的输入；当前待审查和预检通过 |
| `make test-carla-isolated-prepare` | 临时小目录中的测试结果 | 验证复制和拒绝错误输入的行为，不代表实际 UE 已构建 |

文件结构与英文关键词解释见[准备用法](carla-isolated-preparation.md)；
资源及路径限制见[构建契约](carla-isolated-build-contract.md)。
本次仅用 `make -n` 核对上述 Make 入口展开的命令，未通过它们触发复制。

## 第一次真实只读预检

实际执行：

```sh
python3 -B scripts/carla/prepare_isolated_baseline.py > artifacts/carla-isolated-baseline-20261203/preparation-plan.json
```

返回码为 1，状态 `ISOLATED_BASELINE_PREPARE_FAILED`，阶段 `selected-scan`。
原因是 `Unreal/CarlaUnreal/Plugins/CarlaTools/Definitions.def` 指向
`/artifacts/carla/cmake-ue-arm64/Unreal/Definitions.def`，尚未列入精确映射。
协调者随后只读核对：CarlaTools 的四个 `.def` 链接都指向已经选定的同名
缓存文件，其 `CarlaTools.Build.cs` 也会读取这四个文件。

这次运行没有 `--execute`，未创建 snapshot、容器或编译产物。JSON 中的
`run_dir` 是计划路径，空清单描述符是占位值；`selection` 中零值不是已扫描
完整目录后得出的总大小。所有 verification=false 表示未完成保全验证，
不表示已经发现原始文件被修改。

生成回执保留在上述本地 artifacts 路径，完整 SHA256：
`21d4288172661ee79f1e4183038afca413cede6be214174f39f6c240646ccb48`。
该文件属于本地运行产物，不纳入 Git；本学习记录保存命令、结论和摘要。

已向原准备 agent 发送修正：精确增加 CarlaTools 四个映射及回归测试，
不扩大到任意插件或放开外部链接。下一次预检保存新文件，不覆盖这次记录。

## 合并验证与第二次预检

CarlaTools 修复 `fa63b46` 已以 `4b75ba0` 合入；runner 两个提交已以
`6817a7b`、`b27a86e` 合入。协调者实际执行：

```sh
python3 -B -m unittest -v tests.test_carla_isolated_preparation tests.test_carla_isolated_build
```

本次主工作区运行 62 项，12.024 秒，全部通过、无 skip。测试仍是临时目录、
模拟构建和 FakeDocker，不是实际 UE 编译。runner 默认 CLI 也输出
`PLAN_ONLY`，没有联系 Docker；新增 Make 构建入口默认计划，执行需使用
独立的 `carla-isolated-build-execute` 并显式提供准备目录。

第二次准备计划保存为同目录 `preparation-plan-002.json`，返回码 1。
`selected-scan` 停在 UBT 自带的
`Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-ar -> /usr/bin/llvm-ar-18`。
完整回执 SHA256：
`771563b5cb43d2a8c600f1029852c1b51bf95156c5c6b156174becc5eee20375`。
失败消息已包含明确标为 incomplete 的扫描前缀进度，不将其当作最终总量。

为集中核对未覆盖链接，协调者另用准备 helper 的 `walk_selected` 和
`link_mapping` 做了一次只读诊断：不调用 Git、不复制、不启动工具；沿用
120 秒、200 万条目、600 GiB 等扫描上限，最多收集 64 个映射错误。
本次遍历完成，观察到 589837 个条目、249672538495 个逻辑字节；
这是所选目录当时的元数据统计，不是完整内容 hash、准备成功或依赖闭包证明。

诊断仅发现 UBT 目录的两个额外映射：`llvm-ar -> /usr/bin/llvm-ar-18` 和
`llvm-objcopy -> /usr/bin/llvm-objcopy-18`。契约已精确纳入，准备与 runner
各自修正中；主机不跟随目标，实际工具只在固定容器 image 内验证。
本地文件 `link-diagnostic-001.json` 的 SHA256：
`fabe4d84b18f7b4c0ed83d1d04817cbe6de9f7a8fd290ceb522a7835671842db`。

## 独立审查发现

准备 reviewer 在小型临时 fixture 复现两个问题，实际准备和后续 plan
暂不继续，先由原实现 agent 修复：

1. P1：`git diff --no-ext-diff --no-textconv` 仍可能执行配置的
   clean/process filter，破坏计划的只读承诺。需拒绝或可靠禁用这些驱动，
   固定 Git 路径、清理 helper 相关环境，并测试过滤命令完全不执行。
2. P2：源文件打开后若继续变大，原实现直到 EOF 才拒绝，可能已多写副本。
   需按封存大小限制读取，最多额外探测一字节且不写入，并限制累计复制量。

过滤器写文件的复现发生在临时测试仓库。协调者用固定 `/usr/bin/git`、
清空继承环境、禁用 system/global 配置，仅读取两个实际原仓库当前有效的
filter clean/process 配置键；均无匹配。这个检查不是历史保全证明，
更不能代替修复和回归测试。实际大目录复制、Docker 和编译仍未执行。

runner 独立审查还复现一项 P1：`BindPins` 仅比较末级目录 inode，
父目录换成新的普通目录、再移回同一末级目录时仍接受。保留打开的
父目录 fd 并不等于后续操作确实验证了父目录身份。构建入口作者需逐级
固定并核对祖先目录，同时保护 attempt 创建、日志及结果写入，包括失败
分支，防止写入被替换的目录；增加“父目录替换但末级 inode 不变”的回归。
复现同样仅使用临时目录，没有启动 Docker。修复与独立复核完成前不执行构建。

## 准备修复交付

准备修复 `33f0de2` 已以 `82ca605` 合入。固定 `/usr/bin/git` 和最小环境，
diff 前拒绝有效 clean/process 配置（含 include）；复制与 hash 以封存大小
为界，仅额外探测一字节且不写入；共享计数器限制实际累计复制量。
两个 UBT image 别名已纳入精确映射，回执与资源限制不变。

作者报告 37 项临时 fixture 测试通过，含过滤器不执行、继承环境清理、
18 字节输入追加 6 MiB 后副本仅保留 18 字节，以及累计复制上限测试。
这不是主工作区新一轮测试计数。已请原 reviewer 用其 P1/P2 复现核对修复；
等待结果期间不恢复实际 plan/复制。runner 的祖先身份/写入保护修复仍在进行。

## 复核通过与真实准备派发

原 reviewer 已复核准备修复：八组直接/包含配置、plan/execute 的
clean/process 过滤器尝试均在 marker 执行前拒绝；18 字节追加 6 MiB 的
副本仍仅 18 字节；全局和较小封存总量两种累计上限均生效。四项定向测试
也通过，未发现新的准备阻断项。这些均在临时 fixture 中完成。

协调者随后实际运行第三次只读 plan，返回 0、`PLAN_ONLY`、`errors=[]`：

| 项目 | 实际值 |
| --- | --- |
| 输出 | `artifacts/carla-isolated-baseline-20261203/preparation-plan-003.json` |
| 回执大小 | 10025 bytes |
| 完整 SHA256 | `ff4387fd87b0f1b19ccdf895da77a21a9b06cbe488990c838de5f6f69634a89e` |
| 选定条目 | 589837 |
| 逻辑字节 | 249672538495 |
| 预计副本分配字节 | 251168231424 |

预检前本地可用空间为 1268802150400 字节，plan 的分配量、256 GiB 余量、
64 GiB 构建增长预算检查通过。UE tracked patch 仍为 2218 字节，摘要
`606731afc4300360c80f94a038bda40cb5f1a3c4400a001444b5ea15acd4ed36`；
这只是该次 Git 读取，不替代独立复制后的全量验证。

已派发 `ctx_845d1edc45a6` 在主目录使用已审查脚本执行一次真实
`--execute`，创建独立副本并做全量 hash/原始输入验证，保持全部上限。
预计生成的新 stdout 回执为 `preparation-execute-001.json`，具体运行目录、
退出和验证状态以执行 agent 后续返回为准；本节不提前声明准备成功。
此任务不创建容器、不编译、不运行 GPU，失败和部分副本均保留。

runner 两个修复已以 `923b4b2`、`d15050d` 合入，补齐两个 image 别名，
逐级固定祖先身份，并使用目录 fd 创建 attempt 和写入日志/回执。
原 runner reviewer 正在针对先前复现独立复核。协调者实际执行
`make test-carla-isolated`：81 项、13.362 秒，全部通过、无 skip。
该计数来自本次主工作区测试，仍不能替代实际容器构建。

## 真实复制已启动

执行 agent 确认已运行授权命令，实际目录为：

```text
artifacts/carla-isolated-baseline/baseline-20261203T181701Z-9444b350a2e545d7aa687d8c18fd624a/
```

执行前核对准备脚本 Git blob 为 `cb846f12a81c5c8ee8e2169a87ba3d5cdb503d7f`，
完整 SHA256 为
`f94472ec40509212318a5bf90bb1d9e230cc3a4391bcbcd2c812694d1b724acc`。
初始可用空间 1268792672256 字节，对应所需分配/元数据/增长/余量预算
599196897280 字节，检查通过。

本次执行的扫描已在 120 秒内完成，条目及字节量与第三次 plan 相同。
2026-12-03 18:18:39 UTC 的观察：已进入复制，流式 manifest 为
456659 字节，可用空间 1263828480000 字节。这些是当时的进度，
不是最终副本大小或全量验证成功声明。stdout 最终回执需等命令退出才完整；
尚未启动 Docker、编译或 runtime/GPU。

18:22:52 UTC 的后续回报：同一复制命令仍运行，manifest 增至
14685937 字节，最后完整条目仍在 CARLA asset 输入中；可用空间为
1220926107648 字节，余量检查持续有效，没有终止错误或重试。
这些观察仅来自新 run 的有界文件尾及磁盘元数据，没有重复扫描原树。

runner 原 reviewer 用八项定向 fixture 确认祖先身份/目录 fd 写入 P1
已解决，包括末级 inode 保留时拒绝父目录替换、失败回执留在原 attempt、
不写入替换目录，以及 Docker client config fd 继承。另发现一项 P2：
`os.walk(followlinks=False)` 在分类时仍会调用跟随目标的
`DirEntry.is_dir`，发生在 image alias 被过滤前。原作者需改为不跟随
链接的有界条目遍历，并增加拦截 DirEntry 目标查询的回归；实际构建继续
等待这项小修复及准备成功回执。

## 不跟随链接修复已合入

修复 `ea4dc6a` 已以 `613ffac` 合入，用目录 fd 和有界 `scandir`
替代 `os.walk`；精确工具别名在分类前识别，只做不跟随目标的元数据与
链接文字核对。未知链接/特殊条目仍拒绝，不放宽时间、条目、路径或资源范围。
作者报告五项定向测试及 49 项 runner 测试通过，并确认新测试在旧实现上
拦截到了 DirEntry 跟随目标的调用；协调者未将该计数写成主工作区重跑。
已请发现 P2 的原 reviewer 定向复核，避免重复扩大审计范围。

本次容器 task 完整 SHA256 更新为
`4011251ef954b68c3a9bf17ecfb55f4198d6183c6d5b1ae938d8ea1c9f522c04`，
launcher 摘要仍为
`1633ad7759dced049cc2f683084431314ea4dde7fe322cd365604c088c2cab1e`。
实际构建任务尚未派发，等待定向复核及真实准备成功。

执行 agent 在约 18:36:41 UTC 回报：复制已到 UE 生成的 build
intermediates，manifest 为 81493770 字节，可用空间 1085082996736 字节，
没有失败、重试或放宽限额。全量源文件/副本验证仍待脚本完成，
不能将复制进度写作 `ISOLATED_BASELINE_PREPARED`。

## Runner 复核完成，等待准备回执

原 reviewer 独立运行了旧/新实现的 DirEntry 拦截复现，确认旧版会发起
`follow_symlinks=True` 查询，而当前遍历仅以 `False` 检查全部 11 个
精确工具别名，没有向宿主机目标传递查询。P2 已解决，五项定向测试通过：
普通证据仍纳入、错误/未知链接及特殊文件仍拒绝、缺少封存文件仍失败，
条目和时间上限保留，未发现新阻断项。

runner 已具备执行本轮无 GPU 编译尝试的实现条件；仍须等真实准备命令
返回 `ISOLATED_BASELINE_PREPARED`，以及 launcher 的规定验证通过后再启动。
本次复核未运行 Docker、编译器或 GPU。此前 P1 祖先身份/写入保护的结论
保持通过，本次没有重复扩大检查范围或重跑整套测试。

## 真实准备成功

执行任务 `ctx_845d1edc45a6` 已以实际退出码 0 完成：
`ISOLATED_BASELINE_PREPARED`、`errors=[]`。本轮没有重试、放宽限制、
清理失败目录、改写原源码或启动容器。实际命令为：

```sh
env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/carla/prepare_isolated_baseline.py --execute
```

| 文件/结果 | 实际值与作用 |
| --- | --- |
| 实际 run | `artifacts/carla-isolated-baseline/baseline-20261203T181701Z-9444b350a2e545d7aa687d8c18fd624a/`；后续编译只使用这里的独立副本 |
| 选定输入 | 589837 条目，249672538495 逻辑字节，251168231424 预计分配字节 |
| `snapshot-manifest.jsonl` | 502890 行、157256033 字节；文件与 symlink 的内容/目标及原始身份清单 |
| manifest SHA256 | `02916d53e7311a156dea04a67ec2ec0a8d683cd8ca36331f471df23947ac7436` |
| `preparation.json` | 8245 字节；最终准备回执，SHA256 `fa9c55736b282f02709c419c1c4776252dab010c243b158d6d9667f13a3661d7` |
| `preparation-execute-001.json` | 10086 字节；实际命令的 stdout JSON，SHA256 `09f8387ba1b8eca8a4b870185e38d2d185dd2db02c179714fc405a6f04bb4a0f` |
| 可用空间观察 | 执行前 1268792672256 字节，执行后 1017136730112 字节 |

选定条目还包括目录，manifest 行仅包括文件和 symlink，因此两个计数不同。
`preparation.json` 与 stdout JSON 解析后的内容相等，排版不同导致字节量和
摘要不同。协调者已用不跟随链接的 helper 核对两个小回执、stdout 摘要和
当前脚本摘要；执行 agent 另流式复核 manifest 摘要，没有重复扫描整树。

最终验证字段为 `originals_unchanged=true`、`independent_inodes=true`、
`full_snapshot_hashes=true`、`atomic_source_snapshot=false`。全部五个
runtime scope 仍为 false；缓存来源与 `source_to_binary` 仍为 UNKNOWN，
这不是 atomic snapshot 或源码到最终 binary 的完整证明。

CARLA HEAD 为 `f6cbc59bc678e441ee5e48c549ac210d2707d969`，tracked patch
为空；UE HEAD 为 `5502950e1644fc3863fbd7274150d36c7ff3523c`，原有
2218 字节 patch 的 SHA256 仍为
`606731afc4300360c80f94a038bda40cb5f1a3c4400a001444b5ea15acd4ed36`。
缓存 HEAD 为 null。原有 UE 修改已纳入独立副本并通过保全验证。

复制阶段在 18:50:53 UTC 观察到最后一个缓存库后结束，随后进入脚本自带
全量原始输入/副本 hash 与身份验证；未因复制完成而提前宣布准备成功。

## 固定编译已派发

准备与 runner 两组独立复核均通过后，已派发实际构建任务
`ctx_43b034e52877`，只使用上述 run、当前已审查的 launcher/task，
stdout 最终结果预定保存为 `build-execute-001.json`。执行前主机
available memory 观察为 94999584768 字节；固定容器仍为 CPU/jobs 2、
memory/swap 各 32 GiB、无网络/设备/GPU、只读 rootfs、独立副本挂载，
编译器、UBT、UHT 等构建工具可运行，生成的 CarlaUnreal target 不运行。

任务先执行 launcher 规定的输入/封存验证，再创建并核对固定本地镜像的
容器、运行目标 UBT 命令，最后核对实际退出、原始输入保全、输出及清理。
本节只记录任务已派发，不提前声明 UBT 已启动或新 binary 已产生；
最终结果须区分 no-op、失败和带缓存来源限制的 PARTIAL。

## 第一次真实构建失败

实际任务 `ctx_43b034e52877` 已运行一次固定入口，CLI 返回 1。
最终 `BUILD_FAILED`，阶段 `ubt`；`ubt_exit=-25`（SIGXFSZ），task/container
均返回 1。不是编译通过、no-op 成功或新基线 binary 构建完成。

```text
run/output/carla-isolated-20261203T192206Z-d544887379ec4755aa2c673104c3e761/
```

上面的 `run` 指本记录已经给出的准备目录。真实命令使用
`scripts/carla/run_isolated_baseline.py --execute --preparation-dir <该目录>`，
清理 loader 环境并保持全部已审查参数。运行开始时间字段为
2026-12-03 20:16:52 UTC，容器结束于 20:18:23 UTC；
此前 launcher 执行了规定的输入验证、封存和启动前再次验证。
目录名的时间不是 UBT 或容器实际启动时间。

| 证据 | 实际结果 |
| --- | --- |
| `action_kind` | `NO_ACTION`，compile/link/other 均为 0 |
| 选定前后 inventory | 各 41811 个缓存输入；描述符和实际摘要相同 |
| 选定产物变化 | 0，`new_binary=false`，没有 stage |
| container/UBT stdout、stderr | 四个文件均为 0 字节，未生成 `ubt.log` |
| OOM、restart | false、0 |
| 原始输入、祖先身份、回执持久化 | 验证均为 true，封存输入摘要保持一致 |
| 清理 | 完整 owner/run/image 身份核对后确认 stopped、removed，`cleaned=true` |
| 完整源码关联 | `source_to_binary=UNKNOWN`、`full_action_binding=false` |

容器完整 ID 为
`2167253b380ddf3e45a06e499696b902f61ea9a735ceb1c5e5c16b62c42ad0ca`。
保存的实际 inspect 确认固定镜像、runc、user 1000:1000、无网络/设备/GPU、
只读 rootfs、限定挂载、2 CPU、memory/swap 各 32 GiB、pids 512、
core 0、文件上限 8589934592 字节和 daemon log none，未改动限制来强行通过。

协调者用不跟随链接的 helper 核对 stdout 与 `runner-result.json`
内容相等、task-result 与 runner 内嵌结果相等，并核对下列摘要。
这次仅读取小回执及约 9.3 MiB 的选定清单，没有重复验证整个源码树。

| 文件 | 字节 | SHA256 |
| --- | --- | --- |
| `artifacts/carla-isolated-baseline-20261203/build-execute-001.json` 及 attempt 的 `runner-result.json` | 各 36615 | `241b133165e25af00da8b5047af21bc6ab278833cb0c8b6a71cb22e76783eb20` |
| attempt 的 `output/task-result.json` | 10558 | `c5398c097fc37e3740a6ecb652b0323d0c534ea083635d1f7e199da0d2314e36` |
| `output/artifacts-before.jsonl` 与 `output/artifacts-after.jsonl` | 各 9755203 | `16d49c2c29da13c059b922450cc01511f7e0ae3d3d26bcde0d8f362b2d09ee96` |

原始记录保留，不重写两个空的 `errors=[]` 数组来补充推断。当前实现对
正常返回的非零/负进程退出只写 `BUILD_FAILED` 与 raw `ubt_exit`，
没有补入结构化错误。已派发小修复，为未来结果明确写入
`PROCESS_SIGNAL`/`PROCESS_EXIT`、原始返回码及可识别的信号名，
保持历史失败、退出和产物分类不变。

## 下一步：有界启动诊断

SIGXFSZ 提示命中文件大小限制，但当前记录不能确定是哪一个文件或操作；
空日志也不证明 managed Main 一定未进入。不能因磁盘没增加 8 GiB 就排除
临时文件或匿名文件长度操作，也不能把单一信号写成 CARLA/驱动根因。

已分别派发只读源码分析与固定 `.NET` 启动诊断实现：新诊断不挂载
原始源码或准备副本，不重跑 UBT，不放宽 8 GiB 文件上限或关闭保护，
仅在固定 image 内记录版本及 `dotnet --version` 是否复现。
如复现，再在同样限制下尝试已有 GDB 的有界 syscall/signal 记录，
关联具体 FD、请求长度、返回值和回溯；工具缺失或 tracing 被隔离策略拒绝
则保留“不可用”，不安装或加权限。实现审查后再执行。

目前只读分析提供了 `.NET` 匿名可执行内存映射逻辑长度的候选线索，
尚未识别实际 image 所选 runtime patch，也没有系统调用证据，因此根因
仍为未确定。后续诊断成功不会把这次构建失败追认为成功。GPU/CARLA
runtime 仍暂停，bridge 仍 `NOT_IMPLEMENTED`。

## 进程失败记录修复已合入

`1371161`、`f626bbc` 已以 `45af592`、`d8483e0` 合入。未来 UBT 非零退出
会在 `task_result.errors` 明确记录 `PROCESS_EXIT` 或 `PROCESS_SIGNAL`，
保留原始 returncode、信号号和可识别的信号名，不据此推断根因。
顶层 `runner.errors` 仍记录启动器/校验/持久化/清理失败，两者各有用途。

宿主在提前失败返回前也会验证进程记录：缺失、重复、错误字段或
bool/float 冒充整数均拒绝；UBT 返回后的其他异常仍保留进程与异常两份证据。
尚未启动 UBT 时的 null 返回码可保留真实预检/启动异常，没有伪造信号。
失败状态和阶段、原始退出、产物分类、资源及挂载均未改变。

协调者实际运行 `make test-carla-isolated`：98 项、13.967 秒，
全部通过、无 skip。计数含准备及 runner 临时 fixture，没有运行实际构建。
独立 reviewer 已完成核对：十项定向 FakeDocker 测试、七个退出归一化边界、
十二个跨两个提前失败状态的伪造记录案例及 null/zero 检查均通过，
未发现阻断项；子进程和 Docker 状态仍是模拟，不提供实际信号根因证据。
历史 `build-execute-001.json` 及各回执未修改，首次构建仍 `BUILD_FAILED`。
固定 `.NET` 启动诊断正在实现，实际诊断和构建重试都尚未执行。

## 启动诊断交付与待修项

诊断实现 `f1ace69` 已以 `7de05fe` 合入，使用单独的
[启动诊断入口与结果说明](carla-dotnet-startup-diagnostic.md)。
它不挂载原始源码或准备副本，只运行固定 `dotnet --list-runtimes`、
`--list-sdks`、`--version`；仅首次 version 复现 SIGXFSZ 后尝试固定 GDB。
文件上限仍为 8 GiB，保留原 W^X 和容器隔离；单次容器截止 600 秒，
最多保留 64 MiB 产物。不把诊断状态写成编译或 CARLA runtime 通过。

协调者实际运行诊断与当前 runner 两组测试：83 项、1.620 秒，全部通过、
无 skip（22 项诊断 + 61 项 runner）。默认 CLI 输出 `PLAN_ONLY`，
识别当前 helper revision `d8483e0`，未联系 Docker 或创建 attempt。
真实 GDB/Python/ptrace 能力仍未测试。

| Make 入口 | 做什么 | 当前结果 |
| --- | --- | --- |
| `make carla-dotnet-startup` | 仅打印固定诊断计划 | 默认 CLI 已核对，无真实启动 |
| `make test-carla-dotnet-startup` | 临时目录/FakeDocker/模拟 GDB 测试 | 测试通过不能代替真实采样 |
| `make carla-dotnet-startup-execute` | 创建新隔离诊断容器 | 暂待下述修复和复核，尚未执行 |

独立 reviewer 复现了两个定向测试未覆盖的问题，已派原作者修复：

1. P1：实际 `artifacts` 父目录为 user-owned 0775，诊断直接把它作为
   private leaf 交给现有 helper，导致创建 attempt 前失败。应通过持有的
   no-follow 父目录 fd 创建/核对新的私有诊断根，固定全部祖先身份，
   不修改共享父目录权限，也不削弱现有构建 helper。
2. P2：GDB 投递信号失败、最终正常信号退出未确认或被 debugger kill
   的证据仍可能标为 CAPTURED。应要求无错误、明确的 SIGXFSZ 正常终止
   和无强制 kill；不完整采样保留 trace/errors 并降为 UNRESOLVED，
   在完整 task/宿主路径补回归测试。

这两个问题是临时 fixture/目标元数据核对的结论，尚未执行真实诊断。
历史构建仍失败、根因仍未确定，实际执行等待修复与定向复核。

## 诊断修复已合入

`a52860d` 已以 `306a6bf` 合入。新的私有诊断根通过持有的 no-follow
父目录 fd 创建/打开并比较身份，兼容已有 user-owned 0775 artifacts，
不 chmod 共享目录。正常采样必须无错误、未强制 kill、最终信号为严格整数
SIGXFSZ，且正常终止确认通过；部分或错误采样保留 trace/errors，标为
UNRESOLVED，不能再仅凭清理成功声明完整捕获。

协调者实际运行 `make test-carla-dotnet-startup`：32 项、0.278 秒，
全部通过、无 skip。包含祖先/根目录替换、真实权限布局和生成 GDB 脚本的
正常/错误/缺失终止信号、强制 kill，以及 task/宿主完整验证路径。
此前已通过的 61 项 runner 本次未重复运行，原构建 helper 未改。
已请原 reviewer 定向复核两项复现；仍未执行实际诊断。

当前诊断 launcher SHA256：
`b6ef0df8b54279ab2bb78e9cc0d1026ccb9cd5f9385b0835714ac340d8b25eab`；
task SHA256：
`d2b0b37b3ebfe18b33c232668b18581ca6ec5987762fffb1987e344f42256d6c`。
独立复核通过后，使用这组身份在无源码挂载的固定容器内执行一次启动诊断。

原 reviewer 随后确认 P1/P2 均已解决，11 项定向检查通过。真实权限布局
现在可创建 0700 私有根/attempt，替换根和祖先的情况会在启动前拒绝；
原先信号投递失败/缺失终止信号/强制 kill 的复现均降为 UNRESOLVED，
正常整数 25 终止仍可捕获。真实 GDB/Python/ptrace 能力仍是待测项，
不通过加权限来绕过不可用结果。

已派发实际诊断 `ctx_7d923c98fc51`，使用上述已核对脚本和固定 helper
身份，在主目录执行一次 `run_dotnet_startup_diagnostic.py --execute`，
stdout 保存到新的
`artifacts/carla-isolated-baseline-20261203/dotnet-diagnostic-execute-001.json`。
只使用新诊断输入/输出挂载，保持全部资源和保护限制。具体容器状态、
版本、信号、采样与清理结果须等实际回执；这里不提前声明复现或根因确认。

## 第一次真实启动诊断

`ctx_7d923c98fc51` 已执行一次固定入口，返回
`DOTNET_SIGXFSZ_UNRESOLVED`，CLI/task/container 均为 0。这表示诊断完成但
未定位根因，不是编译通过。实际 run 为：

```text
artifacts/carla-dotnet-startup/dotnet-startup-20261203T212855Z-f4b0f1eee6ba4a4893fb7dbc1989ec5e/
```

| 观察 | 实际结果 |
| --- | --- |
| `--list-runtimes` | 返回 0；列出 Microsoft.NETCore.App 与 Microsoft.AspNetCore.App 8.0.31 |
| `--list-sdks` | 返回 0；SDK 8.0.425，两个 SDK 元数据文件的 hash 已留存 |
| 首次 `--version` | 返回 -25 / SIGXFSZ，stdout/stderr 为空，8 GiB 文件限制未变 |
| 条件 GDB | 返回 0，但脚本记录 `Unknown syscall name 'memfd_create'.` |
| 完整采样 | false；没有启动 inferior，没有 FD/长度/返回值或加载 runtime 映射证据 |
| 所选 runtime、原因 | UNKNOWN、UNRESOLVED；版本清单不代表加载映射 |
| 清理与保全 | 容器 stopped/removed 确认，任务源码及祖先身份保留，回执持久化成功 |

GDB 的 Python 脚本捕获并记录异常，因此 GDB 返回 0 不表示采样成功。
`gdb_capture_errors` 保留上述错误，原始 trace 为 `GDB_UNAVAILABLE`，
`normal_signal_termination_confirmed=false`、最终信号为 null、无强制 kill。
本次未触及准备副本或原源码、未改限额/保护、未运行 UBT 或 GPU。
同样限制下独立 `.NET` 命令复现 SIGXFSZ，说明应继续从启动过程定位，
仍不能据此给出第一次 UBT 的具体系统调用因果结论。

协调者使用不跟随链接的 helper 核对 stdout 与 runner-result 相等、
task-result 与内嵌结果相等，并复查小回执、trace 和版本日志：

| 文件 | 字节 | SHA256 |
| --- | --- | --- |
| `dotnet-diagnostic-execute-001.json` 与 run 的 `runner-result.json` | 各 23237 | `abdb97453beaa870a4ea519e1c66a98184e541d551cd1035321dfb40574bec59` |
| run 的 `output/task-result.json` | 7464 | `942e2aef82e32b0c55cbd3b0895cef205877fd679e8d8c4498d3f1e7ad1b5726` |
| run 的 `output/gdb-evidence.json` | 358 | `374ee3ff0eb8eecca49957d7656ba605359a16af5bf427c6cbb8f42fa3cedc9d` |

实际容器 ID：
`8124a592981a69162c2cf71484eab6a828daded5d995e6090b3cd6368c5154c5`，
exit 0、OOM=false、restart=0。固定隔离、两处 task/output 挂载、8 GiB
文件上限均由保存的 inspect 留存；本次 attempt 文件总量为 105225 字节。

## 系统调用名称兼容修复

已核对官方 GDB “Set Catchpoints” 手册：`catch syscall` 可直接使用编号，
用于名称数据库不完整的情况。Linux v6.8 UAPI
`include/uapi/asm-generic/unistd.h` 的第 137、675、863 行给出
`ftruncate=46`、`memfd_create=279`；本机 ARM64 头文件使用该通用表且数值一致。
这些是 Linux AArch64 编号，不能直接用于其他架构。

来源标识（只读核对，不执行下载内容）：

```text
https://sourceware.org/gdb/current/onlinedocs/gdb.html/Set-Catchpoints.html
https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/plain/include/uapi/asm-generic/unistd.h?h=v6.8
/usr/include/aarch64-linux-gnu/asm/unistd.h:25
/usr/include/asm-generic/unistd.h:137
```

已派原作者补精确编号、架构核对和“名称表缺失但编号可用”的回归，
另一 agent 只读核对真实结果与下一步证据边界。尚未执行第二次诊断，
不会安装新调试器、增加权限、改 W^X/文件上限或直接重跑整个构建。

固定编号修复 `4d1c05c` 已以 `6d889d3` 合入，保留 name/number/catchpoint、
线程及阶段依据；Linux AArch64 未确认时停止，不强制切换目标架构。
系统调用尚未返回时收到信号，会单独保留 pending ENTRY，不编造返回值。
宿主核对架构/编号摘要与实际 trace 一致。原 reviewer 正在定向检查。

协调者实际运行 `make test-carla-dotnet-startup`：40 项、0.484 秒，
全部通过、无 skip，使用无名称数据库的模拟 GDB、跨线程交错和提前信号
等回归。未重复运行未变更的 runner 测试，未执行第二次真实诊断。
新 launcher SHA256 为
`9ae3d48bae36e269ffdc34fe177c607f92e52fffdc89e322c19239f27471e472`，
task SHA256 为
`127ca6b2a971eb76eac45cd83a15c56a62d4e8341b5026db43803806ffa87af8`。

原 reviewer 已完成十项定向检查，确认架构 guard、两个独立编号
catchpoint、覆盖 x0 后的参数保留、跨线程配对和返回前信号的 pending
ENTRY 均符合要求，未发现执行阻断项。已派发 `ctx_83a3bdbac0f6`
执行第二次真实诊断，stdout 独立保存为 `dotnet-diagnostic-execute-002.json`。
它不覆盖第一次回执，也不重跑 UBT。真实 ptrace/编号断点支持和最终
采样结果以这次实际回执为准，不能由模拟测试推定。

## 第二次真实诊断捕获完成

`ctx_83a3bdbac0f6` 已执行一次固定入口，得到
`DOTNET_SIGXFSZ_CAPTURED`，CLI/task/container 返回 0。这表示完整采样完成，
不表示根因已独立验收、UBT 编译或 CARLA runtime 已通过。
实际目录为：

```text
artifacts/carla-dotnet-startup/dotnet-startup-20261203T215325Z-739349d7bee7462a8b6ffb11908efcd1/
```

协调者已只读核对 stdout=runner-result、内嵌 task=task-result，
并复查 trace 与原始 GDB 文本、下列完整摘要。未重复源码验证或运行新工具。

| 证据文件 | 字节 | SHA256 |
| --- | --- | --- |
| `dotnet-diagnostic-execute-002.json` 与 run 的 `runner-result.json` | 各 24193 | `511558de2fc3d86959b23adfbd9060ba6dc113891454c7f763ff223e08d80446` |
| `output/task-result.json` | 8375 | `8d01ff8d687cca7b2f229bace4180b789f13c38da8e06c7ddbba39c97cb40e10` |
| `output/gdb-evidence.json` | 11730 | `62e5df0896bbd025bfed72fe01ff329fe622d2b076666f06e67217512543d846` |
| `output/gdb.stdout` | 1190 | `c118797105ec593c859e1d79d8c70d72a07760ff6e67a7b234d94780a442469a` |

### 实际捕获到的步骤

1. 未经 debugger 的 `dotnet --version` 仍返回 -25 / SIGXFSZ。
2. GDB 确认 Linux/aarch64，成功创建编号 279 和 46 的独立断点。
3. `memfd_create` 入口名为 `doublemapper`，实际返回 fd 8。
4. `ftruncate(fd=8, length=2199023255552)` 的入口参数被保存；实际返回 -27，
   原始 GDB 文本同时记录 call 和 returned，`pending_syscalls=[]`。
5. 随后在 `ftruncate64` 的 syscall 返回位置停于 SIGXFSZ，最后正常因
   信号 25 退出，未强制 kill，trace `errors=[]`，环境/限制核对通过。

fd 8 的 link text 为 `/memfd:doublemapper (deleted)`，device=1、
inode=1638943、size=0；创建返回、truncate 入口和信号采样保持相同身份。
请求的 2199023255552 是 2 TiB 逻辑长度，超过实际保留的
8589934592 字节（8 GiB）`RLIMIT_FSIZE`。这是匿名文件长度操作失败，
不能写成磁盘已写入或内存已驻留 2 TiB。

12 帧回溯从 `ftruncate64` 经 CoreCLR、`coreclr_initialize` 到 hostpolicy。
本次已通过实际 maps 的 device/inode 与 image 文件哈希关联加载路径，
所选 CoreCLR 因此为 `OBSERVED_CORECLR` 8.0.31，区别于第一次仅列安装清单：

| 实际加载文件 | 字节 | SHA256 |
| --- | --- | --- |
| `Microsoft.NETCore.App/8.0.31/libcoreclr.so` | 6702064 | `a81655891bbae0c5e937b7a159fa508c1534893e2d2e4b8bb7175fe2faad8a8a` |
| `Microsoft.NETCore.App/8.0.31/libhostpolicy.so` | 296504 | `2a065118702c0c5754434c8013194200c2cab733174cb2332650ea69ddaa1aaf` |

容器完整 ID
`ca9c52e3aa21b747c3de1fc6d6713bf01ee0a6144f8971c5fb1cd5299f580979`
已核对 stopped/removed，OOM=false、restart=0。只有新 task/output 挂载，
固定资源与 W^X/权限保护均未改变；最终 attempt 总量 126303 字节，
可用空间 1016249430016 字节。没有构建重试、旧回执改写或 GPU/runtime 执行。

### 后续证据评估

诊断脚本仍保留 `cause_confirmed=false`、`cause_status=UNRESOLVED`，
等待独立评估，不回写采样原件来“升级”结论。已派一位 reviewer 核对
匿名逻辑长度/文件限制/返回码/信号的因果链及首次 UBT 的推断边界；
另一位只读评估兼容启动的最小资源策略。

下一项候选实验是单独、明确记录的启动限制对照，不挂载源码、不关闭 W^X，
保持内存、CPU、网络、权限和产物界限；需先讲清修改进程文件长度上限后
哪些约束仍是硬限制、哪些依赖监控。当前没有执行这种改动，
也不将采样成功追认为首次构建成功。

独立 reviewer 已复核第二次真实 trace：匿名文件身份、请求长度、实际
call/returned/信号顺序与回溯共同建立了本次 `.NET --version` 的直接失败
机制。返回位置在 libc 的 errno 转换指令之前，因此观察到的是内核
`-EFBIG`（-27），不是已经完成的 libc `-1/errno=27` 返回。
保存的 SIGXFSZ siginfo 与 Linux 该路径发送信号的方式一致，未发现另一条
独立信号来源的证据。实际 RSS/blocks 未测量，不以逻辑长度推断物理占用。

读取到的内核 release 为 `6.17.0-1032-nvidia`，未核对其精确 vendor
源码。上游 Linux v6.17 的 `fs/attr.c`、`mm/shmem.c` 和 `mm/memfd.c`，
以及公开 .NET v8.0.31 的 `doublemapping.cpp` 与
`executableallocator.cpp` 支持这一机制解释；这不证明 image binary
必然由该 tag 构建，也不把未符号化的帧强行标为具体源码函数。

独立结论支持下一项有界启动对照：只将进程 fsize 软/硬上限明确设为
实际请求的 2199023255552 字节，保留 8 GiB 控制组和原始失败回执。
但 `RLIMIT_FSIZE` 按进程作用于多类文件，这会同时改变普通文件的长度
上限，不能声称仍有 8 GiB 普通文件硬限制或 memfd-only 例外。
另一 agent 正在给出保留日志、产物、tmpfs、内存、磁盘余量/增长监控的
最小实现方案，目前仍未改限额或执行该处理组。

该结论只针对诊断中的启动失败。首次未追踪 UBT 的具体 syscall、
后续编译是否通过、源码到 binary 的完整关联以及驱动/UE/CARLA/GPU
runtime 均未因本次诊断自动通过。

## 固定启动处理组开始实现

资源策略评估已完成，具体实施边界见
[文件长度启动对照计划](carla-dotnet-fsize-treatment-plan.md)。
选择在现有四个诊断文件内增加固定 `startup-fsize-2tib` profile，
默认仍是 8 GiB control、只打印计划。新 profile 仅运行同一
`dotnet --version`，明确记录 2 TiB fsize 软/硬上限；不运行 GDB/UBT。

其他隔离、内存、CPU、tmpfs、截止时间和捕获流预算不变；增加有界宿主
监控，即使进程不输出也核对直接文件、分配量、磁盘余量和实际采样间隔。
普通文件 8 GiB、attempt/观察磁盘变化 64 MiB 属于采样停止/验收阈值，
不标为内核硬限额；共享磁盘归因、未链接文件和停止超出的局限写入计划。
当前开始实现与临时测试，实际限额仍未改变，处理组尚未执行。

固定处理组实现 `ab5523b` 已以 `e90854b` 合入，默认 control 的 8 GiB
及已审查构建 helper 保持不变。处理组只运行版本命令；宿主 watcher
直接在 attached selector 循环中运行，没有后台线程和并发清理。
其采样/失败/关闭状态、实际间隔、文件/分配/磁盘极值由宿主记录并验证。

协调者实际运行 `make test-carla-dotnet-startup`：60 项、0.975 秒，
全部通过、无 skip；含控制组回归、静默进程、逻辑/分配边界、监控异常、
身份漂移、只清理自身容器和持久化失败。处理组默认 CLI 已输出
`PLAN_ONLY`、精确 fsize、唯一 version 命令及监控策略，没有启动容器。
独立 reviewer 正在检查该实现，实际处理组尚未执行。

`make carla-dotnet-startup-treatment` 仅打印处理组计划，
`make carla-dotnet-startup-treatment-execute` 才会执行；原 control 入口不变。
新 launcher SHA256：
`11f95cf9526fdc29312d73b4873a4d16e3d8e400be2535ebb2f216d355bffd05`；
task SHA256：
`2197889911bf9b68a5675e243a571af634ab458b80eeef33adf0eb96202944c0`。

独立 reviewer 的十三项定向检查通过，未发现 profile/镜像/环境/权限等
额外变化，但复现了一项最终报告空间遗漏：监控观察值恰好达到 256 GiB
余量、64 MiB 文件系统可用量损失阈值时，原实现仍会写入最终报告并标通过，
报告自己的分配量使两个验收阈值在最后一次检查后确定性越界。
这不属于不可避免的采样间隙，已派原作者把报告预留同时计入
free reserve/free-loss 与已有 aggregate 预算，补完整宿主路径边界回归。
处理组执行继续等待该项修复及复核，实际限额尚未改变。

最终报告预留修复 `8217ced` 已以 `230e9de` 合入。通过前保留 1 MiB
逻辑量、2 MiB 分配量空间；后者同时计入 observed min_free 及 max_free_loss，
不足时生成失败报告，不因版本命令成功而通过宿主验收。原 reviewer 已安排
复核其精确边界，没有扩张其它监控或资源范围。

协调者实际运行 `make test-carla-dotnet-startup`：64 项、0.984 秒，
全部通过、无 skip，新增完整宿主路径的原错误边界、各指标差一字节拒绝、
free-loss-only 拒绝及恰好预留足够空间的接受验证。实际处理组仍未执行。
新 launcher SHA256 为
`8b8ddd3039f7b9bf25810575b3b80444ee04633b7f521cadfab90d801c5a2449`，
task 与构建 helper 哈希未变。

原 reviewer 已复核原误通过场景及四项定向边界：现在保留版本返回 0，
同时因最终报告空间不足判宿主失败；足够预留的接受场景实际报告分配量
16384 字节、序列化 13714 字节，符合预留值。未发现新的执行阻断项。

已派发 `ctx_40c6ba0e9ce3` 执行一次固定 `startup-fsize-2tib` 处理组，
使用上面核对的脚本身份与宿主监控，stdout 独立保存到
`artifacts/carla-isolated-baseline-20261203/dotnet-fsize-treatment-execute-001.json`。
这次明确变更仅该启动实验的进程文件长度上限；原 8 GiB 控制组、准备副本、
历史失败回执和 UBT 构建策略均不改。执行结果及监控/清理以实际回执为准。

## 固定启动处理组通过

`ctx_40c6ba0e9ce3` 已执行一次新 profile，CLI/task/container 均返回 0，
状态 `DOTNET_FSIZE_TREATMENT_PASSED`、`errors=[]`。只运行
`/usr/share/dotnet/dotnet --version`，实际输出 `8.0.425\n`，共 8 字节，
stderr 为空、无信号/超时/捕获错误。任务与三份实际 inspect 均记录
fsize 软/硬值 2199023255552，其余环境/镜像/权限/W^X/资源不变。
真实 run：

```text
artifacts/carla-dotnet-startup/dotnet-startup-20261203T225619Z-1e2f9a14636042bc9898f8d591d293f1/
```

| 文件 | 字节 | SHA256 |
| --- | --- | --- |
| `dotnet-fsize-treatment-execute-001.json` 与 run 的 `runner-result.json` | 各 19527 | `d41974eeb7f896e4293e28e2b4b936f4f95d41e7efd35b3f46686cc4cca45991` |
| `output/task-result.json` | 2722 | `b6119b9390c62c120f97467f69a6c0663fb4c330364d33a682c5ce9c12485c3a` |
| `output/version.stdout` | 8 | `02001ed6d93a3044be97ce543dc812ae0bd32c45046a71286cd34798bfed45ca` |

宿主 watcher 留存 6 个样本，最大实际间隔 0.101333005 秒，最大单文件
38730 字节、累计逻辑量 71478 字节、累计分配量 106496 字节，
最少可用空间 1015931539456 字节、最大观察可用量减少 258048 字节。
无监控错误，finished/closed=true、active=false；最终报告空间预留通过。
最终 run 的逻辑文件量 91005 字节，含目录分配量 126976 字节，
外部 stdout 19527 字节另存。观察到的文件系统变化不能全部归因给本次任务。

协调者已只读验证两份结果相等和 task 内嵌一致，重新执行保存证据的
`validate_result`、`validate_watchdog`、`validate_report_headroom`，并核对
上述完整 hash。此步骤只读小文件，未启动新 `.NET` 或重新扫描源码。

容器完整 ID
`405665e28f2489e4e64cf944adc6246f7db26857eb46ef42733c2579eac62023`，
exit 0、OOM=false、restart=0，完整身份确认后 stopped/removed。
task source、祖先身份及回执持久化均通过。处理组无源码挂载、GDB、UBT
或 GPU/runtime；新 run 未观测映射，所以 selected runtime 仍 UNKNOWN。
原 8 GiB 控制及第一次构建失败保持原样，不回写 `cause_confirmed` 等字段。

## 进入隔离构建兼容策略实现

真实处理组的通过与控制组失败支持 `.NET` 启动文件长度障碍的解释；
已安排独立 reviewer 比较两组真实记录，核对变量、监控及推断边界。
新的构建实施契约见[UBT 进程长度计划](carla-dotnet-ubt-fsize-plan.md)：
默认控制不变，增加显式 `dotnet-fsize-2tib`，进程限额与 8 GiB 文件取证/
stage 验收上限分离，保留 CPU/内存/输出预算和原始输入保全，并增加宿主
静默期间的磁盘监控。不声称子进程仍受 8 GiB 生成硬上限。
当前开始实现、临时测试和审查，尚未进行新 UBT 尝试。

独立 reviewer 已完成真实控制/处理组比较，未发现证据阻断项。保存的全部
HostConfig 结构对照只有预期 fsize 和新 attempt 的挂载来源路径不同，
镜像、工具 hash、命令、cwd、环境、挂载目标/模式及其它隔离资源相同。
版本命令的这项启动障碍已移除；不延伸为 UBT 或运行时已通过。

独立小型元数据核对得到 11 个普通文件、91005 逻辑字节、126976 分配
字节（含目录）；最终报告 19527 字节、分配 20480 字节，符合预留。
71478 的报告前逻辑量加 19527 等于最终 91005；磁盘变化监控、报告预算、
身份保护和清理一致。没有因此重跑诊断、扫描大树或改写历史结果。
该结论及后续原始输入封存、profile/取证限额分离和监控前提已同步实现 agent。

## 构建兼容实现与联合验证

实现 `b033190` 已以 `5342f3a` 合入；其本地 alignment parent 不合入，
只整合四个原构建文件的 feature 差异。新增固定 `dotnet-fsize-2tib`、
独立 2 TiB 进程限额和 8 GiB 取证上限；其它 UBT 命令和资源/隔离保持。
宿主磁盘监控在既有 attached 循环中运行，1 秒目标/5 秒最大观察间隔、
64 有界样本、256 GiB 余量和 64 GiB 观察增长，并预留 8 MiB 报告分配空间。

协调者核对默认接口/隔离差异后，在诊断入口只追加精确 helper 哈希对
`b033190`，旧版本记录保留，未绕过身份检查。当前诊断 plan 正常识别新对，
独立 reviewer 也确认默认命令和三参数创建 argv 与旧版本逐字节相同，
五参数 inspector 与旧 transport 调用及诊断的默认自定义接口兼容。

协调者实际联合运行准备、构建、诊断三组临时测试：180 项、16.713 秒，
全部通过、无 skip（37 + 79 + 64）。两个新/旧用途的真实 CLI 计划均为
`PLAN_ONLY`，未联系 Docker。独立 reviewer 的十五项定向检查通过，
未发现执行阻断项，确认输入/封存/原始文件及输出分类验证保持。

| 当前文件 | SHA256 |
| --- | --- |
| `run_isolated_baseline.py` | `95d324f6387ca16a68a17182752e980f894a811e25d73b34a7390eb76a2bfa45` |
| `isolated_build_task.py` | `ec45f713bdfd18f3f6b937449d3ea48f2f9fb5c1bfb74b8843c87469af95b51b` |
| 追加精确 pin 后的 `run_dotnet_startup_diagnostic.py` | `500d5a63aeb7c74943232ff3cdb1a80207a9345b791b6c60ec44a0efa7a26db2` |

新增 `make carla-isolated-build-dotnet` 只计划，带 `-execute` 的独立目标
才运行，仍要求 `CARLA_PREPARATION_DIR`；原控制入口不变。
接下来只安排一次固定新 profile 尝试，先重新执行 launcher 的完整输入
验证与封存，不把联合测试或启动处理组当作 UBT 已通过。

helper pin、Make 入口和契约补充已提交 `64e136a`。已派发实际第二次
构建任务 `ctx_96dcecd70b1f`，使用同一独立准备副本和已审查新 profile，
stdout 独立保存为 `artifacts/carla-isolated-baseline-20261203/build-execute-002.json`。
任务先执行完整输入/封存校验；本节仅记录已派发，不声称容器或 UBT 已启动。
不覆盖首次失败，不运行生成的 CARLA target 或 GPU/runtime。

## 第二次隔离 UBT：启动通过，SDK 注册失败

执行 agent 恢复模型 API 连接后，原任务完成，未停止或重复启动构建。
本次 CLI 返回 1，UBT/task/container 返回普通退出码 6，
`BUILD_FAILED`、阶段 `ubt`。`task_result.errors` 正确保留
`PROCESS_EXIT/raw_returncode=6`，没有终止信号。它已进入 managed UBT，
不再以先前的 SIGXFSZ 结束，但还未开始编译/链接，也没有新 binary/stage。
实际 attempt：

```text
run/output/carla-isolated-20261203T234203Z-dcdaefcd71c14f77ba1f437e94847b15/
```

`run` 仍为既有独立准备目录。日志开始于 2026-12-04 00:37:09 UTC，
容器结束于 00:37:53 UTC；目录命名时间不是实际 UBT 启动时间。
真实错误是 `ArgumentException: The value cannot be an empty string. (path)`，
stack 指向 `UEBuildPlatformSDK.SetupManualSDK` 的 `Directory.CreateDirectory`。
compile/link/other 均为 0，41811 个选定缓存输入的 before/after 摘要相同，
`new_binary=false`、来源关联 UNKNOWN、缓存仍 `CACHED_UNPROVED`。

| 文件 | 字节 | SHA256 |
| --- | --- | --- |
| `build-execute-002.json` 与 attempt 的 `runner-result.json` | 各 52840 | `418b6d021611097db602a3138d128eecfb45182b43a9907c9bb12c2c751d5606` |
| `output/task-result.json` | 10991 | `3593325fb2fb1b8cf114a19fe9a4d30e53dc12709547fc9c87963905b3533b56` |
| `output/ubt.stdout` | 2059 | `954e3cbccd8641f3318f4a4df7eff6d844a8dc49d53ab39247bedbf4401123c5` |
| `output/ubt.log` | 3538 | `27df4abc4d57a1bb032206bf3b475a6a355aeb9bffc5446a623b33687e79b721` |

协调者只读核对结果/内嵌 task 相等及小回执/日志摘要，复验保存的宿主
monitor 与最终报告空间条件。宿主观察 92 次、保留末 64 次，最大间隔
1.003334710 秒，最小可用空间 1015360843776 字节，
最大观察空间减少 102457344 字节，无监控错误，finished/closed=true、
active=false。原始输入、祖先身份、封存摘要和回执持久化均通过。

容器完整 ID
`36d89290811cfdd06fa775524ff781a52092f7aff49aa166ed89436ea5b92a97`
确认 stopped/removed，OOM=false、restart=0。实际 profile 2 TiB
软/硬值、8 GiB 文件取证上限及其余资源/隔离均匹配，没有运行生成的 target
或 GPU/runtime。原始准备及第一轮失败记录未改。

## 修正显式空 SDK 变量

隔离脚本当前把 `UE_SDKS_ROOT` 显式设置为空字符串，这是配置错误。
读取相应本地源码后可见：

- `Shared/EpicGames.Build/UEBuildPlatformSDK.cs:1366` 按 `SDKRoot != null`
  判断 AutoSDK 启用，空字符串仍满足。
- 同文件 `:1409` 在变量为空时返回空的 platform SDK 路径。
- 同文件 `:1558` 的 manual SDK 设置分支在 AutoSDK 启用时对该路径 mkdir，
  与日志的 `:1566` 异常一致。
- `UnrealBuildTool/Platform/Linux/LinuxPlatformSDK.cs:191` 已有树内 SDK
  搜索逻辑，`LINUX_MULTIARCH_ROOT` 未指定时会尝试现有版本目录。

下一项修复是从固定清理环境中完全省略 `UE_SDKS_ROOT`，不继承 host 值，
不指定新的任意目录、不安装 SDK，也不修改 UE 的 C++/C# 源码。
构建与启动诊断环境一起同步，精确 helper pin 按新提交身份更新，
补实际小型子进程验证及漂移拒绝测试。两个 agent 已分别处理独立
日志/源码评估和最小修复，新的 UBT 尝试尚未派发。
日志中的缺失 setup/unsetup 是 AutoSDK hook 查找，不能据此认定现有
ARM64 工具链缺失，更不能为此下载或安装依赖。

独立 reviewer 随后确认同一日志/源码链，最小修复无需引擎 patch、
SDK 安装或权限变化。环境修复 `9238b6b` 与精确 pin `7905b0d` 已分别以
`554e037`、`707ebc5` 合入；本地 alignment parent 不合入。
两个固定环境仅各删一项空变量，构建 runner、profile、命令、限额和监控未改。

协调者实际运行构建/诊断两组测试：148 项、4.405 秒，全部通过、无 skip
（81 + 67）；准备脚本未修改，本次没有重复其大目录校验或临时测试。
测试通过真实小型 Python 子进程和 `env -i` 边界确认宿主 sentinel 不继承，
并拒绝重新引入空/非空变量。四个 CLI/profile 默认计划均通过，
诊断识别精确 helper revision `9238b6b`。旧 hash 对即使匹配历史文件，
仍因环境不一致被新诊断拒绝，未绕过防护或改写旧环境回执。

| 当前变化文件 | SHA256 |
| --- | --- |
| `isolated_build_task.py` | `46e54880e3dc939f8fa626b58a83c10b6dbfa94c424883c9e07dbd771b6f4251` |
| `dotnet_startup_diagnostic_task.py` | `6c4046e0e9d9fe0cd69a71575090149bd628506dd34c12b17c1135458ba73da3` |
| `run_dotnet_startup_diagnostic.py` | `c56c8803ea4eb406843fc205323cf2050a222d7e8dc9c84e72f8cab77966091a` |

原 reviewer 正在定向复核实际修复及 pin/环境一致性。第三次 UBT 任务尚未
派发，通过后仍先做规定的输入验证；若前次运行导致副本缓存变化，会保留
验证失败，不自动修复副本、重签清单或另复制大目录。

原 reviewer 已完成五项定向测试，确认省略/不继承、两个环境同步、
旧 hash 与新环境混配拒绝、精确 pin 均符合要求，未发现阻断项。
已派发第三次实际任务 `ctx_edabe4d3c9e5`，只使用已审查 SDK 环境修复，
stdout 新建 `artifacts/carla-isolated-baseline-20261203/build-execute-003.json`。
先按原规定做输入验证，不提前声明 SDK 注册或编译已通过。

## 2026-12-04 第三次 UBT 成功，保留部分来源限制

任务 `ctx_edabe4d3c9e5` 沿用原执行会话完成，CLI/task/container/UBT 均退出 0，
无信号、无错误。最终 `BUILD_OUTPUT_PARTIAL`、`source_to_binary=PARTIAL`，
`full_action_binding=false`；不是全量 clean rebuild 或 runtime 验收。
模型 API 重连没有造成任务重复执行。

实际 attempt：

```text
run/output/carla-isolated-20261204T011409Z-0c0a5b31772c484e905c6afc7b4a0138/
```

`run` 仍为已有准备目录。容器实际开始于 2026-12-04 02:09:25 UTC，
结束于 02:40:51 UTC。UBT 自报总执行 1799.86 秒，日志末尾有
`Link (lld) CarlaUnreal`、`WriteMetadata CarlaUnreal.target` 和耗时。
LinuxArm64 SDK 已注册 buildable，使用树内 `v23_clang-18.1.0-rockylinux8`
及原生 clang 18.1.8；`UE_SDKS_ROOT` 在实际固定环境中缺席。

日志标签重数为 compile 477、link 1、other 34；各 41811 个选定 before/after
文件中有 18 项内容变化。相同 hash 不证明未重新执行，日志标签也不是
完整执行动作图。binary 和 receipt 均有新内容，stage 与隔离输出完全一致：

| 本次产物 | 字节 | 完整 SHA256 |
| --- | --- | --- |
| `CarlaUnreal` | 196052224 | `fffbd77ad2d71bb1cd0f9d992435ee8791b227b7c8a4a323018a380e8ca2ac2b` |
| `CarlaUnreal.target` | 75607 | `7c1e8dd096a729093161a732017fdb3b9f9ad1e7b5e09d43602d75ec9560a831` |

构建前 binary 的 hash 为 `c9defcb3...d99a3e8`，前 receipt 为
`486ef4d9aa96006f996756b057c20bde53862e02413800b8d256ebfdd5283c50`。
当前新输出不追认旧 binary 来源。stage 的 ELF64 little-endian AArch64，
CarlaUnreal / Game / LinuxArm64 / arm64 / Development 回执验证通过。

| 实际证据文件 | 字节 | SHA256 |
| --- | --- | --- |
| `build-execute-003.json` 及 attempt 的 `runner-result.json` | 各 58859 | `bc1cde3e4f6b1ad9a4a06e84c990952d01e3b905e0db983b61070d66f71fac3f` |
| `output/task-result.json` | 16546 | `4540b454c56b12ca7d6311e3598586c36aa005f1885483d53afd4960cfb0cc12` |
| `output/ubt.stdout` | 32735 | `76456477514a2ba9a54c774c9cea4d155858a4ff8d14d3a88eb7da5c0ee87edf` |
| `output/ubt.log` | 242331 | `05a6da74206d1152170d3360e28f04e6f58716d18049607444f3f5e3cece4933` |
| `output/ubt.json` | 944977 | `e86294d5ab4fbefd3edb6dd969ca81bee96b9a88be2698ec6497fdb7e5ea3dea` |
| before inventory | 9755203 | `16d49c2c29da13c059b922450cc01511f7e0ae3d3d26bcde0d8f362b2d09ee96` |
| after inventory | 9755203 | `2e6bd065ae34be740a7c96417dde4eb7295586973c9913f1b6548316bb62937b` |

协调者只读复查小回执/日志和前后清单，单独 hash 两份新 stage 与当前隔离
输出，核对 binary/receipt、新旧差异及动作分类，没有重读整树或重新运行构建。
独立 reviewer 随后核对同样的产物和原始日志、实际 inspect、monitor、
封存/清理记录，未发现阻断项，确认达到本次隔离 compile/link/new-output/stage
验收。原始文件保全依据是 launcher 已执行的完整验证，不表述为本次又独立
全量审计了 233 GiB；raw JSON 也不是签名信任锚。

宿主 monitor 1884 次，保留末 64 次，最大间隔 1.003596116 秒，
最小可用量 1014976004096 字节、最大观察减少量 1470672896 字节，
无错误、finished/closed=true、active=false，最终报告预留通过。
原始输入与祖先身份保全、全部外部封存摘要、task source 和报告持久化均通过。
容器完整 ID
`c110145bb5b6671f3926c77efc34e960a18082b34f294cb2f94db9a6e08ab7df`
按 owner/run/image 身份确认 stopped/removed，OOM=false、restart=0。

进程 fsize 精确 2 TiB，取证/hash/stage 每文件上限 8 GiB，CPU/jobs 2、
memory/swap 各 32 GiB 和其余既定隔离均保持。磁盘仍为采样停止/验收条件，
不冒充配额；子进程继承 2 TiB，不声称编译器有 8 GiB 生成硬限额。
生成的 CarlaUnreal 没有运行，bridge 仍 NOT_IMPLEMENTED，全部 runtime flags false。

缓存对象/PCH/库来源及完整 action/input 绑定仍未证明，历史 001/002 失败
不升级。构建后的 snapshot 已合法变化，不再是 pristine 准备副本；
不自动重复前置校验、重签 manifest、修复或再次构建。下一步以冻结的本轮
证据为基础，核对新 binary 对应的 VulkanRHI 编译上下文，再决定默认关闭的
真实 bridge 接入范围；GPU/runtime 保持暂停。

上述只读上下文报告已以 `e636dc4` 合入：
[build003 VulkanRHI 编译上下文](carla-vulkan-build003-context-20261204.md)。
它确认了本轮 VulkanRHI unity/Pipeline/Debug、`Engine.Cpp20` PCH、response/
link 输入和原始 dirty `VulkanPipeline.cpp` 的窄关系，同时明确完整宏展开、
每个 action 的输入绑定、缓存来源和运行时 callback 状态仍 UNKNOWN。
独立语义复核 `ctx_466cb5ce60e2` 已完成，回执 `msg_449d30aa6dc9`
未发现待修正问题。复核确认实际使用 `Engine.Cpp20` PCH，Debug 位于
unity1、Pipeline 新增到 unity3，链接输入保留四个 unity 对象并移除
原独立 Pipeline 对象；条件宏文本不等于最终有效宏或运行时状态。

主工作区随后复核上述报告 SHA256 及表内全部 37 份小证据文件，
共 2790723 字节，大小和 SHA256 全部一致；逐级 no-follow 读取并比较
读取前后身份，通过。没有重读两份 inventory、大 binary、PCH 或对象，
没有执行报告中的脚本或链接脚本。报告内容保持不变，保留其原始读取收据。
本轮收尾仅更新说明和待办，不将窄关联升级为完整来源证明、真实 bridge
接入或运行验收；GPU/runtime 继续暂停。

后续 owner/admission 阶段已以 `2f0e653`、`1a52667` 合入可复用原生组件与
未应用的六文件 UE hook 提案，见[阶段计划](carla-owner-adapter-plan-20261204.md)、
[学习说明](carla-owner-adapter-learning-20261204.md)和
[实施报告](carla-owner-adapter-implementation-20261204.md)。
首次审查发现失效销毁凭证仍报告可用的 P2；修正补上5项回归，独立复审
`ctx_28795854c2a0` 确认解决、无新增具体问题。

主工作区 `make carla-owner-adapter-check` 通过，六份原始源码共357351字节
身份一致，补丁只在临时副本应用；`make test-carla-compat` 实际349项通过、
无skip，包含新增17项。`make -n test-carla-owner-adapter` 仅核对命令接线。
真实补丁仍 UNAPPLIED/UNBUILT，启用分支有编译阻断；原始 UE、已使用的
snapshot、stage 及其历史证据未修改或重建，bridge仍NOT_IMPLEMENTED。
producer穷尽、token前对象寿命、callback锁序、失败/直接析构后清理、实际
worker join及有效编译宏仍未证明；没有因CPU通过而启用profile或GPU/runtime。

再后续并行A/C实现已分别以 `8337eae`、`1a86e26` 合入，并通过独立审查：
三阶段退出与直接Destroy先到的明确拒绝见
[生命周期记录](carla-lifecycle-integration-20261204.md)，外部父任务准入及
token前对象寿命缺口见[producer证据](carla-producer-lifetime-integration-20261204.md)。
主工作区完整兼容374项通过、无skip（31.244秒），六文件owner补丁身份/
应用检查通过。B路callback已交付并待独立审查，未计入本检查点；未应用引擎补丁、未重新编译
或运行已封存产物，全部runtime/profile标志保持false。

B路callback修复随后以 `c61a918`、`0da43ec` 合入，独立审查无正确性阻塞，
格式整理前后实际应用源码172268字节/hash相同。协调者补丁只读检查通过，
24份sink源码/592656字节身份和59个区间位置匹配；完整兼容396项通过、
无skip（37.629秒），包含B22项。见[callback学习说明](carla-callback-state-learning-20261205.md)。
G/W/V后续实现尚未交付；该结果不改变build003缓存来源PARTIAL，不更新或
运行历史产物，也不表示真实callback传递锁序、完整UE或GPU/CARLA已验收。

后续G/W/V组件经独立审查和W两项修正复审后已合入：外部父任务controller、
一份共用专用线程队列，以及真实Vk类型快照/结果适配。详见
[能力清单](carla-capability-completion-plan-20261205.md)及
[学习说明](carla-worker-vulkan-learning-20261205.md)。
主工作区W/V组合421项通过，新增G后432项通过、无skip（61.712秒）；
G补丁身份/默认应用检查通过，三份新旧临时应用源码完整字节/hash相同。
这里只运行有界CPU fixture及选定真实片段配合shim，没有应用引擎补丁或
运行Vulkan/驱动/GPU/CARLA。H实际UE接线仍待实现，历史build003缓存/
完整action绑定PARTIAL不变，已使用副本和产物未重建、重签或运行。

H真实接线提案随后经两路独立review通过，以 `1cf41a5`、`866f4c4` 合入；
一次guard flags/报告细节整理没有改变代码语义。主工作区六份原始身份和
临时应用检查通过，完整兼容447项通过、无skip（81.892秒），包含H15项和
新W头上的V14项。见[H接线学习说明](carla-ue-compute-wiring-learning-20261205.md)。
这仍是CPU/选定源码片段验证，完整UE翻译单元和启用路径构建待E；没有
改写或重跑本记录的已封存build003输入、产物和历史结果，运行标志仍false。
