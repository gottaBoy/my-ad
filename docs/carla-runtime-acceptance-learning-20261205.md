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
