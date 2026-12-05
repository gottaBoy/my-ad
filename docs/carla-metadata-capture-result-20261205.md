# 首次固定元数据采集结果

日期：2026-12-05。本次只执行了一次真实采集，主线输入为已推送的 `6643368`。
执行前工作区干净，边界见[执行前记录](carla-metadata-capture-preflight-20261205.md)。
结果是 **CLI exit 1 / METADATA_INVENTORY_INCOMPLETE**，不是元数据可用性通过。
遇到未知 Docker 语义后没有修改白名单、重试或扩大采集范围。

## 实际执行

```sh
env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD \
  -u UE_SDKS_ROOT PYTHONDONTWRITEBYTECODE=1 \
  python3 -I -B -S scripts/carla/inventory_private_ubt_metadata.py --capture
```

新 attempt：

```text
artifacts/carla-private-ubt-metadata/
  carla-private-ubt-metadata-20261205T165927Z-7cc0320efe824ea0aa9fc5a898d25e7b/
```

名称时间为 `2026-12-05T16:59:27Z`，即本地 America/Los_Angeles 的
`2026-12-05T08:59:27-08:00`。没有复用 PLAN_ONLY 输出中的随机名称。
终端返回的 JSON 与保留文件均报告 INCOMPLETE；没有后续后台执行会话。

| 观察项 | 实际结果 |
| --- | --- |
| Docker 控制命令 | 6 次，原始退出均为 0 |
| 命令顺序 | image inspect、create、三次 owned inspect、ordinary full-ID rm |
| 父目录 HEAD | 1 次：`/root`；首项即拒绝，未完成计划中的 82 次 |
| 元数据复制 | 0 次；不能判断 14 个文件是否存在或可用 |
| 容器进程 | 从未启动；最后 inspect 为 created、Running=false、Pid=0 |
| 容器清理 | exact full-ID ordinary rm 退出 0，返回相同完整 ID |
| 文件系统成功发布路径 | 未到达；此次不证明 O_TMPFILE 成功发布兼容性 |
| 编译、链接、GPU/CARLA | 均未执行，build_authorized=false |

完整 owned ID 为
`dd006aee69ef7fdb99a713f5969e2d0417c4206dab7db47f8a86c88c22e652df`。
inspect 同时保留空 mounts、runc、readonly、network/ipc none、RestartCount=0、
StartedAt/FinishedAt 零值和 OOMKilled=false。`cleanup.stopped=true` 表示确认未运行，
不是调用过 stop；本次没有 start/run/exec/stop/kill/force/pull。

## 卡在哪里

第一个 HEAD 的 HTTP 状态是 `200 OK`，但其未认证响应头声明：

```text
Server: Docker/29.2.1 (linux)
Api-Version: 1.53
```

当前 `ue_private_link_ubt.py` 的 `parse_parent_head` 只接受已审查的
`Docker/27.5.1 (linux)` 与 API `1.44/1.45/1.46/1.47` 组合，因此报错：

```text
PRIVATE_UBT_INCOMPLETE: unknown daemon parent-Lstat semantics/server API cohort
metadata inventory capture/cleanup incomplete
```

第二句是采集完整性检查的通用错误，**不表示本次容器清理失败**：
实际 `cleaned=true`，但是 `copied` 尚未取得。
版本值只是保留响应头的声明，不是本报告另外执行 daemon version 命令的结果，
也不构成对 daemon 实现身份或文件解析语义的认证。

学习时可以把它理解为“门卫拿到了一份新格式的通行证”：
服务器回答了请求，但我们尚未确认这版服务器如何处理父目录和符号链接。
程序在读取 package 内容之前停止，所以不能说文件坏了、包不存在或 ARM64 不支持。
这也不是 C++/Rust、GPU 驱动或 UE 编译错误；本次尚未走到那些阶段。

