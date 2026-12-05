# 首次 metadata 失败：只读取证与兼容方案

日期：2026-12-06，Asia/Tokyo。任务 `task_74826ae22993` /
dispatch `ctx_2615dbf644e0`。本次不是修复实现，也不是采集重试。
实际工作区为 `/home/my/orca/workspaces/my-ad/carla-ue-worker-wiring`；
开始时干净，在保留已有提交的前提下合入指定 main
`664336804743d549004c3f6e0af00676c6e48370`，无冲突；
本地参考 merge 为 `e15ea4aee541564922200af65336c7d884d0d5ba`。
本次只新增这份说明，不改生产软件、测试、白名单或执行预算。

## 结论

此次失败是**未接受的 daemon/API 语义 cohort 被明确拒绝**，
不是 metadata 文件已经复制失败，也不是 HTTP 传输失败。
保存的第一个 HEAD 确实返回 HTTP 200；生产 parser 在检查版本组合时停止，
没有认证它携带的 stat，也没有读取后面的包文件。

不能从这份响应推导“29.2.1 的 Lstat 有漏洞”，也不能推导“29.2.1 已经兼容”。
官方固定源码显示，两个版本的关键 Stat 函数体相同，但上层错误分类、
版本边界和文件系统视图实现仍有差异；本机 daemon 的实际二进制/依赖来源未绑定。
下一步应先形成独立兼容性 profile 和最小负例，再另行审查是否允许新 attempt。
不能直接把 `Docker/29.2.1` 加入现有白名单。

## 保留 attempt 的事实

唯一获准读取的 attempt：

```text
/home/my/workspace/autodrive/my-ad/artifacts/carla-private-ubt-metadata/
carla-private-ubt-metadata-20261205T165927Z-7cc0320efe824ea0aa9fc5a898d25e7b
```

目录行折叠仅为排版。实际文件中是同一连续绝对路径。

| 固定文件 | Bytes | SHA256 |
| --- | ---: | --- |
| inventory-result.json | 24702 | `e66e5880229a3693d26a3d52653c18ccf81ec95125845f7fbba2855d868e076a` |
| package-parent-before.json | 807 | `730d86a78042abec7940a002b8b71d19b8386d451cc0b070a469cf089727d698` |
| package-metadata-before.json | 6421 | `dcdc4ca4339b835c65c1ab50623711abb2a2afcc13af15d5ec56a9123e38cf60` |
| control-0.stdout：image inspect | 3514 | `d1deee9059cd2e0763b6cb7d8d9152df86e450bdd13c71404c97d98fe3479cee` |
| control-1.stdout：create | 65 | `f43c97367ac077816e44bee4e7bdbdd3941b69ef45ac332eaf4032837982d7da` |
| control-2/3/4.stdout：三次 inspect，各自 | 8323 | `d1c6b77946625a00edf89162d84767ff8d38d44a3fb4ed023ec61274e105aff8` |
| control-5.stdout：ordinary rm | 65 | `f43c97367ac077816e44bee4e7bdbdd3941b69ef45ac332eaf4032837982d7da` |

