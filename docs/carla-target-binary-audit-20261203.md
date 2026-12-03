# CARLA 真实目标二进制与 stage 身份审计

日期：2026-12-03。位置：本机（local），用户指定的 DGX Spark 工作区。
依照[已提交计划](carla-target-profile-plan-20261203.md)，只读原始根目录
`/home/my/workspace/autodrive/my-ad`，在 worker checkout 中只交付本说明与
[JSON 观察清单](../config/carla/bridge-target-binary-audit-20261203.json)。

结论为 **READ_ONLY / STATIC**：当前诊断 executable 的完整 SHA256 与
2026-11-07 REA 文档的历史声明一致，ELF 为 AArch64；receipt 和旧 manifest
尚未与这些二进制字节建立构建关联。因此 target build/profile 仍为
**UNKNOWN**，`profile_enabled=false`；`engine_integration`、
`gpu_runtime_tested`、`carla_runtime_accepted`、`fault_reproduced` 全部为 false。

## 读取对象与一致性

选定证据共 7 份，均为相对上述主工作区根目录的路径，未从 worker checkout
推测缺失 artifact 的内容。完整路径、字节数、完整 SHA256、读取前后身份及一致性
观察保存在 JSON；表中 ID 与该文件的 `source_observations` 对应。

| ID | 主工作区内路径 | 字节数 |
| --- | --- | ---: |
| binary | `artifacts/carla/cooked-client-diagnostic-20261007T1400/CarlaUnreal/Binaries/LinuxArm64/CarlaUnreal` | 196052224 |
| receipt | 同一 `LinuxArm64/CarlaUnreal.target` | 75607 |
| fault_command | `artifacts/rea-bridge-20261107/fault-run/command.json` | 1874 |
| old_manifest | `artifacts/carla/build-manifests/20261003T084535Z-a79d7577662a/manifest.json` | 38956 |
| manifest_doc | `docs/carla-build-manifest.md` | 5646 |
| plan | `docs/carla-target-profile-plan-20261203.md` | 4773 |
| historical_doc | `docs/carla-vulkan-bridge-rea-20261107.md` | 11781 |

首次收集时间为 2026-12-03 15:31:37.404 至 15:31:37.670 UTC；文本又进行了
有界复读。每份证据读取前后均检查所有绝对父目录为非 symlink 的目录，叶子为
非 symlink 的 regular file；叶子通过 `O_RDONLY|O_NOFOLLOW` 打开，并比较
路径 `lstat` 与已打开 fd 的 `fstat`。父目录 device/inode/mode 前后相同，
叶子 device/inode/mode/uid/gid/nlink/size/mtime/ctime 前后相同，
完整读取字节数等于记录大小。JSON 身份数组的顺序由 `leaf_identity_fields`
明示，纳秒时间使用十进制字符串。

binary 以 1 MiB 缓冲流式计算 SHA256，196052224 字节约为 186.97 MiB，
小于 256 MiB 上限；每份文本均小于 2 MiB，总数低于 24 份。
root-owned 的 binary、receipt、命令和 manifest 可读，因此直接只读；
receipt 的 `nlink=2` 只是观察，没有改 hardlink、权限或属主。
所有选定文件均读取成功，未出现需绕过的缺失或权限问题。
这些检查是读取期间的一致性观察，不是原子快照，也不构成签名 provenance。

## 字节、历史选择与 ELF

**文件 hash 回答“当前完整字节是什么”。** 当前 binary 的 SHA256 为：

```text
c9defcb3ee951ef3e7da09230f030921f8c1cfc99cea0a073633b9c72d99a3e8
```

它与[2026-11-07 REA 文档](carla-vulkan-bridge-rea-20261107.md)第 32 行的
声明相同，结果记为 `HISTORICAL_DECLARED_SHA256_MATCH`。
这使当前字节与历史文档声明的身份相符；本轮并没有重新观察历史运行的内存、
文件映射或执行成功，更不能据此把 profile 升级为已验证。

