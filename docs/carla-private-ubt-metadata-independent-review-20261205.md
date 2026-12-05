# 停止镜像元数据入口独立审查

日期：2026-12-05，Asia/Tokyo。位置：this machine (local)，用户指定的本地
DGX Spark 工作区。审查对象为作者提交
`1edf391f0474dcc025e25032fb7d6c028694c089`，父提交为已审生产版本
`949dd6f2a1db811ace83151184fb7c92ff82cb1e`。

## 发现

结论：有两项 P2，实际元数据采集应等修正和定向复核。合成协议测试通过不关闭
这两项证据与预算缺口，也不表示 SDK/package/private DLL/最终链接已经完成。

### P2：原始 tar 没有独立绑定到复制成员

位置：

- `scripts/carla/inventory_private_ubt_metadata.py:276` 的
  `validate_copy_records()` 只核对 raw tar/stderr 的 descriptor、文件 hash、
  完整标记和 observed/retained 数值，没有重解析原始 tar。
- 同文件 `:388` 到 `:391` 分别调用 control、copy 和 package 验证，没有把
  raw tar 成员与 `metadata.portable.files` 或实际复制文件逐项关联。
- `scripts/carla/run_isolated_baseline.py:702` 的 `check_package_metadata()`
  经 `ue_private_link_ubt.py:362` 复核的是复制树、manifest、HEAD 和 inspections，
  该链并不读取原始 `package-metadata-N.tar`。

两个小型复现均成功触发：

1. 有效合成 capture 后，将第一个 raw tar 改为包含 `<Different/>` 的合法 tar，
   同步更新该 copy record 的 raw descriptor 和 observed/retained 数值，
   保留实际复制文件 `<Project/>`。两个最终宿主验证函数仍接受。
2. 仅在合成传输 fixture 中，让保留的原始 tar 含 `<Project/>`，交给实际
   extractor 的另一个合法 tar 含 `<Different/>`。实际 collector、完整树/
   manifest/HEAD 验证和最终入口都运行，结果仍为
   `METADATA_INVENTORY_CAPTURED_UNEVALUATED`、`errors=[]`、`cleaned=true`。

这没有证明真实 Docker 传输当前会产生错误成员；生产 pump 正常路径将同一
block 写入 raw sink 和 parser。发现是独立宿主复验不足：自洽的 serialized
raw descriptor 与复制树可以分别通过，不能证明二者来自同一原始流。
现有 raw drift 测试只改文件、不重封 descriptor，未覆盖此接受条件。

最小修正：使用同一严格、无写入的有界 tar 解码逻辑，从保留的原始 tar 重新
解析精确 basename/member、类型、大小、payload hash、PAX/padding/trailer；
将结果与固定索引、portable manifest 和实际复制树比较。无效格式、额外成员、
不同 payload 或自洽重封后的 raw descriptor 都应拒绝。复验沿用原 deadline
和既有资源上限，不在新临时目录重提取并以新文件替代原始证据。

### P2：最后源文件复验可越过原 120 秒 deadline 后宣布成功

位置：

- `inventory_private_ubt_metadata.py:40` 的 `source_seals()` 不接收共享 deadline，
  每项调用 `task.file_identity()` 的默认新 hash deadline。
- 同文件 `:388`、`:389` 的 control/copy 文件验证也没有传入原 deadline。
- 同文件 `:392` 到 `:399` 在最后 source/copy seals 后直接提升成功状态，没有
  最后时间检查；最终报告在 `:402` 到 `:404` 序列化和写入。

定向复现保留实际 collectors、控制记录/复制树验证和 cleanup，只将 monotonic
时钟固定为 0，使原 deadline 为 120；在第二次 `source_seals()` 开始时把时钟
改为 121。所有最后源文件 hash 通过新的默认 hash budget，入口仍返回
`METADATA_INVENTORY_CAPTURED_UNEVALUATED`、`errors=[]`、`cleaned=true`。
这不是超时后调用 Docker 的复现；清理已在原预算内完成，错误在于最后验证
已经超时却仍宣布完整采集。

最小修正：将原 deadline 传入 source seals、control/copy hashes 与必要的
最终读取，并在每段和成功提升前检查；报告仍应保留超时后的失败证据，但不能
重开完整 hash/validation 预算。增加“最后源身份复验期间到期”和“最终 raw
验证期间到期”回归，结果必须为 INCOMPLETE；已经发生的清理事实可以保留。

