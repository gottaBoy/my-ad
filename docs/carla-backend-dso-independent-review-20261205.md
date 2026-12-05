# Backend DSO 标记独立审查

日期：2026-12-05；本机 `carla-isolated-prepare`。
任务 `task_023bd4991cb7` / dispatch `ctx_bc80114248f8`。

## 发现

### P2：非法标识符模式被静默当成 0，重新启用可绕过的独立 TLS

位置：精确交付的 `scripts/carla/carla_compute_worker.h:24-27`、
`:65-69`。现有负测 `tests/test_carla_backend_dso.py:209-227` 只检查整数 2，
没有覆盖未定义标识符。

触发方式：

```text
-DCARLA_COMPUTE_SHARED_BACKEND_MARKER=ON
```

`#if` 中未定义的 ON 按 0 求值，所以 `!=0 && !=1` 为 false，错误检查不触发；
后续 `#if MODE` 也为 false，consumer 定义旧 inline TLS，不导入 v1 provider。
`=TYPO` 也有相同行为。这违反了本次声明的仅允许 0/1、非法 mode 明确拒绝，
并可能把目标编译配置错误变成静默的旧标记分离。
该问题不是对显式正确 `=1` 的失败结论，也没有把显式 mode 0 的已知不支持
DSO 用法本身当成新增缺陷。

独立复现脚本 `/tmp/carla-backend-mode-review.py` 直接读取精确 Git 导出的
production header 和新 fixture，未修改它们。其第一个方法用已有有界 helper
严格链接一个调用 `in_backend()` 的小 consumer DSO，不提供 provider：
ON、TYPO 均 GCC exit 0 / 无诊断；readelf 确认没有 accessor import/固定 provider
依赖，却有 size 1 的旧 `TLS LOCAL ...in_backend...active`。
同样命令的整数 2 对照明确编译失败，并包含 `must be 0 or 1`。

第二个方法给精确 A/B/C fixture 全部设置 ON，使用已交付 strict flags
（hidden、inlines-hidden、no-GNU-unique、Bsymbolic）、noexceptions/noRTTI/NDEBUG，
不编译 provider。固定 host 的 local 和 global 两次都实际返回：

```text
raw exit 3
worker_active=1, guard_active=0, denied=0, same_marker=false
deleted=3, retained=1, status=GUARD_BYPASS
```

每次 B/C 各含真实 worker 和同线程 fallback，共八条 route；六个 Construction
API 均被绕过，worker 与 guard marker 地址不同。commit/call/consume/join
仍各一次、owner 三阶段仍完成，因此这不是 fixture 提前失败或跳过检查。
脚本的两个 unittest 方法通过只表示成功记录了这个错误行为，
**两个 raw exit 3 不能记为 guard 安全通过**。

需要在任何分支选择前拒绝不能按承诺表达有效模式的输入，并增加 ON/TYPO
负例；至少保证未定义标识符不能悄悄选择 inline TLS。可采用精确 token 校验，
或与 C++ 侧检查配合使未定义标识符变成编译错误，具体修正由作者决定。
不能用可选 `-Wundef`、额外的外部约定或缺失 provider 的运行时 fallback 代替。
本精确版本仍有此 P2，建议修正后再接受该模式校验。

## 审查范围与身份

审查精确提交 `564cc7ba7097211e3e0f6fc20cab18f87c6e2d9f`，
父/作者基点 `27b0c410b0382ce7790399dca8ed6b39d73f46d7`。
相对基点只有任务声明的九文件：W、新 provider、六个 fixture/test/checker 和作者报告。
先读 root `baee104d47a21afa6fef5525c52a57aaaaec7020` 的当前 TODO/契约，
没有将作者 ancestry 的其他 main 改动列为本交付。

reviewer 起始 HEAD `89fe0b75f5ff0984c46e5c4593f10fd9fc8fedb6`、工作区干净；
从 Git 对象导出有限所需文件至 `/tmp/carla-backend-dso-review-vdPNaY`，
没有创建 worktree 或读取可变作者实现文件来代替交付。

