# Docker daemon 语义 fixture 与来源取证计划

实际日期：2026-12-06，Asia/Tokyo；文件名按任务指定保留20261205。
初版任务 `task_90d3feff7f97` / dispatch `ctx_3401819d7650`；
初版工作区干净，HEAD `9599b7b07fd013061e25debdc0263bb22955d89e`，
初版计划原字节保留在Git提交 `70e67b49cf6f7f76d07b35198330175c826a4cfd`。
本次修订任务 `task_6427d3c853aa` / dispatch `ctx_a9c351cda91f`，
仍在本机 `/home/my/orca/workspaces/my-ad/carla-ue-worker-wiring`；
从干净的离线A提交 `bb450e32c88a3c11f31bef6982dbb6bbd651d7f5` 开始，
仅cherry-pick独审报告为 `9c7540f`，再只修订本计划，不合 root、不改A或旧报告。

**本文件不是P/F执行许可。** 本次修订没有生成archive或重跑A测试，没有运行
来源命令、装载image、创建container或连接Docker。
纯离线A已在独立授权任务交付，见[冻结实现记录](carla-daemon-semantics-offline-implementation-20261205.md)；
其三文件与21方法记录保持不变，待独审，不能据此运行P/F。
下面的B实现、P/F命令、路径读取和预算仍是拟议的新任务，
必须先实现、独审、封存，再由 root 分别决定来源只读阶段和单次 live fixture。
生产14/41/82、38次evaluation和原120秒预算完全独立，绝不因此重跑 capture。

## 要回答的问题

目标只限已观察的 Linux Docker29.2.1、advertised API1.53、固定requested/v1.53：

1. 官方该版本的路径语义是否在本机可信 daemon 上得到相同的有限观察。
2. 末分量与祖先 symlink 是否被正确区分；特殊节点、missing、loop和非目录祖先
   是否不会被当成普通目录通过。
3. 真实响应/错误能否完整保留并离线重放，且前后观察与身份没有漂移。
4. 实际服务能否关联到明确的可信本地发行/build及文件身份。

威胁模型仍是非恶意、受本机管理员信任的 daemon/安装记录。
不要求可复现构建 dockerd，也不声称抵抗有特权主体伪造服务、package DB或响应。
成功最多支持这个精确 cohort 的有限语义评审，不认证所有路径、存储驱动或未来版本。

## A：封闭的 data-only Docker archive

推荐一层、无tag的 Docker save 格式 archive。理由是可直接以本地 `image load`
导入，不需Dockerfile、build、pull、base image或容器程序。
不借用旧大镜像中的未封存节点，不复制 `/bin`、shell、libc或SDK。
普通文件没有执行位；目录的x位只用于遍历。

所有tar头使用USTAR，ASCII name/linkname；uid=gid=0，uname/gname为空，
mtime统一为 `T0=1735689600`，即2025-01-01T00:00:00Z。
除表中值外，size/devmajor/devminor等无关字段为0；checksum按USTAR规则，
不含PAX、GNU longname、xattr、hardlink、whiteout、设备节点或稀疏文件。
每个tar头512B，数据向上补零到512B，不取宿主uid、时间、umask或随机数据。
精确头编码：name100/linkname100为ASCII加NUL补齐；mode/uid/gid各8B、
devmajor/devminor各8B，用7位八进制加NUL；size/mtime各12B，用11位八进制
加NUL；typeflag为表中单字节；magic=`ustar\0`、version=`00`；
uname32/gname32/prefix155/尾部12B均为NUL。
checksum字段先放8个空格求unsigned byte总和，再写6位八进制、NUL、空格。
所有数值必须装得下这些字段，不支持base256或不同tar实现的自由格式。

layer顺序固定如下，路径相对于container root：

| 序号 | tar name | typeflag | mode | 数据/链接目标 |
| ---: | --- | --- | --- | --- |
| 1 | `fixture/` | directory `5` | 0755 | size0 |
| 2 | `fixture/dir/` | directory `5` | 0750 | size0 |
| 3 | `fixture/dir/child.txt` | regular `0` | 0640 | `abc`加LF，4B |
| 4 | `fixture/plain.txt` | regular `0` | 0600 | `plain`加LF，6B |
| 5 | `fixture/leaf-link` | symlink `2` | 0777 | `plain.txt`，9B目标字符串 |
| 6 | `fixture/ancestor-link` | symlink `2` | 0777 | `dir`，3B |
| 7 | `fixture/dangling-link` | symlink `2` | 0777 | `absent-target`，13B |
| 8 | `fixture/loop-a` | symlink `2` | 0777 | `loop-b`，6B |
| 9 | `fixture/loop-b` | symlink `2` | 0777 | `loop-a`，6B |
| 10 | `fixture/pipe` | FIFO `6` | 0600 | size0，无payload |

symlink的tar size为0，目标字节只放linkname字段；表中目标长度用于预测Lstat size。
layer共10头、两个512B数据块、两个结束零块，再补零到**10240B**。
生成器只在内存构造tar字节并写普通archive文件，不在宿主mkfifo、symlink或解包。

设 `D=SHA256(layer.tar完整10240B)`。
image config用UTF-8、`json.dumps(sort_keys=True,separators=(",",":""),
ensure_ascii=True)`编码，**不加末尾LF**；固定对象为：

```json
{
  "architecture": "arm64",
  "os": "linux",
  "created": "2025-01-01T00:00:00Z",
  "config": {
    "User": "1000:1000",
    "WorkingDir": "/",
    "Env": [],
    "Entrypoint": null,
    "Cmd": ["/__carla_fixture_must_never_execute__"],
    "Labels": {
      "com.carla.daemon-fixture.schema": "data-only-v1",
      "com.carla.daemon-fixture.upstream": "6bc6209b88a7a834c91f77d848e025c79e0227a1"
    }
  },
  "rootfs": {"type": "layers", "diff_ids": ["sha256:<D>"]},
  "history": [{
    "created": "2025-01-01T00:00:00Z",
    "created_by": "carla data-only daemon fixture v1"
  }]
}
```

