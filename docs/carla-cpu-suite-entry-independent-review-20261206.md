# 固定 CPU suite 入口与共享 loader 独立审查

日期：2026-12-06。任务 `task_7fa1b2465828` / `ctx_124ca9dc99f5`，
含协调者补充的31db8af精确组合。
未发现新的具体 P1/P2/P3。固定入口满足本轮两套固定模块的资源/加载边界；
原共享 unittest loader 的模块级资源污染触发对精确测试修正 CLOSED。
原五项产品 P2 的 CLOSED 结论和旧报告不变，不关闭整个 T9.1/T9.2/T7/T8。

## 固定入口结论

`scripts/carla/run_cpu_checks.py:12-22` 仅接受两个固定 suite 名称，
分别映射 runtime-acceptance 的20s CPU和metadata-parent-profile的10s CPU。
真实 argparse 在任何 affinity/rlimit写入、sys.path调整或测试加载前解析。
未知、缺失、任意模块名、相对/绝对路径及额外module/path参数均以SystemExit2拒绝，
不是把用户字符串传给unittest loader。

`:24-34` 先将现有affinity排序取至多两个已有CPU，再依次收紧AS1GiB、
固定CPU预算、core0、file16MiB的软硬限额。hard无限时取固定上限，
有限时取min；soft无限时取已收紧hard，否则再取min。
本轮mock验证了无限/较大有限/已有更紧soft与hard/零预算及单CPU情形，
没有提高继承上限或添加不在继承集合中的CPU。
CPU时间是当前测试进程累计CPU限额，没有在suite间恢复或重开预算。

`:36-41` 在全部资源写入之后才添加该源码所在仓库根并加载固定测试模块。
资源写入失败不会继续加载测试。测试为空时抛ValueError，不调用runner；
普通失败或skip均不返回成功，只有成功且无skip才返回0。
普通import只定义映射/main，不进行资源操作、加载测试或修改sys.path；
调用main才具有这些明确的专用入口副作用。

`Makefile:198-206` 对两目标各启动新的
`python3 -I -B -S scripts/carla/run_cpu_checks.py <固定suite>`，
外层分别timeout45s/20s，清除LD_LIBRARY_PATH、LD_DEBUG、
LD_DEBUG_OUTPUT、LD_AUDIT、LD_PRELOAD并禁止bytecode写入。
隔离进程来自该Make目标调用；Python helper自己没有通用executor或Popen。
本轮没有把直接在共享解释器中调用main说成无副作用API。

## 共享 loader 修正

作者 `21b0de4b45f2a295cd131387ed4804ed013625b5`、
root组合 `31db8af04e3b2c3f1bc79de744dbd1b7ea771d4c`
删除了测试模块的setUpModule资源写入，新增实际共享loader纯plan回归。
没有在共享模块内restore软限制、提高hard或刷新累计CPU时间。
删除测试模块的全局写入不取消专用入口在load前的硬限额，
固定CPU子进程的 `_cpu_limits` 也随未改变的supervisor保持。

独立负对照使用旧aa2ec1d测试字节，用真实TestLoader/TextTestRunner选择同一
纯plan方法，禁止sched_setaffinity/setrlimit/Popen。
旧setUpModule确实在affinity写入处触发错误：实际plan方法0 tests、
1 setup error，资源写入mock未委托OS。
该错误是本轮预期失败对照，不是产品测试通过。

再用31db8af测试的精确Git字节执行新增共享回归，
实际内层运行原纯plan方法1次，无skip；实际父soft/hard及affinity前后相等。
同时以固定入口的真实main组合精确新测试模块：
mock观察到1次affinity和4次rlimit写入全部先于loader，
随后真实loader/runner执行同一纯plan方法并成功。
所有资源负例只写mock，不实际改变审查解释器的限额/affinity。
这关闭原模块初始化污染触发，不是对共享discover全部模块/全部原生测试的认证。

## 精确身份与保全

开始时工作区干净，HEAD保持
`91d35dd64b0a7155366fe09f303433f6588170d1`。
本轮只读Git对象，没有cherry-pick入口、测试修正或整个root。
最终root入口commit为
`17cef436367b379b8e3a99280cd20e89098196ba`，
其父为 `d9a15ad6806786cc3615a74fe6bf0b9c305b5b98`。

