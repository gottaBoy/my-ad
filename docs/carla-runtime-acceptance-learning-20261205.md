# T9.1 默认关闭验收编排与证据校验学习记录

日期：2026-12-05，本机 local。这里只交付源代码、有界 CPU fixture 和记录校验，
没有执行 CARLA、GPU、Docker、socket、网络、UE/compiler/link、SDK 或 package 读取。
T9.2 保持 PAUSED；本报告不关闭完整 T9.1 的真实 API/地图/cohort 绑定。

## 起点与前提

复用工作区 `/home/my/orca/workspaces/my-ad/carla-ue-compute-context`，
分支 `gottaBoy/carla-ue-compute-context`。开始时 `git status --short` 为空，
保留所有已有历史，没有使用存在不相关更改的 e3 工作区。
先读 full-completion TODO、remaining 契约/TODO、T7 helper 与报告、
T8 实现/独审和现有 `check_carla_runtime.py`。

协调者明确阅读 B/C 的交付结论后才允许本任务开始：

- B `505c929` 仅修正 selected getter Ready；bootstrap eager caller、
  raw getter、library subclass 和全部生命周期仍未证明。
- C `564cc7b` 独审发现 `MODE=ON/TYPO` 静默使用 legacy TLS，
  六个 guard 可以绕过；修正和独审没有被本任务视为完成。
- metadata `7ae79ab` 复审仍发现正常 close 后 final 叶节点替换可成功，
  修正与最终复审保持开放。
- T7 当前真实格式为 schema 1 / `FINAL_LINK_PASS_PARTIAL`，
  `source_to_binary=UNKNOWN`、`full_action_binding=false`。
  这些字段不是可改成 READY 的开关。

将协调者批准的 main
`ccee0f5089401184022b1feb0ceb3710d88dc88c` 合入，得到同步提交
`a3826217b6eadb4c49ee5f844d488648fce6807f`。
旧作者历史与 main 的 parent header 发生唯一合并冲突；保留 main 的完整已审
header 字节，完成合并后相对 `ccee0f5` 没有代码/文档差异。
本任务随后只新增入口、聚焦测试和本文；没有改 G/W/H/owner、catalog、
Makefile、TODO、contract 或旧 execution 输入。

## 命令从哪里开始

第一步只生成内存中的方案：

```sh
python3 -B scripts/carla/runtime_acceptance_plan.py
```

实际行为是 stdout 输出 schema 1 / `PLAN_ONLY` JSON，exit 0。
不读配置、环境、平台、构建树、证据目录，不导入 carla/driver/framework，
不启动进程、不建立 RPC。地图、vehicle、API 版本、源码和 runtime budget
没有已审值，因此保留 `null` 和具体 unresolved 列表。

下面只是输出结构说明，不是实际 CARLA 结果：

```json
{
  "status": "PLAN_ONLY",
  "runtime_state": "PAUSED",
  "runtime_acceptance": false,
  "gpu_proof": false,
  "scenario": {
    "map": null,
    "api_version": null,
    "cohort": null
  }
}
```

第二步验证拒绝入口：

```sh
python3 -B scripts/carla/runtime_acceptance_plan.py --execute
```

实际输出 `T9_RUNTIME_PAUSED`，exit 2；在生成方案、读文件或调用 runner 前拒绝。
`READY=true`、`T9_ALLOW_EXECUTE=1`、`GPU_PAUSED=false` 等环境值均不授予权限。
CLI 没有 command/backend/plugin/path/config/host/permission 选项。

第三步了解记录检查的 gate：

```sh
python3 -B scripts/carla/runtime_acceptance_plan.py --validate-recorded
```

当前 `RECORDED_REVIEW=None`，实际 exit 2，指出缺少已审固定记录和 pins，
没有打开文件。未来只能通过另一份明确 review 的源码修改绑定固定输入；
JSON 不能填充这个常量，也不能解除 PAUSED。
已有 `_read_recording` 不是空函数：CPU 测试对临时固定录制执行真实有限文件读取、
hash、路径/叶节点检查和完整结果验证。
将来 public CLI 只使用固定
`artifacts/carla/runtime-acceptance-t9/recorded`，没有任意路径参数。

## 真正执行的有限 CPU 编排

`_run_fixture_aba` 固定执行 control A1、treatment B、control A2；
每条独立 start/readiness/API/cleanup/stop/raw-exit，一条失败后其余为 NOT_RUN。
它始终输出 `origin=CPU_FIXTURE`、runtime/gpu false，内部注入对象不能改变这点。
该函数不是公开运行许可，也没有命令、shell 或动态 plugin 加载接口。

`_CarlaAPIAdapter` 包含真实 API 形状的调用代码：Client、set_timeout、
版本握手、get_world/get_map/to_opendrive、独立 settings snapshots、
apply_settings、blueprint attributes、spawn_actor、VehicleControl、
listen/raw_data、tick/get_snapshot、get_transform、stop/destroy/get_actors。
这些调用先与仓库现有 endpoint gate 核对；确切目标 CARLA API 源码及版本
尚待协调者批准的定点只读核对，因此不能称已认证真实 0.10 或其他版本。
没有实际导入 CARLA 模块或连接任何 endpoint。

固定候选场景为两 warmup tick 加四 measured tick，delta 0.05 秒，
一个显式 blueprint 的车辆，throttle 0.25/steer 0/brake 0，
RGB 320x240 BGRA 和 16-channel / 50m ray-cast LiDAR XYZI。
相机与 LiDAR 同车、同零旋转 mount，z=2.5m；只接受零旋转车辆。
目标地图和确切生成位姿没有虚构，均待 binding；
不 load_map、不修改天气、不接 Traffic Manager、不声称支持未知传感器。
完整交通、行人、碰撞、深度/语义/实例等矩阵继续开放。

每条记录保存：

1. 服务器 start/readiness、预期 ELF/macros 身份、客户端/服务端版本。
2. 地图名与 OpenDRIVE hash，原始/请求/恢复 settings。
3. 每次 control 的输入 frame，tick 返回与 snapshot/timestamp frame、
   elapsed/delta，严格连续并固定步长；车辆 pose 和控制后的实际位移。
4. measured 帧的 RGB/LiDAR 原始 bytes/hash、形状、frame/timestamp、
   sensor/vehicle 坐标关系；只记录明确的 CARLA 左手系与 sensor-local XYZI。