| 交付文件（scripts/carla/ 或 tests/） | Bytes | SHA256 |
| --- | ---: | --- |
| `carla_compute_worker.h` | 21097 | `1a75c5981c8100d1548678e1bfa3884dba95460a7f1ba1d802ba77eb803a8abc` |
| `carla_compute_backend_marker.cpp` | 464 | `ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e` |
| `carla_backend_dso_api.h` | 1087 | `027b8c0a095faed964cd50b5ce97124f923e00842c6db5f12c927761a4405b4c` |
| `carla_backend_dso_check.py` | 4312 | `206c4aa0cabb3e8b3c685086f590f2a6de1a2e6b48ac02a867de45ad0ceaefd4` |
| `carla_backend_dso_guard.cpp` | 5231 | `c9fb197cded67669d9f10363a88eb85178a756e5b52c1f5f5f569459bcbdce16` |
| `carla_backend_dso_host.cpp` | 4043 | `572e89ba5c6ee81787b48962c4f0f4c76c3556cc73ebbad0f45a1570df961342` |
| `carla_backend_dso_worker.cpp` | 5185 | `08ffe1adccfa0d11ac712c70c525effc16992c5f609f5319d81e86eef84cabb9` |
| `test_carla_backend_dso.py` | 12404 | `7a399996b02f16df532bbe923cf73db39b95041de15ba3269955653886ef64dc` |

G/H/owner、既有 patch/checker/API 的 base-to-final diff 为空。
`/tmp/carla-backend-default-byte-review.py` 实际确认：
去除新增模式声明、将 in_backend 的默认分支还原后，整份 W 与旧版逐字节一致；
原 inline TLS 正文以及 BackendScope 到文件末尾完整字节均不变。
因此未发现 queue、Permit、pthread 启动/join、consume 或退休协议的新回归。

## 正确模式的保护和测试有效性

除上述输入校验缺口，未发现第二个具体问题。
明确 `=1` 的 Linux consumer 直接调用默认可见、extern C、bool-pointer/noexcept
的 v1 accessor；provider 强定义内只有一个 private thread_local bool。
没有另一个 backend TLS、registry、queue、动态 lookup 或缺 provider 时 fallback。
版本是符号名 v1，不是对任意错误二进制的运行时 ABI 自检。

fixture A 实际调用 canonical W Service/owner，不是手工设置 marker。
pthread trampoline 在真实 W::run 之前、同一 worker 上调用 B/C prepare，
使 Construction 在 BackendScope 之前就有效；caller fallback 同样先 prepare。
所以 guard 拒绝没有错误线程混淆。B/C 是两个独立 dlopen handle/module，
检查 adopt/access/snapshot/borrow/publish/fail 六项，拒绝位精确为 63。
另起线程验证 false marker、不同地址、原线程 capability 拒绝以及自己合法采用/
借用/发布/排空/删除。join 后的观察验证 marker 恢复与 guard idle。
固定 int reply 42、一次执行/消费、一次 joined 和 owner 三 cleanup stage 均核对。

直接标准套件实际覆盖统一模式 1：
normal 与 noexceptions/noRTTI 下的 default、no-GNU-unique、hidden、
以及 hidden+inlines-hidden+no-GNU-unique+Bsymbolic 组合，
各 local/global 共 16 次 host、64 条 route，均观察六项拒绝。
还覆盖 legacy 六种 flags 的 local/global 以及 mode1/0 混合两种加载：
其中七次原始 exit 3 / GUARD_BYPASS 保持不支持状态，其余只是该 host 配置观察，
没有改称受支持 UE 用法。

实际 ELF 检查验证共享 A/B/C 的唯一固定 provider DT_NEEDED、字面 `$ORIGIN`
RUNPATH、GLOBAL DEFAULT UND v1；provider 的固定 SONAME、强 GLOBAL DEFAULT
FUNC accessor 和唯一 private TLS marker。consumer 没有旧/新 marker 存储。
native 路由还比较同线程实际地址和另一线程不同地址，不只依赖符号名字。
固定 host runtime 依赖 allowlist 检查通过，host 只 dlopen 自建 sibling A/B/C；
没有加载外部指定路径或使用 ldd。compile `.d` 也确认当前 W/owner/G，
没有 third_party/UE/PCH 源依赖。

缺 provider、同一次链接两个 provider、只有 v2 三项严格真实链接负例均失败；
整数 mode2、取消 Linux 目标宏、provider mode0 三项真实编译负例也失败。
重复定义证据只证明同一次静态链接，不证明任意其他 SONAME、preload、
dlmopen、DEEPBIND 或错误 ABI 的动态 provider 都被拒绝。
报告已明确这些界限，本次不把该未支持闭包作为新的实现缺陷。

## 本次独立执行

所有命令在精确导出运行，设置 `PYTHONDONTWRITEBYTECODE=1`、`python3 -B -S`：