`fault-run/command.json` 是 JSON argv 数组，仅作为数据检查选择路径：
零起始索引 11 的 `file ...` 字符串及索引 23 的 `--args` executable 均指向
`/artifacts/carla/cooked-client-diagnostic-20261007T1400/CarlaUnreal/Binaries/LinuxArm64/CarlaUnreal`。
其 `/artifacts` 后缀对应本轮选定的本地 `artifacts` 路径，但这不是重新核验历史
容器挂载。没有重放数组，没有执行其中的 debugger、脚本或参数。

**ELF header/notes 回答“这些字节的静态格式与标识是什么”。**
现有 `/usr/bin/readelf -h -n` 读取同一个已检查的只读 fd，借助
`/proc/self/fd/3` 传递给子进程，避免重新按原路径打开另一份文件。
外层 `timeout` 为 10 秒，TERM 后最多 2 秒 KILL，调用方另限 15 秒，
输出缓冲上限 65536 字节；exit 0、无 signal、stderr 为空。

| 字段 | 当前 binary 的观察 |
| --- | --- |
| Class / data | ELF64 / little endian |
| Type / machine | EXEC / AArch64 |
| OS/ABI | UNIX - System V |
| Entry point | `0x4247000` |
| GNU ABI note | Linux，ABI `4.18.20` |
| ELF GNU build-id | `3ef77b2f7641b244`，8 字节 |

GNU ABI note 是文件中的静态声明，不是本机兼容性实测。
GNU build-id 是 ELF note 的标识，不能代替完整文件 SHA256，也不单独证明源码、
宏、运行行为或 stage 完整性。本轮只核对这个 executable 及同目录 receipt，
没有验收地图、pak、依赖库或整个 stage。

## Receipt 的声明及关联缺口

**`.target` 回答“这份构建收据声明了什么”。**
其完整 SHA256 为
`d4112d74b2e42c474323afebb27b124e49f7b3cba12caf4752e03ff6b41e2576`。
实际解析所得字段如下，并非根据目录名猜测：

| 字段 | receipt 声明 |
| --- | --- |
| TargetName | `CarlaUnreal` |
| Platform / Architecture | `LinuxArm64` / `arm64` |
| Configuration / TargetType | `Development` / `Game` |
| IsTestTarget | false |
| Version | 5.5.4，Changelist 0，CompatibleChangelist 37670630，BranchName `UE5` |
| Version flags | IsLicenseeVersion 0，IsPromotedBuild 0 |
| Version.BuildId | `e083e7c8-2d51-444c-ae39-b972655e30ca` |
| Project | `../../CarlaUnreal.uproject` |
| Launch | `$(ProjectDir)/Binaries/LinuxArm64/CarlaUnreal` |

`BuildProducts` 共三项：`$(ProjectDir)/Binaries/LinuxArm64/CarlaUnreal`
为 `Executable`，同前缀的 `.debug` 与 `.sym` 为 `SymbolFile`。
这三项只有 Path/Type，没有产品 hash；引用路径没有进一步打开，
也没有扫描 debug 文件。`AdditionalProperties` 只有 SDK=`Not Applicable`。

这里的 UBT version 记录实际位于 JSON 的 `Version` 字段，
**UBTVersion.BuildId 对应此 receipt 的 `/Version/BuildId`**；
不是另一个名为 `UBTVersion` 的顶层字段。
它与 ELF 的 GNU build-id 是不同体系的记录，本例字符串也不同。
两者既不要求天然相等，也不能把一个解释为另一个的编码、校验值或构建绑定。

receipt 的 mtime 为 2026-10-03 04:35:34.187 UTC，binary 的 mtime 为
2026-10-07 14:04:37.401 UTC。这个先后顺序提示收据可能沿用了较早内容；
mtime 不是实际编译时间，也不能单独证明复制或重建过程。
真正缺口是没有相同 build invocation 的输出摘要、完整 link 记录和 stage
传递链把该收据绑定到当前 binary。**同目录的旧收据不足以证明诊断 binary
确实按其 Game/Development 配置构建**，该关联为 UNKNOWN。

## 旧 Manifest 能证明到哪里

**源码 HEAD 是仓库基线标识；manifest 是当时输入状态的记录。**
本轮只读旧 JSON 和[构建留痕说明](carla-build-manifest.md)，没有运行
capture/verify，也没有将当前项目或 third-party 工作树与旧输入比较为 PASS。

