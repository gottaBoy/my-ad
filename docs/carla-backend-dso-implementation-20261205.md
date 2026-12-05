# Backend 标记跨共享库：实现与边界

日期：2026-12-05，本机 DGX Spark。任务 `task_cf6be4e14bfb`，
dispatch `ctx_d31b7bd35bbe`。本次实际目录是
`/home/my/orca/workspaces/my-ad/carla-ue-worker-wiring`，分支
`gottaBoy/carla-ue-worker-wiring`。开始时两份已有 checkout 均干净；
本次按任务使用 worker-wiring，从 `3209de9` 安全 fast-forward 到已审本地 main
`27b0c410b0382ce7790399dca8ed6b39d73f46d7`。没有创建 worktree/worker，
没有修改 main、合并未来 main 或 push。

下文首版身份、ELF 和执行记录属于 `564cc7b` 的历史交付。
独审随后发现模式输入校验 P2；本次修正和新的准确身份见文末，旧通过记录不能
证明当时对 ON/TYPO 的处理安全，也不替代修正后的复审。

先读本仓库完整 TODO/当前契约、最终 lifecycle 实现与 P2 独立复审、G/W/owner、
原双 TU fixture，以及小型 `bridge-target-compile-audit-20261203.json`。
该元数据的 target compile profile/binary binding 仍 UNKNOWN，未提供本次所需的
有效跨模块可见性证明。没有继续读取它指向的引擎、rsp、PCH、SDK 或历史对象。

## 实际发现

原 W 的 `detail::in_backend()` 用 inline 函数内的 `static thread_local bool`。
同一可执行文件多 TU 可以共享它，但不能推出独立共享库也共享。
这次真实自建 DSO 实测：hidden visibility，或 no-GNU-unique 加 RTLD_LOCAL，
会让 W 的标记与 G 的标记分离。

不是只比较地址：W 的真实 Service 已进入 BackendScope，A 读到 active=1，
另一共享库 B/C 读到 active=0；同线程、同代、此前有效的 Construction 的
access、snapshot、borrow_resource、publish、fail 和新的 adopt 全部意外获准。
六个拒绝位为 0，地址不同，host 返回 **exit 3 / GUARD_BYPASS**。
这些结果一直保留为未支持配置，不以“预期负例通过”改称 guard 安全。
意外获准的 fail 按 G 原协议保留一个 owner，进程退出回收；
fixture 没有手工 delete sticky owner，也没有把它计为正常 teardown。

## 经批准的窄修正

问题 `msg_d489c9e3743f` 提交具体单存储方案，协调者通过
`msg_2bac04042cfd` 批准后才修改 W。生产改动只有：

| 文件 | 用途 |
| --- | --- |
| `scripts/carla/carla_compute_worker.h` | 默认 0 的选择；模式 1 只调用版本化外部 accessor |
| `scripts/carla/carla_compute_backend_marker.cpp` | 唯一强定义与它内部唯一私有 thread_local bool |

```cpp
extern "C" __attribute__((visibility("default")))
bool* carla_compute_backend_marker_v1() noexcept;
```

`CARLA_COMPUTE_SHARED_BACKEND_MARKER=1` 时，in_backend 直接解引用此函数的结果，
没有另一 TLS、查找 registry、动态符号解析或缺失时的 fallback。
provider 必须只编译/链接一份；在 mode 0 编译 provider、未知平台或非法 mode
均明确编译失败。mode 1 目前只支持已审 Linux 链接接口。
v1 是此 bool-pointer/noexcept 接口的版本名；v2 不可满足 v1 的引用。
这不是对任意伪装成 v1 的错误二进制提供运行时 ABI 自检。
真实目标仍必须冻结同版声明、定义、编译器/ABI 与加载闭包。

默认 0 保留原 inline TLS 函数体，适用于原 portable 单可执行文件用法。
从 `struct BackendScope` 到 W 文件末尾与上述基点完整字节相同：
queue、Permit、commit/returned、poison、cancel、pthread 启动/join 和退休流程均未改。
G/H/owner 没有 API/字节修改。mode 0 的已知 DSO 失败不能列成受支持 UE 配置。
尤其不能只给 provider 或 Vulkan 一侧设 1：混用 1/0 的实测也返回 GUARD_BYPASS。

