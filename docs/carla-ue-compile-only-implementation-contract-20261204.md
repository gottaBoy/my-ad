# E 编译验证实现契约

记录日期：2026-12-04，America/Los_Angeles。依赖方案沿用原文件名
[carla-ue-compile-only-plan-20261205.md](carla-ue-compile-only-plan-20261205.md)
中的 Tokyo 日期和固定 profile `ue-gbh-compile-only-20261205`。
本契约固定协作接口，不表示实现、真实准备或编译已经通过。

## 待办与文件归属

| 项目 | 本轮状态 | 负责范围 |
| --- | --- | --- |
| E0 共用契约 | 已以 `09c7242` 提交，待实现验证 | 本文；协调者负责集成和学习记录 |
| E1 输入准备与冻结清单 | P2 复审关闭，准备代码独审通过；package 入口 `caebb45` 已修正 | `prepare_isolated_baseline.py`、新 `ue_compile_profile.py`、`config/carla/ue-compile-only-20261205.json`、准备测试 |
| E2 host/task 构建流程 | 目录漂移修正 `a264108` 已合入，P2 独立复审关闭 | `run_isolated_baseline.py`、`isolated_build_task.py`、构建测试 |
| E3 真实选定编译证据 | 两项 P2 独立复审关闭，`f7ac8b4` 字节核对一致 | 新 `ue_compile_evidence.py`、独立证据测试 |
| E4 集成与独立审查 | 源码/fixture 门槛完成；五组 316 项通过，E1/E2/E3 P2 均复审关闭 | 核对接口、固定 hash、负测和资源边界 |
| E5 新副本准备与 CPU 编译 | 真实输入计划通过，执行任务 `ctx_999b3dc6b05b` 已交付 | 固定新 profile；失败也保留真实诊断 |
| E6 学习记录与提交推送 | 持续 | 解释结果、限制和下一步 |

不得改动 ORIGINAL、旧 build003、副本提案或六份 canonical 头。E1 可以在小型临时
fixture 应用固定 Git blob 补丁、计算清单；E2/E3 只能用小型测试 fixture。
E4 前不实际准备完整副本、不启动 Docker/UBT/UHT/UE 编译或 GPU/runtime。
跨负责文件的修订先通过协调者分配，不能同时改同一文件。

三组于本契约提交后从 `main` 建立隔离工作树，启动回执均为 `ready`：

| 项目 | Dispatch | 工作树 |
| --- | --- | --- |
| E1 | `ctx_b1e744acc431` | `/home/my/orca/workspaces/my-ad/carla-e1-compile-preparation` |
| E2 | `ctx_9f2b1226a805` | `/home/my/orca/workspaces/my-ad/carla-e2-compile-runner` |
| E3 | `ctx_f15dd54c0f70` | `/home/my/orca/workspaces/my-ad/carla-e3-compile-evidence` |

`ready` 仅证明任务已交付并启动，不代表代码、测试或引擎编译通过。

初版交付后，E2 追加任务为 `ctx_16265d7acc96`，
E1 与 PCH/镜像头补充契约的独立审查为 `ctx_08733b040a88`；
它们均已返回 `ready`。E3 原任务仍在继续，不重复启动。

该独立审查已返回一个 P2：schema 2 新元数据使用普通 dict equality，
导致 `true` 与 `1`、整数值 float 与 int 被误判为相等。
小型 fixture 可重现；未证明改变 treatment 字节或绕过编译/runtime。
作者修正任务 `ctx_265a440b3ac1` 已返回 `ready`，
需补类型严格比较与两项负测并复审，E1 尚未最终验收。
审查另要求的 raw tar/metadata/padding 总量上限和精确 include 根映射，
已补入 PCH/镜像头契约，真实运行仍保持等待。

该作者修正随后以 `d080641` 交付、`972af3c` 合入，
包括六个新增回归方法和 schema 2 类型严格比较；
主目录 61 项准备测试通过。复审任务 `ctx_5eed20f0f275` 已返回 `ready`，
尚未收到复审结论，不能将作者修正或测试通过记成 E4 完成。

