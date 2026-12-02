# UE Bridge 源码审计：结果与学习记录

日期：2026-12-02。状态：双报告真实字节校验通过，owner、cache 与校验器
的独立审查均未发现需要修正的问题，本阶段交付完成。**真实 bridge 未实现，
接入安全条件仍未证明，GPU 复测保持暂停。**

## 这轮推进了什么

CPU mock 已证明模型能跑；本轮进一步读取真实 UE 源码，查清模型要接到
哪里、现有保护覆盖哪些对象，以及还需要什么保证。两个 agent 分别审计
owner 生命周期、cache/callback，第三个 agent 编写独立字节校验器。
协调者在主工作区集成并实际运行校验及回归。

| 观察到的事实 | 对真实接入的含义 |
| --- | --- |
| manager 析构先删 layout，之后才拿 cache exclusive guard | 原 cache Shared guard 不足以保护整个 layout/manager/device 的寿命 |
| wrapper 入队点之前已访问 layout/module，返回后还会发布 compute map | admission 必须覆盖更外层调用和原线程 fallback，不能只包住队列等待 |
| device 析构可直接进入 Destroy，bindless layout 另有 owner | stop/drain/join 必须覆盖这些路径，单独修改 Prepare 不能证明完整保护 |
| 已读 cache 创建点 flags 为 0 | 只满足初始设计的源码配置前提，不能代表实际 binary 配置或全部用户安全 |
| graphics、merge/query/save/destroy 在未来 compute FIFO 之外 | 一个 compute worker 不会自动串行化所有 cache 操作 |
| allocator 可由宏启用，validation/debug 仍有真实 callback | null allocator 不等于没有 callback；日志、共享状态、重入与锁序仍需证据 |

上述观察不证明原 UE 已发生竞态，也没有定位原 NVIDIA TLS 故障的根因。
它们明确了新增 bridge 前不能省略的接入前提。

## 关键词怎么理解

| 关键词 | 这里的意思 |
| --- | --- |
| Resource lifetime / 资源寿命 | 从创建到销毁期间，任何线程使用它时都必须仍然有效 |
| Owner / 所有者 | 负责保留或销毁对象的一方；复制 handle 本身不延长寿命 |
| Admission / 准入保护 | 在访问资源前决定是否允许进入，并统计尚未结束的外层操作 |
| Producer quiescence / 任务产生方停止 | 确认不会再有人提交新任务，不只是等眼前队列变空 |
| Guard / 作用域锁 | 只保护它声明的对象和区间，不自动保护其它 owner |
| Callback reentry / 回调重入 | backend 调用期间，回调又进入引擎代码，可能遇到调用方仍持有的锁 |
| Receipt / 证据收据 | 文件/区间的路径、大小和 hash，用来检查报告对应哪份真实源码 |

可以把 cache guard 理解为资料柜上的锁：它保护柜内操作，并不保证柜子所在
房间不会拆除。owner admission 还要覆盖进入房间、使用材料、带回结果的
整个过程；关闭时先停止放人，再等所有已进入的人离开。

## 实际校验结果

主工作区源码/报告集成到 `f0707df`，新增 Makefile 入口已经实测。

```bash
make carla-bridge-source-audit
```

实际 stdout：

```json
{
  "status": "SOURCE_AUDIT_VERIFIED",
  "verified_reports": 2,
  "verified_files": 27,
  "verified_ranges": 181,
  "revision_checked": false,
  "engine_integration": false,
  "gpu_runtime_tested": false,
  "carla_runtime_accepted": false,
  "fault_reproduced": false
}
```

原始 stdout 保存在
`artifacts/carla-bridge-source-audit-20261202/source-verification-FONTNlyW.json`。
收据 SHA256 为
`809f3605e7186bb5157a0c578f8a6883025fa5dfb3cf855e754cd25bec371801`。

| 输入 | SHA256 |
| --- | --- |
| owner JSON | `36959bf19e0ef5345b9b6a9071780f5644a0746ef6dec9b05705619cabcd23bf` |
| cache JSON | `bda9f26c342fe0413fba3b1f6e99c00679e210a27a576daf84fe2e1bbf92a7fd` |
| `check_bridge_source_audit.py` | `e5e83e627376f7c49d92d2cf9906c9c2e1122acacedd23e847f41f4487fd132a` |

owner 报告含 18 个文件、24 项 findings、103 次区间引用、8 项 unknowns、
4 项未实施提案；cache 报告含 14 个文件、17 项 findings、78 次区间引用、
8 项 unknowns、3 项未实施提案。文件集合有交集，去重后为 27 个；
区间按出现次数累计为 181。报告没有复制整段 UE 源码。

`SOURCE_AUDIT_VERIFIED` 只说明引用的字节与本地源码一致。校验器不运行
git，`revision_checked=false`；文档观察到的 HEAD 不是它核验的 binary 身份。
hash 不能证明报告推理正确、全程序调用方已穷尽或并发安全。

## 检查与交付

```text
make test-carla-compat: 283 tests，通过，无 skip
其中 source-audit 合成 mutation 测试 40 项
make test-waymax: 44 tests，通过，无 skip
Craft manifest 本地 hash 校验: VERIFIED
```

上述统一测试包括既有自建 CPU fixture；没有编译或运行 UE，也没有启动
Docker、CARLA、Vulkan/GPU 或 Craft，没有修改第三方源码或驱动。
校验器测试的合成文本与真实双报告校验分开记录；fake fixture 不能充当
真实引擎证据。最后 owner 独立审查另行复算了 18 个文件和 103 次区间引用，
再次运行双报告入口得到相同的 27/181 结果，没有要求修改。
本阶段代码、报告和学习记录在全部检查完成后按授权统一提交、推送。
原始校验 stdout 留在 gitignored `artifacts/`，报告 JSON、校验器、测试和
文档进入 Git，不提交 UE 源码。

审计完成与接入安全是两个状态：报告如实保留 8 项 owner unknowns 和
8 项 cache unknowns，7 项候选提案全部为 `NOT_IMPLEMENTED`。未证明的稳定
admission、producer quiescence、真实失败处理、callback 锁序、目标 build
身份和运行时行为，没有因审计或字节校验通过而升级为安全验收。

详细入口：

- [owner 生命周期报告](carla-bridge-owner-audit-20261202.md)
- [cache/callback 报告](carla-bridge-cache-audit-20261202.md)
- [校验器用法与边界](carla-bridge-source-audit-validator.md)
- [固定审计契约](carla-bridge-source-audit-contract.md)
- [全部待办](carla-compat-todo.md)

下一步仍需明确稳定 admission 状态的归属、所有 producer 的停止条件、
关闭准入后的真实失败语义、callback 的等待/锁关系，以及目标 binary 与
编译宏/配置的对应证据。仅有这些静态报告不足以解除 GPU 暂停或启用真实 bridge。
