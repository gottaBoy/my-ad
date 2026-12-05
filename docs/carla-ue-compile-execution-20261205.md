# E5 新输入与 CPU 编译执行记录

日期：2026-12-05，本机 DGX Spark。主目录为 `/home/my/workspace/autodrive/my-ad`，
执行前 HEAD 为 `077f3d351a217736570671ef763be393dbe00f59`。
本报告在独立 `carla-ue-compile-plan` 分支编写，不修改主目录源码。
**实际新准备通过；实际 NoLink 编译失败。** UBT/task/container exit 6，
原因是 VulkanDebug.cpp 使用本次 UE 配置不存在的 `FTCHARToANSI` 类型；
launcher 已完成保全/清理，CLI exit 1。没有编译成功或 runtime 通过结论。

## 执行前身份

执行使用主目录的已评审实现，不使用本分支较旧的脚本。下列 SHA256 在实际准备前核对一致：

| 主目录相对路径 | SHA256 |
| --- | --- |
| `scripts/carla/prepare_isolated_baseline.py` | `9752fb3cd365bc3c464ce06a5faf934c1cb8cb778e4a846db4a86c539dfc3548` |
| `scripts/carla/run_isolated_baseline.py` | `bd58fd0371a19d04bc7c2dc2d86d3c55bd3d0e6e3a04258b59f51d635b73a0d3` |
| `scripts/carla/isolated_build_task.py` | `7826724c5d7ffab4c1d5aa9b037048a0b62fef67807062681dd515f6f99ea334` |
| `scripts/carla/ue_compile_profile.py` | `7f7ccf17588d85b03663ad6a6f91879550bd1e7bfcfa9dfa2e02a9ccb545d185` |
| `scripts/carla/ue_compile_evidence.py` | `6e400466b641fdaf6978ba05578fd76b492bce9165db83beaef1ae66f3cc6aa6` |
| `config/carla/ue-compile-only-20261205.json` | `5663a1a99c2dfde4add82b480fae6cec7e39fd38d2b2f97d7be0c6633427d4ba` |

ORIGINAL UE HEAD 为 `5502950e1644fc3863fbd7274150d36c7ff3523c`，
Carla HEAD 为 `f6cbc59bc678e441ee5e48c549ac210d2707d969`。
原始 dirty `Engine/Source/Runtime/VulkanRHI/Private/VulkanPipeline.cpp`
为 139283 B / `63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`。

资源观察 `2026-12-05T16:47:32+08:00`（UTC 08:47:32）：
磁盘 available 1013588201472 B，RAM available 104546983936 B，
swap available 17179865088 B。只读 `df -B1`、`free -b`，没有 du 或 artifact 树扫描。

## 实际命令与证据目录

私有审计目录：
`/home/my/workspace/autodrive/my-ad/artifacts/carla-isolated-baseline/e5-execution-20261205T0849Z-A01jFQDX`。
其中只保留工具生成的 stdout/stderr、开始/结束时间与原始退出码，不提交大日志或 artifact。
各命令 cwd 均为主目录；共同环境清理前缀为：

```sh
/usr/bin/env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT \
  -u LD_AUDIT -u LD_PRELOAD -u CARLA_COMPUTE_WORKER_INCLUDE \
  -u UE_SDKS_ROOT PYTHONDONTWRITEBYTECODE=1
```

实际准备命令接此前缀：

```sh
python3 -B /home/my/workspace/autodrive/my-ad/scripts/carla/prepare_isolated_baseline.py \
  --profile ue-gbh-compile-only-20261205 --execute
```

stdout 为 `preparation.stdout.json`，stderr 为 `preparation.stderr`，
原始退出码保存为 `preparation-exit.stdout`，时间为
`preparation-{start,finish}.stdout`。

## 实际准备通过

准备于 `2026-12-05T16:48:12+08:00` 开始，`18:09:47+08:00` 结束，
耗时 4895 秒（81 分 35 秒），原始 CLI exit **0**、stderr **0 B**。
实际 stdout 为 11248 B /
`3403bf826c8ce526eef553996c45d08a55774b6c34561cca6ff5814dec1be48e`。
JSON 为 schema 2、固定 profile、`ISOLATED_BASELINE_PREPARED`、`errors=[]`；
stdout JSON 与新目录内 preparation.json 的解析内容一致。

实际新目录为：
`/home/my/workspace/autodrive/my-ad/artifacts/carla-isolated-baseline/baseline-20261205T084812Z-d4702f2c765e4af3bfa6652e1752a46e`。
它来自这次真实 stdout；不是之前 PLAN_ONLY 生成的未创建候选名，也不是 build003。
本次 selected 为 539931 项，logical 225044162045 B、allocation 226425032704 B。
两个 LinuxArm64 C++ 对象/PCH/action cache 子树已按固定规则排除。

