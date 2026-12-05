# Metadata final 叶节点修正独立复审

日期：2026-12-06，Asia/Tokyo。位置：this machine (local)，用户指定的
DGX Spark 工作区。精确修正：
`8876d30b610cd11906ce76181e5e14f0f0ab0b85`，父提交 `7ae79ab`。

## 结论

[04fe11b 的 final 叶节点 P2](carla-private-ubt-metadata-close-tail-rereview-20261205.md)
对该精确修正关闭，未发现新的具体正确性问题或接受旁路。
这只完成本次窄代码复审，不认证真实 capture、实际 attempt 文件系统支持、
whole T7.5/source-SDK-package closure、private DLL 或最终链接。
由 root 决定后续精确版本集成、冻结和实际采集。

先前 marker/deadline、raw 绑定、no-replace、candidate 身份与 inspection
JSON 限额的闭环保持；所有前序独立报告原字节未改。

## 三行修正

`scripts/carla/inventory_private_ubt_metadata.py:594` 到 `:596` 在正常
candidate context 已关闭后，通过同一 held parent FD 对固定
`inventory-result.json` 做 `follow_symlinks=False` 的 stat，比较既有
`_candidate_state(linked)` 与 context 内保存的 `published` 状态。

该状态实际包含：

```text
dev, ino, mode（含文件类型）, uid, gid, size, nlink, mtime_ns, ctime_ns
```

因此不是 inode-only 检查。缺失 final、symlink、替换 inode 或其他状态漂移
通过原 `OSError/ValueError` 分支变为 INCOMPLETE，沿用固定 exclusive failure
记录，不覆盖或跟随 foreign final，不改变原子 no-replace publisher。

检查仍位于已有 after-close parent pins/同一目录 FD、pending/failure absence
之后、原 deadline 核对与成功 return 之前。没有新正文读取/hash、路径、
API、报告 inode、capture/hash/I/O/time allowance。close-uncertain 的内存
失败路径原字节未变；不能仅看 candidate-looking final 的 CAPTURED 字段
接受一次调用。

这些是有限阶段内的实际观察，不是原子时钟、崩溃持久化或对无限并发命名空间
变化的保证。本修正没有扩大这个既有声明。

## 独立原触发与邻近案例

额外直接命令重建实际完整入口；协议 transport 由既有 fixture 替代，
匿名 candidate、固定 link、close 和临时文件操作均实际执行。
wrapper 先正常关闭 candidate，再同步注入一次变更：

| 案例 | 结果 |
| --- | --- |
| 原普通 foreign JSON 替换 final | INCOMPLETE，foreign 字节、inode 及注入后的完整状态保持 |
| 原 final 改为指向 foreign JSON 的 symlink | INCOMPLETE，symlink 状态、目标字节和完整状态保持 |
| 同 inode 仅修改 mode 为 0640 | INCOMPLETE，inode不变；注入后的 mode/完整状态保持 |

symlink 案例实际观察到 leaf inode 复用了原 candidate 的 inode 数值，
仍因完整 type/mode 等状态不同被拒绝。同 inode mode 案例进一步确认
修正没有退化为只比较 dev/ino。

三个案例均保持 cleaned=true、14 个记录的 raw copy 退出均为 0；
`publication_failure_path=inventory-result.failure.json`，该 marker JSON
与返回结果一致，且只留下两个固定报告名称。没有第三份报告、覆盖 foreign
证据、重新授权复制或续开时间预算。

直接诊断实际3案例、6.225秒、exit0；不是三个新增 unittest 方法，
不与下面套件或作者运行累加。

## 聚焦测试

本 reviewer 对最终精确字节实际运行：
**24 方法，0 skip、0 failure、0 error，42.286 秒，exit0**。
没有使用作者的 41.385 秒作为自己的证据，也不将作者重叠的5方法结果相加。

选择覆盖全部16项 publication/accounting 方法，以及原 raw 重封/split/
source-deadline 触发、两个 PLAN_ONLY 入口、fresh/never-started 身份拒绝、
原 deadline 不续期和未变 capture 正例。实际正常发布、旧 close-tail
marker/clock121 拒绝、post-link、no-replace、unsupported 和显式 inspection
MAX_JSON 上限均在该选择内。未重复完整69/178或旧 exit137套件。

```sh
timeout 90s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c 'import json,os,resource,sys,time,unittest;os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,ceiling in ((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,60),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind);bound=min([ceiling]+[value for value in(soft,hard)if value!=resource.RLIM_INFINITY]);resource.setrlimit(kind,(bound,bound))
sys.path.insert(0,"tests");prefix="test_carla_private_ubt_metadata_inventory.";names=[prefix+"MetadataPublicationTests",prefix+"MetadataReviewRegressionTests.test_resealed_different_raw_payload_is_rejected_by_actual_helper",prefix+"MetadataReviewRegressionTests.test_retained_and_parser_split_fails_complete_entry_after_cleanup",prefix+"MetadataReviewRegressionTests.test_original_deadline_expires_during_final_source_seals_after_successful_cleanup",prefix+"MetadataInventoryTests.test_default_plan_has_no_transport_snapshot_or_filesystem_side_effect",prefix+"MetadataInventoryTests.test_no_argument_entrypoint_prints_plan_without_capture",prefix+"MetadataInventoryTests.test_previously_started_running_and_identity_drift_never_remove",prefix+"MetadataInventoryTests.test_single_deadline_cannot_be_renewed_for_copy_or_cleanup",prefix+"MetadataInventoryTests.test_capture_reuses_real_collectors_and_seals_original_streams_without_start"];suite=unittest.defaultTestLoader.loadTestsFromNames(names);print(json.dumps({"planned_methods":suite.countTestCases(),"names":names,"affinity":sorted(os.sched_getaffinity(0)),"limits":{str(k):resource.getrlimit(k)for k in(resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)}}),flush=True);started=time.monotonic();r=unittest.TextTestRunner(verbosity=1).run(suite);print(json.dumps({"actual_methods":r.testsRun,"skips":len(r.skipped),"failures":len(r.failures),"errors":len(r.errors),"elapsed_seconds":round(time.monotonic()-started,3)}),flush=True);sys.exit(not r.wasSuccessful())'
```

