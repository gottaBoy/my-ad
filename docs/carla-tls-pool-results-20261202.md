# CPU TLS 线程池与模块代际对照结果

记录日期按 UTC 为 2026-12-02；实际运行约为 01:46 UTC，即用户所在
America/New_York 的 2026-12-01 20:46。目录名中的 `Z` 表示 UTC。
本轮承接历史 REA 证据，只运行自建 CPU 程序，没有重新运行 REA、
CARLA、UE、Vulkan、NVIDIA 库或 Craft。

## 实际结论

宿主与原历史 ARM64 镜像各完成 9 个独立进程，全部 exit 0：

| 模式 | 固定实验内容 | 宿主 | 历史镜像 |
| --- | --- | --- | --- |
| `pool-reuse` | 两个库加载一次，同一线程池工作 20 轮 | 3/3 | 3/3 |
| `pool-reload` | 保留线程池，每轮加载、完成任务、确认静止、卸载 | 3/3 | 3/3 |
| `thread-recreate` | 每轮加载、创建线程、完成并 join、卸载 | 3/3 | 3/3 |

两端固定 4 线程、20 轮、每任务 1000 次迭代、2 个模块，每进程完成
80 个任务。两份模块均验证了真实 `R_AARCH64_TLSDESC` 重定位。
reuse 每进程加载/关闭/验证卸载各 2 次，另两种模式各 40 次。
对应 trace 每进程分别为 24、100、100 行，完整轮次和事件顺序均通过校验。

**仍未复现原 CARLA/NVIDIA 故障，根因仍未确定。** 当前通过只支持：
这份小型 CPU 程序在这两套用户态环境下，没有因这些模块/线程时序发生
TLS 错误。它不能排除完整驱动、UE 任务图或其它上下文的影响，也不能证明
更换语言、提前加载驱动或实现 bridge 就能修复。

## 用入门概念理解

可以把线程理解为 4 个工作人员，两个动态库是两种工具。每个工作人员
使用同一种工具时，都有自己的小记事本，这就是线程局部存储
（Thread-Local Storage，TLS）。

- reuse：工具一直在，检查每个人的笔记是否正确保留，互不串写。
- reload：人员不换，每轮收走并重新发工具，检查新工具的笔记重新从零开始。
- recreate：工具和人员每轮都更换，完成任务后先让人员退出，再收走工具。

“收走”不能只看 `dlclose` 返回成功：程序还检查模块是否已从
`/proc/self/maps` 消失。收走前必须确认全部任务结束，不能继续使用旧函数
或旧 TLS 指针。这里只模拟了工具和人员的生命周期，没有模拟完整 GPU 工作。

## 运行与输入身份

主工作区代码版本为 `723c68a`，由两个 Orca agent 分别交付原生 fixture
和 runner，再经协调审查、修正和主工作区实测。

宿主结果：

```text
artifacts/carla-tls-offline/tls-offline-20261202T014622Z-u7fkd0ho/result.json
status: POOL_HOST_FIXTURE_PASS
glibc: 2.39
compiler: GCC 13.3.0
```

历史镜像结果：

```text
artifacts/carla-tls-historical-cpu/tls-historical-cpu-20261202T014656Z-32008106bcec417a924037ab13c0c962/launcher-result.json
status: HISTORICAL_CPU_POOL_FIXTURE_PASS
container_exit: 0
container_cleaned: true
historical_container_runtime_tested: true
fault_reproduced: false
carla_runtime_accepted: false
```

使用本地已有的精确镜像和此前验证的完整快照，没有重新拉取或导出：

```text
image:
sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064
preparation:
artifacts/carla-tls-runtime/snapshot-20261201T140723Z-6705e3e5191b4d89a0d465062dbba622
rootfs.tar bytes: 2885837312
rootfs.tar SHA256:
fa4a6d75b8b0fbdcc12d162d5bffcb3f47f5387edfe5b1ad1bfcc84cc006fb70
```

两端相同的输入 SHA256：

| 文件 | SHA256 |
| --- | --- |
| `pool_module.cpp` | `3782acdd15d50476c4c139551f3ef2e8fce250e036b4527372b7b0c0e720dc77` |
| `pool_probe.cpp` | `93eb499a1147688ebf4a196ecb34bb1e670956189f31418586b296f0eb36f7a2` |
| `container_task.py` | `387608c82d6051b4aed483000d8efa58a69e5a54db9d3ca807c0f6f6049def16` |

宿主将前两个记录为 native source hash，第三个单独记录为 controller hash。
历史镜像将三者保存在只读输入快照中；运行前后均检查源码未漂移。
两端使用各自环境的工具链重新编译，因此是相同源码对照，二进制不同。

历史环境生成的文件：

| 文件 | 字节 | SHA256 |
| --- | ---: | --- |
| `libtls_pool_1.so` | 10760 | `53cd48125ec7a1bedc961c136596a0cd0721dba58e6665fca9f23b99c404f13c` |
| `libtls_pool_2.so` | 10760 | `5b945bbacb556c44580727dc465236d584be5039e4dcd8a32de6fe7a79edc568` |
| `tls_pool_probe` | 824232 | `d87f7b4bb7eea11413b0bc63452215de1c6f28acaadec293b346039b5441c560` |

实际映射的历史 loader/libc hash 仍与原记录一致：

