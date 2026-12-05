# T7 检查点协调审查

日期：2026-12-05。本记录保留 `e667666` 原复现及后续修正/复审/集成历史；
正式独审与复审见对应报告。T7 最终实现现以 `881e7cf` 合入，
旧 E5 的执行字节及已使用输入不回写。代码通过不等于实际 UE 链接通过。

## P2：失败保留遗漏私有工具占用

`scripts/carla/ue_final_link_evidence.py` 的 `Context.budget()` 将
`selected`、`link`、`private-ubt` 三个派生目录计入共享预算。
但同文件 `preserve_partial()` 只计算 selected 占用，
然后用剩余额度保留 link 产物，没有扣除 private-ubt。
因此链接因共享预算超限失败时，清理后仍可留下超过共享总上限的文件。
这是失败保留的限额缺口，没有证明 LINK_PASS 被误授予。

精确检查点的小型确定性复现：

| 输入 | 测试大小 |
| --- | ---: |
| 总 DERIVED_BYTES | 1024 B |
| MAX_JSON | 32 B |
| `selected/compile.o` | 100 B |
| `private-ubt/generated.dll` | 800 B |
| `link/final.elf` | 400 B |
| `link/exit.json` | 31 B |

调用真实 `Context.budget()` 会拒绝超限；随后真实 `preserve_partial()`
保留了完整 400 B link 产物与 800 B 私有工具，合计仍为 **1331 B > 1024 B**。
原始退出 JSON 保持完整，问题不是此前 E3 的退出记录被截断。

复现脚本 `/tmp/carla-t7-shared-budget-review.py` 通过 `git show e667666`
读取精确 helper 字节，使用主目录既有 no-follow I/O，临时目录全部私有；
仅缩小预算常量，实际清理和预算函数未替换：

```text
env PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S \
  /tmp/carla-t7-shared-budget-review.py
Ran 1 test in 0.001s
OK
REPRO: retained 1331 > 1024 bytes after link cleanup; private tool contribution was omitted
```

该方法通过的条件是成功重现当前错误行为，不是修正回归通过。
没有执行编译器、链接器、Docker 或实际 UE。

## 修正任务与范围

已向 T7 作者发送 `msg_aa8eb017fd5d`：
修正同一共享总量的失败清理，补 private/selected/link 联合耗尽和 raw exit 回归。
同时核对两个相关失败出口：

- bootstrap 检测 generated 输出超限后，不能只写 incomplete 而保留无界大产物；
- E3 在私有工具预算 wrapper 下失败时，原 selected-only 清理不能被当成三目录
  总预算已经恢复的证明。

要求所有子进程已经收回，再统一处理固定派生目录，
先保留原始退出和必要元数据，再处理可截断的未验收 bulk；
已验收的私有工具 provenance 不应在后续失败清理中无记录地改变。
必要元数据本身无法容纳时显式报告 retention incomplete，
不能同时声称“全部保留”和“总预算满足”。
不得扩大 16 GiB、改动正在执行的 E5 或通过通用目录清理 CLI 绕过固定范围。
如果需要 E3 API 变化，作者先报告具体接口，不直接修改其冻结版本。

T7 的 168 项作者组合结果是此发现之前的覆盖，不能关闭该新复现。
初次记录时作者修正与回归尚待交付，最新提交及独审状态见下文。

## 作者修正进展与异常终止分支

作者消息 `msg_2a33c5833b58` 报告已实现 task 层三目录统一失败保留：
子进程收回后清理、保留 raw exits 和已验证 private provenance、
移除未验证成功 seal、裁减未验收 bulk，并显式报告必要证据无法容纳。
作者当时报告本协调者缩小预算复现及 bootstrap/E3/link 组合场景已通过；
随后通过最终 `4352836` 正式交付；该 P2 的最终独审关闭结论见后文。

