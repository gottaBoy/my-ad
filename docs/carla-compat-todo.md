# CARLA / DGX Spark 局部兼容待办

本轮协调任务：`run_078db6d5540a`。以下状态来自代码、测试和实际 agent 回报，
不是按日历自动完成。GPU 实验继续暂停；Craft 未安装、未执行。

## 本轮多 Agent 交付

| 工作 | 负责人 | 结果 | 主线提交 |
| --- | --- | --- | --- |
| 历史运行时静态身份检查 | historical-runtime agent | 已合并：loader/libc hash、AArch64 ELF、路径和权限检查；24 项测试 | `8eb542b` |
| 离线入口集成审查 | integration-review agent | 已合并：清理加载器环境变量，说明 archive 缺失跳过，修正文档命令 | `9ff9712` |
| Vulkan bridge 静态设计 | bridge-design agent | 已合并：生命周期、锁、同步、错误传播和静态假设检查；未实现 bridge | `673a36f` |
| Craft 受限任务协议 | craft-protocol agent | 已合并并经过补强：输入逐文件 hash、空执行清单、路径检查；10 项测试 | `97b746a` |

前置兼容研究和自建 CPU TLS 探针：`1e0809e`。

## 待办顺序

| 项目 | 状态 | 下一项可验收结果 |
| --- | --- | --- |
| 固定版本审查 Craft 源码 | DONE | [源码身份记录](../config/carla/craft-review-20261130.json)；不等于运行过工具 |
| 复核历史 TLS 和 device-loss 证据 | DONE | `validate_tls_archive.py` 返回历史证据一致；不改原档案 |
| 宿主 CPU TLS 三种加载顺序 | DONE | 自建 fixture 9/9；不加载驱动，不代表复现 CARLA |
| 历史运行时静态检查器 S3a | IMPLEMENTED | 已校验 archive；后续快照模块额外验证完整 rootfs tar 与两个库样本 |
| 提供带镜像来源证明的历史 rootfs | SNAPSHOT_VERIFIED | 已按精确 image ID 导出完整 tar，记录 12 个层、tar hash 和库样本；未展开或执行 |
| 历史容器 CPU 对照 S3b | FIXTURE_PASS | 已完成精确原镜像内 9/9；实际依赖与快照一致；未复现 CARLA/NVIDIA 故障 |
| 局部装载适配提案 S4 | NOT_IMPLEMENTED | 单变量结果支持的默认关闭提案；不得把 preload 单次推进写成修复 |
| 专用线程 bridge | DESIGN_ONLY | 先解决 owner admission / join 接入、cache 同步、callback 与参数快照问题 |
| bridge CPU mock 实现 | NOT_IMPLEMENTED | 真实 GPU API 之外验证 once-only、取消竞争、深拷贝、停机和结果传播；不代表驱动修复 |
| GPU 受控 A/B/A 复测 S5 | PAUSED | 另行安排可中断设备/维护窗口；保留真实 UE 退出、device loss 和宿主 Xid |
| CARLA 完整产品验收 S6 | NOT_ACCEPTED | world、同步 tick、RGB/LiDAR、帧对齐、持续运行、正常退出分别通过 |
| 推送已验证提交 | PUSHED | 用户要求继续并 push，原 11 个本地提交已推送至 `origin/main`，包含 `715b71c` |

## 下一阶段：历史镜像 CPU 对照

用户要求按建议继续，授权推进不加载 NVIDIA 的 CPU fixture 对照。
本阶段仍不启动 CARLA、UE 或 GPU，不安装/执行 Craft，不拉取或安装依赖。

只读 Docker 查询已确认：

```text
image ID:
sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064
OS / architecture: linux / arm64
image size: 2867192239 bytes
default runtime: runc
image volumes / healthcheck / OnBuild: none
```

这是镜像缓存存在的证据，还不是导出文件系统的证据，更不是新运行通过。
上表的 `UNAVAILABLE` 指上一阶段没有提供独立 rootfs；
本次已找到原镜像，不再把权限受限的 `/var/lib/docker` 当作阻塞本身，
也不直接访问它、使用 sudo 或修改原目录权限。

已分配两个独立子工作树，从本地 `main` 建立，关闭自动 setup：

| 任务 | 状态 | 交付要求 |
| --- | --- | --- |
| 原镜像未启动快照与 provenance | SNAPSHOT_VERIFIED | 已合并 `890fe17`、`04df0d0`、`e707524`；46 项快照测试通过，真实完整导出验证成功 |
| 历史 CPU launcher 与有效配置检查 | MERGED | 修正后以 `98f34cd` 合并；输出目录构建、精确隔离、实际清理及独立依赖验证 |
| 协调审查与组合测试 | DONE | 主工作区 107 项 TLS 测试通过，无 skip |
| 历史镜像实际 CPU 对照 | FIXTURE_PASS | 已运行三种加载顺序 9/9，保留退出、maps、库 hash，容器 exit 0 且已清理 |

