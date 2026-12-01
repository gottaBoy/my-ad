# 历史运行时 CPU TLS 对照结果

日期：2026-12-01。范围：同一自建 TLS fixture 在宿主与原 ARM64 镜像内的
加载顺序对照，不加载 NVIDIA，不启动 CARLA、UE 或 Craft。

## 结论

宿主与历史镜像各完成 9 次测试，均通过：

| 顺序 | 含义 | 宿主 | 历史镜像 |
| --- | --- | --- | --- |
| early | dlopen 库，再创建线程 | 3/3 | 3/3 |
| late | 线程均已启动，再 dlopen 库 | 3/3 | 3/3 |
| preload | 只给该小程序提前加载自建库 | 3/3 | 3/3 |

**本次没有复现原 CARLA/NVIDIA 故障。** 不能把“基本加载顺序检查通过”
解释为原加载器、驱动或 UE 没有问题，更不能把自建库的通过当成原驱动
提前加载修复证据。

本次只改变所处用户态运行环境，保留 fixture 源码、4 个线程、
每线程 1000 次读取、3 种加载顺序、各 3 次重复和 CPU affinity `[0,1]`。
编译器和运行库来自各自环境，生成的二进制不同，不是字节完全相同的
二进制对照；历史环境内重新编译，避免宿主新版本依赖混入。

## 输入和运行身份

原镜像：

```text
sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064
linux/arm64，12 个 RootFS layer
```

完整快照准备目录：

```text
artifacts/carla-tls-runtime/snapshot-20261201T140723Z-6705e3e5191b4d89a0d465062dbba622
rootfs.tar bytes: 2885837312
rootfs.tar SHA256:
fa4a6d75b8b0fbdcc12d162d5bffcb3f47f5387edfe5b1ad1bfcc84cc006fb70
```

宿主基线：

```text
artifacts/carla-tls-offline/tls-offline-20261201T154441Z-159x4rte/result.json
status: FIXTURE_PASS
host glibc: 2.39
compiler: GCC 13.3.0
```

历史镜像实际 CPU 对照：

```text
artifacts/carla-tls-historical-cpu/tls-historical-cpu-20261201T154444Z-50c5906874494d63b59ea8f0b059fb57/launcher-result.json
status: HISTORICAL_CPU_FIXTURE_PASS
container_exit: 0
historical_container_runtime_tested: true
carla_runtime_accepted: false
fault_reproduced: false
container_cleaned: true
```

两端 `probe.cpp` SHA256 相同：

```text
7019aa097e1ea4028d12ea4835c5f70787c0b06f8017e04c417d259fdcf59d33
```

历史环境中的运行器 `container_task.py`：

```text
f5f113accbfd229ec9e097c2b7ac3bd81040f746ec46d333a9a77d4985f68f4d
```

历史环境生成的 fixture：

| 文件 | 字节 | SHA256 |
| --- | ---: | --- |
| `tls_probe` | 489128 | `56733f41a7271b3e09443f827b7845193e5df81996b2ccc6d72f1c1ec6732d7f` |
| `libtls_fixture.so` | 10672 | `e1b0bb9fbcb88d8b9933d627187200d09b3fab9f56a3c9752e9363e1e395ad7d` |

## 实际执行命令

在仓库根目录：

```bash
make carla-tls-offline
python3 -B scripts/carla/run_tls_historical_cpu.py \
  --execute \
  --preparation-dir /home/my/workspace/autodrive/my-ad/artifacts/carla-tls-runtime/snapshot-20261201T140723Z-6705e3e5191b4d89a0d465062dbba622
```

执行前还运行过不带 `--execute` 的 plan 检查，结果为 `PLAN_ONLY`。
重放命令会创建新的独立记录，不覆盖以上目录。

## 隔离与清理证据

启动前检查了实际 Docker 配置：

