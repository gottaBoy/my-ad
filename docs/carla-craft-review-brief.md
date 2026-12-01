# 给分析/编码工具的受限任务说明

本页是未来任务输入，不表示已经启动 Craft、代理或 GPU 实验。

## 任务

基于 `docs/carla-craft-compat-20261130.md`，只分析 CARLA/UE 的局部装载、
线程上下文和 TLS 故障。不要重建完整模拟器。

## 允许输入

- `scripts/carla/validate_tls_archive.py` 及其只读报告。
- `scripts/carla/tls_probe/` 的自建小程序。
- `artifacts/rea-bridge-20261107` 中必要、经过筛选的故障 JSON 和 marker。
- 引擎中相关两个函数的必要片段，只读并保留来源。

不得递归上传整个仓库、`.env`、私钥、完整私有引擎或不相关数据。

## 工作范围

只输出：

1. 观察事实、假设、未知项。
2. 一项单变量 CPU 实验协议。
3. 若有证据支持，输出一个未应用的局部补丁提案。
4. 明确补丁所需的独立测试和回滚边界。

## 不允许的操作

- 启动 CARLA/UE/Vulkan/NVIDIA 库、GPU 容器或 GPU reset。
- 更换驱动、修改系统加载器、全局设置 LD_PRELOAD。
- 安装工具、模型、引擎或依赖。
- 修改第三方工作树、正式二进制或原始证据。
- 覆写 DTV/TCB/TLS descriptor、跳过故障写入、返回假 Vulkan 成功。
- 自测通过后自行宣布 CARLA 可用。

任务说明本身不是权限隔离。未来真正运行外部工具前，仍须使用独立目录、
只读输入挂载、无 GPU 设备、无 Docker socket 和经审核的命令权限。

## 完成标准

CPU fixture 是 CPU fixture；历史 evidence 是历史 evidence；
`Ready`、自测、编译成功和产品验收必须分开。
如果无法提出有判别力的实验，报告未知，不制造修复。

## 清单门禁

每个交给 Craft 或其它编码工具的请求都必须先写成
`config/carla/craft-task-20261130.json`，并通过标准库验证器：

```bash
python3 scripts/carla/validate_craft_task.py \
  config/carla/craft-task-20261130.json --root .
```

验证器要求每个输入都是单独列出的相对文件，并且每个
`scope.read_paths` 都有对应的 evidence SHA-256；它拒绝无限制或递归范围、
私密/第三方/正式 artifact 路径、非 docs 报告写入、全局 `LD_PRELOAD`、
驱动或系统加载器修改，以及任何非空命令或环境变量。清单格式见
`config/carla/craft-task.schema.json`。

不带 `--root` 时，输出 `DECLARATION_VALID`，只检查清单结构、路径政策和
哈希格式，不读取或验证文件内容。带 `--root` 时，输出 `VERIFIED`，额外
检查所有输入是 root 内的普通文件、没有最终或祖先 symlink、没有超出小型
证据的数量/大小上限、哈希与内容相符，并检查已有报告路径没有 symlink
穿越。验证器不执行清单命令，也不提供操作系统权限边界；外部工具、GPU、
驱动和安装仍须由独立的审核流程禁止。