## 审查边界

先检查 reviewer 工作区，无未提交修改；现有分支为
`gottaBoy/carla-isolated-review`，起点
`26f073f4facff99344c806c5132d424e83e3e5a1`。只在该现有分支执行：

```sh
git merge --ff-only 1edf391f0474dcc025e25032fb7d6c028694c089
```

主目录未修改，未创建新工作区。另以 Git 对照 main 的固定检查点 `452be48`
契约；生产父版本 `949dd6f` 与 main 已合入的 `881e7cf` 在 runner/task/private
helper 三份文件上没有差异。审查报告是本次唯一新文件，生产实现不修改。

没有调用真实 Docker、socket、image inspect、cp、HEAD 或 container create/
start/remove；没有读取 SDK/package 内容，没有全引擎/对象/PCH 扫描，没有
.NET/MSBuild/compiler/linker/目标/驱动/GPU/runtime、网络安装或系统变更。
下列测试的 socket、Docker 命令与复制协议是替身；有界 direct-Python
子进程用于执行实际 subprocess transport，均由测试等待或终止并回收。

## 已核对的实现

- 默认 PLAN_ONLY 不创建 artifacts、不访问 Docker。仅精确 bool 的
  `metadata_only=True`、固定 link profile、`preparation=None` 组合有效。
- 固定镜像、runc、1000:1000、readonly、cwd `/`、`/usr/bin/env -i
  /usr/bin/true`、无 mount/tmpfs/device、原 CPU/memory/pid/隔离限制保持。
- 当前 authority 仍为 14 metadata、41 ancestors、82 HEAD。未知 server、
  symlink/special、额外路径和更改后的 fresh/never-started 状态均拒绝。
- cleanup 在 ordinary full-ID rm 前重新调用完整 metadata-only container
  校验，检查原 image/full ID/owner/run、config、零 mounts、created、Running
  false、Pid 0、StartedAt zero 和 RestartCount 0。已测试的身份/启动漂移与
  原 deadline 耗尽路径不进行 rm，不更新清理预算。
- 新 `DockerCLI.call(state=None)` 的默认路径保留；有 state 时记录实际最终
  returncode。超时后实际 reaped `-9` 与未启动/未知的 null 分开，不编造 0。
  raw stdout 在 sink/parser 写入前计入共享 transport budget；短写、flush、
  observer、parser 和超限失败保留 prefix/incomplete。
- monitor 在 source-copy bulk 前 start，运行到 cleanup 后 finish；固定源、
  raw 文件、原始 control stdout、序列化 before/after inspections 和完整
  metadata 文件树均有 no-follow/独立 hash 检查。两项发现是这条链最后的
  raw-payload 关联与 deadline 传递不足，不要求重写现有框架。

## 声明清单核对

只读取仓库中冻结的 JSON，没有读取其指向的 package/SDK 文件。独立从
`config/carla/private-link-ubt-assets-20261205.json` 重算：

| 字段 | 结果 |
| --- | ---: |
| 冻结 packages / paths / roles / edges | 123 / 4094 / 1139 / 75 |
| distinct requested members / used versions | 246 / 113 |
| member role records / placeholder roles | 1084 / 55 |
| 未来 proposed ancestors / HEAD requests | 726 / 1944 |

排序相对成员列表为 21016 B /
`7a5d2aeefd946dd79afcdd0537305460c8821ccb5ff89bc53fd3e72cfd5d127a`。
完整 seed JSON 为 455652 B /
`47b3b8b5454c7ad66b8fd012cf09841160ecfe268ce7f10b1ea9017ec69cba38`。
两者与交付及指定身份完全一致。

`copy_authorized=false`、`build_authorized=false`；726/1944 不是当前捕获许可。
relocation 只提出 key/value、XML node/field 映射，不执行 imports/tasks/property
functions，不声称实际 treated bytes/hash/existence。SDK 8.0.425 三个 seed 与
NuGet.Config 内容没有进入当前 14 文件清单，也未被本审查读取。
未来第 39 个 evaluation 调用仍未授权；现有 36 E3 + 1 link + 1 bootstrap
共 38 调用和总 4h 约束不变。完整 T7.5/SDK/package/private DLL/link 仍为
INCOMPLETE。

