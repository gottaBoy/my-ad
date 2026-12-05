# 首次固定元数据采集执行前记录

日期：2026-12-05，协调者本机。代码审查已完成，本记录将一次固定小样本采集
作为用户已授权本地能力补齐工作中的下一步；不解除GPU/CARLA暂停。
提交本记录和集成接线之后执行一次，未知语义/失败/超限不自动重试或扩大范围。

## 已满足的代码前提

最终metadata作者 `8876d30` 已以 `6c3c2ed` 合入；
[最终复审](carla-private-ubt-metadata-final-leaf-rereview-20261206.md)
以 `9734c3e` 合入，原final叶P2关闭，无新具体发现。
文件名20261206来自reviewer Asia/Tokyo时区，当前本机日期仍为2026-12-05。
raw绑定、原deadline、无写入reparse、no-replace、candidate/final身份、
close尾部和MAX_JSON限额等前序发现均按各自精确版本保留闭环。

主目录实际 `make test-carla-build-pipeline` 一次460方法通过、无skip、130.733秒，
含准备/旧profile/诊断/E3/link/private/修正及新metadata/design十个模块。
新默认计划入口实际PLAN_ONLY；没有因此连接Docker或创建attempt。
当前源码相关精确身份：

| 固定输入 | Bytes | SHA256 |
| --- | ---: | --- |
| inventory_private_ubt_metadata.py | 40264 | `691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d` |
| run_isolated_baseline.py | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| isolated_build_task.py | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |
| ue_private_link_ubt.py | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |
| frozen asset union JSON | 824466 | `35ad8f17e6367c4c482382e0f7ddaeae1624ee811504345ad511de733ac7e082` |

只登记上述新runner/task诊断pair，历史pair保持。
源码/旧catalog/E5的历史证据不重写，也不把已用副本认证为fresh。

## 一次实际动作

在主工作区运行：

```sh
env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD \
  -u UE_SDKS_ROOT PYTHONDONTWRITEBYTECODE=1 \
  python3 -I -B -S scripts/carla/inventory_private_ubt_metadata.py --capture
```

entry自己产生新的UTC/UUID attempt，不复用刚才PLAN_ONLY输出中的随机计划名。
固定根为 `artifacts/carla-private-ubt-metadata`，新私有leaf mode0700。
仅使用已缓存image
`sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064`；
不pull/安装/更新镜像。

固定容器runc、linux/arm64、uid:gid1000:1000、cwd `/`、readonly、
network/ipc none、private cgroup、cap-drop ALL、no-new-privileges、
无bind/tmpfs/device、restart no。声明命令是 `/usr/bin/env -i /usr/bin/true`，
但容器从不start/run/exec。创建限额仍为2CPU、32GiB memory/memory-swap、
pids512、core0、fsize2TiB；没有运行中的容器进程。

唯一操作集合是7次固定控制命令、14次索引cp、82次索引父目录HEAD：
固定image inspect、fresh create、4次owned inspect和ordinary full-ID rm。
清理前重新验证完整owned身份/config/零mounts/created/从未启动/Pid0/RestartCount0；
不确定则保留INCOMPLETE及已知ID，不使用stop/kill/force或触碰其他容器。

## 原有边界

同一120秒覆盖setup/控制/HEAD/copy/最终验证/清理，失败报告不续开成功验证。
14文件每份最多64KiB、合计最多1MiB；共享raw160MiB、metadata16MiB、
payload128MiB、16384项、PAX64KiB，control流各最多4MiB。
沿用disk reserve256GiB/growth64GiB与采样/报告headroom、总hash/文件等原有限额。
初次实际attempt文件系统、Docker/HEAD语义和文件存在性尚未证明，失败就是结果。

不读取NuGet.Config内容、SDK seeds或246-member候选集合；
不求值XML、不运行dotnet/MSBuild/UBT/UHT/compiler/linker/server或生成目标。
没有UE大副本，没有driver/GPU或系统配置修改。
执行前只读观察调用uid:gid为1000:1000，artifacts所在文件系统available
773337796608 B，大于274877906944 B预留；这个快照不代替entry执行时的持续监测。

## 结果如何判定

保存实际CLI退出、attempt路径、inventory-result/failure marker、raw控制/copy/HEAD、
源identity、清理和disk监测，按实际字段归档。
任何failure marker/调用INCOMPLETE都否决成功，不能只读final JSON的内部status。
成功的最高含义是 `METADATA_INVENTORY_CAPTURED_UNEVALUATED`：
固定文件在该镜像中可取得并完成独立复验，不是source/SDK/package完整闭包、
私有DLL、UE链接或CARLA功能成功。
不支持daemon/文件系统或清理未确认时记录具体差异，不即时放宽策略或重跑。

## 本次已执行后的结果入口

本记录在 `6643368` 提交并推送后执行了一次，实际CLI exit1/INCOMPLETE。
首个HEAD遇到未审查的Docker29.2.1/API1.53响应声明；复制0文件，容器从未启动且已移除。
没有重试或改策略，详见[完整实际结果](carla-metadata-capture-result-20261205.md)。
以上执行前边界保留，不回写为已成功通过。
