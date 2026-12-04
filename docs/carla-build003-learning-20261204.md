# 第三次隔离构建：现在完成了什么

日期：2026-12-04。本机 ARM64 编译、链接和新产物保存已跑通，并经独立复核。
状态是 `BUILD_OUTPUT_PARTIAL`；新程序尚未运行，CARLA/GPU 验收仍未完成。

## 先看这条流程

```text
原始 CARLA / UE / 本地依赖缓存
    -> 独立副本和构建前清单
    -> 固定无 GPU 容器
    -> UBT 调用编译器和链接器
    -> 新 CarlaUnreal + .target
    -> stage 副本 + SHA256 核对
```

可以把它理解成：先复印一套材料，在独立工作台上组装，最后给成品和随附
清单核对编号。这次成品已经造出来，但还没有通电试车。原始材料未被构建写入。

## 三次尝试的区别

| 尝试 | 走到哪里 | 结果与解决办法 |
| --- | --- | --- |
| 001 | .NET 启动 | 匿名文件请求 2 TiB 逻辑长度，撞上 8 GiB 进程文件限制，收到 SIGXFSZ |
| 002 | UE SDK 注册 | 显式空 `UE_SDKS_ROOT` 导致空目录异常，退出 6 |
| 003 | 编译、链接、保存产物 | 使用显式兼容进程限额并省略 SDK 空变量，UBT/容器均退出 0 |

2 TiB 是进程允许的文件逻辑长度，不能理解成写入了 2 TiB 磁盘或占用了
2 TiB 内存。内存上限仍为 32 GiB、CPU/jobs 仍为 2，文件取证和 stage
验收仍限制为每文件 8 GiB；磁盘条件是采样监控，不是硬配额。

## 结果文件怎么读

准备目录：

```text
artifacts/carla-isolated-baseline/baseline-20261203T181701Z-9444b350a2e545d7aa687d8c18fd624a/
```

本次 attempt 是该目录下面：

```text
output/carla-isolated-20261204T011409Z-0c0a5b31772c484e905c6afc7b4a0138/
```

| 文件 | 如何产生 | 看它能知道什么 |
| --- | --- | --- |
| `runner-result.json` | 宿主启动器汇总实际校验、容器和清理结果 | 最终状态、输入保全、监控及清理 |
| `output/task-result.json` | 容器内固定构建任务生成 | UBT 退出、工具身份、动作分类及取证限制 |
| `output/ubt.stdout`、`ubt.log` | UBT 实际运行输出 | SDK 选择、编译/链接标签、耗时和错误 |
| `output/ubt.json` | UBT 的结构化日志 | 进一步核对本次日志事件，不单独当成完整执行图 |
| `output/artifacts-before.jsonl`、`artifacts-after.jsonl` | 对选定文件逐项 hash | 哪些内容变化，避免把旧 executable 当作新输出 |
| `output/stage/CarlaUnreal` | 从本次隔离输出复制并核对 hash | 保存的 ARM64 可执行产物，尚未启动 |
| `output/stage/CarlaUnreal.target` | 同步保存并核对的目标回执 | Game / LinuxArm64 / arm64 / Development 目标信息 |

宿主 stdout 另存为
`artifacts/carla-isolated-baseline-20261203/build-execute-003.json`，
与 attempt 的 `runner-result.json` 内容及 hash 相同。

## 这次的实际数字

日志重数得到 477 条 Compile、1 条 Link、34 条其他动作标签；
UBT 报告总耗时 1799.86 秒，约 30 分钟。标签不是完整的进程执行图。
选定前后清单各有 41811 个文件，18 项内容变化；没有变化的 hash 也不能
证明文件一定没重新编译，因为相同输入可能产生相同字节。

新 executable 为 196052224 字节，约 187 MiB，完整 SHA256：

```text
fffbd77ad2d71bb1cd0f9d992435ee8791b227b7c8a4a323018a380e8ca2ac2b
```

它与构建前的 `c9defcb3...` 内容不同；stage 与隔离输出相同，ELF64
little-endian AArch64 和目标回执核对通过。原始输入保全、宿主磁盘监控、
容器退出与清理均通过，没有启动生成的程序。

## 为什么仍是 PARTIAL

复用了既有对象文件、PCH 和静态库，没有证明所有缓存来自哪些源码，
也没有取得每个编译/链接动作完整的输入绑定。因此不能说全量 clean rebuild、
完整源码到 binary 证明或真实 bridge 已完成，更不能追认历史 binary 来源。

本次已经生成新文件，准备副本也已经被构建修改。不要把它当作未使用的
准备副本重新跑构建前全量校验、重签清单或直接重复构建；需要下一次实验时，
先明确新的输入基线与允许变化，保留这次记录。

新产物的 VulkanRHI 编译上下文已完成有限范围核对，并通过独立审查，
见[编译上下文记录](carla-vulkan-build003-context-20261204.md)。
其中 unity 是编译器一次处理的源码组合，response 是保存编译或链接参数的
文件，PCH 是预编译头。这次确认 Debug 源码在第 1 组、Pipeline 源码在
第 3 组，实际引用 `Engine.Cpp20` PCH，链接参数列出这四组对象文件。
这些记录说明本轮材料如何关联，仍不足以证明全部缓存来源或程序运行行为。

后续已实现共用原生 owner/admission 组件和默认关闭的真实 hook 提案，
见[下一阶段学习记录](carla-owner-adapter-learning-20261204.md)。owner 管理
对象生命期，admission 决定是否接收新任务。CPU 验证覆盖停止接收、等待
已有 token、发布结果及失效销毁凭证；真实 UE 补丁仍未应用或编译。
实际 callback（回调）等待关系、对象寿命和失败清理仍须证明，GPU/runtime
另有验收项，不能把组件通过当作 CARLA 已修复。
完整证据、hash 与历史过程见[实施记录](carla-isolated-baseline-results-20261203.md)。
