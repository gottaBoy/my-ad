# Producer Lifetime：为什么有 Gate 还不够

日期：2026-12-04，America/New_York。C路证据已独立审查并合入，状态仍为
`PARTIAL`。它定位真实调用和退出的关系，没有新增可启用的bridge。

## 先看一次真实调用

```text
读取全局 GDynamicRHI 指针
    -> 调用该 C++ 对象的虚函数
    -> 读取对象成员 Gate，尝试准入
    -> 访问 Device / manager / layout / module
```

之前实现的Gate主要保护后半段。如果前两步与另一个线程的 `delete` 并发，
对象可能在读取Gate之前就已经失效。Gate控制状态用了共享指针，也只是延长
控制状态的寿命，不能自动延长包含它的RHI或Device对象。

因此，仍需要外部、稳定的“发布/删除保护”：调用方在读取原始对象指针前取得
保护，删除方遵守同一规则并等待已有调用完成。当前证据没有证明全部真实
调用方已经具备这项约束，也没有把这项机制实现成引擎API。

## 这次确认了什么

| 观察 | 可以得出的结论 | 仍不能推出 |
| --- | --- | --- |
| 已登记PSO调用先接收结果和检查，再发Pipeline完成事件 | 正常退出等待该事件时，存在明确的结果处理先后关系 | 所有新请求来源已经关闭 |
| precache线程池还检查IsDone/EnsureCompletion，并在退出时销毁池 | 这些已登记任务还有对应的完成同步 | 未来独立bridge worker已经join |
| 文件预编译batch可以先返回，实际创建稍后完成 | 不能把batch返回当作管线创建结束 | batch结束足以保护Device销毁 |
| 正常Launch/render/shader退出后进入RHIExit，再排空/flush/delete | 这条正常路径有具体源码顺序 | 所有直接RHI调用、插件或异常路径都受它保护 |
| render stop可重新start，无线程时还会提前返回 | stop delegate不能充当永久准入关闭 | 触发过一次stop就可以永久删除owner |

`Pipeline event` 是创建逻辑手动发出的事件，`task-parent event` 是任务框架
自己的完成事件；两者不是同一个东西。前者可以先于任务对象析构发生。

## 为什么不能在 RHIExit 开头直接关闭内部 Gate

假设父任务已经登记并入队，但还没有执行到Vulkan。退出时先退休内部Gate，
随后等待父任务完成；父任务开始执行时又因为Gate已关闭而被拒绝。
这遗漏了“已经接受的任务应如何排空”的协议。

后续实现需要区分两个决定：

1. 关闭新的父任务登记，已接受任务携带原来的许可继续执行和处理结果。
2. 等父任务排空后，再退休内部owner准入，等待真实worker结束，最后删除对象。

这只是本次定位出的实现要求，不能通过把两个状态改成同一个布尔值实现。
直接析构、部分初始化、返回引用的最终释放和应用/插件请求仍有额外条件。

## 文件与验证

| 文件 | 如何产生、有什么用 |
| --- | --- |
| [证据JSON](../config/carla/producer-lifetime-evidence-20261204.json) | 定点阅读22份真实源码后记录文件hash、83个区间、15条路径和10个完成/退出关系 |
| [只读校验器](../scripts/carla/check_producer_lifetime_evidence.py) | 复用已有no-follow读取工具，核对固定结构、源码身份及区间；没有执行引擎或任意命令 |
| [测试](../tests/test_carla_producer_lifetime_evidence.py) | 用临时假源码检查错hash、缺失关系、symlink、输入漂移和夸大覆盖等20项负测/正测 |
| [完整报告](carla-producer-lifetime-integration-20261204.md) | 保存具体函数与行号、来源范围、实际读取量、结果和7项未决条件 |

```bash
make carla-producer-lifetime-check
make test-carla-producer-lifetime
```

本轮主工作区实际执行：校验器返回 `PRODUCER_LIFETIME_EVIDENCE_VERIFIED`，
核对22份源码、1710614字节、83区间、15路径和10个关系；20项测试通过、
无skip。成功JSON同时保留 `coverage=PARTIAL`、
`full_program_producer_coverage=false` 和全部runtime/profile false。

这些数字描述收据覆盖范围。校验器没有自动分析C++调用图，也没有证明报告
中的每个语义结论；独立review另行核对了关键调用与退出顺序。学习时要同时
读结论和未决项，不能只看到VERIFIED就认为全程序并发安全。