| 精确文件 | Bytes | SHA256 |
| --- | ---: | --- |
| 17cef43 / `scripts/carla/run_cpu_checks.py` | 1508 | `466572333116c8fc365a2c0d15d115a90844a71f4060a95f4ecbadfadf78dabb` |
| 17cef43 / `Makefile` | 44441 | `eed2f314f8f690d763093838de02fb5082abc72debf05bbabd895360ef51b9f0` |
| 31db8af / `tests/test_carla_runtime_acceptance_plan.py` | 57469 | `5653dc54c3967ed2bfd81c10f245c56794034ba6b1b153aea89fa764ac732902` |
| 31db8af / `docs/carla-runtime-acceptance-learning-20261205.md` | 46184 | `062530444bd04b6b454f8f26d82ea7a581d19d0d76bb9a03cd2823de31499b72` |

Git blob对象比较确认：

- 31db8af的Makefile/helper与17cef43完全相同。
- 31db8af的测试/learning与作者21b0de4完全相同。
- 17cef43、31db8af、21b0de4及aa2ec1d的两个产品文件均为同一blob；
  plan SHA为`445158e8939f3a25c9aababba138d0283e00d197dbd49f2ddc384608fdaa4fde`，
  supervisor SHA为`e9a5313ee8e8388fee28dbbba350d9a8128b7f0f63d237b9677995abc2a6a7c4`。

旧工作区测试字节用于负对照前核对aa2ec1d的SHA
`4fbb39b37446997479d84888d03a035c72faa25449aa22fb71b5e07356fda236`。
测试import引用的本地两个产品文件也核对上述SHA，未混用未审实现。

## 本次实际验证

独立脚本 `/tmp/carla-cpu-entry-review-task7fa.py`，
SHA256 `eaa6b243c5c7f618ef7c70175d36f90b2fde303d653fdf4ceb872a4faa48e1c4`。
从固定Git对象导出的tar只在内存中解析，严格验证精确文件集合/regular类型/
大小/SHA；没有提取路径或写入候选文件。
实际执行命令：

```sh
git archive --format=tar 31db8af04e3b2c3f1bc79de744dbd1b7ea771d4c Makefile scripts/carla/run_cpu_checks.py tests/test_carla_runtime_acceptance_plan.py docs/carla-runtime-acceptance-learning-20261205.md | timeout 20s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-cpu-entry-review-task7fa.py
```

**12独立审查方法、0skip、0failure/error、0.061s、exit0**。
覆盖正常import、八组非法argv、两固定module加载顺序、tight/infinite/有限/零
限额、单CPU、空suite、失败/skip、资源写失败、真实共享loader负对照/修正/
固定入口组合。测试范围内Popen与socket构造均禁止，未启动子进程。
负对照的setup error是审查方法所断言的预期结果，不伪称旧plan方法通过。
嵌套的同一纯plan方法不再加成独立产品方法或真实CARLA场景数。

实际观察摘要：

```text
fixed_entry_writes_before_actual_plan=5
actual_plan_via_entry=1
old_control_actual_plan_tests=0, setup_errors=1, blocked_real_write=true
shared_final_outer=1, actual_inner_plan=1, parent_unchanged=true
```

另执行以下只读检查，均exit0：

```sh
git show --format= --check 17cef43
git show --format= --check 21b0de4b45f2a295cd131387ed4804ed013625b5 31db8af
git diff-tree --no-commit-id --name-status -r 17cef436367b379b8e3a99280cd20e89098196ba 31db8af04e3b2c3f1bc79de744dbd1b7ea771d4c
```

固定Git对象身份Python检查输出
`FIXED_ENTRY_AND_SHARED_LOADER_COMBINATION_IDENTITY_PASS`，exit0。
没有调用实际专用入口去重复metadata16或runtime29完整套件。
协调者报告的metadata16/4.572s、runtime29/3.617s及unknown CLI exit2
属于root执行，分别保留，不算本次独立方法或相加。
作者旧共享回归1外层/1失败/0.012s/exit1及修正后1外层+实际inner纯plan/
0.002s/exit0也保持历史，不改写为本轮数据。

## 范围限制

本轮无新的具体问题，原共享污染触发已闭合。
没有实际运行OS限额压力、完整共享discover、native大集或完整进程模块；
资源算术和先后顺序以无进程mock核验，真实专用入口执行结果来自root已有记录。
专用入口与共享模块的职责没有互相替代。

只新增本独立报告，不改root、作者文件或旧T9/调用图审查。
未读ORIGINAL/third_party/SDK/NuGet，未运行Docker/socket/.NET/UE/compiler/link/
CARLA/RPC/driver/GPU或系统操作，14/41/82/38不变。
PLAN_ONLY、PAUSED、CPU-only隔离不因测试入口或纯plan通过而解除；
完整T9.1/T9.2/T7/T8、source-to-binary和真实runtime保持OPEN。
