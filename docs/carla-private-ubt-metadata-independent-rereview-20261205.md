# 停止镜像元数据修正独立复审

日期：2026-12-05，Asia/Tokyo。位置：this machine (local)，用户指定的本地
DGX Spark 工作区。精确修正提交：
`f9b312d7c88176bc8c05eac468bf0d1971b0f698`，父提交
`1edf391f0474dcc025e25032fb7d6c028694c089`。

## 结论与新发现

[原审查](carla-private-ubt-metadata-independent-review-20261205.md)的两项 P2
对本修正关闭；三个原始触发均用实际 helper 重建并拒绝成功。
另发现一项新的 P2 发布完整性问题及一项 P3 预留说明/上限不一致。
实际 capture 仍应等待发布修正、定向复验、精确版本冻结及协调者的单独决定。
这不是新增审批流程，也不是 metadata 或构建执行许可。

### 新 P2：发布未保证 no-overwrite，也未保留 pending 叶节点身份

位置为 `scripts/carla/inventory_private_ubt_metadata.py:465` 的
`persist_result()`，具体在 `:477` 写 pending、`:481` 检查 final 不存在、
`:488` 使用普通 `os.rename()` 发布。

已用完整合成 capture、实际最终验证和实际持久化函数复现两个触发：

1. 在 final 不存在检查完成后、rename 前，以 `O_CREAT|O_EXCL|O_NOFOLLOW`
   在相同私有 attempt 中创建含 sentinel 的 `inventory-result.json`。
   普通 rename 覆盖该已有文件；返回和 durable status 都是
   `METADATA_INVENTORY_CAPTURED_UNEVALUATED`，`errors=[]`、
   `cleaned=true`，原 sentinel 字节及 inode 均未保留。
2. `AttemptDirectory.write_new("inventory-result.pending", ...)` 正常结束后，
   将该 pending 叶节点换为指向另一个私有临时 JSON 的 symlink。
   随后的目录 pins 检查没有检查 pending 叶节点，rename 将 symlink 发布为
   `inventory-result.json`。入口返回 CAPTURED_UNEVALUATED、无错误、
   cleaned=true；最终路径是 symlink，读取到的 durable status 却为
   `FOREIGN_UNVERIFIED`。

这两个触发均只改变小型临时 fixture，不涉及主目录、Docker 或外部受保护文件。
第二个触发没有修改 symlink 目标，只证明发布对象并非已写入的 candidate。
问题不依赖时钟精度或“操作过程中到期”的原子时间假设，是实际发布对象和
no-overwrite 语义的缺失。

最小修正：保留并核对原 pending regular-file 身份，通过具有 no-replace
语义的发布操作发布该已验证 candidate，拒绝 final 冲突以及 pending 的
symlink/普通文件/inode 替换。冲突或替换不得覆盖已有证据、发布未验证内容，
不得把返回结果保留为成功；清理/实际 raw exits 等已经成立的事实仍可保留。
沿用原 deadline 和两份 JSON headroom，不新建通用发布框架或放宽 I/O 权限。

### 新 P3：两个 collector inspection hash 使用 8 GiB 默认上限

`run_isolated_baseline.py:801` 的 metadata-only 分支调用：

```python
task.file_identity(inspection_path, deadline=deadline)
```

它沿用 `isolated_build_task.py:205` 的 `limit=MAX_FILE`，即 8 GiB，
不是 4 MiB。入口 `inventory_private_ubt_metadata.py:504` 到 `:507` 的
`256 * MAX_JSON` 共享 reservation 及作者报告则解释为每个外部 helper read
segment 都有 MAX_JSON 上限。

独立计数有效合成 capture 的实际 helper 调用，观察到 154 个不经 EvidenceIO
adapter、也不属于最终 parser loader 的 segments；其中两个是上述 inspection
hash，传入的上限为 8589934592 B。最终 14 次 verify-only parser 的 loader
另有 42 段，均不超过 MAX_JSON，和每次三段预留一致。

本复现没有制造大文件或证明超过 600 GiB 总限制；实际显式完成字节账准确：
5847091 B adapter 完成量 + 143360 B 原始 tar 重读量 = ledger 的 5990451 B。
reservation 为 6302597120 B，其中共享 helper 预留 1073741824 B，
file_operations=452。不能把这份 reservation 或显式测量解释为未适配 helper
的完整实际读量；也不能说所有这些 segment 的配置上限都是 4 MiB。

最小修正：在 metadata-only inspection hash 显式传入已批准的有界 JSON
上限，并对相应序列化字节施加一致上限；或准确预留该路径真实上限并修正文档。
前者不改变普通 build 分支。补一项检查实际传入上限的定向回归即可。

## 原发现闭环

