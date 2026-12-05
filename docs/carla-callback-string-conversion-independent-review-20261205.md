# Callback 字符串转换修复独立审查

日期：2026-12-05，本机本地。
审查精确提交 `e0cac7238b3cc405b17fda8c78eb7002b70d5bbe` 的六个文件，
未将已审资源提交或并行 T7 改动纳入新范围。

## 结论

未发现本次窄修复的具体正确性问题。
指定最终三个模块的直接组合运行已通过，补齐作者最后一版仅单独运行 setup
模块的组合输入缺口。源码/CPU 修复候选可以进入后续集成，
但 **T5 仍未关闭**：需要新冻结 cohort 的实际 UE compile/link 证明。
E5 的原退出 6、无 OOM 和保全/清理结论不被本次测试改写。

## 实际转换与寿命

固定 `Core/Public/Containers/StringConv.h` 为 47426 B /
`38f1487d5f3f17d3a4c151e13eaae617f572e035ae0ee3da9cd055aad58ef20c`。
独立读取了实际 Get/Length、StringCast 定义和相邻契约：

- 1084 行给出 `auto Src = StringCast<ANSICHAR>(*Str)` 的同类用法。
- 1116-1126 行的模板返回 conversion 对象或兼容编码的 pointer wrapper；
  无需不存在的 FTCHARToANSI 类型。
- 762/772 行提供 Get/Length；Length 的文档明确不计 NUL。
- 1107-1112 行限定 ANSI/ASCII 转换政策，并要求源字符串活到结果对象析构之后。

提案采用命名的 `auto CarlaPatternAnsi`，不是临时 `.Get()` 指针。
FString 先构造，conversion 后构造，在同一 Setup scope 内执行 Get/Length、
publish 和原 messenger 注册；逆序析构符合该源寿命契约。
没有将 ANSI 改成 UTF8，没有新增 strlen。
State 接收单字节 ANSICHAR 的长度，复制最多 1023 B 并自行补 NUL；
1024 B 转为既有 TooLong 状态，不截断曝光。
空串和重复 setup 保留既有第一次发布语义。

相同原始 Debug.cpp 上分别用默认 git apply/check 应用 old/new artifact 后，
完整输出满足：

```text
old.replace(
  "FTCHARToANSI CarlaPatternAnsi(*CarlaStackTracePattern);",
  "auto CarlaPatternAnsi = StringCast<ANSICHAR>(*CarlaStackTracePattern);"
) == new
```

因此 callback body、State 并发算法、锁/输出/dispatch、Get/Length publication、
注册顺序及其余源码字节均未变。default-disabled tokens、default 0 和无条件
enabled #error 继续通过检查。

## Checker 与 Fixture

`check_callback_state_patch.py:195-228` 只允许两条固定原始路径，
逐祖先 O_NOFOLLOW、leaf O_NOFOLLOW/O_NONBLOCK，验证普通文件、精确大小/SHA
和读取前后 fd identity。`reviewed_copy()` 在临时应用前后重读两份原始输入及
UE HEAD，并比较内容和 identity；没有可变 source-root/执行命令 CLI。
它是有界稳定读取/末次漂移检查，没有宣称原子文件系统快照。

`source_files=1`、原 `source_bytes/source_sha256` 仍指唯一 patch target；
新增 `conversion_api_*` 仅描述额外只读 API 依据，原 JSON 字段/假值边界保留。
`standalone_setup()` 提取实际插入的 nonshipping 块，checker 比对完整 Setup
与原始函数加该块，注册前 publication 未改变。

新 fixture 没有 FTCHARToANSI typedef/class/macro，故不能遮蔽原错误。
它显式模拟 FString/TCHAR/ANSICHAR、StringCast、命令行和 log；
不编译完整 StringConv/Core/UE。ASCII-only conversion shim 与真实 header
定义/契约分别核对，不能用该 shim 证明真实 Unicode 转换或 allocator 行为。

scope probe 要求源/转换同时存活、Get/Length 各调用一次且 publication 已完成；
State 指针不得指向 conversion buffer。函数返回后检查 conversion 先于源析构，
再复用源存储，确认 State 仍保存首份原字节。所有 require 均在 NDEBUG 下有效。
注册 probe 不是 messenger/driver 执行证据，实际注册顺序另由源码 checker 约束。

## 本次实际运行

