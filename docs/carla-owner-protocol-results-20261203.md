# Owner Admission 与 Producer Quiescence CPU 模型结果

日期：2026-12-03，Asia/Shanghai。保留运行的 UTC 时间为 2026-12-03
02:06，对应 America/New_York 的 2026-12-02 21:06。
状态：独立 CPU 模型通过，真实 UE 接入仍未实现。

## 通过内容

模型把审计中最容易混淆的三个决定点分开：

1. `enter`：外层调用取得 token。
2. `first_access_permission`：在首次访问 device/manager/layout/module/cache
   前，与 shutdown 关闭准入原子竞争。
3. `dispatch`：worker 或原线程 fallback 作出不可撤销的 backend 决定。

关闭先赢得首次访问许可时，调用会明确 decline，不能访问 owner、fallback
或编造 backend result。访问许可先赢时，调用可在 `Closing` 中继续，直到
consume、publication 和 token release。poison 只阻止新的 backend 决定，
不覆盖 lifecycle；已经 commit 的调用可以在 poison 后传播真实结果/handle。

模型还验证了 producer close、generation、queue-full fallback、两个 token
的 queued poison，以及正常 shutdown 和 direct destroy 并发交错时的单次 join
和单次 owner destruction。失败路径也覆盖了 leader/follower 同一错误传播：
关闭失败时不输出 PASS，CLI exit 2，owner 不被声称已经安全销毁。

## 实际运行

主工作区运行：

```bash
make carla-owner-protocol
```

随后通过 `tests.test_carla_owner_protocol.execute("--all")` 在独立子进程
重新运行并保存证据。该辅助入口使用 isolated Python，最多 2 个 affinity
CPU、1 GiB AS、10 CPU 秒、15 秒 wall timeout、4 MiB 文件上限且禁 core，
保留更紧的继承限额。普通 Make 命令本身不设置这些资源限制。

有界运行目录：

```text
artifacts/carla-owner-protocol/owner-protocol-20261203T020620Z-YKLBiAJw
```

结果：

```text
status: OWNER_PROTOCOL_MODEL_PASS
cases: 10
backend_calls: 11
fallback_calls: 3
all_workers_joined: true
stderr bytes: 0
exit: 0
thread_sanitizer: NOT_RUN
engine_integration: false
gpu_runtime_tested: false
carla_runtime_accepted: false
fault_reproduced: false
```

本次运行固定保存了 `stdout.json`、`stderr`、`exit`、输入文件 hash。
运行前后核对输入 hash 未变，代码版本为 `4074ca9`：

| 输入 | SHA256 |
| --- | --- |
| `owner_protocol_mock.py` | `4d3568bf1d747b7ac3632b0b3bc943f9ed8674c8291f8fa24fd3797f9c79bd98` |
| `test_carla_owner_protocol.py` | `4559d9a1f21f7217d70c4fc9518fa6d465048fa843b376ed292d1f9310ce478e` |
| owner protocol 契约 | `869879d319d9c4b5ba37fa9a3ee5880d12162306f891f18a5afc6a56f0a3e404` |

`stdout.json` SHA256 为
`618f0b3d66eb0ba10713d235f20f5ae8cc151240595b99962883d0c7be2a46c5`。
原始产物只在 `artifacts/`，不进入 Git。

主工作区测试：

```text
tests.test_carla_owner_protocol: 24 tests，全部通过，无 skip
make test-carla-compat: 307 tests，全部通过，无 skip
make test-waymax: 44 tests，全部通过，无 skip
make carla-bridge-source-audit: SOURCE_AUDIT_VERIFIED
Craft manifest: VERIFIED
```

## 这不能证明什么

这是 Python 标准库模型，不是原生 C++ memory-race 证明，也没有调用 UE、
Vulkan、驱动或 GPU。它没有证明所有真实 producer 都注册到同一 admission，
也没有证明实际 build 宏、shipping 分支、callback 锁序、cache 使用方、
device generation 或 device-loss 行为。

ThreadSanitizer 没有运行，模型没有放宽普通资源限制来制造通过。
失败清理的有界 join 不证明任意挂起 backend/callback 能被安全终止；
daemon 线程只帮助失败进程退出，不能作为安全销毁证据。全部成功场景
均要求实际 join，失败不伪造 owner destruction。

真实 bridge 未接入引擎，也没有可启用的默认实现；GPU A/B/A 和 CARLA
产品验收继续暂停。下一步优先核对 callback 与 caller-held guard 的等待
关系、真实 producer 注册范围及目标 build 身份，再评估实际接入提案。