```sh
python3 -B -S -m unittest -v tests.test_carla_backend_dso
python3 -B -S -m unittest -v \
  tests.test_carla_compute_worker_start.ComputeWorkerStartTest.test_real_start_join_once_tls_recursion_cancel_and_accepted_drain \
  tests.test_carla_initgpu_construction.ConstructionTest.test_same_generation_publication_resources_thread_rejection_and_replacement
python3 -B -S /tmp/carla-backend-mode-review.py
python3 -B -S /tmp/carla-backend-default-byte-review.py
git show --format= --check 564cc7ba
git diff --check 27b0c41 564cc7ba
```

结果分别为：

| 命令组 | 本次实际结果 |
| --- | --- |
| 新 DSO 标准套件 | 7 methods PASS / 0 skip / 68.694s / exit 0 |
| 两项相邻默认模式回归 | 2 methods PASS / 0 skip / 14.894s / exit 0 |
| 非法模式独立复现 | 2 methods PASS / 0 skip / 7.916s，确认 raw bypass |
| 字节脚本 | `DEFAULT_TLS_AND_COMPLETE_OTHER_W_BYTES_UNCHANGED` / exit 0 |
| 两个默认 whitespace 命令 | 均 exit 0，无 policy waiver |

标准 DSO 套件实际 56 次成功 GCC 调用、6 次预期 compiler/linker 失败；
30 次矩阵 host 启动、120 条 route，另 4 次错误 CLI exit2。
其中 7 次 host/28 条 route 是明确 guard bypass，不是安全通过。
两项相邻回归 4 次成功 GCC 调用、4 个 native 场景进程。
独立非法模式复现 6 次成功 GCC 调用、1 次预期 mode2 编译失败，
2 次 host/8 条 route 均 bypass。

三组共 11 个不同方法、66 次成功 GCC 调用、7 次预期编译/链接错误，
40 个顶层 native/host 启动（含 4 次 bad CLI），128 条 DSO route。
其中 9 次 host/36 条 route 的原始 bypass 分列记录；
框架通过不改变这些 raw exit 3。readelf 辅助进程、GCC 内部子进程和 pthread
不冒充新的测试方法或 route。没有本次 setup error/skip/SIGABRT。
未把作者 60.542s/25.150s、旧调查或 freeze 重建计为本次执行，
没有重复未改动的 483 项完整兼容套件。

native helper 未改：最多 2 affinity CPU、AS 1 GiB、core 0，
compile 45s wall / 35s CPU / 64 MiB 文件，
run 10s wall / 5s CPU / 4 MiB 文件，保留更紧继承限制。
`-Wl,-rpath,$ORIGIN` 通过 argv 传递而非 shell 展开；
测试环境沿既有固定 PATH/LANG/LC_ALL/TZ，不注入 LD_LIBRARY_PATH 或 preload。

## 集成义务与未验收范围

`check_initgpu_lifecycle_patch.py::CANONICAL_INPUTS` 仍固定旧 W 20420 B /
`81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8`。
这是已知待协调的 integration pin，不是本次另一个发现；
未删除/绕过它，也没有运行会读取引擎原文的 lifecycle checker。

P2 修正审查后，root/Track B 仍需冻结最终 W/CPP bytes、更新精确依赖 pin，
在唯一未来来源
`Engine/Source/Runtime/RHI/Private/CarlaComputeBackendMarker.cpp` 安装 provider，
所有参与的 provider/consumer 统一 mode1，并证明实际 RHI export、module
dependency、编译 action/PCH/ABI/符号解析及唯一 provider 加载闭包。
不能只更新 W hash 而遗漏 CPP，不能给部分模块开 1 后借用旧 mode0 测试批准。
本次没有创建引擎安装提案、改 Build.cs/catalog 或授权实际工具执行。

没有新 engine/SDK/PCH/object 输入读取或扫描；只读有限仓库源码、文档和自建 ELF。
只新增本报告，未改 production/root/author、ORIGINAL、E5、build003、
used snapshot、receipt、catalog 或 diagnostic registry。
没有 Docker/socket/.NET/实际 UE 编译/预处理/链接/生成目标、driver/GPU、
网络安装或系统配置。自建 host GCC/DSO 是本次唯一 native 执行范围。

共享 marker 只解决正确配置闭包内的同线程 backend 重入识别；
跨线程等待图、callback 持锁、log/allocator/LLM/ensure/stack/layer sinks、
未覆盖 producer/getter、UE exports/ABI/DSO 寿命和最终 source cohort 仍开放。
T8.5/T8.8 及完整 T8 不关闭；proposal/bridge 保持 UNAPPLIED/NOT_IMPLEMENTED，
UE UNBUILT，profile/runtime/GPU/product flags false，TSAN NOT_RUN。