未来唯一安装提案路径已获协调者批准：
`Engine/Source/Runtime/RHI/Private/CarlaComputeBackendMarker.cpp`。
它仍是待冻结 cohort 的安装方案；本次不写 ORIGINAL、Build.cs、catalog 或引擎文件。
RHI provider 的真实导出、各 consumer 的模块依赖、源安装/PCH/有效宏闭包及最后
解析必须由后续同版 UE 编译/链接验证。模式 0 不需要编译 provider 文件；
若把它加入 source cohort，则 provider 和所有参与的 consumer 必须统一模式 1。

## 探针如何建立有效的检查

| 新文件 | 作用 |
| --- | --- |
| `tests/carla_backend_dso_api.h` | fixture 固定 C 符号/数据接口，不是 production 授权 API |
| `tests/carla_backend_dso_worker.cpp` | A：真正 canonical W Service/owner，真实 worker 与 caller fallback |
| `tests/carla_backend_dso_guard.cpp` | B/C：真正 G Construction 的六项检查、资源/发布/销毁 |
| `tests/carla_backend_dso_host.cpp` | 只 dlopen 自己旁边三个固定自建库，按 handle 调用两个独立 guard module |
| `tests/carla_backend_dso_check.py` | 严格核对 native 结果和自建 ELF 的依赖、符号与 TLS |
| `tests/test_carla_backend_dso.py` | 固定 compiler/visibility/loading 矩阵与真实负链接 |

W worker 不是手动设置 bool 的线程。fixture 在 A 的实际 pthread_create API
边界包一层 trampoline：在 W::run 之前、同一个真实 worker 上，令 B/C 创建
此前有效的 Construction，再执行原启动函数；W::run 返回之后，B/C 才正常清理。
这样 backend 中的拒绝不能仅由“Construction 在另一线程创建”解释。
fallback 在原调用线程进入 W 的真实 fallback/BackendScope，Construction 同样
在此前准备。startup 包装只传 fixture 回调，不改 W，不伪造 BackendScope/权限。

```text
host dlopen A + 独立 B/C（local 或 global）
  -> A 的 W submit
     worker: 真 pthread -> B.prepare -> 原 W.run/commit/BackendScope
     fallback: B.prepare -> Declined -> 原 permitted caller W.fallback
  -> A 看到 active=1 -> B/C 同线程尝试全部六个 Construction 操作
  -> B/C 另起 caller thread：
       必须 active=0、不同 marker 地址、不能用前一线程 Construction
       可以正常 adopt 自己的对象 -> borrow/publish/drain/delete
  -> 原精确 int reply=42 -> consume 一次 -> Permit scope 退出
  -> B/C 正常发布/parent/resource drain/delete -> 真 join
  -> owner 三阶段各一次 -> dlclose
```

每条 route 检查一次 commit、一次 backend、一次消费、一次 joined 通知和三个
cleanup stage；worker 用真实 `Service::on_worker_thread()` 与 caller identity
共同核对，fallback 也核对原 caller。B/C 首先在 prepare 中确认访问有效。
正常拒绝后四个 fixture owner 全部删除，无保留；
另一个 caller thread 的独立对象也真正清理。
marker 恢复 false 后才结束正常作用域。没有 timeout、detach、接受后重试、
真实 Vulkan ABI/driver、另一 queue 或授权 bool snapshot。

fixture 的 thread_local pending 保存测试自己的 Construction，不能供生产授权；
它不是第二个 backend 标记。dlclose 返回零不表示库一定从进程卸载：
GNU unique/线程 TLS 析构可能令 loader 保留映射。这里验证的是所有实际工作及
scope 结束之后调用 dlclose，未声称证明任意加载/卸载或新的 loader namespace。

## 固定构建与加载矩阵

实际 host compiler：Ubuntu GCC 13.3.0-6ubuntu2~24.04.1，
`g++ -dumpmachine=aarch64-linux-gnu`；readelf 为 GNU binutils 2.42。
不是 UE clang18/SDK/libc++ 或 UE module action 的证明。

所有编译使用既有 BUILD_FLAGS：
`-std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread`，
加 `-fno-elide-constructors`；noexceptions 配置另加
`-fno-exceptions -fno-rtti`。DSO 另加 `-fPIC -shared -Wl,--no-undefined`。
host 只加 `-ldl`；A 另加 `-Wl,--wrap=pthread_create`。
mode 1 的 provider/consumer 全加 `-DCARLA_COMPUTE_SHARED_BACKEND_MARKER=1`。
provider 加固定 `-Wl,-soname,libcarla_backend_marker_fixture.so`；
consumer 加固定 `-l:libcarla_backend_marker_fixture.so -Wl,-rpath,$ORIGIN`。
测试通过 argv 传字面 `$ORIGIN`，没有 shell 展开或环境注入。