| 新目录内文件 | B / entries | SHA256 |
| --- | --- | --- |
| `preparation.json` | 9171 | `3f3cc6704f672a1e74e3a68ea0ae03655deefed8b6dfaa60ea92b079e2db739e` |
| `snapshot-manifest.jsonl` | 142470455 / 457685 | `e278a2cb40026c8c93d09e8c2c5f92ff98c20c28228374760d84907e56e4360c` |
| `compile-input-manifest.jsonl` | 114641262 / 457691 | `691308160f4aa758be28abce411a96bda34a081e3b1cc70d4ca687d8e5656317` |
| `compile-overlay.json` | 7827 | `1b499adcc8077b907af093e28e6e43a2fdb3b86c1d9b63d1f44d1708bd5d5d06` |

这些文件的作用不同：base manifest 保留原始复制来源，effective manifest 描述
允许编译的处理后输入，overlay 连接两者及固定 Git 头来源；不能用处理后 hash 冒充
原始字节。表内大 manifest 的身份来自准备回执，本报告没有额外重读或重新 hash 它们。
准备器验证 `originals_unchanged=true`、`independent_inodes=true`、
`full_snapshot_hashes=true`，但 `atomic_source_snapshot=false`；
全部 scope/runtime/profile 标志 false。
UE 原 tracked patch 仍为 2218 B /
`606731afc4300360c80f94a038bda40cb5f1a3c4400a001444b5ea15acd4ed36`，
Carla tracked patch 为空；原 HEAD 与执行前一致。

`2026-12-05T18:10:22+08:00` 的磁盘 available 为 785200427008 B，
RAM available 104258527232 B，swap available 17179774976 B。
六份执行文件 SHA256 此时再次匹配上表。
协调器已收到真实 prepared 目录、封存摘要及资源/耗时的阶段切换通知。

## Runner 计划与实际尝试

在相同清理环境和主目录 cwd 下，先运行以下命令一次，随后只追加 `--execute`
运行一次，均使用上面真实返回的完整新目录：

```sh
python3 -B /home/my/workspace/autodrive/my-ad/scripts/carla/run_isolated_baseline.py \
  --profile ue-gbh-compile-only-20261205 \
  --preparation-dir /home/my/workspace/autodrive/my-ad/artifacts/carla-isolated-baseline/baseline-20261205T084812Z-d4702f2c765e4af3bfa6652e1752a46e
```

计划于 `2026-12-05T18:11:20+08:00` 执行，CLI exit **0**，`status=PLAN_ONLY`；保存 `runner-plan.stdout.json`、
`runner-plan.stderr`、`runner-plan-exit.stdout` 与开始/结束时间。
计划确认是 `CarlaUnreal LinuxArm64 Development -architecture=arm64`、
原固定 UBT argv 尾追加 `-NoLink`，不是生成目标的执行命令。
计划本身不创建容器或证明 UE 编译通过。
实际 task 保留的 UBT argv 为：

```text
/usr/share/dotnet/dotnet /workspace/unreal-engine/Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.dll CarlaUnreal LinuxArm64 Development -architecture=arm64 -project=/workspace/carla/Unreal/CarlaUnreal/CarlaUnreal.uproject -game -NoDumpSyms -MaxParallelActions=2 -NoUBA -NoUBALocal -NoXGE -NoFASTBuild -NoSNDBS -Verbose -Log=/output/ubt.log -NoLink
```

UBT cwd 为 `/workspace/unreal-engine/Engine/Source`；task 清理环境内
`UE_SDKS_ROOT` 确认完全缺席。

实际 `--execute` 于 `2026-12-05T18:11:50+08:00` 启动；stdout/stderr、raw exit、时间分别保存在
`runner-execute.stdout.json`、`runner-execute.stderr`、
`runner-execute-exit.stdout`、`runner-execute-{start,finish}.stdout`。

实际 attempt 为新目录内
`output/carla-isolated-20261205T101150Z-a1a2affb1054434ca99511c03a96e1a6/`。
wrapper 在镜像头提取前后分别完整验证新输入；第二次验证发生在真正启动容器之前。
因此 launcher 先运行约 51 分钟，并不代表这段时间都在编译。
只读 `container-prestart.json`（11747 B）确认 created、未启动及固定隔离配置；
随后由 wrapper 自己执行 `container start --attach`。