`<D>`只能由上述layer字节替换，不是CLI输入。Cmd路径不存在，也不会执行；
设置非空Cmd是为了满足create需要声明command的通常契约。
是否在目标daemon上可以create该纯data image，仍由未来一次真实动作观察；
create若拒绝就INCOMPLETE，不能临时加入可执行文件或换用大镜像。

设 `C=SHA256(config完整字节)`，期望image ID `I=sha256:<C>`。
外层manifest是同一规范JSON编码的单元素数组：

```json
[{"Config":"<C>.json","Layers":["layer.tar"],"RepoTags":[]}]
```

外层顺序严格为 `manifest.json`、`<C>.json`、`layer.tar` 三个普通文件，
mode0600、uid/gid0、T0、USTAR；分别限制manifest≤1024B、config≤4096B，
layer必须10240B。外层结束零块后补零到**20480B**；不压缩，不含repositories
或其他兼容文件。总上限另设32768B，超过就是生成失败，不自动扩格式。
archive逻辑条目恰好外层3+内层10=13，禁止重复/extra/路径穿越和任何外层link。

`A=SHA256(外层完整20480B)`。
离线A的固定产物契约是 `fixture.tar`、`fixture-plan.json` 两个普通文件：
后者含A/C/D、全部原始头/节点清单、精确大小、13条HEAD计划和预算；
源code身份由外部实现报告/Git descriptor绑定，不自嵌源码hash形成循环，
也不赋予执行权限。
计划JSON≤64KiB，字段集合固定。两份独立临时目录生成的全部输出必须字节相同，
独立读取器重算所有hash与tar checksum，逐条验证类型、mode、时间和payload。
离线A已经实际产生A/C/D并记录在冻结实现报告中，本次不重新生成或改写这些值；
它不等于已经装载的image或已获live授权的packet，仍须独审并由root冻结输入。
后续live只接收经此流程封存的sealed packet，
不接受任意archive/image/路径参数。

官方classic loader会读取manifest/config/layer，并将layer DiffID与config声明核对。
这支持选择该格式，不保证本机每种image-store分支都相同。
若本机拒绝该精确格式/ID/architecture，保留原始错误和INCOMPLETE；
不自动转OCI、不build、不pull。未来结果记录实际GraphDriver/store相关观察，
不能由旧attempt的overlay2字段直接认证新fixture。

## B：精确HEAD矩阵

固定request模板，每次单独connection，所有路径按表顺序，不接受参数化path：

```text
HEAD /v1.53/containers/<fresh-full-ID>/archive?path=<固定路径> HTTP/1.1\r\n
Host: docker\r\n
Connection: close\r\n
\r\n
```

完整ID只来自本次已认证create结果，不使用旧的dd006aee…容器。
每个request≤512B，response完整raw≤16KiB，decoded stat≤8KiB。
同一容器上执行两轮完全相同顺序，before13+after13，**恰好26 HEAD**：

| 每轮序号 | 固定path | 预期/待分类契约 |
| ---: | --- | --- |
| 1 | `/fixture` | 200，basename fixture，directory位+0755，空target |
| 2 | `/fixture/dir` | 200，basename dir，directory位+0750，空target |
| 3 | `/fixture/dir/child.txt` | 200，regular0640，size4，空target |
| 4 | `/fixture/plain.txt` | 200，regular0600，size6，空target |
| 5 | `/fixture/leaf-link` | 200，symlink位+0777，size9，target `/fixture/plain.txt` |
| 6 | `/fixture/ancestor-link` | 200，symlink位+0777，size3，target `/fixture/dir` |
| 7 | `/fixture/ancestor-link/child.txt` | 200，regular0640，size4，basename child.txt，空target；明确展示祖先会被跟随 |
| 8 | `/fixture/dangling-link` | 源码预期200、symlink位+0777、size13，target `/fixture/absent-target`；目标不存在不变成普通目录 |
| 9 | `/fixture/loop-a` | 必须非200；确切HTTP映射待分类，不预定400/404/500中的某个 |
| 10 | `/fixture/loop-b` | 同上，单独保留raw |
| 11 | `/fixture/missing` | 已知容器下不存在路径：预期404，无可用目录stat |
| 12 | `/fixture/plain.txt/child.txt` | 必须非200；ENOTDIR的确切HTTP映射待分类 |
| 13 | `/fixture/pipe` | 200，FIFO位+0600，size0，空target；只Lstat，不读FIFO |

GoMode：directory `1<<31`，symlink `1<<27`，FIFO `1<<25`；
regular没有type位。所有200 stat必须只有五个标准字段、精确basename、真实int、
有界size/mode，mtime换算为T0。允许时区表示不同但同一时间点；
不能强迫daemon一定输出Z。before/after仍比较原stat值，mtime文本漂移也需解释。
目录size属于底层文件系统观察，**不猜必须为0或4096**；
要求0..2^63-1且同一目录before/after稳定，保留原值。
如果目录/链接/FIFO的mtime没有保留T0，记具体不符合，不改预期后自动通过。

“loop/ENOTDIR待分类”不是万能正例：
允许按已封闭的26项计划保留这些预定诊断案例的非200原始响应，
继续收集后面的固定案例，但最终只能
`DAEMON_SEMANTICS_OBSERVED_UNREVIEWED`，并带unclassified标记。
它们若返回200则语义失败。普通正例失败、未知status格式、超限或身份漂移
立即停止剩余HEAD并进入清理；没有重试同一请求。
精确错误映射可在收齐raw后由独审结合固定源码离线分类，
不为“得到更好看的错误”再运行一轮live fixture。

