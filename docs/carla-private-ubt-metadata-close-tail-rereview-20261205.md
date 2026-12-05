# Metadata 正常关闭尾部窄修正独立复审

日期：2026-12-05，Asia/Tokyo。位置：this machine (local)，用户指定的本地
DGX Spark 工作区。精确对象：
`7ae79ab79c14ab9ff00d024a65d6ae44b6e3af32`，父候选 `1f2ee31`。
本次审查只针对六行生产修正及对应测试/报告，没有修改生产代码或根 main。

## 发现

### P2：正常 close 后没有再次绑定实际 final 叶节点

位置：
`scripts/carla/inventory_private_ubt_metadata.py:581` 到 `:595`。
final 的 no-follow 身份比较在 candidate context 内完成（`:582` 到 `:584`）。
六行新增检查（`:589` 到 `:594`）在正常 close 后核对 parent pins/同一目录 FD、
pending/failure absence 和 deadline，却没有重新核对 final 自身。

按任务要求，用同一个同步正常-close 尾部重建了两个具体触发。wrapper 先真正
close candidate，再一次性替换固定 final；没有改变 parent/pending/failure
或 clock，没有后台无界变更：

| 固定 close 尾部动作 | 实际完整入口结果 |
| --- | --- |
| 以另一份预先创建的小型普通 JSON 原子替换 final | 返回 CAPTURED_UNEVALUATED、`errors=[]`、cleaned=true；durable final 为 FOREIGN_UNVERIFIED，inode 是 foreign 普通文件 |
| 移除 fixture 的已发布 final，再建立指向小型 foreign JSON 的 symlink | 同样返回 CAPTURED_UNEVALUATED、无错误、cleaned=true；final 是 symlink，durable 内容为 FOREIGN_UNVERIFIED，failure marker 不存在 |

两例都运行实际完整 collector/验证入口、实际 Linux 匿名 candidate/链接/close，
仅协议 transport 与上述同步尾部动作由 fixture 控制。14 次记录的 copy raw
退出均为 0，原 cleanup 事实仍为 true。foreign JSON 的字节/inode未被入口改写。
symlink 例中 leaf inode 可能被文件系统复用，因此只比较 inode 也不够；
已保存的完整 `_candidate_state(published)` 包含 type/mode/owner/size/nlink/
mtime/ctime，适合沿用现有比较。

最小修正：在新增 after-close 检查段，对固定 `inventory-result.json`
执行同一 held parent FD 下的 no-follow stat，与 context 内已经验证的
`published` 状态比较；类型、完整身份或元数据不同均拒绝成功，沿用现有
exclusive failure-facts 分支，不覆盖/跟随/删除 foreign final 或目标。
不需要重读完整正文、增加路径/API/报告目标或任何新 deadline/hash allowance。

这不是在 return 后任意改变命名空间的原子防御要求，而是同一个已纳入修正的
同步正常-close 阶段，实际 final 已被换掉后入口仍接受。普通有界核对不承诺
阻止最后一次观察之后的无界外部变更；本复现没有作此要求。

因此原两个 close-tail 触发关闭，但最终 publication acceptance gate 因
这个更窄的 final-identity P2 仍开放，实际采集应继续等待精确修正与定向复核。

## 原 P2 闭环及保留事实

在同一条直接诊断命令中重建了原报告
[dca4da0](carla-private-ubt-metadata-publication-final-review-20261205.md)
的两个原始触发：

- marker 在实际 close 后引入：现在返回 INCOMPLETE。已有 marker 的精确字节
  和 inode保持，`publication_failure_path=null`，两固定目标冲突只保留内存
  失败事实；没有第三份报告。cleaned=true，14 个 raw copy 退出仍全为 0。
- 实际 close 后 clock121、原 deadline120：现在返回 INCOMPLETE。已有 final
  保留，固定 failure marker 的 JSON 与返回失败结果一致；只有两份报告，
  cleaned=true 和 raw-zero 事实保持，没有续预算。

原始 raw/copy 绑定、source-seals deadline、真实 no-replace、命名 pending/
candidate 替换、P3 inspection MAX_JSON 配置等历史修正不回退。
当前聚焦套件覆盖这些关联触发及正常正例、post-link error/deadline、unsupported
操作和固定清理边界，不把旧报告当作本次测试执行。

另一次独立 close-uncertain 诊断先真正 close candidate，再注入 EINTR：
入口返回 INCOMPLETE，CLI exit1，保留 close-uncertain 原因、cleaned=true 和
raw-zero；仅已有 final，没有第三 inode或强行失败文件分配。
它仍是保守的内存失败路径，不等于正常 close 后的成功；按照已有契约不能只看
candidate-looking final 内部 CAPTURED 字段接受采集。

## 实际测试与命令

最终精确 revision 的一次聚焦组合：
**22 方法，0 skip、0 failure、0 error，43.444 秒，exit0**。
不是引用作者的 37.892 秒；没有盲跑完整69/178，也没有重跑旧 exit137 套件。