## 测试

以下命令均从 reviewer 工作区执行。外层 `timeout` 限制 wall；Python
选择继承 affinity 中前两 CPU，并对 AS/CPU/core/FSIZE 取固定上限与继承
soft/hard 中更紧值。没有放宽更紧的继承限制。本机实际 affinity 为 `[0,1]`，
主套件实际为 AS 1 GiB、CPU 90s、core 0、file 16 MiB。

一次最终版本组合：178 方法，0 skip，0 failure，0 error，22.857 秒，exit 0。
它包含最终新增入口/transport/design 和旧 runner/package/shared-stream 回归；
没有把作者旧 177 + 最后 24 重叠结果写成 201，也未拿主线旧 409 证明此 revision。

```sh
timeout 120s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c 'import json,os,resource,sys,time,unittest; affinity=sorted(os.sched_getaffinity(0))[:2];os.sched_setaffinity(0,affinity)
for kind,ceiling in ((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,90),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind);bound=min([ceiling]+[v for v in(soft,hard)if v!=resource.RLIM_INFINITY]);resource.setrlimit(kind,(bound,bound))
sys.path.insert(0,"tests");names=["test_carla_private_ubt_metadata_inventory","test_carla_private_ubt_closure_design","test_carla_isolated_build","test_carla_private_link_ubt.PackageMetadataTests","test_carla_private_link_ubt.SharedImageStreamTests"];suite=unittest.defaultTestLoader.loadTestsFromNames(names);print(json.dumps({"affinity":affinity,"planned_methods":suite.countTestCases(),"modules":names,"limits":{str(k):resource.getrlimit(k)for k in(resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)}}),flush=True);start=time.monotonic();r=unittest.TextTestRunner(verbosity=1).run(suite);print(json.dumps({"actual_methods":r.testsRun,"skips":len(r.skipped),"failures":len(r.failures),"errors":len(r.errors),"elapsed_seconds":round(time.monotonic()-start,3)}),flush=True);sys.exit(not r.wasSuccessful())'
```

另一次不重复的 final-link 默认路径回归，计划运行 15 方法，用于覆盖新
optional metadata mode 之外的 link create/validate/cleanup 和失败保留路径。
该进程实际 **exit 137，中断，未完成**；仅输出九个进度点，没有最终 unittest
方法数、skip 或耗时汇总。不能记作 15 项通过，不能据 exit 137 归因 OOM，
也不能声称该中断运行的全部子进程回收证据完整。未自动重跑该整套。
178 项已完成组合与此不完整结果分开记录。

```sh
timeout 90s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c 'import json,os,resource,sys,time,unittest;affinity=sorted(os.sched_getaffinity(0))[:2];os.sched_setaffinity(0,affinity)
for k,n in((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,60),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 s,h=resource.getrlimit(k);b=min([n]+[v for v in(s,h)if v!=resource.RLIM_INFINITY]);resource.setrlimit(k,(b,b))
sys.path.insert(0,"tests");names=["test_carla_final_link"];suite=unittest.defaultTestLoader.loadTestsFromNames(names);print(json.dumps({"affinity":affinity,"planned_methods":suite.countTestCases(),"modules":names}),flush=True);start=time.monotonic();r=unittest.TextTestRunner(verbosity=1).run(suite);print(json.dumps({"actual_methods":r.testsRun,"skips":len(r.skipped),"failures":len(r.failures),"errors":len(r.errors),"elapsed_seconds":round(time.monotonic()-start,3)}),flush=True);sys.exit(not r.wasSuccessful())'
```

两条额外有界诊断命令实际执行了前三节的三个独立触发。第一条 wall 40s、
CPU 25s；第二条 wall 30s、CPU 20s，均为两 affinity CPU / AS 1 GiB /
core 0 / file 16 MiB，并取继承更紧值。这三项是缺陷复现，不算修正通过的方法数。
触发正文如下，使用交付测试模块和真实 final validators，可在相同限额下复现：

