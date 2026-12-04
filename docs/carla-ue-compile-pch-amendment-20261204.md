# E PCH 与镜像头文件取证补充契约

日期：2026-12-04，America/Los_Angeles。
适用固定 profile `ue-gbh-compile-only-20261205`，补充
[实现契约](carla-ue-compile-only-implementation-contract-20261204.md)。
本版允许各 Agent 实现和 fixture 验证下述固定扩展；真实准备/UE 编译仍须经过 E4
集成与独立审查。不是实际编译通过记录，不改变 GPU/runtime 暂停状态。

## 观察与证明范围

E3 消息 `msg_431b5f3ff212` 的小文本观察：
`Engine/SharedPCH.Engine.Cpp20.h.gch.rsp` 使用 `-c -x c++-header`、
`-fpch-instantiate-templates`、`-std=c++20`、
`-fpch-validate-input-files-content`、`-MD/-MF` 和 `-o`，
输入为 `SharedPCH.Engine.Cpp20.h`；所选 producer 未见递归 `-include-pch`。
wrapper 先包含 SharedDefinitions，再包含 EngineSharedPCH。
该观察不证明新输入相同，也不证明历史 producer 曾实际执行。

允许选定 TU 使用本次明确执行的 producer 生成的派生 PCH。
这证明固定处理输入在选定重放中的 compiler/include/macro 一致性；
不追认 UBT 全部动作，也不证明 UBT 原 PCH 的内容来源。成功记录必须包含：

```text
ubt_pch_provenance: UNKNOWN
selected_replay_pch_provenance: EXECUTED_PRODUCER 或 NOT_USED
source_to_binary: UNKNOWN
full_action_binding: false
thread_start_linkage: UNPROVEN
```

## 固定 Producer 重放

从 after inventory 内的实际 PCH rsp、wrapper 与 dependency 文件建立唯一 producer
映射，输入/输出路径与实际消费者必须一致。找不到、歧义、循环或 producer 自身消费
另一个 PCH 时，保留具体 INCOMPLETE 诊断并拒绝验收；本版不支持递归 PCH。
不能从同名 wrapper 猜 producer，也不能只凭 dependency 或 hash 声称执行过。

每个 producer 最多执行三次：实际编译、`-E -dM`、`-E -H`。
编译保留实际语言/ABI/include/define/standard 等参数，
只将 PCH 与 dependency 输出重定向到固定 selected 子目录。
预处理只做既定 mode/output/dependency 参数转换。命令无 shell、无下载、
无额外 forced include、无系统 Vulkan 替代。

消费者重放唯一额外允许的输入变换是：将其已解析的 `-include-pch` 实参替换为
上述 producer 的派生 PCH 路径。其余 TU 输入不变，保留原始展开 argv、派生 argv、
原 PCH 与派生 PCH 身份、producer rsp/wrapper/dependency/工具身份及退出码。
宏/include 取证使用同一派生 PCH；藏在 PCH 中的头来源由 producer 的真实取证补全。

最多六个去重 producer、六个去重 TU，最多 36 个派生命令。
全部共用原总 4h deadline、原 process fsize/日志/单文件取证限制及原磁盘监测；
新增 derived output 总预算固定为 16 GiB，逐个生成与读取时计数检查。
不得为 producer 重置 deadline 或扩张 64 GiB 增长预算。
未知参数/依赖/producer 形式继续拒绝。

## 固定 Sysroot 相对写法

只在解析编译器 dependency 输出时，允许从固定 cwd
`/workspace/unreal-engine/Engine/Source` 出发的精确前缀：

```text
../Extras/ThirdPartyNotUE/SDKs/HostLinux/Linux_x64/v23_clang-18.1.0-rockylinux8/
```

前缀后的各组件不得为 `.`、`..`、空组件或含反斜线/NUL。
先按该规则转换为 `/workspace/unreal-engine/Engine/Extras/...`，
再执行现有 snapshot 路径与 no-follow/identity 校验。
该规则不允许任意 `../`，不适用于命令、挂载、source 或输出路径。
容器路径转换为 host 路径时只映射固定 snapshot 根，不跟随宿主 SDK。

实际 rsp 还存在一个单独冻结的参数拼写例外：完整、逐字匹配
`--sysroot=../Extras/ThirdPartyNotUE/SDKs/HostLinux/Linux_x64/v23_clang-18.1.0-rockylinux8/aarch64-unknown-linux-gnueabi`。
只将这个完整操作数识别为固定 snapshot SDK 根；重放保留原参数和固定 cwd。
这不是把上述 dependency 前缀规则扩展到命令，不接受其他相对 sysroot、
后续 `..`、变更 SDK 名称或任意命令/source/output 归一化。
E3 的该固定操作数支持须与其余参数解析一起接受独立审查。

## 独立封存镜像 Builtin 头

额外允许的镜像头根只为已观察到的：
`/usr/lib/llvm-18/lib/clang/18/include`。
其他镜像/宿主 include 根仍不自动接受。