5. 反序 stop sensor/destroy actor、恢复/核对 settings、剩余 owned IDs。
6. 原 start/stop/server/client exit、错误类型/消息、wall/CPU 时间，
   A/B/A 每条观察指标；没有四帧性能结论。

资源计划保持 CPU 2 affinity、AS 1GiB、core 0、CPU 20 秒、wall 45 秒、
单文件 16MiB；保留更紧继承限额。每条逻辑 wall 8 秒、
总逻辑 wall 30 秒、每次 RPC/sensor 最多 1 秒、cleanup 2 秒。
payload 合计 8MiB、24 文件，单结果 1MiB、单 LiDAR 64KiB。
真实服务器/GPU 预算仍为 null，不能借 CPU 数值批准实际运行。
内部时钟检查不替代未来服务器进程树 watchdog；进程 supervisor 仍须具体 review。

## 数据怎样生成与验证

CPU fixture 的 `Client/World/Actor/Sensor` 只存在于新测试 module。
World 每次 tick 前进一个 frame 和 0.05 秒，VehicleControl 影响 pose，
两个传感器 callback 同步发出 raw_data；settings 是独立深拷贝，
actor ID、父子 mount、stop/destroy 和 server exit 有显式状态。
fixture RGB 是重复 0..255 字节图样，LiDAR 是一个 float32 XYZI 点；
它们显然不是地图/GPU 结果，不伪造真实 ELF hash 或 API 版本。

`validate_result` 必须接收保存在 recording 外的预期 result identity，
然后再检查 plan/cohort/raw payload。只读 JSON 内自己的 hash 不能证明真伪。
版本/schema、未知字段、重复 key、NaN/Infinity/1e999、bool 冒充整数、
frame/time/control/pose 不连续、缺帧、截断、hash 不符、额外/重复 payload、
wrong architecture、source/tool/client/API/ABI/DSO/data mismatch 均拒绝。
缺少真实 T7/T8 host revalidation 时 `assess_prerequisites` 始终 BLOCKED。
它识别当前 T7 partial 字段；不调用会扫描构建树的 T7 完整 helper，
也不假造一个 T8 READY machine schema 替代现有文字独审。

失败记录也必须有失败事实；失败不能删 error、保留非零 raw exit 后改 PASS，
不能正常化 SIGSEGV -11、start 7、stop 9 或 KeyboardInterrupt 130 为零。
后续 NOT_RUN 必须是原空记录。成功记录须证明完整 actor/sensor/frame/settings
和 cleanup；只是生成一个 status 字符串无效。

`_read_recording` 只读取外部 pin 列出的 `result.json` 和固定
`A1/B/A2.camera/lidar.0..3.raw`，没有目录扫描。
逐级 nofollow 打开父目录，单文件 nofollow/nonblock，拒绝 symlink、
hardlink、非普通文件、错误 owner/size/hash，检查读取前后与最终 leaf/parent
身份。测试还触发验证结束后叶节点被替换，确认拒绝。
这是有界稳定观察，不宣称原子快照或防御有权限且在所有检查间恢复现场的攻击者。

## 实际测试与身份

```sh
timeout 45s python3 -B -m unittest discover -s tests \
  -p test_carla_runtime_acceptance_plan.py -v
```

第一次 17 个方法，0 skipped，0.810 秒，OK。
增加真实有界 recording reader、hash/硬链接/尾部替换测试与 A/B/A 指标核对后：
19 个方法，0 skipped，0.913 秒，OK。
这些是不同代码阶段的两次结果，不相加。
异常场景在一个方法中参数化，不虚增测试方法数。

19 项覆盖默认无副作用、PAUSED、无任意执行参数、三个 CLI child exits、
T7/T8 partial/forgery、完整 A/B/A、25 类 API/cleanup/server failure、
外部 hash、输入/结果 frame 与 time/control/pose、raw payload/shape/NaN、
cohort/architecture、失败重标成功、fixture 冒充 GPU、strict JSON、
recorded reader/late replacement、callback 顺序及逻辑 deadline。
`git diff --check` 通过。没有编译 C++，没有 broad scan 或资源耗尽。

