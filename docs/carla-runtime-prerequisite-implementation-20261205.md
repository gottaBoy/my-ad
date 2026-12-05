# 运行前提 T8：实际线程启动修正

日期：2026-12-05，本机 DGX Spark。工作树沿用
`/home/my/orca/workspaces/my-ad/carla-ue-compute-context`，没有另建 worker/worktree。
先读协调者 main `098f8eac15347429def8cb0b1c29a8914aa57c7e` 的剩余契约、
TODO、W/H、H 报告、producer/callback 源码说明和 isolated-build 契约，再以
`6a5f4db` 将 main 合并到本分支。唯一冲突是 H 报告的追加集成历史，保留双方内容；
合并后相对 main 没有代码差异。没有修改 main 或正在使用的 E5 执行文件。

## 第一项实际实现

Linux 的 canonical `Queue::start_locked()` 改用现有系统 `pthread_create`，
不是另一条队列。该 API 用返回的错误码表示创建失败，不需要 C++ exception。
`__linux__` 分支包括 DGX Spark，不限定模拟器或 fixture。

```text
caller 持同一 Permit -> submit -> nothrow Job allocation
 -> pthread_create
    非零：没有 queued_、没有 accepted Ticket、没有 backend commit
          -> Declined -> 原 permitted caller fallback_with 一次
    零：记录 worker_started_ -> 发布唯一 waiting slot
        -> 原 worker loop / TLS / commit / backend_returned / consume
 -> close
 -> pthread_join 恰好一次，返回零才发布 joined_
 -> 全部 Permit scope 退出 -> owner retire -> 三阶段清理
```

`pthread_t` 只在创建成功后用于 join；未成功的输出不是有效 worker handle。
创建在 queue mutex 内，真实新线程先等待同一 mutex；成功前不发布任务。
shutdown 的 close 同步排除之后的 startup，原 shutdown mutex 序列化 join，
不持 queue/Permit/Gate mutex 跨 join。非零 join error 保留未 joined/sticky failure，
不会伪造成功或继续 owner retirement。没有 detach、timeout-return、强制释放、
同一接受请求重试或新队列。新的独立 caller 操作可以在先前启动失败后再次启动；
原失败调用只 fallback 一次。

worker 本体仍使用原 `run()`，在实际线程中设置
`std::this_thread::get_id()`，读取仍由 queue mutex 同步。
真正授权仍检查原 typed TLS `current_queue()==this`，不比较可复用 thread id。
TLS 保持到 thread-exit destructors，退出回调 self-join 拒绝仍在 shutdown mutex 前。

其他平台的 exception-enabled 分支保留 std::thread/catch。
其他 no-exceptions 平台没有已审 error-returning launcher，明确预接受 Declined，
不再尝试可能 terminate 的 std::thread constructor。
这没有承诺修复 Gate/snapshot 分配、mutex/CV 初始化或其他标准库无异常失败。

## 文件与验证方式

| 文件 | 实际用途 |
| --- | --- |
| `scripts/carla/carla_compute_worker.h` | 同一共享 core 的 Linux start/join 和其他平台保守路径 |
| `tests/carla_compute_worker_fixture.cpp` | 原有 Observer 新增 commit/fallback commit 计数，协议不变 |
| `tests/carla_compute_worker_start_fixture.cpp` | 复用实际 canonical fixture、legacy facade，link-wrap pthread API；没有模拟 queue |
| `tests/test_carla_compute_worker_start.py` | 同一 API 边界的异常开启/关闭两种 C++ 原生配置 |
| 本报告 | 实际命令、失败修正、输入身份和 T8 分项边界 |

linker `--wrap=pthread_create` 到达 production core 实际调用的 API 符号，
只在该边界返回确定的 EAGAIN/EPERM/EINVAL。不是 `inject_start_failure()` bool，
不耗尽系统线程或改变系统限额。未故障的调用经 `__real_pthread_create` 创建
真正 joinable 线程，join 也经过 `__real_pthread_join`。
这验证返回错误策略，不声称本次真实内核发生了资源耗尽。

新 fixture 对每种返回错误确认没有 accepted Ticket/backend/commit/完成事件，
保持有效 owner Token；实际 caller fallback 有且只有一个 commit/执行/结果消费。
同时验证 foreign service/caller 和 fallback recursion 拒绝、close/destructor 不 join
失败 handle、后续独立请求正常启动、真实 worker id、成功 join 一次、重复关闭不重复 join。
既有场景复用到新的 pthread core：队列满、取消/先 consume、接受后 drain、
recursive callback、native TLS exit callback、join 后线程 ID 复用。
legacy facade 的 OS-start error 也走同一个 core 和原 fallback。

新测试编译两种配置，均有 `BUILD_FLAGS`：
`-std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread
-fno-elide-constructors`；无异常配置再加 `-fno-exceptions -fno-rtti`。
legacy facade 本身既有 try/catch，按既有 contract 只在 exception-enabled 配置链接；
canonical typed service 两种配置均执行 startup success/error。
现有 native helper 保持最多 2 affinity CPU、AS 1 GiB、core 0，
compile wall/CPU/file 45s/35s/64 MiB，run 10s/5s/4 MiB，保留更紧继承限额。