| mode / flags（以上基础之外） | RTLD_LOCAL | RTLD_GLOBAL |
| --- | --- | --- |
| 原 mode 0 / GCC 默认 | 共享，HOST 观察 | 共享，HOST 观察 |
| 原 mode 0 / `-fno-gnu-unique` | **GUARD_BYPASS** | 共享，HOST 观察 |
| 原 mode 0 / `-fvisibility=hidden` | **GUARD_BYPASS** | **GUARD_BYPASS** |
| 原 mode 0 / hidden + no-unique | **GUARD_BYPASS** | **GUARD_BYPASS** |
| 原 mode 0 / `-fvisibility-inlines-hidden` | 共享，HOST 观察 | 共享，HOST 观察 |
| 原 mode 0 / `-Wl,-Bsymbolic` | 共享，HOST 观察 | 共享，HOST 观察 |
| 统一 mode 1 / 默认 | 六项拒绝 | 六项拒绝 |
| 统一 mode 1 / no-unique | 六项拒绝 | 六项拒绝 |
| 统一 mode 1 / hidden | 六项拒绝 | 六项拒绝 |
| 统一 mode 1 / hidden + inlines-hidden + no-unique + symbolic | 六项拒绝 | 六项拒绝 |
| A/provider=1，B/C=0 / 上述 strict flags | **GUARD_BYPASS** | **GUARD_BYPASS** |

统一 mode 1 的四行分别在 normal 与 noexceptions 两配置执行；
legacy/mixed 在 noexceptions 执行，共 15 组 build、30 次 host 启动，
每次 B/C 各 worker+fallback 共四条 route，合计 120 条 route。
其中七次 host 明确 exit 3，不是安全通过。没有把不适合的配置变成 skip。
另有四次固定错误 CLI 输入在加载库之前 exit 2。
成功构建为 54 个 fixture DSO + 两个 host（host 复制进各组目录），56 次 GCC 调用；
另六次是真实预期失败的 compiler/linker 调用：

- 缺 provider：v1 undefined reference，严格链接失败，无输出 DSO。
- 同一次链接包含两份 provider definition：multiple definition，失败。
- 只有 v2 provider：不能满足 v1，失败，没有旧 TLS fallback。
- mode=2、模式 1 但取消 Linux 编译目标宏、provider mode=0：分别编译拒绝。

重复定义负例证明同一链接中的强定义冲突，不证明任意外部 namespace/不同 SONAME
的恶意重复 provider 都会被动态 loader 拒绝；那些加载方式不属于本次固定闭包。
没有测试 dlmopen/RTLD_DEEPBIND 或不同 compiler ABI。

## ELF 结果与身份

ELF checker 对每个自建产物使用有界 readelf `-d`、`--dyn-syms` 和 `-s --wide`，
核对导出和 undefined，不运行 ldd 或加载外部指定 DSO。
shared A/B/C 均只 import `GLOBAL DEFAULT UND carla_compute_backend_marker_v1`，
各有且只有一个固定 provider DT_NEEDED，RUNPATH 精确 `$ORIGIN`。
它们没有旧 inline active 或新 provider active 的 TLS 定义。
provider 导出一个 `GLOBAL DEFAULT FUNC` 强 v1；内部仅一个标记：
`_ZZ31carla_compute_backend_marker_v1E6active`，`TLS LOCAL`、size=1。
typed Queue 的原身份 TLS 仍是原机制，不与 backend bool 合并。

为保存具体二进制身份，另定向重建一次 strict/noexceptions 实例，
两种 loading 共八条 route 再次全部通过。脚本为
`/tmp/carla-backend-dso-freeze.py`；
metadata 记录 `/tmp/carla-backend-dso-evidence-6uxaurzv/evidence.json`，
SHA256 `e43914ecf37d3d3099ab1de9059c0f56a03071ab7ff69fb3680e9b8d9bc985b5`。
这只是自建 fixture 的临时事实记录，不能替代独立审查或最终 UE catalog。

