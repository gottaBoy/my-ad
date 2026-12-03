# 真实目标 Binary 与编译 Profile：只读核对

日期：2026-12-03，America/Los_Angeles。承接
[callback 分析结果](carla-callback-wait-results-20261203.md)，本轮开始收集
真实接入所需的目标身份与编译配置证据，不再扩充假设图。

## 本轮目标

回答以下问题，缺失证据允许得到明确 UNKNOWN：

| 核对 | 能证明的内容 | 不能默认推出 |
| --- | --- | --- |
| 诊断 executable 的文件 hash、ELF 架构和 build-id | 当前读到的目标字节是什么，是否匹配历史故障记录 | 它由当前工作树和某份 response 文件生成 |
| 同路径下 `.target` 的字段 | receipt 声称的 target/platform/config/version/build products | receipt 必然对应当前 binary 或 ELF build-id |
| 旧 build manifest | 当时记录的源码/patch/toolchain 输入 | 已完整绑定最终二进制和编译宏 |
| response / definitions / shared definitions | 中间文件中实际保存了哪些参数和宏 | 时间戳、目录名、默认宏或相同 HEAD 足以证明 binary profile |
| 当前审计源码 | 当前工作文件字节对应原审计收据 | 当前源码与历史 executable 具有完整构建关联 |

旧 `capture_build_manifest.py` 的含义保持不变，不重新 capture、不跑 Docker、
不恢复旧源码，不把不完整关系补写为 PASS。构建 receipt 的 BuildId 字符串
与 ELF GNU build-id 是不同记录，不能不经证据就认定相等。

## 限定输入

诊断 executable：

```text
artifacts/carla/cooked-client-diagnostic-20261007T1400/CarlaUnreal/Binaries/LinuxArm64/CarlaUnreal
```

既有 REA 文档记录的 SHA256：

```text
c9defcb3ee951ef3e7da09230f030921f8c1cfc99cea0a073633b9c72d99a3e8
```

这个值是待核对的历史声明。真实历史调用路径另有
`artifacts/rea-bridge-20261107/fault-run/command.json`，只把它当数据读取，
绝不重放其中命令。

同目标路径下的 `.target` 为 JSON，已观察其声称 LinuxArm64 / Development /
Game / arm64。本轮独立核对这些字段，不只看文件名。

编译上下文重点限定为：

```text
third_party/carla/Unreal/CarlaUnreal/Intermediate/Build/LinuxArm64/arm64/CarlaUnreal/Development/VulkanRHI/
third_party/carla/Unreal/CarlaUnreal/Intermediate/Build/LinuxArm64/arm64/CarlaUnreal/Development/Engine/
```

读取 `VulkanPipeline.cpp.o.rsp`、`VulkanDebug.cpp.o.rsp`、
`VulkanRHI.Shared.rsp`、`Definitions.VulkanRHI.h`、引用的 shared definitions，
以及相关实际 `.target` / link response / 既有有限日志（找到才读）。
不要用 UnrealEditor 的 definitions 代替 CarlaUnreal Game 的配置。
容器 `/workspace/carla`、`/workspace/unreal-engine` 只可映射到已知本地
`third_party/carla`、`third_party/unreal-engine`，不执行 @response 内容，
不任意跟随文件中的其它路径，不扫描整个 rootfs 或权限受限运行目录。

## 交付与边界

两个审计 agent 分别交付 binary 和 compile 两份中文说明及 JSON 证据清单。
清单至少保留：

- schema version、明确的 READ_ONLY/STATIC 结论；
- 每个实际读取的本地文件的规范相对路径、大小、SHA256 和读取一致性观察；
- observed facts、与历史声明的比较、缺失的关联和 required next evidence；
- `profile_enabled=false`，以及 engine/GPU/CARLA/fault 四个 false。

语义不能只由文件 mtime 推导；一致性检查可使用 device/inode/size/mtime/ctime
及有限读取前后比较。普通文件均不跟随符号链接；root-owned 且可读的输入
可只读，不改属主、权限或 hardlink。binary 最多 256 MiB，流式 hash，
文本每份最多 2 MiB，每位 agent 最多 24 份选定证据，不复制完整文件进 Git。
若超出/缺失/权限不足，记录原因，不使用 sudo、Docker 或放宽限制绕过。

不运行 executable、debugger、ldd、编译器/预处理器、构建系统、UE、CARLA、
Vulkan、驱动或 GPU；不调用旧 manifest 的 capture/verify，不安装下载，
不改任何源码/中间产物/正式 stage。现有 `readelf -h/-n` 等静态工具可读
精确 executable 的 header/notes，需限制输出与时间，不扫描大 debug 文件。
不得将 response 当 shell 命令执行，也不自行实现完整 C++ 预处理器。

完成后由协调者核对两报告、复验输入 hash，独立语义审查，再记录、提交推送。
本轮可能只缩小未知范围，不承诺能关闭 target-build gate。

后续真正需要补的关联包括：相同 build invocation 的输入清单、完整 compile/link
记录与最终 executable 的绑定，以及目标配置中的 callback/layer 行为。
这些不足时维持 UNKNOWN，不用新的报告生成时间冒充原构建 provenance。