完整文件系统可以保留为不执行的 tar 快照；运行时使用同一精确 image ID。
不会仅凭两个库样本声称得到完整 rootfs，也不会在宿主上直接调用归档 loader。
在快照和启动入口验证完成前，不开放实际执行。

第一次真实准备的结果保存在：

```text
artifacts/carla-tls-runtime/snapshot-20261201T135144Z-89c9c72b11e44e6cb45c53d0e68ae1d7/provenance.json
```

结果为 `RUNTIME_SNAPSHOT_FAILED`，阶段 `preflight`；尚未创建容器。
只读定位确认 Docker 当前 API 在最小环境下省略了镜像的空 `Config.User`
字段，导致 Go template 查询报错。镜像不是缺失，且本轮没有导出或启动
任何容器。原 agent 正在修正可选字段投影并补回归测试；修正后再重试，
不会通过继承任意环境变量或关闭隔离检查绕过该问题。

空字段兼容修复 `04df0d0` 后的第二次准备已经创建了一个专属停止容器，
但在导出前被有效配置检查拒绝，因 Docker 覆盖 entrypoint 时会清空默认 CMD：

```text
run: snapshot-20261201T135956Z-3865e731fe3b4d988e72b38d0c04cf8e
container:
dd4bc030fa8558b4be83d98d98f375602f20cc1e20e27bcac5c320055ecc7411
Path: /usr/bin/false
Args: []
Config.Cmd: null
State: created, Pid=0, StartedAt/FinishedAt=零时间
```

只读复核确认该容器未启动，没有执行入口程序，也没有导出文件系统。
它暂时保留，因为原来的完整配置清理检查也拒绝了 CMD 差异；不能把
`source_container_removed=false` 改写成成功。原 agent 正在修正精确空参数
契约，并补拒绝任意参数的测试，随后协调者再按 ID、标签及停止状态进行清理。
第一次与第二次失败回执均保留，不覆盖重写。

CPU launcher 初稿同时退回补强：不能在 noexec 的 `/tmp` 执行新二进制，
不能把清理异常吞掉后报告 `container_cleaned=true`，也不能只凭 runner
自称 PASS 就验收。未合并或运行该初稿。GPU/CARLA/UE/Craft 仍未启动。

### 真实快照准备结果

修复空参数契约后，协调者完成真实准备：

```text
run:
artifacts/carla-tls-runtime/snapshot-20261201T140723Z-6705e3e5191b4d89a0d465062dbba622
status: RUNTIME_SNAPSHOT_VERIFIED
rootfs.tar bytes: 2885837312
rootfs.tar SHA256:
fa4a6d75b8b0fbdcc12d162d5bffcb3f47f5387edfe5b1ad1bfcc84cc006fb70
image layers: 12
source_container_started: false
source_container_removed: true
historical_container_runtime_tested: false
carla_runtime_accepted: false
```

导出前、导出后和移除前的三次观察均为 `created`、PID 0、零启动/结束时间。
只把 loader/libc 两个指定 regular member 复制出来，字节大小、ELF 架构
和 SHA256 均与历史采样相同。完整 tar 没有解压成可执行 rootfs，
没有在宿主调用归档库。

前一次保留容器
`dd4bc030fa8558b4be83d98d98f375602f20cc1e20e27bcac5c320055ecc7411`
在修正规则后重新核验了完整身份、标签、隔离配置及从未启动状态，
只通过普通 `docker container rm <精确ID>` 移除；没有 force 或清理其它资源。
原失败 `provenance.json` 未修改，新清理记录另存为该次目录的
`guarded-cleanup.json`。

本轮组合检查：46 项 snapshot 测试 + 24 项 historical static-gate 测试，
共 70 项通过。这是快照阶段的检查；该阶段本身不代表执行过历史 CPU fixture。
随后 launcher 的审查与实测结果见下一节，GPU 暂停和 CARLA 验收限制仍保留。

### 历史镜像 CPU 对照结果

补强审查后已完成 S3b，详细记录见
[2026-12-01 CPU TLS 对照实测](carla-tls-cpu-results-20261201.md)。

