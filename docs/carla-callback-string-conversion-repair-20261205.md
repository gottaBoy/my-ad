# Callback 字符串转换：T5 窄修正候选

日期：2026-12-05，本机 DGX Spark，实际工作目录
`/home/my/orca/workspaces/my-ad/carla-ue-compute-context`。
沿用 `f89e6b35386dec3d04bb34625f10df0463ff70b2`，没有 merge main。
资源实现保持原字节。本次只改 callback checker/artifact、必要的 setup 测试和本说明。

协调者报告的真实 E5 错误是 VulkanDebug.cpp:251 的未知类型 FTCHARToANSI，
UBT/task/container exit 6、无 OOM；这与已独立修正的 first-include 诊断不同。
本 worker 没有重跑 UE 构建，也没有修改 E5 固定输入、快照、receipt 或清理过程。

## 改了什么

实际提案只有这一行改变：

```cpp
auto CarlaPatternAnsi = StringCast<ANSICHAR>(*CarlaStackTracePattern);
```

原来是不存在的 `FTCHARToANSI CarlaPatternAnsi(...)`。
命名的 conversion 对象与源 FString 保留在原 scope，先创建 FString、再创建
conversion，直到 callback 注册之后才逆序析构。原来的
`publish_pattern(CarlaPatternAnsi.Get(), CarlaPatternAnsi.Length())` 不变：
输出 ANSICHAR 为单字节，Length 不含 NUL，1023 B 可接受、1024 B 明确 TooLong。
不改成 UTF8、不借用临时对象的指针、不新增 strlen，不改 State、锁或 driver dispatch。

依据是固定 Core/Public/Containers/StringConv.h：
:1084 有同样的 `auto Src = StringCast<ANSICHAR>(*Str)` 用法；
:1117 定义 `StringCast(const From* Str)`；
:762/772 提供 Get/Length，Length 的文档明确排除 NUL；
:1107-1112 说明 ANSI/ASCII 范围及源对象必须活到 conversion 析构之后。
没有承诺非 ASCII 字符可无损转换，也没有按 clang 建议改成 FTCHARToUTF8。

checker 对 Debug.cpp 和这一个新增 Core 依赖均使用固定路径、逐目录
O_NOFOLLOW、普通文件/精确大小/SHA、读取前后 inode/mtime/ctime 检查；
临时应用前后再核对两份原始输入，拒绝任意额外路径。CLI 继续没有可配置 source root。
`conversion_api_*` 输出明确标识只读 API 依赖，`source_files=1` 仍指唯一 patch target。

## 新测试为什么能发现这个问题

以前的 native 测试只编译 callback body，没有编译 Setup 的转换块。
新增 `test_carla_callback_setup_source.py` 从实际临时应用后的源码提取整个插入块，
交给 `carla_callback_setup_fixture.cpp` 编译；后者只暴露支持的 StringCast 模板签名，
没有 FTCHARToANSI typedef、class 或宏。fixture 使用原 canonical State，
没有复制 publication 实现。

测试也把 `f89e6b3` 的原 B artifact 用默认 git apply 应用到同一份源副本：
旧的精确块在两配置都因 FTCHARToANSI 未声明而编译失败；修正块在两配置编译并执行。
独立比较完整 old/new treated Debug.cpp，只有上述一行替换，其他字节相同。
默认关闭 token 与原始 Debug.cpp 相同，enabled 无条件 `#error` 保留。

执行 empty、normal、1023-byte limit、1024-byte overlimit 和重复 setup。
注册位置的 probe 要求源与 conversion 同时存活、Get/Length 各调用一次、State
已发布或已明确 TooLong；State 的指针必须不同于 conversion buffer。
退出后检查 conversion 先于源析构，源/转换 buffer 消失后 State 仍保留原字节；
重复 setup 不可改写第一次发布。TooLong 只记原来的一条 warning。
两配置合计 10 次成功场景和 8 次错误 CLI 拒绝，无 skip。

FString/TCHAR/ANSICHAR、StringCast conversion、命令行解析和 UE_LOG 都是窄 host shim。
TCHAR 使用本机 wchar_t，测试只提供 ASCII 输入，不能证明真实 Unicode 转换、
allocator/log sink 或实际 messenger/driver 注册。注册是放在同一 scope 的 probe；
实际源码中的 publication-before-registration 顺序仍由 checker 核对。
没有编译完整 StringConv.h、Core 或 UE translation unit。

## 实际命令与结果

