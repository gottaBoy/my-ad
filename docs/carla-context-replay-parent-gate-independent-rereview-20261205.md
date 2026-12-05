# Context replay 父 gate 独立定点复审

任务 `task_6b4dde6bb47b` / `ctx_7b57e00039fa`，本机原独审工作区。
日期沿任务文件名为2026-12-05；交付处于12月6日工作记录。
精确修正 `c8311259b55fd6a69ab308018d111b16ed0eaffa` 的原 P3 **CLOSED**，
没有发现新的具体 P1/P2/P3。先前正式七方法 native 证据仍有效；
本轮仅父 gate mock 复审，没有重跑新版本完整 native。
原组合可在既有 **SOURCE_NATIVE_PARTIAL** 边界下由root继续集成，
不代表完整UE、driver/GPU、bootstrap或生命周期验收。

## 门槛与原触发

`tests/test_carla_context_replay_binding.py:104-124` 现在在
`:125` 创建目录之前只读验证：

| 项目 | 接受条件 |
| --- | --- |
| affinity | 非空、最多两个继承CPU |
| AS soft/hard | 均有限非负整数且不超过1GiB |
| CORE soft/hard | 均为0 |
| CPU soft/hard | 均有限非负整数且不超过35s |
| FSIZE soft/hard | 均有限非负整数且不超过64MiB |
| pair | 完整二元tuple，soft不大于hard |

缺失、不完整、无穷、负值、过宽和inverted pair均先拒绝。
相等上界及更紧soft/hard、单CPU均接受到mock目录哨兵；
接受更紧值不是提升资源或重开累计CPU预算。
门槛没有调用setrlimit/prlimit、affinity或环境setter，
不设置或恢复共享父解释器的资源。

独立重建原两条触发：

```text
affinity={0,1}
AS=(1GiB,1GiB), CORE=(0,0), CPU=(-1,-1), FSIZE=(-1,-1)

affinity={0,1}
AS=(1GiB,-1), CORE=(0,-1), CPU=(35,-1), FSIZE=(64MiB,-1)
```

两者调用真实setUpClass，均抛出bounded-parent AssertionError；
mkdtemp、read_sources均未调用，原先抵达source-loader的行为已经消除。
实际OS getter返回的资源值是整数；本修正不是面向不受信任JSON的通用类型协议。

## 回归隔离

新增 `ContextReplayParentGateTest:282-395` 没有复制一套替代gate。
它在ExitStack中patch NATIVE/affinity/getrlimit，调用真实setUpClass：
拒绝必须早于mkdir；合法输入只抵达抛出Accepted的mock mkdtemp，
在cls.directory赋值、LAST_AUDIT写入、source/package/build之前停止。

逐次禁止并断言未调用source/prepare/build、文件open、Popen/socket、
资源/affinity/环境写。所有patch退出恢复。
本独立包装器另核对实际父soft/hard、affinity、环境映射、
LAST_AUDIT对象身份和十个关键patch目标均前后不变。
没有共享setUpModule资源写入，也没有在共享解释器运行main。

AST定点对比确认14个旧定义原样：
四个顶层native helpers/main，以及ContextReplayBindingTest除setUpClass外
的finish、run_case、payload和七个native方法。
新main仍只加载原native类，没有将九个mock方法混算进旧七方法。
静态AST是窄保全辅助，不代替本轮真实setup调用。

## 精确身份与保全

开始工作区干净，HEAD为原独审
`bca0868c92e0c7e181a576a002b219cb17511cb3`。
只cherry-pick指定两文件commit为本地`9ca2fc8`，无冲突；
没有merge root、修改候选或回写原报告。

| 修正文件 | Bytes | SHA256 |
| --- | ---: | --- |
| `tests/test_carla_context_replay_binding.py` | 19496 | `0ab93d2ad2ff33d35a6cce2aec38e6e964150260962a4fba1aabe6ce790f6ead` |
| `docs/carla-context-replay-parent-gate-fix-20261205.md` | 8862 | `4e337727bde3dd066c4cc80ccf0cffcec6bc600547f47fddf8d19ef944eaf12c` |