实际容器 ID 为
`67aed06dd7b44c1a1b54663edbf335859cbd7147f1e9cfe77b9b32fcf4327fd2`，
开始于 `2026-12-05T11:02:53.643153662Z`，
结束于 `11:33:19.828225427Z`，约 1826.185 秒。
`container-postbuild.json`（12143 B）确认 **exit 6**、
OOMKilled=false、RestartCount=0、Running=false、Pid=0。

## 真实编译失败

`output/task-result.json`（357882 B）记录 **BUILD_FAILED**、
`failure_stage=ubt`，UBT 原始 exit **6**、task exit **6**，
错误为 `PROCESS_EXIT/raw_returncode=6`。这不是准备失败，也不是编译通过。
实际 UHT 写入 6164 项反射输出，日志耗时 2.3772122 秒；
工具为 aarch64 clang 18.1.8、bundled libc++，最多两个并行动作。
UBT 记录共 516 个动作标签：compile 483、link 0、other 33。

最先出现的诊断文本为：

```text
PipelineStateCache.cpp(1): error: Expected PipelineStateCache.h to be first header included.
```

它的外观包含 error，但 UBT 继续执行动作；协调器定位到 UEBuildTarget.cs:2784
使用 Logger.LogWarning 输出，以及 G 提案中 guarded DynamicRHI.h 位于首个自有头之前。
这条文本单独不能当作实际失败退出依据。
真正的 clang 编译错误是：

```text
/workspace/unreal-engine/Engine/Source/Runtime/VulkanRHI/Private/VulkanDebug.cpp:251:4:
error: unknown type name 'FTCHARToANSI'; did you mean 'FTCHARToUTF8'?
```

日志的 `[398] DynamicRHI.cpp`、`[402] PipelineStateCache.cpp`、
`[511] VulkanDebug.cpp`、`[512] VulkanDevice.cpp`、
`[514] VulkanPipeline.cpp`、`[515] VulkanRHI.cpp` 表明确有选定真实 TU 编译动作。
动作标签不是完整 input/action 绑定；失败后没有 E3 selected 编译成功证据，
不能把其余 TU/PCH、有效宏/include 或整个 target 升级为通过。

镜像 builtin 提取 raw exit **0**、stderr **0 B**，物理/逻辑条目各 265，
其中 254 份普通头文件；tar stream 14262784 B、metadata 202501 B、
payload 14060283 B，均未超过固定上限。
镜像 builtin 头 manifest 已保留为 `input/image-builtin-manifest.jsonl`，
41110 B / `50fc3df80effcc2f34841f8e2b73468129d4a71d72242a14b723ddb75557846b`；
实际 compiler 仍读取镜像固定根，提取副本只供独立封存验收。
没有运行 Vulkan loader、driver、GPU 或生成的 CarlaUnreal。
当前 task 的 `source_to_binary=UNKNOWN`、`full_action_binding=false`、
`thread_start_linkage=UNPROVEN`、bridge=NOT_IMPLEMENTED，全部 scope 标志 false；
没有 stage 或 final-link 通过结论。

host wrapper 于 `2026-12-05T19:46:13+08:00` 返回，耗时 5663 秒
（94 分 23 秒），原始 CLI exit **1**、stderr **0 B**。
最终 `runner-result.json` 与 CLI stdout 的 JSON 内容、bytes/SHA256 一致，
`status=BUILD_FAILED`、`failure_stage=ubt`；顶层 `errors=[]` 表示没有新增 launcher
错误，不抹掉内层 task 的 `PROCESS_EXIT/6`。

最终 `original_sources_preserved=true`、`filesystem_ancestry_preserved=true`、
`report_persisted=true`。wrapper 保留全部 preparation/base/effective/overlay/source
seal 的身份并复核 ORIGINAL，构建后的 snapshot 不再作为 pristine 输入验证。
`cleanup.attempted/stopped/removed=true`、`cleaned=true`，停止/移除前核对同一
完整容器 ID、owner/run/image 与退出状态。这里的清理仅指自己的容器，
没有删除失败输入、日志或 partial evidence。
执行后六份主目录文件 SHA256、两个 ORIGINAL HEAD 和 Pipeline 的 139283 B/SHA256
再次匹配本文执行前值；这些窄复核不冒充独立重复全量源码审计。

当前 snapshot 已经被真实构建工具合法修改，
不得重新做 pristine 验证、修复、重封或重试。
本次 canonical/treatment cohort 固定 SOURCE_COMMIT
`866f4c431ff3af6ef715850aa0c086093d5fed98`；执行期间其他分支或主线后续 T8
改动没有刷新进来，本结果不验证那些新字节。

## 保留与限制

