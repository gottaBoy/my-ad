# 剩余能力实现契约

日期：2026-12-05。用户要求完善 TODO 并全部实现。
本契约将后续代码工作启动，不把执行报告、源码审查或待办清单本身当作能力完成。
GPU/CARLA 实际运行沿用现有暂停状态；可以准备其代码、测试和证据入口。
用户随后明确要求“给出完全实现的todo，多agent实现”。
完整任务映射见[完整清单](carla-full-completion-todo-20261205.md)，保留原21项计数，
按实际依赖实施，不以新清单或局部compute通过声称全量CARLA兼容。

## 并行工作与冻结输入

E5 `ctx_999b3dc6b05b` 已完成真实新副本准备，4895 秒 / 原始退出 0。
actual run 为 `baseline-20261205T084812Z-d4702f2c765e4af3bfa6652e1752a46e`，
schema 2 / `ISOLATED_BASELINE_PREPARED` / errors 为空。
来源、独立 inode 和完整 hash 验证为 true，atomic snapshot 仍 false。
协调者独立核对小 receipt/overlay SHA 和四个封存文件大小。
E5 现已完成：T2 镜像头来源通过，真实 NoLink BUILD_FAILED /
UBT-task-container exit 6 / host CLI exit 1，来源/封存保全和容器清理通过。
报告作者 `c11d4af` 以 `a837596` 合入；T3/T4 未通过，旧已用输入不重封或重试。

E5 继续使用 [执行前记录](carla-ue-compile-execution-preflight-20261205.md)
中的六份固定执行文件及其 catalog/Git 输入。
T7/T8 在既有隔离工作区实现，不改运行中的 main 执行字节、ORIGINAL 或旧副本。
作者可在自己的分支合并当前 main 取得依赖，保留已有未提交内容。
协调者在 E5 退出之后才合入会改变其执行输入或校验依赖的实现。
若新实现改变 canonical 头，后续真实验证另冻结新 catalog 与新输入版本；
不能把旧 E5 的结论套用于新代码。

| 工作 | 修改归属 | 可先执行的验证 | 后续依赖 |
| --- | --- | --- | --- |
| T7 最终链接流程 | runner/task、必要的准备 profile 映射、独立链接证据 helper、构建测试 | 小型真实格式/合成执行 fixture、旧 profile 回归、实际 helper 加载 | 实际链接等待 T3/T4 和最终输入版本冻结 |
| T8 线程启动与运行前提 | canonical W 服务、相关 CPU/native fixture/checker、实际 UE 接线提案的必要窄修订、运行前提报告 | 有界真实 CPU 线程、失败注入、无异常/无 RTTI 编译与确定性交错 | 修改过的 UE/头需要重新固定后编译；其余运行前提须独立证据 |
| 协调者 | TODO、共享契约、学习入口、集成与版本冻结、任务顺序 | 核对作者/主线身份、聚焦组合测试与独审 | 不提前关闭未执行或未证明项 |

两位作者不能互改文件。交叉 API/新头安装路径/版本映射须先发协调者确认。
不新增第二份队列、伪装执行记录或独立模拟协议来替代实际组件。

实际编码任务均已收到 `ready` 回执，复用既有工作区：

| 工作 | Dispatch | 工作区 |
| --- | --- | --- |
| T1-T4 / E5 实际执行 | `ctx_999b3dc6b05b` | `carla-ue-compile-plan` |
| T7 最终链接实现 | `ctx_e9c3fc39a822` | `carla-e2-compile-runner` |
| T8 线程启动与运行前提 | `ctx_706a57d619a2` | `carla-ue-worker-wiring` |

以上是首轮派发身份，回执只确认任务交付。当前 T1 已返回 prepared，
T7 已交付待审代码，首批 T8 已合入主线，后续资源任务为 `ctx_8c11b374f91c`；
具体状态见下文及 TODO。没有新增工作区、没有中断 E5 或修改其固定执行字节。

## T7 固定链接配置

实现唯一显式执行枚举 `ue-gbh-compile-link-20261205`。
它沿用固定 CarlaUnreal/Game/LinuxArm64/arm64/Development；
与已审查 NoLink 的 UBT argv 差异只允许去除末尾 `-NoLink`。
任何其他 argv/输入变化必须有具体理由、固定版本与审查，不能开放命令 CLI。
旧 control、dotnet 与 compile-only 枚举行为保留。

输入 treatment 可以保持编译标记及五个 target-wide 宏不变：
链接产物不自动获得运行许可。prepare receipt 的 treatment profile 与执行 profile
的映射必须显式、固定、严格校验，不作自动选择或通用 profile 兼容。
不得重复构建 E5 已使用的 snapshot；真实链接使用新准备的独立输入，
其来源/catalog 版本须与最终被验收的源码一致。

T7 提问 `msg_b28ecb27c428` 的固定 discriminator 已接受：
准备 CLI 的新 link 枚举产生 schema 3，字段集合严格等于 schema 2 加
`execution_profile="ue-gbh-compile-link-20261205"`；
`profile` 仍为既有 compile-only treatment 字符串。schema 1/2 保持原行为，
link runner 只接收这个 schema 3 固定组合。
schema 3 另在 selected-scan 前遗漏下面两个精确 Carla 路径，
并把确定性原因写入 selection/cache policy：

```text
Unreal/CarlaUnreal/Binaries/LinuxArm64/CarlaUnreal
Unreal/CarlaUnreal/Binaries/LinuxArm64/CarlaUnreal.target
```

静态 catalog 和 17 项 treatment 源字节不变；overlay receipt 仍如实绑定本次
base/effective manifest，不伪称旧 receipt 字节不变。
准备/构建前必须拒绝这两个旧最终产物、额外文件和已有构建 attempt，
不能把 E5 schema 2 或任何已经使用的 link snapshot 转为 fresh。

只有以下证据齐全才可 `LINK_PASS_PARTIAL`：

- 实际 UBT/container 成功，资源监控、原始来源与封存输入保持。
- 真实最终链接工具/response/cwd/environment/input libraries/object/PCH 与输出身份。
- 真实六 TU/PCH 编译证据按最终固定 cohort 验证。
- 新 ELF64/AArch64 目标与正确 target receipt，保留完整执行退出及输出。
- 链接参数没有静默忽略未解析符号；线程依赖解析由实际最终链接及符号/依赖证据
  说明，不从一个手工链接的小程序推出整个 UE 目标已通过。

新增证据 helper 如有需要应为无 CLI 的相邻模块，不引入循环 import、
import-time 宿主扫描、任意插件/执行器/path 注入或弱化 response 解析。
保持所有已审查资源/无网络/无 GPU/readonly/工具 pin/seal 约束，
链接产物不执行。证据界限依然保留 full-action binding 与 runtime 未证明。
实际 unsupported linker/response 形式应形成具体诊断和窄修订。

T7 提问 `msg_39f682ac06a4` 的派生命令范围已接受：
最多 36 个 E3 编译/预处理命令，加一个去重、唯一最终目标的受控 clang++ 链接重放，
合计最多 37。重放从 after inventory 的实际最终 rsp 建立，
保留已验证 flags/输入/cwd/environment，仅重定向最终输出，
另加固定 lld map/cref 诊断文件；派生参数差异和 map 必须封存并由 host 重建核验。
另明确允许同一次最终重放的固定 `-Wl,--trace` 输入跟踪，
只写入既有有界 stdout 供 provider/input 核对，不增加命令或放开任意诊断参数。
E3 与 link 的派生产物合计仍不得超过 16 GiB，共享构建总 4h、
原磁盘增长、hash、单文件与日志预算。
ELF/DT_NEEDED、动态未定义符号版本、map 与线程符号来源可使用有界 Python
结构解析，不增运行目标或 symbol-tool 命令。未知结构明确未完成。

独立镜像 link input 只限当前已有的 `IMAGE_LINK_INPUTS` 两个精确文件；
若确需补复制/封存入口，作者先给出具体固定 tar/成员/限额方案，
不能开放任意镜像库根或以 host `/usr` 代替。其他未知镜像输入仍拒绝。
去掉 NoLink 会恢复 UBT metadata/post-build 行为，作者必须核对固定规则、
项目及插件中的相关动作；不能使 profile 自动运行生成目标、shader/device probe
或任意新脚本。需要额外固定 UBT 选项时先报告确切本地声明/语义并修订契约，
不猜不存在的 CLI flag。

T7 后续审计 `msg_060ca560cef9` 已发现当前固定 UBT 的实际阻塞：
LinuxToolChain 使用 `--unresolved-symbols=ignore-in-shared-libs`，
最终链接通过生成的 shell 脚本及 dump/debug 命令执行；
BuildMode 的单一 ActionTypeFilter 不能同时保留 compile/link/metadata 并排除 poststeps。
当前旧工具 cohort 的生产链接预检必须明确未完成，不能绕过后假称通过。

已分配 T7.5 作为下一工具版本的窄实现：
仅从固定 UE HEAD 的 `Platform/Linux/LinuxToolChain.cs` 和
`Configuration/UEBuildTarget.cs` 生成可审查的私有工具补丁，
使该专用工具严格报告未解析符号、用固定 clang++ 直接执行最终链接 action，
并使 `CreatePostBuildScripts` 对该专用工具不产生自定义步骤。
这里的相对路径均位于 `Engine/Source/Programs/UnrealBuildTool/`。
原始源码/DLL、旧 profile 与当前 E5 不变。

作者须提交原/处理后源身份、窄补丁、离线 no-restore 工具构建与封存方案及代码；
先核对真实 csproj/assets/依赖，不安装或下载。
修改源文件不等于修改了正在执行的 UBT DLL，必须另证明私有 DLL 的实际构建与来源。
工具构建的具体路径/额外固定命令/预算/工具源 seal 仍需明确修订和独审，
此前批准的 schema 3、37 个编译/链接证明命令不能被默默扩展。
不得把这项待实现工具方案写成当前实际链接或新工具已通过。

后续 `msg_311fa7cd354d` / `msg_52b2380572c9` 的纯实现范围已明确批准：

- 新 helper `scripts/carla/ue_private_link_ubt.py`、
  `patches/ue-private-link-ubt-20261205.patch` 和独立
  `config/carla/private-link-ubt-20261205.json`，不改旧 E1 catalog。
- 私有源/产物只在新 `/output/private-ubt` 树；唯一 bootstrap 为固定 dotnet
  `build <固定私有csproj> --no-restore --configuration Development --maxcpucount:2 --nologo`。
  实际 csproj、输出布局、ProjectReference/import/target/assets/package 闭包和
  DLL/deps/runtimeconfig/shared assembly manifest 必须冻结与复核。
- 第三个私有修改源为 `Shared/EpicGames.Build/Unreal.cs`：
  它不是已证明的 5502950 Git blob，记录实际 dependency snapshot 原/处理后身份。
  RootDirectory 固定绑定 `/workspace/unreal-engine` 和已验证的 Build.version；
  UBT DLL 固定为 `/output/private-ubt/bin/UnrealBuildTool.dll`，
  child WriteMetadata/DynamicCompilation 不得退回 stock DLL。
  不接受任意 root override、ambient assembly 或伪造 Git 来源。
- 派生证明/工具构建上限为 38 个顶层调用：原 36 个 E3、1 个链接重放、
  1 个 bootstrap；另有既定 1 次主 UBT 构建。这不是所有子进程数量的上限，
  所有进程树继续受 pids 512、CPU 2、memory 32 GiB 和共享 4h 约束。
  私有工具副本/产物与 E3/link 派生文件共同计入 16 GiB，不新开预算。
- 只允许为现有两个精确 `IMAGE_LINK_INPUTS` 追加 stopped-container cp，
  只读保存到 `/task/image-link-inputs` 并独立封存完整镜像路径 manifest，
  task 复核实际 image 文件、host 只复核独立副本，不使用 host `/usr`。
  builtin 与两个 archive 的三个 stream 共享 160 MiB raw、16 MiB metadata、
  64 KiB PAX、16384 条目、128 MiB payload 和 120s；
  builtin 单文件仍 8 MiB，archive 同时受剩余 payload 和 8 GiB evidence cap 约束。
  固定 basename/root 映射，拒绝 links、special、extra、drift。

实际 assets 包含不可直接使用的 `/root/.nuget` 路径。
离线 package 闭包尚未独立封存，不能把 `--no-restore` 当作依赖已经可用。
若需新的缓存取证，先给出 assets 导出的精确 package ID/version/path/count/byte
清单和固定 seal/映射方案；不复制任意 `/root` 或全局缓存、不安装或下载。
当前批准的是代码与 fixture，实际 bootstrap/新工具执行仍待独审及输入冻结。

T7 assets 初步读取为 328125 B /
`1d8a17e42c5b26fef9f7f759275215d4103bbc898144290fa046c96f6ba5e55d`，
单份声明 114 个 package ID/version、3764 个 listed files；
不能据此声称已经覆盖八个 shared project 的完整传递依赖。
问题 `msg_436163e03bdc` 已授权继续有界读取八份引用项目/assets/import，
冻结真实传递 union、父边、框架/RID/角色和缺失/逃逸诊断。
实际 package 内容/提取/可读性尚未认证；未知 import 或额外依赖不能被省略成通过。

传递声明实现随后以 `4adbf27` 提交于作者分支。
独立声明报告 `config/carla/private-link-ubt-assets-20261205.json` 为
824466 B / `35ad8f17e6367c4c482382e0f7ddaeae1624ee811504345ad511de733ac7e082`；
它不是执行输入权威，状态 `DECLARED_ASSET_UNION_INCOMPLETE`：
11 projects、123 package/version、4094 listed paths、1139 role records、75 parent edges，
仍有 14 个未读 package import、139 runtime-target roles 及未知属性/SDK 求值。

问题 `msg_530c5a459792` 已固定 14 个 metadata 路径的实现 API。
路径只能从该报告的精确集合按严格整数 index 0..13 取得，
移除 `/root/.nuget/packages/` 后映射到
`attempt/input/private-ubt-package-metadata/<ID>/<version>/<relative>`，
task 只读 `/task` 副本，不读取宿主或容器 `/root`，不提升 UID/caps/权限。
每文件 64 KiB、合计 1 MiB、14 个文件；取证与此前各 image stream
共享原 raw/metadata/payload/count/120s/磁盘预算，不新增通用 executor。

portable manifest 的严格字段为：
`schema_version=1,profile,status=METADATA_COPIED_UNEVALUATED,declaration,image_id,
container_id,source_root,inspections,files,parent_evidence`。
declaration 为上述完整报告 identity，source_root 为精确 `/root/.nuget/packages`，
inspections 的 before/after 是保存的原始 bounded inspect JSON identity。
files 按完整 source_path 排序，行只含 `source_path,relative_path,bytes,sha256`，
要求精确 whitelist/path/整数/完整文件集；不序列化任意本地根目录。
parent_evidence 绑定下一段固定 HEAD 取证的 exact schema/文件 identity，
host 重新解析 raw 字节及所有派生字段，task 仅复核传入的只读 seal。
只复制元数据不表示完整 closure，也不允许直接执行 XML targets。
DTD/entities/property functions、UsingTask/Exec、未知 imports/properties/任意 targets
均拒绝；新 import 需要更新精确 cohort 与审查。

问题 `msg_695ba28bfbce` 另允许实现固定只读 Docker archive HEAD：
只通过已有 `unix:///var/run/docker.sock`、受控 full container ID，
对 14 路径导出的精确祖先集合逐项 before/after 查询。
无请求体、不跟随 redirect，不开放其他 socket/HTTP endpoint/CLI。
每个 path 必须规范且无尾随 slash 或 `/.`，检查每个祖先作为最终叶节点的
directory/symlink/linkTarget/name/mode；Go FileMode 高位不能当作 POSIX mode 解析。
raw HTTP header 16 KiB、decoded stat JSON 8 KiB、严格字段与重复键/base64/状态码检查，
最多两倍固定祖先数请求；请求、raw response 与保留 metadata 仍计入原共享预算。
保留 exact raw HEAD 字节、路径、parsed stat 与完整容器前后身份，host 独立复核。
该 stat 不含 inode/dev/ctime，不宣称原子目录快照，也不防御外部特权 Docker 篡改。
必须记录实际服务端 API/build 信息和支持语义，未知/不支持时保持未完成。
源码语义核对限于公开 Docker API 与 Moby v27.5.1 `containerFSView.Stat` 的 Lstat 行为，
没有用它证明本机 daemon 一定是该版本。
当前只实现/fixture，没有实际 Docker metadata 请求、package 提取或工具 bootstrap。

T7 作者须交付可运行代码及聚焦测试，不能仅交付本节的另一份计划。
最终 canonical 更新导致 catalog 改版时，由协调者串接冻结与执行，
不在作者分支猜测尚未交付的新哈希。

