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

## 实际准备阶段通过

E5 阶段消息 `msg_e7e74cfb28ef` 报告：
自 `2026-12-05T16:48:12+08:00` 至 `18:09:47+08:00`，
耗时 4895 秒，原始退出 0。实际新目录为：

```text
/home/my/workspace/autodrive/my-ad/artifacts/carla-isolated-baseline/baseline-20261205T084812Z-d4702f2c765e4af3bfa6652e1752a46e
```

状态为 schema 2 / 固定 compile-only profile /
`ISOLATED_BASELINE_PREPARED` / `errors=[]`。
`originals_unchanged`、`independent_inodes`、`full_snapshot_hashes` 为 true，
`atomic_source_snapshot` 仍 false，全部 runtime scope 为 false。
选集计数与此前计划相同，不是使用计划里的候选空目录。

| 真实封存文件 | Bytes / entries | SHA256 |
| --- | --- | --- |
| `preparation.json` | 9171 B | `3f3cc6704f672a1e74e3a68ea0ae03655deefed8b6dfaa60ea92b079e2db739e` |
| `snapshot-manifest.jsonl` | 142470455 B / 457685 entries | `e278a2cb40026c8c93d09e8c2c5f92ff98c20c28228374760d84907e56e4360c` |
| `compile-input-manifest.jsonl` | 114641262 B / 457691 entries | `691308160f4aa758be28abce411a96bda34a081e3b1cc70d4ca687d8e5656317` |
| `compile-overlay.json` | 7827 B | `1b499adcc8077b907af093e28e6e43a2fdb3b86c1d9b63d1f44d1708bd5d5d06` |

协调者独立读取小型 receipt/overlay、复核其 SHA256 与全部四个文件大小，
字段与阶段报告相符；没有重复扫描/哈希两份大清单或执行 pristine validator。
完整来源/副本校验由准备器已经执行，runner 使用前仍自行验证。
原始 CLI 输出保留在
`artifacts/carla-isolated-baseline/e5-execution-20261205T0849Z-A01jFQDX`，
本阶段 stderr 为 0 B，六个主目录执行文件 hash 仍匹配。

执行 Agent 在 `18:10:22+08:00` 观察 disk available 785200427008 B、
RAM available 104258527232 B，随后继续该精确目录的固定 runner plan/execute。
这次只提升 T1；真实 image 提取、UBT、TU/PCH 取证与编译结果还未交付。

## 真实 UHT/clang 已开始，首个诊断

阶段消息 `msg_54221085b072` 确认同一次 managed runner 已启动固定容器，
真实 attempt 为：

```text
baseline-20261205T084812Z-d4702f2c765e4af3bfa6652e1752a46e/output/carla-isolated-20261205T101150Z-a1a2affb1054434ca99511c03a96e1a6
```

执行 Agent 对 `ubt.stdout` 有界读取的前缀显示：
UHT reflection 写出 6164 次、耗时 2.3772122 秒；
使用 clang 18.1.8、AArch64、bundled libc++，共 516 个动作、并行 2，
选定六个 TU 已排除 unity。其后仍观察到 PCH/ISPC 动作，
这些阶段观察不代表整个编译或 TU/PCH 证明已通过。

首个实际诊断：

```text
/workspace/unreal-engine/Engine/Source/Runtime/RHI/Private/PipelineStateCache.cpp(1):
error: Expected PipelineStateCache.h to be first header included.
```

协调者只读取实际副本该文件开头 1200 B，独立确认：

```cpp
#if CARLA_RHI_PARENT_ADMISSION
#include "DynamicRHI.h"
#endif
#include "PipelineStateCache.h"
```

来源是 `check_parent_admission_patch.py` 的 `propose()` 先插入了 guarded include。
引擎 `UEBuildModuleCPP.cs:1979` 使用 MetadataCache 的 first-include 结果核对同名头，
`UEBuildTarget.cs:2784` 通过 `Logger.LogWarning` 输出上述带 `error:` 的文本。
因此它是需要修正的真实源码诊断，但不能据此断言最终 UBT 已失败；
最终 container/UBT/task 原始退出、取证和资源结果仍等待实际报告。

消息 `msg_5e5b033ebffe` 将窄修正交由当前 T8 作者：
保持 `PipelineStateCache.h` 为首个 textual include，将 guarded 依赖移到其后，
补实际应用源码的顺序回归，并检查固定选定 C++ 范围内的同类新增问题。
该修正不会应用到当前使用中的 snapshot 或 ORIGINAL；
最终新 cohort 另行冻结和实际验证，T5 尚未关闭。

