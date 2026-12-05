# 首次 metadata 失败与兼容方案独立审查

审查日期：2026-12-05，America/New_York；作者报告使用2026-12-06/Asia/Tokyo。
任务 `task_6b275162ea54` / dispatch `ctx_6f32e5255737`。

## 结论与证据边界

对精确作者提交 `f4206eb68da548b2af96c22452c667c96c3ff566` 未发现需要纠正的
具体取证错误。报告与固定原始 HEAD、root parser 拒绝点及官方固定源码相符。
可以据此进入窄离线兼容设计/实现审查，不能批准真实29.2.1 daemon兼容、
新的capture、metadata availability或production成功。
关键Stat正文相同是有用的局部正证据，不能替代整个调用链、依赖和本机来源绑定。

作者只新增报告：
`docs/carla-metadata-first-failure-compatibility-20261206.md`，
20252 B / `52b05ad4f5ed5bca1ace009375b5198c4038c12c1d7a073cc8b534097894d789`。
本轮只读其Git对象和root `1e50a8f` 的指定helper/tests；
没有合入作者merge历史。root四份来源的完整bytes/SHA与报告的6643368参考相同。
reviewer起始HEAD为 `9d1f3e9531e5a357488c88c2d0417c031f1547a6`，工作区干净。

本轮只读获准attempt中的三个叶，均逐组件O_NOFOLLOW、先stat普通文件/大小，
打开后核对fd与路径元数据，读取后再核对dev/inode/size/mtime/ctime及完整SHA：

| 叶 | Bytes | SHA256 |
| --- | ---: | --- |
| inventory-result.json | 24702 | `e66e5880229a3693d26a3d52653c18ccf81ec95125845f7fbba2855d868e076a` |
| package-parent-before.json | 807 | `730d86a78042abec7940a002b8b71d19b8386d451cc0b070a469cf089727d698` |
| package-metadata-before.json | 6421 | `dcdc4ca4339b835c65c1ab50623711abb2a2afcc13af15d5ec56a9123e38cf60` |

固定根为
`/home/my/workspace/autodrive/my-ad/artifacts/carla-private-ubt-metadata/carla-private-ubt-metadata-20261205T165927Z-7cc0320efe824ea0aa9fc5a898d25e7b/`。
三个叶的inode分别4231044、4231093、4231092，device均66306；
三轮元数据/内容一致。没有list/glob/scandir或读取其他attempt叶。

inventory实际状态为`METADATA_INVENTORY_INCOMPLETE`、build_authorized=false、
cleaned=true、container_started=false；copies为空，parent-before只有/root一条，
该行与独立807 B文件完全一致。保存inspection是同一完整container ID，
created/Pid0/Running=false/StartedAt零值/RestartCount0/零mount。
这些支持既定操作集合中的“未启动”，不是无限时间监控证明。

六个control的返回0、capture_complete与stdout/stderr身份是inventory里的保存记录；
本轮没有获准读取对应原始control叶，因此**不追加独立全文复验的宣称**。
同样，报告引用的CLI原始exit1没有在本轮另读CLI日志认证。
但现有六个control记录、HTTP200与整体INCOMPLETE并不矛盾：
失败发生于首个HEAD cohort gate，尚未进入包复制，完整成功链要求的后续记录也未完成。
actual control流计数28613 B，HEAD146+332=478 B，合计29091 B，与保存budget一致。
14/41/82是固定集合/上限，不能改写成14份已取得或82次已执行。

## 拒绝点与重放

root `ue_private_link_ubt.py:116-173` 中请求严格匹配full ID、固定index和固定path。
保存请求没有版本前缀；响应明确声明Server29.2.1与Api-Version1.53，
但这只是尚未接受的daemon声明。
parser先验证bounded完整header/direct200/重复与非法header/body等条件，
第147-149行再要求27.5.1和1.44..1.47；本次在这里拒绝，
尚未执行其后的stat base64/JSON/GoMode认证。
`run_isolated_baseline.py:1469-1522` 的finally保留实际收到的完整响应，
没有在错误后跳过/root继续取剩余路径。

本轮用AST只选择四个PACKAGE/PARENT常量和六个纯函数，
在隔离Python中执行，无完整helper/inventory/runner/test import、无capture调用。
严格解码原raw后直接assert：

1. 原request/response产生保存的同一ValueError：
   `PRIVATE_UBT_INCOMPLETE: unknown daemon parent-Lstat semantics/server API cohort`。
2. 仅内存替换两个header为27.5.1/1.47后，通过旧parser结构/stat检查；
   mode为`(1<<31)|0700`，size4096，linkTarget空。