### 异常终止后的宿主失败保留

问题 `msg_2a33c5833b58` 已通过回复 `msg_2c17c5f4f95f` 批准隔离实现与 fixture。
OOM/host monitor kill 可能阻止 task 执行失败清理；宿主只能在同一固定 attempt
的 ancestry/ownership pins 保持，并且精确 owned container 的
`cleanup_container.stopped=true`、`removed=true` 后处理三个固定派生目录。
停止、移除或路径身份不确定时仅记录 INCOMPLETE，不执行文件修改。

沿用共享 16 GiB、已有 I/O/count/time 限额和一次有界清理；
已经完成的 task 清理只需核验及只读重计，不逐阶段续开预算。
无法重新验证的 private proof 原始字节保存到固定
`failed-private-ubt-provenance.json`，宿主失败报告另记 verification=INCOMPLETE、
原因与原 descriptor；不能保留仍像成功的旧 seal，也不能覆盖已有 backup。
先以 no-follow/exclusive 方式完成备份并复核身份，才移除旧成功名称。
proof 的路径 map 须符合固定 source/bin/generated 范围，既有来源与输出字节保持；
必要证据自身超容量时显式报告不可能满足，不以截断必要证据伪造总量合格。
原始子进程退出缺失时记 UNKNOWN，保留实际 attach/container/OOM/stopped 证据。

该分支只能保留失败，不能授予 LINK_PASS、改写原始退出或重签副本。
具体 OOM/kill、停止失败、路径漂移、proof 漂移/损坏、backup 冲突、重复清理、
必要证据超限及重计不符的回归须由作者交付，再独审；当前未完成验收。

T7 随后以最终 `43528369a459782978d7f38895773f02cf5fdb23` 正式交付，
作者三模块合成协议组合 208 方法通过、无 skip、45.670 秒；
包括固定 metadata HEAD/封存和 task/宿主共享失败保留。
独审 `ctx_8ad0f67c0c77` 已复用既有工作区完成，
报告作者 `de09fee` / 主线 `38babed` 关闭原容量 P2，另报告两个 P2 和两个 P3。
协调者核对四份最终源码身份及干净状态，未合入 E5 的活动执行文件。
真实 image metadata/package 可用性、完整 source/SDK/package 闭包与冻结 relocation、
真实私有 DLL 来源和最终新 cohort 链接均未因此完成。

修正任务 `ctx_2dc1c56ebcb6` 已批准在 T7 隔离分支继续：
主 UBT leader 的 wait/一次 kill 信号不等于无写入者证明；不能确认组内后代停止时，
标记 INCOMPLETE，并将派生文件修改留给既有精确容器 stopped+removed 的宿主分支。
PID/PGID 需保留正整数、非 0/1、非调用方组/会话的防护，不扩大预算；
E3 新版本仅允许下文明确批准的失败清理门槛。
SDK 属性、版本、property/child-Sdk/implicit-import 入口须在所有已读项目/
import/generated XML 上预执行拒绝；已知 SDK 的完整隐式闭包未封存时也为 INCOMPLETE。
dotnet 字段须检查精确 schema/整数/hash 并绑定已有独立验证的固定镜像工具身份；
允许在 T7 自有调用链增加固定 expected identity 参数，不读取 host `/usr` 代替镜像。
artifact 格式整理必须保持三个处理后源字节，更新实际 patch/catalog/helper pin，
并通过基线至最终、暂存及工作区的默认空白检查，不排除路径或弱化 apply。
作者需交付对应确定性回归和具体提交，独立复审关闭后才进行主线执行入口集成。

问题 `msg_28f9a6a0d214` / 回复 `msg_5502a8febf6a` 固定了进程组证明：
专用 group 在 leader poll/wait 前取得并验证，leader 已退出时也执行受控清理；
一次有界 group-existence 检查只有 ESRCH 才作为不存在证据，
仍存在或其他不确定结果均记 INCOMPLETE，不在 task 修改派生文件。
E3 冻结接口没有 group-absence receipt，故其收集尝试后的失败保留保守交给
既有 stopped+removed 宿主分支，不修改 E3 或逐阶段刷新预算。

作者随后确认现有 tools.dotnet 只在 task-result 中报告，宿主原来只核对 shape/path，
不能把它与 private proof 互相比较当作独立来源。
问题 `msg_ee2a7829aeee` / 回复 `msg_cc2f27f4ea57` 批准固定来源记录的隔离实现：
sealed task 在任何 bootstrap/UBT/proof child 之前发出并 flush 一条
`CARLA_FIXED_IMAGE_DOTNET_V1 ` + canonical JSON + LF，整条最多 4096 B。
JSON 只含 `image_id,path,resolved_path,bytes,sha256`；
固定 image/path、实际 image resolution、严格正整数和 canonical hash 均须验证。
宿主只从它自己捕获、位于容器 writable bind 之外的原始 `container.stdout`
有界流式解析唯一完整记录，绑定该原始流 identity、offset、同 attempt 的
prestart pinned image/full container ID、sealed task 与 attach 调用。
不接受 task 提供的文件路径、两份自报 JSON、重编码副本或 host `/usr`。
缺失、重复、截断、漂移或 OOM 未发出记录均为 INCOMPLETE，沿用原预算和失败备份。
该来源记录不替代 SDK/package/source/output/exit 的其他门槛，实际代码/回归仍待交付。
补丁 artifact 采用可直接默认 Git apply 的标准格式，未批准额外 base64 包装语言。

E3 自己会在错误捕获中 unlink success seal 并调用 `_bound_partial`；
只在 T7 wrapper 返回后拒绝清理，不能阻止这段内部修改。
问题 `msg_864cd1566b33` / 回复 `msg_5be532e49089` 因此批准 T7 分支的新 E3 revision：
仅增加可选的无参 `task_api.allow_partial_mutation`，返回值必须为精确 bool。
缺该成员保留 legacy 行为；存在但不是 callable、返回非 bool、异常或 false
均在任何 unlink/truncate/新清理文件写入前 fail-closed，原 collection 诊断保持，
明确记录 partial mutation deferred / retention INCOMPLETE。
固定 link profile 必须带该 gate；E3 尚无 absence receipt 时返回 false，
保留原文件，交给已确认 stopped+removed 的宿主清理。
成功路径、命令/PCH/宏/include 证明和原始退出不变，不引入任意 CLI callback。
作者仅可在隔离分支修改 E3 helper/聚焦测试及 T7 接线，须独审新 revision；
当前 main 的旧 E5 hash、旧副本与静态 catalog 不改写。

上述修正以 `949dd6f` 交付，独立复审 `ctx_f31e81b5ef33` 已完成，
报告 `64c538b` 以 `145a9fb` 合入，原两个 P2/两个 P3 对该精确版本关闭。
新候选 E3 为 84711 B /
`de52c6880393f411b5890f519d3ac37b0d2509904222ed2958b1154aedd977d2`，
task/runner 等精确身份见检查点审查。作者四组完成运行覆盖 122 个不同方法，
不是一次完整组合；exit 137 的较大运行明确未完成，不据此归因 OOM。
E5 最终退出/清理后，已审代码以末提交 `881e7cf` 合入，
诊断器登记该精确 runner/task pair 并保留历史项。
主目录八模块 `make test-carla-build-pipeline` 实际 409 方法通过、
无 skip，96.748 秒；新 E3 helper hash 如上，不回写旧 E5 证据。
真实 SDK/package/source 闭包、私有 DLL 与最终新 cohort 链接均未因此通过。

### 下一阶段 metadata-only 入口

任务 `ctx_88445f905afc` 复用原 T7 工作区实现固定元数据入口，
不先复制新的大 UE 输入，default PLAN_ONLY；新入口提交/审查后才能首次实际采集。
固定 image、14 metadata、41 ancestors/82 HEAD 与原共享限额不变；
这不是实际 .NET/UE/driver/GPU 执行许可或 SDK 闭包通过。

决定 `msg_3314ce518341` 允许 T7 自有 create/validate/collect/check helper
增加精确 bool 的 `metadata_only=False`。仅 link profile + preparation=None 的 true
选择 `/usr/bin/env -i /usr/bin/true`、cwd `/`、无 bind/tmpfs/其他 mounts，
保留原 uid/runc/readonly/限额/隔离。常规 false 分支不变。
新入口只允许固定 image inspect、fresh create、owned inspect、
精确索引的 14 cp、82 read-only HEAD 和 fresh-only rm；
不允许 start/run/exec/stop/kill/pull、任意路径或扩大 SDK/root/cache。
清理前仍须证明同一完整身份、created/未启动/零 pid/零 restart；
不确定时保留并记 INCOMPLETE，不用通用 stop/kill 强行清理。

决定 `msg_9b34c78a2dd1` 允许 existing transport 的可选 state/observer 和
raw_stdout sink 保存原始 bytes/退出：默认 None 不改旧行为，
非 copy 流各最多 4 MiB，仍共用原 120s/raw/metadata/payload/hash/disk 预算。
raw tar 只写固定 exclusive/no-follow 文件，先限额再写/解析，
保留 actual raw exit、observed/retained bytes 和完整/前缀区别；
parser/timeout/超限后不能把部分流称为完整或刷新预算。
代码、来源/清理/失败负测与具体实际采集计划仍待独审，不含本次 409 项通过结论。

后续研究提出246个 package member seeds（其中232个超出当前14文件范围），
其排序 LF 清单为21016 B /
`7a5d2aeefd946dd79afcdd0537305460c8821ccb5ff89bc53fd3e72cfd5d127a`。
这只是下一阶段候选，不是实际可用或完整闭包，不扩大当前14/41/82权限；
未来须先交精确 ancestor/member/总字节限额及缺失/溢出诊断。
SDK 8.0.425 的三个拟议 seed 尚未授权读取/复制。
不因 assets 提及 `/root/.nuget/NuGet/NuGet.Config` 就采集其内容；
必要性未证明，先只保留未解析声明，不能带入可能含凭据的配置。
新增第39次 evaluation-only dotnet 调用未获准；当前仍为36 E3、1 link、
1 bootstrap共38个顶层调用及共享4h，不扩执行预算。

metadata 入口最终交付 `1edf391f0474dcc025e25032fb7d6c028694c089`，
独审任务为 `ctx_fdb174213f41` / `task_a859db3c66d1`。
新 runner 为139325 B /
`1d52e0460a058c53c368548287fed3101b887cd3ff3253dbc4c6bd53b56dc911`，
task 字节不变；当前未合入、未登记新 pair、未实际采集。
作者177项组合与最终24项聚焦分别通过，不能替代该精确修订的独审和集成验证。
完整声明 seeds JSON 为455652 B /
`47b3b8b5454c7ad66b8fd012cf09841160ecfe268ce7f10b1ea9017ec69cba38`；
未来246成员对应726个去重祖先、1944次HEAD及246次copy，
只是有界提案，当前执行白名单仍为14/41/82。

### Metadata 独审两项P2与修正

独审 `e665270` 已以 `974bfed` 合入，修正任务
`ctx_3f2efec6bbe5` / `task_dc81627d41b6`：

- 原始tar须无写入重解析精确索引的basename/type/size/payload/PAX/padding/trailer，
  将结果绑定到portable manifest和实际独立封存的复制树；自洽重封descriptor、
  raw/parser不同payload、额外/非法成员均须拒绝，不能另提取到新目录代替原始证据。
- source seals、control/copy/raw hash、必要最终读取与成功提升均须沿用同一个原deadline，
  最后阶段到期保留INCOMPLETE及已完成清理事实，不给hash/验证重新开完整时限。

允许在已有 `runner.extract_builtin_tar` 增加窄exact-bool只解析选项，
默认false保持原行为，仅对固定package_file模式有效；不得mkdir/write/create输出，
不得扩任意archive/path权限。沿用严格解码，原共享transport/文件/条目/hash/disk限额不变；
本地验证读取须明确有界，不能借此重开采集或操作预算。
private helper/task/API变动不自动授权，仍无实际Docker/SDK/.NET/UE/GPU运行权限。
两项原反例、末段source/raw到期、无写入、合法旧路径均需聚焦回归及精确修订复审。

两项修正已由 `f9b312d7c88176bc8c05eac468bf0d1971b0f698` 交付；
原审查工作区复审 `ctx_a52acab096e0` / `task_6e6e46e72fd6` 已启动。
entry为34352 B /
`958429d7f603753fdae15d1c9343fb38f18b85c8db10e62ff42d80f9abcf9153`，
新runner为141071 B /
`34a0f6527053386e33e0116d5da80eab16d616e726b193dbe4c89f1003936a3d`，
task保持69241 B /
`c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451`。
作者最终57项通过、无skip，不与旧178/177/24或本次前序10项重叠运行相加。
本地验证I/O须在既有总量内记账，原transport计数不可重置或用重解析次数扩采集权限。
最终pending候选、权威报告发布和超时失败事实也纳入精确复审；未获结论前不合入或采集。

### Metadata 发布P2与限额P3

复审 `46dd896` 以 `5dd8839` 合入，原raw绑定和最终期限两项P2对 `f9b312d` 关闭。
新增发布P2及限额P3由 `ctx_dbd13380d363` / `task_5bbfbc62a687` 修正：

- 发布须持有/核验原pending普通文件身份，最终对象绑定已验证candidate；
  采用真实不覆盖语义，不能用“检查不存在+普通rename”代替。
  final并发冲突及pending的symlink/普通文件/inode替换必须拒绝成功，
  保留已有证据和目标字节/inode，不跟随目标、不盲删替换叶节点或覆盖失败记录。
- metadata-only两个inspection JSON的序列化和hash显式限制为已批准MAX_JSON，
  不为8GiB默认值扩大reservation；普通build分支不变。
  回归核对实际传入上限，准确区分reserved maxima、显式completed bytes及未适配helper读量。

窄固定文件发布保持原目录FD/120秒deadline/两JSON headroom，不能增加通用路径/
执行框架。如需要新OS绑定或共享API，须先给协调者具体FD/flags/错误保留方案。
无实际Docker/SDK/.NET/UE/GPU权限变化；原三个触发和57项结果不能替代新发布修正复审。

### 匿名候选发布的具体边界

作者提出去掉可替换的命名pending候选，协调者以 `msg_7e02105e760d` 批准
以下窄实现和有界临时fixture验证；这不是实际capture许可。
本机Python 3.12.3暴露所需常量及link参数，文件系统是否支持仍须实际fixture证明。

- 只在持有的owned attempt目录FD下，以 `O_TMPFILE|O_RDWR|O_CLOEXEC`、
  mode0600打开 `"."` 的匿名普通文件，保留FD，写入/核对最多MAX_JSON字节。
  发布前核对内容和稳定fstat/type/owner/mode/dev/inode/size/mtime、nlink为0。
- 只以 `os.link("/proc/self/fd/<内部持有FD>", "inventory-result.json", ...)`
  配合相同held parent的dst_dir_fd及follow_symlinks=True发布；
  不允许外部FD/任意路径、proc扫描、命名candidate/rename fallback、ctypes或新权限。
  final须no-follow核验与原FD的相同普通inode/内容，nlink只从0变1；
  实际link的EEXIST须保留原final文件或symlink及目标，不覆盖或盲删。
- 固定pending名在staging前后都必须不存在；出现任何叶节点都拒绝成功且不触碰。
  不支持O_TMPFILE/proc/link语义、错误或原deadline到期均为INCOMPLETE，不扩时限。
- final冲突或发布后验证失败时，可用固定 `inventory-result.failure.json`
  exclusive/no-follow保留有界失败事实；任何failure marker都否决整体成功。
  不能只凭final内部status接受结果。两处报告目标都冲突时保留现有字节，
  返回有界内存失败，不写第三份报告；未发布匿名candidate先关闭，仍守两JSON inode预算。

合法发布、真实不覆盖、候选inode绑定、pending/final替换、发布后失败标记、
unsupported与deadline路径都须实际有界测试，不能仅断言mock调用。
原I/O/hash/report headroom和14/41/82不变，不声称原子时钟/崩溃持久化或
对无界并发命名空间修改的防护。标准API方案获准不代表该版本已经正确或可以采集。

最终候选 `1f2ee31` 经 `dca4da0` 审查，报告以 `64cc414` 合入：
原覆盖/命名pending替换触发及MAX_JSON限额P3关闭，新增正常candidate close尾部P2。
with内部验证后正常close结束，必须在成功return前再核对同一held parent/pins、
固定pending/failure guards和原deadline，失败走已有exclusive失败事实路径。
修正 `ctx_16dbabfbcba6` / `task_b7a9c9708b3e` 已ready，不重写已审匿名发布器，
不增加hash/time/capture预算，不删已有marker/final或创建第三JSON inode。
两条新回归分别在真实正常close后创建固定marker或将时钟推进121/原120，
都必须拒绝成功并保留实际cleanup/rawexit；精确复审前不合入或实际采集。