| 原发现 | 本次结果与证据 |
| --- | --- |
| raw tar 未绑定复制成员 | 关闭。`validate_copy_records():380` 先 seal 实际树，`:443` 无跟随打开原 tar，使用 `extract_builtin_tar(verify_only=True)` 同时计算完整 raw identity 和固定单成员 payload，`:452` 比对复制身份，最后 `:457` 再 seal 树。 |
| 最后源身份复验越过共享 deadline | 关闭。`source_seals():114` 接受同一 EvidenceIO/绝对 deadline，哈希传入原期限，读/空文件/EOF 前后及成功提升前检查；原 clock121 触发留下 INCOMPLETE 和已成立的 cleaned=true。 |

独立重建的原三个触发实际结果：

- 自洽重封 `<Different/>` raw tar、保留 `<Project/>` 复制文件：抛出
  `metadata inventory original raw payload differs from sealed copied member`。
- 保留 `<Project/>` raw、实际 extractor 接收 `<Different/>` 的完整入口：
  INCOMPLETE、cleaned=true、14 次 copy 的实际 raw_returncode 仍全部为 0，
  returned result 与 durable failure receipt 一致。
- 在第二次 source_seals 把 clock 改为 121：两次收到的 deadline 均为
  120；INCOMPLETE、cleaned=true、original deadline expired，returned/durable
  failure receipt 一致。这没有给 cleanup 续预算或伪造 copy 失败。

这三个小型直接诊断案例耗时 5.169 秒、进程 exit 0；它们不计为三项新增
unittest 方法，也不与作者重叠测试相加。

## 其余核对

`verify_only` 的默认值与 exact-bool 检查、仅 metadata_index 0..13 且
image_archive=None 的 true 模式均符合获准接口。true 复用同一 header/PAX/
path/type/size/payload/padding/trailer decoder，不访问 artifacts/path/pins，
不 mkdir/write/extract，不借临时提取目录替代原始证据。旧 false 提取路径
及相关 legacy 测试保持有效。

最终 57 方法组合实际覆盖合法未变 capture、精确 indexed extra/duplicate/
wrong-basename/link/sparse/directory/PAX/oversize/padding/trailer/end-block，
read-only guards、descriptor 重封、完整前后复制树和原 aggregate 检查。
aggregate 从原 controls、82 HEAD、14 stderr、14 tar 独立重算，exact-type
比较，不修复错误 capture counters、不把验证改成 28 次 copy。

deadline 定向用例覆盖最终 raw EOF、零字节 hash、control read、source-copy
完成及写入 candidate 后到期；这些已测触发均保留失败而不发布成功。
新的发布 P2 是这些时间观察以外的叶节点/冲突问题。普通有界检查不是原子
时间或文件系统证明，本文也不声称可以抢占一个阻塞的文件系统调用。

原始传输 stdout/stderr prefix、实际最终 raw exits、未启动时 null、cleanup
full ID 和 fresh/never-started/无 mounts 的边界未被修正放宽。默认 PLAN_ONLY
仍不访问 Docker 或创建 artifacts。现有 14/41/82 与镜像、隔离、资源上限不变。

读取账本诊断最初两次进程 exit 1、没有 unittest 汇总：首次以 Mock side_effect
采集调用栈，混入了 Mock frame，不能作为 segment 分类证据；改成直接 wrapper
后，原先“每段不超过 MAX_JSON”的断言仍失败。随后输出实际分类、上限和
字节，定位为上述两个 8 GiB 默认 hash；不将失败包装成通过或资源耗尽。

## 执行与测试命令

在现有 reviewer 工作区先确认干净，以本地 merge 将精确修正加入原审查分支：

```sh
git merge --no-edit f9b312d7c88176bc8c05eac468bf0d1971b0f698
```

reviewer merge 为 `064c22f30d217cf6c8edbd6761bfd06d47edb147`；
四份交付文件与作者提交逐字节一致，原 `e665270` 报告未改。
根 main、作者生产源码、catalog、task、private helper、registry 都未修改。
本次唯一新提交文件是这份独立复审报告。

实际执行一次最终版本组合，57 方法，0 skip、0 failure、0 error，
30.370 秒，exit 0。不是引用作者的 30.162 秒结果。

```sh
timeout 100s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c 'import json,os,resource,sys,time,unittest;os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,ceiling in ((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,75),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind);bound=min([ceiling]+[value for value in(soft,hard)if value!=resource.RLIM_INFINITY]);resource.setrlimit(kind,(bound,bound))
sys.path.insert(0,"tests");names=["test_carla_private_ubt_metadata_inventory","test_carla_isolated_build.ImageBuiltinTarTests","test_carla_private_link_ubt.PackageMetadataTests","test_carla_private_link_ubt.SharedImageStreamTests"];suite=unittest.defaultTestLoader.loadTestsFromNames(names);print(json.dumps({"planned_methods":suite.countTestCases(),"modules":names,"affinity":sorted(os.sched_getaffinity(0)),"limits":{str(k):resource.getrlimit(k)for k in(resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)}}),flush=True);started=time.monotonic();r=unittest.TextTestRunner(verbosity=1).run(suite);print(json.dumps({"actual_methods":r.testsRun,"skips":len(r.skipped),"failures":len(r.failures),"errors":len(r.errors),"elapsed_seconds":round(time.monotonic()-started,3)}),flush=True);sys.exit(not r.wasSuccessful())'
```