第二项是**人工旧header对照**，不是原raw成功、新daemon接受或新的规范请求。
没有修改证据或实现新profile。原request/response SHA分别为
`d72155bb1da2273d69fd235a93f5bae049ab1d69cc64b1ff7b1ff3c76f81922f`、
`727479a1c44b3568a786ac7b3ecb1079377e87230a116da2fb337267971c462d`。

## 官方固定文本核对

只读官方Moby固定commit：
旧`4c9b3b011ae4c30145a7b344c870bdda01b454e2`，
新`6bc6209b88a7a834c91f77d848e025c79e0227a1`。
逐项复核的file bytes/SHA与作者表一致，技术依据不是release note沉默、
动态latest分支、版本字符串或对本机二进制的猜测。

- 两份`daemon/containerfs_linux.go`的完整Stat函数连末尾LF均741 B /
  `3c31f3fed85c2d4d44fa944007adb2673d697cfc9ca6f471b0c27bcfe9f0272e`，
  本轮实际byte comparison相同。首轮脚本未计末尾LF测到740 B，
  第二轮按报告边界计入LF后核对一致，不是源码漂移。
- 两版HEAD router都解析archive参数、调用ContainerStatPath、设置stat header；
  Linux wrapper都持container锁、openContainerFS、defer Close、调用Stat。
  `defer Close`的返回值未进入该成功返回，200不证明所有关闭错误都已报告。
- 新ContainerStatPath多保留InvalidArgument typed error，其他非NotExist错误仍
  包装System；这是真实上层差异，不宜把全部错误语义压成相同。
- 两版VersionMiddleware都把defaultAPIVersion写入响应头；
  URL无version时用default，显式version仍检查min/default边界。
  因而advertised API与requested API必须分开，改URL不意味着后端整体降级。
- Stat先Lstat，末分量link的Mode仍来自Lstat；祖先仍会解析。
  filesystem view是live；逐祖先before/after观察不是原子整树snapshot。
  空linkTarget或单个目录mode不能认证全部祖先或内容身份。

官方API页面两次HTTPS读取均因connection reset未取得正文，不能算成功来源。
随后读取**同一新固定commit的官方API规范**`api/swagger.yaml`成功：
465428 B / `b5c86ad3803a4e0843659ddedb2fc35f62c398342c2dcc5ebbc153ab40ec3318`。
其`/containers/{id}/archive: head`明确定义base64 JSON stat header、200，
以及400 Bad parameter、404 container/path missing、500 server error。
这补充了报告未取得API文档的窄缺口，但不证明每种底层错误的HTTP映射已穷尽，
也不把GET archive或PUT行为混用为HEAD保证。
HEAD错误body/transport保留、path helper/Go依赖与实际mount配置仍需后续核对。

固定源码相同只支持“值得实现并验证一个候选profile”，不支持“29不安全”，
也不支持“本机29已经安全兼容”。官方tag/commit不自动绑定本机daemon来源；
本轮没有查本机二进制、安装记录、依赖或调用/version。

## 最小离线实现范围

建议下一实现保持小范围，并单独提交审查：

1. 保留schema1/27.5.1的原request builder、parser、完整raw重放与拒绝行为。
   将HTTP/base64/JSON/GoMode的有界纯解析与语义profile选择分开；
   不根据响应header自动选择、升级、降级、重试或“协商”profile。
2. 候选29 profile使用独立明确ID，固定OS、官方commit、请求API策略和预期
   advertised API。可选择固定`/v1.53`作为待验证请求契约，但当前不执行；
   它与旧unversioned builder应是两个精确builder，不能接受任意版本参数。
   parser单独记录requested API和advertised API，未知/混合组合拒绝。
3. 给改变的parent evidence对象定义显式新schema，包含semantic profile、
   request策略及完整raw绑定；legacy schema1永远走legacy解释。
   inventory/关联manifest如改变字段也应显式版本化，不能仅靠新helper猜旧对象。
   原attempt保持INCOMPLETE。旧unversioned raw不应被新的versioned profile接受；
   新规范request fixture也不能冒充旧raw已经成功。
4. 新profile初始仅`PARSED_ONLY/SEMANTICS_UNVERIFIED`，不赋予capture或
   build_authorized。离线成功只说明固定raw可解析，不认证daemon实现/来源。
   不需先扩大包/SDK闭包或实现整套capture才能审查此纯parser。