尾部修正实际交付 `7ae79ab79c14ab9ff00d024a65d6ae44b6e3af32`，
entry40000 B /
`bdc05af9b347ec2732f3ae1ca310706ba5db4a3ad93e722ec8e6a36236612e8a`；
runner/task/publisher/预算不变，实际6行增量经root默认空白检查通过。
作者22项通过、无skip、37.892秒；精确窄复审
`ctx_eee9bb9c5180` / `task_34fc9554d458` 已ready，仍未合入或采集。

## T8 运行前提分项

| 编号 | 必须解决的具体问题 | 验收 |
| --- | --- | --- |
| T8.1 | 无异常构建下真实线程启动失败不能依赖 `std::thread` 抛异常恢复 | 实际服务采用可报告失败的启动路径，启动前拒绝不发布任务；真实 OS API 故障回归，默认/无异常构建，join/关闭/重入不回退 |
| T8.2 | producer 与调度入口覆盖 | 固定 UE/项目范围的真实入口、调用边、外部对象首次读取和父任务许可位置；未知外部插件单列，不把局部扫描称为全程序覆盖 |
| T8.3 | getter/返回引用尾部寿命 | 实际函数与返回构造/引用借用/调用方清理顺序的证据及必要源码修订；裸指针读取前已经获保护 |
| T8.4 | 部分初始化、替换与销毁 | 构造失败、尚未创建/已创建服务、正常销毁和替换的真实路径；错误不能伪装成功退休 |
| T8.5 | callback/log/allocator 锁序 | 实际传递 sink 与等待图、可能重入和递归路径；已持锁不得排队等待可能反向取锁的工作 |
| T8.6 | 错误返回的 handle/结果策略 | 真实 VkResult/非空错误 handle 精确保留、清理归属与一次执行；不擅自改变 driver ABI 或用新调用掩盖失败 |
| T8.7 | 组合接线与关闭 | 继续使用单一 W core/Context/Permit，真实 join 早于 owner 退休和设备销毁；accepted 不允许超时逃逸、detach 或重试 |
| T8.8 | 最终输入版本与独立审查 | 新 canonical/patch 身份、应用组合、聚焦与组合回归、独审修正、最终 UE 编译/链接对应同一 cohort |

第一项是已知可直接编码的缺口，作者先实现并验证，同时给出其他七项的
真实源码依据和仍需变更的具体路径。任何尚未知的锁/入口或未执行验证保留未完成，
协调者继续拆分实际实现，不能用一份状态 JSON 将未知项改为通过。
真实驱动回调和 GPU 行为需要实际运行证据，CPU 只能关闭它所证明的范围。
T8.1 也不表示所有无异常内存分配/互斥量系统错误都已得到恢复策略。

如采用 pthread 等本机 API，限定 Linux/DGX Spark 适用范围并保持其他平台
明确受控行为，使用标准库/系统现有 API；不换语言、不安装新线程库。
故障注入须到达实际启动 API 调用，不用服务开关提前 Declined 冒充 OS 失败。
不使用资源耗尽压测或改变系统限制。

T8.1 首个实现由作者提交 `74fb2ff`，现以 `42f37f7` 合入主线：Linux 共用 Queue 使用
`pthread_create` 的错误返回，成功后才发布任务；native join 返回成功后才标记 joined。
作者三项新方法与五十项新旧组合通过，无异常/普通配置均含实际 API 边界故障与真线程。
协调者已读精确修订，要求补真实 join API 返回错误、sticky failure 和退休拒绝的回归；
其余 T8 子项继续，不把这一提交或作者测试当成全部 T8 完成。
新 W 为 20420 B /
`81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8`，
没有合入当前 E5 的旧 catalog 或借用其编译结论。

T8 随后交付 `58f20c3`：补实际 join EDEADLK 与退休拒绝的有界预期 abort 测试，
并修订默认关闭 UE 构造/部分 Shutdown containment。
该提案应用后只额外改变 VulkanRHI.cpp，其他五个输出保持原字节；
新 patch 10304 B /
`34717bac9dcc0849f057c7d925321410e67c67b08daa7e5e389e856757eb1e2e`。
独审 `ctx_7a1643878fe5` 已返回结论，后续修正以 `188421a` 合入主线；
两提交均未合入当前 E5 cohort。
T8 实际代码/执行 checkout 是 `/home/my/orca/workspaces/my-ad/carla-ue-compute-context`，
不是 Orca 父 pane 的路径；作者已核对 pwd -P 和 Git top-level。
其余 producer/getter/ref/InitGPU rollback/callback/error handle 仍是具体开放项。

独立审查 `90cba05` 以 `2abda41` 合入
[首批 T8 代码审查](carla-runtime-prerequisite-independent-review-20261205.md)：
对两份精确提交未发现具体正确性问题，7 项定向方法通过、无 skip，15.432 秒；
五次有界 GCC 编译、十四个场景进程，两个 core-0 SIGABRT 为预期拒绝路径。
审查核对了 pthread/TLS/drain、sticky join 拒绝和窄 partial-Shutdown containment，
没有验收新 cohort 的实际 UE 编译/链接或其余 T8 项目。
首批实现已以 `42f37f7`、`188421a` 合入主线，
主目录完整兼容 454 项通过、无 skip，95.623 秒。
协调者复核六份 E5 执行文件 SHA256 未变；E5 仍用固定 `866f4c4` 的旧源码，
其编译结果不能替本次新 canonical/patch 通过最终版本验收。

下一编码任务 `ctx_8c11b374f91c` 已返回 `ready`，
处理选定实际 compute pipeline/shader module/cache getter 与资源最后引用。
要求持有真实外部 publication/generation 授权直到最后析构/延迟删除 enqueue 结束；
先停止新准入并排空接受的父任务，在有效 owner 下释放 cache 自持引用，
再等外部资源借用，最后退休 owner/清理 deferred queue/销毁 Device。
不能持有 destructor 会反向获取的 map/layout 锁等待，也不能只复制 Gate 状态、
泄漏 Device registry、强制超时或拒绝合法旧代资源的最后清理。
具体 lease API、真实 cache drain/wait 锚点先报协调者，再固定跨组件接口。
交付必须进入真实默认关闭 UE 提案与同一 canonical 组件及确定性交错测试，
不能只加独立资源计数器或把未知插件路径标为完整覆盖。

### 资源授权接口决定

T8 提问 `msg_3bee9cf9f95b` 已批准进入隔离实现，尚未经过代码独审：
复用现有 G State，增加有界 resource count 与 wake epoch；
`ResourceLease<T>` 只由匹配 publication/generation 的已接受、正在执行的
`Permit<T>` 派生，实际保留 G 所控制对象到资源析构/延迟删除 enqueue 尾部。
已接受的调用可在 Closing 后完成资源创建，不允许新调用绕过关闭准入。
`ResourceWake<T>` 只持有稳定控制状态，不保留资源、不授权访问；
旧 generation 或 Deleted 后的唤醒不能授权或影响下一代。
计数/epoch 容量和溢出须明确拒绝。

默认关闭的 FDynamicRHI 虚接口传递同一个 parent Permit，
H 在 member Gate、Device/manager getter 之前核对该授权，
不支持的 backend 明确拒绝。新选定源码范围允许加入
`VulkanRHI/Public/VulkanShaderResources.h`、
`RHI/Public/RHIResources.h`、`RHI/Private/RHIResources.cpp`；
只影响新 proposal/catalog 版本，不改 E5 旧清单。
真实 compute shader 创建入口及初始化中尚未 publication 的路径也必须逐项覆盖，
不能用后来的 pipeline parent 追认之前的 raw Device 访问。

Release 先在仍持活引用时复制稳定 wake，再原子降引用并调用 MarkForDelete，
之后不得再次读 this、虚表或成员，只能使用已复制 wake。
FVulkanComputePipeline 的真实 base 顺序是 FVulkanPipeline、FRHIComputePipelineState；
因此首个 FVulkanPipeline member 的 lease 可晚于 derived 和 RHI shader 引用释放，
仍须验证整条实际 base/member 析构尾部，不能只凭简化 fixture 推断。
shader/module 的实例租约不使用可重绑的 static Device 为旧资源授权。

`Retirement::drain_resources(progress)` 在所有 controller/cache/queue 锁之外推进
已有 RHI flush；先记录 epoch，再推进，最后持同一 wait mutex 核对 count/epoch，
防止 enqueue 落在 flush 与 wait 之间造成丢失唤醒。cleanup_complete/destroy
必须拒绝非零 resource count。禁止 busy polling、额外队列或超时伪完成。
真实 flush 的线程约束和 `GRHIResourceLifetimeRefCount` 扩展寿命门槛也必须绑定：
正值会使普通 flush 不收集 extended-lifetime 删除，不能清零全局计数或假称全量删除；
缺少释放/唤醒条件时必须给出具体未完成诊断。

ComputePipelineEntries 和 ShaderFactory 的 ShaderMap 是 raw pointer map，
Reset 不是减引用；不能为了排空错误地 Release 未拥有引用。
ShaderModules 的 TRefCountPtr 持有才是需要实际释放的边之一。
作者须先确定 ShaderFactory/ref 图、支持路径的 cache release 和 progress 锚点，
保证不持有析构会反向获取的锁。上述是实现接口决定，不是资源安全已通过。

### 首批实际资源实现

作者提交 `f89e6b35386dec3d04bb34625f10df0463ff70b2` 已交付九文件实现，
没有修改 W/V/owner/AH 原有字节。新增实际 class 位于
`VulkanRHI/Private/VulkanResources.h`，不是只含 metadata 的 public ShaderResources。
本契约接受该窄来源选择：41105 B /
`0656ea5a4a74717bd1f20996e540cc04aad56ab443d3ea3e193dbf88823c65d9`，
另选定 VulkanShaders.cpp、RHIResources.h 和 proof-only
RHIResources.cpp/RHICommandList.cpp/RefCounting.h；精确集合保存在新 checker，
不扩大到引擎或资源目录扫描。

最终 canonical G 21222 B /
`72f84e36f8dae729e40c7d2066d12fba1f4e9d22a953323bac43b8d1029e83b4`；
H 7051 B /
`86a99e40c201eb67a1a147250a63fc14b4969c14b1a8a6cdd0f12a1c9b4b0023`；
checker 36901 B /
`e79a55027ce7bd54ebf905499ea4a570932a8b0b7d31f18f3438297ee3c43569`；
overlay 12636 B /
`18395bd6e48a6366fea41c9b18b1858d27090df4792206856dce2ac6593b28e3`。
协调者独立核对大小/SHA、干净状态和五份不变依赖；实现以 `d6797bc` 合入。
独审 `ctx_ca937e20b80b` 已完成，报告 `f3874a1` 以 `5345dba` 合入，
无具体发现。最终标准入口直接 11 方法通过、无 skip、15.019 秒；
另三个 G/H 兼容方法通过、无 skip、4.275 秒，关闭此前缓存重放的直接输入缺口。
主目录资源集成完整兼容 466 方法通过、无 skip，111.293 秒。
新增 resource 宏仍 default 0、启用无条件 #error；ABI/全目标宏、新 catalog、
同版本实际编译/链接及其他 T8 开放项不因作者交付而通过。

### 当前初始化与编译修正分工

T5 的真实 `FTCHARToANSI` 失败已由作者 `e0cac72` 修正，
独审 `a366459` 无具体发现，直接最终 27 方法通过、无 skip、7.032 秒；
实现/独审分别以 `1b0f429`、`1c46440` 合入。
仅使用具名 `StringCast<ANSICHAR>`，原 Get/Length、ANSI 策略与 publication 保持，
新增实际 setup 块回归，旧精确块在两配置均因缺失类型失败。
这不认证完整 StringConv/UE TU；完整新 cohort 实际编译/链接仍需执行。
Makefile 纳入新的 setup 模块后，主目录完整兼容 471 方法通过、
无 skip，112.501 秒；不与先前资源版本的 466 方法结果累加。

T8.4 `ctx_e4d0c4591890` 复用旧执行工作区，已核对真实 InitGPU/CreateDevice/
Destroy/constructor 链和未初始化 RenderPassManager 等具体路径，正在实现；
不执行新的准备、UBT 或 GPU。普通 Destroy 不是部分初始化 rollback，
opaque/fatal/已提交 GPU 或未完成 context 构造不能假称可安全删除。

状态消息 `msg_bc5bbc651933` / 决定 `msg_24891360a68c` 批准同一 G State 的
Construction/Constructing 新接口方向：完整 C++ RHI 返回后、Init 之前转移所有权，
仅一个 creating-thread-bound move-only construction obligation；
adopt 保留 generation，成功 publish 保持同代，public enroll 全程拒绝 Constructing。
不能伪造普通 Executing parent、增加 TLS/bool/registry 或提前公开半初始化对象。
close/retire 即使普通 parents/resources 为零，也不得删除活 Construction，
不得同线程等待自身；中止/遗弃/失败保留 adopted owner，不自动 delete。
resource access 除寿命还需实际 factory 所需最小初始化阶段，未找到真实 bootstrap
producer 前不改 H/factory 签名或引入全局 fallback。
只有 verified legal rollback、construction quiescent、parents/resources 为零才允许删除。

检查点 `msg_9c7d9d9f9c2c` 提出具体 API：
`adopt_for_construction(unique_ptr<T>&) -> optional<Construction<T>>`、
Construction 的 access/borrow_resource/publish/fail，原 publish(unique_ptr&) 保持。
这些实现/接线仍待交付和独审，不提前关闭 T8.4。
初始选定文字读取上限 32 文件/4 MiB；`msg_5ec3d3bc6632` 只追加五个实际来源：
VulkanRHI/Private 的 VulkanShaders.cpp、VulkanResources.h、VulkanTexture.cpp、
VulkanStates.cpp，以及 RenderCore/Private/RenderResource.cpp。
总量最多 37 个去重文件，仍 4 MiB，不扩目录扫描、运行或系统权限。

后续 `msg_9d7d500242c5` 修正不存在的 VulkanStates.cpp 为实际
VulkanState.cpp，并允许三个固定 G/AH/resource compact artifact 与
VulkanQueue.h/.cpp 的精确读取，用默认 git apply --include 组合六个选定路径。
上限调整为 42 个去重实际文字文件，仍共 4 MiB；不暗含其他 header closure。
须保留未找到旧路径的 stat 记录、三个完整 artifact identity、
实际 include path 集与处理后输出 hash，不将忽略的路径说成重新应用通过。

新增初始化虚入口可以接收 Construction&，但不把 stack capability 存入 RHI
member 后由无参数 Init/InitInstance 隐式取回。启用分支应将真实 Init 完整正文
及其 stereo/pool/memory/log 尾部因式化为显式 Construction& helper，
再显式传至 InitInstance/Device stage；默认关闭签名/正文保持原始。
新虚入口先验证 cap.access()==this，旧未保护的启用入口在执行前拒绝。
这避免 member 暂存/重入授权，也不省略原 Init 尾部或伪造 bootstrap producer。

决定 `msg_10fadbfc4e52` 另允许新 Construction 修订的 G include 已有 W，
复用同一 `carla_compute::detail::in_backend()`，不增加另一份 TLS/registry。
adopt/access/borrow/publish 在真实 worker 和同线程 fallback 中均须拒绝，
失败/遗弃仍 fail-retain、不授权删除；记录 G→W→owner 的真实依赖。
原生多 TU 只证明该构建的共享 marker，不认证 UE DSO/visibility/TLS 链接；
最终同版本 UE 编译/链接仍是门槛，W/owner 源码不因此改动。

作者已交付九文件候选 `1190c022`，报告六源码 checker 及11项 native 方法通过。
协调者复现 patch 第159行默认 blank-at-EOF 失败，格式修正由
`ctx_ed5d5335081f` 承担；`ctx_d90c746caab9` 独审该修订及实际构造/清理链。
修正须保留默认 git apply 可接受的 binary separator、六份处理后源码字节，
同步 pin/负测/报告，默认空白策略不得豁免；最终以修正后精确版本复审。
候选未合入、bootstrap producer 未找到，原生多 TU 与局部失败清理不关闭整个T8.4。

格式修正最终交付 `2a82e584dae75c52d2d00ad45b23361ff84447d8`：
完整 patch 为9147 B /
`af26c39ed7f402fcd6efe5742b31b4de896a2a73c5e6627d2026e5aa0a06fb96`。
协调者默认提交空白检查 exit0，并以 `msg_2bb63cbfd342` 转交独审。
作者报告默认 apply/check、六份 treated 输出不变及11项 native 通过；
最终语义/兼容审查仍待返回，不沿用旧版本批准或提前合入。

### T8.4 独审P2与窄修正