- `runc`、无网络、非 root `1000:1000`；
- 只读 rootfs、只读 `/input` 和独立可写 `/output`；
- dropped capabilities、`no-new-privileges`；
- 无设备透传、DeviceRequests、NVIDIA runtime、宿主驱动和 Docker socket 挂载；
- 2 个 affinity CPU、2 CPU quota、1 GiB 内存及等额 memory-swap、64 PID；
- `/tmp` 为 256 MiB、`nosuid,nodev,noexec`；二进制保留在 `/output/build`；
- `/usr/bin/env -i` 和 `/usr/bin/python3 -I -B -S`，不使用镜像默认命令。

运行器记录：

```text
CapEff = CapPrm = CapBnd = 0000000000000000
NoNewPrivs = 1
gpu_devices = []
cpu_affinity = [0,1]
```

每个进程真实输出、退出码及 `/proc/self/maps` 均保留。
maps 在自建 DSO 卸载前采样，覆盖 probe、fixture DSO 和运行库；
对应文件的 device/inode、大小和 SHA256 与映射记录绑定。
所有映射的镜像依赖另外从完整快照 tar 中逐项重算 hash，包括实际使用的
Python、libstdc++、libgcc、libm、loader 和 libc。没有使用 `ldd`。

实际 loader / libc：

```text
ld-linux-aarch64.so.1:
1f4fe51e11324b5bcc01ef1fd3859b5dd344ec16a8674d74ce618ef65016fbaf
libc.so.6:
79fd4ecae5fb5fab4e17ec4f145d2b79026559dce52f01a478b0a04fef3dff06
```

launcher 独立复核 9 个 mode/repeat、日志、maps、库与二进制 hash，
再次校验准备回执和完整 tar；真实容器为 exit 0、无 OOM、无 restart，
随后按完整 ID、run/owner 标签和停止状态删除本轮唯一运行实例。
本轮没有 reset GPU、改驱动、安装依赖、拉取镜像或使用网络。

## 本轮回归

```text
make test-carla-compat：161 tests，全部通过，无 skip
make test-waymax：44 tests，全部通过，无 skip
validate_craft_task.py ... --root .：VERIFIED
文档本地链接与 git diff --check：通过
```

probe 新增可选 maps 参数后，Craft 受限清单中对应输入 hash 已显式更新；
原有无 maps 参数的调用和 stdout JSON 保持兼容。
测试通过与历史镜像实际 fixture 通过分开记录，均不代表 GPU 产品验收。

## 结果目录怎么读

| 文件/目录 | 来源与用途 |
| --- | --- |
| `launcher-result.json` | 协调入口结果、快照来源、容器退出和清理证据 |
| `input/` | 本次只读 fixture/runner 副本及源码清单 |
| `image-inspect.json` | 精确镜像和 layer 列表，不包含私密 Config.Env |
| `container-inspect-pre/post/final.json` | 启动前、运行后及清理前的有效配置与状态 |
| `container.stdout/stderr` | 容器入口日志 |
| `output/result.json` | 运行器结果；必须结合独立 launcher 校验 |
| `output/initial.maps` | 编译前 Python 入口进程的真实映射 |
| `output/build/` | 历史镜像内编译的可执行文件和自建 DSO |
| `output/build-logs/` | 编译与 readelf 命令、stdout/stderr、退出码 |
| `output/processes/` | 9 次 fixture 的输出、错误和退出码 |
| `output/maps/` | 9 次 fixture 的真实依赖映射 |

原有历史故障档案和失败快照准备回执全部保留。以上运行输出仍在
gitignored `artifacts/`，本文、代码、配置和测试进入 Git。

## 尚未回答什么

本次不包含：

- NVIDIA 编译库及其全部 TLS 模块；
- UE 任务图、内存分配器、callbacks、模块装卸历史；
- 故障前完整 Vulkan 调用序列；
- device-loss 或宿主 Xid 的因果复现；
- bridge 实现、传感器和驾驶仿真验收。

下一项合理的 CPU 工作是扩充模块加载/卸载及线程池上下文的最小复现，
或按既有设计实现不调用 Vulkan 的 ownership/queue mock 测试。
两者都仍是研究工具；当前结果没有证据支持直接应用 UE worker 补丁。
GPU 复测继续暂停。