此阶段代码身份：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/runtime_acceptance_plan.py` | 46095 | `4b41c1a1a64739c99f539d599896b6d22b09ebd5912d97689f7af536aead29a6` |
| `tests/test_carla_runtime_acceptance_plan.py` | 27837 | `695ba56ad036cd53afc2776c3ca41ca2a9d6c1d09d0748825eb040c6a1bcbba5` |

## 仍需精确决定

独立代码和 CPU 验证已完成到可 review 状态，但还不能关闭完整 T9.1：
需要批准有界读取固定 CARLA API 源码，确认版本/API capabilities；
随后绑定确切地图/OpenDRIVE/asset、vehicle/pose、当前 source/tool/client/
ELF/macros/ABI/DSO/data 以及固定 server supervisor 和实际资源预算。
若没有这些输入，保留 null/open，不能拿 fixture 的名字和 hash 填真实方案。

代码需另一位 reviewer 独审后再由协调者决定合入。
真实 compile/link、T8 全前提、用户明确恢复 runtime、T9.2 全矩阵和 GPU
证据仍分别开放；本报告没有运行授权或总目标完成结论。

## 追加：七个源 API 文件与固定 CPU 进程

上文是 PARTIAL checkpoint
`2b9d990c5e2a073ada4f153fe733dc7136deadcd` 的准确历史。
协调者回答 `msg_c84420a71e52` 后，仅追加本节的定点源核对和独立 CPU 进程工作。
该回复没有提供已审地图、vehicle、pose、API 运行版本或最终二进制 cohort；
没有将 checkpoint 认定为完整 T9.1。

### 读取范围和身份

唯一外部源前缀为
`/home/my/workspace/autodrive/my-ad/third_party/carla/PythonAPI/carla/src/`。
只读批准的七个确切文件，每文件限 128KiB，总限 896KiB。
首次逐级 nofollow 打开目录，逐文件 nofollow stat/size、open/fstat、
完整有界读取、最终 fstat/叶节点 stat 比较，记录 SHA256。
没有 ENOENT、超限或观察到漂移，没有自动替代或扩目录。
唯一读取 106543 B；随后按确切行范围再读 World/Control/SensorData
64318 B，累计 170861 B，仍在 917504 B 总限内。

| 文件 | Bytes | SHA256 | inode |
| --- | ---: | --- | ---: |
| Client.cpp | 10865 | `f08b5f0ff42cc2d9adc441eeda3a3d400f8e3c02f3f5602f69122fc122416aa0` | 7111803 |
| World.cpp | 19808 | `f36ad56877f999dd7475c2a5232f8245385005c43d4ec59540b274da907f2453` | 7111818 |
| Actor.cpp | 14125 | `db491e3081ed76769be8e6f6eed40238f97cb5a237c8c646e1e1af0d3453aa05` | 7111800 |
| Sensor.cpp | 2158 | `1cbc3d51117b3a7ce5155c811c199b4f10033e889339978c619ff85e7398d5c4` | 7111812 |
| SensorData.cpp | 21997 | `e20e42673625010d985029435a953c5ec932bd14fa4856735c506ea83b6c6240` | 7111813 |
| Control.cpp | 22513 | `3cb3195acd7adb113fde8ea39b4aaaa3fc7eb37b26fce14410dff68a9eb61c94` | 7111805 |
| Geometry.cpp | 15077 | `09dafa4465544ad5179af028ed43e32c56babb9b069daf14ffe10d9ed8f19ec3` | 7111807 |

上述文件实际 `st_dev=66306`、mode=33188，
mtime_ns/ctime_ns 均为 `1789294327515550819`；读取前后完整 stat 比较相等。
这是源读取的稳定观察，不是编译输入闭包或原子快照。
协调者只读确认 CARLA HEAD 仍为
`f6cbc59bc678e441ee5e48c549ac210d2707d969`，现有 compile catalog 也固定该源。
`source.lock` 的旧计划 `234caf...` / UE `791a...` 不是这里的实际源身份，
没有修改它，也没有据此认证 runtime。

首次输出只展示匹配 API 名字的行及上下两行；完整输入均有上述 hash。
再次精确核对 World.cpp 1-110、125-185、270-304，
Control.cpp 307-325，SensorData.cpp 110-140、343-370、385-434。

### 可以证明的 API 边界

Client.cpp 212-217 明确 Client(host,port,worker_threads=0)、set_timeout、
get_client_version/get_server_version/get_world。代码现显式传 worker_threads=1，
不使用默认 0 自动选择线程数。
World.cpp 62-70 的 tick/apply_settings 明确接收 seconds 并转换 TimeDuration；
313/328 的 Python 默认值是 0，本适配器始终传有界正值。

World.cpp 150-183 公开 11 个 settings 字段：
sync/no-render/fixed-delta、substepping/max-substep/max-substeps、
max-culling、deterministic-ragdolls、tile-stream-distance、
actor-active-distance、spectator-as-ego。
适配器现记录/验证全部 11 项，保留原 settings 对象用于恢复；
fixed_delta_seconds 的 getter 可能返回 None，setter 的非正值会清空 optional。
三个 bool 外，deterministic-ragdolls 和 spectator-as-ego 也严格验证 bool。

World.cpp 287-300 证明 spawn_actor 的 attach_to 默认空、
attachment_type 默认 Rigid；代码使用显式 attach_to vehicle，未假设其他 attachment。
Actor.cpp 117-120/150/196 证明 world/location/transform、destroy、Vehicle.apply_control。
Control.cpp 307-322 明确七个 VehicleControl 构造字段；
代码现把 manual_gear_shift=false、gear=0 一并显式记录与校验。
Sensor.cpp 24-28 证明 listen(callback)/stop，
SensorData.cpp 357-362/389-393/424-428 证明 frame/timestamp/transform、
Image width/height/raw_data、LiDAR raw_data/channels/get_point_count。
Geometry.cpp 152-157/183-187/218-236 证明 Location/Rotation/Transform 构造及字段。

这些只证明该源 HEAD 的绑定签名和默认值。
它们不证明 compiled wheel/server version、动态 ABI、raw_data 的 BGRA/float32
打包/端序、坐标手性、sensor blueprint 属性定义或运行能力。
Map、Blueprint、WorldSnapshot 等额外绑定没有读取；
to_opendrive/map 名称、具体 sensor 属性和 wire layout 保留明确 OPEN。
真实 api_version/api_sources/cohort/map/vehicle/spawn 字段仍为 null，
没有用 FixtureOnlyMap、vehicle.fixture.only 或零位姿充当已冻结场景。

### 固定进程监督如何工作

新增 `scripts/carla/runtime_acceptance_supervisor.py`，没有 CLI。
唯一实际 launcher 是该文件自己的固定 Python CPU child，
使用当前解释器 `-I -S -B` 和固定 runpy 表达式、固定环境；
没有 shell、任意 argv/path/env/plugin/backend 注入。
实际 CARLA argv/ELF/进程树 watchdog/budget 没有绑定，不能用这个 helper 启动服务器。

每个 child 新建 owned session/process group，close_fds、stdin DEVNULL，
只打开有界 stdout/stderr PIPE。
child preexec 取至多两个继承 affinity CPU、AS 1GiB、core 0、
CPU 5 秒、fsize 4MiB，软硬限额均取与继承值更紧者。
readiness 最多 0.75 秒；只接受一次固定 schema/kind/PID/child/实际限额消息。
每个输出流最多保留 8192 bytes 原始 hex；截断有 sticky 失败事实。

stop 先给 owned group SIGTERM，grace 0.15 秒；
仍存活则保留 timeout/forced-kill 并 SIGKILL，总 stop 最多 0.75 秒。
保留实际 Popen.returncode、reaped、group-absence、events、raw logs、
start/stop/server exit；没有把信号或 forced stop 改成正常退出。
stop 后不能确认退出/group absence 就记录失败，不能开启下一条 A/B/A。
固定 descendant fixture 只有一个同组 child，父进程在结束前 waitpid 回收；
没有 detached 子进程或通用进程树承诺。

版本 1 结果增加 supervision 字段。
validator 从原 stdout readiness bytes 重新解析 PID/limits/child，
交叉核对 raw exits/reap、forced-kill、group absence、限额及失败事实。
删 readiness bytes、改 group_absent/reaped、伪造 raw exit/资源限额均拒绝。
内存 fake 和 CPU process fake 各有明确 kind，只能是 CPU_FIXTURE origin；
当前没有任何已实现的真实服务器 supervision kind 可认证 CARLA_RECORDED，
因此不能把 fixture 改标签成为真实运行证据。

### 追加实际验证

使用同一个明确有界命令：

```sh
timeout 45s python3 -B -m unittest discover -s tests \
  -p test_carla_runtime_acceptance_plan.py -v