独审 `90f6207` 已以 `820fe65` 合入报告，包装阻塞关闭，语义发现P2：
生成的 `CarlaRollbackInitGPU` 在Pipeline构造成功、Immediate1分配为空后
直接删除 `PipelineStateCache`。真实组合析构首部要求
`GetCarlaOwnerGate().owns_device_destruction()`，而此时inner Gate仍为Open，
Construction并未建立Closing/retirement-ready/RHI-cleanup/Running条件。
带真实守卫的native复现两种配置均SIGABRT；fixture原来的无守卫Leaf不足以验证。

修正任务 `ctx_e61bf70dcef8` / `task_d3d1221c9129`：
保持owner/W/H/API和正常析构守卫，不强制退休、不伪造cleanup位或全局开关。
未证明construction清理授权时，在删除已构造Pipeline前明确Failed并保留全部依赖，
保持更早合法rollback及null-Pipeline对照。回归须提取/核验真实析构首部，
覆盖正常关闭、原反例的保留状态、重复调用以及不得进入越权析构。
新语义须重生成完整artifact/pin/六输出身份，默认包装策略继续通过并独立复审。
原42文件/4MiB及native限额不变，没有新增引擎/SDK/运行权限或关闭整个T8.4。

修正已以 `7ffe3f80cdd6072379271f05566b9962a0faa3a0` 交付，精确复审
`ctx_030e0b83caf0` / `task_4059bcf7e60e` 已复用原审查工作区启动。
新artifact为9132 B /
`e8fe4b4f30afda70d387b015a28f9aaa4ddee93dff728d4ca9581616fc4ffe89`，
checker为30513 B /
`29bf230369a6e1d481a75340739e34ec104311a88ee4f78963d872fa602d0370`。
六份treated仅Device.cpp为92815 B /
`c2f6aa4882c5c662252b5cd697d38495bafddfdfb5700f24849fd3ab7b66c252`，
其余五份不变。作者12项通过不替代独立复审；P2结论和主线集成均仍待完成。

后续复审 `89fe0b7` 已以 `e2d0b3d` 合入，原P2对上述精确字节关闭，
无新具体发现；实际5项方法/34个native场景通过、无skip、9.802秒。
作者三提交以 `c498a6c`、`26fd7d9`、`0453bfb` 合入，最终九文件逐字节相同；
Makefile新增聚焦测试与只读检查入口，两个测试模块纳入完整兼容组合。
新检查入口实际PASS且保持UNAPPLIED/UNBUILT/runtime false。
旧E5/已使用输入、静态catalog和构建runner/task/诊断pair未改变，
最终源码/工具/宏/ABI cohort仍需重新冻结验证，不能借用旧E5编译结果。
主目录实际完整兼容一次483方法通过、无skip、130.378秒；
另实际新checker入口PASS。与前版471和构建链409分别记账，不累加。

## T9 验收入口

待实际 compile/link cohort 和 T8 前提明确后，补齐只读配置检查、固定场景、
日志与资源限额、RPC/tick/传感器/退出指标和失败保留代码。
默认不开启、不自动执行 GPU/生成目标。CPU fixture 只验证入口编排与拒绝条件，
不得被写成真实 GPU/CARLA 场景通过。

## 交付和完成规则

### 完整目标的新并行分工

复用现有工作区：A独审metadata最终候选 `1f2ee31`；B实施compute入口/bootstrap/
getter真实授权缺口；C验证canonical backend标记跨共享库的共享及回调重入约束。
B只可回读既有parent/owner/resource/lifecycle checker的固定输入/proof、
Queue和已批准RenderResource.cpp，在原42去重文件/4MiB内记录ledger；
额外实际producer/subclass/plugin来源先给出确切路径和读取理由。
C先仅仓库canonical/header/config及自建host共享库，不读引擎树/SDK/对象。
两路对G/H/W/owner的共享API更改先由协调者决定，不能同时互改或增加第二份TLS/队列。
自建CPU DSO探针只加载自己刚构建且校验依赖的fixture，不加载UE/driver/GPU。
协调者保留Makefile/catalog/总清单/学习记录和最终集成；新源码均须独审。

后续T9.1及完整callback等待图任务随并发槽位与前提补齐派发，真实T9.2继续PAUSED。
新清单不授予未知SDK/package采集、第39次evaluation、真实构建或GPU执行权限。
源/工具闭包明确且精确代码复审后，才按既有边界形成下一次实际执行的具体计划。

实际派发：A `ctx_435679949688` / `task_c2077f8cd837`；
B `ctx_713c3ea21e22` / `task_d023255f3428`；
C `ctx_d31b7bd35bbe` / `task_cf6be4e14bfb`，均复用旧工作区并返回ready。
D `task_ef752638ab2a` pending，显式依赖B/C返回，未启动worker。
依赖任务报告成功只表示交付，不自动授予GPU运行或将报告中的问题改为通过。

B问题 `msg_9dd1ad909dc0` 已由 `msg_1e4b360d1ecc` 回复：
可额外定点读取 Runtime/RenderCore/Public/RenderResource.h最多128KiB、
Private/ShaderMapResource.cpp最多384KiB、Public/ShaderMapResource.h最多128KiB，
统一前缀Engine/Source/Runtime/，合计最多640KiB。
计入B本轮去重ledger并保持42实际文本/4MiB总上限；nofollow/identity/ranges前后核对。
不存在或超限不自动替换、不扫描目录；旧InitGPU历史ledger缺口继续保留。

B随后报告：RenderResource.h存在，19743 B /
`ded6ee1b7d7f46f5e0c1dada098f3812fcab2f7a7508f247d7c1bc9bd1919728`；
两份ShaderMapResource路径nofollow stat为ENOENT，无正文读取。
`msg_7c9a48b5452c`批准固定RenderCore/Public/Shader.h、
Private/Shader.cpp各最多512KiB/共1MiB，仍在B42文件/4MiB内。
作者读到的具体FShaderMapResource/InlineCode继承空InitRHI，未据此推断全局无producer；
`msg_09aa72b50aad`再批准固定Private/ShaderResource.cpp最多512KiB，不扩目录扫描。
不存在路径、实际读取身份与语义结论分别记录，不用新证据填补历史缺口。

同一决定允许新default-off entry overlay只改实际getter正文：
先核对Lease身份，再核对Device非空及既有CarlaGpuState==Ready，之后才返回Device/
读取manager。不改变G/H签名；G Closing/Failed不等于Ready Device失效，
须保留合法最后清理，补early/partial/foreign/空Device/正常Parent及清理尾部回归。
raw legacy getter和bootstrap producer闭包仍开放，不能以此局部修正替代。

C问题 `msg_d489c9e3743f` 报告host DSO实测：hidden/no-GNU-unique等配置下，
不同模块的原inline thread_local marker分离，真实worker/同线程fallback的
Construction六项guard均可绕过。native记录GUARD_BYPASS/exit3，不能改称功能通过。
`msg_2bac04042cfd`批准仅改W标记接线并新增唯一provider CPP的方向：
`CARLA_COMPUTE_SHARED_BACKEND_MARKER`默认0保留portable单可执行文件行为；
Linux宏1统一委托default-visibility externC `carla_compute_backend_marker_v1()`，
新增 `scripts/carla/carla_compute_backend_marker.cpp`只定义唯一private thread_local bool。
没有provider、ABI/平台未知时不得fallback另一TLS；严格缺provider链接负测必须失败。
目标跨模块模式所有consumer/provider统一宏1，实际SONAME/依赖/符号/可见性须验证。
未来唯一UE安装路径为RHI/Private/CarlaComputeBackendMarker.cpp，
完整前缀Engine/Source/Runtime/；目前只是待冻结方案，不写真实引擎/catalog/Build.cs。
B已收到W归属协调：暂依赖已审W，不删除pin、不互改，C交付后统一最终W/CPP/宏闭包。
host探针不替代UE真实导出/模块依赖/ABI/有效宏证明，也不关闭完整callback等待图。

C实际交付 `564cc7ba7097211e3e0f6fc20cab18f87c6e2d9f`，
W21097 B /
`1a75c5981c8100d1548678e1bfa3884dba95460a7f1ba1d802ba77eb803a8abc`，
新CPP464 B /
`ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e`。
root读精确W/CPP及报告并复核默认空白检查；独审
`ctx_bc80114248f8` / `task_023bd4991cb7` 已ready。
原lifecycle checker仍pin旧W，候选未合入；root经独审后才统一新W/CPP/宏传递闭包，
不放开任意hash或回写旧E5/catalog。B以 `msg_52ea4ca5853d` 收到最终身份协调。

B问题 `msg_94acb0908778` 报告新body-only readiness overlay及实际getter/factory/
module/shader析构片段6方法通过、无skip、8.723秒，尚待提交和独审。
ShaderResource.cpp实际25882 B /
`d2e0d46f0e708df511ac6f751d4662860b80897947817bed6b9ebae07f7966ed`，
观察到BeginCreateAllShaders经render-command/raw Resource、GetShader、
CreateShaderOrCrash、InlineCode CreateRHIShaderOrCrash到SF_Compute/RHICreateComputeShader；
这证明producer存在，不证明prepublication可达。
`msg_891a00dc7595` 批准下一固定RenderCore/Public/ShaderMap.h最多256KiB、
Private/ShaderCodeLibrary.cpp最多512KiB，前缀Engine/Source/Runtime/，共最多768KiB；
仍计入B42去重文件/4MiB，无扫描/自动替换/运行权限。
作者此前ledger17实际UE文件/1117851 B，历史ENOENT继续保留。
应追实际eager caller/SharedCode虚目标及生命周期尾部，普通getter修正与新producer协议
分开窄提交；不能把没有prepublication证明写成bootstrap覆盖或全部T8完成。

最新进展：B以 `505c9296710c4e81a43cbfd61ceadae2e42555bf` 交付六个新文件，
选定getter readiness/实际factory尾部6方法通过、无skip、8.958秒；
root复核默认提交空白检查，仍待独审及最终W依赖协调，未合入。

A复审 `04fe11b2` 已以 `118fd0a` 合入：`7ae79ab` 原marker/期限关闭，
正常close后final普通/符号链接替换仍接受成功。新窄修正
`ctx_62cbcacfd0e7` / `task_31480e5444cf` 对同一held parent固定final作nofollow stat，
与context内已验证的完整published状态比较，类型/完整身份/元数据不同拒绝；
不只比较inode，不重读正文、不加I/O/时间/报告目标，不触碰foreign叶或目标。

C独审 `0a8f4a0d` 已以 `6bd554a` 合入：ON/TYPO在预处理器按0求值，
静默选择旧inline TLS，严格host DSO实测六guard绕过。新修正
`ctx_fc77207e6fc8` / `task_f50a4c1b37fd` 须在分支选择前拒绝未知模式，
不能依赖可选Wundef、运行时provider缺失fallback或外部约定；
真实ON/TYPO及相关非法值编译负例、0/1行为和正确共享模式须验证。

D排队依赖因B/C已交付而ready，已以 `ctx_c7e70942328c` 在干净既有
carla-ue-compute-context启动；补充 `msg_2d6ec7c690a2` 明确候选带问题不等于READY。
旧E3工作区tests/test_carla_isolated_build.py有不相关未提交修改，未触碰或用它启动D。
D只实施默认关闭编排/适配/CPU测试，实际执行必须PAUSED拒绝；
不能将任务succeeded、config/environment/JSON字段当成新运行许可。

A以 `8876d30b610cd11906ce76181e5e14f0f0ab0b85` 交付3行final叶复绑定，
entry40264 B /
`691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d`，
tests65777 B /
`b5bad3f0c2e0950d66392dc1f431bcc74d02c772ce7407ab583bb3e33723a8e1`。
root读精确diff并复核默认空白检查通过；作者24方法通过、无skip、41.385秒，
精确复审 `ctx_678234262654` / `task_6493ab2452e7` 已ready。

C以 `ee87e2f5fbca9587782aa7dd04289e18fc5c07e6` 交付单展开token0/1的
私有stringify/static_assert校验，helper立即undef，有效0/1分支和provider ABI不变。
W21699 B /
`8a7dad2dc6b06675e5041a1430ff335f238c4d9c3347b5d5658728b1e9463933`，
provider CPP仍464 B /
`ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e`。
root读精确diff/报告并复核默认空白检查通过；作者最终9方法通过、无skip、67.567秒，
精确复审 `ctx_62c6551885c3` / `task_b6b5a9b48fb3` 已ready。
旧W pin、CPP/consumer统一宏闭包和B入口checker须独审后统一，不接受任意hash或混合模式。
两项P2及所有完整T7/T8/真实运行验收不因作者交付自动关闭。

### 最终复审、主线集成与后续分工

A最终复审 `22eed896` 以 `9734c3e` 合入，final叶P2关闭、无新具体发现，
实际24方法通过、无skip、42.286秒，另三条原/邻近触发拒绝成功。
作者五提交依次以 `d9115ee`、`3a4c820`、`56d68c5`、`8936d48`、`6c3c2ed` 合入，
entry/runner/task/design/测试/声明seeds等最终字节逐项等于 `8876d30`。
C最终复审 `afe8dbc` 以 `bd0abd4` 合入，模式P2关闭、无新具体发现；
多命令共7个不同方法通过，不记为一次7项组合，原export缺fixture失败单列。
两份作者提交以 `c31470e`、`98a2e31` 合入，最终W/CPP/测试等逐字节等于 `ee87e2f`。

root `0151500` 仅增加确定依赖接线和测试入口：
lifecycle canonical固定新W21699/8a7dad及provider CPP464/ef8d完整SHA，
诊断registry增加 `6c3c2ed` 的runner f961901e.../task c7b6c9cc...精确pair并保留历史。
旧catalog、原E5输入不变，不认证新的UE安装/宏/ABI。
新metadata计划入口实际PLAN_ONLY（未连接Docker）；lifecycle checker实际PASS。
主目录实际构建链一次460方法通过、无skip、130.733秒；
C/meta完整兼容一次492方法通过、无skip、197.021秒，二者分别记账。

B独审 `9d1f3e9` 以 `fd0c6da` 合入，PARTIAL范围无具体发现；
作者 `505c929` 以 `6fbd240` 合入，六文件字节相同，原历史ledger不改写。
新entry checker继承当前lifecycle的精确新W/CPP闭包，实际checker PASS；
新cohort下聚焦6方法通过、无skip、9.055秒。完整入口已含B，未伪称旧492+新6单次498。
B后续 `ctx_2108f06ff27f` / `task_6696bdcfaa9a` 只做新caller图，不改冻结checkpoint。

追加源读取决定 `msg_683eb0169820`：限定ShaderMap.cpp384KiB、
ShaderCodeArchive.h256KiB、ShaderCodeArchive.cpp512KiB，累计去重cap45、原4MiB不变。
随后 `msg_d9dcbb5a5312` 只追加公开ShaderCodeArchive.h128KiB、
GlobalShader.h128KiB/GlobalShader.cpp256KiB、RenderingThread.h128KiB/
RenderingThread.cpp384KiB，cap49。前缀均为Engine/Source/Runtime/RenderCore/；
Private/ShaderCodeArchive.h实际ENOENT保留，只有具体正向factory边能称已观察。
最后 `msg_8c4323adf311` 追加固定Launch/Private/LaunchEngineLoop.cpp512KiB与
Engine/Private/ShaderCompiler/ShaderCompiler.cpp1024KiB，统一Runtime/前缀，
cap51/unique文本4MiB不变；先stat且两者合计不超过1285314 B才本轮读取，
使已声明本任务ORIGINAL累计1623675 B加双读仍小于4MiB，不把它当全部历史I/O。
旧账、本任务累计和去重量分开保留，语义尽量从已读缓冲分析，无目录扫描或自动替代。

D以 `2b9d990`、`f0bf47d` 交付PARTIAL默认关闭入口/固定CPU supervisor及22项CPU通过
（无skip、2.686秒）；未合入。独审 `ctx_989d1e4dabc6` / `task_65a91d4ed8d8` ready。
`msg_c84420a71e52` 只批准CARLA PythonAPI/carla/src七份确切绑定cpp，
各128KiB/总896KiB，实际源HEAD f6cbc59，唯一106543 B、累计170861 B，前后无漂移。
只认证源签名/默认值，compiled API/version/wire-layout/map/vehicle/pose/cohort仍OPEN。
source.lock旧计划234caf/UE791不当实际运行身份；current compile catalog的f6/UE550
也不提供新二进制绑定。实际CARLA import/RPC/server/GPU仍禁止，CPU fixture单独标记。

root首次固定14文件实际采集单独按
[执行前记录](carla-metadata-capture-preflight-20261205.md)进行一次；
不能因代码/CPU通过放开246seeds/SDK/NuGet/第39次求值或运行UE/GPU。