修正随后由作者 `09cc2d3` 单独交付，主线以 `f5993ac` 合入。
协调者独立复核无具体发现：实际 old/new patch 完整输出只有预期 include 重排，
其他两个 G 文件逐字节不变；G/H 组合 16 方法通过、无 skip，14.414 秒，
另一个独立输出对比探针 1 方法通过、0.027 秒。
六份 E5 执行文件 SHA256 复核不变，当前副本未修改。
[复核报告](carla-parent-first-include-independent-review-20261205.md)
记录精确输入与范围；本次源码修正没有重跑 UE 或替代最终同版本验收。

## 同次真实编译失败：阶段记录

E5 阶段消息 `msg_2225e9d5a605` 返回真实 clang 失败：

```text
VulkanRHI/Private/VulkanDebug.cpp:251:4:
error: unknown type name 'FTCHARToANSI'; did you mean 'FTCHARToUTF8'?
```

协调者读取同一 attempt 的 357882 B task-result 与 12143 B postbuild JSON，
独立确认 task `BUILD_FAILED` / `failure_stage=ubt` /
`ubt_exit=6` / `task_exit=6`；固定 owned container 为 exited、
ExitCode 6、Pid 0、Running/OOMKilled/Restarting/Paused 均 false、
RestartCount 0。StartedAt 为 `2026-12-05T11:02:53.643153662Z`，
FinishedAt 为 `2026-12-05T11:33:19.828225427Z`。
这不是资源 OOM，也不能将前面的 include warning 当作真正 clang 阻塞。

实际日志动作标签为 compile 483、link 0、other 33；
六选定 TU 标签出现不等于六 TU/PCH 证明通过。
本次没有 E3 success proof 或 COMPILE_ONLY_PASS，
source-to-binary UNKNOWN、full-action binding false、
thread-start linkage UNPROVEN、bridge NOT_IMPLEMENTED，所有 scope false。
image builtin manifest 已保留：41110 B /
`50fc3df80effcc2f34841f8e2b73468129d4a71d72242a14b723ddb75557846b`；
单份 manifest 不替代 T2 的完整宿主复核。

实际 task/container 已退出，但 managed wrapper 仍在完成 ORIGINAL/seal 保全、
宿主验证和 owned-container 清理，最终报告与清理结果尚待交付。
因此此时仍不改动 E5 的六份执行文件、不覆盖旧副本或重建同一 attempt。

协调者核对固定 Core `Containers/StringConv.h`：当前支持
`auto Conversion = StringCast<ANSICHAR>(*String)`，没有 `FTCHARToANSI` 别名。
B 的 setup proposal 与 artifact 使用了后者；已有 B fixture 没有编译这段 setup，
因此此前 CPU 通过没有覆盖该 API 错误。
后续窄修正候选是保留具名转换对象和 Get/Length 寿命的 `StringCast<ANSICHAR>`，
保持 ANSI 语义，不因编译器建议就改为 UTF8。
须补实际选定 setup/API 回归、独审、最终新 cohort 冻结和新独立输入实际验证，
不能在当前已失败副本热修后追认为原构建通过。

## 最终收尾与修正交付

最终报告作者 `c11d4af` 以 `a837596` 合入
[真实执行记录](carla-ue-compile-execution-20261205.md)：
runner 5663 秒、CLI exit 1；内部 UBT/task/container 仍为 6。
ORIGINAL/source seals、filesystem ancestry、report persisted 和 cleaned 均 true，
同一 owned container 的 attempted/stopped/removed 均 true，宿主 errors 为空。

协调者独立读取最终小记录并重算：
runner-result 469636 B /
`57cb061b07512d8a19bc3058f84c0c4c9121993f5f231ae57d469ee0d897c800`；
task-result 357882 B /
`05465258cf43c24625d524840852a859b5ae900c62a07de6b5d8d243b5439e4c`，
均匹配执行报告。未重读大 inventory、PCH/object 或重新验证 used snapshot pristine。
host/task builtin 的 254 文件 map 相等，固定 root/image 与 41110 B manifest
identity 一致，提取 exit 0；结合最终封存检查无错误，T2 本次门槛通过。
host monitor finished/closed=true、active=false、errors=[]；
采样结果不升级为硬磁盘配额或采样间峰值证明。

两个源码修正分别为首 include `f5993ac` 和 callback `1b0f429`，
后者独审 `1c46440`、27 方法直接组合通过、无 skip，7.032 秒。
它们保留本次失败，不回写旧证据；T5 的新 cohort 实际编译/链接仍开放。
