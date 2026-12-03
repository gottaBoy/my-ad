# 新基线：隔离构建与产物关联契约

日期：2026-12-03，America/Los_Angeles。用户已要求按
“可信构建基线、默认关闭接入、CPU 验收、另行授权 GPU 对照”的方案优化。
本轮推进第一阶段的真实可执行入口，不再只增加模型或追溯报告。
GPU/CARLA/UE runtime 仍不执行；本轮允许编译器、UBT、UHT 等构建工具。

## 范围与完成标准

1. 创建全新、由本用户拥有的隔离输入副本；不构建或写入原 `third_party`，
   不覆盖 `artifacts/carla/cooked-*` 或历史 binary/receipt。
2. 使用本机已有精确 ARM64 image ID，不 pull/build/install/download。
3. 固定 CarlaUnreal Game / LinuxArm64 / arm64 / Development，bridge 未接入，
   运行字段固定 false；不借用 Editor 配置。
4. 记录本次实际 command、输入/缓存/输出身份、响应文件和真实退出。
   缓存来源未证明、完整 action 未记录或未重新编译的部分明确列为 unknown。
5. 保留实际尝试的失败和停止阶段；旧 binary 已存在或 UBT exit 0 不能单独算
   新 binary 构建完成。只有确有本次输出及绑定证据时才提升相应状态。

本轮不承诺一次完成全引擎 clean rebuild。预置 object/PCH/library 只可作为
显式标记、hash 固定的 cached inputs，不能冒充本轮源码编译的输出。
若要求完整 source-to-binary 证明，必须另列需要 clean rebuild 的具体范围；
不能因为输出 hash 已记录，就把 target-build gate 自动改成通过。

## 分工与固定接口

| 组件 | 文件 | 责任 |
| --- | --- | --- |
| 隔离副本与预检 | `scripts/carla/prepare_isolated_baseline.py`、对应测试/用法 | 生成新目录、证明 original 与副本边界，拒绝资源/路径扩张 |
| 构建与关联记录 | `scripts/carla/run_isolated_baseline.py`、`scripts/carla/isolated_build_task.py`、对应测试/用法 | 本地 Docker 隔离、固定实际命令、构建日志和 input/output 证据 |
| 协调与审查 | Makefile、待办、结果记录 | 合并、独立审查后实际执行、准确记录限制与提交推送 |

用户入口：

```bash
python3 -B scripts/carla/prepare_isolated_baseline.py
python3 -B scripts/carla/prepare_isolated_baseline.py --execute
python3 -B scripts/carla/run_isolated_baseline.py --preparation-dir /absolute/run
python3 -B scripts/carla/run_isolated_baseline.py --execute --preparation-dir /absolute/run
```

无 `--execute` 只计划，不复制大目录或创建/启动容器。
无任意 image、command、source-root、CPU/memory/job 扩张选项。
测试可通过导入纯函数使用临时 fixture，不为真实 CLI 增加后门。

固定原始根：

```text
project = /home/my/workspace/autodrive/my-ad
carla   = project/third_party/carla
ue      = project/third_party/unreal-engine
image   = sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064
output  = project/artifacts/carla-isolated-baseline/baseline-<UTC>-<unique>/
```

新目录包含：

```text
preparation.json
snapshot/carla/
snapshot/unreal-engine/
output/
```

snapshot 是独立 inode 的普通拷贝或经验证的 CoW copy，不是指向原文件的
hardlink、原目录 symlink 或可写 bind。只允许本地已有输入，不 fetch。
初步扫描整个原目录的 `du` 曾在 45 秒限额内超时，不能假装已知总量。
复制前必须按实际选定集合估算大小，保留至少 256 GiB 磁盘余量；
选定逻辑字节上限 600 GiB、有限扫描时间/文件数，停止时保存失败记录。
可以明确排除未用于编译的 runtime logs/DerivedDataCache 等，不得静默遗漏
依赖并自称完整源码闭包。symlink 必须清单化且确认不能逃逸隔离输入；
不跟随任意文件中的路径读取或写入原 root。