这里需要一个**新的固定fixture诊断parser**：
现有候选metadata parser只允许41个包父目录并拒绝非directory；
不得扩大它的whitelist来容纳这些测试path和FIFO/link。
fixture parser可复用有界JSON/base64检查思路，但分类字段必须明确
ordinary/link/special/error/unclassified；负例不得转成production目录成功。
普通HEAD在HTTP协议层可能含Content-Length；尤其错误HEAD不得因没有body就
补写/猜测JSON错误正文。保留真实header和实际收到的body字节，
按固定HEAD规则核对；任何超限/截断都不认证。生产parser原规则不因此放宽。

每条保存完整request/response base64、bytes/SHA、序号、phase、path、requested API、
advertised API/Server/OS、HTTP状态、stat或诊断分类、是否完整/超时。
从raw独立reparse，逐字绑定parsed字段及计数。所有响应须匹配已固定daemon cohort；
before/after相同case的stat/daemon需相同，错误案例至少原状态与稳定分类一致，
错误message含可变内容时仅保留raw，不擅自删除内容后宣称字节相等。
无inode/uid/gid的HEAD stat不升级成这些身份或原子快照证明。

## C：有限的daemon来源阶段P

先单独授权并执行一个只读P阶段，结果独审后才允许F阶段装载。
这样不会为了“顺便验证”在尚未知道来源时先写Docker存储。
P不创建image/container，没有HEAD fixture，没有生产capture。

候选主要来源渠道固定为本机Docker CE的受信任安装状态。
以下是**拟议路径/命令**，本任务没有检查它们存在，更没有读取系统来源：

| 序号 | 唯一拟议渠道 | 输出/读取上限 |
| ---: | --- | --- |
| P1 | `/usr/bin/systemctl show docker.service --property=MainPID --value` | stdout64KiB、stderr64KiB；只接受单个正整数PID |
| P2 | `/usr/bin/docker --config <owned-empty-config-dir> --host=unix:///var/run/docker.sock version --format '{{json .}}'` | stdout256KiB、stderr64KiB |
| P3 | `/usr/bin/docker --config <owned-empty-config-dir> --host=unix:///var/run/docker.sock info --format '{"DockerRootDir":{{json .DockerRootDir}},"Driver":{{json .Driver}},"DriverStatus":{{json .DriverStatus}}}'` | stdout64KiB、stderr64KiB；只保留这三个投影字段，不打印完整info |
| P4 | `/usr/bin/dpkg-query --show --showformat='${Package}\t${Version}\t${Architecture}\t${Status}\n' docker-ce docker-ce-cli` | stdout64KiB、stderr64KiB；只请求这两个package，无pattern |
| P5 | 与P1相同 | PID必须与P1一致 |
| 文件1/2 | `/usr/bin/dockerd`、`/usr/bin/docker` | 普通文件，分别≤128MiB/64MiB；一遍计算SHA256及与安装清单比较用的MD5 |
| 文件3/4 | `/var/lib/dpkg/info/docker-ce.md5sums`、`/var/lib/dpkg/info/docker-ce-cli.md5sums` | 每份≤1MiB，仅核对各自精确binary条目；不追随其他列出的path |
| 关联 | `/proc/<P1-PID>/exe` 的readlink与fd身份 | 只允许解析到已固定 `/usr/bin/dockerd`；目标已删除/改路径则INCOMPLETE |

P4是两个明确package的只读查询，不执行install/update、包枚举、`dpkg -l`、
collector自行读取`/var/lib/dpkg/status`全文或包数据库扫描代码。
受信任dpkg-query可能在内部读取数据库；限制是固定两个查询目标与有界输出，
不是声称内核层限制了该标准工具的全部内部read集合。
binary路径/清单之外不跟随来源。
reader逐组件no-follow；唯有已明确的 `/proc/<PID>/exe` 链接用于服务关联，
不是通用symlink绕过；它必须解析到固定binary，不能据link结果扩大文件读取。
固定binary、清单、PID关联在开始/结束检查完整文件/路径身份，漂移失败。
不读 daemon.json、环境secret、用户Docker config、TLS证书或daemon root树。
`/proc/<MainPID>/exe`的readlink/open权限仍未经验证；
EACCES、EPERM、未知或无法绑定固定binary时P为INCOMPLETE。
不提权、不Docker exec、不扩大proc读取或自动切换来源。
固定systemd属性若被提出作为替代，也只是另审proposal，不在本计划自动启用，
不增加P槽，不现在执行任何渠道来验证其可用性。

### 所有Docker槽的唯一配置与环境规则

保留入场继承的 `HOME`、`home`、`CODEX_HOME` 的原值及存在/不存在状态；
不重新定义、重定向或清空，不用这些变量做隔离。
唯一配置来源选择固定CLI参数
`--config <owned-empty-config-dir>`，同时固定
`--host=unix:///var/run/docker.sock`。
该规则覆盖P2/P3及F2-F13全部Docker槽，包括inspect/load/create/rm，
不因失败清理而省略；F1/F14是systemctl，不使用Docker参数。

