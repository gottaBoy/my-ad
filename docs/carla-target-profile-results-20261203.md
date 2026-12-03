# 目标 Binary 与编译 Profile：核对结果

日期：2026-12-03，America/Los_Angeles。本阶段两个只读审计及独立审查完成，
没有待修正问题。**历史 binary 字节已确认，目标编译配置及来源关联仍为
UNKNOWN，真实 bridge 未接入。**

## 已确认与未确认

| 问题 | 本轮证据与结论 |
| --- | --- |
| 当前选定文件是否匹配历史声明？ | 是。196052224 字节，完整 SHA256 与 2026-11-07 REA 文档一致。 |
| executable 的静态格式？ | ELF64、AArch64、EXEC；GNU build-id 为 `3ef77b2f7641b244`。没有运行它。 |
| `.target` 声称什么配置？ | 两份 receipt 都声明 CarlaUnreal / LinuxArm64 / arm64 / Development / Game。 |
| receipt 是否绑定了当前 binary？ | 未证明。只列产品路径与类型，没有 executable digest；项目与 stage receipt 的 Version.BuildId 不同。 |
| 当前中间文件是什么上下文？ | 明确观察到 Game、Development、LinuxArm64 定义和 aarch64 response 参数，没有借用 Editor 配置。 |
| 这些中间文件是否产生了该 binary？ | 未证明。完整 compile/PCH/unity/object/link/stage-copy 内容关联缺失。 |
| allocator/debug/wrapper 的实际有效配置？ | UNKNOWN。已区分明确文本、源码默认条件、未闭合的 PCH/include 与运行配置。 |

精确 binary 路径：

```text
artifacts/carla/cooked-client-diagnostic-20261007T1400/CarlaUnreal/Binaries/LinuxArm64/CarlaUnreal
SHA256:
c9defcb3ee951ef3e7da09230f030921f8c1cfc99cea0a073633b9c72d99a3e8
```

历史 command JSON 作为数据读取，其 `file` 和 `--args` 选中了这个 stage。
当前 hash 与历史文档相符，不等于重新观察了历史进程映射、运行成功或故障修复。

## 为什么还不能直接认定配置

可以把 binary 看成已经做好的成品，`.target` 是一张写着产品名称和配置的
收据，response/definitions 是保存下来的工序与材料说明。各自内容可以核对，
但还缺少“这份材料经过这次工序产生了这个成品”的完整记录。

| 关键词 | 意思及边界 |
| --- | --- |
| SHA256 / 文件摘要 | 标识完整文件字节；匹配后仍不能反推全部源码和编译参数 |
| ELF GNU build-id | ELF note 中的标识；不代替完整 SHA256 或构建关联 |
| UBT Version.BuildId | `.target` 中 `/Version/BuildId` 的值，与 GNU build-id 属不同记录 |
| Response file / 响应文件 | 保存编译或链接参数；本轮只读，不执行其命令或 `@` 引用 |
| Definitions / 宏定义 | 当前生成头中的文本；PCH 和传递 include 未闭合时不能等同目标有效宏 |
| PCH / 预编译头 | 编译时保存的头文件状态；重新读到同名头不证明其与旧 PCH 一致 |
| Unity build / 合并编译 | 多个源码可合成一个编译单元，不能凭缺少独立 `.o` 就说某源码没编入 |
| Provenance / 来源关联 | 把同次输入、编译链接、输出摘要和 stage 复制过程串起来的证据 |

当前项目 receipt 的 Version.BuildId 是
`22a9736d-e5cc-45e8-9f38-7932143f32e1`，诊断 stage 的是
`e083e7c8-2d51-444c-ae39-b972655e30ca`。两份解析后的唯一结构差异是这个字段，
但相同配置声明不等于它们都描述当前诊断字节；差异本身也不证明具体构建历史。

link 输入表含四个 VulkanRHI unity objects 和一个 Pipeline object，没有
单列 Debug object。有限 UBT 日志记录了编译、link 和 WriteMetadata 名称，
没有最终 binary hash 或完整输入快照。这不能证明 Debug 未编入，也不能
证明保存的独立 Debug response 被那轮链接使用。

