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
| bridge CPU mock 实现 | CPU_MOCK_PASS | 已实现并完成 17 场景与补充测试；真实 UE/Vulkan bridge 未实现，不代表驱动修复 |
| GPU 受控 A/B/A 复测 S5 | PAUSED | 另行安排可中断设备/维护窗口；保留真实 UE 退出、device loss 和宿主 Xid |
| CARLA 完整产品验收 S6 | NOT_ACCEPTED | world、同步 tick、RGB/LiDAR、帧对齐、持续运行、正常退出分别通过 |
| 上一阶段推送已验证提交 | PUSHED | 已推送至 `0109059`，包含历史 CPU、pool、bridge CPU mock、源码审计、owner 和 callback 模型；本轮 target 审计见末节 |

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
- [线程池与模块代际实测](carla-tls-pool-results-20261202.md)
- [Bridge CPU mock 实验与学习记录](carla-bridge-cpu-results-20261202.md)

模块/线程池扩展与 bridge ownership/queue CPU mock 已完成，见后文。
真实 UE owner/teardown 接入和驱动根因仍开放；
尚无证据支持改动 UE 的真实驱动调用路径。
不得把 S3b fixture 通过升级为 GPU 或 CARLA 通过。

## 下一阶段：线程池与模块代际

用户要求继续，已分配两个 Orca agent 在独立工作树实现。默认旧的
loader-order profile 保持原有行为；扩展 profile 已完成宿主与历史镜像
CPU 实测。以下表格为最终状态，后文保留中间失败和修复过程。

| 任务 | 状态 | 交付 |
| --- | --- | --- |
| 原生 C++ pool fixture | MERGED | `c0c8757`、`8ff96fa`；目录契约修复，主工作区原生 17/17 通过 |
| Host / historical runner 集成 | MERGED | `52937e1`、`ec143b4`、`723c68a`；编译 64 MiB/运行 4 MiB 文件限额分离，日志与 trace 边界不变 |
| 主线审查与负测 | PASS | pool 原生 17 项、runner 22 项通过；统一兼容测试共 200 项通过，无 skip |
| 同源码宿主与原镜像对照 | FIXTURE_PASS | 宿主 9/9、历史镜像 9/9；容器 exit 0 且已清理，原 CARLA 故障未复现 |

三种固定场景：

1. `pool-reuse`：两个库只加载一次，复用同一线程池完成 20 轮。
2. `pool-reload`：保留线程池，每轮加载/完成任务/确认静止/卸载两个库。
3. `thread-recreate`：每轮加载两个库、重建并 join 线程，再卸载。

每种重复 3 次；4 线程、每轮 1000 次读取、20 轮，只做小型 CPU 实验。
卸载前必须证明没有任务仍在访问模块；卸载后不能解引用旧 accessor 或 TLS
指针。若无法证明库实际已卸载，记为失败，不伪装成代际测试通过。
没有新增驱动加载、真实 Vulkan API、UE bridge 或 GPU 实验授权。

中间过程记录：Runner 初次合并后局部检查 56 项测试，55 项通过，1 项因
尚未交付原生 pool 源码明确跳过；当时真实 module-pool profile 仍为 `NOT_RUN`。
审查去掉了会受同 UID 桌面/其它 agent 影响的宿主 `RLIMIT_NPROC=64`；
宿主保留 AS/CPU/FSIZE/CORE、affinity 和超时限制，原生 worker 数固定为 4。
历史容器的 cgroup `PidsLimit=64` 仍精确检查，不因宿主调整而放宽。
当时新增提交等待原生模块交付、实测与整体校验，未提前推送。

原生交付 `0524a60` 已审查：初稿要求 BUILD_DIR 只有两个 DSO，但 runner
会把同一个 `tls_pool_probe` 可执行文件也放在目录中。已要求原 agent 只额外
允许经过 `/proc/self/exe` 身份核对的本进程可执行文件，其它多余条目继续拒绝。
当时原生初稿尚未合并，新 profile 尚未实际运行，没有放宽为任意目录内容来过关。

随后原生目录契约修复已合并，真实主线布局的 17 项原生测试通过。
原先 runner 原生覆盖不再跳过，进入真实编译后暴露了限额问题：

```text
artifacts/carla-tls-offline/tls-offline-20261202T013527Z-46n2sry0
status: FAIL
stage: compile-probe
exit: 4
cases: 0
stderr: g++ ... File size limit exceeded signal terminated program cc1plus
```

原因是宿主 `RLIMIT_FSIZE=4 MiB` 同样限制编译器的中间汇编/调试文件。
随后 runner agent 交付修复 `723c68a`，分离有界编译文件限额与原有
运行日志/trace 限额。原失败目录完整保留，编译失败没有标作 TLS 复现。

### 线程池对照最终结果

完整记录和入门解释见
[CPU TLS 线程池与模块代际对照](carla-tls-pool-results-20261202.md)。
日期按 UTC 为 2026-12-02；用户时区仍为 2026-12-01。

```text
host:
artifacts/carla-tls-offline/tls-offline-20261202T014622Z-u7fkd0ho
status: POOL_HOST_FIXTURE_PASS
historical:
artifacts/carla-tls-historical-cpu/tls-historical-cpu-20261202T014656Z-32008106bcec417a924037ab13c0c962
status: HISTORICAL_CPU_POOL_FIXTURE_PASS
mode counts on each side: pool-reuse 3/3, pool-reload 3/3, thread-recreate 3/3
container_exit: 0
container_cleaned: true
fault_reproduced: false
carla_runtime_accepted: false
```