`<owned-empty-config-dir>`仅指各阶段新owned输出leaf内部的 `cli-config/`，
目录0700、空内容、不得symlink或foreign复用；B实现/假transport负责验证。
不混用DOCKER_CONFIG：只在本次client环境移除继承的 `DOCKER_CONFIG`、
`DOCKER_CONTEXT`、`DOCKER_HOST`、`DOCKER_TLS`、`DOCKER_TLS_VERIFY`、
`DOCKER_CERT_PATH`、`DOCKER_CUSTOM_HEADERS`、`DOCKER_DEFAULT_PLATFORM`，
清除所有 `LD_*` 注入覆盖，固定PATH/LANG/LC_ALL/TZ和
`DOCKER_API_VERSION=1.53`。环境构造只用于本次client，
不修改调用者环境、不打印敏感环境值、不读取用户Docker配置。
不另发context/config探测命令，P/F槽数不变；没有自动API升级/降级或重试。
CLI/version失败或入场环境不适配就保留原exit及INCOMPLETE，不改参数继续尝试。
CLI可能内部发起协议请求；5是顶层命令数，不虚称每个CLI只有一个HTTP请求。
这些是独立来源调用，绝不占用或隐瞒在生产82 HEAD之中。
P3主候选必须得到RootDir `/var/lib/docker`、Driver `overlay2`，并封存DriverStatus。
容器snapshotter/其他root值不纳入这个classic loader方案，不自动解析另一个路径。
可信CLI会在内部取得Info响应；collector只保留指定投影，不读取/记录proxy、
registry或其他config字段，不能宣称限制了CLI内部解码的所有字段。

最小足够的**受信任本地发行关联**：

- root明确接受这台机器的package安装记录为可信本地渠道。
- P2 Server为Linux/arm64、Version29.2.1、API1.53；Engine GitCommit关联固定
  upstream `6bc6209…`。若只给短commit，需要与可信发行记录中的确切revision
  一并冻结，不能只按字符串前缀认证未知二进制。
- 两个package均installed、架构arm64；记录完整发行version，不猜epoch/发行后缀。
  dockerd实际运行路径与固定路径一致，binary的MD5与精确安装MD5条目相等，
  独立计算并封存完整SHA256供后续身份复验，PID在P阶段稳定；
  不把安装MD5当作SHA256比较。
- 官方release/source关联、实际发行版本和二进制SHA形成由独审接受的明确tuple，
  不要求重新构建daemon。MD5在这里仅用于与本地安装清单核对，
  不是官方真实性/抗碰撞证明；后续封存和F复验使用SHA256。

`docker version`或Server header单独不够；package名/版本单独也不够。
package缺失、手工/其他发行安装、source mapping不明、PID/路径/内容漂移时，
P仍可保留有限原始事实，但判INCOMPLETE，**不得自动选择另一package/路径或load**。
root可依据此具体缺口另定一份同样有限的可信发行记录替代方案；
不为本fixture附加整套可复现daemon构建、全系统SBOM或抗特权攻击先决条件。

P输出固定 `daemon-provenance.json`（≤64KiB）与有界原始五命令流及两个清单，
包含实际完整版本/commit/OS/architecture、binary SHA/metadata、安装条目、
PID关联、开始/结束状态、所有原退出和unknown。不保存整份binary副本。
独审后由root冻结该tuple及来源receipt身份。
P本身不能授予production/capture，不能因P成功自动进入F。

## D：单次live fixture阶段F与归属

前提是A离线packet和P来源receipt已独审，root再明确授权一个F。
F用新的UTC/UUID私有leaf，不能复用旧metadata attempt或旧ID。
建议固定输出根
`/home/my/workspace/autodrive/my-ad/artifacts/carla-daemon-semantics/`，
子目录分别 `offline-<A>`、`provenance-<UTC>-<uuid>`、`fixture-<UTC>-<uuid>`；
目录0700、普通文件0600，最多128个输出叶，未知/foreign叶不得覆盖。

image无tag；只有A/C/D确定的I可被引用。
F先严格确认I不存在；**已存在则不load、不复用也不删除它**。
image inspect的“缺失”必须是完整、明确的daemon NotFound结果：
不能把任意exit1/连接失败当作absent；若固定CLI错误形式无法可靠认证，
先停在INCOMPLETE，由离线测试/独审修订解析，而不是直接load。
操作期由协调者排他安排同一fixture，避免另一个本机任务同步导入相同I；
这不是声称实现跨任意Docker client的全局原子租约。

load只读sealed普通 `fixture.tar`，load前/后核对archive SHA与inode状态。
新image inspect必须匹配I、单层DiffID D、arm64/Linux、固定config/labels、
无RepoTags/RepoDigests、无Volumes/Healthcheck或可执行payload。
如果daemon为该格式给出不同ID/shape，停并保留，不改算法自动匹配。
只用本次新装载的I创建容器，不按tag或名字取代image身份。

create配置固定：`--pull=never --platform=linux/arm64`、runtime runc、
uid:gid1000:1000、workdir `/`、readonly、
network/ipc none、private cgroupns、cap-drop ALL、no-new-privileges、
restart no、no-healthcheck、log-driver none、pids16、memory/memory-swap64MiB、
cpus2、core0/fsize16MiB；无bind/tmpfs/device/port/volume、无TTY/stdin、
不覆盖image Cmd、不设置可执行entrypoint。
容器名 `carla-daemon-semantics-<UTC>-<32hex>`，label含完整本次run、A、I、owner1000。
动态名/ID只由本次owned记录产生，不能接收任意现存ID。

create后立即验证完整full-ID/image/config/labels/零mounts、created、
Running/Paused/Dead/Restarting均false、Pid0、RestartCount0、零StartedAt/FinishedAt、
ExitCode0、空Error与OOMKilled=false。两轮HEAD之间、HEAD结束后再次认证。
Config.User不能证明daemon的Lstat以该user执行；本计划不把HEAD结果当容器用户
读取权限证明。container Cmd只有声明，没有start/run/exec授权。

### create四态与清理资格

F7前必须已有本次明确owned的image：F4明确此前不存在、F5完整成功、
F6精确匹配I/D/config及本次load归属；已知I字符串或不确定load不足以建立owned。
create只允许以下四态，不把“未收到成功”当作无效果：

