# Daemon 语义 fixture 纯离线 A 独立审查

审查日期：2026-12-05，America/New_York；文件名沿指定20261206。
任务 `task_e0f0d477ba01` / dispatch `ctx_2c58bf7587d7`。

## 结论

对精确候选 `bb450e32c88a3c11f31bef6982dbb6bbd651d7f5` 未发现具体正确性问题。
最终完整21方法一次通过，独立重建的完整archive与候选逐字节相同。
可接受其声明的固定data-only packet/离线诊断范围；
不是daemon来源、live语义、loader/create兼容、transport完整性或capture授权。

本审查不关闭 `73f90b2` 计划独审中的HOME/CLI-AS/create-UNKNOWN问题。
那些属于P/F计划及未来实现，和本次纯A分开；没有读取或审查作者尚在修改的计划。

## 精确输入与保全

起始reviewer HEAD `73f90b2171295367022c057f501c053a86eaec8a`、工作区干净。
候选父提交为 `70e67b49cf6f7f76d07b35198330175c826a4cfd`。
未merge/cherry-pick作者/root历史，使用精确Git三文件最小export：
`/tmp/carla-daemon-a-review-kVIDnQ`。

| 新文件 | Bytes | SHA256 |
| --- | ---: | --- |
| scripts/carla/daemon_semantics_fixture.py | 22936 | `d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd` |
| tests/test_carla_daemon_semantics_fixture.py | 32751 | `f6af4586990b13b772e7a453cb8b3b8dce3e53a6e3ddc6f4deef94cbfa09114c` |
| docs/carla-daemon-semantics-offline-implementation-20261205.md | 17160 | `d3de5dfbce8ed962fd4b811f01b78561884e268f26e5ac0a0bd3d25b7276b6d4` |

完整父到候选name-status只有三个A，所有既有tracked内容不变。
额外对private/inventory/runner/task、metadata module/tests、config/Makefile执行
`git diff --exit-code`亦为空，exit0。
旧helpers、schema、capture、registry/catalog、Makefile及报告没有因本候选改变。
本轮只手工新增本独审，不改实现、测试或作者报告。

## Packet 与 reader

module第235-246行固定生成10节点layer、规范config/manifest及外层archive。
第267-312行reader按原始512B头解析，不调用生成器重新产生tar后只比较hash：
独立检查unsigned checksum及其编码、USTAR/magic、所有八进制字段、
uid/gid/T0、保留字段、路径/type/link/payload/数据padding及结束全零。
第327行起要求外层3个regular0600、固定顺序，内层恰好10个固定节点，
重算D/C/A及config文件名、rootfs DiffID和规范manifest。

字段必须是唯一固定表示：不接受base256、替代NUL-only device字段、
PAX/GNU/hardlink/设备/外层link、extra/duplicate、路径逃逸、执行位文件、
非零padding、截断或尾随。layer里的FIFO/symlink只是tar记录，不生成宿主特殊节点。
该reader共享固定契约常量及config形状，但tar验证机制与TarInfo生成分离；
下述外部重建与标准库结构检查又提供独立交叉验证。

独立脚本 `/tmp/carla-daemon-a-independent-packet.py` 按原计划手写512B字段，
用预先有界bytearray写入headers/payload，规范JSON独立编码；
没有调用TarInfo、候选`_header/_tar/_json/_config`或作者测试的重建函数。
10内+3外、相同T0、两个普通payload与所有link目标均重新写出，
随后比较完整20480B，而不只对照作者hash。

| 独立结果 | Bytes | SHA256 |
| --- | ---: | --- |
| archive A | 20480 | `57dd6fd42950900d245ca908258f75488dcda1d777fdecb18c51bdeaa44290c8` |
| config C | 541 | `7f6ad43dc488137cc4b3576d7156093395a86ad8a7a6ea3f4656158860efa630` |
| layer D | 10240 | `659d92fecdcbfbf4524971ad00d77aa6efb4d488b12dc34ee5048c06497c9570` |

`full_archive_bytes_equal=true`，manifest121B，外3/内10。
image ID仅为该config内容身份的期望值`sha256:C`，没有daemon接受证据。
直接suite还验证两次生成一致、两组普通私有临时文件逐字节一致，
并用stdlib tarfile仅作结构读取，未extract。

## 固定诊断协议与证据绑定

第389行附近request builder只接受外给完整64小写hex ID、真实int0..12，
固定`/v1.53`/Host/path；没有任意path或从raw推断身份的入口。
固定26对输入由ordinal重建before/after和case，不接受少行、多行、重排或自由phase。
这与原41父路径metadata parser分开，没有扩其whitelist。

第433-464行HTTP parser要求受限完整CRLF headers、固定cohort、
200或400..599；redirect、实际body/chunk/不支持framing、控制字符、重复/超限拒绝。
它是本fixture的窄语法，不宣称通用HTTP实现。HEAD错误Content-Length可非零，
只保存声明值与实际body0，不补写假想JSON。