源码与 controller hash 一致，历史依赖逐项与完整 tar 复核，全部轮次和
实际卸载 trace 均通过。主工作区 `make test-carla-compat` 为 200/200，
`make test-waymax` 为 44/44，均无 skip；Craft manifest 本地 hash
检查为 `VERIFIED`。没有安装或执行 Craft、改驱动或启动 GPU。
本轮代码与记录在全部验证后按用户授权统一提交、推送。

pool 阶段结束时开放的 bridge ownership/queue CPU mock 已由下一节完成。
仍开放 TLS pool 的线程创建/allocator 失败注入，以及完整驱动和 UE 上下文
的因果定位。真实 bridge 尚未实现，GPU 复测继续暂停，
不能将 CPU fixture 通过升级为 CARLA 验收。

## 下一阶段：Bridge 纯 CPU Mock

用户要求继续，按[固定实施契约](carla-bridge-cpu-contract.md)分配原生实现、
runner/校验、独立审查。工作树从已提交计划建立，GPU 暂停保持不变。
场景解释、文件用途和审查过程见
[实验与学习记录](carla-bridge-cpu-results-20261202.md)，已完成本轮 CPU mock 验收。

| 待办 | 状态 | 可验收结果 |
| --- | --- | --- |
| C++ owner admission 与有界队列 | CPU_MOCK_PASS | `7588eb3`、`f4a1c5a`；修复 maps 父目录 symlink，补独立取消请求寿命与 dispatch 决定点测试 |
| 17 个确定性场景 | CPU_MOCK_PASS | 最终主工作区 17/17，23 次 fake backend/其中 5 次 fallback，所有进程 exit 0 |
| 有界 runner 与独立检查 | PASS | `c7782f5`、`6dc75b3`；主工作区 runner 34 项通过，真实 integration 不再 skip |
| 独立契约审查 | REVIEWED | 只读审查返回；已澄清 admission、fallback、poison、最后访问与断言要求 |
| 独立审查与主工作区实测 | DONE | 审查发现已修复；统一兼容测试 243 项、Waymax 44 项全部通过，无 skip |
| 实验与学习记录 | DONE | 新旧 run 分开保留，记录源码/hash/限额/负测/剩余限制；本轮完成后按授权提交推送 |