```sh
timeout 90s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c 'import json,os,resource,sys,time,unittest;os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,ceiling in ((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,60),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind);bound=min([ceiling]+[value for value in(soft,hard)if value!=resource.RLIM_INFINITY]);resource.setrlimit(kind,(bound,bound))
sys.path.insert(0,"tests");prefix="test_carla_private_ubt_metadata_inventory.";names=[prefix+"MetadataPublicationTests",prefix+"MetadataReviewRegressionTests.test_resealed_different_raw_payload_is_rejected_by_actual_helper",prefix+"MetadataReviewRegressionTests.test_retained_and_parser_split_fails_complete_entry_after_cleanup",prefix+"MetadataReviewRegressionTests.test_original_deadline_expires_during_final_source_seals_after_successful_cleanup",prefix+"MetadataInventoryTests.test_default_plan_has_no_transport_snapshot_or_filesystem_side_effect",prefix+"MetadataInventoryTests.test_no_argument_entrypoint_prints_plan_without_capture",prefix+"MetadataInventoryTests.test_previously_started_running_and_identity_drift_never_remove",prefix+"MetadataInventoryTests.test_single_deadline_cannot_be_renewed_for_copy_or_cleanup",prefix+"MetadataInventoryTests.test_capture_reuses_real_collectors_and_seals_original_streams_without_start"];suite=unittest.defaultTestLoader.loadTestsFromNames(names);print(json.dumps({"planned_methods":suite.countTestCases(),"names":names,"affinity":sorted(os.sched_getaffinity(0)),"limits":{str(k):resource.getrlimit(k)for k in(resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)}}),flush=True);started=time.monotonic();r=unittest.TextTestRunner(verbosity=1).run(suite);print(json.dumps({"actual_methods":r.testsRun,"skips":len(r.skipped),"failures":len(r.failures),"errors":len(r.errors),"elapsed_seconds":round(time.monotonic()-started,3)}),flush=True);sys.exit(not r.wasSuccessful())'
```

实际 affinity `[0,1]`、AS1GiB、CPU60s、core0、file16MiB，并取继承
soft/hard 中更紧的值。测试仅为既有 Python/临时文件协议，不运行真实工具。
这次选择没有重跑未变的 subprocess transport 整套；没有子进程遗留的报告。

额外直接命令使用 wall40s/CPU25s、相同 affinity/AS/core/file 和继承规则，
实际4个案例、9.084秒、exit0：前两个验证原拒绝条件，后两个证明新缺口。
它们不是四个 unittest 方法，也不能算作新问题已修正通过。
以下是重建新增触发的关键正文；原两个 marker/deadline 分支仅将同一
`closing()` 尾部改为写固定 marker 或 `c.clock=121.0`，已分别验证拒绝。

```python
import json, os, pathlib, sys
from unittest import mock
sys.path.insert(0, "tests")
import test_carla_private_ubt_metadata_inventory as f
entry = f.entry

for mode in ("regular", "symlink"):
    c = f.MetadataInventoryTests(
        "test_capture_reuses_real_collectors_and_seals_original_streams_without_start")
    c.setUp()
    opened, closed, state = os.open, os.close, {}
    foreign = c.base / "foreign.json"
    data = b'{"status":"FOREIGN_UNVERIFIED"}\n'
    foreign.write_bytes(data)
    foreign_inode = foreign.stat().st_ino
    def opening(path, flags, *args, **kwargs):
        fd = opened(path, flags, *args, **kwargs)
        if flags & os.O_TMPFILE == os.O_TMPFILE:
            state.update(fd=fd, parent=kwargs["dir_fd"])
        return fd
    def closing(fd):
        if fd == state.get("fd") and not state.get("injected"):
            state["injected"] = True
            closed(fd)
            if mode == "regular":
                os.replace(foreign, "inventory-result.json", dst_dir_fd=state["parent"])
            else:
                os.unlink("inventory-result.json", dir_fd=state["parent"])
                os.symlink(foreign, "inventory-result.json", dir_fd=state["parent"])
            return
        return closed(fd)
    try:
        with c.protocol(), mock.patch.object(entry.time, "monotonic", side_effect=lambda:c.clock), \
                mock.patch.object(os, "open", new=opening), \
                mock.patch.object(os, "close", new=closing):
            result = entry.execute()
        final = pathlib.Path(result["attempt_dir"]) / "inventory-result.json"
        assert result["status"] == "METADATA_INVENTORY_CAPTURED_UNEVALUATED"
        assert result["errors"] == []
        assert final.read_bytes() == data
        assert final.stat().st_ino == foreign_inode
    finally:
        c.doCleanups()
```

这里的 replace/unlink/symlink 是 fixture 的单次漂移注入，不是生产 publisher
的 fallback；生产 source 仍只使用已批准的匿名 FD/link。
close-uncertain 额外命令为 wall25s/CPU15s、同样资源限制，实际1.760秒、exit0。
所有直接诊断均退出，没有启动 Docker/SDK/compiler/runtime 子进程。

## 来源与余项

沿用原干净 reviewer 工作区，将精确 `7ae79ab` merge 到本审查分支，
本地 merge 为 `39dc751d4f2054f321fa7bf122921730001929a5`。
三份交付文件与作者提交逐字节一致；runner/task/private helper 与 `1f2ee31`
相同，三份前序独立报告原字节保持。根 main、作者生产代码、registry/catalog/
ORIGINAL/E5/已使用副本均未修改。本次仅新增这份中文报告。

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `inventory_private_ubt_metadata.py` | 40000 | `bdc05af9b347ec2732f3ae1ca310706ba5db4a3ad93e722ec8e6a36236612e8a` |
| `test_carla_private_ubt_metadata_inventory.py` | 62904 | `7f2c36fb77d13cc11cfad45aa3f2db583c8b1db42421b8f86172eb64305e3d1d` |
| runner，未改 | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| task，未改 | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |

候选默认 Git whitespace 检查通过，新增报告另做默认 diff/commit 检查。
旧15方法 exit137仍为 INCOMPLETE、原因未知，不重新解释为通过或 OOM。
当前14/41/82和原时间/字节/hash/disk限制未变；没有真实Docker/socket、
SDK/NuGet内容、.NET/UE/compiler/runtime/GPU、安装、系统变更或 broad scan。
所有 whole T7.5/closure/private DLL/link 仍为 INCOMPLETE。
精确修正复核后，由 root 决定冻结、集成和实际采集。
