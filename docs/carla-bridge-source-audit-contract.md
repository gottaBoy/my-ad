# UE Bridge 接入前提：只读源码审计契约

日期：2026-12-02。前一阶段的
[CPU mock](carla-bridge-cpu-results-20261202.md)已完成，本阶段回答：
真实引擎中的资源寿命、cache 同步和 callback 前提究竟由哪里保证，
哪些仍缺少证据。只读本地 UE C++ 源码，不编译、启动或修改引擎，
不调用 Vulkan/GPU/驱动，不使用 Docker、Craft 或安装下载。

## 当前待办顺序

| 优先级 | 待办 | 本阶段结果 |
| --- | --- | --- |
| 1 | 定位 manager/device/module/layout 的创建、使用和销毁路径 | 代码位置、文件 hash、已有保护、未覆盖竞态、候选 admission/stop/join 边界 |
| 2 | 枚举 pipeline cache 使用方和 callback 前提 | compute/graphics/create/merge/query/destroy 的锁、flags、allocator/validation 重入约束 |
| 3 | 独立校验源码证据 | 固定 JSON 清单，校验当前源码及精确行区间；不把 hash 一致当成并发正确 |
| 4 | 补齐缺失 CPU 负测及 sanitizer 环境 | 仍开放；本阶段不放宽既有 1 GiB AS hard limit |
| 5 | 基于证据形成默认关闭的真实 bridge 提案 | 真实接入尚未实现，先明确 owner/teardown/cache/callback gate |
| 6 | 受控 GPU A/B/A 与原故障判别 | PAUSED；本阶段不启动 |
| 7 | CARLA RPC/tick/RGB/LiDAR/帧对齐/持续运行/正常退出 | NOT_ACCEPTED；不能由 CPU 或静态审计替代 |

## 分工

两位只读审计 agent 分别交付 owner-lifecycle、cache-callbacks 报告。
第三位 agent 实现独立 Python 标准库校验器和负测，不产生审计结论。
协调者核对报告、在主工作区校验当前源码、整理学习记录，完成后提交推送。

本地只读 UE root：

```text
/home/my/workspace/autodrive/my-ad/third_party/unreal-engine
当前观察到的 Git HEAD:
5502950e1644fc3863fbd7274150d36c7ff3523c
```

HEAD 不涵盖本地修改，实际证据以逐文件 hash 和行区间 hash 为准。
worker 工作树可能没有该 checkout，必须只读上述已有目录，不能下载或复制
整个引擎，也不能把缺失源码伪装成通过。

审计至少沿实际调用/销毁路径追踪，而不只重复旧的 wrapper 词法检查。
若无法证明某项既有 guard 排除了竞态，记为 unknown，不写成“已安全接入”。
候选 hook 是未实施提案，不是引擎里已经存在的 bridge API。

## 固定报告格式

两份报告分别为：

```text
config/carla/bridge-owner-audit-20261202.json
config/carla/bridge-cache-audit-20261202.json
```

每份 JSON 严格使用以下字段，不附加任意命令或补丁：

```json
{
  "schema_version": 1,
  "audit_kind": "owner-lifecycle",
  "scope": {
    "read_only": true,
    "engine_integration": false,
    "gpu_runtime_tested": false,
    "carla_runtime_accepted": false,
    "fault_reproduced": false
  },
  "source_files": [
    {
      "path": "Engine/Source/Runtime/VulkanRHI/Private/VulkanPipeline.cpp",
      "bytes": 123,
      "sha256": "64 lowercase hex characters"
    }
  ],
  "findings": [
    {
      "id": "owner-001",
      "summary": "这是示例说明，不是实测结论。",
      "evidence": [
        {
          "path": "Engine/Source/Runtime/VulkanRHI/Private/VulkanPipeline.cpp",
          "line_start": 1,
          "line_end": 2,
          "sha256": "64 lowercase hex characters"
        }
      ]
    }
  ],
  "unknowns": [
    {
      "id": "owner-open-001",
      "summary": "仍需什么保证",
      "required_evidence": "需要追踪或验证的具体路径/约束"
    }
  ],
  "proposals": [
    {
      "id": "owner-proposal-001",
      "summary": "候选接入点及理由，尚未实施",
      "status": "NOT_IMPLEMENTED",
      "evidence": [
        {
          "path": "Engine/Source/Runtime/VulkanRHI/Private/VulkanPipeline.cpp",
          "line_start": 1,
          "line_end": 2,
          "sha256": "64 lowercase hex characters"
        }
      ]
    }
  ],
  "conclusion": "STATIC_REVIEW_ONLY"
}
```