```

第一次追加 suite 为 22 方法、0 skipped、3.504 秒，FAILED（一项子场景断言）。
原 crash child 故意发 SIGSEGV，实际到停止限额后 supervisor 强制 kill，
保留的最终 raw exit 是 -9；测试错误地预期一定 -11。
没有把该次记为通过或用 fixture 意图覆盖实际退出；没有归因于 UE/driver。
最终 CPU abrupt-exit fixture 改用立即 SIGKILL，不触发需要等待的崩溃处理路径。
原内存 client/server fixture 的 -11 保存测试继续保留。

最终完整 suite：22 方法、0 skipped、2.686 秒，OK。
其中固定 CPU process 12 次直接启动、3 个同组 descendant；
另有原三个 CLI child 检查。normal/descendant 各走完整 A/B/A，
no-ready/bad-ready/exit7/crash/ignore-term/log-overflow 各在第一条失败后停止。
实际保留 exit7、立即 -9、forced-stop -9/stop124；
每次均确认 reaped 与 process-group absence，未留下所需运行 session。
CPU/resource 约束仍受外层 45 秒和 suite 20 秒 CPU/AS/core/file 限额约束。
这些观察不代替真实引擎/RPC/传感器进程证明。

本次没有重复旧 CARLA endpoint 大套件，没有 SDK、package、UE 源码、
Docker、socket、driver、GPU、安装或系统配置改变。
没有实际 import carla 或启动真实服务器；default PLAN_ONLY 和 --execute
拒绝检查在同一 22 方法里继续通过。默认 `git diff --check` 通过。

最终代码身份：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| runtime_acceptance_plan.py | 53875 | `df42ec57ec128ccea6b0f909d9be656d3bbc47a62b97b7a620b60da3d5f8856e` |
| runtime_acceptance_supervisor.py | 12020 | `035e5c37fb829a5cd69709df25f7e9f5c94592a371a13ca6797f58545183bdee` |
| test_carla_runtime_acceptance_plan.py | 33928 | `916c6ddd44f98c8329c7f683379cff9f2435d91cbbd93b957b15a0dc5f12c257` |

七个源文件核对及独立 CPU 工作至此交付待独审。
完整 T9.1 仍为 PARTIAL；缺少精确实际版本/地图/资源/位姿/新 cohort/
真实 supervisor 和预算，T7/T8 旧开放项继续保留。
`--execute` 无条件 PAUSED 拒绝，T9.2 与完整 GPU/function matrix 没有执行。

## 追加：独审后三个 P2 窄修正

本轮任务 `task_05d5c34c22a1` / `ctx_acbf7816e207`，沿用本机同一工作区。
开始状态干净，HEAD 为作者 `f0bf47d8a3140d56939722998a713e1a2914df92`。
只 cherry-pick 独审报告提交
`eff4853c188331cdf82930fd5276e2919e395e93` 为本地 `e241f76`，
没有合入 main 或覆盖两个候选。报告文件
`docs/carla-runtime-acceptance-independent-review-20261206.md`
相对精确审查提交的 `git diff --exit-code` 为 0，原三项 P2 和历史命令未改。
独审原文 SHA256 保持
`c2dbafecf807850bf42f828c424fcba92f150e2bb15d666ae3f4c0812f6e8b5e`。

### P2-1：清理中断保留失败并继续独立尾部

原 stop/destroy/restore helper 和 cleanup timeout/restore verify/get_actors
现在分别捕获 Exception 与 KeyboardInterrupt，记录原类型、stage、message。
最外层也隔离 adapter.cleanup；server.stop、raw_exit、evidence 各自独立尝试，
其中任一中断不会跳过其后的阶段。中断不是正常返回，不填零退出，不开启后续 B/A2。

新无进程测试覆盖十个注入点：两个 sensor 的 stop、owned destroy、
cleanup timeout、恢复调用、恢复核对、remaining actors、cleanup 返回尾部、
server stop、raw exit、supervision。测试禁止所有 Popen。
每种情形均得到 A1 FAIL、B/A2 NOT_RUN；所有独立 actor/settings 清理、
stop、原始退出尝试和 evidence 尾部仍执行，实际 fake actors 已销毁且 settings 恢复。
其中 destroy/restore/cleanup-tail/stop 的中断注入在原动作之后，
明确区分动作已发生与调用没有正常返回；没有把这种未知返回重写成成功。

若 raw_exit 调用中断，保留该字段 None 和 `server-raw-exit` 原异常，
独立 supervision 中观察到的 -11 仍按原值保留。
若 evidence 自身中断，保留 supervision=None 和 `server-supervision` 原异常。
validator 仅对 CPU_FIXTURE 的明确失败记录允许这种带对应失败事实的缺失，
完整成功仍要求原来的全部退出/监督证据；这些记录不能成为 CARLA_RECORDED。

### P2-2：纯 settings-map 语义校验

提取 `_settings_map`，采集时的 `_settings` 和 recorded validator 共用同一函数，
不需要任何 CARLA 对象。original/applied/restored 各自验证精确 11 个键、
五个严格 bool、有限非负数值和正整数 max_substeps。
只有 fixed_delta_seconds 可为 None；非空时须为正数，开启 substepping 时
还要满足 max_substep_delta_time * max_substeps >= fixed_delta_seconds。
随后才比较恢复关系和固定同步字段关系。

独审的两条 coherent reseal 负例现在均抛出 ValueError：
三份 settings 同时写 max_substeps=True，或 substepping="not-a-bool"。
测试仍显式更新测试用外部 result descriptor，证明修复的是语义检查。
逐独立快照的相同错误、缺键/多键、非法 None、bool 冒充数值、
float 冒充整数、NaN/Infinity、负 delta、substep 不足也拒绝。
合法 original/restored fixed_delta_seconds=None 回归继续 HARNESS_PASS，
应用后的 delta 仍必须为固定 STEP；不把 None 正常化为伪造的数字。

### P2-3：有限 descendant 和未回收组长身份锚点

固定 descendant 在 fork 后显式重置自身 alarm=1 秒，
sleep 0.2 秒后 `_exit(0)`；fork 不继承父 alarm 的旧缺口已去除。
固定父进程仍在正常 finish 中 waitpid 回收它，并保留
`T9_CPU_DESCENDANT_REAPED` 的 pid/status 原始输出。
实际新测试让 benign child 自行结束，再要求仍存活的父方完成 waitpid；
没有制造真实组长意外退出、孤儿或无限后代来复现审查分支。

start 用实际 Popen.pid 及 getpgid/getsid 验证新 session/group 三者相等，
保存内部 ownership。wait_ready/raw observation/stop 的前段改用
waitid(WEXITED|WNOHANG|WNOWAIT)，在发送组清理信号期间不回收组长；
即使组长已经退出，它仍作为 kernel 中未回收的身份锚点。
每次非零组信号前再检查实际 PGID/SID 与该 Popen 身份及内部 ownership；
readiness pid/child 从不赋予 kill 权限。
外部提前回收、身份无法确认或期限已过均不授予信号权限，保留失败。
最终 signals 完成后才 Popen.poll 回收组长并核对 group absence。

已意外退出且可能还有固定 descendant 的组长，stop 仍先发 TERM，
原 grace 后在原 stop deadline 内对同一已证明 owned group 发 KILL。
预先意外退出 0 和 7 都覆盖；不能把前者误认作对本次 TERM 的正常响应。
raw server exit 保持 0/7，强制清理保持 stop124/失败，即使最后确认 group 已消失。
正常收到 TERM 后退出 0 的固定父方，源码先 waitpid 后退出；
仍走原正常回收，不把 CPU supervisor 扩展为通用进程树执行器。

先运行无进程控制流测试：模拟的未回收组长已退出，owned group 仍在，
真实 killpg 仅由 mock 记录，绝不委托系统。
有 proof 且有原期限时观察到 TERM→KILL，原退出保留、group 清理确认、stop124；
缺 proof 或 deadline 已过时信号列表为空、group 不确定保持失败。
测试故意在监督记录中放入另一个 descendant 数字，信号目标始终只取 Popen group。
这是控制流证据，不是一次真实孤儿进程实验。

### 本轮实际命令与回收观察

先执行无进程三项回归：

```sh
timeout 20s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p test_carla_runtime_acceptance_plan.py -k review_p2 -v
```

第一次 3 methods、0 skip、0 failure/error、0.365s、exit0。
补充预先退出 0 的无进程分支后，最终同命令为
3 methods、0 skip、0 failure/error、0.362s、exit0。
这两次有重叠，不相加；每次均在实际 CPU process 验证之前运行。

最终完整模块用以下实际命令，观察器委托真实 Popen，不替换 child 行为；
测试内的无进程回归仍显式禁止 Popen：

```sh
timeout 45s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c 'import importlib.util,os,subprocess,sys,unittest; path="/home/my/orca/workspaces/my-ad/carla-ue-compute-context/tests/test_carla_runtime_acceptance_plan.py"; spec=importlib.util.spec_from_file_location("t9_p2_validation",path); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); observed=[]; original=subprocess.Popen
def record(*args,**kwargs):
 child=original(*args,**kwargs); observed.append((child,kwargs.get("start_new_session",False))); return child