D独审交付 `eff4853`：22方法通过、无skip、2.687秒，不重复作者结果。
三个无进程窄负例实际复现P2：cleanup KeyboardInterrupt可跳过停服/raw exit；
settings-map值类型缺少复验；leader退出而group仍活时未发清理信号。
最终负例3方法通过/0.112秒表示成功复现缺陷，不能称已修正。
候选仍不合入；原作者继续窄修正及回归，再由独审者复核。
公开PLAN_ONLY/无条件PAUSED未发现绕过，完整T9.1/T9.2保持开放。

root在已推送6643368且工作区干净后按原执行前记录做了一次capture：
attempt `carla-private-ubt-metadata-20261205T165927Z-7cc0320efe824ea0aa9fc5a898d25e7b`，
CLI exit1/INCOMPLETE；首个/root HEAD响应声明Docker29.2.1/API1.53，
与现有27.5.1/API1.44..1.47已审语义不符，因此复制0文件。
6control原始退出均0，fresh full-ID容器从未启动、ordinary rm成功，cleaned=true。
结果文件24702B/SHA e66e5880229a3693d26a3d52653c18ccf81ec95125845f7fbba2855d868e076a；
其余证据、资源和判定详见[真实结果](carla-metadata-capture-result-20261205.md)。
不重试/扩大/改软件；`ctx_2615dbf644e0`只做保留证据及官方语义比较方案。
T9原作者修正续任务为 `ctx_acbf7816e207` / `task_05d5c34c22a1`；
B只新增调用图 `aea079d`，冻结六输出未改，交 `ctx_790a692e6690` 独审。
三个活动worker加root共四路，均复用现有工作区，不启动UE/GPU。

调用图独审 `42dfaac` 已交付，无具体P1/P2/P3；实际只读14个确切ORIGINAL共1072197B，
九新/五旧身份及冻结六输出一致，三段身份审计exit0，没有native或引擎执行。
root将作者报告 `aea079d` 和独审分别以 `ad5402e` / `1d53c91` 合入；
正常首次非NullRHI创建成功分支的publication后eager顺序、两archive dispatch、
有条件的release/batch/cleanup/fence结论成立，不扩到既有RHI或未知插件/registry。

B续任务 `ctx_6860c6d1868f` / `task_3d095e6b9bbf` 只追加
Engine/Source/Runtime/RHI/Private/RHICommandList.cpp，79966B、
SHA8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99。
先nofollow/stat且<=80KiB，最多两次完整读取；已知累计3920986+159932=4080918B，
仍<=4MiB。去重cap由51明确为53（这一源+新报告），unique文本4MiB不变，
早期不可恢复重复I/O仍不冒充已恢复。冻结505c929六文件/旧ledger不动，
其他新增源/Construction/API均未授权；若真实callee缺来源先提出精确请求。

B在唯一cpp中已定位InitializeImmediateContexts到SwitchPipeline/
ActivatePipelines/EnqueueLambda，Graphics分支取得实际RHI context，
尚未证明到compute factory；正式续报告未交付。
问题 `msg_ecca80e3ca0e` 的答复 `msg_6ddd83c9444c` 仅批准：
对RHI/Public/RHICommandList.h逐组件nofollow/stat，不打开正文；
对旧ledger已有VulkanRHI/Public/VulkanDynamicRHI.h24591B最多完整两读，
SHA05628e683a745a39cd6910dd797ed87cb5c1f0a4687f8d73de114d01ec4bfde1。
root已核对冻结ledger含此精确身份，旧去重集合不增加该头。
本任务已知累计4080918+49182=4130100B仍<=4MiB，余64204B未授权其他正文，
去重cap53/unique4MiB不变。只定位真实override/下游/初始化阶段和线程；
遇到下一未知callee记录frontier后交付，不扫描或自动读替代来源。
冻结输出、API、运行暂停及14/41/82/38生产预算不变。

D修正 `b3746a0` 只改原四文件，作者最终26方法通过、无skip、2.786秒、exit0；
先行无进程三项回归3方法/0.362秒/exit0，分别记账，不与完整26相加。
作者观察16个Popen均回收、13owned groups不存在、四个descendant由live父waitpid，
实际退出仍保留7/-9/stop124，不用报告意图替换原始退出。
最终plan55385B/63850e67f0bf35ffdd4a4d2961d369671ce9afb5c491e08943c68be4850d75fb，
supervisor14752B/8f5abb22ccc4f329f58ea51488d06b1da2f5bc330f05fb9d518159d3a2886281，
tests45231B/75400e9ab771af72e6c3e2ae593fe5f29dbe4a7bb41315bc8bd1cbc628499bb0。
原独审者续任务 `ctx_c20bc403f408` / `task_b486ef293f12` 精确复审修正及邻近尾部；
先无进程故障注入，再限定固定有界CPU验证，不制造孤儿，不读新third_party。
候选仍未合入，原P2保持待复审；PLAN_ONLY/无条件PAUSED/recorded未开放不变。

metadata只读方案作者 `f4206eb` 以 `c694ddf` 保存报告，
SHA52b05ad4f5ed5bca1ace009375b5198c4038c12c1d7a073cc8b534097894d789。
15份固定attempt证据去重60543B，本地取证保守累计1277209B<2MiB；
纯parser重放两项assert/0.011秒只复现旧cohort拒绝及人工旧header结构对照，
不是daemon兼容测试，不与unittest方法相加。
报告提出独立profile/schema、requested/advertised API区分、离线负例和未来单独语义fixture；
尚未实施、未增加调用、没有重试。上游Stat函数体相同等结论属于作者固定源码比较，
本机daemon来源/依赖/错误映射和真实语义仍未认证。
独审 `ctx_6f32e5255737` / `task_6b275162ea54` 复用carla-isolated-prepare，
只复核方案/精确官方文本与固定3份attempt证据，本地累计正文<=2MiB；
无新third_party/Docker/socket/语义fixture/生产软件改变或扩大14/41/82/38预算。
最终是否实施窄离线profile仍待具体审查决定，不能因本报告合入就放行production。

T9精确复审 `5940809` 以 `0ede196` 合入报告，b3746a0生产候选仍未合入。
原三项具体反例均关闭，不回写旧独审历史；新增P2-R1/R2分别为stop内部
KeyboardInterrupt/信号错误跳过终止回收尾部，以及ECHILD经真实Popen._internal_poll
回退把UNKNOWN写成server0/reaped真/stop0。两个新问题均由禁Popen/不委托killpg
的无进程夹具复现；总体仍失败不代表原始退出与回收事实可以被改造。
独审无进程9方法/0.519秒/exit0与完整26方法/3.427秒/exit0均无skip，分别记账，
有重叠不合成35方法。实际16个直接Popen全回收、13owned组不存在、14次非零信号
核对owned，四个后代由live父waitpid，前三原wait status15、最后自然退出status0，
不将前三写成后代正常exit0；观察器没有额外补回收。

作者续修任务 `ctx_e98a417a2d77` / `task_3477c6c98c07` 只修改原四文件窄范围：
先在stop内部逐阶段保全异常并独立尝试原deadline/归属允许的终止与回收，
建立sticky UNKNOWN，区分最后真实wait状态与Popen内部合成returncode。
先无进程两新负例及原三回归，实际仅固定有界CPU正常模式，不制造真实外部reap、
异常死组长或孤儿。原期限/资源、公开PLAN_ONLY/PAUSED/recorded未开放及
14/41/82/38预算保持，无新third_party/Docker/UE/GPU。
修正交付后仍须独审，完整T9.1/T9.2/T7/T8与16项主验收均不因原三触发关闭而勾选。

metadata设计独审 `6bc144d` 以 `747fc9e` 合入，无具体事实错误。
独审仅读三固定attempt叶并复核官方固定源码/Swagger，实际本地来源payload1119556B、
保守上界1381700B<2MiB；没有daemon/生产执行。
root据已审设计明确批准新任务 `ctx_7256c49f8bb7` / `task_b380d3d339ea`：
仅新增metadata_parent_profile.py、聚焦tests与中文报告，必要小raw fixture总<=64KiB。
可用旧无import-time I/O纯helper，不能import inventory/runner/task或修改旧生产文件；
legacy builder/parser/schema1原样，新candidate显式独立profile/schema、固定/v1.53，
requested/advertised分开、完整raw/parsed/计数绑定，最高只PARSED_ONLY/
SEMANTICS_UNVERIFIED，capture/build/production_authorized均false。
禁止自动升级降级/按header选profile/重试，旧unversioned29 raw不能被新规范请求接受。
测试先覆盖真实失败重放、synthetic候选、混配/注入/严格类型/边界/前后漂移；
无Popen/socket外部效果，纯CPU父<=2affinityCPU/AS1GiB/CPU10s/core0/file16MiB/wall20s，
更紧继承保留。旧生产cohort、14/41/82/38、120秒、全部预算不变；
实际daemon来源/live语义fixture/新capture未授权，交付独审前不合入实现。

B续报告 `5e1e9fc` 以 `c63f70e` 保存，生产/API/冻结输出未改；
已知ORIGINAL累计4130100B，10项缓存文本断言仅局部验证，首轮LF表示失败保留。
尚未证明inline/线程/真实getter定义与返回寿命/compute factory，续报告仍待独审。
root明确追加任务 `ctx_1bc4bbd62fce` / `task_f8ff24e95824`，
只读固定RHI/Public/RHICommandList.h197847B，先nofollow/stat<=256KiB；
ORIGINAL最多首末两读，旧累计4130100+395694=4525794B，
已知ORIGINAL累计上限明确由4MiB到5MiB，仅为此header，不重置旧账。
额外固定UE5502950同路径Gitblob最多197847B另记，当前dispatch总正文<=768KiB；
unique cap53到55（header+新报告）、unique文本4MiB不变。
只从缓存分析EnqueueLambda/Bypass/IsTopOfPipe/AllowParallelTranslate/Get/构造/作用域，
旧可信缓存可定点查Vulkan getter，不扫目录或读新来源/自动追include闭包。
遇下一未知边保留frontier，不改Construction/Parent或假称bootstrap成功，无编译/GPU。

T9两相邻P2作者修正 `aa2ec1d` 已交付，先仅cherry-pick5940809为55a8e8a，
旧报告及原三个CLOSED触发保持。修复前无进程2方法、5失败子场景、
0.011秒/exit1保留；最终原三+新二的5方法无skip/0.546秒/exit0，
唯一最终完整CPU28方法无skip/3.612秒/exit0，分别记账不相加。
实际16个Popen均回收、13owned组不存在、14次非零信号核对归属；
四固定后代由live父waitpid，原status15/15/15/0保留，非真实异常孤儿实验。
新stop按独立阶段记录异常并继续原期限内的合法终止/回收/事实尾部；
真实waitid/waitpid状态与Popen合成returncode分离，sticky lost wait撤销组信号，
原始None/7/负退出不因ECHILD fallback0改成成功。上述为作者交付，两个P2未自动关闭。
最终plan55771B/445158e8939f3a25c9aababba138d0283e00d197dbd49f2ddc384608fdaa4fde，
supervisor18879B/e9a5313ee8e8388fee28dbbba350d9a8128b7f0f63d237b9677995abc2a6a7c4，
tests56734B/4fbb39b37446997479d84888d03a035c72faa25449aa22fb71b5e07356fda236，
learning报告40714B/e97dd90f8f47d504f3fb6ff977dcb3902ddf4efa9afcbad83f4d4222e6a1a704。
原独审者续任务 `ctx_8a8ffd8b62b4` / `task_773467794aae` 精确复审：
先禁Popen/不委托killpg的原五与独立负例，再一次固定有界CPU模块/回收观察；
原期限/资源、公开PAUSED/recorded未开放、14/41/82/38保持，无新third_party或GPU。
root未合入候选生产代码，完整T9.1/T9.2/T7/T8与16项主验收继续OPEN。

T9最终独审 `c724986` 已交付，P2-R1/R2对aa2ec1d CLOSED、无新具体发现，
原三触发保持。独审无进程9方法/0.550秒与唯一完整28方法/3.597秒均无skip/exit0，
重叠不相加；16直接Popen回收、13组消失、14非零信号核对ownedPGID/SID、
四后代live父waitpid原status15/15/15/0、observer无补回收，属于该独审的观察。
root将作者2b9d990/f0bf47d/b3746a0/aa2ec1d顺序以
f77a703/0ee3950/7ba2e28/a723703合入，最终报告以828409e合入。
四个作者文件与aa2ec1d逐字节相同；旧审查报告/失败历史保持。
root仅新增Makefile的独立test-carla-runtime-acceptance与默认carla-runtime-acceptance-plan，
前者独立Python/外层45秒，测试模块收紧父与固定子资源；不与旧native套件共用一个进程。
主目录实际28方法/0skip/3.622秒/exit0；默认plan实际exit0且PLAN_ONLY/PAUSED，
没有CARLA import/RPC/server/GPU。root这次未运行独审的全局Popen观察包装器，
不把独审16/13等计数冒充root另一次测量；测试自身回收断言通过。
完整T9.1的实际API/map/cohort/server预算、T7/T8与T9.2仍未完成，不增加主验收关闭数。

metadata离线作者9599b7b只新增3文件，module10729B/
dd8c4a65e1db113dfd303ffba875ed2924c66cef89771a40054fc52068f9de78，
tests22046B/5a9153d73c4fdeae3e42f98be2d9115241f50aede29feb8ce3e9476c36195da9，
report13952B/5d1d8941fb55aa67536d86610c48fd136a80320c4fd084688c039acdd3ab1245。
作者先16方法无skip/4.493秒通过，编码前长度界限收尾后仅必要4方法/1.197秒复验；
不是最终代码已完整重跑16。只读807B原失败叶，旧四helper前后身份不变，无新capture。
独审ctx_8f93a4d65040/task_b2d788722a5b一次验证最终16模块及必要独立负例，
保持pure离线/预算/旧schema，候选未经独审不合入。

B的f28e98b以aaa06f0保存报告，RHICommandList.h两读/固定Gitblob比较一致，
ORIGINAL4525794B、Git197847B、本轮缓存192000B分别记账；
合计785541B小于768KiB786432B。新16文本断言不是C++/宏/线程或引擎执行。
两续报告由ctx_e80f9566f167/task_b544ae82611c独审，固定6源最多477382B一次，
先总stat<=512KiB、该dispatch累计ORIGINAL<=1MiB/其他repo-cache<=2MiB。
作者续任务ctx_3332b7a60e8b/task_a5eb9e8fb255只追加精确RHICommandList.inl：
先nofollow/stat，regular且<=128KiB才首末两读及一次固定UE5502950 Gitblob比较；
另允许冻结VulkanRHI.cpp88265B/4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd
首末两读，缓存定位真实两个getter而不猜实现文件。
已知ORIGINAL最多4525794+262144+176530=4964468B，仍<=5MiB；
本dispatch全部正文<=1MiB，旧可靠缓存<=320KiB，unique cap55到57/unique4MiB不变。
无其他ORIGINAL或目录扫描/自动include扩展，不改API或执行native/UE/GPU。

metadata代码独审4fcf200无具体发现，最终16方法一次完整无skip/4.506秒通过；
作者9599b7b与独审分别以b61e53b/a0ac91e合入，三个作者文件逐字节一致。
root增加固定CPU入口17cef43，新metadata目标实际16方法无skip/4.572秒/exit0，
unknown-suite实际exit2；旧四生产helper与config相对5b5a948无diff，
没有新capture、Docker/socket或SDK求值。

root接线检查发现T9测试模块setUpModule永久收紧共享解释器资源会影响test-local，
这不重开五个已关闭产品P2。作者测试修正21b0de4以31db8af合入测试工作区：
仅tests与作者learning变更，plan/supervisor与aa2ec1d相同。
修复前实际共享loader回归1外层方法/1失败/0.012秒/exit1；
删除模块级写入后1外层+1实际inner纯plan方法、0skip/0.002秒/exit0，
父资源/affinity快照不变，Popen与资源写入被mock禁止。没有实际耗尽CPU来复现。
test最终57469B/5653dc54c3967ed2bfd81c10f245c56794034ba6b1b153aea89fa764ac732902，
learning46184B/062530444bd04b6b454f8f26d82ea7a581d19d0d76bb9a03cd2823de31499b72。
限制改由固定run_cpu_checks独立进程入口承担，保留更紧继承值与空/失败/skip拒绝，
两个CLI选项只选固定runtime/metadata模块，没有通用执行权限。
root实际runtime新入口29方法/0skip/3.617秒/exit0；仅共享loader回归，
不声称完整test-local通过。ctx_124ca9dc99f5/task_7fa1b2465828独审17cef43入口，
补充消息msg_44b98dfd0e2f将31db8af测试组合一并交审，不改旧产品协议。