复审随后以 `ed3169e` 交付、`1f3d90b` 合入：原 P2 已关闭，
八项定向测试通过、无 skip，未发现该范围内新的具体阻塞。
该结论只验收 E1 准备代码；E2 初版独审 `ctx_d8663b39f4b4` 已返回 `ready`，
仍待 E2/E3 完整实现与最终组合审查。

E3 作者 `196e87a` 随后以 `d5ce794` 合入，主目录 37 项合成协议测试通过，
独审 `ctx_abad5b81eac5` 已返回 `ready`。实际 host helper 在 `python3 -I -B -S`
下加载成功，固定输入 28 项，两端取证 API 均有可选 `image_builtins` 参数。
E2 已获 E3 提交供真实 helper/只读 package 接口测试；其镜像封存追加实现未交付。
没有执行真实 Docker 提取、PCH producer 或 UE 编译。

E2 初版独审随后以 `3715dc0` 交付、`7539ca2` 合入，
该精确 delta 未发现具体正确性问题；审查只读源码，没有声称运行测试。
此结论不涵盖 E2 镜像头追加实现或 E3 证据语义，整体 E4 仍未完成。

主目录五组同进程组合检查实际失败：247 个 unittest 结果含一个 loader error，
`test_carla_ue_compile_preparation.py` 的未限定 sibling import 在 package 模式
无法加载，因此其中 24 项没有执行。此前 61 项 discovery 通过结论保留，
不能据此声称组合通过。E1 测试入口修正 `ctx_2c43832f2d1f` 已返回 `ready`，
要求兼容 discovery/package 两入口，不改变生产源码或 catalog。

该导入修正以 `e161f10` 交付、`caebb45` 合入，只更改显式 fixture import 和报告。
E2 镜像封存追加实现 `b8c8dac` 以 `3cf2d2f` 合入，
最终 delta 独审 `ctx_969d996eadbe` 已返回 `ready`。
诊断器核对并登记新精确 helper 哈希对后，五组同进程主目录验证
294 项通过，50.348 秒，其中准备 61、构建 129、诊断 67、证据 37。

E3 独审 `d7e5a6a` 以 `595ba96` 合入，发现两项 P2：
未选定目标中的合法续行/注释宏写法可漏过全目标冲突扫描，
以及失败预算耗尽时按文件名字序截断已有 raw exit JSON。
作者修正 `ctx_88e667b2069f` 已返回 `ready`，两项尚未关闭；
现有 294 项组合通过不等于这两项新复现已被修复，也不等于 E4 通过。

E2 最终 delta 独审 `e9f0058` 以 `4148811` 合入，
发现一项 P2：目录枚举后、已知文件哈希期间加入未列文件，可漏过本次完整树检查。
后续稳定检查会拒绝持久 extra，未证明 end-to-end 编译成功或非封存依赖被接受。
作者修正 `ctx_a6576f744de4` 已返回 `ready`，需补目录身份/变化元数据重核与回归。
原 294 项测试结论保留，当前三项 P2 均未关闭，真实执行继续等待。

2026-12-05 更新：E2 作者 `5e8295a` 以 `a264108` 合入，
E3 作者 `eb99b77` 以 `f7ac8b4` 合入。两组修正分别由
`ctx_08a06b0207ec`、`ctx_1fa87e1f9570` 复审，均已返回 `ready`。
作者测试分别 139 项、49 项通过；主目录正在重跑五组组合，不能提前声明通过。
已有进程组 PID 防护与测试加固保留为 `185fd00`，六项定向测试通过。
最终 E2 task 字节改变后，诊断器仅增加对应精确版本对，不移除历史身份校验。

主目录修正后五组组合实际 316 项通过、无 skip，53.539 秒：
准备 61、构建 139、诊断 67、证据 49。
E2 复审 `6017ecd` 以 `fd39b78` 合入，P2 已关闭；
独立八项定向测试通过、无 skip，不重复全部作者套件。
E3 修正复审尚待回报，不能把 316 项组合通过记成整体 E4 通过。