subprocess.Popen=record
result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(module)); assert all(child.returncode is not None for child,_ in observed),"unreaped owned Popen"; groups=0
for child,session in observed:
 if session:
  try: os.killpg(child.pid,0)
  except ProcessLookupError: groups+=1
  else: raise AssertionError("owned group remains")
print("OWNED_POPEN_REAPED="+str(len(observed))+" OWNED_GROUPS_ABSENT="+str(groups)); print("RAW_CPU_EXITS="+repr([child.returncode for child,session in observed if session])); sys.exit(not result.wasSuccessful())'
```

最终：26 methods、0 skipped、0 failure/error、2.786s、exit0。
较早完整 26 方法/2.881s 也通过，但尚未包含“预先退出 0”补充，单独保留，
不与最终 suite 相加。上文作者旧 22 方法及独审负例历史一律不改写。

最终观察器实际输出：

```text
OWNED_POPEN_REAPED=16 OWNED_GROUPS_ABSENT=13
RAW_CPU_EXITS=[0, 0, 0, 0, 0, 0, 0, 0, 7, -9, -9, 0, 0]
```

即 13 个固定 CPU 直接 child、3 个固定 CLI child 均取得非空 returncode；
13 个由 supervisor 创建的 group 全部不存在。
另有四个固定 descendant：完整 A/B/A 中三个、自然有限退出测试中一个，
均由仍存活的固定父进程 waitpid 回收，父 group 消失。
natural-exit 测试的 descendant raw wait status=0，父 raw exit=0。
没有真实启动异常死组长分支，没有制造孤儿，没有留下本任务所需运行 session。
错误模式仍保留 exit7、crash -9、ignore-term -9/stop124，
从未成为 PASS 或 GPU 结果。

测试父方保持至多2 affinity CPU、AS1GiB、CPU20s、core0、file16MiB，
外层 wall45s；CPU child 仍为至多2 affinity CPU、AS1GiB、CPU5s、
core0、fsize4MiB，均取更紧继承值。readiness/grace/stop 的旧有限预算不扩展。
本轮没有源码外部重读、CARLA import/RPC/server/GPU、Docker、
SDK/NuGet/.NET/UBT/compiler/link、网络安装、系统修改或生产 evaluation；
14/41/82 和 38 次生产调用边界没有变化。

本轮最终代码身份：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| runtime_acceptance_plan.py | 55385 | `63850e67f0bf35ffdd4a4d2961d369671ce9afb5c491e08943c68be4850d75fb` |
| runtime_acceptance_supervisor.py | 14752 | `8f5abb22ccc4f329f58ea51488d06b1da2f5bc330f05fb9d518159d3a2886281` |
| test_carla_runtime_acceptance_plan.py | 45231 | `75400e9ab771af72e6c3e2ae593fe5f29dbe4a7bb41315bc8bd1cbc628499bb0` |

三个作者修正交付待另一位 reviewer 复核，不自动关闭独审 P2 或合入 root。
PLAN_ONLY、--execute 无条件 PAUSED、RECORDED_REVIEW=None 和 CPU-only kind 保持。
真实 API/wire/layout/map/vehicle/pose、新 source/tool/ELF/ABI/DSO/data cohort、
真实 server argv/watchdog/预算、T7/T8 全前提及 T9.2 完整功能矩阵仍 OPEN。

## 追加：P2-R1/R2 的 stop 内部尾部及 UNKNOWN 修正

任务 `task_3477c6c98c07` / `ctx_e98a417a2d77`，本机同一既有工作区。
开始干净，基点为 `b3746a0ec796691b2982b2784383135cfb2488c5`；
只 cherry-pick 新独审报告 `59408095a5cd8e17225aaf3c4cb042d22e11ef2b`
为 `55a8e8a0499c6ff7a5206b10053525d28fe693b4`。
该报告 SHA256 仍为
`6b8eb83a8374c44f7fc8db0ad6ff9b560c8839ca74a5b5a54a132b31d8c8f10a`，
相对精确提交 `git diff --exit-code` 为 0；原 eff4853 报告亦无差异。
没有编辑 eff4853、42dfaac 或新报告，不把两个相邻问题改写为原修复失败。
复审已关闭的原三个具体触发继续保持 CLOSED，本节只处理新增 P2-R1/R2。

仅只读参考批准的两个固定 `/tmp` 脚本，没有修改或执行它们：

| 脚本 | SHA256 |
| --- | --- |
| `/tmp/carla-t9-p2-rereview-taskb486-no-process.py` | `67b594882e588e9b1bee1777ef732124042ab968449743f446c7d454a7f78eab` |
| `/tmp/carla-t9-p2-rereview-taskb486-process.py` | `d5a33c53a4358f443065b8ea18be7e87c7e5c0775061322a90552445096f2dba` |

### 先留下修复前的无进程负例

新增两个聚焦方法后，在尚未修改 b3746a0 生产代码时执行：

```sh
timeout 20s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p test_carla_runtime_acceptance_plan.py -k supervisor_r -v
```

实际 2 methods、0 skipped、5 个失败子场景、0.011s、exit1。
R1 的 drain KeyboardInterrupt 和 TERM PermissionError 仍从真实 stop 方法传播，
因此两个“不得传播且应继续尾部”的断言失败。
R2 使用真实 Popen `_internal_poll` ECHILD 分支，原本 None、7、-9
三种原始观察都变成 0，因此三个保留原值断言失败。
所有 Popen 构造被禁止，killpg 只记参数，未委托系统。
这次失败是新问题的修复前记录，不删除、不写成通过。

### P2-R1：stop 自己保证逐阶段尾部

stop 内部现在对初始 wait、TERM、grace drain/wait、KILL、最终 wait、
非阻塞 reap、group absence、日志快照、两个流关闭、selector 关闭和 wall
分别保留 Exception/KeyboardInterrupt。一次故障不会跳过后面的独立阶段。
重复的同阶段故障只保留首次原异常；drain 失败后不重试该读操作，
仍在原剩余期限内观察和完成获授权的终止尝试。

原 grace/stop deadline 只在进入时收紧，不能刷新；循环另有固定次数上限。
期限已过不发送新 TERM/KILL；归属被撤销仍不发送非零组信号。
只有实际成功发送 KILL 才记录 forced_kill=true，不把失败的信号调用写成已交付。
终止、wait/reap 和监督快照均尝试后才逐一关闭流与 selector；
一个 close 的中断不阻止另一流、selector、wall 和 stop 事实保存。
stop 内部有任何新增故障就保留 stop124，即使之后确实清理完成，
不会靠后续观察成功清除原错误或重开一次 stop 成功。

R1 方法直接调用真实 stop，故障注入均在其内部，而不是外层 after-stop：
drain、TERM、早期 wait、最终 wait、waitpid、最终 group probe、stdout 快照、
stdout/stderr close、selector close、KILL PermissionError、
TERM 后撤销归属、drain 后耗尽原期限，共 13 个子场景。
验证了原异常、原始 None/7/-9、独立 reap/组观察/日志/关闭尾部，
以及失去归属/期限耗尽时不发送后续 KILL。
其中 reap 权限不足或 group 观察不确定仍明确记录未确认，
没有把“已尝试”写成“已回收”。

### P2-R2：内核 wait 状态与 Popen 字段分离

新增内部 `_last_wait_status`，只接收实际 WNOWAIT 或本 supervisor 的 waitpid
状态。ECHILD、外部填写 Popen.returncode 或 wait 归属不明会设置粘性
`wait_ownership_lost=true`，撤销组信号 authority；没有原始状态则保留 None，
已有原始 7/-9 则保留最后实际取得的值。
raw_exit 不再读取可能合成的 Popen.returncode。

最终 reap 不再调用 Popen.poll。它以非阻塞方式取得该 Popen 的 wait lock，
再调用 exact owned PID 的 waitpid(WNOHANG)；只有返回该 PID 和实际原始 status
才认证 own reaped，并把这个真实值写入 Popen 的 bookkeeping。
ECHILD 不调用 poll 兜底、不合成 0；未知时即使 group 已不存在也只能 stop124。
WNOWAIT 已知退出和“本 supervisor 成功回收”是两件不同的事实。
validator 因而允许失败记录保留已知 7/-9 且 reaped=false，
同时拒绝 wait ownership lost 却宣称 own reap 或 stop0。

R2 方法不是手写假 poll：从真实 Popen 类 `__new__` 创建无进程对象，
直接执行当前标准库 `_internal_poll`，唯一 waitpid callback 抛 ECHILD。
独立 probe 确认标准库确实生成 0；被测 supervisor 则完全不调用这个 poll。
分别覆盖未观察状态、先取得 WNOWAIT 7、先取得信号 -9 后外部 reap。
stop 后再显式触发同一 Popen 的真实 fallback0，raw_exit/record 仍保留 None/7/-9，
own reap=false、wait ownership lost=true、stop124。
记录校验接受这种诚实 CPU HARNESS_FAIL，拒绝伪造 own reap 或 stop0。
没有真实 externally-reaped child、异常死组长、孤儿或无界后代实验。

### 无进程回归与唯一一次完整 CPU 模块

核心修正后，前述两个方法先通过：2 methods、0 skip、0 failure/error、
0.006s、exit0。扩充 R1 内部尾部子场景后同命令通过：
2 methods、0 skip、0 failure/error、0.024s、exit0。
新增 R2 后续 fallback 和失败记录校验后，最终先执行以下无进程集合：

```sh
timeout 20s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p test_carla_runtime_acceptance_plan.py -k review_p2 -k supervisor_r -v
```

实际 5 methods、0 skipped、0 failure/error、0.546s、exit0，
包括原三个 CLOSED 触发与新增两方法。各次有重叠，不相加。

随后只进行一次最终完整模块实际 CPU 验证，命令如下。
观察器只放行固定 Python CPU argv 与三个固定 CLI argv，
非零组信号重新核对已跟踪 Popen 的真实 PGID/SID，正常委托原调用：

```sh
timeout 45s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c 'import copy,importlib.util,json,os,resource,subprocess,sys,time,unittest
os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,bound in ((resource.RLIMIT_AS,1024**3),(resource.RLIMIT_CPU,20),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16*1024**2)):
 soft,hard=resource.getrlimit(kind); hard=bound if hard==resource.RLIM_INFINITY else min(hard,bound); soft=hard if soft==resource.RLIM_INFINITY else min(soft,hard); resource.setrlimit(kind,(soft,hard))
