# Metadata 离线 profile 独立代码审查

日期：2026-12-05，America/New_York；文件名沿指定20261206。
任务 `task_b2d788722a5b` / dispatch `ctx_8f93a4d65040`。

## 结论

对精确候选 `9599b7b07fd013061e25debdc0263bb22955d89e` 未发现具体正确性问题。
本次一次执行最终完整16方法全部通过，关闭作者“完整16后又改长度收尾、只复验4项”
的最终完整输入验证缺口。可以接受其声明的纯离线parser/profile范围，
不能认证真实daemon兼容、metadata可用性、生产capture或T7.5完成。

没有新增独立负例：未发现需要额外复现的具体缺口；原始失败、synthetic、
legacy、边界与授权变造由最终16项直接覆盖，没有重复旧大套件或制造更大的通过总数。
旧设计独审 `6bc144d`、作者 `f4206eb` 及其失败历史均保持。

## 精确版本与工作区

起始HEAD `6bc144d30d973d8a890b47f5f73bfb6e37ae3af7`，工作区干净。
按任务仅cherry-pick上述三新增文件提交，本地为
`85a01b7`；未合入作者或root merge历史，未手工修改实现、测试或作者报告。

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| scripts/carla/metadata_parent_profile.py | 10729 | `dd8c4a65e1db113dfd303ffba875ed2924c66cef89771a40054fc52068f9de78` |
| tests/test_carla_metadata_parent_profile.py | 22046 | `5a9153d73c4fdeae3e42f98be2d9115241f50aede29feb8ce3e9476c36195da9` |
| docs/carla-metadata-offline-profile-implementation-20261205.md | 13952 | `5d1d8941fb55aa67536d86610c48fd136a80320c4fd084688c039acdd3ab1245` |

预检发现reviewer旧基线不含ue_private_link_ubt/inventory helper，
runner/task也属于更早版本；wc/sha预检exit1、缺文件sed为exit2。
这是既有工作区依赖状态，不是新候选运行失败。
没有在错误依赖上运行suite或添加兼容shim；从精确候选Git对象导出
module、tests、原legacy helper到
`/tmp/carla-metadata-profile-review-FVsbmx`，核对完整字节后执行。
工作区只保留获准cherry-pick的三个新增文件及本独审，没有补入旧生产依赖。

候选相对父提交的全量name-status只有三个A；
指定旧private/inventory/runner/task、metadata tests、config与Makefile的diff为空。
它们在候选Git对象中的身份为：

| 未改变的旧生产文件 | Bytes | SHA256 |
| --- | ---: | --- |
| ue_private_link_ubt.py | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |
| inventory_private_ubt_metadata.py | 40264 | `691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d` |
| run_isolated_baseline.py | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| isolated_build_task.py | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |

没有修改现有schema1、capture、cohort、registry/catalog或既有tests。
本轮未读取任何attempt叶；采用测试中已封存的raw常量，
其request/response SHA由直接测试与既有设计证据一致地校验。

## 显式选择与历史重放

module第25-28行只接受两个精确str profile ID，不从header/schema推断选择。
第55-63行先调用原builder验证full lowercase64-hex ID和固定整数index；
legacy直接返回原unversioned bytes，候选只加固定`/v1.53`前缀，
没有用户提供version/path/host、自动升级、降级、重试或transport入口。

第124-135行的legacy parser直接委托原parser；
第195-199行的legacy validator也直接委托原schema1。
标准测试对全部41 index与四个旧API值比较序列化输出，
完整schema1 before/after同样逐字节等价，未向旧row添加候选字段。
保存的原unversioned29.2.1 raw在legacy继续报原cohort错误；
在候选先因versioned request不符拒绝，未改写或重新解释旧raw。

候选schema2绑定upstream commit、Linux、request policy、requested API1.53，
独立记录daemon advertised API1.53/Server/OS；这些只是待验证的文本契约。
`_tags`固定`PARSED_ONLY / SEMANTICS_UNVERIFIED`，
build/capture/production_authorized均为真正False。
跨profile/schema、状态升级、int0替代False、float替代integer及任一伪授权均拒绝。
没有把synthetic规范请求或合法header当成来源认证。

## 复算与分配边界

第85-121行HTTP/stat解析只处理bytes且先检查raw16KiB，限制100行、
direct HTTP/1.1 200与合法header；大小写重复、body/chunk/redirect、截断/超限拒绝。
stat encoded长度先限界，解码最多8KiB并要求canonical base64；
JSON duplicate/nonfinite/异常深度拒绝。五字段精确，size/mode为真正int，
GoMode仅目录位加0777，basename/linkTarget/时区时间格式及有效日期均核对。

