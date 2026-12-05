# Metadata 匿名发布最终候选独立审查

日期：2026-12-05，Asia/Tokyo。位置：this machine (local)，用户指定的
DGX Spark 工作区。精确候选为
`1f2ee3129e222fe7147a07403fcd9cd658157030`，位于 `f9b312d`、`1edf391`
之后。已读取主目录的
`docs/carla-full-completion-todo-20261205.md` 及当前实现契约中
`msg_7e02105e760d` 的具体匿名 FD 发布边界。

## 发现

### P2：正常关闭匿名 candidate 后直接返回，漏掉尾部 marker/deadline 检查

位置为 `scripts/carla/inventory_private_ubt_metadata.py:572` 到 `:593`：
最后的 pending/failure guard、pins 和 deadline 检查均位于
`with _result_candidate(...)` 内部（`:585` 到 `:588`），随后 context
在 `:517` 正常执行 `os.close(fd)`，`persist_result()` 在 `:589` 直接 return。
正常关闭完成后没有再次检查本次发布是否已失效。

两个有界、完整 synthetic-entry 触发都使用实际匿名文件和实际 link，只有固定
candidate FD 的正常 close 尾部插入一次确定性动作：

| 同步 close 尾部动作 | 实际返回/持久化结果 |
| --- | --- |
| 先真正 close candidate，再用 held parent FD exclusive 创建固定 `inventory-result.failure.json` | 返回 CAPTURED_UNEVALUATED、durable final 同为 CAPTURED、`errors=[]`、marker 已存在、cleaned=true |
| 先真正 close candidate，再把模拟 monotonic 从 0 改为 121，原 deadline=120 | 返回 CAPTURED_UNEVALUATED、durable final 同为 CAPTURED、`errors=[]`、cleaned=true |

这不是 `_CandidateCloseUncertain` 的错误返回路径：两例中 close 正常返回，
整个入口实际接受成功。动作发生在本次同步 publication context 的结束步骤，
不是在函数返回后进行无界命名空间修改，也不要求原子时钟或抢占阻塞 syscall。
它违反“任何 failure marker 都否决整体成功”和原 deadline 覆盖最终发布的
已批准边界。

最小修正是在 context 已正常结束、candidate FD 已关闭之后，成功 return
之前，对同一 held parent/pins、pending/failure guards 与原 deadline 进行
最后一段有界核对。失败走原有固定 exclusive failure-facts 分支；不覆盖或删除
已有 marker/final、不新开时间/hash/capture 预算，不增加报告目标。
此时 candidate 已关闭，也不需要第三个 JSON inode。添加两个 close-tail
定向回归即可，无需重写已验证的匿名发布框架。

因此原覆盖/替换触发和限额 P3 已修正，但最终 publication acceptance gate
仍因这个尾部 P2 保持开放；本报告不接受实际 capture。

## 原发现状态

| 发现 | 本候选结论 |
| --- | --- |
| `e665270` raw tar/复制成员独立绑定 P2 | 保持关闭；当前组合包含原自洽重封、retained/parser split 触发和相同严格 decoder 的只读重解析验证。 |
| `e665270` 最后 source_seals 期限 P2 | 保持具体触发关闭；clock121/source、raw EOF、空 hash、control/source-copy 等回归通过。新 close-tail 期限缺口单独列于上文。 |
| `46dd896` 普通 rename 覆盖 final、命名 pending 被替换 P2 | 原两个具体触发关闭；真实 no-replace EEXIST、pending regular/symlink 和 candidate inode/body 替换均拒绝。新尾部发布 P2 不回写这些历史结果。 |
| `46dd896` inspection hash 默认 8 GiB / 4 MiB reservation P3 | 关闭；metadata-only 序列化和实际 hash 均显式 MAX_JSON，false 分支保持旧行为。 |

历史两份报告
[初审](carla-private-ubt-metadata-independent-review-20261205.md)、
[复审](carla-private-ubt-metadata-independent-rereview-20261205.md)
原字节均保持不变，没有将旧失败、旧通过或旧退出重新解释为当前结果。

## 已验证边界

源码与实际 fixture 显示成功发布仅使用 held owned attempt FD 下
`O_TMPFILE|O_RDWR|O_CLOEXEC`、mode 0600；初始 regular/uid/gid/nlink0/size0
均检查。candidate 写入有界 JSON，保持 FD，检查正文、fstat 和预期 nlink，
两次读均只请求 serialized length 范围。