root="/home/my/orca/workspaces/my-ad/carla-ue-compute-context"; spec=importlib.util.spec_from_file_location("t9_r1r2_final",root+"/tests/test_carla_runtime_acceptance_plan.py"); f=importlib.util.module_from_spec(spec); spec.loader.exec_module(f); original_popen,original_killpg,original_stop=subprocess.Popen,os.killpg,f.supervisor._CPUFixtureSupervisor.stop; children,snapshots,signals=[],[],[]; own_group,own_session=os.getpgrp(),os.getsid(0)
def popen(*args,**kwargs):
 command=args[0]; assert type(command) is list and command[0]==sys.executable
 if len(command)==8 and command[1:5]==["-I","-S","-B","-c"]:
  assert command[5]=="import runpy,sys;runpy.run_path(sys.argv[1])[\u0027_cpu_fixture_child\u0027](sys.argv[2])" and command[6]==root+"/scripts/carla/runtime_acceptance_supervisor.py" and command[7] in f.supervisor.MODES; assert kwargs.get("start_new_session") is True and kwargs.get("close_fds") is True; kind="cpu"
 else:
  assert command[:3]==[sys.executable,"-B",root+"/scripts/carla/runtime_acceptance_plan.py"] and command[3:] in ([],["--execute"],["--validate-recorded"]); kind="cli"
 child=original_popen(*args,**kwargs); children.append((child,kind)); return child