| 状态 | 精确定义与权限 |
| --- | --- |
| `CREATE_NOT_ATTEMPTED` | executor能证实F7从未发出；没有create请求在途 |
| `CREATE_REJECTED_NO_EFFECT` | 原F7在原deadline内完整终结，且属于未来B独审已证明没有服务端创建效果的封闭拒绝类别；普通非零exit、4xx/5xx或无ID本身不够 |
| `CREATE_OWNED_FULL_ID` | 原F7在原deadline内完整成功，认证full-ID并绑定本次owned请求/run/image；F8/F10仍须验证对象身份、never-started等条件，才分别允许HEAD或F11 |
| `CREATE_UNKNOWN` | F7已进入发出边界、可能已发出且效果无法认证，包括timeout、连接断、截断、没有完整ID、不匹配的返回，或无已审无效果证明的拒绝；保留已知run/name/I及任何候选ID，不据此删除 |

唯一允许的create转移：

1. 初始 `CREATE_NOT_ATTEMPTED`；发出F7前立即转 `CREATE_UNKNOWN`。
   发出后绝不回到NOT_ATTEMPTED。
2. 仅原F7在原deadline内完整正常终结且满足上表对应证据时，
   UNKNOWN可转REJECTED_NO_EFFECT或OWNED_FULL_ID；本次不预认任何具体错误为无效果。
3. timeout/连接断/无完整ID等形成的最终UNKNOWN不再通过补查、迟到推测、
   重发F7或按name找ID消除；REJECTED/OWNED也不再发第二次create。
   后续F8/F10认证失败仍是INCOMPLETE，不因持有full-ID而自动获得删除资格。

F12/F13共同的必要门槛为：

```text
image_owned AND (
    create_state in {CREATE_NOT_ATTEMPTED, CREATE_REJECTED_NO_EFFECT}
    OR (create_state == CREATE_OWNED_FULL_ID AND container_rm_confirmed)
)
```

`container_rm_confirmed`只来自F10先认证本次owned full-ID/never-started，
随后F11 ordinary full-ID rm的完整成功退出/响应。
UNKNOWN必须跳过F10/F11及F12/F13，保留image、run/name/I与清理未确认；
不按name搜索ID、不用image inspect/rm试探引用，不force、不补轮询。
OWNED但F11未确证时同样不能F12/F13。
已明确owned且尚未尝试create或已认证无效果，才可在原槽内F12复核后F13普通删除。
槽位跳过只记未执行，不发dummy命令，也不延长deadline。

F精确顶层命令顺序，全部Docker槽使用上节相同的固定config/host/环境及sealed路径：

| 槽位 | 命令/作用 |
| ---: | --- |
| F1 | systemctl MainPID：开始服务关联 |
| F2 | Docker version JSON：与封存P tuple比较 |
| F3 | Docker info相同三字段投影：与P绑定的root/driver一致 |
| F4 | image inspect I：只接受明确NotFound，建立此前不存在 |
| F5 | image load --input sealed-fixture.tar --quiet |
| F6 | 仅F5完整成功：image inspect I，核对I/D/config与本次load归属 |
| F7 | container create：固定I及上述配置/labels，仅此一次，按四态记原始结果 |
| F8 | 仅OWNED_FULL_ID：container inspect full-ID，认证后执行before13 HEAD |
| F9 | 仅OWNED_FULL_ID：container inspect full-ID，认证后执行after13 HEAD |
| F10 | 仅OWNED_FULL_ID：container inspect full-ID，结束状态与F11清理授权核对 |
| F11 | 仅F10认证后：container rm full-ID，ordinary，不带force/volume；完整成功才确证 |
| F12 | 仅共同门槛满足：image inspect I，再次核对唯一已owned的image身份 |
| F13 | 仅共同门槛且F12匹配：image rm I，ordinary，不force，不prune、不删tag/其他层 |
| F14 | systemctl MainPID：结束服务关联，必须与F1一致 |

F共14个命令，其中Docker12个、systemctl2个；另26个显式HEAD。
P已独立用5命令，所以本计划的两次未来执行合计最多**19顶层命令、26 fixture HEAD**。
F不重跑dpkg-query；重新读取同一四个固定来源文件，SHA与P封存值相同，
并在F期间保留fd/路径身份核对。P/F之间允许受信任同版服务正常重启，
但F内必须PID稳定、实际binary/source tuple一致；不把旧PID硬编码成永久身份。

只删除本次不存在→成功load且身份匹配的I和本次owned full container ID。
ordinary image rm若因其他引用拒绝，记录INCOMPLETE，不能force/prune。
共享layer按daemon引用处理，不直接删layer/blob。
只有普通rm的原退出和完整响应可支持cleaned；不以“应当已删”伪造成功。

## E：预算与失败清理

以下是拟议的独立上限，实施/独审可收紧其他预算，不能在live时扩大；
AS项是保留入场值的规则，不授权新加AS上限：

| 边界 | P来源阶段 | F单次fixture阶段 |
| --- | --- | --- |
| 总wall，含发布/失败收尾 | 60s | 120s |
| 进程RLIMIT_CPU / affinity / AS | 每进程≤10s / 最多2CPU / 保留入场AS soft/hard原值 | 每进程≤20s / 最多2CPU / 保留入场AS soft/hard原值 |
| core / 单输出文件 | 0 / 16MiB | 0 / 16MiB |
| 顶层command | 5 | 14，已含失败清理槽 |
| 来源文件read/hash | ≤200MiB，固定四文件 | ≤200MiB，同四文件复验 |
| retained证据reparse/read | ≤16MiB | ≤16MiB |
| 原始control stdout/stderr | 每流≤256KiB/64KiB | 同左 |
| fixture HEAD | 0 | 26；request每份512B、response16KiB，合计≤512KiB |
| 报告/证据输出合计 | ≤4MiB | ≤8MiB |
| 输出叶/逻辑记录 | ≤128 / 512 | ≤128 / 512 |
| archive/层/条目 | 无 | 外20480B且≤32768、内10240B、3+10条 |
| 磁盘reserve/growth | reserve256GiB、growth8MiB | reserve256GiB、growth64MiB |