旧 manifest 的 SHA256 为
`066ade3cb8c83756e65feacfa9f97660a6d43fe2992ec91fb40595da8e0800f7`，
schema 3，`created_at=2026-10-03T08:45:35.378929+00:00`。
它声明 `status=PASS`，记录的命令是 `make carla-manifest`；
这是历史 capture 的自有状态，不是本次验证结果，也不是 compile/link 成功记录。

| JSON 字段 | manifest 记录的值 |
| --- | --- |
| `repositories.project.git.head` | `b5016fd98787e0227cae9cb777f26054466a6e1c` |
| `repositories.carla.git.head` | `f6cbc59bc678e441ee5e48c549ac210d2707d969` |
| `repositories.ue.git.head` | `5502950e1644fc3863fbd7274150d36c7ff3523c` |
| `toolchain_image.reference` | `my-ad/carla-toolchain:arm64` |
| `toolchain_image.id` | `sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064` |

UE 的正确读取位置是 `repositories.ue.git.head`，不是 `repositories.ue.head`，
也不是环境变量中的旧 pin。manifest 对三个仓库均记录 `clean`、
tracked diff 为 0 字节、untracked 为 0 项，并列出 215 个 key files。
这些是 10 月 3 日 capture 的声明，允许早于后来的本地修改，不能推成当前源码干净。
本轮未复验 patch/snapshot 内容或 Docker 镜像，也没有启动 Docker。

manifest 还明确记录 source-lock drift：CARLA pin 为
`234caf5f30ab56eacf093e699e5adc1459fe725c`，UE pin 为
`791a451d24179902005b15d1d6af71450ff37637`，均不同于表中的实际 HEAD。
不能把 pin 当成 captured HEAD，更不能把任一 HEAD 当成二进制内已证实的来源。

schema 3 增加工具链镜像身份，且能记录 HEAD、tracked patch、untracked snapshot
及关键文件 hash；这是输入捕获能力。旧记录中未出现此次诊断 stage 名、
当前 binary SHA256、GNU build-id 或 receipt 的 UBT BuildId。
因此它没有完成“这些输入经这一轮编译/链接产生这些最终字节”的关联。
相同 HEAD 也不能替代相关 patch、生成输入、实际编译参数及产物传递证据。

## 仍需取得的精确证据

以下是后续取证要求，不是本轮已取得的事实，也不授权运行新的构建或 GPU 实验：

1. 同一个 build invocation 的不可混淆身份，实际 project/CARLA/UE HEAD、
   tracked patch、相关 untracked/ignored/generated 输入及不可变工具链身份，
   并明确关联输出。
2. 该轮 `CarlaUnreal / Game / LinuxArm64 / arm64 / Development` 的真实 compile
   actions、response 文件及其全部 definitions/shared definitions 的 hash，
   关联到最终使用的对象；不能用 Editor 或仅同名的中间文件替代。
3. 真实 final link action、对象/静态库 hash、post-link/strip 输出及 stage-copy
   传递链，最终同时记录当前 executable SHA256/GNU build-id 与 receipt
   SHA256/UBT Version.BuildId。
4. 在上述关联成立后，核对准确配置中的 callback/layer 与相关宏语义；
   当前审计源码或 compile 报告只有证明属于该 binary 的输入，才能用于 target
   profile 结论。运行时验收另需独立授权及证据。

本轮没有新增验收 validator，没有复制大二进制或源码进 Git；未执行 executable、
debugger、ldd、驱动、GPU、UE、CARLA、Vulkan、编译器或构建系统；
未联网、安装或更改系统、third-party 源码、中间产物及 stage。
可关闭的仅是“当前字节是否匹配历史声明”的疑问，其余构建与接入门保持 UNKNOWN。

交付前以原生 `JSON.parse` 检查 JSON 语法，并对上述 7 份输入再次进行有界读取、
完整 SHA256 和身份核对；全部与清单一致，父目录及叶子的非 symlink 检查仍成立。
这只是交付一致性检查，不是 target profile 或运行时验收。