不能只把版本字符串加进允许列表。下一步应对固定官方版本的 archive HEAD、
祖先目录解析、Lstat/链接、stat 字段、错误响应和版本协商做语义比较，
列出支持条件和最小正负测试，再审查是否可以实施兼容。
当前已派发只读取证/方案任务 `ctx_2615dbf644e0` / `task_74826ae22993`。
该任务不授权修改生产代码、访问 Docker/socket 或重跑采集。

## 证据文件怎么读

原始文件保留在上述 attempt，未改写旧 attempt 或成功记录。
主要文件如下；其余六对 `control-N.stdout/stderr` 由结果 JSON 逐个登记 hash。

| 文件 | 如何产生、有什么用 | Bytes / SHA256 |
| --- | --- | --- |
| `inventory-result.json` | 本次入口写入的失败结果；汇总退出、错误、源身份、HEAD、清理与磁盘观察 | 24702 / `e66e5880229a3693d26a3d52653c18ccf81ec95125845f7fbba2855d868e076a` |
| `package-parent-before.json` | 首个父目录检查的原始 request/response 及拒绝原因；用于离线分析 | 807 / `730d86a78042abec7940a002b8b71d19b8386d451cc0b070a469cf089727d698` |
| `package-metadata-before.json` | 固定索引/预期集合声明；不能把它当作已复制文件清单 | 6421 / `dcdc4ca4339b835c65c1ab50623711abb2a2afcc13af15d5ec56a9123e38cf60` |
| `container-created.json` | 初次检查 fresh 容器配置与从未启动状态 | 结果 JSON 引用并保留相邻原始 inspect |
| `image-inspect.json` | 固定缓存镜像的 inspect 结果 | 不表示运行过镜像 |
| `sources/` | 入口在操作前保留的五份精确源码/声明副本 | 起始身份与执行前记录一致；本次未完成成功路径的最终整套复验 |

结果中 `publication_failure_path="inventory-result.json"` 表示失败记录写到了这个名字。
`publication_protocol` 字段存在不等于成功发布分支已经执行；
必须一起读 `status`、`errors`、CLI exit 与 failure path。
不能因为文件名是 result 或六条 Docker CLI 都退出 0，就把整体报告为通过。

## 资源与保全

磁盘监测实际有 2 个样本，finished/closed=true，errors 为空：

| 指标 | Bytes |
| --- | ---: |
| baseline free | 773270065152 |
| minimum free | 773268660224 |
| observed maximum free loss | 1404928 |
| required reserve | 274877906944 |

最大采样间隔为 0.24036379500466865 秒。free loss 是同一文件系统的观察，
不能全部归因于本次任务。结果写出后的 attempt 由 `du -sk` 观察为 1408 KiB，
包括源码副本和文件系统分配；它不是 metadata payload 大小。
本次共享计数保留 stream478 B、metadata/transport29091 B、7 个逻辑/物理项、
1 个 parent HEAD；不是固定 14 个文档的成功重建计数。

ORIGINAL、旧 build003、已使用 E5、catalog、SDK/NuGet、系统和驱动未因本次修改。
没有启动容器进程，因此没有本次 UE/GPU 运行内存峰值可报告。
没有重试、下载、安装或第39次求值，生产预算仍为38次。

## 对总目标的影响

这次完成了“一次真实小采集及失败归档”，新增了具体 Docker 语义兼容卡点。
**T7.5 仍开放，21项主验收仍关闭5项、开放16项。**
完整 source/SDK/package 闭包、私有 UBT DLL、同版 UE 编译/链接和
CARLA 功能矩阵没有由本次证明，GPU/CARLA runtime 继续 PAUSED。

并行工作继续：T9 默认关闭入口的三个 P2 交原作者修正；
B 调用图报告 `aea079d` 交独立审查 `ctx_790a692e6690`，
其源级顺序结论不代替真实宏、插件、ABI 或引擎执行。

后续只读取证已形成[兼容方案报告](carla-metadata-first-failure-compatibility-20261206.md)，
作者 `f4206eb` 的原文以 `c694ddf` 保存，独审 `ctx_6f32e5255737` 继续。
该报告和本次失败记录均不授权修改生产profile或重跑采集；原始attempt保持不变。
