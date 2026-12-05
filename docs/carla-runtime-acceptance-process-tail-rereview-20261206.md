# T9 进程失败尾部最终精确复审

日期：2026-12-06。任务 `task_773467794aae` / `ctx_8a8ffd8b62b4`。
精确候选 `aa2ec1d57ac86ea9869377b3d55381ff7a382038` 的 P2-R1、P2-R2
均 CLOSED；本轮没有发现新的具体 P1/P2/P3。
原三个 CLOSED 触发不变；完整 T9.1/T9.2、T7/T8、source-to-binary 和真实运行仍 OPEN。

## R1：独立清理尾部

`scripts/carla/runtime_acceptance_supervisor.py:268-362` 将 stop 自身的故障捕获
放在各实际阶段内，不再依赖外层 after-stop 注入：

- `:275-293` 独立保留 Exception/KeyboardInterrupt，同阶段故障只记一次；
  drain 失败后不再重读该 drain，后续等待/授权终止仍有独立尝试。
- `:295-297` 只在入口收紧原 deadline/grace；remaining 无法取得时钟即不给该次
  操作剩余时间。初始时钟失败永久收紧为负无穷，不重新授予信号期限。
  两个等待循环各最多64次，未增加新的停止预算。
- `:298-331` 初始 wait、TERM、grace wait/drain、KILL、最终 wait/reap 相互隔离。
  非零信号仍经过内部 ownership 和实际 PGID/SID 核对；
  只有实际交付 KILL 才写 forced_kill=true。
- `:332-358` 的 group 观察、两个日志快照、两个流关闭、selector 和 wall 尾部
  分别尝试。终止和回收先于关闭；某一关闭失败不再截断后续独立尾部。
- `:359-362` 有本次新增错误或归属不确定即 stop124，后续清理成功不会抹去错误。
  第二次 stop 直接返回第一次结果，不重开期限或把124改成0。

先在禁止 Popen、killpg 不委托系统的环境执行作者原五聚焦方法，
其中 R1 直接覆盖13个 stop 内部子场景，而非只在 stop 返回之后中断。
另独立补测 initial clock、最终 wall、selector.get_map、stderr 快照、
wait lock release 的具体异常：最终 wait/reap、另一日志/流/selector 等适用尾部
均保留，raw0仅来自受控 wait status，stop 始终124。
初始时钟失败没有发送任何信号；先前测试的过期/撤销归属情形也保持拒绝。
没有发现一个实际注入点会重新跳过所有后续独立尾部。

这是固定 helper 的有限故障处理结论，不承诺在任意外部进程状态或资源不足时
一定完成清理；不能完成时仍保留未确认事实，不成为通过。
本轮没有用真实中断、异常死组长或孤儿来制造反例。

## R2：原始退出与 own reap 分离

`runtime_acceptance_supervisor.py:135-195`、`:364-367` 的修正闭合原 ECHILD 反例：

- `_last_wait_status` 只接受实际 waitid 或本 supervisor waitpid 的结果，
  不从 Popen.returncode 取原始事实。
- ECHILD、外部预填 returncode、wait lock 不可得、错误 child PID、
  已观察状态漂移都 sticky 撤销组信号 authority。
  UNKNOWN 保留 None，已有7或负信号退出保留原值。
- `_reap` 非阻塞取得实际 Popen wait lock，再对该 owned PID 调用
  waitpid(WNOHANG)；只有确切 PID/status、且未丢失归属时认证本方 reap，
  再写 Popen 的 bookkeeping。finally 释放 lock。
- `raw_exit` 不再使用 Popen.poll 的 ECHILD 合成0。
  已知退出与本方回收是两件事；计划校验器允许诚实失败中的已知退出/reaped=false，
  拒绝 wait_ownership_lost 下的 reaped=true 或 stop0。

作者 R2 方法实际使用真实 Popen 类的无进程对象及当前标准库 `_internal_poll`；
先证明该分支确会产生 fallback0，再证明新 supervisor 不调用它，
且后来显式触发 fallback0 也不能覆盖 None/7/-9。
独立追加：

- 外部提前填写 returncode=0，在无观察和先观察7/-9情况下均不能贡献 raw；
  不调用 waitid/waitpid 或授权组信号，原状态保持。
- owned waitpid 的0、7和信号-9精确转换；参数只为固定 owned PID/WNOHANG，
  认证 reap 后 release lock，并撤销不再需要的组信号锚点。
- 实际 lock 已被占用、waitpid 内 KeyboardInterrupt、返回其他 PID、
  WNOWAIT7 与 reap0不一致，均不认证成功。
  waitpid 中断后 lock 被释放；没有可用 raw 时不造0。

所有这些失败注入均禁止构造 Popen，没有真实外部 reap、异常死组长或无界后代。
记录对不可恢复/不确定情况保留失败，不从模型推出真实任意进程树安全。

## 精确身份与历史