所有 native 编译使用既有 BUILD_FLAGS：
`-std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread`；
新 fixture 加 `-fno-elide-constructors`，第二配置加
`-fno-exceptions -fno-rtti`，旧块的预期失败编译用相同 flags。
保留最多 2 affinity CPU、AS 1 GiB、core 0；
compile wall/CPU/file 45s/35s/64 MiB，run 10s/5s/4 MiB，继承更紧限制。

```text
python3 -B -m unittest -v tests.test_carla_callback_setup_source \
  tests.test_carla_callback_state_patch tests.test_carla_callback_state_native
  FAILED，Ran 23 tests in 6.059s，0 skipped
  既有/相邻 23 方法全部通过；新 setup setUpClass 编译 ERROR
python3 -B -m unittest -v tests.test_carla_callback_setup_source
  修正 fixture 后：Ran 4 tests in 1.593s，OK，0 skipped
  包括两次旧块预期编译失败、两次新块成功编译、18 次有界执行
python3 -B scripts/carla/check_callback_state_patch.py
  CALLBACK_STATE_PATCH_CHECK_PASS，UNBUILT，全部 runtime/profile flags false
git diff --check
git diff --cached --check
  PASS，默认规则，没有 whitespace 排除或策略修改
```

首次失败是 fixture 写了 `wchar_t >= 0`，本机 unsigned wchar_t 在 Werror 下拒绝；
改为先转 uint32 再检查 ASCII 上界，未加 warning suppression，生产提案不变。
没有把那次失败记作 27 项组合通过，也没有重复运行已通过的相邻 23 项。

## 冻结身份

两个 ORIGINAL 只读输入共 217236 B，未扫描其他引擎文件：

| 输入或输出 | Bytes | SHA256 |
| --- | ---: | --- |
| ORIGINAL VulkanDebug.cpp | 169810 | `e3f74ff5c5d132e396b7ec822bea0482fe0bf00b8b657e9373c2fe0a378fd254` |
| ORIGINAL StringConv.h | 47426 | `38f1487d5f3f17d3a4c151e13eaae617f572e035ae0ee3da9cd055aad58ef20c` |
| 新 B artifact | 7073 | `28440873d4df990079682e5f5e207d61a0bb22bd367b8fc7bb60d5989bff9540` |
| callback checker | 16174 | `310fddcf469fddeb4ccf2f04a89287512ff5f735902e09e860bd114ff528f8c0` |
| treated Debug.cpp | 172283 | `7c2a6f3946fe5e2a1aee5ca85dd429ca3b483dd96df896c4186255cfbf818e2b` |
| 旧 treated Debug.cpp | 172268 | `2f88db81da10bcee141be23183de4ddccc0dc4d4bb038b6daf24f98001ff233f` |
| 实际提取 setup 块 | 664 | `8196a8b5609726e90aeb2b1ec1c315aa505110b349a144d6b2992be6a9dad7b9` |

旧 B artifact SHA 为
`b0363e10c067414eb6bccfd64b204434ff20b4e9ec97e1bdb77c4cc14e425d8d`。
新 fixture SHA 为 `a83277543b386c949956bc7c04ccbf7eb315dfd28ba79a01beea3b58687aca9f`，
新 source test SHA 为 `da8d182a9f017818cb8a35e7df5edf87b9384e4afcb57af3574292733b3bc1b8`，
相邻 patch test SHA 为 `6a6aa7950b45ce1f9d9da4f6244a3f35aee003a6b2cbe9d225fc670bf2916c20`。

UE HEAD 仍为 `5502950e1644fc3863fbd7274150d36c7ff3523c`。
没有读取/替换故意 dirty 的 Pipeline，没有改 W/V/G/H/AH、resource 提交、
E1/E2/E3/T7、catalog、Makefile、root TODO 或 diagnostic registry。
默认 git apply/check 仅验证 ORIGINAL，真正 apply 只写 selected 临时副本。
未执行 UE compiler/preprocessor/UBT、Docker、GPU、网络/安装或系统修改。

此项只是 T5 修正候选。仍需独立审查、重新冻结新 cohort/catalog，并实际编译及最终
链接同一版输入；旧 E5 不能认证新代码，T5 不因 CPU 修正关闭。
ORIGINAL UNAPPLIED、完整 UE UNBUILT、bridge NOT_IMPLEMENTED，
profile/runtime/GPU/CARLA/product 全 false，TSAN NOT_RUN。