首次只读审查发现的是契约歧义和测试缺口，尚非已证实的实现 bug。
已将[补充要求](carla-bridge-cpu-contract.md#独立审查补充)发给两个实现
agent；不改 17 个场景名或计数，也不预先宣称这些要求已由代码满足。

Runner agent 交付 `5ef4fc5`，主线以 `c7782f5` 合并。agent 工作树的
runner/design 检查共 38 项、明确 skip 2 项；缺少原生源码的 integration
为 `NOT_RUN`，没有替代 native 实现。runner 自身真实超时清理、日志/文件
限额测试已运行；这不等于 17 个 C++ 场景实测。独立 agent 正在审查该提交，
原生实现仍在进行，主工作区完整 CPU mock 对照尚未运行。

独立 runner 代码审查：30 项通过、1 项因缺少原生源码而明确 `NOT_RUN`。
另行验证了超时会清理本次子进程及其 fork 后代。发现一项可复现缺陷：
超大十六进制 device major 触发 `OverflowError`，maps 路径的符号链接循环
触发 `RuntimeError`，异常未归类时结果错误地保留为 `RUNNING`。已要求原
runner agent 局部转换为校验失败，补完整失败状态/阶段及 CLI exit 2 负测；
修复前不宣称 runner 验收完成。

随后原 runner agent 交付局部修复 `49d8e14`，主线以 `6dc75b3` 合并：
路径解析与设备号转换异常均就地转成带原始原因的 `ValueError`，
不广泛吞掉其它异常。主工作区真实执行
`python3 -B -m unittest -v tests.test_carla_bridge_cpu_runner`，共 34 项：
33 通过，1 项因尚无 `bridge.h/bridge.cpp/probe.cpp` 明确标为 `NOT_RUN`。
新增负测验证超大 major/minor、符号链接循环均落为完整 `FAIL`，
保留 case、阶段、错误和原始产物，CLI exit 2；不再留下 `RUNNING`。
`git diff --check` 通过。真实 17 场景和 ThreadSanitizer 仍未运行。

随后原生 agent 交付 `3c16123`，主线以 `7588eb3` 合并。其有界真实原生
测试 7 项通过，覆盖 17 个固定场景和补充编译测试。agent 另行构建的
ThreadSanitizer 在 1 GiB AS hard limit 下启动失败、exit 66，未运行场景，
不能计作 sanitizer 通过，也没有放宽普通资源边界。

主工作区首次真实运行：

```text
command: python3 -B scripts/carla/run_bridge_cpu_mock.py
run: artifacts/carla-bridge-cpu/bridge-cpu-20261202T125420Z-vc739yzg
code: 7588eb3
status: BRIDGE_CPU_MOCK_PASS
native_integration: PASS
cases: 17/17
engine_integration / gpu_runtime_tested / carla_runtime_accepted / fault_reproduced: false
```

该次记录证明 mock 入口实际跑通，不替代独立并发代码审查。
统一入口已加入两个 mock 测试模块，并新增 `make carla-bridge-cpu` 与
`make test-carla-bridge-cpu`，待审查完成后运行组合回归。

独立原生/集成审查共 41 项测试通过，含真实 17 场景和 runner 修复回归。
未发现已证实的锁逆序、重复执行、UAF 或已知 handle 丢失，但发现 maps
输出的父目录 symlink 可被跟随；已要求原生 agent 用逐层目录 fd/no-follow
定位并补拒绝测试。另补独立的取消请求资源 sentinel，避免其它 owner 引用
掩盖寿命测试；文档和外部 gate 明确 poison 前已提交执行的 in-flight
调用可继续，poison 后不能再作出新执行决定。修复与补证前未推送。

### 最终修复与回归

原生 agent 后续交付 `f41cf44`，主线以 `f4a1c5a` 合并。主工作区审查确认
maps 逐层打开父目录且不跟随链接，保持目录 fd 至写入结束；六类父级/
中间级链接被拒绝，普通绝对/相对路径可用，`..` 路径明确拒绝。
取消请求使用独立 sentinel，去除掩盖它的 owner 根引用；补充 gate
证明 poison 前的 in-flight fallback 保留真实结果，之后不接受新决定。

```text
command: make carla-bridge-cpu
code: f4a1c5a
run: artifacts/carla-bridge-cpu/bridge-cpu-20261202T131427Z-t083kyqd
status: BRIDGE_CPU_MOCK_PASS
cases: 17/17，全部 exit 0
fake backend calls: 23，其中 caller fallback 5
make test-carla-compat: 243 tests，通过，无 skip
make test-waymax: 44 tests，通过，无 skip
Craft manifest: VERIFIED
```

详情和输入/产物 hash 见[最终实验记录](carla-bridge-cpu-results-20261202.md)。
ThreadSanitizer 仍不可用，不计通过；目录 close 失败未单独注入，
未证明全部线程交错。真实 UE/Vulkan bridge 仍为设计，未改引擎或驱动，
没有启动 Docker、CARLA、UE、Craft、Vulkan 或 GPU。

## 下一阶段：真实 UE 接入前提审计

用户要求“列出待办项，继续”。本阶段采用
[只读源码审计契约](carla-bridge-source-audit-contract.md)，按以下顺序推进：
表内前三项为本阶段最终交付状态，后文保留启动、合并和复核过程。

| 顺序 | 剩余待办 | 状态与验收 |
| --- | --- | --- |
| 1 | owner/teardown 的真实 admission、stop、join 边界 | REVIEWED：`f0707df`，报告、区间校验与独立语义审查完成；真实实施 safety gate 仍 UNKNOWN |
| 2 | cache 全部使用方、flags、锁和 callback 前提 | REVIEWED：`03dcf0e`，独立审查未发现实质问题，仍保留运行配置/重入等 unknown |
| 3 | 独立的源码证据校验器 | BYTE_VERIFIED：`52c5fdc`，40 项合成负测通过；双报告 27 文件/181 次区间真实校验通过 |
| 4 | sanitizer 与缺失 CPU fault injection | OPEN：TSan 不能启动不计通过，不默默放宽限额 |
| 5 | 默认关闭的真实 bridge 接入提案 | OPEN：受 1/2 的真实 owner/cache/callback 证据约束；未修改引擎 |
| 6 | GPU 受控 A/B/A 与故障根因判别 | PAUSED：本阶段不执行 |
| 7 | CARLA RPC、tick、RGB/LiDAR、帧对齐与持续运行验收 | NOT_ACCEPTED：不可由 CPU/静态结果替代 |

前两项以只读真实源码报告交付，第三项只确认报告引用的字节是否与本地文件
一致，不自动证明推理正确、线程安全或原故障已修复。计划提交后已从 `main`
建立独立 agent 工作树；已有 CPU mock 代码与证据保持可重放。

计划提交 `76d4ae6` 后，三个独立工作树均启动成功：
owner 审计 `ctx_21aa30f6cf06`、cache/callback 审计 `ctx_1c4bc77e0462`、
证据校验器 `ctx_feded4d41d56`。当时只读审计与实现正在进行，尚无通过结论。

cache agent 交付 `72c61be`，主线以 `03dcf0e` 合并，收录 14 个源码文件、
17 项 findings、78 次证据区间引用、8 项 unknowns 和 3 项未实施提案。
已读创建点的 cache flags 为 0，但 Shared guard 不能替代 owner admission；
真实 allocator/debug callback 的重入、共享可变状态与运行配置仍有未知项。
详细结论见[cache/callback 审计](carla-bridge-cache-audit-20261202.md)。

校验器 agent 交付 `5cbc53b`，主线以 `52c5fdc` 合并。主工作区
`tests.test_carla_bridge_source_audit` 的 40 项合成测试通过，无 skip。
统一测试已加入该模块，新增 `make carla-bridge-source-audit` 和
`make test-carla-bridge-source-audit`，分别用于真实双报告校验与合成负测。
当时 owner 报告尚未交付，真实双报告校验为 `NOT_RUN`；
已交付的代码和 cache 报告先进入独立审查，没有提前标作源码/运行验收通过。

随后 owner agent 交付 `61a3112`，主线以 `f0707df` 合并：18 个文件、
24 项 findings、103 次区间引用、8 项 unknowns、4 个未实施候选。
关键是 layout 先于 cache Exclusive guard 销毁，bindless layout 另有 owner，
device 析构还可绕过 Prepare；只在 wrapper 加队列不能证明 outer admission。
owner 的实施 safety gate 仍为 `UNKNOWN`，不是通过。

主工作区 `make carla-bridge-source-audit` 实测返回 `SOURCE_AUDIT_VERIFIED`：
两份报告、27 个去重文件、181 次区间引用。原始输出留在
`artifacts/carla-bridge-source-audit-20261202/source-verification-FONTNlyW.json`。
组合回归 283 项、Waymax 44 项均通过，无 skip，Craft manifest 为 `VERIFIED`。
独立 reviewer 已复核校验器与 cache 报告，无实质问题；owner 报告进入最后
语义审查，期间不修改 UE、不启用 bridge 或 GPU。概念解释、输入 hash、
校验结果及未决条件见[本轮学习记录](carla-bridge-source-audit-results-20261202.md)。

### 最终独立审查与交付

owner reviewer 最后复算 18 个文件、103 次区间引用（68 个不同区间），
并独立运行双报告入口得到 `SOURCE_AUDIT_VERIFIED`、27 文件/181 次区间；
未发现需要修正的语义问题。cache/校验器审查也无实质问题。
主工作区 283 项兼容测试和 44 项 Waymax 测试均通过，无 skip，Craft
manifest 通过；文档、Makefile、报告和校验器在本阶段收尾时统一提交推送。

本阶段完成的是只读审计、证据校验与记录。8 项 owner unknowns、8 项 cache
unknowns 和 7 项未实施提案仍保留，真实接入安全 gate 不升级为通过。
下一步应优先具体化稳定 outer admission 状态及 producer 停止协议、
closed/stale/poison 的真实 UE 失败语义和 callback/caller-held lock 关系，
再评估默认关闭的接入提案；GPU 复测仍暂停，CARLA 验收仍未通过。

## 下一阶段：Owner Protocol CPU Model

审计已确认 wrapper 队列本身不足以证明真实 owner 安全。下一阶段按
[固定契约](carla-bridge-owner-protocol-contract.md)实现一个独立 CPU
生命周期模型，验证 outer admission、producer close、shutdown/drain/join、
direct destroy、generation 和 poison 的边界。

| 待办 | 状态 | 验收 |
| --- | --- | --- |
| 固定 10 场景模型 | REVIEWED | `793d15c`，独立实现审查未发现实质缺陷，字段和计数未改 |
| active token 覆盖 fallback/consume/publication | REVIEWED | Python 模型的许可与寿命顺序通过审查，不能替代原生/引擎验证 |
| direct destroy 与正常 shutdown 共用 gate | REVIEWED | 两种入口顺序的并发关闭及失败传播均有固定回归，补测 `4074ca9` |
| producer close/generation/poison 失败语义 | REVIEWED | 已审双 token queued-poison 和 pre-poison commit 负测 |
| 独立审查、回归与记录 | DONE | 主工作区 24 owner tests、307 compat tests、44 Waymax tests 通过，无 skip；本轮按授权统一提交推送 |

2026-12-03（Asia/Shanghai）按用户要求继续。计划提交 `a90219f` 后，
实现 agent `ctx_f6defd6b6847` 和契约审查 agent `ctx_0963e028b81f` 均已
启动。当时为模型开发和契约审查，不是实际 UE 接入或模型验收完成。

首次契约审查提出 enter 后与 shutdown 竞争的语义问题。已补充固定决定点：
token 取得不等于允许首次资源访问，首次访问许可与 shutdown 在同一 gate
mutex 下决定；shutdown 先赢则无资源访问/无 fallback 地取消并释放 token，
访问许可先赢则已有操作保持 token 在 Closing 期间排空。producer close
不撤销已有 token；poison 另外禁止新的 backend dispatch 决定。
实现 agent 已收到补测要求，固定 10 场景的字段和计数保持不变。

契约审查完成，另补两项确定性测试：两个独立 token 的 queued-poison
必须断言 peak 2、backend 1、fallback 0；固定单 token 场景保持 peak 1。
并发 `begin_shutdown()` 与 `direct_destroy()` 必须实际交错，断言两个
关闭者返回但 worker 只 join 一次、owner 只销毁一次。健康 poison 与
Open/Closing/Closed 生命周期改为两个独立状态，不以 poison 覆盖关闭进度。
当时这些要求已交实现 agent，实施与测试尚未验收。

实现 agent 交付 `e14b558`，主线以 `793d15c` 合并，仅新增模型、测试和
使用说明三个文件。agent 工作树 23 项测试通过，无 skip；包含 10 个固定
场景的新进程 CLI 测试和独立补充竞争测试。实现已交回原 reviewer 复核，
尚未将 agent 结果升级为最终验收。ThreadSanitizer 为 `NOT_RUN`，
该 Python 模型不证明原生 C++ memory-race 或真实 UE 的接入安全。
主工作区随后执行 `python3 -B -m unittest -v tests.test_carla_owner_protocol`，
23 项通过，无 skip，含真实 isolated CLI 子进程；`git diff --check` 通过。
独立实现审查 dispatch 为 `ctx_140950d87157`，当时结果尚未返回。

随后独立审查返回：23 项测试通过，无 skip，在文档规定的模型前提下
未发现实质缺陷；另行验证关闭 leader 失败可传播给 follower，要求将该证据
固定为回归。原实现 agent 补测 `beac8ec`，主线以 `4074ca9` 合并，
只修改测试与使用说明，不改变模型。agent 24 项通过，无 skip；
两种并发关闭顺序均验证同一错误传播、worker 实际 join 一次、owner
销毁计数为零、无活动线程，CLI exit 2 且 stdout 为空、不输出 PASS。
统一兼容测试已纳入 owner protocol，新增 `make carla-owner-protocol`
和 `make test-carla-owner-protocol`；最终主工作区验证、记录和推送进行中。

最终主工作区 owner protocol 为 24 项测试，全部通过，无 skip。
`make carla-owner-protocol` 实际运行 10 个场景，11 次 backend、3 次
fallback，stdout 单对象、stderr 为空、exit 0；有资源限制的独立子进程结果见
[Owner protocol 结果](carla-owner-protocol-results-20261203.md)。
随后 `make test-carla-compat` 为 307/307，`make test-waymax` 为 44/44，
均无 skip；源码审计仍为 `SOURCE_AUDIT_VERIFIED`，Craft manifest 为 `VERIFIED`。
本阶段记录已完成，仍不宣称真实 UE/C++ bridge 安全或解除 GPU 暂停。

## 下一阶段：Callback Wait-For 分析

用户要求继续。按[callback 等待契约](carla-callback-wait-contract.md)执行：

| 待办 | 状态 | 交付 |
| --- | --- | --- |
| 源码观察与条件性等待边对应 | REVIEWED | `28cca6e`，已独立复核十图与既有 findings，观察/假设/未知保持区分 |
| 固定十图分析与负测 | MODEL_PASS | `59db7bd`，25 新测及实际十图通过，2 SAFE_IN_MODEL/5 CYCLE/3 UNKNOWN |
| 独立契约/实现审查 | DONE | `ctx_d581fa61a89e` 审查无待修正问题，9 项针对性测试通过 |
| 集成、实际运行与记录 | DONE | 332 兼容测试、44 Waymax 测试通过，无 skip；本阶段按授权统一提交推送 |

本轮只把 callback/caller-held lock 的等待关系具体化。完成后应集中判断
真实接入缺口，不继续用增加假设模型代替 producer 注册、target build、
callback 传递调用和真实失败语义的证据。GPU 复测仍暂停。

计划提交 `f0181d4` 后，模型 `ctx_6c9af90e790b`、源码对应
`ctx_c3f8d5ed7160`、契约审查 `ctx_bf78d98dcd48` 三个独立工作树
均启动成功。当时尚无本阶段分析或测试通过结论。

首次契约审查发现等待边的语义需要收窄：同一阻塞快照中的 actor 必须
强制等待且保留列出的锁，异步完成依赖或等待前已释放的锁不能拼成环。
已补契约和对应负测要求，并同步实现及源码对应 agent；固定十图字段与
预期分类不变，也不把“移除模型持锁边”当作真实 UE 解锁修复建议。

源码对应 agent 交付 `7270571`，主线以 `28cca6e` 合并：
[源码映射与真实接入条件](carla-callback-wait-source-map-20261203.md)。
说明列出了十图的 observed/conditional/unknown、持续持锁的同刻阻塞前提，
以及五项真实接入条件。没有观察到完整 callback 到 ComputePipelineLock、
cache 写锁或阻塞 log sink 的调用链，不把条件环写成真实死锁。
agent 复核既有源码收据得到 2 报告/27 文件/181 区间一致。
当时等待图实现仍在进行，源码说明等待共同语义复核；
尚无十图实际执行结果，没有启用 profile。

随后模型 agent 交付 `81c1890`，主线以 `59db7bd` 合并，仅新增固定数据、
脚本、测试、使用说明四项。主工作区执行
`tests.test_carla_callback_wait` 和既有 source-audit 测试共 65 项通过，
无 skip，其中新增 25 项。isolated CLI 真实执行十图，得到 2 个
`SAFE_IN_MODEL`、5 个 `CYCLE`、3 个 `UNKNOWN`，环见证逐边经过负测核对。
同刻持锁阻塞、等待前释放锁和异步非阻塞的断环测试均已交付。
模型只核对 finding 引用，原始源码仍由既有 receipt 入口独立校验；
`profile_enabled` 及四个运行边界字段均为 false，ThreadSanitizer 为 `NOT_RUN`。
新增 `make carla-callback-wait` 和 `make test-carla-callback-wait`，
统一兼容回归已加入该模块。当时模型与源码说明进入独立审查，
最终整体回归、持久化结果和推送待完成。

### 最终审查与实测

独立 reviewer 复核模型与源码对应说明，未发现待修正问题；在保留继承限额的
2 CPU/1 GiB AS/10 CPU 秒下运行 9 项针对性测试通过。明确确认 expected
标签不驱动分析，环由真实派生边闭合，unknown/incomplete 不误升为 safe。

主工作区实际运行记录：

```text
code: 59db7bd
run: artifacts/carla-callback-wait/callback-wait-20261203T140642Z-o5hR8Nbw
status: CALLBACK_WAIT_MODEL_PASS
cases: 10
classifications: SAFE_IN_MODEL 2 / CYCLE 5 / UNKNOWN 3
exit: 0
stderr: empty
profile_enabled / engine_integration / gpu_runtime_tested / carla_runtime_accepted / fault_reproduced: false
make test-carla-compat: 332 tests，通过，无 skip
make test-waymax: 44 tests，通过，无 skip
source receipts: SOURCE_AUDIT_VERIFIED，2 reports / 27 files / 181 ranges
Craft manifest: VERIFIED
```

五个环见证已独立逐边核对，输入 hash 前后未变。限额运行经现有测试辅助入口
执行，普通 Make 命令不设置测试限额。详情、文件用途、hash、分类解释与
下一步真实证据见[本轮学习记录](carla-callback-wait-results-20261203.md)。

本阶段已完成，不认定真实 UE 死锁，也未证明真实接入安全。后续集中在
owner 状态的实际归属、真实 producer/关闭入口、目标 binary/macro profile、
callback 传递等待和真实失败语义五项证据；不再用增加假设图替代它们。

## 下一阶段：Target Binary 与 Compile Profile

按用户“继续”要求，优先核对真实目标身份，见
[只读核对计划](carla-target-profile-plan-20261203.md)：

| 待办 | 状态 | 可确认的结果 |
| --- | --- | --- |
| 历史诊断 binary 与 `.target` 身份 | REVIEWED | `d877ac8`：独立复核 7 输入与 ELF 通过，hash 匹配历史声明，receipt/build 关联仍 UNKNOWN |
| CarlaUnreal Game 编译上下文 | REVIEWED | `e9757dd`：24 输入及明确宏/条件/link/UBT 日志已独立复核，profile 绑定 UNKNOWN |
| 双报告关联与独立审查 | DONE | 两报告审查无待修正问题；不用 HEAD、mtime、目录名冒充同次构建 |
| 记录与输入复核 | DONE | JSON/中文报告、42 项定向留痕测试和结果记录完成，本阶段按授权统一提交推送 |

已从历史 REA command 定位原诊断 stage，发现同路径 `.target` 声称
LinuxArm64 Development Game；也找到对应项目 VulkanRHI 的 response/
definitions。初查旧 build manifest 主要记录源码/工具链，尚不能证明最终
binary 与当前源码/宏完全绑定。本轮不调用旧 manifest capture/verify，
不读取权限受限目录或执行其中命令，不启动 GPU。

计划提交 `2052605` 后，binary agent `ctx_32746ea3ed3b` 和 compile agent
`ctx_e05e93e4972c` 均已从 `main` 启动独立工作树。当时无本阶段身份匹配
或 compile profile 已获证明的结论，交付后再交叉核对与独立审查。

binary agent 交付 `1ea99fe`，主线以 `d877ac8` 合并，详见
[诊断目标身份报告](carla-target-binary-audit-20261203.md)。
7 份只读输入中的 executable 为 196052224 字节，完整 SHA256 与历史
`c9defcb3...d99a3e8` 声明一致，ELF 为 AArch64、GNU build-id 为
`3ef77b2f7641b244`。这是当前文件与历史声明的匹配，不是新的运行证据。
同目录 `.target` 的 Version.BuildId 和旧 manifest 仍未与这些输出字节
绑定，target compile profile/build gate 保持 `UNKNOWN`。报告进入独立
语义/文件核对，当时 compile 审计仍在进行，没有启用 profile 或修改 UE。

compile agent 随后交付 `2242401`，主线以 `e9757dd` 合并，见
[Game 编译上下文报告](carla-target-compile-audit-20261203.md)。
24 份输入共 969568 字节，保留 response、shared definitions、源码条件宏、
link 输入、两份 target receipt 和有限 UBT 日志。当前 link 表含四个
VulkanRHI unity object 与 Pipeline object，没有单列 Debug object；
这不证明 Debug 未编入，也不证明保存的 Debug response 被实际使用。
两 receipt 的 Version.BuildId 不同，compile/PCH/unity/link/stage-copy
仍没有同次内容 hash 关联，target compile profile 维持 UNKNOWN。

独立 reviewer 已完成 binary 审查：7 份输入、完整流式 hash、ELF notes、
receipt/manifest 字段均匹配，没有待修正问题。compile 报告随后进入独立审查，
没有追加 fake 模型或重跑历史构建，也不启用 profile。

主工作区随后用既有只读 helper 复核 compile 报告全部 24 份文件，
969568 字节、SHA256 和 recorded identities 均一致，最终路径复查通过。
两报告共享的 diagnostic `.target` 路径/大小/hash 相同；原 owner/cache
源码收据仍为 `SOURCE_AUDIT_VERIFIED`（27 文件/181 区间）。
这是输入一致性和报告关联核对，不将 UNKNOWN 升为 compile-profile PASS。
compile 独立审查 dispatch 为 `ctx_d32748a5d35f`，当时结果尚未返回。

### 最终独立审查与交付

compile reviewer 后续复核 24 份输入共 969568 字节，大小/hash/身份、
明确宏及有限缺席项、PCH/平台路由未知、unity/link 关联限制和两个 receipt
的 Version.BuildId 差异均与报告一致，未发现待修正问题。两个报告共
30 个不同输入路径，只有诊断 `.target` 重合。

主工作区定向执行 `tests.test_carla_build_manifest` 与
`tests.test_carla_fork_provenance` 共 42 项，通过、无 skip；仅使用临时
fixture，没有对历史 manifest capture/verify、编译、启动或修改 UE/stage。
原 owner/cache 源码收据仍为 `SOURCE_AUDIT_VERIFIED`，27 文件/181 区间。
本阶段只新增报告，不将上一阶段完整兼容/Waymax 数量写成本轮重跑。

本轮结果、关键词、输入/输出绑定缺口和文件用途见
[target profile 学习记录](carla-target-profile-results-20261203.md)。
审计交付完成，target compile profile/build gate 仍 UNKNOWN。
下一步仅优先找已保存的同次 action/PCH/unity/link/stage 关联；如果未保存，
如实记录历史证据缺失，不能用未来新构建追认旧 binary 来源。
真实 owner/producer/callback/failure 接入证据与 GPU/CARLA 验收仍开放。

## 按方案优化：新基线隔离构建

用户明确要求“按照方案优化”。本阶段实现可执行的新基线入口，见
[隔离构建契约](carla-isolated-build-contract.md)，不再只补模型或审计。

| 待办 | 状态 | 验收 |
| --- | --- | --- |
| 隔离副本、选定输入和资源预检 | BASELINE_USED | 构建前完整验证通过、原始输入保全通过；副本现已被合法构建修改，不自动当pristine重跑 |
| 无 GPU 的固定 UBT 构建入口 | COMPILE_STAGE_VERIFIED | 第三次UBT/container退出0，新ARM64 binary/receipt和stage经独立复核；未运行target |
| 隔离 UBT 的显式兼容进程限额 | VERIFIED_IN_BUILD | 实际2TiB进程/8GiB取证分离及1884次宿主监控通过；保留采样/缓存来源限制 |
| 显式空 `UE_SDKS_ROOT` 纠正 | VERIFIED_IN_BUILD | 第三次实际LinuxArm64 SDK buildable，树内工具链发现通过，无安装/引擎patch |
| 本轮 compile/link/output 关联记录 | PARTIAL | 新产物/前后清单/链接及stage已核对；缓存来源和完整action绑定未证明 |
| 独立审查与实际准备/构建尝试 | STAGE_COMPLETE | 第三次成功及独立结果复核完成，前两次失败保留；入门见构建003学习记录 |
| 固定 `.NET` 启动诊断与信号错误记录 | TREATMENT_VERIFIED | 启动对照及第三次真实UBT均越过fsize障碍，历史控制/失败回执不改写 |
| 新binary的VulkanRHI编译上下文 | REVIEWED_PARTIAL | 报告已以 `e636dc4` 合入，窄关联经独立审查；主工作区复核37份小文件hash一致，完整宏/action/cache仍未证明 |
| 原生 owner/admission 与真实 hook 提案 | CPU_VERIFIED_UNAPPLIED | `2f0e653`、`1a52667` 已合入；P2修正经复审，六文件补丁仍未应用/未编译，启用受阻断 |
| 三阶段RHI清理与失败状态 | REVIEWED_UNAPPLIED | `8337eae`已合入并经独立审查；本体不冒充整体完成，直接Destroy先到仍拒绝，真实引擎未接入 |
| debug callback共享状态修正 | REVIEWED_UNAPPLIED | `c61a918`、`0da43ec`已合入，补丁/24源码收据复核和完整兼容396项通过；实际sink锁序/构建仍未证明 |
| UE bridge 接线提案与 CPU 验证 | REVIEWED_UNAPPLIED | H已以`1cf41a5`/`866f4c4`合入，双路审查与完整兼容447项通过；实际UE未构建/应用 |
| 完整UE翻译单元与启用分支编译 | NEXT | E只读核对固定新输入、include/target-wide宏与compile-only策略，尚未执行 |
| GPU A/B/A 和 CARLA runtime | PAUSED | 仍需另行授权与维护窗口 |

2026-12-04 最新结果：第三次隔离构建成功，日志有 477 条编译、1 条链接标签，
新 binary 为 `fffbd77a...ca2ac2b`，约 187 MiB。stage、ARM64 格式、目标回执、
原始保全、监控和清理均经复核；状态仍为 `BUILD_OUTPUT_PARTIAL`。
先看[第三次构建学习说明](carla-build003-learning-20261204.md)，以下保留实施历史。

本轮[VulkanRHI 编译上下文](carla-vulkan-build003-context-20261204.md)的独立审查
`ctx_466cb5ce60e2` 已完成，未发现待修正问题。主工作区另核对报告身份及
37 份小证据共 2790723 字节的大小、SHA256 和读取前后身份，一致。
仅完成本轮保存证据的窄关联。后续已实现共用原生 owner/admission 组件，
完成 CPU 验证与六文件真实 hook 提案，见[阶段计划](carla-owner-adapter-plan-20261204.md)
及[学习记录](carla-owner-adapter-learning-20261204.md)。
首次审查的 P2 失效销毁许可问题已修正并经独立复审；提案仍未应用，启用
分支有编译阻断。caller-held guard/callback 等待关系、完整 producer、
token 前对象寿命及真实失败清理策略尚须证明，跨线程 bridge 仍未实现。

下一轮已按[多agent实现清单](carla-bridge-next-implementation-plan-20261204.md)
并行派发生命周期清理、callback共享状态修复、真实producer/token前寿命证据
三项任务。C的producer证据已独立审查并以 `1a86e26` 合入，主工作区校验与
20项定向测试通过，覆盖仍PARTIAL；A经独立审查以 `8337eae` 合入三阶段清理，
原始源码/补丁检查通过，B已交付 `8e45a21` 并进入独立审查。
协调者在A/C合入后实际运行完整兼容374项通过、无skip，包含当前22项
owner-adapter和20项producer证据；尚未合入的B不计入。
全程序寿命、外部父任务准入及真实bridge仍未证明/实现，不启用GPU/runtime。

B随后独立审查通过并完成格式整理，以 `c61a918`、`0da43ec` 合入，实际应用
后的源字节保持相同。主工作区补丁检查通过，学习说明与make入口已补齐。
新[能力补齐计划](carla-capability-completion-plan-20261205.md)继续推进外部父任务
准入G、共用专用线程W和真实Vulkan类型适配V；三项尚未交付，不提前认定通过。
本次B集成完整兼容实际396项通过、无skip，包含B的22项及已有374项；
两种patch应用后源字节一致，24份sink源码/59个区间位置复核通过。

后续G/V已分别以 `5e42106`、`09a2353` 交付，独立审查
`ctx_889d5b3f5bf9`、`ctx_16fb35561dcc` 进行中，尚未合入。V的14项CPU通过
绑定当时未提交W头；W头后续已变化，最终提交后必须复验。旧UE提案与W对
Token commit/returned责任存在接线差异，新增H项统一Permit传播、服务构造/
关闭和真实worker线程旁路；该项未实现，不以类型适配替代完整引擎接入。

W随后以 `ac02d5b` 交付，worker的90项测试通过、旧17场景契约保持；独立
审查 `ctx_476e4c094cd9` 已启动。V独立审查未发现具体问题，现以
`ctx_965784a09751` 对最终已提交W复跑全部14项依赖测试；此前可变W上的
通过记录不追认新代码。G仍待审查，三项尚未合入，完整UE接合H仍未实施。

V该项复验已返回：14项通过、无skip（2.969秒），报告提交 `741ec46`，
W/owner头及11份Vulkan头身份匹配最终提交。仅报告追加，适配代码和测试
未变化；G/W审查尚未返回，不将依赖通过当作W服务实现审查或UE接合完成。

W首轮审查随后发现P2旧facade在线程退出回调中与join互等、P3必需头文件
缺失被SkipTest两项；已交 `ctx_05813910159e` 修正和补回归。W暂不合入，
V此前依赖证明保持精确字节范围，G仍待审查，UE协议接合与runtime未启用。

G独立审查随后通过，26项方法无skip，声明的单槽/选定compute范围内未发现
具体正确性阻塞；作者以 `ctx_a097090826f8` 整理补丁artifact格式，要求新/
旧应用源字节相同及默认空白检查通过后集成。W两项修正仍在进行，G/V未合入。

W修正已以 `55fb5bc` 交付，93项测试和旧17场景CLI通过；core/owner头未变，
V最终依赖范围保持。复审 `ctx_ab7b2e7c3168` 进行中。G仍仅在临时副本核对
同字节补丁表示，主工作区未合入这些代码，运行/profile状态不变。

随后W复审确认P2/P3解决、无新问题，G同字节格式整理也通过。主工作区已
合入W `550c64d`/`4be3528`、V `7bab766`/`8ae3a7c`、G `2f8c401`/`03eb001`。
W/V检查点421项通过；新增G后完整兼容实际432项通过、无skip（61.712秒）。
G三源码身份/默认应用检查及旧新patch完整应用字节比较通过，原始UE未变。
集中make入口和[学习说明](carla-worker-vulkan-learning-20261205.md)已补齐。
实际UE协议接合H接下来实施，完整engine/runtime及全程序producer/ref寿命
仍未验收，不能把真实CPU线程和Vk类型通过解释为驱动故障已修复。

G/W/V集成检查点 `3209de9` 已推送，H真实UE接线任务
`ctx_0f96ff31c897` 已在独立子工作树启动。该任务统一Token/Permit提交边界、
服务构造与关闭，不提前移除启用阻断；实际源码未应用，GPU/CARLA仍暂停。

H后以 `64a2893` 交付，93项定向方法通过、无skip，包含新W只读accessor后
V全部14项复验。核心接线review `ctx_d106e3a2b53b` 未发现具体问题，9项
定向方法通过；真实UE源码构造/析构与组合review `ctx_4cea950dafc1` 仍在
进行。H未合入主线，432项检查点不提前计入H，运行/profile继续false。

H第二路源码review随后通过，14项方法无skip、无具体正确性阻塞；一条
guard-only负测flags与报告不完全一致，已交 `ctx_77f5a991c2c9` 最小整理。
E准备 `ctx_a8506973d4aa` 只读研究既有隔离流程中的实际编译输入/宏/头安装，
没有复制、构建或执行引擎；H仍待集成，GPU/CARLA不启用。

H flags整理后已以 `1cf41a5`、`866f4c4` 合入。主工作区六源码身份/临时
补丁检查通过，完整兼容实际447项通过、无skip（81.892秒），包含新W头
上的V全部14项和H15项。make集中入口和
[H学习说明](carla-ue-compute-wiring-learning-20261205.md)已补齐。
E仍仅准备隔离编译方案，实际UE翻译单元、原始引擎、GPU/CARLA未运行。

本次预检：主工作区干净；磁盘约 1.2 TiB 可用，系统内存约 85 GiB available；
精确 cached image `6dd61c...` 仍为 Linux/arm64。UE 原树有一项已知
`VulkanPipeline.cpp` 修改，必须保留；CARLA tracked 工作树干净。
完整 `du` 在 45 秒截止内未结束，不虚构总大小；后续按实际选定集合有界扫描。
旧构建入口会 rw 原始源码并用 host network，本轮改用新的独立副本与 launcher。

计划提交 `26f073f` 后，准备实现 `ctx_e92c4a2efb80`、构建入口
`ctx_5089739ddbc8`、初始审查 `ctx_234f7ae617f8` 均已从 `main`
启动独立工作树。原代码/产物尚未复制或编译；交付后协调者合并、审查并
实际执行有界准备与构建尝试，不将工具实现误称为新基线已构建。

初审已完成：现有 `CarlaUnreal.rsp` 明确引用 CMake 缓存的五个静态库，
插件四个 `.def` 是指向该缓存的容器绝对 symlink。契约现已补上固定、
有界、独立复制的 `cmake_cache` 输入和两处只读挂载；不挂载原 artifacts。
准备/构建 agent 共用回执格式，分别提供构建前完整副本验证和构建后
原始输入保全验证。磁盘预算增加显式 64 GiB 构建增长量，daemon 日志禁用，
直接 UBT DLL 入口绕过 `.unrealrc`。上述是已确认的实现要求，实际执行仍待交付。

后续只读审查确认缓存包含所需的 87 个缓存 include 路径和五个库，
四个重写相对链接在 host/container 均可解析。发现 UE SDK 有九个指向
image 内 LLVM 18 的绝对 symlink；契约已增加逐路径、逐目标的精确例外，
主机不跟随，容器预检解析/hash。UBT 固定使用 image 的
`/usr/share/dotnet/dotnet`。这解决准备策略与现有 SDK 的已知冲突，
仍不代表完整依赖闭包或缓存源码来源已证明。

准备实现已以 `d3b06a2` 合入，独立代码审查进行中。首次实际只读 plan
在 `selected-scan` 停止：`CarlaTools` 也有四个同名 `.def` 指向既定缓存，
原映射只覆盖 `Carla`。已核对精确目标，向准备 agent 发送修正和回归测试，
无源码复制、容器或构建启动。命令、失败回执摘要及文件用途见
[本轮实施记录](carla-isolated-baseline-results-20261203.md)。

CarlaTools 修复和 runner 已合入；主工作区实际运行 62 项新测试全部通过。
第二次 plan 停在 UBT 目录的 image-tool 链接；随后 no-Git 有界元数据诊断
完整遍历 589837 条目，只找到两个额外 UBT 映射，已分别派给准备/runner
作者补齐。独立准备审查还复现 Git clean/process filter 写 fixture 与
增长输入超额复制两个问题，先修再恢复实际 plan/复制。完整内容 hash、
依赖闭包、实际构建与 GPU/runtime 验收均未因此提升。