唯一 success publication 为内部 `/proc/self/fd/<fd>` 到固定
`inventory-result.json` 的 `os.link(..., dst_dir_fd=parent,
follow_symlinks=True)`；不存在 named candidate/rename/ctypes/capability
fallback。真实内核 collision fixture 保留 foreign final regular/symlink
及目标的字节和 inode；正例绑定 candidate/destination dev/inode，nlink
从 0 变 1，final no-follow 检查匹配。

原有 post-link error/deadline、unsupported O_TMPFILE/link、fixed pending
冲突、candidate inode/body 替换、late marker（在 link 步骤插入）、重复发布、
两目标都冲突的用例通过；失败不盲删已有证据或写第三份报告。
这些用例未覆盖新增的正常 candidate-close 尾部，故它们与上文 P2 同时成立。

额外一次 candidate-close 报错诊断中，先实际 close 再注入 EINTR，入口返回
INCOMPLETE、cleaned=true、close-uncertain 原因及内存失败事实；没有新失败
inode。磁盘 final 可仍含 candidate 的 CAPTURED 字段且没有 marker，因此按
既有契约不能仅看 final 内部 status 接受采集，必须关联本次实际调用结果。
该例没有被记为正常 close-tail 的成功，也不等于未来文件系统关闭语义证明。

当前 69 方法中的 Linux 临时文件正例只证明该 fixture 文件系统支持所用
O_TMPFILE/proc-FD/link 组合，不能证明未来实际 attempt 文件系统已可用。
不存在实际 Docker capture 或文件系统可用性预判。

## JSON 与 I/O 记账核对

`run_isolated_baseline.py:798` 到 `:807` 在 metadata-only 分支先序列化、
检查 `len <= MAX_JSON`，再写固定 phase 文件，实际 identity 调用显式
`task.file_identity(inspection_path, task.MAX_JSON, deadline=deadline)`。
超限 fixture 在写入和 hash 前拒绝；`:808` 到 `:810` 的 false 分支未改变。

除套件内实际调用上限回归外，独立直接-wrapper 诊断完整有效 capture：

| 观测 | 结果 |
| --- | ---: |
| 未经 EvidenceIO adapter、也非最终 parser loader 的实际 segments | 154 |
| 上述最大 configured limit | 4194304 B |
| 最终 parser loader segments | 42 |
| 显式 adapter completed bytes | 5869895 B |
| raw tar 重解析测得字节 | 143360 B |
| ledger completed_read_bytes | 6013255 B |
| publication 两次 FD 正文读 | 136904 B + 136904 B |
| publication 预留 | 8388608 B / 两次 |
| 全部 reserved_read_bytes / file_operations | 6310985728 B / 454 |

显式 completed 量准确等于 adapter + raw reparse，没有把 publication
reservation 或未适配 helper 预留冒充实际完成量。publication 两次实读均
在预留内，成功返回时 candidate FD 已实际关闭。共享 helper 的 256 段预留
及每 parser 三段预留与观测相容，原 600 GiB/count/hash/deadline 上限未扩张。
这些数值仅描述此小型 synthetic fixture，不是未来真实采集的流量预测。

## 实际测试

最终版本一次组合：**69 方法，0 skip、0 failure、0 error，55.528 秒，
exit 0**；外层记录 55.529 秒。使用作者测试文件的实际最终字节，但下列结果
是本 reviewer 独立执行，不引用作者的 57.200 秒。

```sh
timeout 100s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c 'import json,os,resource,sys,time,unittest;os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,ceiling in ((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,75),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind);bound=min([ceiling]+[value for value in(soft,hard)if value!=resource.RLIM_INFINITY]);resource.setrlimit(kind,(bound,bound))
sys.path.insert(0,"tests");names=["test_carla_private_ubt_metadata_inventory","test_carla_isolated_build.ImageBuiltinTarTests","test_carla_private_link_ubt.PackageMetadataTests","test_carla_private_link_ubt.SharedImageStreamTests"];suite=unittest.defaultTestLoader.loadTestsFromNames(names);print(json.dumps({"planned_methods":suite.countTestCases(),"modules":names,"affinity":sorted(os.sched_getaffinity(0)),"limits":{str(k):resource.getrlimit(k)for k in(resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)}}),flush=True);started=time.monotonic();r=unittest.TextTestRunner(verbosity=1).run(suite);print(json.dumps({"actual_methods":r.testsRun,"skips":len(r.skipped),"failures":len(r.failures),"errors":len(r.errors),"elapsed_seconds":round(time.monotonic()-started,3)}),flush=True);sys.exit(not r.wasSuccessful())'
```