实际两文件与c831125逐字节比较exit0。
原checker、fixture、实施报告和独审SHA分别保持：

```text
8ffbcfe477c7ba07a022e713af1726be6f48c8a8cb31598db28413268d23730b
b3d853301bca56b9c58249ea27b87bfb187e972396610d2a6ca4968f1a7c5914
b6117e5acf86a74ac3a2d472cb5f54feb1f330503710d41bbc8da40271ab7f63
9a8f5a5d1a76aeffe3f31552daae054b9a73492fe2997ca6d54d504c50848bbf
```

相对bca0868的Makefile/canonical/上述交付比较exit0；
505c929冻结六文件比较exit0，旧ledger/独审未改。
未读取ORIGINAL或准备package来重复证明这些身份。

## 实际执行

只执行一次新增固定类，并在同一专用进程追加两条必要的原触发复核：

```sh
timeout 20s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-replay-parent-gate-rereview-task6b4.py
```

审查脚本SHA256：
`e29412deec0fd307f625fb6166eff3cb7d0c8e9f5e60d852d07a5a91fea4bf5e`。
它仅在该专用进程加载目标前收紧外层资源，保留更紧继承；
回归阶段禁止真实资源写入和所有子进程/来源操作。

| 本次独立结果 | 实际值 |
| --- | --- |
| 新固定ContextReplayParentGateTest | 9 methods、0 failure/error/skip，unittest 0.089s |
| 独立原触发 | 2 methods、0 failure/error/skip，unittest 0.001s |
| 包含目标模块import的脚本计时 | 0.12313754799833987s |
| 专用进程raw exit | 0 |
| 实际affinity | [0,1] |
| AS / CORE / CPU / FSIZE软硬 | 1GiB/1GiB；0/0；10s/10s；16MiB/16MiB |
| 外层wall | timeout20s |
| 父状态 / patch / LAST_AUDIT | 前后不变 / 全恢复 / 同一对象 |
| 回归内部Popen/socket/source/package/native | 全部0 |

九方法和两原触发含重复条件覆盖，分别记账，
不相加成native16方法或新的产品场景。
外层含启动至回收的wall没有独立测量；不与脚本计时或unittest显示时间混写。
授权的专用Python由工具启动并已退出；回归内部没有owned child需要回收。

作者九方法0.091s、含加载0.150050523s、外层0.202246818s
是作者历史，不作为本次执行或相加。
原正式七方法/3.390577017002215s、compile0、九正例0、
Graphics合约-6及六CLI拒绝2保持旧证据，
没有声称修正版本已经重跑native七方法。
旧首轮typed TOptional编译exit1/7817B诊断仍保留。

另执行AST/固定身份检查：
`TARGETED_PARENT_GATE_AST_AND_FROZEN_IDENTITY_PASS`，exit0，
14旧定义一致、setup无资源/环境setter调用。
`git show --format= --check c831125...`、精确对象及冻结范围比较均exit0，
新报告使用默认空白检查，无waiver。
本轮没有失败命令、重试或额外suite执行。

## 剩余边界

本次ORIGINAL与七源/package正文读取 **0 B**。
监督已知累计 **7865762/8388608 B**、余额 **522846 B**保持；
没有借修正重跑948462B套件，旧UNKNOWN继续UNKNOWN。
只读精确repo测试/helper和报告，不补读引擎来源。

原P3可对该精确修正关闭；没有新的具体问题。
不改变原SOURCE_NATIVE_PARTIAL的typed leaves、真实宏/ABI/DSO、
调度/传递consumer、bootstrap和完整生命周期未证明项。
完整T9/T8/T7及21项中16开放项仍OPEN，GPU/runtime PAUSED。
无UE/UBT/.NET/Docker/SDK/NuGet/package安装、native编译、driver/GPU、
真实P/F、production动作或系统改变，14/41/82/38/120s不扩。
只新增本独立复审报告，不改候选、原报告、Makefile/API或root，不push。
