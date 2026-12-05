"""Fixed-root, read-only applicability/shape checks, never a UE build."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = Path("/home/my/workspace/autodrive/my-ad/third_party/unreal-engine")
RELATIVE = "Engine/Source/Runtime/VulkanRHI/Private/VulkanDebug.cpp"
PATCH = ROOT / "scripts/carla/patches/ue-vulkan-debug-callback-state.patch"
SIZE = 169810
SHA256 = "e3f74ff5c5d132e396b7ec822bea0482fe0bf00b8b657e9373c2fe0a378fd254"
CONVERSION_RELATIVE = "Engine/Source/Runtime/Core/Public/Containers/StringConv.h"
CONVERSION_SIZE = 47426
CONVERSION_SHA256 = "38f1487d5f3f17d3a4c151e13eaae617f572e035ae0ee3da9cd055aad58ef20c"
UE_HEAD = "5502950e1644fc3863fbd7274150d36c7ff3523c"
MACRO = "CARLA_VULKAN_DEBUG_CALLBACK_STATE"
ENV = {"PATH": os.defpath, "LANG": "C", "LC_ALL": "C", "TZ": "UTC"}
CALLBACK = "static VKAPI_ATTR VkBool32 VKAPI_CALL DebugUtilsCallback("
SETUP = "void FVulkanDynamicRHI::SetupDebugLayerCallback()"


class CheckError(ValueError):
    pass


def require(value, message):
    if not value:
        raise CheckError(message)


def tokens(text):
    # Preserve literals before removing comments. A bounded lexer, not UE's
    # effective preprocessor or a C++ semantic/lock-order checker.
    pieces = re.findall(
        r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*.*?\*/|'
        r"[A-Za-z_]\w*|\d+|->|::|&&|\|\||!=|==|<=|>=|[^\s]",
        text, re.S)
    return [piece for piece in pieces if not piece.startswith(("//", "/*"))]


def select(text, enabled):
    text = text.replace(f"#ifndef {MACRO}\n#define {MACRO} 0\n#endif\n", "")
    stack, output, active = [], [], True
    for line in text.splitlines(keepends=True):
        directive = re.match(r"\s*#\s*(if|ifdef|ifndef|else|elif|endif)\b(.*)", line)
        if directive:
            kind, argument = directive.groups()
            if kind in ("if", "ifdef", "ifndef"):
                ours = kind == "if" and argument.strip() == MACRO
                stack.append((active, ours))
                if ours:
                    active = active and enabled
                    continue
            elif kind in ("else", "elif"):
                require(stack, "unbalanced conditional")
                parent, ours = stack[-1]
                if ours:
                    require(kind == "else", "unsupported callback elif")
                    active = parent and not enabled
                    continue
            else:
                require(stack, "unbalanced endif")
                parent, ours = stack.pop()
                if ours:
                    active = parent
                    continue
        if active:
            output.append(line)
    require(not stack, "unclosed conditional")
    return "".join(output)


def callback(text):
    require(text.count(CALLBACK) == 1 and text.count(SETUP) == 1,
            "reviewed callback/setup boundary changed")
    return text[text.index(CALLBACK):text.index(SETUP)].rstrip()


def compact(text):
    return " ".join(tokens(text))


def check_hooks(original, patched):
    require(tokens(select(patched, False)) == tokens(original),
            "default-disabled source token sequence changed")
    require(patched.count(f"#define {MACRO} 0") == 1, "default-off macro missing")
    require(patched.count(
        "#error CARLA callback state cannot be enabled: callback sinks, build/include and owner prerequisites are unproven"
    ) == 1, "unconditional enabled-branch compile stop missing")
    require(patched.count('#include "carla_vulkan_debug_callback_state.h"') == 1,
            "canonical header hookup missing")
    require(len(re.findall(rf"^#if {MACRO}$", patched, re.M)) == 4,
            "unexpected callback-specific guarded edit")
    prelude = f"""
        #if {MACRO}
        #error CARLA callback state cannot be enabled: callback sinks, build/include and owner prerequisites are unproven
        #include "carla_vulkan_debug_callback_state.h"
        static carla_callback::State CarlaDebugCallbackState{{}};
        static_assert(carla_callback::State::bucket_count == 5, "review callback buckets");
        #endif
    """
    require(compact(prelude) in compact(patched),
            "compile stop/state declaration must be directly in the enabled guard")
    enabled = select(patched, True)
    require(compact("static carla_callback::State CarlaDebugCallbackState{};") in compact(enabled),
            "namespace state constant initialization missing")
    body = callback(enabled)
    old = callback(original)
    # All severity/type ensures, early exclusions and null-ID behavior survive.
    require(tokens(body[:body.index("static_assert")]) ==
            tokens(old[:old.index("static TStaticArray")]),
            "callback prefix/early exclusions changed")
    decision = """
        static_assert((int32)EMsgBucket::Count == carla_callback::State::bucket_count, "bucket mismatch");
        const bool bUniqueMessages = GCVarUniqueValidationMessages->GetInt() != 0;
        const uint32 CRC = bUniqueMessages ? FCrc::StrCrc32(CallbackData->pMessageIdName) : 0;
        const bool bPrintMessage = CarlaDebugCallbackState.should_print((int32)MsgBucket, CRC, bUniqueMessages);
        if (bPrintMessage) {
            VULKAN_REPORT_LOG(TEXT("*** [%s:%s(%s)] %s"), Severity, Type,
                ANSI_TO_TCHAR(CallbackData->pMessageIdName), ANSI_TO_TCHAR(CallbackData->pMessage));
        }
    """
    require(compact(decision) in compact(body),
            "bounded claim must immediately precede the original output")
    diagnostic = """
        const char* CarlaStackTracePattern = CarlaDebugCallbackState.pattern();
        if (CarlaStackTracePattern && CarlaStackTracePattern[0] != '\\0' && CallbackData->pMessage
            && FCStringAnsi::Strstr(CallbackData->pMessage, CarlaStackTracePattern) != nullptr) {
            UE_LOG(LogVulkanRHI, Warning, TEXT("CARLA diagnostic: validation call site for %s"),
                ANSI_TO_TCHAR(CallbackData->pMessageIdName));
            FDebug::DumpStackTraceToLog(ELogVerbosity::Warning);
        }
    """
    require(compact(diagnostic) in compact(body),
            "immutable diagnostic snapshot/original stack output changed")
    require(all(word not in tokens(body) for word in (
        "SeenCodes", "TSet", "FString", "FParse", "FCommandLine", "Lock", "Unlock")),
        "callback retained mutable lazy state, parsing or a new lock")
    require(body.count("should_print(") == 1 and body.count(".pattern()") == 1,
            "callback decision/snapshot count differs")
    # Reject added code around the reviewed decision/diagnostic blocks.
    suffix = body[body.index("static_assert"):]
    require(tokens(suffix) == tokens(
        decision + "\n#if !UE_BUILD_SHIPPING\n{\n" + diagnostic +
        "\n}\n#endif\nreturn VK_FALSE;\n}"),
        "unreviewed callback code or lock scope added")
    setup = enabled[enabled.index(SETUP):enabled.index("void FVulkanDynamicRHI::RemoveDebugLayerCallback")]
    parse = setup.index("FParse::Value(")
    publish = setup.index("CarlaDebugCallbackState.publish_pattern(")
    install = setup.index("CreateInfo.pfnUserCallback = DebugUtilsCallback;")
    invoke = setup.index("(*CreateDebugUtilsMessengerEXT)(")
    require(parse < publish < install < invoke, "pattern preparation/publication moved after registration")
    require(setup.count("publish_pattern(") == 1, "pattern published repeatedly in setup")
    require(compact(
        "auto CarlaPatternAnsi = StringCast<ANSICHAR>(*CarlaStackTracePattern); "
        "const auto CarlaPatternResult = CarlaDebugCallbackState.publish_pattern(CarlaPatternAnsi.Get(), CarlaPatternAnsi.Length());"
    ) in compact(setup), "pattern byte length/conversion changed")
    require("PublishResult::TooLong" in setup and "stack option unavailable" in setup,
            "diagnostic overflow must be explicit")
    require(all(word not in tokens(setup) for word in ("Lock", "Unlock", "compare_exchange_strong")),
            "engine parsing must occur outside a state reservation")
    original_setup = original[
        original.index(SETUP):original.index("void FVulkanDynamicRHI::RemoveDebugLayerCallback")]
    preparation = """
        #if !UE_BUILD_SHIPPING
        FString CarlaStackTracePattern;
        FParse::Value(FCommandLine::Get(), TEXT("CarlaVulkanValidationStackTrace="), CarlaStackTracePattern);
        auto CarlaPatternAnsi = StringCast<ANSICHAR>(*CarlaStackTracePattern);
        const auto CarlaPatternResult = CarlaDebugCallbackState.publish_pattern(CarlaPatternAnsi.Get(), CarlaPatternAnsi.Length());
        if (CarlaPatternResult == carla_callback::PublishResult::TooLong) {
            UE_LOG(LogVulkanRHI, Warning, TEXT("CARLA diagnostic: validation stack pattern exceeds 1023 ANSI bytes; stack option unavailable"));
        }
        #endif
    """
    require(tokens(setup) == tokens(original_setup.replace(
        "VkDebugUtilsMessengerCreateInfoEXT CreateInfo;",
        preparation + "\nVkDebugUtilsMessengerCreateInfoEXT CreateInfo;", 1)),
        "unreviewed setup initialization or registration code added")
    require("class State" not in patched, "patch embeds a second state implementation")


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read_selected(relative):
    identities = {RELATIVE: (SIZE, SHA256),
                  CONVERSION_RELATIVE: (CONVERSION_SIZE, CONVERSION_SHA256)}
    require(relative in identities, "only fixed callback/conversion sources are authorized")
    size, digest = identities[relative]
    path = ORIGINAL / relative
    directory = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=directory)
            os.close(directory)
            directory = child
        descriptor = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=directory)
        try:
            before = os.fstat(descriptor)
            require(stat.S_ISREG(before.st_mode) and before.st_size == size,
                    "reviewed ordinary file size differs")
            data = bytearray()
            while len(data) <= size:
                block = os.read(descriptor, min(65536, size + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
            require(len(data) == size and hashlib.sha256(data).hexdigest() == digest,
                    "reviewed callback source SHA256 differs")
            require(identity(before) == identity(os.fstat(descriptor)),
                    "source changed while read")
            return bytes(data), identity(before)
        finally:
            os.close(descriptor)
    finally:
        os.close(directory)


def read_original():
    return read_selected(RELATIVE)


def check_conversion_api(source):
    require("auto Src = StringCast<ANSICHAR>(*Str);" in source,
            "reviewed StringCast usage documentation differs")
    require(compact(
        "template <typename To, int32 DefaultConversionSize = DEFAULT_STRING_CONVERSION_SIZE, typename From> "
        "FORCEINLINE auto StringCast(const From* Str)"
    ) in compact(source), "reviewed StringCast declaration differs")
    require(compact("FORCEINLINE const ToType* Get() const UE_LIFETIMEBOUND") in compact(source)
            and compact("FORCEINLINE int32 Length() const") in compact(source)
            and "The number of characters in the converted string, excluding any null terminator." in source,
            "reviewed conversion pointer/output-length API differs")
    require("The source string must not be modified or destroyed until after the result of this function"
            in source and "has been destroyed." in source,
            "reviewed conversion lifetime contract differs")
    require("StringCast<char> or StringCast<ANSICHAR> on a Unicode string" in source and
            "successfully convert Unicode characters which already lie in the ASCII range." in source,
            "reviewed ANSI/ASCII conversion policy differs")
    require("FTCHARToANSI" not in tokens(source), "unexpected unsupported conversion alias")


def git(root, *arguments):
    result = subprocess.run(["git", "-C", str(root), *arguments],
                            env=ENV, capture_output=True, text=True, timeout=10)
    require(result.returncode == 0, result.stderr.strip() or "git check failed")
    return result.stdout.strip()


@contextmanager
def reviewed_copy():
    original, before = read_original()
    conversion, conversion_before = read_selected(CONVERSION_RELATIVE)
    check_conversion_api(conversion.decode("utf-8"))
    require(git(ORIGINAL, "rev-parse", "HEAD") == UE_HEAD, "UE HEAD differs")
    patch = PATCH.read_text(encoding="utf-8")
    require(re.findall(r"^\+\+\+ b/(.+)$", patch, re.M) == [RELATIVE],
            "patch must touch exactly the reviewed callback source")
    git(ORIGINAL, "apply", "--check", str(PATCH))  # Read-only against ORIGINAL.
    try:
        with tempfile.TemporaryDirectory(prefix="carla-callback-hook-") as temporary:
            root = Path(temporary)
            target = root / RELATIVE
            target.parent.mkdir(parents=True)
            target.write_bytes(original)
            git(root, "apply", "--check", str(PATCH))
            git(root, "apply", str(PATCH))  # Only the selected-file temporary copy.
            patched = target.read_text(encoding="utf-8")
            check_hooks(original.decode("utf-8"), patched)
            yield original.decode("utf-8"), patched
    finally:
        after, after_identity = read_original()
        require(original == after and before == after_identity, "ORIGINAL drifted")
        conversion_after, conversion_identity = read_selected(CONVERSION_RELATIVE)
        require(conversion == conversion_after and conversion_before == conversion_identity,
                "conversion source drifted")
        require(git(ORIGINAL, "rev-parse", "HEAD") == UE_HEAD, "UE HEAD drifted")


def standalone_callback(patched):
    """Exact selected callback/macro; explicitly NOT a full UE translation unit."""
    enabled = select(patched, True)
    start = enabled.index("#if PLATFORM_ANDROID")
    end = enabled.index("extern TAutoConsoleVariable<int32> GValidationCvar;")
    return (
        "static carla_callback::State CarlaDebugCallbackState{};\n" +
        enabled[start:end] + "\n" + callback(enabled) + "\n")


def standalone_setup(patched):
    """Exact inserted setup block, not the remaining messenger/UE function."""
    enabled = select(patched, True)
    setup = enabled[enabled.index(SETUP):enabled.index("void FVulkanDynamicRHI::RemoveDebugLayerCallback")]
    start = setup.index("#if !UE_BUILD_SHIPPING")
    end = setup.index("\n#endif", start) + len("\n#endif")
    return setup[start:end] + "\n"


def verify():
    with reviewed_copy():
        pass
    return {
        "status": "CALLBACK_STATE_PATCH_CHECK_PASS", "source_files": 1,
        "source_bytes": SIZE, "source_sha256": SHA256, "ue_head": UE_HEAD,
        "conversion_api_source": CONVERSION_RELATIVE,
        "conversion_api_bytes": CONVERSION_SIZE, "conversion_api_sha256": CONVERSION_SHA256,
        "patch_applied_to_original": False, "full_ue_build": "UNBUILT",
        "header_include_hookup": "UNBUILT", "bridge": "NOT_IMPLEMENTED",
        "profile_enabled": False, "engine_integration": False,
        "gpu_runtime_tested": False, "carla_runtime_accepted": False,
        "fault_reproduced": False, "tsan": "NOT_RUN",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        result = verify()
    except (CheckError, OSError, UnicodeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"callback_state_patch: {error}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