实际 affinity `[0,1]`、AS 1 GiB、CPU 75s、core 0、file 16 MiB，并保留更紧
继承 soft/hard 限额。真实 direct-Python transport children 使用已有更紧
限制及回收断言；没有资源耗尽负载。

两个新 close-tail 触发由另一条有界直接命令运行：wall 30s、CPU 20s，
同样两 affinity CPU/AS1GiB/core0/file16MiB，取更紧继承值。
实际 2 案例、3.633 秒、进程 exit 0，表示确定性缺陷复现成功，不是修正通过。
关键正文如下；`os.close` 正常完成以后才执行单次尾部动作。

```python
import json, os, pathlib, sys
from unittest import mock
sys.path.insert(0, "tests")
import test_carla_private_ubt_metadata_inventory as f
entry = f.entry

for mode in ("marker", "deadline"):
    c = f.MetadataInventoryTests(
        "test_capture_reuses_real_collectors_and_seals_original_streams_without_start")
    c.setUp()
    opened, closed, state = os.open, os.close, {}
    def opening(path, flags, *args, **kwargs):
        fd = opened(path, flags, *args, **kwargs)
        if flags & os.O_TMPFILE == os.O_TMPFILE:
            state.update(fd=fd, parent=kwargs["dir_fd"])
        return fd
    def closing(fd):
        if fd == state.get("fd") and not state.get("injected"):
            state["injected"] = True
            closed(fd)
            if mode == "marker":
                out = opened("inventory-result.failure.json",
                             os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=state["parent"])
                try:
                    os.write(out, b"late publication failure facts\n")
                finally:
                    closed(out)
            else:
                c.clock = 121.0
            return
        return closed(fd)
    try:
        with c.protocol(), mock.patch.object(entry.time, "monotonic", side_effect=lambda:c.clock), \
                mock.patch.object(os, "open", new=opening), \
                mock.patch.object(os, "close", new=closing):
            result = entry.execute()
        assert result["status"] == "METADATA_INVENTORY_CAPTURED_UNEVALUATED"
        assert result["errors"] == []
        assert result["cleaned"] is True
        attempt = pathlib.Path(result["attempt_dir"])
        assert os.path.lexists(attempt / "inventory-result.failure.json") if mode == "marker" \
            else c.clock > result["local_evidence_io"]["deadline"]
    finally:
        c.doCleanups()
```

另外两个 wall25s/CPU15s 的直接诊断分别为上文 close-uncertain 路径
（1.762 秒，exit0）和独立 I/O/FD 观测（1.777 秒，exit0）。它们没有加入
unittest 方法数，不与作者69/11或旧69/57/178重复运行累加。
旧计划15方法 exit137仍保留为 INCOMPLETE、原因未知，没有重跑或归因为 OOM。

## 来源、工作区与权限

沿用现有 `carla-isolated-review`，先确认干净，在 reviewer 分支 merge 精确
`1f2ee31`，本地 merge 为 `78adb96a59b257dab2fe2d854c178dedd8ca4ad4`。
四份交付文件与作者提交逐字节一致；`e665270`、`46dd896` 报告不变。
本次仅新增本独立报告，不修改作者/主目录生产源码、task/private helper/
catalog/diagnostic pair 或完成 TODO。

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `inventory_private_ubt_metadata.py` | 39647 | `9c567943a14f3bcd5e9713b540be884d2ab27816da99e9a0adf6470c856a5886` |
| `run_isolated_baseline.py` | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| `test_carla_private_ubt_metadata_inventory.py` | 59513 | `5bdfeaa16f205a575ecbcd94d8484d79cced1222715cf356cfe99f7895e9b8ff` |
| task，未改 | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |

默认提交空白检查通过，reviewer 报告另做默认 diff/commit 检查。
没有真实 Docker/socket/image/HEAD/copy/create/start/remove、SDK/package
内容、.NET/UE/compiler/link/generated target/driver/GPU、安装或系统变更，
没有 broad source/package/tree/PCH/object 扫描。

当前采集 authority 仍是14/41/82；246 seeds、SDK/NuGet 内容和第39次调用
未获授权。整项 T7.5/source-SDK-package closure/private DLL/link 保持
INCOMPLETE；协调者在尾部修正及精确复核后再决定集成、pair 冻结和实际 capture。