上面的字节数/hash/行号是格式示例，不得原样提交为证据。
另一份 `audit_kind` 必须为 `cache-callbacks`。IDs 在单报告内跨三个条目集合
唯一。`source_files` 1..24、`findings` 1..64、`unknowns` 1..32、
`proposals` 0..12；每个 evidence 集合 1..16，每个行区间最多 120 行。
摘要及 required_evidence 为非空字符串，长度最多 2000 个字符。
不得把 unknowns 清空后宣称所有前提已证明。

source path 是相对 UE root 的规范 POSIX 路径，只允许以下目录中的
`.cpp`、`.h`、`.inl`、`.cs` 普通文件：

```text
Engine/Source/Runtime/VulkanRHI/
Engine/Source/Runtime/RHI/
Engine/Source/Runtime/RenderCore/
```

不接受 absolute、`.`、`..`、反斜线、空分量、symlink 或特殊文件。
单文件最多 2 MiB，单报告最多 1 MiB。证据必须引用本报告 source_files
中的文件，区间为 1-based inclusive。区间 hash 的计算方式固定为：

```python
lines = source_bytes.splitlines(keepends=True)
range_bytes = b"".join(lines[line_start - 1:line_end])
```

不转换编码、行尾或添加换行，不将整段 UE 源码复制进 Git 报告。

## 校验器与验收边界

入口为 `scripts/carla/check_bridge_source_audit.py`：

```bash
python3 -B scripts/carla/check_bridge_source_audit.py
python3 -B scripts/carla/check_bridge_source_audit.py \
  --ue-root /absolute/path/to/unreal-engine
```

默认只读取上述两份报告与仓库默认 UE root；`--ue-root` 仅选择要校验的
本地源码，不提供命令、库、网络或执行选项。不得跟随 root/父路径/叶子
symlink；文件读前后核对 device/inode/size/mtime/ctime，拒绝漂移。
JSON 拒绝重复 key、额外/缺失字段、非有限值及错误类型，
整数不能以 bool/float 代替。报告类别集合必须恰好为上述两类。
单进程在读取前后再次核对报告与所有源码，防止两份报告检查期间输入变化。
不执行 git、编译器、UE 或其它子进程；Git HEAD 在文档中仅作背景，
不是这个校验器验证过的运行身份。

成功 stdout 为结构化 JSON，exit 0：

```json
{
  "status": "SOURCE_AUDIT_VERIFIED",
  "verified_reports": 2,
  "verified_files": 1,
  "verified_ranges": 2,
  "revision_checked": false,
  "engine_integration": false,
  "gpu_runtime_tested": false,
  "carla_runtime_accepted": false,
  "fault_reproduced": false
}
```

文件数按规范相对路径去重，行区间数按报告中出现次数累计。上面计数仅为格式
示例，实际值由报告计算。失败返回 `SOURCE_AUDIT_FAILED`、错误原因和相同
false 边界字段，exit 2；缺失 checkout/报告不能 skip 或自动拉取。
测试使用明确合成的源码与报告做 mutation；真实主工作区另运行一次入口。
读取上限、路径/格式/hash/行范围/漂移/边界提升负测必须覆盖。

校验器证明的是“报告引用的字节与本地文件一致”，不证明摘要推理正确、
引擎不存在其它调用路径、真实并发安全或 CARLA 已修复。语义结论仍由
独立审查与清楚列出的 unknowns 支撑。