资源实际为 affinity `[0,1]`、AS 1 GiB、CPU 75s、core 0、file 16 MiB；
对继承 soft/hard 取更紧值。测试中 direct-Python transport children 保持
原有更紧子进程限制及回收断言。没有盲目重跑旧 178 或中断的 final-link 整套。
旧计划 15 方法 exit 137 仍是旧 revision 的 INCOMPLETE、原因未知，不是通过
或产品 OOM。

额外直接诊断使用相同 AS/affinity/core/file 限制及更紧继承值：
原三个复现命令 wall 40s / CPU 25s；发布两个命令各 wall 25s / CPU 15s，
实际分别 1.768s、1.725s、exit 0；读取账本命令 wall 25s / CPU 15s。
以下为两个发布命令实际执行的关键正文，导入与 fixture 均为本修正的文件，
无真实 Docker 操作：

```python
import json, os, pathlib, sys
from unittest import mock
sys.path.insert(0, "tests")
import test_carla_private_ubt_metadata_inventory as f
entry, runner = f.entry, f.runner

def fixture():
    c = f.MetadataInventoryTests(
        "test_capture_reuses_real_collectors_and_seals_original_streams_without_start")
    c.setUp()
    return c

c = fixture()
rename = entry.os.rename
sentinel = b"existing evidence must survive\n"
def collision(source, destination, **kwargs):
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600, dir_fd=kwargs["dst_dir_fd"])
    with os.fdopen(fd, "wb") as stream:
        stream.write(sentinel)
    return rename(source, destination, **kwargs)
try:
    with c.protocol(), mock.patch.object(entry.os, "rename", side_effect=collision):
        result = entry.execute()
    final = pathlib.Path(result["attempt_dir"]) / "inventory-result.json"
    assert final.read_bytes() != sentinel
    assert result["status"] == "METADATA_INVENTORY_CAPTURED_UNEVALUATED"
finally:
    c.doCleanups()

c = fixture()
write = runner.AttemptDirectory.write_new
outside = c.base / "foreign.json"
outside.write_text(json.dumps({"status": "FOREIGN_UNVERIFIED"}))
def replace_pending(artifacts, relative, data, *args, **kwargs):
    value = write(artifacts, relative, data, *args, **kwargs)
    if relative == "inventory-result.pending":
        candidate = artifacts.path / relative
        candidate.unlink()
        candidate.symlink_to(outside)
    return value
try:
    with c.protocol(), mock.patch.object(runner.AttemptDirectory, "write_new", replace_pending):
        result = entry.execute()
    final = pathlib.Path(result["attempt_dir"]) / "inventory-result.json"
    assert result["status"] == "METADATA_INVENTORY_CAPTURED_UNEVALUATED"
    assert final.is_symlink()
    assert json.loads(final.read_bytes())["status"] == "FOREIGN_UNVERIFIED"
finally:
    c.doCleanups()
```

本文没有实际 Docker/socket/image/HEAD/copy/create/start/remove、.NET、SDK/
package 内容读取或求值、UE/compiler/link/generated target/driver/GPU，
没有 source/package/tree/PCH/object 扫描、安装或系统变更。

## 精确身份与余项

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `inventory_private_ubt_metadata.py` | 34352 | `958429d7f603753fdae15d1c9343fb38f18b85c8db10e62ff42d80f9abcf9153` |
| `run_isolated_baseline.py` | 141071 | `34a0f6527053386e33e0116d5da80eab16d616e726b193dbe4c89f1003936a3d` |
| `test_carla_private_ubt_metadata_inventory.py` | 43098 | `0e7afc194260f79e8774eb70f35d8c9c6ed0095e2b3850c579115de6452127bb` |
| task，未改 | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |
| private helper，未改 | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |
| closure design，未改 | 17353 | `ed43dff54bcacec90834350bbd93f47c18e556e26c0336081009c7f40ef8730a` |
| seed JSON，未改 | 455652 | `47b3b8b5454c7ad66b8fd012cf09841160ecfe268ce7f10b1ea9017ec69cba38` |

246 members / 113 versions / 726 ancestors / 1944 HEADs 仍为 proposal，
不是当前 authority；SDK seeds/NuGet.Config 内容与第 39 次调用仍未授权。
完整 T7.5、source/SDK/package closure、private DLL 和 link 一律保持
INCOMPLETE。修正/复审报告不能替代真实采集结果或未来独立冻结的执行证据。