两阶段实际执行wall分配合计180s、来源正文读取合计≤400MiB、
retained证据复验另≤32MiB，collector显式内容读取总计≤432MiB；
该byte证明不包含受信任CLI/dpkg工具的不可见内部I/O，不虚称系统全盘I/O上限。
输出≤12MiB、磁盘增长上界合计72MiB；中间独审等待不属于运行deadline。
它们是两项独立授权动作，不是失败后给同一次调用续开deadline。
P未通过时F执行次数为0；F只允许一次，不自动重试。

P/F live collector及其本次CLI executor/client子进程均保留各自入场
RLIMIT_AS soft/hard原值，不新设统一hard1GiB，也不提高或解除更紧继承限制。
AS是虚拟地址空间，不是RSS；小archive及离线A通过不能证明Go CLI适配。
若入场限制不适配，只保留实际失败/INCOMPLETE，不试图从已收紧的父进程恢复
child上限，不另找外部executor绕过父限制，不用GOMEMLIMIT替代。
本次没有验证CLI适配性，不能称其已失败或已通过。
若未来纯reader要单独1GiB，须另审设计；本计划不新增reader角色或命令。
只有A的纯CPU测试继续AS1GiB与更紧继承限制，且本次不重跑A。

表中RLIMIT_CPU适用于collector及每个本次client/control子进程，
按继承的更紧soft/hard收紧；它不是所有子进程累计CPU配额，更不是daemon配额。
affinity最多2CPU、core0、单文件16MiB也只约束collector和本次继承这些限制的
client进程，均保留更紧继承限制，不更改系统服务或其他用户进程。
绝对wall覆盖本阶段全部工作/收尾，
流/条目/磁盘预算独立计数，不能由每进程CPU通过推导总CPU或daemon成本。
入场限额只记录必要数值，不打印敏感环境；本次没有进行P/F入场探测。

每阶段开始建立不可续期absolute deadline，P总60s；
F正常工作必须在90s停止，最后30s预留F10-F14/报告收尾，仍包含于原120s。
单load≤30s，其余command≤10s，每个HEAD≤2s且不超过剩余工作时间；
其中清理F10-F14每项另收紧为≤5s，给最后报告/FD收尾保留至少5s；
timeout结束当前client并保留原退出/信号/部分raw，**不得对容器stop/kill**。
实际剩余不足时直接进入固定清理，不为收齐矩阵偷用预留或延长时间。
cleanup若无法在原总deadline内确认，报告已知I/ID及INCOMPLETE。

host限制不等于daemon资源限制：既有dockerd是独立服务，不继承本collector的
CPU/AS；never-started容器的memory/pids配置也不限制image-load的daemon开销。
用20KiB/单层/13条固定archive、固定请求数与disk监测约束本次输入规模，
不修改daemon配置或给既有服务加全局cgroup。
监测固定artifacts根与 `/var/lib/docker` 所在文件系统的free/growth；
若实际data-root不在已批准路径或不能监测，记缺口并停，不扫描系统寻找替代。
同设备去重采样，每≤1s一次、最大间隔5s；reserve不足、增长/采样异常即停止工作。

失败路径消耗原槽位，不追加命令：

1. P失败：保留5个槽中已发生的原始退出/输出及来源状态，不进入load。
2. F在load之前失败：没有image/container清理权。
3. load已尝试：即使exit非零也保留已知I与原流；仅F5完整成功且F6精确匹配
   才建立image_owned。load效果未知、身份不匹配、race/来源不明时，
   不进入F7，也不满足F12/F13门槛，保留可能残留与清理未确认。
   不扫描/prune失败load留下的未引用blob，不补查/轮询；
   client超时/连接丢失不证明daemon已停止处理load或image不会迟到出现。
4. create以四态记录：OWNED_FULL_ID才在F10认证后F11普通rm。
   F7已发出后的timeout/连接断/无完整ID一律UNKNOWN；
   UNKNOWN跳过F10/F11/F12/F13，保留image和run/name/I及INCOMPLETE供root另定动作。
   不按模糊stdout/名字搜索，不image rm试探，不force或重发。
5. F12/F13只使用上节共同门槛：image已明确owned且create为NOT_ATTEMPTED、
   REJECTED_NO_EFFECT，或为OWNED_FULL_ID且F11删除已经确证。
   container普通rm未确认、UNKNOWN、无效果尚未证明都不具备资格；
   F12本身也不能作为未知效果探针。F12身份漂移或F13退出未知仍是INCOMPLETE。
6. F14及保留来源FD核对尽可能在原时限内完成。daemon PID/来源漂移否决语义接受，
   不自动转向新daemon继续。任何无法完成的清理都明确列出已知ID/状态。
   create/rm的client超时同样不等于服务端动作取消或已完成；
   不为消除这种不确定性增加轮询、重发或force。

只有本attempt的client子进程可因超时受控终止；不发送daemon系统服务signal，
不start/run/exec/stop/kill/pull任何容器，不更改image外的系统/driver/GPU配置。
所有原始exit、未知、截断、failure marker与cleanup结果都保留，
不能只有一份内部写着“PASS”的JSON就验收。

## F：实施顺序与当前边界

纯离线A已独立授权并交付 `bb450e32c88a3c11f31bef6982dbb6bbd651d7f5`，
三个文件保持冻结，待其独审；本次不重跑生成或21方法测试：

- `scripts/carla/daemon_semantics_fixture.py`：
  固定内存USTAR/config/manifest/计划生成，独立reader、13-path诊断parser、
  原始观察重放；无Docker/process/socket/任意path/plugin/生产profile修改。
