# G 提案的首个 include 修正候选

日期：2026-12-05，本机实际目录
`/home/my/orca/workspaces/my-ad/carla-ue-compute-context`。
这是协调者转交的 E5 首条具体诊断的隔离修正，不表示 E5 已失败或 T5 已完成。
没有修改 ORIGINAL、E5 输入/执行文件、snapshot、receipt 或最终 catalog，
也没有重新执行 UE 编译。

## 原因与改动

UBT 的 first-include metadata 读取文本，不按宏展开。
旧 G patch 在 `PipelineStateCache.cpp` 的主头文件之前插入了条件
`#include "DynamicRHI.h"`；即使宏为 0，也会触发所报告的诊断。
现在保留 `#include "PipelineStateCache.h"` 在先，再插入默认 0 宏与条件依赖。
原来的 enabled `#error`、父 Permit 和 shutdown 协议均未改变。

`check_parent_admission_patch.py::check_first_include` 检查实际应用后的文本，
不通过预处理规避条件 include。新测试把条件 `Foreign.h` 插入实际 PSC 和
DynamicRHI.cpp 的主头之前，要求检查失败。其余选定 C++ 文件也检查了：
DynamicRHI.cpp 首个 include 为 DynamicRHI.h；VulkanRHI.cpp、
VulkanDevice.cpp、VulkanPipeline.cpp、VulkanShaders.cpp 均保持原来的
VulkanRHIPrivate.h 在先，H/resource 提案没有在它们之前插入依赖。
这个固定范围检查不能代表全引擎 include 规则或完整编译通过。

只机械再生 G artifact 的 PSC compact delta，其余两个 section 字节未变。
在小型临时副本使用默认 `git apply --check` / `git apply`，不使用
`--binary`、whitespace 排除或更改策略。应用结果与 checker 的完整 proposal
字节相同，默认关闭分支的 token 与原始三文件相同。

## 实际验证

```text
python3 -B -m unittest -v tests.test_carla_parent_admission_patch
Ran 7 tests in 1.891s, OK, 0 skipped
git diff --check
PASS
```

测试继续使用既有 bounded native helper：最多 2 affinity CPU、AS 1 GiB、
core 0；compile wall/CPU/file 45s/35s/64 MiB，run 10s/5s/4 MiB。
选定片段的 host GCC flags 为
`-std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread
-fno-exceptions -fno-rtti -Wno-unused-parameter`。
enabled guard 测试加 `-fsyntax-only`，预期无条件 `#error`，不是 UE TU 预处理。

首次再生遗漏 binary section 的 `---/+++` 标签，CLI 测试失败；其余六方法通过。
默认 whitespace 检查另发现 binary 末尾空行；修正为原 artifact 的结尾注释后，
上述七方法和默认 whitespace 检查全通过。没有把失败运行记作通过。

## 冻结身份

SHA256：

| 文件 | 字节 | SHA256 |
| --- | ---: | --- |
| G patch | 9388 | `2673940f291f5622f31dd0809b7fa315c5cd5721c5228cb71c52acf738c7c737` |
| G checker | 22892 | `cf157216e3be23803c319a46c02fbe2d7158f9c20312d2c429c4aa7c1229754d` |
| G patch tests | 17566 | `b407b12e4252218b0b8ff2831ba45456bb1bde11c2c717d0b2feef8dd5646a79` |
| treated DynamicRHI.h | 69443 | `7900e6cb299b09885c3e712396fb4c9f2ae2d92f542cb4c0f0be5e7a6bceab52` |
| treated DynamicRHI.cpp | 36481 | `2fa2436c2d3cdf5aff6a98813ca00b1a7d7c71102e136de3d89bd8f5b6a1e609` |
| treated PipelineStateCache.cpp | 153451 | `aeeb1cc3e0f139cc92ef2b006a7ed1b30ae6d6ac716782b25746e3e908d43e66` |

三份 ORIGINAL 共 251903 B，身份仍由 G checker 的原 SHA 校验，临时应用前后不变。
读取其他选定 C++ 文件使用已有临时源副本，没有扩大引擎扫描范围。
保持 UNAPPLIED / UNBUILT / bridge NOT_IMPLEMENTED；
profile、engine runtime、GPU、CARLA/product flags 全 false，TSAN NOT_RUN。
协调者仍须冻结新 cohort，并对同一输入进行实际编译/链接验收。