E3 复审随后 `3ce1140` / 主目录 `287812f` 返回两项 P2 分别关闭，
没有新的具体阻塞。独立 12 项定向与 3 项原复现通过、无 skip。
E4 源码/fixture/组合与独审门槛因此完成；真实 E5 不被提前宣称通过。
[E5 执行前记录](carla-ue-compile-execution-preflight-20261205.md)
冻结当前执行字节、资源观察和已通过的真实 `PLAN_ONLY` 选集，
下一步在全新目录执行准备与固定 CPU NoLink。

E5 执行复用既有 plan Agent，任务 `ctx_999b3dc6b05b` 返回 `ready`；
实际 prepared 与编译结果尚待报告，不重复创建工作区或把任务启动当作编译通过。

## 共用固定 Profile Helper

`scripts/carla/ue_compile_profile.py` 是无 CLI 的小型 helper，只用 Python 标准库；
不得 import task、prepare、runner 或在 import 时读宿主源码/清单。
E1 负责实现以下接口，E2/E3 据此集成：

```python
PROFILE = "ue-gbh-compile-only-20261205"
SOURCE_COMMIT = "866f4c431ff3af6ef715850aa0c086093d5fed98"
CATALOG_NAME = "ue-compile-only-20261205.json"
EFFECTIVE_MANIFEST_PATH = "compile-input-manifest.jsonl"
OVERLAY_PATH = "compile-overlay.json"
EXPECTED_MACROS = {
    "CARLA_UE_COMPILE_ONLY_20261205": "1",
    "CARLA_RHI_PARENT_ADMISSION": "1",
    "CARLA_VULKAN_DEBUG_CALLBACK_STATE": "1",
    "CARLA_VULKAN_OWNER_ADAPTER": "1",
    "CARLA_VULKAN_COMPUTE_SERVICE": "1",
}
# Immutable tuples of (root_key, root_relative_posix_path), deterministic order:
SELECTED_TUS = (...)           # Six exact .cpp paths from the plan.
FIXED_EVIDENCE_PATHS = (...)   # 17 overlay paths plus 11 pinned Vulkan headers.

def load_catalog(path): ...
def effective_identities(catalog): ...
def vulkan_identities(catalog): ...
```

`load_catalog(path)` 有界读取、拒绝 symlink/重复 JSON key/未知 schema 或 profile，
校验 helper 中冻结的整个清单 bytes/SHA256 和固定路径集合。后两个函数分别返回
17 个处理后文件、11 个 Vulkan 声明头的
`{(root, path): {"bytes": int, "sha256": str}}`。清单具体内部字段由 E1 定义并记录，
必须包含方案要求的 base/proposal/effective 和 Git commit/blob 身份，不得运行时放宽。
参数只供受控 host/task 和小型 fixture 使用，不增加任意清单/路径 CLI。

各入口用明确邻接文件的 importlib loader，兼容 task 的 `python3 -I -B -S`。
task 禁止借助环境 PYTHONPATH 或用户 site-packages。
E2 在新 profile 下将固定 helper、evidence helper、清单复制到只读 `/task`，
记录并复核源与复制内容身份；容器中清单位于 `/task/ue-compile-only-20261205.json`。
旧 profile 的 helper、挂载和 CLI 行为保持不变。

## 准备 Schema 2

旧 preparation schema 1 原样保留。准备 API 新增末尾关键字
`profile="control"`；CLI 只枚举 `control` 与新 profile。
`validate_prepared_snapshot(run_dir)`、`validate_original_sources(run_dir)` 签名保持原样，
由严格 receipt schema 选择内部校验，不自动选择执行 profile。
runner 必须显式核对 CLI profile 与 receipt：旧两个构建 profile 对应 schema 1，
新 profile 只能对应 schema 2。

schema 2 等于 schema 1 的字段集合，加上：

```text
profile: 固定 PROFILE
compile_input_manifest: {path, bytes, sha256, entries}
compile_overlay: {path, bytes, sha256}
```

`schema_version` 为 2，原 `snapshot_manifest` 仍是原始复制内容。
固定两个 LinuxArm64 目标缓存遗漏必须发生在 selected-scan 前；
遗漏记录在原有 `selection.omissions`/cache policy，并由固定规则校验。
原 source identity、HEAD/dirty patch 和 base manifest 不允许改成处理后身份。
原 schema 1 选集规则不受影响。