```python
import io, json, pathlib, sys, time
from unittest import mock
sys.path.insert(0, "tests")
import test_carla_private_ubt_metadata_inventory as f
entry, runner, private = f.entry, f.runner, f.private

def fixture():
    c = f.MetadataInventoryTests(
        "test_capture_reuses_real_collectors_and_seals_original_streams_without_start")
    c.setUp()
    return c

c = fixture()
try:
    with c.protocol():
        result = entry.execute()
    attempt = pathlib.Path(result["attempt_dir"])
    row = result["extraction"]["copies"][0]
    data = f.build.builtin_tar([(pathlib.Path(private.metadata_paths()[0]).name,
                                f.build.tarfile.REGTYPE, b"<Different/>", "")])
    (attempt / row["raw_stdout"]["path"]).write_bytes(data)
    row["raw_stdout"].update(private.identity(data))
    row.update(raw_stdout_observed_bytes=len(data), raw_stdout_retained_bytes=len(data))
    entry.validate_copy_records(attempt, result["extraction"]["copies"], c.identifier)
    runner.check_package_metadata(attempt, result["metadata"], c.identifier,
                                  result["name"], None, deadline=time.monotonic()+10,
                                  metadata_only=True)
    assert (attempt / "input" / private.PACKAGE_METADATA_COPY
            / private.PACKAGE_METADATA_FILES[0]).read_bytes() == b"<Project/>"
finally:
    c.doCleanups()

c = fixture()
try:
    actual = c.raw_copy
    def mismatch(docker, identifier, source, consume, **kw):
        def different_consumer(stream):
            stream.read()
            other = f.build.builtin_tar([(pathlib.Path(source).name,
                                         f.build.tarfile.REGTYPE, b"<Different/>", "")])
            return consume(io.BytesIO(other))
        return actual(docker, identifier, source, different_consumer, **kw)
    with mock.patch.object(c, "raw_copy", side_effect=mismatch), c.protocol():
        result = entry.execute()
    assert result["status"] == "METADATA_INVENTORY_CAPTURED_UNEVALUATED"
    assert result["errors"] == []
finally:
    c.doCleanups()

c = fixture()
original = entry.source_seals
calls = []
def delayed_final_source_seals():
    calls.append(c.clock)
    if len(calls) == 2:
        c.clock = 121.0
    return original()
try:
    with c.protocol(), mock.patch.object(entry.time, "monotonic", side_effect=lambda:c.clock), \
            mock.patch.object(entry, "source_seals", side_effect=delayed_final_source_seals):
        result = entry.execute()
    assert c.clock == 121.0
    assert result["status"] == "METADATA_INVENTORY_CAPTURED_UNEVALUATED"
    assert result["errors"] == []
finally:
    c.doCleanups()
```

还以第三条 wall 20s / CPU 10s 的相同资源包装，独立读取两个仓库 JSON 并用
集合、排序列表和 SHA256 重算前述 seed 统计；未调用 `proposal()` 读取实际 UE
元数据。默认 Git whitespace 检查和提交前工作区检查单独记录。

## 精确身份

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `inventory_private_ubt_metadata.py` | 23732 | `844e6d0280a9a2abbb5fe1078b3b2ff1be2f1a6d8df8478b3e9b425b1fc75183` |
| `private_ubt_closure_design.py` | 17353 | `ed43dff54bcacec90834350bbd93f47c18e556e26c0336081009c7f40ef8730a` |
| `run_isolated_baseline.py` | 139325 | `1d52e0460a058c53c368548287fed3101b887cd3ff3253dbc4c6bd53b56dc911` |
| `isolated_build_task.py`，未改 | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |
| `ue_private_link_ubt.py`，未改 | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |
| `test_carla_private_ubt_metadata_inventory.py` | 28088 | `90bd9651d140f2338421964a98688e10834b9f8ff6b23f202b9f6f6bf6aa5345` |
| `test_carla_private_ubt_closure_design.py` | 9116 | `84f0da3379c6b897df159dd353fd87c0ab37a4bdc28e95607c300182aae6c0b5` |
| 作者实施报告 | 16871 | `c178df035337840c49e9a7cc44d4d34b2e4b26704451374df96ade9e11596fd2` |
| package seed JSON | 455652 | `47b3b8b5454c7ad66b8fd012cf09841160ecfe268ce7f10b1ea9017ec69cba38` |
| frozen asset union JSON | 824466 | `35ad8f17e6367c4c482382e0f7ddaeae1624ee811504345ad511de733ac7e082` |

diagnostic runner/task pair 的登记由协调者在修正和复核后处理；本报告不修改
历史 registry、receipt、runtime scope 或原始主目录。