def killpg(group,number):
 assert group>1 and group not in (own_group,own_session) and any(child.pid==group and kind=="cpu" for child,kind in children)
 if number:
  assert os.getpgid(group)==group and os.getsid(group)==group; signals.append((group,number))
 return original_killpg(group,number)
def stop(value,*args,**kwargs):
 try: return original_stop(value,*args,**kwargs)
 finally:
  if any(value.process is child and kind=="cpu" for child,kind in children): snapshots.append(copy.deepcopy(value.record))
subprocess.Popen,os.killpg,f.supervisor._CPUFixtureSupervisor.stop=popen,killpg,stop
result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(f)); unreaped=[child.pid for child,_ in children if child.returncode is None]; assert not unreaped,"owned Popen unreaped"; absent=0; descendants=[]
for child,kind in children:
 if kind=="cpu":
  try: original_killpg(child.pid,0)
  except ProcessLookupError: absent+=1
  else: raise AssertionError("owned group remains")
for record in snapshots:
 for line in bytes.fromhex(record["stdout_hex"]).splitlines():
  if b"T9_CPU_DESCENDANT_REAPED" in line:
   row=json.loads(line); assert row["pid"] in record["descendants"]; descendants.append(row)
print("FINAL_CPU_OBSERVATION="+json.dumps({"tests":result.testsRun,"skips":len(result.skipped),"popen":len(children),"unreaped":unreaped,"groups_absent":absent,"nonzero_signals_verified_owned":len(signals),"raw_cpu_exits":[child.returncode for child,kind in children if kind=="cpu"],"descendant_reaps":descendants,"parent_affinity":sorted(os.sched_getaffinity(0)),"parent_limits":{name:resource.getrlimit(kind) for name,kind in (("AS",resource.RLIMIT_AS),("CPU",resource.RLIMIT_CPU),("CORE",resource.RLIMIT_CORE),("FSIZE",resource.RLIMIT_FSIZE))}},sort_keys=True)); sys.exit(not result.wasSuccessful())'
```

实际 28 methods、0 skipped、0 failure/error、3.612s、exit0。
本轮没有重跑第二次完整实际进程模块。

```text
Popen=16 (CPU13 + CLI3), unreaped=[]
owned groups absent=13, nonzero signals verified owned=14
raw CPU exits=[0,0,0,0,0,0,0,0,7,-9,-9,0,0]
```

四个固定 benign descendant 的原始 wait 记录分别为
1831188/status15、1831190/status15、1831192/status15、1831451/status0。
前三个是正常组 TERM 的原始 status15，不写成正常 exit0；
最后一个是自然有限退出。都由仍存活的固定父方 waitpid，
所有 owned Popen 已回收，所有 owned group 已消失，没有 observer 代回收。
本轮两个新故障仍只用禁止 Popen/不委托 killpg 的模型验证，
没有为了复现故意留下真实异常进程。

父实际 affinity=[0,1]，AS软硬1GiB、CPU软硬20s、core0、
file16MiB、外层wall45s；固定子仍为至多2CPU、AS1GiB、CPU5s、
core0、fsize4MiB，保留更紧继承值。没有扩展原 grace/stop 或生产预算。

本轮最终代码身份：

| 文件 | Bytes | SHA256 |
| --- | ---: | --- |
| runtime_acceptance_plan.py | 55771 | `445158e8939f3a25c9aababba138d0283e00d197dbd49f2ddc384608fdaa4fde` |
| runtime_acceptance_supervisor.py | 18879 | `e9a5313ee8e8388fee28dbbba350d9a8128b7f0f63d237b9677995abc2a6a7c4` |
| test_carla_runtime_acceptance_plan.py | 56734 | `4fbb39b37446997479d84888d03a035c72faa25449aa22fb71b5e07356fda236` |

仅四个授权文件有新修正，学习报告自身 bytes/SHA 在最终交付消息记录。
原三个 CLOSED 保持，本次 P2-R1/R2 交付后仍由独审者复核。
没有自动合入 root，没有真实 CARLA import/RPC/server/GPU、Docker/socket、
SDK/NuGet/.NET/UE/compiler/link、third_party 新读取、安装或系统修改，
生产14/41/82/38边界不变。
公开 PLAN_ONLY、--execute 无条件 PAUSED、RECORDED_REVIEW=None、
CPU origin/kind 不能成为 CARLA_RECORDED 均保持；
完整 T9.1/T9.2/T7/T8 和真实 API/map/cohort/server/budget 等未知继续 OPEN。

## 追加：共享 unittest 解释器的资源隔离修正

任务 `task_44b48efcd941` / `ctx_2f21e7a8e562`，沿用本机同一作者工作区，
开始干净、HEAD 为 `aa2ec1d57ac86ea9869377b3d55381ff7a382038`。
原五个产品 P2 CLOSED 保持，不因测试组合缺口重开。
本轮只修改本测试模块与追加本报告；产品 plan/supervisor、原独审报告不变，
没有合并 root。

只读参考协调者 root 的两个确切文件：
`/home/my/workspace/autodrive/my-ad/scripts/carla/run_cpu_checks.py` 和 Makefile。
root 的独立入口为固定 runtime-acceptance / metadata-parent-profile 两个 suite；
runtime-acceptance 的父限额由专用 Python 进程设置，Makefile 外层 wall45s。
本任务没有修改、运行或合入这两个 root 文件。

问题是测试模块的 setUpModule 会永久写入当前解释器的 affinity 和资源硬上限。
`test-local` 使用同一个 Python 进程 discover 多个模块，CPU 限额又是累计 CPU 时间，
因此这个模块可能影响其前后其他 suite，不能把它当作合法的共享模块初始化。
修正直接删除 setUpModule；没有恢复软限制、提高硬限制或刷新 CPU 预算。
固定 CPU child 的 `_cpu_limits` 完整保留，独立运行入口仍负责父方预算。

新增 `test_shared_loader_preserves_parent_resources`：
在同一个解释器中保存 AS/CPU/core/file 软硬限额及 affinity 快照，
mock 禁止 resource.setrlimit、os.sched_setaffinity 和 Popen，
再用实际 TestLoader 与独立 TextTestRunner 运行本模块原有的纯 plan 方法。
检查内层确实运行 1 个原有方法、无 skip，并核对前后快照相等。
没有源码字符串断言，没有递归执行整个模块，没有 CPU 耗尽或 OS 信号复现。

### 修正前失败与修正后通过

先仅新增回归，保留原 setUpModule，实际执行以下限定包装器：

```sh
timeout 20s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S -c 'import importlib.util,json,os,resource,sys,unittest
os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,bound in ((resource.RLIMIT_AS,1024**3),(resource.RLIMIT_CPU,10),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16*1024**2)):
 soft,hard=resource.getrlimit(kind); hard=bound if hard==resource.RLIM_INFINITY else min(hard,bound); soft=hard if soft==resource.RLIM_INFINITY else min(soft,hard); resource.setrlimit(kind,(soft,hard))