实际 affinity `[0,1]`，AS1GiB、CPU60s、core0、file16MiB，
并对继承 soft/hard 取更紧值。额外直接诊断使用 wall35s/CPU20s，
相同 affinity/AS/core/file 和继承规则。外层进程均已退出，没有真实工具进程。
这次选择不重跑未变的 subprocess transport 整模块，既有子进程限制未改变。

以下为直接复现的关键正文；应在上述有界运行包装内执行：

```python
import json, os, pathlib, sys
from unittest import mock
sys.path.insert(0, "tests")
import test_carla_private_ubt_metadata_inventory as f
entry = f.entry

for mode in ("regular", "symlink", "same-inode-mode"):
    c = f.MetadataInventoryTests(
        "test_capture_reuses_real_collectors_and_seals_original_streams_without_start")
    c.setUp()
    opened, closed, state = os.open, os.close, {}
    foreign = c.base / "foreign.json"
    data = b'{"status":"FOREIGN_UNVERIFIED"}\n'
    foreign.write_bytes(data)
    foreign_original = entry._candidate_state(foreign.stat())
    def opening(path, flags, *args, **kwargs):
        fd = opened(path, flags, *args, **kwargs)
        if flags & os.O_TMPFILE == os.O_TMPFILE:
            state.update(fd=fd, parent=kwargs["dir_fd"])
        return fd
    def closing(fd):
        if fd == state.get("fd") and not state.get("injected"):
            state["injected"] = True
            state["candidate_inode"] = os.fstat(fd).st_ino
            closed(fd)
            if mode == "regular":
                os.replace(foreign, "inventory-result.json", dst_dir_fd=state["parent"])
            elif mode == "symlink":
                os.unlink("inventory-result.json", dir_fd=state["parent"])
                os.symlink(foreign, "inventory-result.json", dir_fd=state["parent"])
            else:
                os.chmod("inventory-result.json", 0o640, dir_fd=state["parent"],
                         follow_symlinks=False)
            state["leaf"] = entry._candidate_state(os.stat(
                "inventory-result.json", dir_fd=state["parent"], follow_symlinks=False))
            return
        return closed(fd)
    try:
        with c.protocol(), mock.patch.object(os, "open", new=opening), \
                mock.patch.object(os, "close", new=closing):
            result = entry.execute()
        attempt = pathlib.Path(result["attempt_dir"])
        final = attempt / "inventory-result.json"
        marker = attempt / "inventory-result.failure.json"
        assert result["status"] == "METADATA_INVENTORY_INCOMPLETE"
        assert result["cleaned"] is True
        assert entry._candidate_state(final.lstat()) == state["leaf"]
        assert json.loads(marker.read_bytes()) == result
        assert len(list(attempt.glob("inventory-result*"))) == 2
        assert len(c.copies) == 14
        assert all(row["raw_returncode"] == 0 for row in result["extraction"]["copies"])
        if mode in ("regular", "symlink"):
            assert final.read_bytes() == data
            assert final.stat().st_ino == foreign_original[1]
        if mode == "symlink":
            assert final.is_symlink()
            assert entry._candidate_state(foreign.stat()) == foreign_original
        if mode == "same-inode-mode":
            assert final.stat().st_ino == state["candidate_inode"]
            assert final.stat().st_mode & 0o777 == 0o640
    finally:
        c.doCleanups()
```

replace/unlink/chmod 等均为小型 fixture 的单次漂移注入，不是新增生产操作。
实际临时文件正例只证明该测试文件系统的匿名发布语义，不能证明未来 attempt
文件系统已经支持或实际 metadata 已可用。

## 来源、保全与余项

复用原干净 `carla-isolated-review`，将精确候选 merge 到 reviewer 分支；
本地 merge 为 `59975446a5c8bac959a32ec15479ca983469cbee`。
三份作者文件与提交逐字节一致；runner/task/private helper 未改，
四份前序独立报告原字节均保持。本次只新增本中文报告，不改 root/作者生产
代码、publisher、budget、registry/catalog/ORIGINAL/E5或已使用副本。

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| entry | 40264 | `691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d` |
| inventory tests | 65777 | `b5bad3f0c2e0950d66392dc1f431bcc74d02c772ce7407ab583bb3e33723a8e1` |
| runner，未改 | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| task，未改 | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |

候选默认 Git whitespace 检查通过，独立报告另做默认 diff/commit 检查。
旧15方法 exit137保持 INCOMPLETE、原因未知，不重跑、不归因 OOM。
没有实际 Docker/socket/SDK/NuGet/.NET/UE/compiler/runtime/GPU或系统动作，
没有 broad scan。当前14/41/82、原有资源限额及不授权第39次调用保持；
whole T7.5/closure/private DLL/link仍未验收。