`USE_DEBUG_LOGGING=0` 不是 `VULKAN_HAS_DEBUGGING_ENABLED=0`。
allocator 的 null 默认路径也不能排除独立的 validation/debug callback。
旧 source/toolchain manifest 的 PASS 是当时输入捕获的状态，不是本次
binary/compile-profile 验收；相同 HEAD、路径、mtime 或目录名不填补这个缺口。

## 交付、文件用途与复核

两项审计从原主工作区读取，分别在独立 Orca 工作树交付：

| 交付 | 用途 | 主线提交 |
| --- | --- | --- |
| [binary 审计](carla-target-binary-audit-20261203.md)及其 [JSON](../config/carla/bridge-target-binary-audit-20261203.json) | 7 份输入的大小/hash/身份、ELF、receipt、历史路径和 manifest 声明 | `d877ac8` |
| [compile 审计](carla-target-compile-audit-20261203.md)及其 [JSON](../config/carla/bridge-target-compile-audit-20261203.json) | 24 份 response/definitions/源码条件/link/receipt/有限日志的观察与未知 | `e9757dd` |
| [只读计划](carla-target-profile-plan-20261203.md) | 精确目标、读取限额和不运行引擎的范围 | `2052605` |

两报告共 30 个不同输入路径，只共享同一 diagnostic `.target`。
compile 输入合计 969568 字节，最大单文件 192128 字节；binary 196052224
字节，以最多 1 MiB 缓冲流式 hash，未将大文件载入内存或提交进 Git。
二进制只用有限时间和输出的现有 `readelf` 检查 header/notes。

主工作区复核 compile 全部 24 个文件的大小、SHA256、记录的身份及最终路径，
两报告共享的 receipt 路径/大小/hash 一致。独立 reviewer 再次复核 binary
7 份输入和 compile 24 份输入，未发现待修正的事实或语义问题。
这些是读时一致性观察，不是原子快照、签名 provenance 或历史编译证明。

本次交付 JSON SHA256：

```text
binary:
d190c45b20dcb375c1e9836c94d54e2645774456b9cece12c51e6835aa5d8b88
compile:
e701f875580f1236d920fd4fd1bdf2696ce11fd2155ef36816c755fbda1f5d8d
```

本轮检查：

```text
tests.test_carla_build_manifest + tests.test_carla_fork_provenance:
42 tests，通过，无 skip
原 owner/cache 源码收据:
SOURCE_AUDIT_VERIFIED，2 reports / 27 files / 181 ranges
```

42 项是临时仓库/文本 fixture 的定向测试，没有对历史清单实际执行
capture/verify，也没有启动 Docker 或构建系统。本阶段未修改运行代码，
没有把上一阶段的 332 项兼容测试或 44 项 Waymax 测试写成本轮重新执行。
报告、JSON 和结果说明进入 Git，原始 executable、源码、中间文件、stage
和旧报告均保持不变。

## 剩余卡点与下一步

`profile_enabled` 和 engine/GPU/CARLA/fault 四个字段全部为 false。
目前可关闭的问题是“选定文件是否匹配历史字节声明”；以下关联仍开放：

1. 同次历史 compile invocation 的完整输入、PCH/生成头/unity 成员与 object hash。
2. 同次完整 link/post-link/strip 输出，及最终 executable 到诊断 stage 与 receipt 的复制关联。
3. 与这些输入绑定的有效宏状态，以及目标 callback/layer 激活证据。

下一步优先检查是否还有已保存的 action/PCH/unity/link 记录能补充这些关联。
若不存在，明确记录历史取证缺失；未来重新构建只能验证新产物，不能追认
旧 `c9def...` binary 的出处。本轮没有授权或执行重建。

真实 bridge 仍另缺稳定 owner 状态、producer 注册/停止、callback 传递等待
与实际 UE closed/failure 处理证据。构建配置即使有更强证明，也不能单独关闭
这些接入条件，不能解除 GPU 暂停或代表 CARLA 验收。