path="/home/my/orca/workspaces/my-ad/carla-ue-compute-context/tests/test_carla_runtime_acceptance_plan.py"; spec=importlib.util.spec_from_file_location("t9_shared_parent_regression",path); module=importlib.util.module_from_spec(spec); sys.modules[spec.name]=module; spec.loader.exec_module(module); suite=unittest.TestLoader().loadTestsFromName("RuntimeAcceptanceTest.test_shared_loader_preserves_parent_resources",module=module); result=unittest.TextTestRunner(verbosity=2).run(suite)
print("BOUNDED_PARENT="+json.dumps({"affinity":sorted(os.sched_getaffinity(0)),"limits":{name:resource.getrlimit(kind) for name,kind in (("AS",resource.RLIMIT_AS),("CPU",resource.RLIMIT_CPU),("CORE",resource.RLIMIT_CORE),("FSIZE",resource.RLIMIT_FSIZE))}},sort_keys=True)); sys.exit(not result.wasSuccessful())'
```

修正前实际结果：外层 1 method、0 skipped、1 failure、0.012s、exit1；
内层 setUpModule 在 sched_setaffinity 处触发 `AssertionError: shared parent affinity`，
内层原 plan 方法未执行，内层报告 0 tests / 1 error / 0.011s。
这是测试组合行为的真实失败记录，不删除、不改写为原产品 P2 回归。
禁止写入的 mock 没有委托系统，资源/affinity 快照仍保持包装器值。

删除 setUpModule 后，只再运行同一聚焦命令：
外层 1 method、0 skipped、0 failure/error、0.002s、exit0。
内层实际执行原有 `test_plan_only_has_no_probe_import_or_execution` 1 项并通过；
资源写入与 Popen 仍被禁止，前后快照相等。
内层是同一原有测试的组合运行，不把它另加为一个独立产品方法。

两次包装器均输出相同的实际父限额：

```text
affinity=[0,1]
AS=[1073741824,1073741824]
CPU=[10,10]
CORE=[0,0]
FSIZE=[16777216,16777216]
```

以上限制只在专用执行包装器里收紧，保留更紧继承值；
共享测试模块不再写父限额或 affinity。
本轮没有运行完整实际 CPU 进程模块或全仓 discover，
最终完整组合验证由 root 通过其固定独立入口执行，再独审。

### 身份与保全

测试文件最终 57469 bytes，SHA256
`5653dc54c3967ed2bfd81c10f245c56794034ba6b1b153aea89fa764ac732902`；
本追加报告自身的最终 bytes/SHA 在交付消息记录。
`git diff --exit-code aa2ec1d --` 对两个产品文件及已有独审报告均为 0。

| 未改的产品文件 | SHA256（与 aa2ec1d 相同） |
| --- | --- |
| runtime_acceptance_plan.py | `445158e8939f3a25c9aababba138d0283e00d197dbd49f2ddc384608fdaa4fde` |
| runtime_acceptance_supervisor.py | `e9a5313ee8e8388fee28dbbba350d9a8128b7f0f63d237b9677995abc2a6a7c4` |

默认 `git diff --check` 通过，旧失败、原五个产品 P2 和独审结论没有回写。
没有 Docker/socket/CARLA/RPC/GPU、.NET/UE/compiler/SDK/NuGet、
third_party 新读取、安装或系统修改，生产14/41/82/38保持。
源码与产品协议不变，完整 T9.1/T9.2/T7/T8 目标仍 OPEN，
运行仍 PAUSED，不自动合入 root。
