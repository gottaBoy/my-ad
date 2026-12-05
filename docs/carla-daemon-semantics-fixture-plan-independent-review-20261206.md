# Daemon 语义 fixture 计划独立审查

审查日期：2026-12-05，America/New_York；文件名沿指定20261206。
任务 `task_6bcdbd8e42ae` / dispatch `ctx_9fe1911979e2`。

## 发现与分级

### P2：HOME 隔离方式违反当前执行约束

计划第221-224行要求把HOME和DOCKER_CONFIG都指向私有空目录。
本会话明确禁止重新定义HOME/home/CODEX_HOME；不能把这条文字直接转成B/P/F代码，
也不应改成清空HOME来绕过约束。此为计划实施阻塞，不是已发生的系统变更。

最小替换表述：

```text
保留继承的 HOME/home/CODEX_HOME，不重定义或重定向。
每个 Docker CLI 使用固定 --config <本阶段owned私有空目录>
和 --host=unix:///var/run/docker.sock；或只用固定 DOCKER_CONFIG，
但不要依赖HOME发现配置，且不要混用两个来源。
固定DOCKER_API_VERSION=1.53，清除context/TLS/host/custom-header等覆盖、
LD注入，固定PATH/LANG/LC_ALL/TZ；不打印敏感环境值。
```

Docker官方CLI文档支持独立`--config`，且其优先级高于DOCKER_CONFIG[O1]。
这些参数必须进入P2/P3及F的全部Docker槽位，不额外调用context/config探测命令。
私有目录的路径/权限/空内容由B实现及假transport测试验证。
本轮没有创建该目录，也未读用户配置。

### P2：统一 hard AS=1GiB 会成为未经验证的 CLI 限制

第330-335行把P/F host AS都列为1GiB，而P/F又要从collector启动Docker CLI。
若collector先把hard RLIMIT_AS降到1GiB，子CLI会跨fork/exec继承它，
之后不能凭普通child preexec恢复；Linux资源限制的继承规则见[O2]。
RLIMIT_AS限制虚拟地址空间，不能把它解释成RSS或小archive的内存成本。

本轮没有运行CLI，**没有认定这台机器的Go CLI已经因此启动失败**。
具体CLI/Go的地址空间预留与此上限的适配尚无证据；
纯A/Python测试AS1GiB通过不能证明live CLI适配。
前序真实采集约束也明确不能未经审查给Docker CLI额外套AS上限。
已审repo runner的`DockerCLI.call`在第1361行直接Popen固定CLI，
没有新AS preexec；当前计划不能借它的历史执行结果认证新增hard1GiB。

建议最小修订：

- A的纯离线CPU测试继续使用已验证的AS1GiB及更紧继承限制。
- P/F资源表显式区分collector、CLI、daemon；live入口不自行新增统一hard1GiB，
  保留入场soft/hard AS原值，不提高、不解除继承的更紧值。
- 若root要求纯reader/collector有独立hard1GiB，可另审由原launcher先分角色，
  仅对不启动CLI的reader子角色收紧；CLI executor仍继承原入场限制，
  不能从已收紧的collector生成它后再提限，更不能换外部进程逃逸更紧父限额。
- 入场限制本来过紧时，保留失败/INCOMPLETE，不默认“修复”上限。
  root另审前不得用新CLI运行验证或设置GOMEMLIMIT等未审运行时替代策略。

CPU10/20秒也应标注是哪个进程的上限；RLIMIT_CPU不是所有CLI与daemon的累计CPU配额。
affinity/core/file、原始流/输入/磁盘采样及绝对wall均应按实际作用域记录。
已运行的daemon独立于collector；never-started container的64MiB/pids配置
不会限制服务端load开销。计划第360-366行对此区分正确，须与修订资源表一致。

### P3：create Unknown 与“从未成功 create”的清理资格须写成显式状态

第377-385行正确保留未知create、禁止按name搜索，并说明client超时不是取消；
但第381行“从未成功create”易被实现为“未收到成功返回”，进而允许F13 image rm。
触发例是F7已发送、超时且stdout没有完整ID：daemon可能仍在处理create。
没有成功响应并不等于没有服务端对象或引用。