两份context/inline续报告独审91d35dd以4c74484合入，无具体P1/P2/P3。
五份ORIGINAL一次458394B、旧RenderResource缓存18988B、其他repo/cache551701B，
与此前独审1072197B分开保留；不把文本断言当C++/宏/线程或引擎执行。
作者最新64bcf68以d9a15ad保存报告，inl6905B/4ecbdaf1308b5f4b1e4e53a74a688def7876de6ac158790ed001f44359e0a26f
与固定Gitblob相同，VulkanRHI.cpp找到default getter到Device->GetImmediateContext，
未定位parallel getter；Shutdown清GIsRHIInitialized之后Device仍在并flush，不能把
标志false当合法最后清理无效。最新报告仍待独审，不据此扩API。
作者新累计ORIGINAL4716134B，下一ctx_ee00be0ddcfb/task_ded0a0d58627仅旧Device.h
17895B/5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1、
Device.cpp64358B/1e5fd5522e7ba12eeeac6ad5ea7a13bbe25859756701927a0102e2e0a2eaf3b7
首末两读，VulkanContext.h先stat且regular<=128KiB才首末读及固定Gitblob比对；
RHIContext.h仅stat不读。最多新增426650B，累计5142784B仍<=5MiB，
当前dispatch正文<=1MiB/旧cache<=256KiB，unique57到59/unique4MiB保持。

metadata作者新任务ctx_3401819d7650/task_90d3feff7f97只编写具体语义fixture/provenance计划：
无可执行程序的小封存image/archive、全部固定HEAD路径/预期与错误、来源只读渠道、
独立命令/资源/清理和offline/live实施次序。尚未制作或装载image，
不运行Docker/version/dpkg或读取系统来源文件，不授权生产capture重试。
14/41/82/38和120秒生产预算不变，真实daemon/live前提、全T7/T8/T9仍OPEN。

固定入口/共享loader独审1709cb0以98f33ce合入，未发现新具体P1/P2/P3，
31db8af组合的共享资源污染触发CLOSED；原五产品触发及旧报告不变。
独审12方法/0skip/0failure/error/0.061秒/exit0，禁Popen/socket且所有资源写入mock，
验证非法argv先拒绝、tight/infinite/零限额、先限额后loader、空失败skip拒绝，
旧负对照实际0plan/1setup error，新模块内层纯plan与固定入口组合正常且父快照不变。
没有再次跑root29/metadata16完整进程套件，不把作者/协调者结果计为独立方法。
helper1508B/466572333116c8fc365a2c0d15d115a90844a71f4060a95f4ecbadfadf78dabb，
Makefile44441B/eed2f314f8f690d763093838de02fb5082abc72debf05bbabd895360ef51b9f0，
与17cef43/31db8af相同；产品plan/supervisor仍与aa2ec1d相同。
此前待组合独审的一批本地实现/记录现在可推送；没有新的生产运行权限，
实际daemon语义fixture计划与Device/context源码续查继续，16项主验收不变。

作者Device续报告ea48a52以f15ea18保存，17960B/
914ab970e2ddad3ebfb48d7b542849034c64ace3281651e4f45db3bb68c73ead。
Device getter、独立/别名compute与worker创建/删除次序已定位，context先于Device尾部删除，
仅Device存活不能认证context返回尾部；没有因此确认UAF或实施新API。
Context头15355B/4885b50ff1226fa96965266dc05d2105b10d08339af65fc797cbb23fe796ca26
与固定UE blob319c3369ed59794963763ff2a5f30dd347dae3a2一致，三源首末身份不变。
作者累计ORIGINAL4911350B、Git独立15355B、engine正文395050B，
含repo checker/文档验证的更宽正文上界876278B<1MiB，25文本检查仅作来源辅助。
ctx_82433206f412/task_1727402df30a独审64bc/ea48两报告，
固定六源总390625B一次；当前dispatch原源<=1MiB、其他repo/cache<=2MiB，
前两次独审1072197+458394B历史分开保留，无新目录或include扫描。

作者收束任务ctx_6d0bc25b85e5/task_ba65fb6bec40只追加
RHI/Public/RHIContext.h34123B，先nofollow/stat与原metadata匹配，
首末两读加68246B后ORIGINAL最多4979596B，仍<=5MiB；Git同路径一次34123B另记，
当前dispatch全部正文<=1MiB/旧cache<=384KiB，unique59到61/unique4MiB不变。
只核对实际setter/command-list保存清除/breadcrumb及已缓存执行尾部，
最后交局部验收表与最多三条具体实施/验证TODO，缺真实caller/寿命证据不扩API。
无native/UE/Docker/SDK/GPU或14/41/82/38生产预算变化，主16项仍开放。

Bypass/Device独审dab0772以6d3c118合入，无具体P1/P2/P3；条件化宏/latched/flush、
default getter到字段、独立/别名/worker创建删除及context早于Device尾部删除均获源码支持，
没有实际越界caller或无条件安全证明。该dispatch原源104513B、其他repo/cache1099124B，
旧独审1072197+458394B保留，可计数跨任务1635104B不冒充当前限额或全部物理I/O。
固定身份/冻结对象/checker静态比较与预算算术exit0，19/25作者文本检查不算运行证明。

语义fixture具体计划70e67b4以4e059c9保存，30958B/
e1ce7b045c5f9f3b4184c413d5e1aed406e5dd574d1a0f1e63f01b95cf6e92a6；
10节点数据层10240B、3条目外archive20480B、13路径两轮26HEAD，
独立P五命令/F十四命令合计19均为拟议，当前实际执行数0。
ctx_9fe1911979e2/task_6bcdbd8e42ae只读计划/固定官方文本做独审，
特别核对P/F槽位/cleanup/超时不代表daemon取消、来源权限与资源范围；
本会话禁止重定义HOME，须用精确--config/DOCKER_CONFIG隔离；
纯CPU测试AS1GiB不能未经验证继承给Go Docker CLI并被当成live限制已通过。
不读取系统binary/proc/package、不执行systemctl/docker/dpkg/HEAD或制造archive。

root明确批准另一新任务ctx_df83c9fa4b1a/task_18b82c85bd01仅实施纯离线A：
新增daemon_semantics_fixture.py、聚焦tests和中文报告，固定内存USTAR/config/manifest、
独立有界reader及13-path/26-observation诊断raw重放，必要小fixture总<=64KiB。
可在普通临时文件生成并独立重建实际A/C/D，不创建host特殊节点/link或解包，
不装载到Docker，不改metadata whitelist/旧生产parser/capture。
离线packet与synthetic/未来真实观察origin分清，未知loop/ENOTDIR不能变成目录成功，
capture/build/production授权严格false；P/F仍待计划修订、实现/独审和具体决定。
父wall20s/CPU10s/AS1GiB/2affinityCPU/core0/file16MiB在独立包装器中设置，
不再污染共享unittest模块。旧14/41/82/38/120秒生产预算、全部已使用输入与GPU暂停不变。

fixture计划独审73f90b2以3d09595合入，两P2为HOME重定义和未验证的hard AS1GiB
向Go Docker CLI继承，P3为create-UNKNOWN不能当“未创建”取得image删除资格。
未执行过这些动作，不把计划发现写成实际系统损坏/CLI启动失败。
作者修订ctx_a9c351cda91f/task_6427d3c853aa只改计划：固定--config而保留HOME，
live AS保留入场soft/hard、不提升更紧限制；四类create状态与普通清理资格显式封闭，
UNKNOWN不按name搜ID/不image-rm试探。P/F依然未获准，纯A代码冻结。

纯A作者bb450e3只新增3文件，module22936B/
d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd，
tests32751B/f6af4586990b13b772e7a453cb8b3b8dce3e53a6e3ddc6f4deef94cbfa09114c，
report17160B/d3de5dfbce8ed962fd4b811f01b78561884e268f26e5ac0a0bd3d25b7276b6d4。
作者最终21方法/0skip/0.293744秒/exit0；首轮20通过1失败是合法HTTP OWS负例，
按原样保留，不当作首次完整通过。两次生成与独立重建一致：
外20480B A57dd6fd42950900d245ca908258f75488dcda1d777fdecb18c51bdeaa44290c8，
config C7f6ad43dc488137cc4b3576d7156093395a86ad8a7a6ea3f4656158860efa630，
内10240B D659d92fecdcbfbf4524971ad00d77aa6efb4d488b12dc34ee5048c06497c9570。
旧六helper与metadata module/tests不变，未load/联系daemon或读取来源系统。
ctx_2c58bf7587d7/task_e0f0d477ba01独审一次最终21模块和必要独立负例，
独立重建A/C/D/完整bytes，candidate未经独审不合入，所有origin均不授执行权限。

context capstone3c19966以088ccec保存，17499B/
1af274c9476a87582a4b0c853d216ba243dd3144476c36daeda3102d698257f1。
base setter保存raw ExecutingCmdList、已定位breadcrumb reader；核心Execute/Translate
没有显式reset，但没有post-delete reader证明，未确认新UAF或必须立即修的生产缺陷。
ORIGINAL累计4979596B、Git34123B独立、旧cache393216B、engine529708B，
含repo参考/交付验收更宽上界940299B；24文本断言不算运行。
首次Markdown验收把分隔行误算而exit1，修正后的exit0历史都保留。
ctx_3b82c467410c/task_083650ee6ca2独审该报告，仅新RHIContext.h34123B一次，
旧可信cache/参考<=1MiB；补提取ShouldEmitBreadcrumbs完整函数壳pin，
前期独审累计1635104B保留，不读取其他ORIGINAL或执行native。

协调者另做固定Git快照的有界定位，不读ORIGINAL正文：
对UE5502950的两个确切路径ls-tree预检，VulkanCommands.cpp40780B/blob
9fbd2c3fecf97c54d0891f2d907294cec10574a8，VulkanCommandBuffer.cpp27876B/blob
69af82fc6a5e6b13c0231e45905bc0fbf7bf90dd；只在这两blob精确grep两个完整符号。
结果前者1022为FVulkanDynamicRHI::RHIGetCommandContext、1049为RHIFinalizeContext。
前者40780B的固定Git SHA256为
d38daac1209e78bc287735be538d22906e807a1e09865a04dc3e56e11525af64；
再读995至1130行窗口（涵盖尾部实际submit）并单独hash一次，命令均exit0，
按完整blob计费的Git正文上界68656+40780+40780=150216B。
这不是ORIGINAL相等或真实执行/生命周期安全证明，dirtyPipeline未读写，
也不扩大其他worker既有读取权限。后续可依据此确切文件申请源码/组合验证。

纯A最终独审342fce8以06f7961合入，无具体发现；作者bb450e3以27ae62e合入，
三文件逐字节相同。独审完整21方法/0skip/0.292235秒/exit0，
另一独立重建不使用候选TarInfo/serializer，完整20480B与A/C/D相同；
该重建不是新增unittest方法。root新固定suite daemon-semantics-fixture CPU10s/wall20s，
`make test-carla-daemon-semantics-fixture`实际21方法/0skip/0.295秒/exit0。
run_cpu_checks只新增一个固定module映射，原两映射/限额不变；旧四helper、
metadata profile与config相对a5fdb62无diff，无新daemon/来源动作。

计划修订5ff7ba8仅改原计划，42493B/
05a35798b3948451a84ce571fb4c6225dfa1f5873391f4b2d446f0d7eb9f0e61，
候选+212/-54，A三文件和旧报告均冻结；原三发现仍须独审确认。
协调者曾误把复审发回作者ctx_dcea8f92687a，发现后发msg_3dc2634c5288纠正，
并明确abandon该assignment。该动作未停止物理进程；作者随后确认停止这次复审，
只有四条只读Git元数据命令，无正文审查/文件修改/独审材料，结果不作为独审通过。
正确原独审者续任务为ctx_29002ef2eeae/task_ee5d3e582f6f，位于carla-isolated-prepare。
P/F仍未授权；原始错误派发不隐藏、不作为闭环证据。

capstone独审385e24e以4fc814a合入，无具体P1/P2/P3；
ShouldEmitBreadcrumbs完整函数位于RHICommandList.h1442-1445，含LF137B/
e4af36bfd45cd8f9f55965d1f4daaa11968ee67c7f305f67181f284160322c61，
外WITH_RHI_BREADCRUMBS1437-1446。首次定位assert exit1、friend过宽中间片段保留，
后只用派生片段修正；ORIGINAL一次34123B、repo/cache963848B未超1MiB。
未建立post-delete reader，不确认UAF或直接改binding；新固定Git定位可供下一实现。

作者新native任务ctx_5d619be0f407/task_e126f4cdc9d5仅新增checker/fixture/tests/报告，
允许安全合入root a5fdb62取得当前canonical；冻结六输出/旧图保持。
用真实setter/getter/137B reader及最窄完整Execute/Translate/finalize/submit，
typed fake leaves替代task/trace/native-device/command-buffer，不删除关键控制流，
不解引用已删除对象，不把fake消费者当实际UAF或新生产authority。
新ORIGINAL仅VulkanCommands.cpp40780B/d38daac1209e78bc287735be538d22906e807a1e09865a04dc3e56e11525af64，
以及已审RHIContext、RHICommandList.h/.cpp、VulkanRHI.cpp/Device.h/Context.h固定七源。
本native阶段新增原源正文额度2MiB（含重复检查），旧4979596B保留，
累计最多7076748B；累计cap明确5MiB到8MiB，仅白名单，unique61到66/unique4MiB不变。
复用已审native_command限额：2CPU/AS1GiB/core0，
compile wall45/CPU35/输出64MiB，run wall10/CPU5/输出4MiB且更紧继承保留，
不detach/遗留所需子进程，不运行完整UE compiler/link、Docker/SDK/CARLA/GPU。
仅CPU源片段协议证据，整体T7/T8/T9、生产14/41/82/38/120秒与runtime PAUSED不变。

原计划独审者5f79d45已复核5ff7ba8，两P2/一P3在文本层CLOSED、无新具体矛盾；
作者修订与复审分别以24fba3e/5283d34合入，plan42493B身份保持。
静态16行清理必要门槛真值表确认UNKNOWN无image删除资格，
P5/F14/19commands/13paths26HEAD/90+30/原deadline均保持；
显式repo298236B、保守822524B<2MiB，没有执行A、P/F或实际来源动作。
具体无效果证据类别、B代码、CLI适配/proc权限/source与真实语义仍未证。

B新任务ctx_d2427aef72d8/task_9591aa42b968由实现作者承接，不承担自己的独审：
仅新增observe_daemon_fixture.py、test_carla_daemon_fixture_transport.py和实现报告，
固定P5/F14表、四态/owned清理、原deadline/raw/accounting/packet/source校验与fake流程；
默认PLAN_ONLY、--execute无条件PAUSED、live review pin=None，不能由JSON/env/CLI打开。
真实adapter可以有受固定pin门控的实现定义，但本次任何真实P/F、宿主binary/proc/
package、Docker/socket、来源目录创建均禁止；fake接口不产生来源/live证明。
未具体独审的no-effect类别第一版可全部不接受，F7未知一律UNKNOWN，
不name搜索/重发/补轮询/image-rm试探，UNKNOWN跳过F10-F13并保留未知效果。
保持HOME存在/值、唯一--config/host、入场AS保留不抬限，P与F不自动衔接。
纯fake tests用独立2CPU/AS1GiB/CPU10s/core0/file16MiB/wall20s，
不在shared setUpModule写资源；旧A/metadata/生产helper和14/41/82/38保持。

Native任务当时收到msg_stop_da8b82b65fb7e9c29e212ac0的10分钟无进展提示，
该通知明确still running/nothing stopped。root只读worker-show见liveness=live、
activity=working、input_accepted；worker-read返回历史分页，分页时sourceIdentity变化，
按原来源绑定停止翻页，未据此认定最新编译结果/进程退出或自动恢复。
没有stop/abandon/retry native任务；迟缓/无新交付不是产品编译失败证据。
随后作者主动状态证实已实现并完成测试，最终交付见下，旧提示不改变实际退出。

收到 `msg_83b987076314`：B作者提交 `3b47a24bc3b787e454ecd0f5770629e07fef4b6d`，
仅新增三文件；module38836B/
0db89b49fb9a7316192ad8349caca6b4bd4c1ce152e9d450c4e72e00b7256156，
tests38037B/9b2f0f7e00a4b8d3e2059d3a085f1f66ef4f774002cb36f8ab8fac7163ce61cd，
report20785B/ef4c5afa3779e369a0454420b4da7df3f85729a6cfa315a538888910dccac467。
最终30方法/0skip/0.949330秒/exit0，首轮27方法25通过2失败及必要后续复验保留。
固定状态机与raw重放全为SYNTHETIC/UNVERIFIED；真实adapter只有PAUSED定义，
实际Popen/HTTP、streaming/no-follow/held-fd、发布/watchdog/磁盘/来源尚未实现或证明。
原A/生产helper与计划复审报告未改，不产生新的真实P/F权限。
root派原独审者续任务 `ctx_671c139e6623` / `task_2f0a763f9562`，
实施和独审分离，只允许精确候选、直接离线依赖及有界fake测试，候选未合入。