E2 在验证固定镜像与尚未启动的受控容器身份后，使用固定
`docker container cp <受控容器ID>:/usr/lib/llvm-18/lib/clang/18/include -`
读取 tar 流。此步骤不执行镜像程序；不使用 follow-link、任意源路径或额外 executor。
保留现有无网络/无 GPU 配置。不可对 stream 调用无界 communicate 或 tar 自动解压。

严格流式解析：只允许单一 `include/` 根下的普通目录与普通文件，
拒绝绝对/越界/重复成员、symlink、hardlink、设备、稀疏和不支持的成员。
固定限制：最多 16384 项、单文件 8 MiB、总文件 128 MiB、manifest 4 MiB、
最多 120 秒，并受现有 host 总 deadline 与磁盘监测限制。
fixture 应覆盖流量/条目/路径/链接/timeout 负例。
写入用户私有的新 `attempt/input/image-builtins/`，禁止覆盖已有文件。

独立审查 `ctx_08733b040a88` 后补充固定 transport 边界：
整个序列化 tar 流最多 160 MiB，包含物理 header、扩展元数据、普通 payload、
padding 和 trailer；其中全部 header/扩展元数据/padding/trailer 合计最多 16 MiB。
以上计数须在向解析器供给或分配字节前检查，不能只计最终普通文件内容。
每个扩展元数据 record 最多 64 KiB，物理 header 与逻辑成员数均不得超过 16384。
必须读到完整 archive 结束并有界排空 stdout，不能忽略未计数尾部。

支持的 archive header 仅为普通 POSIX ustar 与受限的逐成员 POSIX PAX；
后者只允许 `path,mtime,atime,ctime,uid,gid,uname,gname`，逐字段有界校验，
其中 path 同样接受严格单根/无遍历规则。拒绝 global PAX、PAX size/linkpath、
GNU longname/longlink、GNU/SCHILY sparse、xattr 和其他扩展；
不得让通用 tar parser 在校验前自动消费隐藏扩展或申请它声明的内存。
缺失结束块、超量 metadata、无限 padding、结束后的非零数据都必须拒绝。
若实际固定镜像使用不支持格式，应保留具体 INCOMPLETE；不能自动放宽。

路径映射只有一种：移除成员名中恰好一个 `include/` 前缀，
将剩余规范路径直接写到 `attempt/input/image-builtins/<剩余路径>`；
`include/` 自身只表示目录。不得保留多余的 include 子层、接受第二个 archive 根、
归一化 `.`/`..` 或以 task 自报路径改变映射。

封存 `attempt/input/image-builtin-manifest.jsonl`，file 行严格为
`path,bytes,sha256`，path 是上述镜像根下的完整规范路径，按 path 排序；
不含目录。将 manifest 与所有保留文件纳入 input source seals。
只读 `/task` 挂载下，manifest 为 `/task/image-builtin-manifest.jsonl`。
task 对实际镜像根文件逐项复核并检查完整集合，不将复制文件改作 compiler include。
host 用独立提取的副本复核 selected 证据中的镜像依赖，不读取宿主 `/usr` 同名路径。
镜像 ID、固定 root、manifest 与对应文件身份都必须一致。
没有 Docker 的现阶段仅实现和测试，不实际提取。

## 共享接口扩展与归属

E1 的静态 catalog/helper API 不变，镜像 builtin 文件不是 ORIGINAL 或静态 overlay。
E2 负责固定提取器、sealed input 与实际镜像复核，E3 负责 PCH/依赖/消费证明。
两组可各自增加默认值为 None 的关键字参数：

```python
collect_selected_evidence(..., image_builtins=None)
validate_selected_evidence(..., image_builtins=None)
```

有实际镜像 builtin 依赖却没有完整独立 seal 时必须拒绝。
`image_builtins` 是严格 dict，仅含：

```text
image_id: 固定镜像 ID
root: /usr/lib/llvm-18/lib/clang/18/include
manifest: {bytes,sha256}
files: {完整镜像路径: {bytes,sha256}, ...}
files_root: 仅用于取证读取的实际本地根
```

collect 中 files_root 必须是实际镜像 builtin 根；
validate 中必须是 host `attempt/input/image-builtins`。
host 验证端必须独立从 sealed input 构造此对象，不能采纳 task 自报 files_root/files。
其余 JSON 字段可写入 selected evidence 的 `image_builtins` 子对象，
但 files_root 不进入可跨机器解释的来源身份，也不允许来自 CLI。
测试可在独立小型 fixture 中提供对应 roots，不能放宽生产固定路径。

E2/E3 须对参数、镜像 seal 校验职责和失败处理互相核对并向协调者报告；
如 API 仍不足，先给出具体修订，不能隐式注入 task_api 属性或修改冻结 catalog。
各组交付后仍按 E4 独立审查，再决定是否可实际运行。
