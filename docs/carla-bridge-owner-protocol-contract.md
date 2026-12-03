# Bridge Owner Admission 与 Producer Quiescence CPU 契约

日期：2026-12-03，Asia/Shanghai。背景证据见
[UE owner 审计](carla-bridge-owner-audit-20261202.md)和
[cache/callback 审计](carla-bridge-cache-audit-20261202.md)。

本阶段只验证一个可移植的生命周期模型。关闭进度与健康状态分别记录：

```text
lifecycle: Open -> Closing -> Closed
health:    Healthy -> Poisoned
```

poison 不覆盖或回退 lifecycle。它可以发生在 Open 或 Closing 期间，但不能
让 Closed 重新开放、跳过 active drain/join 或允许新 backend 决定。

它回答“外层调用尚未开始访问 device/manager/layout 前如何准入，以及关闭时
如何停止 producer、等待 active operations、排空 worker、覆盖 direct destroy”
的问题。模型不包含 UE/Vulkan header，不启动引擎、GPU、驱动、Docker、Craft，
不修改第三方源码。通过模型不能证明真实 UE 已有这些 API 或证明 CARLA 修复。

## 固定对象与顺序

每个外层调用必须按固定顺序执行：

1. `enter(generation, producer)`：在第一次访问 device、manager、layout、
   module、cache 或构造原线程 fallback 之前取得 token。
2. `capture_and_access(token)`：模拟 layout/module/cache hit 等访问。
3. `dispatch_or_fallback(token)`：accepted worker、safe decline fallback、
   queue-full fallback、unsupported fallback 都保持 token。
4. `consume_and_publish(token)`：模拟结果消费、map publication 和 handle ledger。
5. `token.release()`：最后释放外层准入。

`close_producer(producer)` 阻止该 producer 创建新的外层调用，但不撤销已经
取得的 token。`begin_shutdown()` 是幂等操作：原子关闭所有新准入，等待
active tokens 归零，随后要求 worker `join()`，最后才能允许 owner destruction。
`direct_destroy()` 必须调用同一个 shutdown gate，不能只调用 `PrepareForDestroy`
或只等待 `vkDeviceWaitIdle`。模型中的 `poisoned` 状态禁止新 driver call；
已在 poison 前完成 irrevocable dispatch decision 的 in-flight operation 继续
完成并传播真实结果。

### 首次访问与关闭竞争

token 取得、首次 owner access 许可、backend dispatch 是三个不同决定点。
首次访问许可必须在与 `begin_shutdown()` 关闭准入相同的 gate mutex 下
原子检查和记录，不能先读 raw owner 再检查状态：

- token 已取得，但 shutdown 先将 gate 变为 `Closing`：首次访问许可拒绝，
  调用以明确的模型 cancellation/decline 结束，释放 token；owner access、
  backend、fallback 和结果发布均不发生，不编造 backend result。
- 首次访问许可先完成：该外层操作可在 `Closing` 期间继续完成已保护的
  访问、dispatch 或原路径 fallback、consume 和 publication。原 token
  持续有效，shutdown 必须等它释放，不能把“禁止新准入”解释为 owner 已销毁。
- `close_producer()` 只阻止该 producer 后续 `enter()`；在 gate 仍开放时，
  已取得的 token 仍可申请首次访问许可。它不同于全服务 shutdown。
- `poison` 独立禁止新的 backend dispatch 决定，即使外层访问许可已取得，
  也不能绕过 poison 再 fallback。只有 backend commit 已先于 poison 的
  调用才能继续传播实际 backend result/handle。

首次访问许可的检查和记录结束后释放 gate mutex，不持锁执行资源访问、
backend 或等待。模型使用 event/latch 固定上述两种竞争顺序，并另外验证
producer close 的区别；补充负测不改变下表 10 个场景的字段或计数。

## 固定场景

原生或 Python 模型必须执行以下 10 个场景；每个场景使用 deterministic
event/latch，不用 sleep 或随机重试。成功 JSON 必须恰为：

```json
{
  "schema_version": 1,
  "status": "OWNER_PROTOCOL_CASE_PASS",
  "scenario": "enter-before-access",
  "backend_calls": 1,
  "fallback_calls": 0,
  "active_peak": 1,
  "destroyed_after_join": true,
  "engine_integration": false,
  "gpu_runtime_tested": false,
  "carla_runtime_accepted": false,
  "fault_reproduced": false
}
```

场景和固定计数：