收到 `msg_3d1404d475ef`：native作者提交
`a29fe15c97fc56a6751b085265c43737d04f8d53`，安全依赖merge为
`64e985266c0d6062c43f7c944a3bf6707262f628`，仅新增四文件共76638B。
checker13701B/8ffbcfe477c7ba07a022e713af1726be6f48c8a8cb31598db28413268d23730b，
fixture25476B/b3d853301bca56b9c58249ea27b87bfb187e972396610d2a6ca4968f1a7c5914，
tests13485B/22ed72df844b8ac1feb188c33db3218683caadf8a1147025ce76e1052f4a8ee2，
report23976B/b6117e5acf86a74ac3a2d472cb5f54feb1f330503710d41bbc8da40271ab7f63。
正式7方法/0failure/0error/0skip/3.382609804秒，9正向exit0、
Graphics原合约负例raw-6、6CLI拒绝exit2；首轮TOptional shim编译exit1/
stderr7817B与修正后的compile exit0分别保留。所有owned子进程已回收。
39定义使用真实控制流与typed fake leaves；两reader都在CmdList析构前，
析构后context绑定值延续到finalize，但没有post-delete解引用或已确认UAF。
原源本阶段1937704B、历史4979596B保留，累计6917300B；
unique66/2945694B，旧未知I/O仍未知。未修改生产API或冻结六输出。

root派另一位独审 `ctx_8bb98587608f` / `task_4fe73e8262da`，
只新增独审报告，允许一次固定模块测试及缓存package上的必要复现。
独审新阶段ORIGINAL正文上限1MiB，预计固定七源首末948462B，
加作者历史后已知累计7865762B，仍在明确8MiB总cap内；
不回填或重置作者原native阶段2MiB预算。unique只为新报告66到67，
unique文本4MiB不变；不另跑默认checker或读其他原源。
两路待审不改变5关闭/16开放；root本轮仅记录交付，不运行真实P/F或新native。

收到`msg_182af1e94320`，native独审报告
`bca0868c92e0c7e181a576a002b219cb17511cb3`以`3ccc6b0`保存，
14364B/9a8f5a5d1a76aeffe3f31552daae054b9a73492fe2997ca6d54d504c50848bbf。
一P3：setUpClass只查affinity/AS软值/core软值，漏CPU/FSIZE及硬限额；
两个无进程方法证明不完整父限额仍进入source-loader哨兵。
正式main有限额，独审唯一正式7方法/0skip/3.390577017秒/exit0，
compile0、9正向0、Graphics-6及6CLI拒绝2原样保留，17owned调用已回收。
真实方法组合无具体P1/P2；未确认UAF或完整UE/driver/runtime。
本次只正式首末七源948462B，监督已知累计7865762B，剩余522846B；
后续修正任务`ctx_f95930943cf5`/`task_e4021fb82ee9`新增ORIGINAL额度0B。
只改测试门槛并新增修正报告；全部soft/hard、affinity在目录/读取前检查，
接受更紧继承、不写共享进程限额；纯mock拒绝/接受回归，不重跑native。
独审报告与原checker/fixture/作者报告冻结，P3待原独审复核关闭。

收到`msg_a4a86c77931b`，B独审报告
`53f6c5da629358eecaf65a31ee98cefb65f997ba`以`e7dabf5`保存，
9904B/9b7d3c7f32699582eab830014fdae5f5d5174f43d65220af745aac2552f11370。
P2-1：samples内部float或entry_as超过wire整数范围，接受后生成自身validator
不能重放的失败Evidence；P2-2：单流均合法仍可聚合超过P4MiB/F8MiB，
10项fake操作执行后finish抛异常，无失败Evidence返回。
P3：environment在完整序列化之后才检查64KiB，不能限制之前的分配。
原30方法/0skip/0.955879秒/exit0；三独立负例2ERROR/1FAIL/
0.015393秒/exit1，另聚合负例1ERROR/0.085484秒/exit1，分别保留，
不合称34通过。真实adapter缺口本身未被误列为本轮准备代码缺陷。
原作者修正任务`ctx_d532b1307fbd`/`task_f2439259ccad`只改module/tests
与新修正报告，明确接受零dispatch预拒绝有限synthetic超容量输入，
或可独立重放的有界INCOMPLETE，不能放宽A parser/4MiB/8MiB。
环境先做有界输入成本检查，保留HOME/home/CODEX_HOME存在和值。
新fake完整模块与定点回归沿用wall20s/CPU10s/AS1GiB/两CPU/core0/file16MiB，
不联系daemon/系统来源、不修改冻结报告/A/生产helpers/使用输入。
两路修正均待独立复审，不合入候选，不执行真实P/F或production，
5关闭/16开放与GPU/runtime PAUSED及14/41/82/38/120s保持。

收到`msg_483c4df66b43`，native父gate作者修正
`c8311259b55fd6a69ab308018d111b16ed0eaffa`已交付。
仅改test19496B/0ab93d2ad2ff33d35a6cce2aec38e6e964150260962a4fba1aabe6ce790f6ead，
新增report8862B/4e337727bde3dd066c4cc80ccf0cffcec6bc600547f47fddf8d19ef944eaf12c。
setUpClass在目录创建前只读检查非空至多2CPU，以及AS/CORE/CPU/FSIZE全部有限
soft/hard上界和更紧继承，不设置共享资源/环境。新增独立纯mock类首轮9方法/
0failure/error/skip/raw0；unittest0.091秒，含载入0.150050523秒、
supervisor至回收0.202246818秒，分别记录不混用。
外层wall20s/CPU10s/AS1GiB/两CPU/core0/file16MiB；
回归内部禁止Popen/socket/source读取或资源环境写，合法输入只到mock目录哨兵。
14个旧helpers/native methods/main与所有冻结文件未变，唯一固定测试子进程已回收。
新增ORIGINAL0B，监督累计7865762B与旧UNKNOWN保持；未重跑native7方法或checker，
不将9mock与旧7native加成新完整运行。原审查者续任务
`ctx_7b57e00039fa`/`task_6b4dde6bb47b`仅定点复审与9mock测试，ORIGINAL额度0B，
候选仍未合入，P3仍待独立关闭。

收到`msg_55dd80e779ec`，父gate精确独立复审
`529d3eca5b51b4b474be2acd4072d085d84ccc1c`确认原P3 CLOSED、无新具体P1/P2/P3；
报告6928B/a91d4581a94b64a78a0bd09311913807ce976dff98128e3476df50359ef8cef7。
固定9mock方法/0skip/0failure/error/0.089秒，独立原两触发2方法/
0skip/0failure/error/0.001秒，专用进程raw0、含import脚本0.123137548秒分别记账。
父状态/patch/LAST_AUDIT恢复，14旧定义/main和冻结文件不变；
本轮ORIGINAL/package正文0B、无native执行，旧完整7方法不冒充新版重跑。
root依次cherry-pick初始native、gate修正、复审，
本地为`7e70edc`/`ae7f863`/`678ef8d`，未merge作者分支或修改ORIGINAL。
最终checker/fixture/test/三报告身份与已审candidate逐一匹配。

root只在固定CPU runner增加第四个精确suite `context-replay-parent-gate`，
映射到`tests.test_carla_context_replay_binding.ContextReplayParentGateTest`/CPU10s；
前三个映射/限额保持，不开放任意模块或native类，wrapper仍两CPU/AS1GiB/
core0/file16MiB、wall20s，保留更紧继承。
新增Makefile入口`test-carla-context-replay-parent-gate`实际9方法/
0skip/0failure/error/0.092秒/exit0；这次运行验证接线，不与作者/复审或旧native相加。
另两个固定入口`test-carla-context-replay-binding`与
`carla-context-replay-binding-check`只`make -n`/exit0，不实际读取原源或native执行；
前者走原专用main，后者只package，均不是UE/driver/GPU入口。
本轮root新增ORIGINAL0B，监督累计7865762B/8MiB、余522846B和旧UNKNOWN不变；
没有重跑完整test-local/compat、默认checker或native7方法。
父gateP3关闭仅支持SOURCE_NATIVE_PARTIAL合入，B传输两P2/一P3仍待作者修正，
21项5关闭/16开放、production14/41/82/38/120s与所有PAUSED前提保持。

收到`msg_33cdcf6812ad`，B作者修正
`bcef5754c4f15c373997e7616bcd6bdaf8f2f0ad`仅改module/tests、新增修正报告。
module44110B/d9ea1942f413c86459fe40cc007a17b4ecd62b2fd25f2244a85c2c2331b26876，
tests48420B/8cff65b8784ba42a074f086b2d260b0896d9dc362fd68ff047d8e81a369c4670，
report14595B/32bf0616d5da97cd68bc3915f001c064da9983b38b0f2d5d697536b37a03b347。
完整wire结构/嵌入深度和AS范围先验拒绝，有限脚本的阶段总容量在零dispatch准入，
覆盖base64/metadata/receipt错误尾部；环境先核对字符/转义成本，再序列化。
作者12定点/0skip/0.196043秒、5定点/0skip/0.057734秒分别PASS；
最终完整新模块仅一次41方法/0skip/1.467207秒/exit0，不合成58独立方法。
正常P/F四receipt/raw SHA逐字未变，原30PASS及四缺陷probe exit1历史原文保留；
另一次报告路径后缀查询exit128已在新报告记录，不算成功读取。
原A/报告/计划/生产helper/使用输入未改，不产生真实adapter或执行授权。
root将精确修正交原审查者续任务`ctx_83b033c4b0fc`/`task_02f827ca0e65`，
只允许最终41方法一次及必要独立旧触发，沿用wall20s/CPU10s/AS1GiB/
两CPU/core0/file16MiB，不访问真实系统渠道、原源或native。
复审重点为原两P2/一P3与相邻失败账、容量上界、嵌入深度、环境保全；
准备代码与真实streaming/来源能力严格分开。三发现待独立关闭，B候选仍未合入；
root本轮只记录交付，不重复作者测试，不扩大14/41/82/38/120s或解除PAUSED。

收到`msg_662542299f66`，B独立复审
`1f4b9601f1bcc3106996eadfe3a6c1680ef3efc4`以`76ec6db`保存，
report16409B/095c52f999029cd886a83f3dd8788fa55edb26d7f6dd80b2ee89ffdefee5e9ea。
P2-2有限脚本共享字节容量与P3环境预检CLOSED；P2-1的原samples/AS触发修复，
但派生计数仍越wire范围，整体OPEN。正常P脚本单C:P2设rc=-9/
observed_stdout=MAX_INT，8项fake操作后返回INCOMPLETE，
receipt observed_stdout_bytes=9223372036854779667，
raw保留单项9223372036854775807和-9；validator拒绝JSON integer range。
这不是实际daemon巨大输出，纯内存计数即可复现。
独审完整41/0skip/1.456851秒/exit0；
旧触发4/0skip/0.150181秒/exit0、边界2/0skip/0.063489秒/exit0分别记账；
计数probe1/0skip/ERROR/0.009857秒/exit1原样保留，不合成全通过。
正常P/F四字节身份与原版相同，A/报告/生产冻结，未执行真实系统渠道。

root派原作者续任务`ctx_27cab71f0030`/`task_9ab656051226`：
只改B module/tests及新计数修正报告，先原样cherry-pick本复审；
沿既有有限脚本准入，对所有可能保留行stdout/stderr的observed分别检查总和
在A.MAX_INT内，越界必须零exchange拒绝，不截断/饱和/改类型或放宽reader。
同时审计其他生成numeric sum的固定上界，覆盖P/F、两stream、合法端点、
原exit/异常/缺证/cleanup尾部与可重放INCOMPLETE，正常P/F身份保持。
只纯fake定点及最终新模块一次，沿用wall20s/CPU10s/AS1GiB/两CPU/core0/
file16MiB，更紧继承保持；新增ORIGINAL0B，无系统来源/native/真实P/F权限。
新报告不得把旧计数probe ERROR回填为通过；P2独立关闭须原审查者再复核。
B代码仍不合入，主验收16OPEN与production14/41/82/38/120s/runtime PAUSED不变。

收到`msg_a33df26befa3`，计数修正
`655d8ea3e2c15f3ebcba555f8c4b71097095b9e8`已交付：
module44463B/19f510adaf99aad66ed660f52246701651e1805b95b4da3c90899c550e2bc7a0，
tests56980B/9652210cf5f00acaffd0e4a7582160fc8254365fa5a5b4343bb23666bf2e09cb，
report12349B/2c1af1fe266925751da5f08767d2042a43b4824e3af268437a155afd88f6b60c。
module仅六行：完整phase循环中stdout/stderr独立比较MAX_INT-累计再加，
不生成域外中间和；包含MissingEvidence零值与潜在cleanup/source尾部。
新回归验证P/F两stream越界零exchange拒绝、MAX/MAX-1/较小合法总量、
None/KeyboardInterrupt及可重放INCOMPLETE，其他固定派生数字粗界已在新报告列明。
作者11定点/0skip/0.347478秒/exit0、最终完整新模块仅一次50/
0skip/1.786787秒/exit0分别保留，不相加；正常P/F四份bytes/SHA不变。
旧41PASS及计数probe ERROR/exit1、冻结A/报告/生产输入不改，原源新增0B。
root派原审查者续任务`ctx_6780c8083c11`/`task_8391d0317983`，
只最终50方法一次及必要独立计数边界，仍wall20s/CPU10s/AS1GiB/
两CPU/core0/file16MiB，原源额度0B，无真实系统/adapter/native动作。
P2-1待独立关闭，P2-2/P3既有关闭结论不重写；B候选不合入，
本轮root仅记录交付、不重复测试，不解除任何P/F、production或runtime前提。

收到`msg_5b20d01dceb9`，最终计数独立复审
`475ddcb4d84078e63da776da20fd2c39656e7f7b`确认原P2-1残留CLOSED、无新具体P1/P2/P3，
report14403B/5472704b111867b33b99ab40c3c423389970d8ee7fba826b634106615d934449。
独审最终50/0skip/1.779894秒/exit0、窄计数7/0skip/0.218393秒/exit0分别保留，
原MAX触发零exchange拒绝、合法两stream MAX及异常/缺证/cleanup尾部可重放。
正常P/F四份bytes/SHA与原版相同，P2-2/P3既有关闭及旧exit1历史保持；
未执行真实渠道或读取原源/宿主来源。
root依次精确cherry-pick初始B、首轮修正、计数修正、最终复审，
本地`13dd120`/`fe4cf4d`/`8f75a4b`/`6db33bf`；旧两独审已在main，不重复引入。
最终module/tests/三作者报告/最终独审身份逐一核对与已审候选相同，
未merge作者整个分支，A/旧production与使用输入保持。

root只新增第五个固定CPU suite `daemon-fixture-transport`/CPU10s，
前四映射不变；新Makefile测试入口wall20s/两CPU/AS1GiB/core0/file16MiB，
实际50方法/0failure/error/skip/1.802秒/exit0，验证新接线，不累加作者/独审结果。
新增计划入口首次用`python3 -I -B -S scripts/carla/observe_daemon_fixture.py`，
因-I不保留脚本目录，import同目录daemon_semantics_fixture失败：
Python raw1、make exit2，未进入流程或产生真实I/O，失败在此保留。
只将Makefile改为`python3 -E -B -S ...`，忽略Python环境注入并保留固定脚本目录；
复验exit0、mode PLAN_ONLY、P5/F14/26HEAD、review pin null及四权限false。
已审module未改，测试50方法在参数修正前已通过，无新module变化所以不重复执行。

用户要求继续全部实现，root安排下阶段仅文档计划
`ctx_2b3233b486f6`/`task_77b50faadbee`复用原作者工作区，
先原样引入最终独审，仅新增`docs/carla-daemon-local-adapter-plan-20261205.md`。
精确既有repo来源新额度2MiB含重复、原源/宿主来源0B，不扫目录/跑旧checker。
要求对实际streaming/P5-F14固定transport、owned子进程期限回收、
component no-follow/held-fd源身份、原子不覆盖发布/磁盘监测及独立接口给具体分阶段
文件/API/失败矩阵/测试与验收；已审SyntheticIO保持SYNTHETIC，不提升为live证明。
默认/import/execute在I/O前PAUSED、pin None不可由JSON/env/CLI打开，
P不自动F/F不自动production；未写adapter代码或执行P/F。
计划交另一位agent独审后再安排具体实施，不能因当前三发现闭环越过真实来源/CLI前提。
本轮root原源与系统来源读取0B，production14/41/82/38/120s、
21项5关闭/16开放、所有GPU/CARLA/runtime PAUSED保持。

