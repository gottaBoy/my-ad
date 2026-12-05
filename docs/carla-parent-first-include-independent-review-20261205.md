# G 首 include 修正：协调者独立复核

日期：2026-12-05。审查者为协调者，未参与作者修正实现。
精确作者提交 `09cc2d3f21127f56eba74995e131394cd696ff00`，
主线以 `f5993ac` 合入。对该四文件窄改动未发现具体正确性问题。
该结论不关闭 T5 的最终实际编译/链接验收。

## 代码与实际补丁输出

审查了 checker、binary patch、回归和作者说明的完整 delta。
PSC 保留自己的 `PipelineStateCache.h` 在先，然后增加默认关闭宏与
guarded `DynamicRHI.h`。原父任务、shutdown、enabled `#error` 不变。
checker 在实际应用文本上检查首 include，新增回归会在 PSC/DynamicRHI.cpp
主头前插入 guarded `Foreign.h`，要求拒绝；范围仅为固定选定源码。

独立探针 `/tmp/carla-first-include-independent-review-20261205.py`
通过 `git show` 读取作者修正前后精确 checker/patch，
对两份私有三文件副本分别执行默认 `git apply --check`、`git apply`。
检查实际输出逐字节等于对应 proposal，另确认：

- DynamicRHI.h 与 DynamicRHI.cpp 的处理后完整字节前后相同。
- PSC 的完整变化严格等于一处预期 include 重排及其换行，没有其他 body 改动。
- 新 PSC 为 153451 B，SHA256
  `aeeb1cc3e0f139cc92ef2b006a7ed1b30ae6d6ac716782b25746e3e908d43e66`。
- 主目录 checker/patch 与作者提交字节相同，ORIGINAL 读取前后身份和内容相同。

探针 1 方法通过、无 skip，0.027 秒；只执行本机 git 和 Python，
没有执行 UE、预处理器、编译器或 Docker。

## 主目录组合验证

清除 loader/driver 注入变量后实际运行：

```text
python3 -B -m unittest -v \
  tests.test_carla_parent_admission_patch \
  tests.test_carla_ue_compute_context_source
Ran 16 tests in 14.414s
OK, 0 skipped
```

包含 G 七方法和 H 选定源码九方法，验证真实提案组合应用、默认分支、
启用阻断、首 include 负测及既有 native 片段。
native 方法继续使用既有两 affinity CPU、1 GiB AS、core 0 及
CPU/wall/file 限制；shim 编译不代表完整 UE TU 通过。
此结果与上面的独立探针分开记录，未重跑或更新历史完整兼容 454 项结论。
默认 `git diff --check` 通过。

## 执行输入与未验收项

合入后重算执行前记录中六份 E5 文件 SHA256，全部与冻结值一致。
E5 catalog 仍明确绑定旧 `866f4c4`，其已准备、已启动的副本没有应用本修正。
本次没有改动 ORIGINAL、已使用副本、catalog、receipt 或执行重试。

已有实际诊断的源码顺序问题已在主线修正，仍须冻结最终 G/T8/tool cohort、
准备新独立输入，并确认该版本实际 UE 编译/链接结果。
当前 E5 最终退出与 TU/PCH 证据尚未返回。
全引擎 include 规则、完整初始化/资源寿命、GPU/CARLA 运行不在本次通过范围内。