| 自建产物 | Bytes | SHA256 |
| --- | ---: | --- |
| host | 143144 | `9d0443b089afc6a90e80eed2fb3619859df8af7ba2e13ca7b2c9f8e884c2987c` |
| A | 379560 | `9eabc403e8477a5cf2d0e0d6794ae7e6d3bf885ea6409777e1e2a239dd4ee2fd` |
| B | 417744 | `7b81b42e16f90ca00b8ce50f941450ee14440ce8e8bd7f49f4aad8a585adf391` |
| C | 417744 | `b09e484f556a14b8ffef3bd7029de0fa6fbc64c58de33981374c0e4279b17037` |
| provider | 85640 | `1a3e55b93f020e3eac2efcfe904a76cda5ed526cd91380caab714b94b126decf` |

这个 strict provider 没有 DT_NEEDED；
host 的依赖为 libstdc++.so.6、libc.so.6、ld-linux-aarch64.so.1；
A/B/C 再加唯一固定 provider。其他配置也逐项校验固定 host runtime allowlist。
没有 UE、CARLA、Vulkan、CUDA、NVIDIA 或自定义外部动态依赖。
`-MMD` 闭包确认编译读取当前 canonical W/owner，guard DSO 还读当前 G；
没有 third_party/PCH/引擎源依赖。没有把文件名相同当作同 storage 的证据，
运行时还比较了同线程实际地址和另一个 thread 的不同地址。

## 实际命令与失败历史

```text
python3 -B -m unittest -v tests.test_carla_backend_dso
  最早未修正的 fixture：0 methods，0.667s，setUpClass ERROR
  原因：fixture 写错既有 Service 模板参数数量，改成真实三参数后继续
  原 inline 模式首次调查：2 methods PASS，0 skip，22.312s
  六组 legacy flags 的 12 次 host 中，7 次共享、5 次 GUARD_BYPASS/exit3
  最终实现/固定矩阵：7 methods PASS，0 skip，60.542s
python3 -B -m unittest -v tests.test_carla_compute_worker_native \
  tests.test_carla_compute_worker_start tests.test_carla_initgpu_construction
  15 methods PASS，0 skip，25.150s
python3 -B /tmp/carla-backend-dso-freeze.py
  5 次成功 GCC build + 两种 loader 共 8 条 route，exit 0
git diff --check
git diff --cached --check
  PASS，默认规则，无 exclusion 或 whitespace policy 变更
```

首次调查准确为六个 legacy profile × local/global，12 次 host；
其中五次 GUARD_BYPASS/exit3，其他七次共享。最终另增加的两次 bypass 来自 mixed。
前述调查与最终重复测试不相加冒充一个更大的测试套件。
旧 pthread/Pipeline 修正没有重复实现；相邻测试是 W 头改变后的默认行为回归。
没有因 compiler 失败降低 warning 或资源限制。

每次 native_command 沿用最多两 affinity CPU、AS 1 GiB、core 0；
compile 45s wall / 35s CPU / 64 MiB 文件，run 10s / 5s / 4 MiB 文件，
继承限额更紧时保留更紧值。只有固定有限矩阵，没有资源耗尽、stress、
sanitizer 增限或 TSAN 通过宣称。

## canonical 与传递依赖

| 路径（scripts/carla/ 或 tests/） | Bytes | SHA256 |
| --- | ---: | --- |
| `carla_compute_worker.h` | 21097 | `1a75c5981c8100d1548678e1bfa3884dba95460a7f1ba1d802ba77eb803a8abc` |
| `carla_compute_backend_marker.cpp` | 464 | `ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e` |
| `carla_backend_dso_api.h` | 1087 | `027b8c0a095faed964cd50b5ce97124f923e00842c6db5f12c927761a4405b4c` |
| `carla_backend_dso_check.py` | 4312 | `206c4aa0cabb3e8b3c685086f590f2a6de1a2e6b48ac02a867de45ad0ceaefd4` |
| `carla_backend_dso_guard.cpp` | 5231 | `c9fb197cded67669d9f10363a88eb85178a756e5b52c1f5f5f569459bcbdce16` |
| `carla_backend_dso_host.cpp` | 4043 | `572e89ba5c6ee81787b48962c4f0f4c76c3556cc73ebbad0f45a1570df961342` |
| `carla_backend_dso_worker.cpp` | 5185 | `08ffe1adccfa0d11ac712c70c525effc16992c5f609f5319d81e86eef84cabb9` |
| `test_carla_backend_dso.py` | 12404 | `7a399996b02f16df532bbe923cf73db39b95041de15ba3269955653886ef64dc` |

原 owner SHA `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72`，
G SHA `0f82d7589003c9fe8546a5ee4d27d1aec1ec96deee644abe09bf3b2b0b2c9717`，
H SHA `86a99e40c201eb67a1a147250a63fc14b4969c14b1a8a6cdd0f12a1c9b4b0023`，
均未改变；所有原 UE patch/fixture/checker 也未改。

