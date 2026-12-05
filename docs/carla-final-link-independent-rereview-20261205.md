# T7 修正独立复审

日期：2026-12-05，本机本地。
对象为精确提交 `949dd6f2a1db811ace83151184fb7c92ff82cb1e`，
只复审相对 `43528369a459782978d7f38895773f02cf5fdb23` 的 13 文件修正。
先读协调者 `58c136c` 的获准接口/来源/失败保留契约，并复用
[前次独审](carla-final-link-independent-review-20261205.md) 的未改范围。

## 逐项结论

| 原发现 | 本次结论 |
| --- | --- |
| P2-A：leader 退出后仍有同组 writer，过早清理 | 对该精确版本关闭 |
| P2-B：未知/未封存 SDK 越过 bootstrap 闭包 | 关闭 |
| P3-C：dotnet 字段未验证、缺宿主独立来源 | 关闭 |
| P3-D：artifact 默认 diff 空白检查失败 | 关闭 |
| 更早的 shared-retention P2 | 保持关闭，991 B/800 B/31 B 回归通过 |

本次修正范围未发现新的具体正确性问题。
上述关闭是代码和有界协议验证结论，不是实际工具可用性或 UE 链接验收。

## P2-A：进程证明与清理门禁

`isolated_build_task.py:858-900` 在 leader poll/wait 前取得实际 PID/PGID/SID。
拒绝非精确整数、0/1/负值、调用者 PID/group/session 及非专用 group/session。
ownership receipt 固定后，不论 leader 是否已退出，都向该专用组发一次 SIGKILL、
使用原有有界 emergency reap wait，再作一次 group-existence 检查。

只有 ESRCH 对应的 ProcessLookupError，且 signal/wait 没有其他不确定性时，
才标为 ABSENT。仍存在、permission/wait/check error 或无法 capture 都保持
INCOMPLETE；发送信号或 wait leader 不被当作所有 writer 已消失。
没有 retry、sleep loop、detach 或新增工作时间预算。

主 UBT 的路径位于 `903-998`；private bootstrap 的 `1229-1260` 和 final-link
`run_link()` 使用同一 api callback。原始 leader 退出码独立保留；
没有真实返回码时保存 null/UNKNOWN，不从 mock 推导一个成功退出。
主 UBT group 不明时不 truncate 过大 ubt.log。
task 失败出口 `1332-1344` 检查全部已登记 group 和 E3 uncertainty，
不满足时不调用三目录 bulk 清理，交给既有精确 stopped+removed host 分支。

原 leader=7、同 PGID/SID 后代关闭继承流后阻塞的确定性触发已运行：
leader 仍为 7，后代已通过 pidfd/不存在检查确认退出；
只有组确实不存在的支路才可返回 ABSENT，否则为明确 INCOMPLETE。
另测 present、signal/wait/inspection error、伪 PID 和 foreign group，
确认不把不确定性变成 absence 或向非专用组发信号。

## 获准的新 E3 门禁

`ue_compile_evidence.py:1346-1356` 在原 collection 错误的 retention 分支开头，
先检查可选无参 `allow_partial_mutation`，在 unlink/ftruncate/新清理记录前调用。
缺该成员保留 legacy；存在时必须 callable，调用返回值必须是精确 True。
False、0/1、None、bool-like、非 callable 及抛异常均保留原 collection reason，
明确追加 `SELECTED_FAILURE_PARTIAL_MUTATION_DEFERRED` / retention-INCOMPLETE。
测试确认该分支对全部既有 selected 字节、success-name 和 raw exits 零修改。

gate callable 每次失败只调用一次，成功路径不评估它。
link 的 `shared_proof_api()` 固定提供 False，E3 attempt 后 task 同时记录
unproven-selected 标记。真实相邻 helper 的 isolated 加载/接线路径已测，
没有依赖 frame inspection 或复制另一份 collection 实现。
host 在精确 container stopped+removed 后才处理保留，raw exit 不丢失。

独立 AST 比较移除这一个新增 gate block 后，新旧整个 E3 AST 相同。
本次还运行了原执行 PCH producer/消费者替换和 unselected
spliced/commented protected-macro 负测，未将“门禁通过”当作其他证明变宽。
成功/PCH/宏/include/命令 inventory 和 legacy retention 未被本 delta 改写。

## P2-B：SDK 预执行拒绝

`ue_private_link_ubt.py:1018-1069` 对所有会进入闭包的 XML 使用同一 document 检查：
顶层项目、transitive project、显式 import、generated props/targets。
SDK attribute、版本/属性、child-Sdk 和 implicit SDK props/targets 形式均拒绝；
包含已知 Microsoft.NET.Sdk，因为其隐式闭包仍未独立封存。

原未知 SDK 触发及各 XML 位置/表达形式的负测都在 bootstrap Popen 前失败，
确认零 child start。synthetic 成功 fixture 现在明确没有 SDK 声明；
它不说明真实 UE 项目可 bootstrap。真实 source-item、package/SDK 等独立 stop
继续存在，没有从 metadata 声明或 `--no-restore` 推出 closure 已完成。

## P3-C：dotnet 独立权威

`ue_private_link_ubt.py:1166-1179` 验证 exact
`image_id,path,resolved_path,bytes,sha256` schema、固定镜像与 dotnet path、
规范的 image resolution、严格正整数和 lowercase hex64 hash。
builder 在实际工具前后测量比较；validator（1290-1321）严格比较 proof dotnet
与 expected identity，并重新核对固定 source cohort。
原 bool/float/hash/extra-field 和 descriptor 重签伪造均被拒绝。

task `emit_dotnet_origin()` 重新测量实际 image 工具，
在任何 bootstrap/main/proof child 前输出并 flush 唯一
`CARLA_FIXED_IMAGE_DOTNET_V1 ` canonical JSON/LF 记录，最多 4096 B；
partial write 和测量 drift 在启动工作前失败。