第146-178行要求before/after各41行，先检查两个base64字符串的type/字符长度，
再ASCII编码、规范解码、按预期ID/index重建请求并重新parse。
第166行使用原`legacy.same`的逐类型/字段比较，绑定整行所有字段；
它是递归比较而非先json.dumps调用者输入，额外字段或过长不符字段不被序列化。
之后累计实际request/response/decoded-stat bytes，并比较两阶段stat/daemon。
第210-211行把重算counts与retained counts再做精确类型比较；
常量82由两个已验证长度41的集合绑定，不是信任输入的请求数。

`candidate_evidence`第182-192行也先完成上述重放才json.dumps，
然后再走bytes不超过4MiB的完整validator。不是仅靠分配之后的4MiB检查：
成功重放已经限定82个精确row、每个raw/encoded字段上限和固定小字段，
没有保留任意额外字符串进入序列化；每行base64上限约27KiB加固定有界字段，
总输出因此有界。过长raw字符串在ASCII/base64 decoder之前拒绝；
最终测试通过mock禁止decoder到达，验证了6000字符request的早拒绝。

候选envelope精确绑定image、预期container ID、source root、limits与raw重放结果。
如果一套全新synthetic raw/parsed/counts彼此一致，只能得到离线解析结果；
纯parser不能证明其来自daemon，代码没有给这种成功添加生产授权。

limits中的14/41/82/38、7 control、120秒及原流/条目/PAX边界均保持。
模块仅验证自己看到的HEAD集合和bytes，不执行生产deadline，也不假称已累计
control/copy/PAX或获得14个metadata文件；真实collector的共享记账没有被替换。

## 导入和执行范围

新module仅标准库与固定相对legacy导入，没有main/capture/execute、
外部路径权限、Popen/socket调用或动态plugin加载。
旧legacy helper的顶层是标准导入、常量和定义，没有执行capture。
直接副作用测试在新module正文/reload/parser操作时使
open/os.open/Path.open/socket.socket/Popen立即失败，并确认runner/task/inventory
未被导入。正常Python代码加载不被错误称为production I/O。
本轮没有运行完整capture入口、联网、Docker或任何语义容器fixture。

## 最终完整执行

使用review-only wrapper：

```sh
timeout 20s env PYTHONDONTWRITEBYTECODE=1 \
  python3 -I -B -S /tmp/carla-metadata-profile-runner.py
```

wrapper只将精确临时export加入sys.path并加载
`tests.test_carla_metadata_parent_profile`，没有加载其他suite。
实际计划16、运行16，**PASS / 0 skip / 0 failure / 0 error / 4.506s / exit0**。
打印的实际限额为affinity `[0,1]`、AS1073741824、
CPU10秒、core0、file16777216；每项soft/hard均与继承值取更紧者，
外层wall20秒。没有native编译、子transport或socket。

该一次完整结果包含最终长度收尾代码，不能与作者较早16/4.493s、
后续4/1.197s累加；本轮没有把预检缺文件当成suite失败或悄悄排除方法。
没有新增独立负例、没有扩大方法数、没有执行旧大套件。

其他实际检查包括：

```sh
git status --short
git cherry-pick 9599b7b07fd013061e25debdc0263bb22955d89e
git show --format= --check 9599b7b0
git diff --name-status 9599b7b0^ 9599b7b0
git diff --exit-code 9599b7b0^ 9599b7b0 -- <指定旧生产文件和config/Makefile>
sha256sum <三个新文件及精确export>
```

默认提交空白检查exit0、旧文件diff exit0、全部新身份与给定值相同；
没有whitespace策略豁免。预检错误及处理方式已单列，最终suite无未预期错误。

## 仍开放的门槛

此离线profile未接入production registry/capture，root后续Makefile接线与集成自行审查。
真实daemon provenance、live HEAD/Lstat/error/view语义fixture、
新capture及来源封存仍须另行授权，不能借合法parser输出解除。
旧失败attempt、旧报告和旧raw不变；没有读取其807B叶或其他叶，也没有新HEAD。

T7.5仍OPEN；SDK/package/XML求值、.NET/UE/link/CARLA/RPC/GPU均未授权，
production14/41/82/38、120秒和原流限额不扩展，运行PAUSED边界不变。
本独审只新增本文件，不修作者代码、不改root软件或旧证据。