- `tests/test_carla_daemon_semantics_fixture.py`：
  两次生成字节相同；hash/checksum、10/3条目与FIFO/symlink均正确；
  拒绝PAX/GNU/extra/dup/绝对路径/穿越/host解包/设备/可执行文件/数据变化；
  26条raw/parsed、mode/目标/时间/顺序/phase/错误分类和授权字段负例。
- `docs/carla-daemon-semantics-offline-implementation-20261205.md`：
  冻结真实A/C/D、code身份、实际离线命令和限制；root另接Makefile。

该阶段只写普通临时输出，CPU测试继续wall20s/CPU10s、两CPU/AS1GiB/core0/
file16MiB；不得创建宿主FIFO/link，不发出daemon请求。
独审必须能从精确Git字节重建整个packet，不能依赖作者保存的hash结论。

随后另派**来源/transport实现B**，仍先假transport测试：

- 新 `scripts/carla/observe_daemon_fixture.py`：
  固定P/F操作集合、no-follow reader、owned状态机、原deadline/raw/预算/cleanup，
  默认PLAN_ONLY；任何真实执行入口都必须在独审后由root独立授权。
  P完成不自动F，F完成不自动production capture。
- 新 `tests/test_carla_daemon_fixture_transport.py`：
  注入固定control/HTTP结果，不实际Popen/socket；
  验证未知source/预存I/错误image/config/曾启动/foreign ID/超限/timeout/部分load/
  无ID create/清理拒绝/发布失败/PID漂移全部保持INCOMPLETE且不触发禁用命令。
  还须逐槽断言HOME/home/CODEX_HOME不变、唯一config参数及覆盖清除、
  collector/executor AS soft/hard原值不变且更紧继承限制不提高；
  四态转移/迟到效果/未认证无效果拒绝/普通rm未确认不得越过F12/F13门槛。
  这些是假transport验收要求，不是本次已经实现或执行的测试。
- 新专用实现报告，记录真实调用表与每个保留槽的失败顺序。

B的独审应先确认完整raw绑定、文件/发布身份、原始deadline、本修订的唯一config/
继承HOME与AS规则，以及create四态和F12/F13门槛，
再由root决定一次P来源只读动作；P结果独审、精确发行tuple冻结后，
root才决定一次F live fixture。**本次仅修订计划，不改A、不实施B、不运行P/F。**

若loop/ENOTDIR响应分类仍未知，先对这一次保留raw做固定源码/规范对照，
在离线测试里补精确分类并独审；不自动重试live，也不把未知错误变成目录成功。
若I装载格式、固定来源路径或package渠道不可用，root只需针对该具体差异
另定最小修订；不引入不相关SDK、全系统扫描或daemon可复现构建要求。

## G：独审发现逐项修订与本次静态核对

依据[原样独审报告](carla-daemon-semantics-fixture-plan-independent-review-20261206.md)
`73f90b2171295367022c057f501c053a86eaec8a`，只cherry-pick其唯一新增报告，
本地提交为 `9c7540f`；报告原字节SHA256为
`06708f87fd9d4735eba6b4b1d79b2671ae911c207440b07a03c07865453b5d13`。
修订前计划为30958B /
`e1ce7b045c5f9f3b4184c413d5e1aed406e5dd574d1a0f1e63f01b95cf6e92a6`，
保存在70e67b49；修订后自身bytes/SHA随提交外部提供，避免自嵌hash循环。

| 发现 | 正文中的闭环 | 仍需未来独审/实证 |
| --- | --- | --- |
| P2-HOME | C节唯一config规则、P2/P3完整参数、F全Docker槽共用规则；保留HOME/home/CODEX_HOME，只用CLI --config，移除DOCKER_CONFIG及覆盖，不读用户配置或额外探测 | B的环境/私有目录假transport测试；本次没有创建目录或执行Docker |
| P2-AS | E节资源表及作用域统一为P/F入场AS soft/hard原值，A仍AS1GiB；不提限/外部executor/GOMEMLIMIT/新增角色，CPU不是累计或daemon预算 | CLI在继承限制下的实际适配仍未知，不能先宣称失败/通过 |
| P3-create | D节四态/转移/共同门槛、F7-F13条件、E节所有失败分支统一；UNKNOWN保留image且跳过F10-F13，不按name查或rm试探 | B须证明无效果拒绝类别并测迟到效果、无ID/timeout、rm未确认和deadline，不自动实施 |

proc权限也明确保持未知；EACCES/EPERM/无法绑定均INCOMPLETE，不提权/exec，
systemd替代若提出仍须另审，无自动fallback或新增P槽。
这些是计划文本修复，不是声称B/P/F已经实现或语义已经认证。

冻结A三文件的SHA256（本次与bb450e3逐字相同）：

