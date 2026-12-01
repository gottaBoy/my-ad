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
| 历史运行时静态检查器 S3a | IMPLEMENTED | 已校验 archive；完整 rootfs 尚未提供 |
| 提供带镜像来源证明的历史 rootfs | UNAVAILABLE | 明确来源、用户可读的独立 rootfs；不得从两份库推断整个镜像身份 |
| 历史容器 CPU 对照 S3b | NOT_RUN | 完整 rootfs、依赖身份和独立无 GPU launcher 通过检查后，才进行相同 fixture 对照 |
| 局部装载适配提案 S4 | NOT_IMPLEMENTED | 单变量结果支持的默认关闭提案；不得把 preload 单次推进写成修复 |
| 专用线程 bridge | DESIGN_ONLY | 先解决 owner admission / join 接入、cache 同步、callback 与参数快照问题 |
| bridge CPU mock 实现 | NOT_IMPLEMENTED | 真实 GPU API 之外验证 once-only、取消竞争、深拷贝、停机和结果传播；不代表驱动修复 |
| GPU 受控 A/B/A 复测 S5 | PAUSED | 另行安排可中断设备/维护窗口；保留真实 UE 退出、device loss 和宿主 Xid |
| CARLA 完整产品验收 S6 | NOT_ACCEPTED | world、同步 tick、RGB/LiDAR、帧对齐、持续运行、正常退出分别通过 |
| 推送本轮提交 | NOT_PUSHED | 本轮没有执行 push |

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
Vulkan worker 已实现的证据。未执行全量 test-local、历史容器 CPU 运行、
GPU 对照或产品验收。

## 阅读入口

- [第一阶段实测与边界](carla-craft-compat-20261130.md)
- [历史运行时身份与执行 gate](carla-tls-historical-runtime-gate.md)
- [Bridge 设计与静态假设](carla-vulkan-bridge-design.md)
- [受限任务说明与 manifest validator](carla-craft-review-brief.md)

当前可做的下一步是准备历史运行时来源和 CPU 对照输入。没有这些输入时，
保留明确的 `UNAVAILABLE / NOT_RUN`，不自行替换为宿主库或直接试跑 GPU。