开始时工作区干净，保留上一报告
`59408095a5cd8e17225aaf3c4cb042d22e11ef2b`。
只 cherry-pick 指定 aa2ec1d 为本地 `0570ea9`，无冲突；
没有合并 root、修改作者实现或回写原报告。

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/runtime_acceptance_plan.py` | 55771 | `445158e8939f3a25c9aababba138d0283e00d197dbd49f2ddc384608fdaa4fde` |
| `scripts/carla/runtime_acceptance_supervisor.py` | 18879 | `e9a5313ee8e8388fee28dbbba350d9a8128b7f0f63d237b9677995abc2a6a7c4` |
| `tests/test_carla_runtime_acceptance_plan.py` | 56734 | `4fbb39b37446997479d84888d03a035c72faa25449aa22fb71b5e07356fda236` |
| `docs/carla-runtime-acceptance-learning-20261205.md` | 40714 | `e97dd90f8f47d504f3fb6ff977dcb3902ddf4efa9afcbad83f4d4222e6a1a704` |

实际四文件与精确候选 `git diff --exit-code` 为0。
5940809、eff4853及42dfaac三份既有报告相对5940809均未改变。
作者保留的修正前2 methods、5失败子场景、0.011s、exit1仍是失败历史，
没有被本次或作者后续成功替换，也不计为本次独立执行。

## 实际命令与结果

先执行无进程阶段：

```sh
timeout 20s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-t9-tail-review-task773-no-process.py
```

脚本 SHA256
`a2f9efaba781940d02079970c0c90fe534b247d423fd2d95082f296bcf143ed1`。
**9 methods、0 skip、0 failure/error、0.550s、exit0**：
作者原五聚焦方法，加四个上述独立方法。所有 Popen 被禁止，
killpg 仅由 mock 记参数；没有向模型 PID 发送系统信号。

随后复用未修改的原进程观察脚本，只执行一次最终完整模块：

```sh
timeout 45s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-t9-p2-rereview-taskb486-process.py
```

脚本 SHA256仍为
`d5a33c53a4358f443065b8ea18be7e87c7e5c0775061322a90552445096f2dba`；
加载的是本次精确候选，不是旧26方法代码。
**28 methods、0 skip、0 failure/error、3.597s、exit0**。
与前面五方法重叠，不相加为37个独立产品方法。
作者的28/3.612s和此前26/22方法均未算作本次验证，也没有重复完整模块追通过。

观察器正常委托固定 Popen/stop，只允许固定当前 Python/runpy CPU child
及三个固定 CLI argv。非零组信号目标须为跟踪的实际 Popen，
且实际 PGID/SID 都等于该 PID，不使用 readiness 字段授权信号。

```text
Popen=16 = CPU13 + CLI3
unreaped_at_suite_end=[]
observer_reaped=[]
owned groups absent=13
nonzero signals verified owned=14
raw CPU exits=[0,0,0,0,0,0,0,0,7,-9,-9,0,0]
```

四个固定后代由仍存活的父方 waitpid，原记录如下：

| descendant PID | 原始 wait status |
| ---: | ---: |
| 1856998 | 15 |
| 1857000 | 15 |
| 1857002 | 15 |
| 1857246 | 0 |

前三项是组 TERM 的原始 status15，不写成正常 exit0；最后一项是自然有限退出。
全部16个直接 Popen 已回收、13组消失，观察器没有补回收。
exit7、crash -9、ignore-term -9/stop124等失败退出保持；日志截断和失败不被升级。
未执行旧真实 SIGSEGV 夹具或真实异常死组长/外部 reap 分支。

实际父 affinity=[0,1]，AS软硬1GiB、CPU软硬20s、core0、file16MiB，
外层wall45s；无进程阶段更紧为CPU10s/wall20s。
固定子仍受至多2CPU、AS1GiB、CPU5s、core0、fsize4MiB；
保留更紧继承值的测试通过。故障模型使用有限模拟时钟，不冒充真实耗时证据。

默认 `git show --format= --check aa2ec1d...` 退出0；
精确文件对比与既有报告保全检查退出0，新报告按默认暂存空白策略检查。

## 尚未知范围

原 R1/R2 对本次精确字节关闭，没有发现新的具体阻塞问题。
这不授予真实运行或自动集成：PLAN_ONLY、--execute无条件PAUSED、
RECORDED_REVIEW=None、CPU origin/kind隔离在最终模块中保持。
当前 CPython Popen/wait lock路径已有本机夹具覆盖，
没有将其推广成任意解释器/外部 reaper/任意服务器进程树的支持承诺。

本次只新增本报告；没有新增third_party/SDK/NuGet读取，
没有执行Docker/socket/.NET/UE/compiler/link/CARLA/RPC/driver/GPU、
网络安装或系统改变。14/41/82/38和原时间预算未扩展。
最终source/tool/ABI/DSO/ELF/data cohort、T7/T8、完整T9.1/T9.2及真实runtime仍OPEN；
root决定后续集成。