```text
main launcher commit: 98f34cd
host baseline:
artifacts/carla-tls-offline/tls-offline-20261201T154441Z-159x4rte
historical run:
artifacts/carla-tls-historical-cpu/tls-historical-cpu-20261201T154444Z-50c5906874494d63b59ea8f0b059fb57
status: HISTORICAL_CPU_FIXTURE_PASS
mode counts: early 3/3, late 3/3, preload 3/3
container_exit: 0
container_cleaned: true
historical_container_runtime_tested: true
fault_reproduced: false
carla_runtime_accepted: false
```

宿主与容器使用相同 fixture 源码、4 线程、1000 次读取和 `[0,1]` affinity，
两端都为 9/9。容器内重新编译，实际 loader/libc hash 与历史记录一致，
所有映射的镜像依赖均经完整 tar 独立复核。未加载 NVIDIA 或运行 CARLA。
这个负面复现结果只说明小 fixture 尚不能触发原问题；不证明加载器、
UE 或驱动无缺陷，也不支持直接应用 worker bridge 修复。

## 统一检查

在仓库根目录执行：

```bash
make test-carla-compat
make test-waymax
python3 -B scripts/carla/validate_craft_task.py \
  config/carla/craft-task-20261130.json --root .
```

`test-carla-compat` 只运行选定的本地 CPU/静态测试，不自动启动历史运行时、
Craft、CARLA、UE 或 GPU。不因测试通过解除 S3b–S6 的状态。
无 ignored archive 或无 UE checkout 的机器会明确报告对应 skip；
跳过不等于历史证据或引擎源码已验收。

本轮在主工作区完成组合检查：

```text
make test-carla-compat：90 tests，全部通过，无 skip
make test-waymax：44 tests，全部通过，无 skip
validate_craft_task.py ... --root .：VERIFIED
git diff --check：通过
```

其中 bridge 的 live-source 测试只读取本地 UE 源码，并不启动或编译 UE。
`tests.test_carla_worker` 是既有 InterchangeWorker 的 fixture 回归，不是
Vulkan worker 已实现的证据。上述 90 项是上一阶段记录；本阶段统一入口
已加入快照和历史 CPU launcher 测试。未执行全量 test-local、
GPU 对照或产品验收。

本阶段最终检查：

```text
make test-carla-compat：161 tests，全部通过，无 skip
make test-waymax：44 tests，全部通过，无 skip
Craft 受限清单本地 hash 校验、文档链接、diff 检查：通过
```

`test-carla-compat` 包含 46 项快照、25 项 historical CPU launcher 及此前
CPU/静态/Interchange fixture 检查；它本身不启动 Docker 容器。

## 阅读入口

- [第一阶段实测与边界](carla-craft-compat-20261130.md)
- [历史运行时身份与执行 gate](carla-tls-historical-runtime-gate.md)
- [Bridge 设计与静态假设](carla-vulkan-bridge-design.md)
- [受限任务说明与 manifest validator](carla-craft-review-brief.md)
- [历史 CPU TLS 实测](carla-tls-cpu-results-20261201.md)

当前下一步是扩大纯 CPU 最小复现的模块/线程池上下文，或独立验证 bridge
ownership/queue mock；尚无证据支持改动 UE 的真实驱动调用路径。
不得把 S3b fixture 通过升级为 GPU 或 CARLA 通过。

## 下一阶段：线程池与模块代际

用户要求继续，已分配两个 Orca agent 在独立工作树实现。默认旧的
loader-order profile 保持原有行为；扩展 profile 尚未执行或验收。

| 任务 | 状态 | 交付 |
| --- | --- | --- |
| 原生 C++ pool fixture | IN_PROGRESS | 两个自建 TLS DSO、4 线程、20 轮；明确任务完成与卸载时序 |
| Host / historical runner 集成 | IN_PROGRESS | 固定 module-pool profile、9 个进程、maps/trace 和 hash 独立校验 |
| 主线审查与负测 | PENDING | 不接受任意库、未完成任务或伪造 unload 通过 |
| 同源码宿主与原镜像对照 | NOT_RUN | 两边源码一致、同样参数；历史环境继续无 GPU |

三种固定场景：

1. `pool-reuse`：两个库只加载一次，复用同一线程池完成 20 轮。
2. `pool-reload`：保留线程池，每轮加载/完成任务/确认静止/卸载两个库。
3. `thread-recreate`：每轮加载两个库、重建并 join 线程，再卸载。

每种重复 3 次；4 线程、每轮 1000 次读取、20 轮，只做小型 CPU 实验。
卸载前必须证明没有任务仍在访问模块；卸载后不能解引用旧 accessor 或 TLS
指针。若无法证明库实际已卸载，记为失败，不伪装成代际测试通过。
没有新增驱动加载、真实 Vulkan API、UE bridge 或 GPU 实验授权。