实际运行：

```text
python3 -B -m unittest -v tests.test_carla_compute_worker_start
  Ran 3 tests in 7.242s，OK，0 skipped
python3 -B -m unittest -q tests.test_carla_compute_worker_start \
  tests.test_carla_bridge_cpu_native tests.test_carla_bridge_cpu_runner
  Ran 50 tests in 26.063s，OK，0 skipped
```

之前组合运行 W/H/V 时，新 start-test 的 no-exceptions 编译误链接 legacy
try/catch，setUpClass 失败；其余 W 7/H 8/V 14 方法实际全通过，无 skip，
但该次整个命令为 FAILED，不记为组合通过。
修正按上面的既有 facade contract 分开链接后，新三方法和后续五十方法通过。
不能把这些重复运行相加为一个更大的套件。

## 输入身份

首次线程实现的 canonical W 为 20420 B，
SHA256 `81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8`。
以下依赖此时未改：

| 输入 | SHA256 |
| --- | --- |
| H 6210 B | `296f67af924f03f1da275fa21482b0ae47d4a2c921f052bb03ba8944c18cd90b` |
| owner 19128 B | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |
| V | `24380f1ffec5f7dbe0227ed06ea5f5f75ecd6c15e3b2324b0616587b961e0354` |
| G | `6cb15d6aaa0066abf51d787f547de0c1119f558fcbcccba8ff0b6f647b1f40a5` |
| A/H patch 10083 B | `0e39bfba999d09dad7bd10285fc85ef76c3eded23d0d83615e7f8d70e573c53f` |

E5 正在使用旧 source commit `866f4c4` 的固定输入。
它的 prepare/build 结果不能认证这里的新 W；后续由协调者冻结新 catalog/cohort，
独立复审后对同一最终输入重新编译/链接。本分支没有修改 E1/E2/E3/T7 helper、
catalog、Makefile、原 receipt 或 build003。

## T8 证据矩阵

路径均相对于 ORIGINAL 的 `Engine/Source/Runtime/`，行号指原始字节；
提案锚点是 canonical checker 的明确函数，不把提案称作已运行 UE。

| 项目 | 已有实际实现/锚点 | 仍缺的具体代码或证据 |
| --- | --- | --- |
| T8.1 | 本次 Linux `Queue::start_locked/shutdown/run_native`，真实 API 返回错误与线程 success/join CPU 验证 | 独立 review、最终 UE 新 cohort 编译/链接；其他平台 launcher；无关 allocation/mutex 失败不在此恢复范围 |
| T8.2 | G `propose` 在 DynamicRHI.h:1136 的 global compute 前 enrollment；PSC:3232/3261、2018/3940 的正常/graph/pool/precache 保留父 Permit | 有界选定路径以外的 plugin/direct manager 调用尚未全部纳入；不能称全程序 producer closure |
| T8.3 | H 外层 VP:3149 先 Token/Call，再 Device，覆盖 map publication、RHI ref 构造/local guards；G 父 Permit 覆盖 caller/task tail | VulkanDynamicRHI.h:265 的 raw GetDevice、Device.h:483 的 raw GetPipelineStateCache、VP:1104/1125 和 Shaders.cpp:259 的最后引用析构仍无外部 borrow authority |
| T8.4 | Context 在 RHI 构造早于 SelectDevice，G 仅在 RHIInit 的成功初始化后 publish；Device.cpp:254 direct destructor 保留 A fail-closed | VulkanRHI.cpp:829 SelectDevice 可以 null-return；Device.cpp:1174 CreateDevice 先于 manager/context 初始化，1285 PostInitGPU 才返回；完整 partial-init/replacement cleanup 仍缺阶段账本 |
| T8.5 | H helper 第一条授权检查早于 VP:440 GraphicsCreateLock；W 拒绝 backend recursion/self join；V nonnull allocator capture decline 原 caller | VP:3165 caller Write 和 3264 cache Shared 跨 worker wait；debug/log/ensure/stack/FMemory/LLM/layer 的传递等待仍未证明，原 guard 不可擅自释放 |
| T8.6 | W/V exact VkResult/handle；H Record 后 loss/success-null abort，不 publish 假 ref；原 VP:3345 SetValid(false) | ordinary error/non-null 最终经 VP:1104 deferred deletion，需要 Device 和 caller 引用尾部安全；不能凭 CPU ledger 声称实际 driver handle 清理已验收 |
| T8.7 | G drain_scheduling/PSO flush/drain -> H shutdown_and_retire -> W join/Permit scopes -> A 三阶段，既有确定性 tests | 全部实际 getter/producer/partial-init 仍是组合前提；选定片段编译不是整个 Shutdown TU/runtime 证明 |
| T8.8 | 新 W identity、legacy snapshot runner 和 H/V dependent CPU checks | coordinator 最终冻结/独审、实际同 cohort TU/PCH/final-link；旧 E5 不能转认新输入 |

本报告继续记录后续窄接线修正与选定源验证。
ORIGINAL 补丁保持 UNAPPLIED，完整 UE bridge NOT_IMPLEMENTED/UNBUILT，
profile/runtime/GPU/CARLA/product 均 false，TSAN NOT_RUN，实际运行阶段仍暂停。