准备回执固定字段至少为：

```text
schema_version: 1
status: ISOLATED_BASELINE_PREPARED | ISOLATED_BASELINE_PREPARE_FAILED | PLAN_ONLY
run_dir: canonical absolute run
source_roots: {carla: fixed original, ue: fixed original}
snapshot_roots: {carla: run/snapshot/carla, ue: run/snapshot/unreal-engine}
image_id: fixed ID
scope: {engine_runtime_tested:false, gpu_runtime_tested:false,
        carla_runtime_accepted:false, fault_reproduced:false, profile_enabled:false}
snapshot_manifest: {path: "snapshot-manifest.jsonl", bytes: integer,
                    sha256: complete manifest hash, entries: integer}
source_identity: {HEAD + tracked patch hash + original bounded identity receipts}
cache_policy: {copied cached input categories, omitted categories, unknowns}
errors: [structured stage/error]
```

manifest 使用有界 JSONL 流，每行含 `root=carla|ue`、规范相对 `path`、
`type=file|symlink`；file 有 bytes/SHA256，symlink 有经过检查的目标。
把大目录清单与小型 preparation.json 分开，清单自身有文件数/大小界限，
不能把整份文件内容或数百万条目一次载入内存。

两个实现 agent 若需细化其它 receipt 字段，先通过协调者同步具体示例，
不能各自默默实现互不兼容的字段。runner 必须调用 preparation 的验证函数，
并在 start 前复核 identity/manifest，不能只信任 `status` 字符串。

## 构建执行边界

Docker 仅连接本机 socket，空临时 client config，精确镜像无网络：

- `runc`、Linux/arm64、非 root `1000:1000`。
- 只读 rootfs，drop ALL capabilities，no-new-privileges。
- 无 GPU/DeviceRequests/NVIDIA runtime、无驱动/设备/宿主 socket 挂载。
- 仅 snapshot 两根可写到 `/workspace/carla`、`/workspace/unreal-engine`；
  独立 output 和私有 HOME/tmp。原始源码不挂为可写。
- CPU quota 2、build jobs 2、memory/swap 均 32 GiB、pids 512。
- 构建 wall timeout 4 小时，日志每路最多 128 MiB，禁 core；构建产物文件
  限额须能容纳大 ELF/debug（例如 8 GiB），与原小型 CPU fixture 的 1 GiB
  AS/4 MiB 文件限制分开说明，不修改那些既有测试限制。

不得直接调用旧 `make carla-ue-build`：它默认原源码 rw、host network，
并混合 CMake/依赖构建。新的容器 task 只运行明确固定的已有 UBT 目标命令，
不运行新造出的 target executable、UE startup、shader/device probe。
构建工具若缺失、要求网络、权限不满足或源码副本路径不兼容，明确失败，
不得安装/提升权限或回写原目录绕过。

launcher 启动前核对实际 inspect，结束后核对 exit/OOM/restart，
按完整 ID、owner/run 标签和 stopped 状态清理自己的容器。
超时杀进程/容器前复核身份；清理失败单独报告，不写 `cleaned=true`。
成功不能仅来自容器内自报 PASS，宿主必须复核输出文件及摘要。

## 构建证据

至少保留 source identity 与隔离选择清单、实际镜像/容器 inspect、固定 argv
与 cwd、tool executable hash、UBT 日志/退出、实际 response/definitions、
选定 PCH/unity/link 输入和产物、最终 executable/receipt 的 bytes/SHA256、
stage 副本摘要，以及复用与本次新生成部分的区分。
不依赖 mtime、目录名、receipt Version.BuildId 等单独推导完整关联。

默认不改变业务源码或新增 Vulkan bridge。若 cached objects 不能被可信地
关联到源码，结果必须保留 `source_to_binary=PARTIAL/UNKNOWN`；
新产物不能用于追认旧 `c9def...` executable 来源。
构建失败同样是需要保留的真实结果，不伪造“新基线已完成”。
