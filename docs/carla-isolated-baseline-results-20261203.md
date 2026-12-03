# 隔离编译基线实施记录

日期：2026-12-03。当前阶段是准备输入与编译入口，不是 CARLA runtime 验收。
GPU、生成的 UE/CARLA executable 均未运行。

## 已交付与学习入口

准备实现 `89daca8` 已以 `d3b06a2` 合入主分支。实现 agent 报告 28 项
小型临时 Git/真实复制测试通过；协调者未将这个数量表述为主工作区重跑。
独立代码审查已安排，实际大目录复制尚未执行。

| 命令 | 产生什么 | 有什么用 |
| --- | --- | --- |
| `make carla-isolated-prepare` | 在终端打印只读扫描/计划 JSON | 核对路径、缓存依赖及资源预算，不创建源码副本 |
| `make carla-isolated-prepare-execute` | 新建独立副本、清单和准备回执 | 为后续编译提供与原始文件分离的输入；当前待审查和预检通过 |
| `make test-carla-isolated-prepare` | 临时小目录中的测试结果 | 验证复制和拒绝错误输入的行为，不代表实际 UE 已构建 |

文件结构与英文关键词解释见[准备用法](carla-isolated-preparation.md)；
资源及路径限制见[构建契约](carla-isolated-build-contract.md)。
本次仅用 `make -n` 核对上述 Make 入口展开的命令，未通过它们触发复制。

## 第一次真实只读预检

实际执行：

```sh
python3 -B scripts/carla/prepare_isolated_baseline.py > artifacts/carla-isolated-baseline-20261203/preparation-plan.json
```

返回码为 1，状态 `ISOLATED_BASELINE_PREPARE_FAILED`，阶段 `selected-scan`。
原因是 `Unreal/CarlaUnreal/Plugins/CarlaTools/Definitions.def` 指向
`/artifacts/carla/cmake-ue-arm64/Unreal/Definitions.def`，尚未列入精确映射。
协调者随后只读核对：CarlaTools 的四个 `.def` 链接都指向已经选定的同名
缓存文件，其 `CarlaTools.Build.cs` 也会读取这四个文件。

这次运行没有 `--execute`，未创建 snapshot、容器或编译产物。JSON 中的
`run_dir` 是计划路径，空清单描述符是占位值；`selection` 中零值不是已扫描
完整目录后得出的总大小。所有 verification=false 表示未完成保全验证，
不表示已经发现原始文件被修改。

生成回执保留在上述本地 artifacts 路径，完整 SHA256：
`21d4288172661ee79f1e4183038afca413cede6be214174f39f6c240646ccb48`。
该文件属于本地运行产物，不纳入 Git；本学习记录保存命令、结论和摘要。

已向原准备 agent 发送修正：精确增加 CarlaTools 四个映射及回归测试，
不扩大到任意插件或放开外部链接。下一次预检保存新文件，不覆盖这次记录。
