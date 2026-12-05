# Backend DSO 模式校验 P2 独立复审

日期：2026-12-05；本机 `carla-isolated-prepare`。
任务 `task_b6b5a9b48fb3` / dispatch `ctx_62c6551885c3`。

## 结论

原报告 `0a8f4a0df0c0f59a5d825132df12b93a864b09b7` 的非法模式静默选择旧 TLS
问题，在精确修正 `ee87e2f5fbca9587782aa7dd04289e18fc5c07e6` 上关闭。
本次三文件增量未发现新的具体问题。正确 mode1 的跨 DSO 保护仍成立；
这个窄结论不验收实际 UE 安装/导出/ABI、全部 T8 或运行。
原报告、原 ON/TYPO 接受及 raw exit3 bypass 事实保持不变。

## 关闭依据

最终 `scripts/carla/carla_compute_worker.h:24-34` 在 mode 分支前展开并字符串化
输入，用 C++17 静态断言要求字符串恰好为一个字符 `0` 或 `1` 加 NUL；
两个辅助宏随后立即 undef。别名展开为 0/1 可接受，未定义标识符不能再生成
可运行的 mode0 consumer。这里不依赖改变预处理器的未知标识符求值规则。

直接运行交付的 `BackendModeValidationTest`，实际验证以下 16 个值在没有任何
`-W...` 选项、使用 `-c`、不链接 provider 的情况下均失败，且不留下 object：

```text
ON, TYPO, 空值, 2, -1, 0+1, 1+0, (1), 0,1,
1u, 01, 0x1, true, false, "1", (1
```

ON/TYPO 等还验证实际 static assertion 诊断，因此不是 optional warning 或缺失
provider 才造成的错误。含逗号/不完整表达式等输入可以在更早的语法阶段失败，
没有把全部失败都误写成同一种断言诊断。

同一直接入口实际构建 default、literal0、literal1、expanded alias0/alias1
五个 strict hidden consumer，核对 ELF：
default/0/alias0 保持唯一 LOCAL size1 旧 TLS、无 provider import；
1/alias1 只有 v1 import、固定 provider DT_NEEDED、字面 `$ORIGIN`，
没有 consumer marker 存储。这也验证了新增收紧契约与原有效 0/1 行为一致。

独立脚本 `/tmp/carla-backend-mode-fixed-review.py` 另以原无-provider DSO 上下文
重建 ON/TYPO：命令去掉所有 warning flags，仍使用旧 hidden/inlines-hidden/
no-GNU-unique/Bsymbolic 和严格链接；两者均在 C++ 编译阶段断言失败，
没有 `.so` 可供重现原 bypass。脚本还实际编译双次 include 后的
`#if defined(helper)` 拒绝检查，确认两个 helper 均未泄漏。
静态断言本身不定义新的函数、变量、TLS 或外部符号，没有新增 ODR 存储义务。

## 精确范围与字节

比较基点为 `564cc7ba7097211e3e0f6fc20cab18f87c6e2d9f`，修正父提交即该基点。
只有 W、DSO/mode Python test、作者报告三文件改变。
reviewer 起始 HEAD 为原独审 `0a8f4a0`、工作区干净；
从精确 Git 对象导出有限所需文件至
`/tmp/carla-backend-mode-rereview-jL1pN7`，没有读取可变作者实现文件代替交付。

| 最终文件 | Bytes | SHA256 |
| --- | ---: | --- |
| W | 21699 | `8a7dad2dc6b06675e5041a1430ff335f238c4d9c3347b5d5658728b1e9463933` |
| DSO/mode tests | 16805 | `e2c38c58a06eded98f12bae111b12a682aafdaf09f52138725d8a11f415743e1` |
| provider CPP（未变） | 464 | `ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e` |

`/tmp/carla-backend-mode-rereview-bytes.py` 实际从 Git 取 old/new W，断言完整差异
只等于校验块替换；从 mode1 Linux/provider 分支至 W 末尾逐字节不变。
有效 0/1 的 provider ABI、inline TLS、BackendScope、queue/Permit/owner、
commit/returned/join 正文未改。provider 也逐字节相同。
G/H/owner、所有原 fixture/ELF checker、native helper、patch 和旧 lifecycle pin
的修正前后 diff 均为空，没有 API 或新标记机制。

默认检查均实际 exit0，无 policy waiver：

```sh
git show --format= --check ee87e2f5
git diff --check 27b0c41 ee87e2f5
```

## 独立执行

全部使用 `PYTHONDONTWRITEBYTECODE=1`、`python3 -B -S`，未改生产源码或 reader：

```sh
python3 -B -S -m unittest -v tests.test_carla_backend_dso.BackendModeValidationTest
python3 -B -S /tmp/carla-backend-mode-fixed-review.py
python3 -B -S -m unittest -v \
  tests.test_carla_compute_worker_start.ComputeWorkerStartTest.test_real_start_join_once_tls_recursion_cancel_and_accepted_drain
python3 -B -S /tmp/carla-backend-mode-rereview-bytes.py
```