收到`msg_819684805dd6`，作者adapter分阶段计划
`fbeea3744db56dbc4e980e0336e843bde9745344`仅新增文档，
33856B/12105ab1ba68da991bda418f6d5c296487ef42aec19ebe80e27a0f9d95d9e7d5。
root以`c062000`保存待审方案，不作实施或live授权。
作者提出L0 records/budget/deadline纯内存、L1 held-fd/files/publisher/disk、
L2固定child与socket、L3新schema/流程接线；P/F分别另有独立门槛。
保留exact SyntheticIO原域，不能把预知脚本容量变成真实streaming先验，
default/import/execute继续无I/O拒绝，独立P/F pin初始None。
作者静态5链接/19命令/预算算术exit0、默认/staged空白exit0，
既有repo正文559913B，含新文档/Git重复768KiB预留保守1346345B<2MiB；
原源/宿主来源/真实采集0B，未跑tests/checkers或实际命令探测。

root派原独立审查者续任务`ctx_3e6420aaf70d`/`task_5eb9f00bb27f`，
只cherry-pick候选计划、只新增独审报告，静态复核L0能否独立实施、
192KiB预留与共享4/8MiB、512记录/错误尾部、检测字节与真实observed、
不可续期deadline/reap/daemon effect区分、held-fd/发布/磁盘/继承资源、
L0-L3接口与真实来源/CLI未知门槛，不实施或执行它们。
独审新repo正文2MiB，原源/系统来源0B，不导入inventory/runner、跑测试或扫描目录，
不假定package/build→commit映射已认证。问题交作者修订，不自行修方案。
现只处于方案独审，L0未派发，P/F/production/UE/GPU运行未获准，
16项OPEN及原生产14/41/82/38/120s保持。

收到`msg_e1a07cc5828f`，adapter计划静态独审
`19a9bc94a99d192f4220893a0d7a143e8adf9f90`以`4e76d21`保存，
report13368B/89a6147bec45e9a9f9d1c09925d5f815fd7a9ef082bcbb09794110ec17f8ab09。
计划P2：L0只内存但reparse只接receipt/ref/profile，没有显式正文bytes，
不能独立核验真实正文或会夹带L1文件I/O。计划P3：双device各有baseline，
但未规定共用P8MiB/F64MiB free-loss，逐device各给一份会放大额度。
未发现其他具体P1/P2/P3；独审只链接/算术/文本，不跑tests/checkers。
明确repo正文488279B，加重复检查保守1012567B<2MiB，
原源/宿主来源0B；固定inventory本地ENOENT诊断保留，后从精确Git对象读文本，
不将组命令最后exit0冒称各次sed成功。A/B/生产/旧报告与使用输入不改。

root派原作者修订`ctx_11b6dceb1b12`/`task_8f43096e10db`，
只cherry-pick本独审并修改原计划单文件：给L0显式有界精确dict[str,bytes]正文域
或等价data-only签名，先len/聚合/固定键/缺多/类型检查再hash/decode，
inode/ownership只作描述；缺正文拒绝，无filesystem/callable/fd/plugin fallback。
held-fd内容绑定留L1/L3，验收覆盖同ref不同正文X/Y与全I/O哨兵。
双device按st_dev去重，各自reserve256GiB；共同free-loss只累加各baseline到current
非负损失，checked单位/乘法/加法，共用原P8MiB/F64MiB，不由另一device增空闲抵消。
只静态算术/链接/空白检查，新repo2MiB/原源与宿主来源0B，无测试或实际采集。
修订后交原审查者定点复审，未独立关闭前不派发L0，
P/F/runtime/production及14/41/82/38/120s和16OPEN保持。

收到`msg_94c556a55627`，作者计划窄修订
`2e9fef8aedec3f0a9a05ee139d0969f56ff4e830`单文件+178/-15，
45671B/356f546c0baee1e4aa12fa0414ab64066a83b098ac06150c83cb31c6b357f67d，
root以`ce33b73`保存待审版本。初版fbeea37与独审19a9bc9仍可追溯，旧发现不回填。
新L0四输入签名明确精确bytes/ref tuple/dict[str,bytes]/profile enum，
先每份/聚合/固定键/缺多/类型再decode/hash；X/Y正文和所有计数/原exit/授权绑定。
无Path/fd/callable/plugin/fallback，inode/ownership只描述，L1/L3负责实际来源。
双device按st_dev去重，available=f_bavail*f_frsize checked-multiply，
各自reserve256GiB，正loss checked-add共用P8MiB/F64MiB；
增空闲不抵消，缺样本/未知/漂移失败，尾样本仍收费原entry/byte。
作者仅6链接/固定19命令/损失拒绝与合法边界算术、默认/staged空白exit0，
原计划+独审47224B，含重复预留保守833656B<2MiB；
原源/系统来源0B，无tests/checkers/helper import/fstatvfs/实际采集。
root派原审查者续任务`ctx_c4f520149dbd`/`task_51d02804458e`，
仅静态定点复核两项契约及L0能否独立实施，只新增复审报告，
新repo2MiB/原源0B，不运行任何阶段代码。
P2/P3仍待独立关闭；192KiB/P8-F16/64KiB failure最坏schema仍须后续L0交付独审，
L0尚未派发，所有L1-L3/真实来源/CLI/held-fd exec/packet消费/发布磁盘未知保持，
未打开pin或授权P/F/production/runtime，不改16OPEN或原限额。

收到`msg_16795c740d4c`，计划定点复审
`c16448dc628f1bfdff5932500db3270ac2856585`以`f3b0be1`保存，
report11143B/6781355c782c85213bcff56e955e684c0b3b956b405dd5874a15161d0b6bfff7。
原P2显式内存正文及P3双device共同限额在计划层CLOSED，无新具体P1/P2/P3；
只静态核对四输入/预检顺序/隐含I/O替代及六向量，无tests/checkers。
明确repo334618B，含重复保守858906B<2MiB，原源/宿主来源0B，
原报告/A/B/生产和使用输入保持；不将方案关闭当代码实现或live授权。

root明确批准且只派发L0实施`ctx_08512b6b1f16`/`task_925392e5ff9e`，
复用原作者工作区，先引入本最终独审，新增module/tests/实现报告三文件。
要求实际可用的LocalProfile/PhaseBudget reserve-commit-cancel/
PhaseDeadline显式整数/RecordCodec四输入纯内存重放/两device算术，
固定schema与最坏byte/entry表必须证明192KiB内部预留及P8/F16收尾可表示，
不够只允许更早INCOMPLETE或收紧正常输入，不扩原4/8MiB、64KiB receipt。
检测byte/prefix/observed/EOF/未读unknown、原exit/异常/daemon effect分开绑定，
MAX_INT/派生计数、原deadline和所有raw/name/role/phase/授权伪造有回归。
只显式bytes/data-only，不文件/fd/clock/env/limits/child/socket或新execute/pin；
四个live/capture/build/production=false，B exact SyntheticIO/原A schema不改。
测试外层wall20s/CPU10s/AS1GiB/两CPU/core0/file16MiB保留更紧继承，
不得setUpModule写共享资源；最终新模块一次与必要定点分别记账，原失败保留。
精确计划/最终独审/A-B必要纯API及报告新repo正文2MiB，
新代码自检另明确列保守账，原源/宿主来源0B，无目录扫描或其他阶段探测。
交付后另派独审再root接线，当前只有启动回执，无新代码/测试通过结果。
L1-L3/真实来源/CLI/执行packet/发布磁盘仍待另行实施与验证，
P/F/production/runtime与14/41/82/38/120s、16OPEN保持。

收到`msg_9939d40855a9`，L0作者候选
`dd7fc38977b958c4a7ccb91c2034d3dcdb4f59cb`仅新增三文件：
module42751B/e6d65b79e2285703d28287d6fdff491719008a21a6ce828f38730583ba1882a6，
tests36736B/2ebd4e36260fce73878138f2239766196651254400569a0af804ae503c713064，
report21344B/1cc1cf0b8d41b849e03d1315349e6ff909f45d3422747785d4e9a825fa5e2425。
包含实际profile/budget reserve-commit-cancel/probe/四输入正文codec/
绝对deadline整数/两device共同loss，无CLI/main/execute/pin/真实I/O。
报告给七类tail精确字段、1280B每行及9088B合计保守界，
82正文/七tail的F receipt43500B可重放；尚未独审认可，不当作上界已最终证明。
作者定点10方法unittest0.034秒/wrapper0.109秒、定点7方法0.038/0.112秒，
最终完整一次42方法/0skip/0failure/error/exit0，unittest0.087秒/wrapper0.161秒。
时间与重叠方法分开记录，本轮作者无测试失败；旧历史原文不改。
作者显式旧repo191612B，含三import与Git预留上界655953B，
三新文件自检另列2MiB保守账；原源/系统来源0B，A/B与所有旧输入冻结。

root同时派两路独审，均只新增自己的报告、从固定候选Git最小export测试，
不merge作者/root整历史，不改候选、不push：
`ctx_7583e18fa7f4`/`task_6fdd54f37b63`负责四输入codec/wire/正文独立重放/
原exit/parsed/授权与未知格式，允许唯一一次完整42及必要窄反例；
`ctx_58c79d73067a`/`task_ac8fd2d88fd6`负责budget/reservation/probe/tail/
最坏byte-entry/deadline/device/no-I/O，只做独立窄反例、不重复完整42。
两路固定外层wall20s/CPU10s/AS1GiB/两CPU/core0/file16MiB保留更紧继承，
新旧repo各2MiB、probe/报告自检另列账，原源/宿主来源0B，不跑旧B/A/native。
回归内部全I/O哨兵，loader源码读取与应用层I/O分开；不照抄作者报告heredoc执行。
两路发现交原作者修正，不由审查者改实现。当前候选不合入，
root本轮只记录身份、不重复测试，L1-L3/真实P/F/production及runtime继续未授权，
16OPEN、生产14/41/82/38/120s保持。

收到`msg_346146a7b390`，L0 codec独审
`d88a02db4f7e48541d3c1836035d8b66d5491ac2`以`3f063b5`保存，
report13208B/68955cdf9c96fa40dab1c72e428c81a76bfdcc4745f71064bf58051da8a15757。
两P2/一P3：已fail的before/after合法HEAD目录size1/2漂移仍使encode/reparse抛错，
CONTROLLER重复PID/原exit不绑定P5/F14主体，SOURCE=DRIFT不独立派生INCOMPLETE。
固定42/0skip/PASS，unittest0.087秒、suite0.086608秒、wrapper0.159433秒/raw0；
独立6/0skip为3PASS/2FAIL/1ERROR，suite0.014600秒/wrapper0.051774秒/raw1。
这三个不通过是新缺陷复现，原完整42不能作为修复或关闭证据。
独审输入保守1292464B<2MiB，自检另列512KiB，原源/宿主来源0B，冻结未改。

root派原作者修正`ctx_cd4ceb947664`/`task_1072ba83d59d`：
仅改L0 module/tests及新codec-fix报告，先引入该精确独审。
HEAD必须从原before/after正文重算漂移并可封装完整失败账，不删after/复制before；
CONTROLLER明确末槽归属、绑定原PID/rc/exception，未知与未执行不能伪造一致；
明确DRIFT等失败tail纳入独立不完整规则，不能靠调用者记得额外fail。
若schema变化重新给最坏byte-entry证明，不改原实施/审查报告或放宽预算。

随后收到`msg_11e5d2b0d54c`，预算专项独审
`bc4a1040ccb430cac5f683f208cd194222010b93`以`7ad6b38`保存，
report14126B/6d4ecc96006618c9acf8c352470f0e9d7e70f2ca4c22dc5f7a5f83f83d5658e6。
两相关P2：B1 257+256源行raw已接纳（27182B/normal64454B），
encode及fail后仍shared-manifest-lines而无可重放失败packet；
B2 单份512源行+503永久entries后，receipt entries504+manifest512+1ERROR仍被接受，
源行未入normal<=504/496及共同512的账。没有要求物理文件记录，是纯内存协议计数缺口。
13定点/0skip/0failure/error/0.033秒/raw0含9独立与4必要作者方法，
两发现方法OK是成功复现，未重复完整42；后包络单方法最后0.003秒/raw0另记。
首wrapper被unittest自身clock哨兵阻断exit1、初schema包络59852不足均在原报告保留；
最终封闭旧schema保守receipt P16520/F59930B、复杂实际F46388B，
tail最大975B，probe pending/原deadline/六device/no-I/O正向有证据，
这些正向不关闭B1/B2或自动支持修正后新schema。
独审输入1352582B<2MiB，自检另列512KiB，原源/宿主来源0B，
旧native7865762B/UNKNOWN保持，不读旧package或原源。

root通过同一active dispatch追加`msg_79b7825de0c3`，不是另起冲突实现任务：
将B1/B2纳入现有module/tests/同一新修正报告，独审新增报告在安全阶段只cherry-pick，
不得覆盖正在进行的dirty修正。有效源行必须逐行与事件/永久容量共同扣账；
已传入/commit超额正文保留真实bytes/总行数，可用明确rejected/partial失败域，
不能把所有有效源行改算1stream、clamp512、删raw或扩额度。
新回归覆盖两清单共享513、512+容量、P/F边界、增量未完整末行及可重放失败，
需要更新精确schema/最坏表。五发现由两原审查者分别复核，不能作者自宣闭环。
当前L0不合入，L1-L3/P/F/production/runtime未推进，
4P2/1P3是新L0问题，不重开既有B/计划已关闭项，16OPEN与原预算保持。

收到`msg_fa439472ecfa`，五发现修正
`c951cd9ec183cd2aa1bdcd24a3a1171afa4bf8ea`仅改L0 module/tests并新增报告：
module47987B/2cd29687598440b2dfa950031d4b3ba51c0b1caabdd12af4f4114750b42234fa，
tests60819B/819e69946a5e3dbbce905a8d2249dc8828858526cbf3959ca182013c962546be，
report19176B/8f3896f6d47f52844bc7e57b65eda7e85ffec495bd68360b12360c269f4fe3b8。
新schema `carla-daemon-local-memory-v2`拒绝旧v1，不静默重解释；
HEAD实际漂移计数强制INCOMPLETE，CONTROLLER按profile绑定P5/F14和P1/F1事实，
七类tail明确失败封闭表，仍不认证kernel/来源或打开四权限。
manifest admission记录complete/accepted/rejected/fragment，正常有效容量逐行收费，
原raw/真实行数保留；513行两源raw27182B、base2+502正常源行=504，拒绝11行，
rejected是有界失败诊断而非被准入有效源行。原512源行后capacity503现拒绝，
capacity先满后raw仍可保留为INCOMPLETE；reader从正文/capacity独立重算所有分区。
schema加4个counts与admission，不扩4/8MiB、192KiB内部reserve、entry512/leaf128。
作者新包络P17419/F60831、7tail仍1280/9088；正常P控制4701→4800B、
旧F43500矛盾controller修为新版42997例子的差异均在新报告保留，
不声称输出未变或把旧例子回填为新版通过。

作者首轮五触发3FAIL/2ERROR/raw1，suite0.010735秒/wrapper0.087646秒；
修后12定点PASS/0skip/suite0.232736秒/wrapper0.313366秒/raw0，
包络单方法PASS另记；最终完整一次56/0skip/0failure/error/
suite0.330909秒/wrapper0.410000秒/raw0，不合并重叠方法。
旧42 PASS与两独审失败/缺陷OK/clock wrapper首次失败/旧包络历史原文不改，
原源/宿主来源0B、旧repo上界1022943B、自检另列2MiB，冻结A-B/生产/报告不变。

root同时交两原审查者定点复审：`ctx_00038c22ec9c`/`task_bc66dcb81b7b`
核codec原三发现并唯一跑完整56；`ctx_4d4dff12b7df`/`task_efaba9b0095d`
核B1/B2、增量/partial/probe-LF/pending及新最坏包络，只做窄反例不重跑56。
两路只新增各自复审报告，不改候选；新旧repo各2MiB/selfcheck另列，
外层wall20/CPU10/AS1GiB/两CPU/core0/file16MiB保留更紧继承，原源/宿主来源0B，
不跑旧套件或L1-L3/真实系统动作。五发现仍待各自CLOSED判断，
root本轮只记录精确身份、不重复测试、候选不合入，
16OPEN/14-41-82-38-120s及所有真实阶段PAUSED保持。

各作者提交窄实现、测试、实际不足和关联源码身份，协调者安排独立审查。
T5 完成必须是本轮实际阻塞已修复并验证；单纯记录失败只完成一次实验记录，
不能勾选“问题已解决”或“全部能力完成”。
T6 随阶段提交学习材料、具体命令和证据位置，并在最终结果到来后收尾推送。