从精确 Git 导出六个 owned 文件及必要未改依赖到本审查工作区的临时子目录，
以便测试原有 `git show f89e6b3:<artifact>` 直接读取共享 Git objects。
没有 source-reader 替换、缓存 reader、测试逻辑改写或新 worktree。
`-S` 仅排除 ambient site packages，使用直接标准 unittest 入口：

```text
PYTHONDONTWRITEBYTECODE=1 python3 -B -S -m unittest -v \
  tests.test_carla_callback_setup_source \
  tests.test_carla_callback_state_patch \
  tests.test_carla_callback_state_native
Ran 27 tests in 7.032s
OK，0 skip
```

本次没有 setup 错误或测试修正。作者此前“23 项通过但 setupClass ERROR”的
组合运行仍是历史失败，不能追记为通过；本次才是最终 27 项直接组合证据。

本组合包含：

- 11 次 host GCC 调用：9 次成功、2 次旧精确 setup 块的预期编译失败。
  两次失败分别为 normal 与 no-exceptions/no-RTTI，均检查
  FTCHARToANSI 未声明，未生成可执行文件。
- 42 次 fixture 执行：setup 10 次边界/重复成功场景和 8 次错误 CLI，
  既有 State/callback 15 次成功场景、5 次故意 always-on/mutation 非零拒绝、
  4 次错误 CLI。预期拒绝不是 UE 编译或运行成功。
- 2 次既有 nm/readelf 检查仅针对本次 host fixture；
  3 次 Python CLI 参数拒绝。Git 对象读取/apply 是另行静态操作，
  没有计入 native 场景或真实 UE 工具。

编译均保留既有 NDEBUG/always-on 断言及两配置；
原 native helper 的最多 2 affinity CPU、AS 1 GiB、core 0、
compile wall/CPU/file 45s/35s/64 MiB、run 10s/5s/4 MiB 和更紧继承值保持。
没有 limit 放宽或 TSAN 运行。

额外独立 audit 再应用 old/new artifact，核对完整输出与提取块 identity；
`git diff --check e0cac723^ e0cac723` 和本报告 staged whitespace 检查通过。
没有重复 466 项兼容套件或以旧资源测试冒充本次验证。

## 冻结身份与限制

验证后 export 与提交匹配：

| 输入/输出 | Bytes | SHA256 |
| --- | ---: | --- |
| B artifact | 7073 | `28440873d4df990079682e5f5e207d61a0bb22bd367b8fc7bb60d5989bff9540` |
| checker | 16174 | `310fddcf469fddeb4ccf2f04a89287512ff5f735902e09e860bd114ff528f8c0` |
| old treated Debug.cpp | 172268 | `2f88db81da10bcee141be23183de4ddccc0dc4d4bb038b6daf24f98001ff233f` |
| new treated Debug.cpp | 172283 | `7c2a6f3946fe5e2a1aee5ca85dd429ca3b483dd96df896c4186255cfbf818e2b` |
| setup block | 664 | `8196a8b5609726e90aeb2b1ec1c315aa505110b349a144d6b2992be6a9dad7b9` |

State、resource checker/overlay、W/V/G/H/owner、A/H checker/artifact 均与
`f89e6b3` 完整字节相同。只读 ORIGINAL 仅为 Debug.cpp 和 StringConv.h，
合计 217236 B；包括标准测试和末次核对的重复读取约 2.27 MB。
没有读取 Pipeline 或额外引擎源码、扫描树/构建产物、PCH/object/binary rehash。
旧新 artifact 只写入临时 selected 副本，ORIGINAL 的内容和 identity 保持。

仅新增此中文报告；未改作者/root/E5/T7/catalog/used snapshot、原 receipt、
diagnostic registry 或资源实现。没有 Docker/socket/网络/安装/系统配置、
UE compiler/preprocessor/UBT、生成目标、driver/runtime/GPU 执行。

这关闭的是本次修复的源码与 CPU 组合输入缺口，不证明实际 UE translation unit
已通过。完整 StringConv/ABI/target-wide 宏、实际 callback/log/allocator sink、
设备注册行为和最终 cohort 的编译/链接仍待验收。
提案保持 UNAPPLIED/UNBUILT、default-off，bridge NOT_IMPLEMENTED，
profile/runtime/GPU/CARLA/product 为 false，TSAN NOT_RUN。
