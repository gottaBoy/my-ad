# CARLA / DGX Spark：局部兼容研究第一阶段

日期：2026-11-30，America/New_York。宿主 shell 显示 Asia/Singapore 时间，
因此同一时刻可能显示 2026-12-01；本记录按本次对话时区记日期。

## 1. 范围与当前结论

用户选择“保留现有 ARM64 移植，用工具辅助研究局部兼容问题”，不是授权
全量重写、恢复 GPU 实验或更换驱动。

**本轮完成：源码审查、历史证据复核、自建 CPU TLS 探针和测试。**
没有修复或重测 CARLA；没有安装或执行 craft-anything，没有启动编码代理、
CARLA、UE、Vulkan、NVIDIA 库或 Docker，也没有修改第三方源码与系统配置。

本轮的探针是我们写的独立小程序，不能说成“Craft 已经生成并验证了修复”。

## 2. craft-anything 的角色

审查固定在提交 `5e8a9c7e48259bf89d280aeed179629d1168ee28`，不是可漂移的 main。
来源文件和 SHA256 记录在
[源码审查锁文件](../config/carla/craft-review-20261130.json)。

审查到的边界：

- README 把项目标为 early alpha；重建流程会交给编码代理。
- `crates/ai/src/rebuild/kinds/game.rs` 中 `default_stack` 在 Deep 模式、
  本地原项目且识别到相应引擎时，才根据原引擎选择默认栈。
  **不是“只要输入 CARLA，就必定自动保留 Unreal”**。
- 该文件注册的是构建、截图、自测、mechanics 和特定条件下的 credits 检查；
  这些不是本项目的 GPU 稳定性、传感器或物理一致性验收。

因此它可以作为分析/编码工作流的工具选择，不能代替下面的证据门禁。
本轮只读取上游代码，没有克隆完整仓库、执行安装脚本或注册 MCP。

## 3. 先研究哪个问题

历史入口：[2026-11-07 bridge REA](carla-vulkan-bridge-rea-20261107.md)。

```text
CARLA / UE 后台线程
  -> NVIDIA 编译库访问 thread-local storage
  -> 捕获到 DTV 模块槽为零
  -> base + 8 = 0x8
  -> SIGSEGV
```

TLS 在这里是 Thread-Local Storage，线程局部存储，不是网络加密 TLS。
DTV 是加载器用于管理线程 TLS 模块的表。

原记录的提前加载实验跨过了部分 compute 创建，但随后 device loss，
宿主还有 Xid 109。**谁、何时、为什么造成空槽仍未知**；
不能直接宣布 glibc bug、驱动 bug 或 UE 内存破坏。

优先级：

1. 复核已捕获的 TLS 算式、线程关联、原始 marker 和提前加载命令差异。
2. 用不加载驱动的小程序检查普通动态 TLS 的加载顺序。
3. 再设计历史容器运行时的 CPU 对照，不把宿主测试当容器测试。
4. 有具体证据后才写加载适配提案；worker bridge 是备选，不先应用。
5. GPU 复测单独安排可中断设备/维护窗口，不属于本阶段。

## 4. 历史证据校验

新增脚本：

```bash
cd /home/my/workspace/autodrive/my-ad
python3 scripts/carla/validate_tls_archive.py
```

脚本只读文件，不执行档案中的 Python、加载器、libc 或 NVIDIA 驱动。
检查包括：

- `PC = driver_base + 0x34d610`，信号地址为 `0x8`；
- `x0 + x3` 的 64 位回绕算式；
- descriptor、resolver、dynamic argument、TCB 和 DTV 槽之间的关联；
- 故障线程与未返回 compute marker 的线程一致；
- 归档 loader/libc 与当时映射路径文件的 hash 对应；
- 两条 GDB 命令只差 inferior 的 preload 和输出路径；
- 原故障入口在 preload 中实际返回成功；
- 后续 device loss / inferior exit 1 和宿主 timeout 仍保留。

本轮实际返回 `HISTORICAL_EVIDENCE_VALIDATED`，不叫运行 PASS。
它不检查当前宿主驱动身份，不做新故障复现；hash 也不是可信签名。
档案缺失时应失败，不能跳过关键输入后仍声称证据齐全。

## 5. CPU TLS 探针

源码在 `scripts/carla/tls_probe/`。只编译/加载自建的 `libtls_fixture.so`：

```text
thread_local [guard_word, value_word]
                0 字节      +8 字节
```

三种顺序：

| 模式 | 库加载时点 | 测什么 |
| --- | --- | --- |
| `early` | 创建工作线程之前 dlopen | 库先、线程后 |
| `late` | 四个工作线程均已启动并等待后 dlopen | 线程先、库后 |
| `preload` | 只给该探针子进程设置 LD_PRELOAD | 进程启动时装载自建库 |