host `validate_dotnet_origin()`（275-324）只读自身原始 `container.stdout`：
固定路径在所有 writable bind 之外，必须 no-follow/private/exclusively owned。
流式解析唯一完整 canonical 记录，绑定完整 stdout identity、record offset/length、
同 attempt/full container ID、pinned image、sealed task 与 retained
start-boundary inspection identity。不是 task 自报路径或重编码副本。
normal validation 和 fallback 均重新解析/复核原流及该绑定，没有 host `/usr` 查询。

本次测试覆盖 missing/duplicate/partial/noncanonical、4096/4097 B、stream drift、
错误 container/image/attempt/task、task-output symlink 替代，以及匹配的 forged
task/private JSON 对；不能用这些对替换原 attach origin。
missing/OOM 未得到来源时仍是 UNKNOWN/INCOMPLETE；
无法验证的 private proof 按原字节进入固定失败 backup，旧成功名称移除，
没有改成 provenance verified 或新的成功 seal。
来源记录本身也不能单独授予 LINK_PASS，其他源/输出/退出门槛仍需通过。

## P3-D 与共享保留

artifact 为可直接默认 Git apply 的三份 compact binary delta，
没有 literal source payload、自定义包装语言、unidiff-zero/whitespace bypass。
定向方法从两个固定 HEAD blob 和一个 dependency snapshot 取得三份原始 C#，
默认 apply/check 后精确匹配原 catalog 的三个 treated hash。
独立确认 `proposed_sources()` AST 和 catalog 的三份 changes 未变；
变化只在 artifact 表示及其 patch identity，不改变处理后源字节。

以下默认检查均通过：

```text
git diff --check 43528369 949dd6f
git diff --check 098f8ea 949dd6f
```

原 shared-retention fixture 同时核对总量精确为 991 B、private 800 B、
raw exit 原始 31 B。host 停止/移除/ancestry 不确定时不改文件、
backup 冲突不覆盖的既有负测继续通过，未增加任何阶段预算。

## 本次实际验证

immutable Git export：`/tmp/carla-t7-rereview-aRf7H0`。
仅复制精确 delta 和必要未改的既有 fixture/helper/catalog 依赖。

```text
PYTHONDONTWRITEBYTECODE=1 timeout 60s python3 -B -S \
  /tmp/carla-t7-rereview-aRf7H0/run_focused_review.py
Ran 31 tests in 9.266s
OK，0 skip
```

31 项为 21 个新 corrective 方法、3 个 E3 gate 方法、2 个原 PCH/macro 方法，
及 shared-retention、两项 host 安全保留、adjacent isolated helper 和旧默认 helper
五项定向回归。没有把作者重叠方法或历史复现相加为本次测试总量。

实际跟踪到 28 个直接 Python 协议 child，全已 reap：
24 个退出 0，2 个预期退出 7，2 个 timeout/log 限额的预期 SIGKILL (-9)。
另有 leader 创建的一个后代，由 group cleanup 杀死并以 pidfd/不存在检查确认退出，
没有把它冒充 parent 直接 wait/reap 的 child。测试内另执行 5 个静态 Git 命令。
没有真实编译器、链接器、.NET 或生成目标。

限额 probe 在 parent `resource.setrlimit` 被 mock 时仍独立测得 child 的
2 affinity CPU、AS 1 GiB、CPU 3s、core 0、file 16 MiB，证明没有被 parent mock
遮蔽 setter。测试 child 使用既有 per-invocation wall bound；
审查 harness 本身限制为两 CPU/AS 1 GiB/core 0/CPU 35s/file 16 MiB、wall 60s，
只取更紧继承值，没有扩大生产或测试预算。

本次没有不明退出或测试 setup 修正。作者报告中较大 harness exit 137 的运行
仍是原因未明 INCOMPLETE，不算 PASS，也不推断为产品失败或 OOM。
作者四个完成命令的 122 distinct methods 不是一次组合 PASS；
本次未重复全 122、52 E3、15 link 或主线全兼容套件。

## 身份和剩余边界

验证后 export 全部匹配：

| 输入 | Bytes | SHA256 |
| --- | ---: | --- |
| task | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |
| runner | 130719 | `716e71155028ebb2b9c34cdbe2d645834d54c67a0b115ade15d752ca5cd70748` |
| private | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |
| E3 | 84711 | `de52c6880393f411b5890f519d3ac37b0d2509904222ed2958b1154aedd977d2` |
| link | 44197 | `09d53cb910ed8bf27f688c9c7fdfec1fa4923791f7e927680752782b736d58cf` |
| patch | 5847 | `8c037e032d2d861f3d8e45467172e316af3b1e991f054337b05d29e968be0df8` |
| private catalog | 1614 | `d4ee6d2da98ec2edd69c5ba80a151e09124de92f386207f683ce63a16128e0e1` |

E1 profile helper/static treatment catalog、declaration union 未变。
实际 C# 输入仅原固定 337478 B cohort，无其他 SDK/header closure 读取；
未作 source/artifact/package 树扫描、PCH/object/binary rehash。
仅新增此审查报告，未修改 main/作者/E5/ORIGINAL/used snapshot/诊断 registry。

没有 Docker/socket/HEAD/extraction、完整准备/.NET/UE compiler/preprocessor/
linker/driver/GPU、网络/安装/系统配置变更。
未认证真实 SDK/package/source availability、私有 DLL、C# 兼容性、真实 final-link
形式/provider 或最终 T8 canonical cohort。
协调者仍须完成精确 helper/diagnostic pins、集成套件、最终输入冻结及实际执行验收；
本次不授予 runtime/product/GPU 接受。