5. 保持14 metadata、41 ancestors、before/after82 HEAD、既有38调用总边界，
   capture现有7 control-record契约和同一120秒deadline不增加或续期。
   仍为单HEAD raw16KiB、decoded stat8KiB、单metadata64KiB/合计1MiB，
   shared raw160MiB/metadata16MiB及原entry/PAX/transport上限。
   请求前缀增长须按实际bytes计费，不意味着多一个HEAD或隐藏/version槽位。

离线测试最小集合：原raw在legacy仍拒绝；新明确profile的独立规范raw结构正例；
profile/schema/requested/advertised混配与before/after漂移；wrong ID/index/path、
注入、非200、redirect/body/chunk/截断/超限、大小写重复header；
非规范base64、duplicate/extra JSON、bool/float整数替代、负数/越界mode/size、
symlink/special/setuid等非允许GoMode、非空linkTarget、basename不符；
最后验证raw与parsed row逐字绑定及所有计数/错误证据不被重置。
错误状态可用于分类诊断，不能将某个非200转换成目录成功。

## 仍需另行批准与审查

live语义fixture应使用预先固定的image/布局、never-started、零mount且只读：
普通目录/文件、末分量link、祖先link后的child、dangling/loop/missing、
非目录祖先和特殊节点，观察真实Mode/LinkTarget/Name及错误响应。
制作方式、image provenance、确切请求数/总资源/cleanup方案须先批准；
不执行容器命令，不复用已删ID，也不消耗或续接旧attempt剩余预算。
候选profile的真实request/API接受与错误路径必须在该独立计划内验证。

daemon来源的最小缺口是把本机可信服务关联到有限、可核对的发行/build/revision、
相关patch/配置与依赖来源；Server头、image inspect和官方源码不能单独做到。
渠道应由root另批，例如已有可信安装记录或固定文件，而非偷加生产/version调用。
不要求在本任务内构建可复现daemon或证明抵抗特权daemon篡改：
既有边界仍是非恶意可信本地daemon，独立view观察及前后比较不变成抗特权证明。
同样不将live视图的非原子性泛化为“所有新版本不安全”。

只有离线实现独审、必要语义/来源证据及具体新执行计划具备后，root才决定是否
授权一个全新production attempt。此报告不授予该动作。
T7.5/全局目标保持OPEN，GPU/CARLA保持PAUSED；没有XML求值、.NET/私有DLL、
UE/CARLA/RPC/GPU运行或下一evaluation授权。

## 命令、范围和读取账

实际本地主要命令：

```sh
git status --short
git cat-file -s <exact-revision:path>
git show f4206eb6:docs/carla-metadata-first-failure-compatibility-20261206.md
git show --format= --check f4206eb6
python3 -I -B -S /tmp/carla-metadata-compat-review.py
python3 -I -B -S /tmp/carla-metadata-official-stat-review.py
python3 -I -B -S /tmp/carla-metadata-official-context-review.py
```

本地reader运行三轮，均exit0，每轮359684 B：三个叶31930 B，加四个精确Git
blob327754 B；其中后两轮各执行两项直接纯parser assert，没有unittest方法/
daemon/native测试或skip宣称。首轮打印过长被工具截断，后两轮只输出选定字段，
读取/校验未中断。四blob依次为private80236、inventory40264、runner141477、
metadata tests65777 B，其SHA与作者表完全一致。
报告正文读取及hash复读各20252 B，因此显式来源payload合计1119556 B；
再为Git差异检查、自建review脚本及本报告文本读取消耗保守预留256KiB，
本轮本地正文读取上界1381700 B，小于2MiB。

官方HTTPS仅固定文本、在内存处理，不落地源码/package或执行它们。
本机没有inventory/capture完整入口/import、Docker/version/socket/新HEAD、
删除ID探测、语义容器fixture、XML求值、native/compiler/link/UE/CARLA/RPC/GPU/
.NET、安装或系统配置操作；没有读取第三方/SDK/seeds/NuGet正文。
没有软件/旧报告/root/attempt写入，只新增本独审文档。

官方复核地址模板（仅文本）：

```text
https://raw.githubusercontent.com/moby/moby/4c9b3b011ae4c30145a7b344c870bdda01b454e2/
https://raw.githubusercontent.com/moby/moby/6bc6209b88a7a834c91f77d848e025c79e0227a1/
```

本轮核对`daemon/containerfs_linux.go`、`daemon/archive.go`、
`daemon/archive_unix.go`，以及旧`api/server`/新`daemon/server`下
`router/container/copy.go`和`middleware/version.go`；
官方HEAD API规范为新根加`api/swagger.yaml`。