每个工作线程读取初始值、写入自己的标记并反复读取；
要求每个线程地址不同、值不串扰、guard 不变。

使用 GCC 的 AArch64 `-mtls-dialect=desc`，另用 `readelf` 确认实际存在
`R_AARCH64_TLSDESC`。不直接读写私有 TCB/DTV，不伪造 resolver，
不调用 Vulkan，不修补 NVIDIA 二进制。

入口：

```bash
make test-carla-tls-offline
make carla-tls-offline
```

第一条构建临时测试 fixture，测试退出后自动清理。
第二条保留一次完整记录。默认两个 CPU affinity、4 个工作线程、
每线程 1000 次读取、3 轮 × 3 模式；编译并行度为 2。
preload 只指向本次自建库，不指向 NVIDIA 库。

## 6. 本轮实测

```text
artifacts/carla-tls-offline/tls-offline-20261130T162106Z-o2l1xnyo
```

宿主 AArch64、glibc 2.39、GCC 13.3.0，CPU affinity `[0,1]`：

- early：3/3 `FIXTURE_PASS`。
- late：3/3 `FIXTURE_PASS`。
- preload：3/3 `FIXTURE_PASS`。
- TLSDESC 重定位存在；原生进程未观察到 NVIDIA/Vulkan/CUDA 库映射。
- 三种顺序只加载自建代码，未启动 CARLA/GPU。

**这只说明当前宿主上的这个小 fixture 没有复现异常。**
它没有加载历史容器里的 loader/libc，没有加载 NVIDIA 库，也没有复现 UE
线程池、模块装卸、内存布局、着色器输入或故障前调用历史。
不能据此排除加载器问题，更不能把结果升级为“CARLA 已修复”。

第一次尝试把输出放到 root 所有的旧 `artifacts/carla` 被权限拒绝，
尚未编译或运行探针；没有改权限，改用用户可写的新目录后完成上述运行。

每个结果目录：

| 文件 | 作用 |
| --- | --- |
| `source/` | 本轮编译的源码副本 |
| `build/` | 自建 fixture 和探针二进制 |
| `configure.log` / `build.log` | 编译过程 |
| `relocations.log` | TLSDESC 重定位检查 |
| `1-early.log` 等 | 每个新进程的实际结果 |
| `result.json` | 条件、9 次结果、源码/二进制 SHA256 和结论边界 |

旧 `artifacts/rea-bridge-20261107` 未回填修改。

本轮验证命令：

```text
make test-carla-tls-offline：12 tests，全部通过
make test-waymax：44 tests，全部通过
git diff --check：通过
新文档本地链接、源码审查锁文件格式：通过
```

负测覆盖寄存器/descriptor/TCB/DTV 不一致、错误线程、缺失证据、
不完整结果、资源越界、未 preload 却请求 preload，以及缺少自建库。
未运行全量 `test-local`、UE 构建、Craft 自测或 GPU 产品回归。

## 7. 引擎接入点，只读确认

现有 `third_party/unreal-engine` 中：

- `VulkanPipeline.cpp` 的 `CarlaPipelineHistory::CreateComputePipeline`；
- 调用者 `CreateComputePipelineFromShader` 持有 shader module 引用与
  `FScopedPipelineCache`；
- `EntryPoint[24]` 和可选 subgroup `pNext` 指向调用者栈。

这意味着未来若采用 worker，必须同步等待真实 API 返回，保留对象与栈参数
生命周期，并处理 cache 锁、回调重入和 device 析构。**本轮未写入或应用
worker 补丁**；仅凭 CPU TLS 通过，没有理由自动改变 UE 的调用线程。

## 8. 阶段门禁与下一步

| 阶段 | 验收 | 本轮状态 |
| --- | --- | --- |
| S0 工具源码审查 | 固定 revision 与文件 hash | 完成；工具未执行 |
| S1 历史证据复核 | 原始关联、算式、日志一致 | 完成；不是新运行 |
| S2 宿主 CPU fixture | 真实 TLSDESC，三种顺序 | 完成；9/9 |
| S3 历史容器 CPU 对照 | 绑定原运行时身份，无 GPU 挂载 | NOT_RUN |
| S4 局部适配提案 | 有判别证据、默认关闭、不改原树 | NOT_IMPLEMENTED |
| S5 GPU 受控复测 | 同输入 A/B/A、Xid/退出码/图像与传感器 | NOT_RUN |
| S6 产品验收 | 世界/tick/RGB/LiDAR/长跑/正常退出 | NOT_ACCEPTED |

下一步先做 S3 的协议和只读环境核对。不要为凑“有补丁”就改写 TLS、
返回假 pipeline、全局 preload 或绕过错误检查。

需要交给 Craft 或其它编码工具时，使用
[受限任务说明](carla-craft-review-brief.md)，不能把“重写 CARLA”
作为无限范围的自动任务。