| 命令组 | 本次实际结果 |
| --- | --- |
| 两项提交的 mode validation 方法 | 2 PASS / 0 skip / 7.024s / exit0 |
| 三项独立 targeted 方法 | 3 PASS / 0 skip / 16.664s / exit0 |
| 补齐导出后的 W startup/drain 方法 | 1 PASS / 0 skip / 11.174s / exit0 |
| 完整字节脚本 | `ONLY_VALIDATION_BLOCK_CHANGED_SHARED_BRANCH_AND_W_TAIL_BYTE_IDENTICAL` / exit0 |

三个 targeted 方法分别验证宏卫生/旧反例、两种 compiler 配置的 strict DSO、
以及原 missing/duplicate/wrong-version provider 链接负例。
strict 路由各执行 normal、noexceptions/noRTTI/NDEBUG × local/global，
共 4 个 host、16 条 B/C worker/fallback route；所有 raw exit0，
每次四条 route 的 denied 都是 `[63,63,63,63]`。
仍运行真实 canonical W Service/owner 和 G Construction，保持创建线程先于
BackendScope 的 fixture 安排，不是用 wrong-thread 拒绝替代 marker 保护。
真实 marker 同线程地址、另一线程分离/恢复、一次执行/消费/join、owner 三清理阶段
均由原 host/row 校验验证，正确闭包内没有原反例的 bypass。

该脚本还对两组自建 host/A/B/C/provider 的 readelf 结果执行既有 strict checker：
固定 SONAME、DT_NEEDED、`$ORIGIN`、强 v1/default visibility/private provider TLS、
consumer 无 marker 存储和 host runtime 依赖 allowlist 均通过。
缺 provider、两份强定义、仅 v2 的三次真实严格链接仍失败且不留下 DSO。

一项准备失败单列：最初把 W startup 方法与 Construction publication 方法一起运行，
reviewer 临时 export 漏带已有 `carla_compute_worker_fixture.cpp`，startup setUpClass
编译失败；同一命令中的 Construction 方法实际通过，两配置均执行。
该命令实际为 **Ran1 / errors1 / 3.506s / exit1**，不是组合通过。
只从同一 Git 对象补齐缺少的既有 fixture 后重跑 startup，得到上表结果；
没有重跑或重复计数已通过的 Construction 方法，也没有修改作者测试/限额。

本次共 7 个不同方法实际通过，来自多个命令，不宣称一次 7 项组合通过。
成功 GCC 调用共 21 次；预期拒绝共 21 次（16 个 malformed compile、
ON/TYPO 原上下文两次、provider 链接三次），另有上述 export setup 编译失败一次。
顶层 native 场景为 strict host4 个/16 route，加相邻 default W/Construction4 个，
共8个进程，均正常 exit0；没有本次 raw bypass、SIGABRT 或 skip。
readelf、GCC 内部进程和 pthread 不另充方法/route。
没有把作者 9/67.567s、2/6.953s、2/9.604s 或原审查结果累计为本次，
没有重跑原完整 483 项或全部固定 DSO matrix。

native helper 未变，仍最多 2 affinity CPU、AS1GiB、core0；
compile45s wall/35s CPU/64MiB 文件，run10s wall/5s CPU/4MiB 文件，
继承更紧限制时保留更紧值。正确 DSO 使用既有 C++17/strict flags；
非法 mode 的 compile-only 与旧链接上下文有意不加 warning flags。

## 保全与剩余门槛

旧 mode0 hidden/no-GNU-unique/RTLD_LOCAL 以及 mixed0/1 的历史 raw GUARD_BYPASS
仍是明确未支持配置；本修正没有改变其存储选择，也不把旧框架预期负例改成安全通过。
本次只重跑修正相关有效/无效输入与 strict 正例，没有新运行未改的 legacy/mixed 矩阵。

旧 lifecycle checker 仍 pin W20420 B / `81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8`。
未更新、绕过或运行该 engine-reading checker。root 在复审后仍须协调最终 W/CPP
完整 hash、所有 consumer/provider 统一 mode1、唯一未来
`Engine/Source/Runtime/RHI/Private/CarlaComputeBackendMarker.cpp` 安装位置、
真实导出/模块依赖及最终 source/PCH/ABI/有效宏闭包，不可仅改一个 W pin。

只新增本复审报告，原报告保持；没有 root/author production、ORIGINAL、E5、
build003、receipt、catalog、used snapshot 或 diagnostic 修改。
没有新引擎/SDK/PCH/object 输入读取、扫描、Docker/socket/.NET、实际 UE 编译/
预处理/链接/生成目标、driver/GPU/runtime、网络安装或系统操作。
只有固定自建 host CPU DSO 和 GCC fixtures 被执行。

完整 callback 等待图、跨线程 sinks、UE exports/ABI、loader namespace/任意重复
provider/dlmopen/DEEPBIND/preload/卸载寿命、最终同版 UE compile/link/runtime
和完整 T8.5/T8.8 均未验收。UNAPPLIED/UNBUILT/NOT_IMPLEMENTED、
profile/runtime/GPU/product false、TSAN NOT_RUN 和运行 PAUSED 边界保持。