作者同时提出 OOM/host-monitor kill 导致 task 清理未执行时的宿主补救。
协调者读了当前分支的统一 helper、task 失败出口、host cleanup 与 finally 接线，
通过 `msg_2c17c5f4f95f` 批准窄实现，具体边界已写入
[剩余实现契约](carla-remaining-implementation-contract-20261205.md)。
必须先证明精确容器已停止且移除、路径 pins 保持，再处理固定派生目录；
未验证旧 private proof 原始字节仅能进入固定失败备份和 INCOMPLETE 报告。
该授权不是代码通过、实际 OOM 实验或真实链接验收。

## 最终作者提交已进入独审

消息 `msg_f97120e85788` 交付完整检查点：
`f2d074f`、`e667666`、`4adbf27`、`43528369a459782978d7f38895773f02cf5fdb23`。
作者报告三模块组合 208 方法通过、无 skip、45.670 秒，
分别为 139 build、15 link 和 54 private/metadata/retention。
这些是合成协议/有界 Python 子进程，未执行真实 Docker、HEAD、package 提取、
.NET bootstrap、UE 编译/链接或 GPU；不能和主线兼容测试相加。

协调者只读核对作者工作区干净、四份最终源文件大小与完整 SHA256 均符合交付，
未重复运行 208 项，也未改动 main 的 E5 执行字节。

| 最终作者文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `isolated_build_task.py` | 63853 | `b5d8093331fabea8c12cb8913bd4eb9e3b1ade53e1cd15e2797222df1aa49ee1` |
| `run_isolated_baseline.py` | 124523 | `787b0f131af98bf2191dc488470d0bd14b09a3b6f1a81231cbe9b3b16053e490` |
| `ue_private_link_ubt.py` | 74730 | `7303e6d00c7358ae5078f5e920f2734fca54229bf37ebb1d83803ac862c0936c` |
| `ue_final_link_evidence.py` | 43537 | `b0e92a0e5cc03ff58ac5a69d2dc9243a5a158fe0744a9b31a658d51697d414f5` |

独审复用已有 `carla-isolated-prepare` 工作区：
`ctx_8ad0f67c0c77` / `task_9a583653c455`，回执 ready。
要求审查整个 12 文件 scoped delta、独立重建原缩小预算触发、
核对 metadata/HEAD/seals/链接解析/共享失败清理和宿主 OOM 分支，
并用聚焦负测验证具体缺口。审查随后已返回，结论见下文。
作者实现、diagnostic 精确哈希登记和主目录组合待独审/E5 退出后再集成。

## 独审返回及修正任务

审查作者 `de09fee27b58efc931291f1c5efbecccc2a36bce` 以 `38babed` 合入
[完整独审报告](carla-final-link-independent-review-20261205.md)。
原共享保留 P2 对 `4352836` 已关闭：独立原触发清理后 991 B，
private 800 B 和 raw exit 31 B 保持。不能把原问题继续记为未关闭。

独审同时报告两个 P2：主 UBT leader 退出后同组后代仍活着，task 随后可能
在写入者未收回时修改失败文件；未审 Project SDK 可越过 private bootstrap 闭包门槛。
另有 dotnet provenance 字段未验证、补丁 artifact 默认空白检查失败两个 P3。
这些结论基于精确版本源码和确定性合成复现，不是实际 UE/GPU 故障。
28 项聚焦检查、后续进程组/SDK 执行门槛复现均有具体范围，
缺陷复现的通过不等于修正回归；完整测试/子进程和一次 fixture 修正见原报告。

修正任务 `ctx_2dc1c56ebcb6` 已派发给原 T7 作者，复用现有工作区。
要求先完成或明确无法证明的进程组清理前提；无法证明时不执行 task 派生文件修改，
改由已有 stopped+removed 宿主分支处理。已知/未知 SDK 的隐式闭包未冻结时均
不能借 `--no-restore` 执行；dotnet identity 必须绑定已有固定镜像工具证据，
补丁格式修正保持全部实际处理源字节且默认空白检查通过。
当时修正提交、回归与独立复审尚未交付；最新候选见下节。
旧 E5 执行字节和已用输入不回写。

## 审查修正交付，待复审