已知协调事项：`check_initgpu_lifecycle_patch.py::CANONICAL_INPUTS` 仍 pin 旧
W 20420 B / `81b15885...`。本任务没有擅改它、其他旧证据或 catalog。
G→W→owner 现在在模式 1 还有 provider 的链接义务；独审后必须把新 W/CPP、
全 consumer mode=1、唯一 provider 源安装和库依赖加入新的最终输入闭包。
root 与 track B 需要协调这项传递身份修订，不能直接拿旧 checker/profile 的
成功或旧 E5 认证新 W。这里未运行会重新读取引擎的 lifecycle checker。

## 仍未验收

这个 marker 修正能让同线程重入 callback 在正确配置的 host DSO 中看见 W 的
backend scope，从而拒绝新的 Construction 权限。它不解决 callback 自己持锁、
在另一个线程等待、日志/allocator/LLM/ensure/stack/layer sink 的传递等待，
不证明 driver callback 的线程 affinity，也不覆盖全部 producer/getter 或
G/owner identity token 在任意跨模块组合中的 ABI/导出策略。
它没有给 backend 新的 Construction/retirement 权限。

最终 UE 的有效宏、provider RHI 导出/安装与模块依赖、PCH/ABI/链接实际符号、
namespace/卸载寿命、同版完整 compile/link 仍必须独立验证；T8.5/T8.8 不因此关闭。
没有编辑 root Makefile/TODO/contract/catalog、diagnostic、E5、ORIGINAL、旧 build003、
used snapshot 或 receipt；没有新引擎/SDK/对象/PCH 内容读取。
没有 Docker/.NET/UE compiler/preprocessor/link/generated target、driver/GPU、
网络安装或系统配置。自建 host dlopen 与链接仅限本报告的 fixture。
proposal/bridge 仍 UNAPPLIED/NOT_IMPLEMENTED，UE UNBUILT，
所有 UE profile/runtime/GPU/product flags false，运行阶段仍 PAUSED，TSAN NOT_RUN。

## P2：拒绝错误拼写的模式输入

本次后续任务 `task_f50a4c1b37fd` / dispatch `ctx_fc77207e6fc8`，
在干净的 `564cc7ba7097211e3e0f6fc20cab18f87c6e2d9f` 上修正；
没有 merge main 或改 provider/G/H/owner/API/旧 checker pin。

独审 `0a8f4a0df0c0f59a5d825132df12b93a864b09b7` 发现了真实缺口：
原 `#if MODE != 0 && MODE != 1` 把未定义的 ON/TYPO 当成零，因此错误配置
能产生旧 TLS 的 consumer，而不要求 provider。
reviewer 的正确模式标准 7 方法 / 68.694s、两项默认回归 / 14.894s、
非法模式复现两方法 / 7.916s 是三个分开的历史运行。
其中复现的 local/global raw exit3、六项 Construction bypass 保持为失败事实，
不是本次修正通过记录。本次没有覆盖或改写原独审。

新模式契约是：**宏展开后的最终内容必须只有一个 token `0` 或 `1`**。
不写宏时仍定义为 0；明确的 0/1 和展开为 0/1 的已定义宏 alias 都有效。
不接受其他数字拼写或表达式，包括 `1u`、`01`、`0x1`、`0+1`、`(1)`、
`true`、`false`。这些输入即使可解释成同一个数值，也不属于本接口。

W 在存储选择块之前以两个私有 stringify helper 展开并字符串化输入，
再用 C++ `static_assert` 要求字符串长度为 2（一个字符加 NUL），且字符是
`'0'` 或 `'1'`，随后立即 undef helper。这样 C++ 校验接受的内容与后面的
`#if` 选择只能同为精确 0/1。未知 identifier 会使断言失败，而不是依靠
`-Wundef` 或 `-Werror`；空值、其他数值或不完整表达式也不能产出 object。
这里没有宣称改变了预处理器把未知 identifier 当零的语义：改变的是整个 C++
编译必须拒绝这种输入，不能再留下可运行的 legacy-TLS 构建。
没有新增运行时检查、符号、TLS、registry 或 fallback。

新增的 `BackendModeValidationTest` 使用实际 canonical W：