effective JSONL 不包含目录，保持 base 的确定性路径次序，加入六头后依同样根/路径顺序：

- file 行严格为 `root,path,type,bytes,sha256,origin`；
  `origin` 只允许 `ORIGINAL_COPY`、`FIXED_TREATMENT`、`PINNED_HEADER`。
- symlink 行与 base manifest 同一 schema/内容；没有虚构的新 header source inode。
- 所有非 overlay 文件 identity 必须等于 base；overlay 只允许固定 17 路径。

`compile-overlay.json` 严格顶层字段：

```text
schema_version: 1
profile: PROFILE
source_commit: SOURCE_COMMIT
catalog: {bytes, sha256}
base_manifest: 原 snapshot_manifest descriptor
effective_manifest: compile_input_manifest descriptor
omissions: 固定新增遗漏 [{root,path,reason}, ...]
changes: 17 项 [{root,path,kind,base,proposal,effective,source}, ...]
```

`changes` 依 root/path 排序；kind 只允许 `SOURCE_TREATMENT`（十文件）、
`TARGET_DEFINITIONS`（Target.cs）、`PINNED_HEADER`（六头）。
base/proposal/effective 为 bytes/SHA256 identity；新头 base/proposal 为 null；
Target.cs 的 proposal 等于 base。`source` 对新头为固定 `{commit,path,blob}`，
其余为 null；三补丁 Git 身份由 catalog 提供。
E1 可另外提供内部生成/校验函数，但不得更改上述跨组件字段。

准备阶段先完成真实 base-copy 校验，再处理并校验 effective manifest。
构建后只复核 ORIGINAL 和所有封存元数据，不将已构建副本误作 pristine 输入。
新增处理、头文件和元数据也计入准备预算及空间检查。

## Task 与 Host

E2 保持现有 helper 的无参数行为，为下列函数增加默认 `profile="control"`：
`fixed_command`、`selected_evidence`、`evidence_paths`、`inventory`。
`classify` 新增末尾关键字 `profile="control", compile_evidence=None`；
新 profile 的成功由经 E3 验证的证据决定，不能由日志标签或旧 binary 决定。
新 profile 的 fixed_command 只在原 UBT argv 尾追加 `-NoLink`。
`prepared_inventory` 新增可选 profile 参数，新 profile 从封存 effective manifest 选取；
新 28 个 fixed evidence 文件必须在前后 inventory 内，并由 host 按固定 identity 复核。

新 profile 明确继承 dotnet 2 TiB process fsize 与 host disk monitor，
保持原全部 CPU/内存/进程/磁盘/日志/无网络/无 GPU 约束。
总 4h deadline 从新 profile 的 task 开始计算，传给 UBT 与所有派生编译动作；
不能为每次重放重新计时。`run_build` 可增加 profile/deadline 关键字，默认行为保持。
host 的总 wall bound 继续包含 inventory 与取证。

真实 UBT/container exit 0、有效 effective 输入、E3 证据齐全才可：

```text
status: COMPILE_ONLY_PASS_PARTIAL
task_exit: 0
source_to_binary: UNKNOWN
full_action_binding: false
thread_start_linkage: UNPROVEN
compile_evidence: {path: selected/compile-evidence.json, bytes, sha256}
```

不创建 stage，不复制/晋升旧 binary/target receipt。
失败保留原始 UBT exit、日志、部分证据和真实失败阶段，不能改报编译通过。
所有 runtime/scope 布尔值仍 false，bridge 沿用 NOT_IMPLEMENTED。

## E3 证据 Helper

`scripts/carla/ue_compile_evidence.py` 无 CLI、无 import-time 宿主读取，
无 task/prepare/runner 循环 import。只供固定新 profile 使用：

```python
def collect_selected_evidence(
    roots, output, before, after, *,
    deadline, initial_free, task_api, catalog,
): ...

def validate_selected_evidence(
    output, roots, descriptor, before, after, *,
    task_api, catalog,
): ...
```