下表都是本轮已停止工具产生的小文件，本报告有界读取并核对 SHA256。
attempt 相对路径基于上面的唯一 attempt；CLI 文件位于私有审计目录。
没有手工重读/hash 大 inventory、PCH、对象或 binary，也没有额外 du/树扫描。

| 文件 | B | SHA256 |
| --- | ---: | --- |
| 审计 `runner-plan.stdout.json` | 2546 | `b9b3727678eabab6ffb286ff63738e25785417a5e776345f26351a7509466459` |
| 审计 `runner-execute.stdout.json` / attempt `runner-result.json` | 各 469636 | `57cb061b07512d8a19bc3058f84c0c4c9121993f5f231ae57d469ee0d897c800` |
| attempt `output/task-result.json` | 357882 | `05465258cf43c24625d524840852a859b5ae900c62a07de6b5d8d243b5439e4c` |
| attempt `container-postbuild.json` | 12143 | `cafaaa61b24a081a39cb1bdd600773e91f26e61e9584605cac0c8599b763530c` |
| attempt `output/ubt.stdout` | 33892 | `a100ff11f2b78d31e7322bbd3ef5c08602921df99045fb37076be5c0e6da0610` |
| attempt `output/ubt.log` | 303834 | `025187c468ab6d9706ae406c55d395626432002234604a14302f85bcce53116e` |

构建 host monitor 1825 次采样，最大间隔 1.0047836159992585 秒，
最小 free 779198496768 B，最大观察减少量 5741363200 B；
`errors=[]`、finished/closed=true、active=false，报告余量验收通过。
镜像提取 monitor 2 次采样、最大间隔 0.20097999300014635 秒、
最大减少 14774272 B，同样无错误并已关闭。
这些是采样记录，不能宣称硬磁盘配额或采样间隔内的峰值证明。

结束后的独立资源观察 `2026-12-05T19:47:00+08:00`：
磁盘 available 779189186560 B、RAM available 103750037504 B、
swap available 17179774976 B。全部原始证据留在本机上述新目录，不提交 artifacts。

本轮到此停止，不执行修复或第二次编译。下一项具体源码工作是修正 callback setup
的 ANSI 转换 API，并增加实际 setup 片段的 API 编译回归；协调器已定位
`StringCast<ANSICHAR>` 的 named conversion object 作为保持 Get/Length 生命周期和
ANSI 策略的候选，而不是盲用诊断建议的 UTF-8 替代。该修复及 G 首头顺序整理
属于单独评审版本，不能回填本次失败或沿用本次 used snapshot 重建。
选定六 TU/PCH 的成功证据、最终线程链接、callback/pre-gate/ref/部分初始化等
运行前条件仍未验收，GPU/runtime 继续 PAUSED。

## 固定边界

不重跑已通过的 fixture。只允许既有 wrapper 操作自己的固定容器；
不运行生成的 CarlaUnreal、shader/device probe、UE/CARLA runtime、
Vulkan loader/驱动/GPU。旧 build003 不进行 pristine 验证、修复、重封、
复制或重建，ORIGINAL 和系统配置不变。

准备 scan/copy/validation 时限仍为 120/7200/7200 秒。
本次 build 固定缓存 ARM64 镜像
`sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064`，
linux/arm64、runc、1000:1000、只读 rootfs、cap-drop ALL、NNP、
无网络/设备/GPU，CPU/jobs 2、memory 和 memory-swap 各 32 GiB、
pids 512、core 0、总 wall 4h、进程 fsize 2 TiB。
取证每文件 8 GiB、累计 hash 600 GiB、JSON 4 MiB、inventory 256 MiB、
每路日志 128 MiB；磁盘 reserve 256 GiB / growth 64 GiB 是宿主采样停止阈值，
不是硬配额。选定六 TU 与最多六非递归 PCH producer 共最多 36 派生命令、
derived 总量 16 GiB；镜像头提取 raw/metadata/payload 为 160/16/128 MiB，
PAX 64 KiB、单文件 8 MiB、120 秒，均不放宽。

成功最多为 `COMPILE_ONLY_PASS_PARTIAL`。无论准备是否通过，
`source_to_binary=UNKNOWN`、`full_action_binding=false`、
`thread_start_linkage=UNPROVEN`、`ubt_pch_provenance=UNKNOWN`，
bridge 仍 NOT_IMPLEMENTED；runtime/profile 产品验收标志全部 false。

文档核对：实际 task argv 与本文命令一致，两段原始时间差为 4895/5663 秒，
暂存 `git diff --check` 通过。没有重跑既有 fixture；本轮提交只包含本报告。