六份 stderr 都是 0 B，
SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`。
六个 control 的 `raw_returncode` 都为 0，`capture_complete=true`。
这些控制命令成功不使整个 inventory 成功；调用者报告的 CLI exit 为 1，
最终 status 为 `METADATA_INVENTORY_INCOMPLETE`，`build_authorized=false`。
CLI 原始退出由协调者提供；本次没有获准读取其他 CLI log，也没有重新执行。

记录中的 full container ID 为
`dd006aee69ef7fdb99a713f5969e2d0417c4206dab7db47f8a86c88c22e652df`。
create 与 rm 的原始 stdout 含相同完整 ID；三份 inspect stdout 字节相同，
均为 created / Pid0 / Running=false / RestartCount0 / 零时间 StartedAt /
零 mounts / OOMKilled=false。result 中的 cleanup 记录也确认同一身份，
`cleaned=true`、ordinary rm 成功。没有对这个已删除 ID 做任何新探测。
“从未启动”是这些保存状态与既定操作集合内的结论，不扩展为无限时间的监控证明。

实际 copies 为 0；parent HEAD 为 1。
control 原始流合计 28613 B；HEAD request 146 B、response 332 B，
相加 29091 B，与 result 的 transport/metadata 计数一致。
共享 stream 为 478 B，正是该 request+response。
result 的 14/41/82 是配置/计划上限，不是实际完成的复制、父目录或请求数。

## 原始 HEAD 与本地精确拒绝点

对保存的 base64 用严格解码，没有连接 socket：

```http
HEAD /containers/dd006aee69ef7fdb99a713f5969e2d0417c4206dab7db47f8a86c88c22e652df/archive?path=/root HTTP/1.1
Host: docker
Connection: close
```

保存字节使用 CRLF，末尾为空行。请求没有 `/v1.xx` 前缀。
146 B / SHA256
`d72155bb1da2273d69fd235a93f5bae049ab1d69cc64b1ff7b1ff3c76f81922f`。
响应 332 B / SHA256
`727479a1c44b3568a786ac7b3ecb1079377e87230a116da2fb337267971c462d`，
关键字段如下，均是未认证的 daemon 声明：

```text
HTTP/1.1 200 OK
Api-Version: 1.53
Docker-Experimental: false
Ostype: linux
Server: Docker/29.2.1 (linux)
Date: Sat, 05 Dec 2026 16:59:27 GMT
Connection: close
```

X-Docker-Container-Path-Stat 的 base64 解码为：

```json
{"name":"root","size":4096,"mode":2147484096,"mtime":"2026-09-02T04:42:24+08:00","linkTarget":""}
```

mode 是 Go FileMode 的 directory 位 `1<<31` 加 `0700`，不是 POSIX
`S_IFDIR` 数值。该有限 stat 没有 uid/gid、inode、设备号或内容身份。
它描述 `/root` 的观察，不描述其后 40 个父路径，也不是整个树的快照。

本地精确 `ue_private_link_ubt.py::parse_parent_head`（:128-173）按顺序检查：
固定 request → 完整/有界 header → direct 200 → 无重复/非法 header →
无 body/chunk/redirect → **server/API cohort** → stat base64/JSON/普通目录条件。
:147-149 只接受 server `Docker/27.5.1 (linux)` 与 API 1.44/1.45/1.46/1.47。
真实响应两个字段都不同，因此产生保存的确切错误：
`PRIVATE_UBT_INCOMPLETE: unknown daemon parent-Lstat semantics/server API cohort`。
不是 stat mode 检查报错，不能把后续检查的未执行说成已认证通过。

`run_isolated_baseline.py::_package_parent_head`（:1469-1527）在 finally 保存
完整已接收响应，在异常分支记 error 并停止；循环不会跳过 `/root` 继续。
InventoryDocker 复用该 transport；失败后仍走原身份校验与 ordinary cleanup。
现有 synthetic 测试的正例明确生成 27.5.1/1.47，而 unknown-daemon/symlink 是拒绝例。
这些测试从未证明当前 29.2.1 daemon 已支持。

本次只从 helper AST 选取上述纯 parser 及它直接使用的固定常量/函数，
没有 import 完整 inventory/runner，也没有触发它们的 source loading：
执行入口为 `python3 -I -B -S -c`；正文使用 `ast.parse` 选取
`require/strict_json/metadata_paths/metadata_parent_paths/parent_head_request/parse_parent_head`
和四个 PACKAGE/PARENT 常量，再对保存 row 解码并执行下列两个调用，
没有执行被排除的 module imports、其他函数或命令。

| 本地纯 replay | 实际结果 |
| --- | --- |
| 原样保存 request/response | 得到与记录完全相同的 ValueError |
| 仅在内存把两个版本 header 改为 27.5.1/1.47 | 其余相同 bytes 可通过原 parser 的结构/stat 条件 |

第二行是**人工旧 header 对照**，不是修改保留证据，不是兼容性通过，
不用于接受真实响应。它只定位当前首个拒绝条件。
两项直接 assert，0 skip，0.011 秒；不是两个新增 unittest 方法或 daemon 测试。

## 官方源码：已确认相同与具体差异

只通过 HTTPS 读取官方 Docker/Moby 文本，未安装、拉取、构建或运行它们。
官方 tag 元数据解析为：

| 标称版本 | 官方 tag | 固定 commit |
| --- | --- | --- |
| 27.5.1 | `v27.5.1` | `4c9b3b011ae4c30145a7b344c870bdda01b454e2` |
| 29.2.1 | `docker-v29.2.1` | `6bc6209b88a7a834c91f77d848e025c79e0227a1` |

29 版本的 `v29.2.1` URL 实际 404，正确 tag 是 docker-v29.2.1，
没有把猜测 URL 或不同分支当作该版本。tag API 的签名状态不是本次独立签名验证，
更不把官方 tag 与本机 daemon 二进制自动绑定。
Docker 官方 29 release notes 标示 29.2.1 发布于 2026-02-02；
该补丁版条目没有声明这里的 HEAD/Lstat 兼容契约，不能用 release note 的沉默背书。

下表以两个固定 commit 为准，路径均在 Moby 仓库：

| 项目 | 27.5.1 与 29.2.1 的实际对照 | 不可推出的结论 |
| --- | --- | --- |
| HEAD 路由 | 旧 `api/server/router/container/copy.go`，新 `daemon/server/router/container/copy.go`；两者 parse ArchiveFormValues、调用 ContainerStatPath，再 JSON+标准 base64 设置同一 stat header | 不能从相同 HTTP200/header 名称认证 mount view/daemon 来源 |
| Stat wrapper | 两版均 GetContainer、containerStatPath；不存在时转 containerFileNotFound | 29 另保留 containerd 的 InvalidArgument typed error；27 对其他错误统一 System；完整 HTTP status/body 映射本次未穷尽 |
| Linux 入口 | 两版 containerStatPath 均锁同一 container、openContainerFS、defer Close、调用 cfs.Stat | 本次未证明实际驱动/依赖/配置等于 upstream |
| 底层 Stat | 固定 `daemon/containerfs_linux.go` 的完整 Stat 函数体逐字节相同：741 B / SHA256 `3c31f3fed85c2d4d44fa944007adb2673d697cfc9ca6f471b0c27bcfe9f0272e` | 函数体相同不代表整个文件系统实现/构建相同 |
| 最后分量 symlink | 两版先 os.Lstat；如果末分量本身是 link，另解析其 target，但 Mode 仍来自 Lstat | 空 linkTarget 不是全部祖先 no-follow 证明；普通 Lstat 仍经过祖先解析 |
| 祖先/根视图 | 两版在私有 mount namespace 中切换到 container root；同一 RunInFS goroutine 执行 Stat，源码说明视图是 live、非不可变快照 | 不能把 41 次独立 HEAD 说成原子整树 no-symlink snapshot |
| 字段/mode | 两版 PathStat 都是相同五个 JSON 字段；Mode 为 os.FileMode，Size 为 int64 | 没有更多字段，不应臆造 inode/权限主体或内容身份 |
| Close/mount 错误 | 29 的 cleanup 改用 errors.Join，并增加若干 mount cleanup debug 记录；27 用 multierror | 本 HEAD 路径仍 defer Close 而未把其返回值纳入 Stat 成功返回；200 不证明所有 cleanup error 被报告 |
| 版本中间件 | 两版都输出 defaultAPIVersion 到 Api-Version；URL 未指定版本时使用 defaultAPIVersion，指定版本仍按 min/max 检查 | 该 header 不是 SDK 自动协商出的 requested API，也不证明后端实现只是所选旧 API |

因此，把请求改为 `/v1.47/...` 也不会单独解决当前门禁：
server 字段仍不同，官方中间件仍会返回其默认 API header。
是否允许 29 的具体 requested API/默认值组合需独立 profile 定义与实测；
不应把显示 1.53 改写成 1.47，或声称当前请求经历了 CLI 的自动版本协商。
本次没有成功取得 API version-history 文档，未据猜测补 min/max 数值。

路径形状方面，现有请求是固定绝对 ASCII 路径，没有末尾 `/`、`/.`、`..`。
检查每一个祖先作为独立叶节点，理论上能在那个观察点发现其本身是 symlink，
但不能封闭多次请求之间的变更窗口。never-started/零 mount 降低特定变化来源，
并不排除 daemon/其他特权主体改写视图；这仍属于既有非恶意 daemon 假设与
可观察前后比较，不升级为抗特权 daemon 证明。

## 可审查的下一步设计

本节是方案，**本任务没有实施或获准执行下述新动作**。

1. 先拆清 profile 与 schema。保留当前 27.5.1 profile 原样；新候选 profile
   固定 Linux、29.2.1 的 upstream commit、确切 request API 策略、预期默认 API
   header 与五字段/Lstat 契约。通用解析器只负责 bounds/HTTP/base64/JSON；
   cohort 决策单独、显式、无自动降级。未知版本与混合配置继续 INCOMPLETE。
2. 请求版本有两个可审查选项：保留现有 unversioned request 并绑定确切默认
   API，或为新 profile 固定 `/v1.53`。推荐后者作为候选设计，减少未来默认
   API 漂移；这不是现在切换版本的授权。记录 requested API 与 advertised
   API 两个字段，不能把它们合成一个“协商成功”。旧 raw replay 必须按旧
   profile 重放，不能由新 helper 重新解释成成功。
3. daemon 来源仍缺证据。必须明确可信本地 socket/特权 daemon 的威胁边界，
   并另行批准取得准确 daemon build/依赖/配置来源的有限渠道。
   现有 Server header 和 image inspect 不认证 daemon build。
   当前 82 次 HEAD 预算没有 `/version` 或额外探测槽位；不能偷加一次调用。
4. 先做离线固定 raw fixture：原响应在旧 profile 仍拒绝；候选新 profile 的
   规范 header/stat 正例；重复/大小写冲突 header、非200/redirect、content/body/
   chunk、截断、超限、非法/非规范 base64、duplicate JSON、bool/负数/越界 mode、
   symlink/special/setuid 位、非空 linkTarget、错误 basename、before/after stat 或
   daemon 漂移全部拒绝；request 注入与非法 index 保持拒绝。
   fixture 的接受仅证明 parser/profile 代码，不认证 daemon 实现。
5. 语义最小黑盒应另行审查独立、全新、never-started 的**测试 fixture**，
   其固定 image/文件布局预先封存：普通目录/文件、末分量 link、
   祖先 link 后的 child、dangling link、loop、缺失、非目录祖先和特殊节点。
   验证 direct HEAD 的 Mode/LinkTarget/Name 与错误响应；即使 child 看起来普通，
   祖先自身 link 的观察也必须拒绝。只读 host 原始字节，不执行容器命令。
   该 fixture 的 image、制作方式、准确调用数与总限额还须批准；
   当前既有镜像没有这些已封存节点，不能猜它已可当语义 fixture。
6. 错误路径需补官方 API HTTP 映射与最小 transport fixture，特别是
   InvalidArgument/System/NotFound 的分层、HEAD 无 body 时的保留方式；
   不可只改 message 文案或假设所有非200都等同。底层 mount/unmount 与
   symlink helper/Go依赖版本的完整差异尚未闭合，应列明确未证条件。
7. profile/helper/fixtures 通过独审且 daemon 语义前提满足后，由 root 决定
   是否冻结新执行输入并授权**一个新 production attempt**。
   仍为 14 份、41 父路径、before/after 合计82 HEAD、同一120秒及既有 byte/entry/
   控制命令预算，不扩展包集合，不重复旧 attempt，也不探测已删除 ID。
   这一步不能与上面的额外语义 fixture 共享或偷续原预算。

候选方案的最高验收仍只可能是固定 metadata 可取得并完成独立复验。
XML 不求值，不启动 .NET/MSBuild/UBT/UE；不从 metadata availability 直接授权
39th evaluation、SDK/seeds/NuGet 扫描、私有 DLL 构建或 CARLA/RPC/GPU。
若没有获准的语义 fixture 或 daemon 来源渠道，应如实保持 compatibility
INCOMPLETE，而不是缩减到一个 HTTP200 正例后放行。

## 命令、读取账本与官方来源

实际本地动作：`git status --short --branch`；`git merge --no-edit 6643368`；
固定15文件先 `stat --format='%n %s %F'`；Python 严格 base64/JSON/SHA 解析；
固定 helper 的 sed/rg 与纯 AST replay；最后默认 `git diff --check` /
`git diff --cached --check`。没有运行 inventory CLI、测试模块或 import 完整入口，
没有 Docker/version/inspect/cp/rm/socket 命令。上文命令名属于保存记录时均明确标注。

本次 attempt 只读 15 个确切文件，去重 60543 B，复读 parent 两次后
attempt 累计内容读取 62157 B；没有 list/glob/scandir 该目录或读取其他叶。
所有证据先 stat 确认普通文件与预期大小，Python 读取用 O_NOFOLLOW，
raw 控制流逐项核对 SHA/稳定 fd 元数据；没有写 attempt。
本地 repository 正文也先 stat，固定为以下六份，共343427 B。
对 sed/rg 按“每次整文件读”保守计费，加内容 hash 重读后，
本地取证累计上界 **1277209 B**，小于 2 MiB；Git 内部参考合并与本报告写入
不当作额外 evidence tree 扫描。API/官方 HTTPS 文本未落盘进入本地 evidence。

| 仓库参考 | Bytes | SHA256 |
| --- | ---: | --- |
| inventory helper | 40264 | `691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d` |
| private helper | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |
| runner | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| metadata tests（只读未执行） | 65777 | `b5bad3f0c2e0950d66392dc1f431bcc74d02c772ce7407ab583bb3e33723a8e1` |
| preflight | 4666 | `f6c23fcdd3cd8c94a840fc504b9bd2248316bfb0014765afd76096819225393b` |
| final leaf rereview | 11007 | `641c3b9e9691d5e4d21c2dbff497c319114b260394a74e4dd9941bdf3bd3e86c` |

另仅 stat 了 task 的69241 B，未读正文、SDK、seeds 或 package 内容。
task/asset 等身份若在 result 中出现，只是读取该 JSON 的已有字段，
不表示本次验证了那些目标文件。故意 dirty Pipeline 未读也未替换。

官方检索起初通过 web 工具未得到可引用正文，随后使用标准库 urllib 的
固定 HTTPS GET（单页64/256 KiB上限、12/15/20秒超时）读取官方文本，
只在内存处理；没有抓取 source tree 或安装依赖。
部分猜测路径返回404：错误的 v29 tag、旧 router 路径、
`daemon/daemon/archive*`、`path_stat.go` 和 API history 文档。
这些不记作成功来源。正确 tag 通过 GitHub 官方 tag API 解到上文 commit，
后续关键文件使用完整 commit URL，未以 latest 分支代码冒充版本源。

复核入口（以下均只用于文本来源）：

```text
https://api.github.com/repos/moby/moby/git/ref/tags/v27.5.1
https://api.github.com/repos/moby/moby/git/tags/614164846ca658ac675650f278394decebea2076
https://api.github.com/repos/moby/moby/git/ref/tags/docker-v29.2.1
https://api.github.com/repos/moby/moby/git/tags/44c018957ecd6eef2f4ce831cf8c776e6e559601
https://raw.githubusercontent.com/docker/docs/main/content/manuals/engine/release-notes/29.md
```

固定源码 URL 由如下根加相应路径组成：

```text
https://raw.githubusercontent.com/moby/moby/4c9b3b011ae4c30145a7b344c870bdda01b454e2/
https://raw.githubusercontent.com/moby/moby/6bc6209b88a7a834c91f77d848e025c79e0227a1/
```

| 路径；旧/新若不同按顺序 | 旧 Bytes / SHA256 | 新 Bytes / SHA256 |
| --- | --- | --- |
| api/server/router/container/copy.go；daemon/server/router/container/copy.go | 2631 / `90cf80fdeb6497c9a60a29b2acf0d23da7a6d62cef1cf259a69b1deedae2eb6f` | 2757 / `eeeabbe4d81cb3acb6e7325c1527e77e7cab106befe039502dc4b39dc312df57` |
| daemon/archive.go | 2232 / `ecab0e0b99655c0546e09be953b848cf6b3b17b66d561051382ec40f4651c0b1` | 2798 / `cd2ce6d20c1f4e80fb65667a3d214beee395da765aa098d924ec9726179274ad` |
| daemon/archive_unix.go | 5375 / `4255ef7afcba496b8d9d7dc13d35af43978f9ef202eb8aecab8f98c281955f0c` | 5212 / `3ef8f5dbad3e7bcbc1f6414d418dfaf95b176bada4e5b6f9c417ad474e6aede6` |
| daemon/containerfs_linux.go | 7969 / `da161fd474cf4476a30ee6a5812463ecdc74855d0ed5ad2c5b84f9e766061206` | 8743 / `04b8b8f518dd1af3c1f601d7898a4f7ddd7f3150abb2244f23518aca17ddb5d7` |
| api/types/container/container.go | 1194 / `f0356886b5762798bb842c17eb14c6b8c23581ee9ecac2dba6e2848e229f7db7` | 4967 / `1c9f57409df799ad3b6f6f330460d58b371bf353b9920646cb31a04ea2d48c02` |
| api/server/middleware/version.go；daemon/server/middleware/version.go | 3789 / `62aed66174121da2174aa07c7c5abcac851d8f90d9a6b403498e105fef29fba2` | 3731 / `f79c3238a731f753d45886e61c8b6c2fe5b976a956e088b7c751393287f07440` |

两份 httputils/form.go 也定点读取：旧3918 B /
`6f47d7e299fa41061afc946e921d9cd9ab45e549332848f116ac61587cf66771`，
新5053 B /
`b0b76f203600e55003004949be9a2eb9d367dbcdadf7342542695f480d106f74`。
官方 release notes 动态 main 文件观察为143592 B /
`1bc53ccf76ea09db0588c1594c1aea939ca72b732651655b0552f2cbbee32c77`，
只把其 29.2.1 小节用作发布日期/条目说明，固定行为论证以 Moby commit 为准。
Stat 函数体相同由两份 fixed-source bytes 直接比较得到，未编译或运行 Moby。

没有 production patch、Docker/socket、新 cohort、capture 重试或 daemon 实验；
14/41/82 和38次生产调用预算保持。没有 ORIGINAL、旧build003、E5、catalog、
used snapshot/receipt 写入，未运行 XML求值/.NET/UE/compiler/link/CARLA/RPC/GPU。
全局 completion、T7.5、同版 UE build/link/runtime 仍未完成，原 PAUSED/false 边界不变。