应在B实现前明确：
`CREATE_NOT_ATTEMPTED`、`CREATE_REJECTED_NO_EFFECT`、
`CREATE_OWNED_FULL_ID`、`CREATE_UNKNOWN`四类；UNKNOWN不能走“未创建”清理分支。
没有full-ID时跳过F10/F11，保留run/name/I及unknown；不按名字查找补ID。
image删除只在已有明确image归属且容器未尝试/明确无效果，
或owned full-ID已经确认普通删除后才允许。UNKNOWN保持image与清理未确认，
不得用ordinary image rm“试探”是否有延迟引用。
这是把第378/380行的保守意图落实成可测试条件，不是宣称现代码已误删。

B的假transport应覆盖load/create超时、迟到效果、unknown-ID、
ordinary rm未确认、F14到不了deadline等分支；只消费既有槽，不能补轮询或重发。

## A 的可构造性

精确审查对象为Git提交
`70e67b49cf6f7f76d07b35198330175c826a4cfd`，唯一新计划30958 B /
`e1ce7b045c5f9f3b4184c413d5e1aed406e5dd574d1a0f1e63f01b95cf6e92a6`。
起始reviewer HEAD `4fcf200286a4873d39fcb64c0cc1d18341786c56`，干净；
仅只读Git对象，未merge/cherry-pick作者/root历史。

纯内存JSON长度与整数算术支持第35-115行的格式设计：

| 项目 | 核对结果 |
| --- | --- |
| USTAR字段总宽 | 512 B，规定字段宽度可容纳所有给定值/ASCII路径 |
| layer | 10×512头+2×512数据+2×512结束=7168 B；补3072零到10240 B |
| config | 64hex占位D时规范JSON为541 B；实际hex取值不改变长度，需2数据块 |
| manifest | 64hex占位C时121 B；需1数据块 |
| 外层 | 3×512头+512+1024+10240+1024结束=14336 B；补6144零到20480 B |
| 逻辑节点 | 外3+内10=13，额外零padding不是新的逻辑header |

这是构造性算术，未生成tar/image、未计算真实A/C/D，也未验证一个实际reader。
未来A须独立验证每个原始头、unsigned checksum、精确数值编码、数据/末尾全零、
条目顺序/类型/大小、无额外段/链接/PAX/路径逃逸；不能只让generator自证hash。

依赖顺序无循环：完整10240B layer决定D；含D的无LF规范config决定C和I；
manifest引用C及layer.tar；完整20480B外层决定A。
manifest/config/layer文件命名和hash不能从CLI参数替换。
固定classic loader读取manifest/config/layer并核对层数和DiffID[O3]；
image store基于config bytes取得内容身份[O4]。
这支持该方案，但不证明本机image-store分支使用该loader，
也不证明data-only config的create已被本机接受。
其他store/格式/ID/architecture不符必须原样INCOMPLETE，不自动OCI/build/pull或改packet。

root已另行批准纯离线A，本报告未审其实现、未阻止该独立范围继续。
HOME/CLI/P/F问题不应被混入A的纯Python限额或转成A自动执行入口。

## 13 case 与固定语义

每轮13项为2个目录、3个普通文件观察、3个末分量link、1个FIFO、
1个missing、3个loop/ENOTDIR待分类错误；两轮共26。
其中ancestor-link/child的普通结果不证明ancestor-link是普通目录。
production目录成功只适用于其原whitelist/普通目录契约，
不能因fixture的link/FIFO返回200就扩大生产parser。

固定Stat实现先Lstat，末分量link才进入in-scope目标解析，
返回的Mode/Size仍来自Lstat[O5]。固定vendor helper允许不存在的目标并限制解析次数[O6]，
因此leaf/dangling的绝对target、link长度与loop失败预期有来源支持。
FIFO是只stat不读payload；目录size不能凭空固定0或4096。
T0、mode、basename、target与before/after稳定性仍须由真实结果验证。

loop/ENOTDIR的确切status/错误层次尚未闭合，不在此猜400/404/500。
保留其非200诊断只能得到UNREVIEWED/unclassified，不能升级为目录成功或
SEMANTICS_VERIFIED。redirect/未知协议/截断/超限/身份漂移也不能因是负例就认证；
应保留raw和失败分类。HEAD不能为缺少的错误body补写JSON。
view是live，26次独立观察不是原子snapshot或全树no-symlink证明。

## 调用、deadline、归属与来源

P5、F14（其中Docker12/systemctl2）和显式HEAD26的算术一致：
未来两阶段最多19个顶层命令，26个fixture HEAD；不是19次HTTP。
失败路径允许槽位标记未执行，不能为了填满表而发dummy命令。
`26×(512+16384)=439296 B`，小于512KiB；四来源文件上限和为194MiB，小于200MiB。
两阶段预算完全独立于生产14/41/82/38及120秒，不使用旧attempt剩余预算。