| 文件 | bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/daemon_semantics_fixture.py` | 22936 | `d8955961307ea2683db20b316be96ebe74fab4f7108fd561bd2697fe00e373bd` |
| `tests/test_carla_daemon_semantics_fixture.py` | 32751 | `f6af4586990b13b772e7a453cb8b3b8dce3e53a6e3ddc6f4deef94cbfa09114c` |
| `docs/carla-daemon-semantics-offline-implementation-20261205.md` | 17160 | `d3de5dfbce8ed962fd4b811f01b78561884e268f26e5ac0a0bd3d25b7276b6d4` |

A原21方法、首轮失败及最终0skip/0.293744秒/exit0记录没有改写；本次没有新测试
通过宣称。只做Git/文档静态检查与整数预算算术：

- `git diff --exit-code bb450e32c88a3c11f31bef6982dbb6bbd651d7f5 -- <A三文件>`；
- `git diff --exit-code 73f90b2171295367022c057f501c053a86eaec8a -- <独审报告>`；
- `git diff --check`、相对70e67b49的本计划diff、精确文件bytes/SHA；
- 本地Markdown链接只检查指向本repo已有文档，不联网；
- 固定表格检查P1-P5、F1-F14、HEAD1-13顺序及每轮13/两轮26；
  `5+14=19`命令，`26*(512+16384)=439296 < 524288`字节，
  `60+120=180s`、清理`5*5+5=30s`，原90/30与绝对120s边界不变；
  四来源上限`128+64+1+1=194MiB ≤200MiB`，两阶段`400+32=432MiB`，
  输出`4+8=12MiB`、增长`8+64=72MiB`，不包括CLI内部不可见I/O。

实际静态核对输出 `STATIC_OK links=2 P=5 F=14 HEAD_paths=13 HEAD_observations=26
create_states=4 raw_upper_bytes=439296` 与 `BUDGET_OK`，exit0。
检查脚本只用Path读取本计划、检查两个明确本地文档链接并做regex/整数算术，
以 `timeout --signal=KILL 20s python3 -B -S -c ...` 执行，
不import A或transport，不生成archive、源码fixture或新脚本文件。
上述A/独审报告的精确Git diff及默认whitespace检查也全部exit0；
这不是unittest/native/live测试通过记录。

所有静态结果及本文件最终身份随worker_done交付；只产生一个计划修订commit，
独审报告是之前单独的原文cherry-pick。原独审者仍须复核本修订；
本次没有archive生成、Popen/socket、Docker/systemctl/dpkg、proc/binary来源stat、
native/UE/GPU或新third_party读取，不接B，不运行P/F，不重试capture。
生产14/41/82/38/120s保持，ORIGINAL/build003/E5/catalog/冻结输入不动。

只有A/B/P/F及其真实结果独审满足后，root才可能另行冻结新的production
profile/capture输入。即便如此，生产14文件/41父路径/82 HEAD、38次evaluation、
7控制命令/120秒仍是原独立预算。metadata未取回、XML未求值、私有UBT/UE/link/
CARLA/RPC/GPU未执行的事实不能由这个fixture关闭；T7.5继续OPEN。

## 初版官方依据与历史研究账

本节为70e67b49初版的来源与执行历史，以下动作均属于初版，
未在本次文档修订中重跑或重新读取；本次动作以G节静态核对为准。

官方来源均为Moby固定commit
`6bc6209b88a7a834c91f77d848e025c79e0227a1`，只读文本：

```text
https://raw.githubusercontent.com/moby/moby/6bc6209b88a7a834c91f77d848e025c79e0227a1/daemon/containerfs_linux.go
https://raw.githubusercontent.com/moby/moby/6bc6209b88a7a834c91f77d848e025c79e0227a1/vendor/github.com/moby/sys/symlink/fs.go
https://raw.githubusercontent.com/moby/moby/6bc6209b88a7a834c91f77d848e025c79e0227a1/daemon/internal/image/tarexport/load.go
https://raw.githubusercontent.com/moby/moby/6bc6209b88a7a834c91f77d848e025c79e0227a1/daemon/server/router/container/copy.go
https://raw.githubusercontent.com/moby/moby/6bc6209b88a7a834c91f77d848e025c79e0227a1/api/types/system/info.go
```

Stat先Lstat，只有末分量为link才调用in-scope解析，并仍用Lstat的Mode/Size；
vendor helper明确允许不存在的目标，并限制symlink解析次数。
因此普通leaf-link和dangling-link的预期有具体源码依据；
祖先仍由OS路径解析，child普通stat不能认证祖先普通。
HEAD路由调用ContainerStatPath并写base64 JSON stat。
loader读取config/layers并核对DiffID；这些只支持本计划的有限输入设计，
不认证本机daemon二进制、全部依赖或所有image-store分支。
Info类型明确包含DockerRootDir、Driver和DriverStatus；它支持固定投影渠道，
不授权记录其他配置字段。

官方同commit `api/swagger.yaml` 的HEAD定义与400/404/500来自已审独立报告
`6bc144d`，其保存身份为465428B /
`b5c86ad3803a4e0843659ddedb2fc35f62c398342c2dcc5ebbc153ab40ec3318`。
初版没有重新抓取整份规范，不能据其宽泛错误表猜ENOTDIR/loop具体映射。
上表load.go的首次研究工具读取返回404，随后对同一固定URL读取成功；
首次错误不算成功来源，也没有用当前main或其他版本替换该来源。

初版实际只读命令为 `git status --short --branch`、`git log -3 --oneline`、
对五个明确repo文件的stat、两份既有报告的指定sed范围，以及官方固定URL的
web open；本地命令均exit0，stat仅作用于repo文档/module/helper，
没有执行本计划里的docker/version/dpkg/systemctl或任何系统来源stat。
本地读取范围限既有失败报告20252B、独审12842B的相关小节；
另三份repo文档/module/helper只做大小stat，没有读取正文。
官方正文在研究工具中查看，未落地、生成或执行任何image/layer/tar/程序。

初版没有测试运行、fixture/archive生成、来源binary读取或daemon连接，
当时没有“live PASS”或A/C/D实际输出值；后来A的实际离线输出已单独交付，
本次不重新生成、不把它升级为live证明。
初版只新增本计划；本次仅按G节修订，交付检查仍是默认Git whitespace、
精确文件bytes/SHA及本地链接/预算静态核对。
初版及本次均未改旧attempt、9599b7b module/tests、旧报告、ORIGINAL/build003/E5、
所有冻结输入、catalog、系统/driver/GPU配置，未安装/联网pull或执行
XML/.NET/UE/compiler/link/CARLA/RPC/GPU。
B/P/F及新production profile/capture保持待另行实施/独审/授权。