- 16 个值 `ON`、`TYPO`、空值、`2`、`-1`、`0+1`、`1+0`、`(1)`、`0,1`、
  `1u`、`01`、`0x1`、`true`、`false`、`"1"`、`(1` 均真实 `-c` 编译失败，
  没有产生 object。ON/TYPO 等另外核对 static assertion 的诊断。
  此处是 compile-only，不需要 provider，也不存在因缺 provider 才链接失败的混淆。
- 默认、literal0、literal1、alias0、alias1 共五个 consumer 真正构建为 strict
  hidden/no-GNU-unique/symbolic DSO，再检查实际 ELF。
  默认/0/alias0 只有原 LOCAL size1 TLS，没有 provider import；
  1/alias1 只有既有 v1 import、固定 provider DT_NEEDED 和 `$ORIGIN`，
  没有 consumer 内的旧/新 marker storage。

上述 16 个拒绝与五个 control 的编译命令有意从 BUILD_FLAGS 去掉
`-Wall -Wextra -Werror`，没有任何 `-W...`；其基础准确为
`-std=c++17 -O2 -g -DNDEBUG -pthread -fno-exceptions -fno-rtti`。
拒绝用 `-c`；DSO controls 加原 strict flags、`-fPIC -shared --no-undefined`，
模式 1 control 才链接真实 provider。
control 所用 provider 仍按既有 compile_fixed 的完整 BUILD_FLAGS 构建一次。
原完整矩阵的所有 flags、native helper 和资源上限均未改变。

本次实际执行，均 exit0 / 0 skip：

```text
python3 -B -m unittest -v tests.test_carla_backend_dso.BackendModeValidationTest
  2 methods PASS / 6.953s，先行聚焦检查
python3 -B -m unittest -v tests.test_carla_backend_dso
  9 methods PASS / 67.567s，最终完整固定 DSO+模式套件
python3 -B -m unittest -v \
  tests.test_carla_compute_worker_start.ComputeWorkerStartTest.test_real_start_join_once_tls_recursion_cancel_and_accepted_drain \
  tests.test_carla_initgpu_construction.ConstructionTest.test_same_generation_publication_resources_thread_rejection_and_replacement
  2 methods PASS / 9.604s，默认行为相邻回归
git diff --check
git diff --cached --check
  默认规则 PASS，无 waiver
```

最终九方法包含原 15 build/30 host/120 route 矩阵，统一模式 1 的两 compiler
配置、strict/local/global、真实 worker/caller fallback 均继续六项拒绝；
原五个 legacy 与两个 mixed loader bypass 仍明确 raw exit3/UNSUPPORTED，
没有被修正为所谓新的安全 pass。缺 provider、重复定义、错误 v2 的真实严格
链接负例仍失败；其他原 compile negatives 仍失败。
该最终命令共 62 次成功 GCC 调用、22 次预期 compiler/linker 失败；
不将先行两方法、reviewer 历史执行或相邻回归累计为一个更大的套件。
这次没有额外的未预期编译失败、setup error 或 skip。

本次精确 W 变化只有输入验证块。实际字节脚本确认，从原第一处
`#if CARLA_COMPUTE_SHARED_BACKEND_MARKER` / Linux/provider 分支到 W 末尾
与 `564cc7b` 相同，所以有效 0/1 的存储选择、provider ABI、queue/Permit/
owner/commit/returned/join 代码均未改。新身份：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| W（修正后） | 21699 | `8a7dad2dc6b06675e5041a1430ff335f238c4d9c3347b5d5658728b1e9463933` |
| provider CPP（完整字节未变） | 464 | `ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e` |
| DSO/mode tests（修正后） | 16805 | `e2c38c58a06eded98f12bae111b12a682aafdaf09f52138725d8a11f415743e1` |

上文旧 W 21097 B / `1a75c598...` 和旧 ELF 表保留为历史身份，
不能当成本次新 W 的编译结果。除了 W、该 test 和本报告，所有
`564cc7b` 的 provider、fixture/checker、其他 canonical/patch 字节均未修改。
root 仍须在独立复审后协调旧 lifecycle pin、新 W/CPP/macro 安装闭包；
本任务没有擅改这些冻结输入或读任何新增引擎/SDK/PCH/object。
一 provider、UE ABI/导出/有效宏、完整 callback 等待图、同版 UE compile/link
和所有完整 T8 验收仍开放。UNAPPLIED/UNBUILT/NOT_IMPLEMENTED、
所有 UE profile/runtime/GPU/product false、TSAN NOT_RUN 和 PAUSED 边界不变。
