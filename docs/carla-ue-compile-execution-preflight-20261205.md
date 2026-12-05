# E5 CPU 编译执行前记录

记录日期：2026-12-05。本机观察时间为 `2026-12-05T16:41:07+08:00`
（UTC `08:41:07`，America/New_York `03:41:07`）。
这是执行前检查及固定输入计划，不是完整副本、编译或运行成功记录。

## 已关闭的代码门槛

E1 元数据 P2、E2 目录漂移 P2 已经独立复审关闭。
E3 复审 `3ce1140` 以 `287812f` 合入：
[两项 E3 修正复审](carla-ue-compile-evidence-independent-rereview-20261204.md)
分别关闭宏扫描与退出记录保留 P2，未发现新的具体阻塞。
独立执行 12 项定向方法通过、无 skip，3.039 秒；
另重建原三个触发复现，要求修正后的拒绝/保留行为，3 项通过、无 skip，0.106 秒。
共 38 次合成 Python 协议子进程，没有运行 clang 或 UE。

复审更正历史尺寸：`{"kind":"compile","exit":7}` 加 LF 实际为 28 B，
在 256 B 总量、128 B 元数据预留的示例中，大产物余量为 100 B；
早期报告的 26/102 B 是文字测量错误，不影响问题复现与修正结论。
新增 PID 防护与主目录 `185fd00` 相同，只补充可信进程启动后的数值保护，
不宣称能够证明任意正 PID 的所有权。

修正后的主目录五组组合已通过 316 项、无 skip，53.539 秒。
因此本次 E4 的源码/fixture/组合与独立审查门槛关闭；
真实镜像 archive、PCH、命名空间/STL 和全目标资源适配仍由 E5 实际结果判断。

## 固定执行字节

以下 SHA256 在启动输入计划前从主目录复核：

| 文件 | SHA256 |
| --- | --- |
| `scripts/carla/prepare_isolated_baseline.py` | `9752fb3cd365bc3c464ce06a5faf934c1cb8cb778e4a846db4a86c539dfc3548` |
| `scripts/carla/run_isolated_baseline.py` | `bd58fd0371a19d04bc7c2dc2d86d3c55bd3d0e6e3a04258b59f51d635b73a0d3` |
| `scripts/carla/isolated_build_task.py` | `7826724c5d7ffab4c1d5aa9b037048a0b62fef67807062681dd515f6f99ea334` |
| `scripts/carla/ue_compile_profile.py` | `7f7ccf17588d85b03663ad6a6f91879550bd1e7bfcfa9dfa2e02a9ccb545d185` |
| `scripts/carla/ue_compile_evidence.py` | `6e400466b641fdaf6978ba05578fd76b492bce9165db83beaef1ae66f3cc6aa6` |
| `config/carla/ue-compile-only-20261205.json` | `5663a1a99c2dfde4add82b480fae6cec7e39fd38d2b2f97d7be0c6633427d4ba` |

ORIGINAL UE HEAD 为 `5502950e1644fc3863fbd7274150d36c7ff3523c`，
Carla HEAD 为 `f6cbc59bc678e441ee5e48c549ac210d2707d969`。
原始 dirty VulkanPipeline.cpp SHA256 仍为
`63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`，
对应冻结的 139283 B 输入。完整准备还会检查选定文件和全部封存身份。

## 资源与真实输入计划

只读 `df -B1`/`free -b` 观察：
磁盘 available 1013796052992 B；RAM available 104581132288 B；
swap free 17179865088 B。没有执行 du 或整盘清理。
这些只是当时余量，不能替代准备器及 runner 的后续持续检查。

实际运行：

```sh
env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT \
  -u LD_AUDIT -u LD_PRELOAD -u CARLA_COMPUTE_WORKER_INCLUDE \
  PYTHONDONTWRITEBYTECODE=1 \
  python3 -B scripts/carla/prepare_isolated_baseline.py \
  --profile ue-gbh-compile-only-20261205
```

真实结果为 schema 2、`PLAN_ONLY`、`errors=[]`：
selected entries 539931，logical bytes 225044162045，
allocation bytes 226425032704。选集中已排除固定两个 LinuxArm64 C++ 缓存子树；
固定 header/treatment/metadata 成本另外按准备器计算，空间检查通过。
UE tracked patch 为 2218 B /
`606731afc4300360c80f94a038bda40cb5f1a3c4400a001444b5ea15acd4ed36`，
Carla tracked patch 为空。

计划输出的候选名为
`baseline-20261205T084133Z-2fd511610b3b43cdb664e8cb5ef7067a`，
该命令没有创建这个副本。空 manifest descriptor 是计划占位，不是真实封存；
verification 全 false，不能将该候选路径交给 builder。
执行准备器时必须获得它新生成的实际目录。

## 执行顺序与保留

复用现有 `carla-ue-compile-plan` 工作区的 Agent 执行，不增加子工作区。
只调用主目录以上固定字节的三个入口，先新准备器 `--execute`，
准备成功后对它实际返回的新目录运行固定 runner 的计划和 `--execute`。
实际命令、退出、报告路径、资源停止或首个诊断由执行报告记录。
若某步失败，保留失败证据，不能覆盖、重封、重复构建或放宽限额。

沿用 2 CPU/jobs、32 GiB 内存及 memory-swap、pids 512、core 0、
构建总时限 4h、256 GiB 磁盘预留和 64 GiB 增长监测阈值等固定约束；
准备 scan/copy/validation 采用已审查的各自时限。
不安装、不下载，不修改 ORIGINAL、旧 build003 或系统配置。
不执行生成的 CarlaUnreal、shader/device probe、Vulkan/GPU 或 CARLA runtime。
CPU 编译的通过状态最多为 `COMPILE_ONLY_PASS_PARTIAL`，
最终线程链接、完整动作来源与运行能力仍分别 UNKNOWN/UNPROVEN/未验收。

执行任务已派发为 `ctx_999b3dc6b05b` / `task_b80c7c844551`，
复用 `/home/my/orca/workspaces/my-ad/carla-ue-compile-plan`，
回执 `ready`。这仅确认任务交付；实际 prepared 目录、复制结果、容器/UBT 启动
和编译结果须等执行报告，不以回执替代。