第399-430行验证T0时区等价、零小数、真正int、精确五字段/GoMode/target/basename。
目录size只是0..2^63-1内观察，其他case size固定。
before/after保留原stat文本并比较，所以等价时间但mtime表示漂移仍拒绝；
Date等非语义header可变，真实raw照样保留。
祖先link后child普通不等于祖先普通；symlink/FIFO的200不成为生产目录成功。

第467-501行对loop/ENOTDIR只返回无stat的UNCLASSIFIED诊断，
missing固定404；它们若200则失败。并未从合成500猜测真实daemon的具体HTTP映射。
`headers_complete=true`只表示输入header语法完整；
`transport_complete`和`timed_out`始终null，不把给定raw臆测成完整未超时的采集。
截断/不符合raw抛错；调用者仍持有原bytes，未来transport必须先独立保留原退出/
超时/部分raw，不能把A当成capture或失败证据持久化器。

第504-560行从每条raw重新生成parsed row、bytes/SHA/headers/stat/分类及计数，
比较两个phase语义字段，再重建整个规范envelope。
validator要求原canonical bytes、解析后canonical bytes和重建bytes完全相同，
因此bool/float、额外/重复字段、账面计数、origin/status/权限/phase/path变造均拒绝。
per-response16KiB、request512B、stat8KiB、26条及总raw512KiB先封闭输入规模，
envelope另限1MiB；JSON还限制depth/成员数/int并拒绝float/nonfinite。

两种origin都只是caller标签。SYNTHETIC最高仍是SYNTHETIC，
RECORDED_UNATTESTED最高仍是FIXTURE_OBSERVATIONS_UNREVIEWED，
daemon_provenance/live_semantics保持UNVERIFIED，三个授权必须真正False。
协调地重标一套synthetic为recorded不能产生来源认证；
外部expected origin参与重放，不能仅篡改保存row蒙混。
source_binding明确EXTERNAL_REVIEW_ONLY_NO_EXECUTION_AUTHORITY，
packet不自签代码身份，更不授予image load执行权。

## 实际执行

首先且仅一次执行最终完整21方法：

```sh
timeout --signal=KILL 20s env PYTHONDONTWRITEBYTECODE=1 \
  python3 -I -B -S /tmp/carla-daemon-a-full-runner.py
```

wrapper在测试导入之前收紧限制，不使用setUpModule污染shared discover。
实际affinity `[0,1]`、AS1073741824、CPU10秒、core0、file16777216，
soft/hard均与继承值取更紧者，wall20秒。
实际**21 PASS / 0 skip / 0 failure / 0 error / 0.292235s / exit0**；
unittest显示0.292s。该结果包括最终transport未知字段/OWS修正后的精确候选。

随后在相同限制下运行上述独立packet脚本，exit0、完整bytes相同；
这是独立正向重建，不是新增unittest方法或第二次21项suite。
未发现需要新增缺陷复现的实际缺口，未添加额外负例或修改测试。

suite输出还独立匹配：
plan14226B / `8a742df86c1fcebde9c272e5c378f479c85a984a92e28a6f1fa4fb7a3c61aa0a`；
synthetic envelope44586B /
`751f9db0aa2e9a42de45a4dcbbe44376db42d5cf877cc695b68ed436b4b58531`。
该envelope只是26条合成观察，未发送任何HEAD。

作者首轮20通过/1失败的合法尾随SP负例历史保留在原实现报告中，
不作为通过记录；本轮没有重写它，也不把作者后续21项/身份探针累计为自己的结果。
本轮没有未预期失败、setup error或skip。

其他实际命令为Git status/rev-parse/show/stat、精确三文件export、
新文件SHA、旧文件diff，及默认`git show --format= --check bb450e32`；
身份/whitespace/diff检查均exit0，无策略豁免。
export是Git源码副本，不是装载或解包生成的fixture archive。

## 副作用与剩余边界

module没有filesystem/process/socket/CLI/plugin入口，也不import旧helpers。
直接测试禁止extract、mkfifo、symlink、Popen/socket/create_connection后，
实际生成/reader/观察重放仍通过；module正文在显式I/O被禁止时也可执行。
stdlib代码加载不被误称为daemon访问。
普通临时文件仅由测试创建并清理，所有特殊节点只在内存tar中。

本轮没有daemon/宿主来源、旧attempt、third_party/SDK/NuGet或系统配置读取，
没有Docker/load/create/真实HEAD、原生编译、.NET/XML/UE/link/CARLA/RPC/GPU，
没有网络安装、系统修改或生成目标执行。
只新增本报告，不修作者/root，不改旧报告或冻结证据。

P/F、HOME/CLI-AS/create-UNKNOWN计划问题继续单独修订与审查。
真实daemon provenance、image-store/loader/create兼容、容器归属/never-started、
live响应/错误映射、transport完整性和cleanup都未通过。
T7.5/T7/T8/T9及live保持OPEN/PAUSED，
生产14/41/82/38与120秒原边界未使用、未扩展；
本次A的CPU成功不解除任何production/capture授权。