```text
ld-linux-aarch64.so.1:
1f4fe51e11324b5bcc01ef1fd3859b5dd344ec16a8674d74ce618ef65016fbaf
libc.so.6:
79fd4ecae5fb5fab4e17ec4f145d2b79026559dce52f01a478b0a04fef3dff06
```

launcher 独立复核 9 个进程的原始 stdout/stderr、退出码、trace、maps、
二进制身份，以及所有映射的镜像依赖在完整 tar 中的字节和 hash。
容器无 OOM、无 restart，最后核验完整 ID、run/owner 标签和停止状态后删除。

## 限额与中途失败

历史容器仍为 `runc`、非 root `1000:1000`、无网络/设备透传、只读 rootfs
和输入目录、独立输出目录、无 capabilities、`no-new-privileges`，
CPU affinity `[0,1]`、2 CPU quota、1 GiB 内存且无额外 swap、64 PID。
实际入口通过 `env -i` 和 `python3 -I -B -S` 启动；未使用镜像默认命令。

宿主每个 pool 子进程的地址空间上限 1 GiB、CPU 时间 180 秒、wall-time
180 秒、最多 2 个 affinity CPU、禁用 core。编译串行，worker 固定为 4。
不设置会累计同 UID 桌面与其它 agent 的宿主 `RLIMIT_NPROC`；
历史容器独立的 `PidsLimit=64` 保持不变。

此前一次宿主编译失败保留在：

```text
artifacts/carla-tls-offline/tls-offline-20261202T013527Z-46n2sry0
stage: compile-probe
exit: 4
cases: 0
stderr: g++ ... File size limit exceeded signal terminated program cc1plus
```

这是 4 MiB 单文件限额截断编译器中间文件，不是 TLS 故障。修复
`723c68a` 仅为固定 GCC 编译命令使用 64 MiB 单文件限额，fixture 运行
仍为 4 MiB。日志读取上限仍为 4 MiB，trace 上限仍为 128 KiB，
继承的更严格 hard limit 优先。原失败记录没有覆盖或改成成功。
本轮没有修改驱动、系统配置或第三方源码。

## 如何重放与阅读产物

在仓库根目录，先运行宿主和历史 plan；历史命令加 `--execute` 才实际启动：

```bash
python3 -B scripts/carla/probe_tls_offline.py --profile module-pool
python3 -B scripts/carla/run_tls_historical_cpu.py \
  --profile module-pool \
  --preparation-dir /home/my/workspace/autodrive/my-ad/artifacts/carla-tls-runtime/snapshot-20261201T140723Z-6705e3e5191b4d89a0d465062dbba622
python3 -B scripts/carla/run_tls_historical_cpu.py \
  --execute --profile module-pool \
  --preparation-dir /home/my/workspace/autodrive/my-ad/artifacts/carla-tls-runtime/snapshot-20261201T140723Z-6705e3e5191b4d89a0d465062dbba622
```

每次生成独立目录。上述本地快照必须存在并通过校验，不能随意换镜像或库。

| 文件 | 谁生成、有什么用 |
| --- | --- |
| 宿主 `result.json` | 宿主 runner 汇总 9 次结果、源码/二进制 hash 和限额 |
| 历史 `launcher-result.json` | 宿主协调入口记录独立校验、实际退出与清理 |
| 历史 `output/result.json` | 镜像内 runner 的结果，必须结合 launcher 校验 |
| `source/` 或历史 `input/` | 固定本次使用的源码；历史目录还含输入 manifest |
| `build/` 或历史 `output/build/` | 对应环境内编译的两个 DSO 和 probe |
| `build-logs/` | 编译/readelf 命令、原始输出及退出码 |
| `processes/` | 每个 repeat/mode 的 stdout、stderr、退出码 |
| `traces/` | 程序按轮写出的加载、任务完成、实际卸载 JSONL |
| `maps/` | 最后一轮卸载前的映射，核对实际运行的文件身份 |
| `container-inspect-*.json` | 启动前、运行后与清理前的有效配置和状态 |

历史运行的 `build-logs/`、`processes/`、`traces/` 和 `maps/` 均位于
`output/` 下。原始输出留在 gitignored `artifacts/`；代码、测试和本说明
进入 Git，不把大快照提交到仓库。

## 验证与未完成项

```text
make test-carla-compat: 200 tests，全部通过，无 skip
其中 pool native 17 项、pool runner 22 项
make test-waymax: 44 tests，全部通过，无 skip
Craft manifest 本地输入 hash 校验: VERIFIED
```

统一测试本身不启动 Docker；上面的历史 9/9 来自单独的真实容器实测。
Craft 的 manifest 校验没有安装或运行 Craft。

原生测试尚未注入线程创建失败或 allocator 失败。完整驱动 TLS 模块、
UE 任务图、allocator/callback 上下文、历史 Vulkan 序列和 device-loss
仍未覆盖。下一项纯 CPU 工作可独立实现 bridge ownership/queue mock，
先验证一次完成、取消竞争、深拷贝和有序停机；真实 bridge 仍为设计，
GPU 复测仍暂停，CARLA 产品验收仍未通过。

相关入口：[原生契约](carla-tls-pool-native.md)、
[runner 契约](carla-tls-pool-runner.md)、
[前一轮加载顺序结果](carla-tls-cpu-results-20261201.md)、
[完整待办](carla-compat-todo.md)。
