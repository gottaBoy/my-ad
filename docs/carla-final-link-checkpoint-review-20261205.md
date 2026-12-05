# T7 检查点协调审查

日期：2026-12-05。本记录只审查作者检查点 `e667666` 的私有 bootstrap、
final-link helper 以及 task/runner 的相关接合段。T7 尚在作者分支继续实现，
没有合入或改变当前 E5 的执行文件。本记录不是完整独立审查结论。

## P2：失败保留遗漏私有工具占用

`scripts/carla/ue_final_link_evidence.py` 的 `Context.budget()` 将
`selected`、`link`、`private-ubt` 三个派生目录计入共享预算。
但同文件 `preserve_partial()` 只计算 selected 占用，
然后用剩余额度保留 link 产物，没有扣除 private-ubt。
因此链接因共享预算超限失败时，清理后仍可留下超过共享总上限的文件。
这是失败保留的限额缺口，没有证明 LINK_PASS 被误授予。

精确检查点的小型确定性复现：

| 输入 | 测试大小 |
| --- | ---: |
| 总 DERIVED_BYTES | 1024 B |
| MAX_JSON | 32 B |
| `selected/compile.o` | 100 B |
| `private-ubt/generated.dll` | 800 B |
| `link/final.elf` | 400 B |
| `link/exit.json` | 31 B |

调用真实 `Context.budget()` 会拒绝超限；随后真实 `preserve_partial()`
保留了完整 400 B link 产物与 800 B 私有工具，合计仍为 **1331 B > 1024 B**。
原始退出 JSON 保持完整，问题不是此前 E3 的退出记录被截断。

复现脚本 `/tmp/carla-t7-shared-budget-review.py` 通过 `git show e667666`
读取精确 helper 字节，使用主目录既有 no-follow I/O，临时目录全部私有；
仅缩小预算常量，实际清理和预算函数未替换：

```text
env PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S \
  /tmp/carla-t7-shared-budget-review.py
Ran 1 test in 0.001s
OK
REPRO: retained 1331 > 1024 bytes after link cleanup; private tool contribution was omitted
```

该方法通过的条件是成功重现当前错误行为，不是修正回归通过。
没有执行编译器、链接器、Docker 或实际 UE。

## 修正任务与范围

已向 T7 作者发送 `msg_aa8eb017fd5d`：
修正同一共享总量的失败清理，补 private/selected/link 联合耗尽和 raw exit 回归。
同时核对两个相关失败出口：

- bootstrap 检测 generated 输出超限后，不能只写 incomplete 而保留无界大产物；
- E3 在私有工具预算 wrapper 下失败时，原 selected-only 清理不能被当成三目录
  总预算已经恢复的证明。

要求所有子进程已经收回，再统一处理固定派生目录，
先保留原始退出和必要元数据，再处理可截断的未验收 bulk；
已验收的私有工具 provenance 不应在后续失败清理中无记录地改变。
必要元数据本身无法容纳时显式报告 retention incomplete，
不能同时声称“全部保留”和“总预算满足”。
不得扩大 16 GiB、改动正在执行的 E5 或通过通用目录清理 CLI 绕过固定范围。
如果需要 E3 API 变化，作者先报告具体接口，不直接修改其冻结版本。

T7 的 168 项作者组合结果是此发现之前的覆盖，不能关闭该新复现。
作者修正、聚焦回归和后续独立审查均待交付。

## 其他检查及边界

本次读了精确 private helper、final-link helper 和 task/runner 的定向接合段，
尚未完成所有 T7 代码、最新 metadata HEAD/closure 模块的独立审查。
私有工具当前拒绝不完整 offline package/source 闭包，真实构建与链接尚未运行。
T8 资源引用代码仍在并行实现，最终 cohort 尚未冻结。
E5 的旧 NoLink 输入与脚本身份不变。