collect 只从本次 after inventory 和固定六 TU 查找实际 rsp/unity/PCH/Definitions，
严格解析固定 UE clang GNU response 结构，拒绝未知命令、逃逸路径、插件/config 和
任意 extra execution。使用实际 ABI、PCH、include 顺序及源文件，
只将对象/dependency 输出改至 `/output/selected/`，unity 去重最多六次编译重放。
同输入的 `-E -dM`、`-H` 诊断也共享 deadline 和磁盘/日志/累计输出上限。
不能用手工 namespace、fake Vulkan、手动先 include V 或系统 Vulkan 代替真实闭包。

collect 成功保存 `selected/compile-evidence.json` 并返回其 descriptor。
失败抛出 ValueError/OSError，留下部分有界日志/输出；不能返回成功 descriptor。
validate 对成功 descriptor 和保留文件重新 hash/解析，按固定路径核对 host roots，
返回验过的证据 dict；证据不完整或修改则拒绝。host roots 与 container roots 的
路径转换只允许固定三根，不能执行宿主重放命令。

证据 JSON 至少包含这些固定顶层字段，其余详细 child schema 由 E3 在代码和测试冻结：
`schema_version=1,profile,status=SELECTED_COMPILE_PASS_PARTIAL,tus,actions,macro_scan,files,
source_to_binary=UNKNOWN,full_action_binding=false,thread_start_linkage=UNPROVEN`。
六 TU 映射、重放 exit/工具/argv/cwd/输入输出身份、实际五宏=1、全部目标 compile/PCH
宏冲突扫描、六 canonical 头和 11 Vulkan 声明来源、PCH context、C++ standard/
exceptions/RTTI/libc++ ABI 都必须有真实证据。无动作、macro=0、旧 PCH、仅日志标签、
缺失 include 闭包、重复/未知 rsp 或被篡改输出均不能验收。

task_api 仅使用已有读写/hash/path/budget/environment 常量和函数：
`regular_file,directory_fd,file_identity,read_bytes,write_new,write_json,check_disk_budget,
build_environment,tool_paths,SCOPE,ROOTS,MAX_FILE,MAX_JSON,MAX_LOG,MAX_HASH_BYTES,MAX_ENTRIES`。
如需增加跨组 API，先给协调者发具体签名，不能私自猜测。

## 实施发现：PCH 内容来源尚待补证

E3 消息 `msg_20f68388d3d7` 报告：读取三份历史小型 rsp 文本约 29 KiB，
看到 GNU quoting、嵌套 `Shared.rsp`、强制 Definitions 头和
`-include-pch SharedPCH.Engine.Cpp20.h.gch`。未读取 PCH/对象/大清单，
也没有执行 UE 工具。这是现有参数格式的观察，不是本次新输入的编译结果。

普通 TU 的 `-E/-H` 不能证明已被 PCH 隐藏的头文件内容；
仅保存 PCH hash、同名 wrapper 和 dependency 也不能证明实际 PCH producer 已执行。
目前 E3 继续实现严格拒绝不完整 PCH 来源的分支，E2 保留取证失败阶段与部分输出；
UBT exit 0 不能绕过此验收。

已要求 E3 另交具体 producer 证据方案：实际 producer rsp/source/dependency 的映射、
有界重放到 selected 输出、宏/include 取证，以及将重放 PCH 用于选定 TU 时的明确
路径与身份替换记录。该扩展尚未批准为生产实现，需核对递归 PCH、参数保真和总预算，
再修订契约并独立审查。现有 helper API 不变，真实准备/UE 编译仍待集成审查。

后续消息 `msg_431b5f3ff212` 已给出具体 producer 参数，并暴露固定 sysroot 相对路径
与镜像 Clang builtin 头的来源需求。[补充契约](carla-ue-compile-pch-amendment-20261204.md)
现已允许 E2/E3 实现有界 producer 重放与独立镜像头封存；只扩展取证 API 的可选
`image_builtins` 关键字，不改变静态 catalog。真实执行仍待 E4 集成审查，
不能把实现授权或历史小文本观察当作编译结果。

## 集成验收

各组提交具体实现、聚焦测试结果、文件/接口说明和实际未解决项；不推送主分支。
协调者合并后进行接口检查和独立审查，再冻结最终清单才进入 E5。
不因编译成功将 producer 寿命、callback 锁序、部分初始化、线程启动失败与最终线程库
链接等运行门槛改成已满足。