F正常工作90秒、清理30秒的上限分配有算术空间：
F10-F14最多5×5=25秒，加至少5秒报告/FD收尾。
必须在每个动作开始前夹紧到原absolute deadline/工作截止；
正常command上限相加本来可能超过90秒，不能因此保证收齐矩阵或续deadline。
client终止/reap、最后采样/发布也必须计入，不足就明确INCOMPLETE。

计划关于预存I不复用不删、未知load可迟到、普通full-ID rm、其他引用拒绝时不force/
prune、共享层交daemon处理均正确。F12一次NotFound不能证明未来不会出现image；
F11/F13客户端超时不证明服务端取消或完成。
已知/未知I、full-ID与run/name、原始exit/截断/cleanup状态应全部保留，
即使其余收尾成功也不能洗掉未关闭的服务端动作。

P的来源渠道仍是拟议。本轮没有执行systemctl/docker/dpkg-query、stat binary/proc、
读daemon.json/secret或任何系统来源。
`/proc/<MainPID>/exe`受ptrace读取权限控制[O7]，uid1000是否可readlink/open未验证。
若EACCES/无法关联、deleted/路径漂移，应明确P INCOMPLETE，不提权、不exec、不扫系统。

root可另审一个固定systemd安装/build关联渠道，例如在原P1/P5槽位内
改为读取docker.service的固定MainPID/ExecStart/FragmentPath属性，
结合两个精确package记录和固定binary/安装清单身份；不增加第六命令，
不枚举unit/drop-in配置或自动跟随路径。该替代仍须单独审查输出/隐私/边界，
且应声明它认证的是可信管理配置与发行关联，不是kernel executing-inode pin。
root可在现有非恶意本地daemon模型下决定是否接受这种有限关联；
不附加全SBOM、可复现daemon或抗特权篡改前提，也不把header/HTTP200当来源证明。

## 实际动作与读取账

只读repo来源及显式次数：计划正文4次30958 B（正文/hash/两个nl范围），
默认show-check另按整份30958 B保守计费；
preflight12998 B、既有执行报告15167 B、runner141477 B各一次。
显式repo正文共324432 B；再为Git内部stat/差异检查、自建算术脚本和本报告
保守预留256KiB，总上界586576 B，低于2MiB。
所有repo来源先用Git对象size核对；没有读取旧attempt、third_party/SDK/package或系统来源。

实际命令含git status、cat-file size、精确git show/hash/nl、固定repo范围rg，
默认`git show --format= --check 70e67b49`，以及：

```sh
timeout 20s env PYTHONDONTWRITEBYTECODE=1 \
  python3 -I -B -S /tmp/carla-daemon-plan-arithmetic.py
```

算术脚本exit0，2CPU/AS1GiB/CPU10s/core0/file16MiB，仅计算JSON占位长度与整数；
没有tar/image字节、A/C/D、宿主FIFO/link或任何daemon请求。
无unittest/native/live测试通过宣称，无进程transport/socket调用；
所有本地核对命令exit0，默认whitespace无豁免。
官方固定文本用web工具只读；没有下载package或落地/执行源码。
只新增本报告，保留作者计划及全部旧报告/软件。

## 官方复核入口

以下仅为文本来源；Moby根固定为：

```text
https://raw.githubusercontent.com/moby/moby/6bc6209b88a7a834c91f77d848e025c79e0227a1/
```

| 标记 | 固定路径或官方文档 |
| --- | --- |
| O1 | `https://docs.docker.com/reference/cli/docker/`，config/DOCKER_CONFIG优先级 |
| O2 | `https://man7.org/linux/man-pages/man2/getrlimit.2.html`，AS与fork/exec继承 |
| O3 | Moby根+`daemon/internal/image/tarexport/load.go` |
| O4 | Moby根+`daemon/internal/image/store.go`及`daemon/internal/image/fs.go` |
| O5 | Moby根+`daemon/containerfs_linux.go` |
| O6 | Moby根+`vendor/github.com/moby/sys/symlink/fs.go` |
| O7 | `https://man7.org/linux/man-pages/man5/proc_pid_exe.5.html`，proc exe读取权限 |

本计划修订前，P/F不具备执行批准；B应先落实上述约束及假transport分支独审。
T7.5/全局目标仍OPEN，GPU/CARLA仍PAUSED；
任何A离线可重建、hash一致、HTTP200或P/F报告均不自动授权production/capture。