作者最终修正 `949dd6f2a1db811ace83151184fb7c92ff82cb1e` 已交付，
作者工作区干净。其说明包括两个 P2、两个 P3 和已批准的新 E3 清理 gate；
这是作者的修正交付，不提前当作独立关闭结论。
E5 已完成保全和清理，旧执行结果仍保持失败且旧输入不重签。

| 作者完成运行 | 方法 / skip | Seconds |
| --- | --- | ---: |
| corrective/private/retention/E3 gate | 55 PASS / 0 | 7.027 |
| 全部 E3 | 52 PASS / 0 | 23.959 |
| 全部 link | 15 PASS / 0 | 37.973 |
| legacy helper | 3 PASS / 0 | 0.015 |

三项 gate 方法与完整 E3 重叠，因此覆盖 122 个不同方法；
没有一次最终 122 方法组合通过的声明。
若干较大 resource-wrapped 运行退出 137、没有 unittest summary，
原因未确定，保持 INCOMPLETE；不能计入通过，也不当作实际产品或 OOM 证据。
此前 208 方法不是本次精确最终版的整套结果。

协调者核对以下候选的实际字节和 SHA256 与交付一致：

| 候选文件 | Bytes | SHA256 |
| --- | ---: | --- |
| task | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |
| runner | 130719 | `716e71155028ebb2b9c34cdbe2d645834d54c67a0b115ade15d752ca5cd70748` |
| private helper | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |
| E3 helper | 84711 | `de52c6880393f411b5890f519d3ac37b0d2509904222ed2958b1154aedd977d2` |
| link helper | 44197 | `09d53cb910ed8bf27f688c9c7fdfec1fa4923791f7e927680752782b736d58cf` |
| private patch | 5847 | `8c037e032d2d861f3d8e45467172e316af3b1e991f054337b05d29e968be0df8` |
| private catalog | 1614 | `d4ee6d2da98ec2edd69c5ba80a151e09124de92f386207f683ce63a16128e0e1` |

复审 `ctx_f31e81b5ef33` / `task_e8f786c1f1a4` 已复用原审查工作区启动，
要求用精确 Git export 逐项核对原缺陷、actual child 限额、SDK 门槛、
原始 attach 来源和 E3 defer 到 stopped+removed 宿主的接线。
main 当前执行文件和诊断 `HELPER_REVISIONS` 未变；
集成时只登记复审通过的精确新 pair，保留历史 pair，不能开放任意 helper hash。
新 SDK/package/私有 DLL/真实最终链接和最终 T8 cohort 仍未验收。

## 最终复审与主目录集成

复审作者 `64c538b` 以 `145a9fb` 合入
[逐项复审](carla-final-link-independent-rereview-20261205.md)：
P2-A/P2-B/P3-C/P3-D 对精确 `949dd6f` 全部关闭，无新具体问题。
31 方法通过、无 skip，9.266 秒，28 个直接 Python 协议 child 全部 reap；
额外的被 group kill 后代单独确认退出，不冒充 parent 的直接 wait/reap。
原 991 B/private 800 B/raw 31 B 共享保留回归保持通过。

协调者将五个作者提交依次以 `2d846f5`、`a5ef9aa`、`78121e6`、
`8c371ac`、`881e7cf` 合入，目标源码逐字节与最终作者版相同。
诊断器只登记该精确 runner/task pair，未删除历史版本或允许任意 hash。
新 Makefile 入口的八模块组合实际 **409 方法通过、无 skip，96.748 秒**；
包括 67 项诊断回归，验证新 pair 接线及旧环境/profile 行为。
这与先前 471 项 native/source 兼容结果分开，不相加。

后续 metadata-only 入口为另一个 revision，当前仅实现/fixture，
真实 image metadata/package/SDK/source 闭包、私有 DLL 与链接均不提前授予通过。

## 其他检查及边界

本次读了精确 private helper、final-link helper 和 task/runner 的定向接合段，
尚未完成所有 T7 代码、最新 metadata HEAD/closure 模块的独立审查。
私有工具当前拒绝不完整 offline package/source 闭包，真实构建与链接尚未运行。
T8 资源引用代码仍在并行实现，最终 cohort 尚未冻结。
E5 的旧 NoLink 输入与脚本身份不变。