| 场景 | 验证内容 | backend | fallback | peak |
| --- | --- | ---: | ---: | ---: |
| `enter-before-access` | token 在首个 raw owner access 之前取得 | 1 | 0 | 1 |
| `cache-hit-covered` | cache hit 也经过 outer admission | 1 | 0 | 1 |
| `unsupported-fallback-covered` | unsupported decline 后原线程 fallback 仍持 token | 1 | 1 | 1 |
| `queue-full-fallback-covered` | queue full fallback 不绕过 token | 2 | 1 | 2 |
| `producer-close-race` | close 阻止新 producer 调用，既有调用完成 | 1 | 0 | 1 |
| `shutdown-waits-consume` | shutdown 等到结果消费/发布和 token release | 1 | 0 | 1 |
| `direct-destroy-shared-gate` | direct destroy 与正常 shutdown 使用同一 gate | 1 | 0 | 1 |
| `generation-reject` | stale generation 在 owner access 前拒绝 | 0 | 0 | 0 |
| `poison-no-fallback` | 单 token 触发 poison 后，future work 无 backend/fallback；真实排队由补充测试覆盖 | 1 | 0 | 1 |
| `inflight-after-poison` | poison 前已 commit 的调用传播真实 result/handle | 2 | 1 | 2 |

整数必须是 JSON integer，布尔值不能冒充整数；字段不能缺失、重复或多出。
`destroyed_after_join=true` 只在最后 token 释放、worker joined 且 owner ledger
恰好销毁一次后成立。失败为 exit 2、stderr 有原因、stdout 不得包含 PASS。

## 必须覆盖的负测

- enter 之后、首次 owner access 许可之前 shutdown 先获 gate：
  模型明确 cancellation/decline，禁止资源访问和 fallback；相反顺序则
  验证已有访问许可的操作在 `Closing` 期间排空并保持 token。
- token 已取得但 producer 被关闭：已有调用可完成，新调用必须拒绝。
- direct destroy 在 `PrepareForDestroy` 未调用时仍能关闭同一服务，不能双 join。
- shutdown 不能持有 worker/callback 需要的锁；不会用 `wait_idle` 冒充 admission。
- active token 未归零时 owner ledger 不能销毁；accepted job 未 consume 时不能
  报告安全 shutdown。
- stale generation、poison 和 closed admission 都不能悄悄 fallback。
- 已 commit 的 in-flight call 可以在 poison 后返回真实 status/handle，但不能
  创建第二次新 backend call。

### 补充的确定性并发测试

固定 10 场景之外，必须另行执行以下两项测试，不把额外调用混入场景 JSON
或修改上表计数：

- **两个 token 的 queued poison。** 第一个 outer call 已进入 backend 并由
  gate 暂停；第二个独立取得 token、访问许可并入队。断言 `active_peak=2`。
  第一个返回模拟 device loss 后，第二个排队任务完成为明确的无 backend
  result 终态，不能执行或 fallback；未来调用同样拒绝。总计
  `backend_calls=1`、`fallback_calls=0`。消费并释放两个 token 后才能 join
  和销毁 owner，不可用未取得独立 token 的假排队对象代替。
- **并发 shutdown 与 direct destroy。** 一个 active call 由 gate 暂停，
  两个独立线程分别调用 `begin_shutdown()` 和 `direct_destroy()`，用
  latch 确认两者都进入同一关闭协议。owner 在 active operation 完成
  consume/publication/release 前保持有效；两位关闭者最后均正常返回，
  worker 实际 join 次数为 1、owner 销毁次数为 1，lifecycle 为 Closed。
  只有顺序重复调用的幂等检查不能满足本项；测试不得依赖 sleep、调度运气
  或超时作为通过证据，也不能持有 worker/callback 需要的锁跨等待。

模型报告必须记录 `thread_sanitizer` 为 `NOT_RUN` 或实际结果；不能放宽普通
地址空间限制来制造 sanitizer PASS。所有 engine/GPU/CARLA 边界字段固定为 false。

## 结果解释

CPU owner protocol PASS 只能说明模型把外层准入、producer close、drain/join、
direct destroy 和 poison 边界表达清楚。它不证明真实 UE 已接入，也不回答：

- 所有实际 producer 是否都注册到同一 gate；
- 目标 binary 的编译宏、shipping/non-shipping 分支和 callback 是否一致；
- cache 所有使用方、allocator/validation callback 和锁序是否满足；
- driver hang/device-loss/TLS fault 是否被修复。

只有在这些 unknown 有真实源码和后续授权运行证据后，才可形成默认关闭的
bridge 接入提案。GPU A/B/A 和 CARLA 产品验收继续暂停。
