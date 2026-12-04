"""Exact temporarily patched UE fragments with explicitly limited CPU shims."""

import hashlib
import importlib.util
import re
import tempfile
from pathlib import Path
import unittest

from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command
from tests.test_carla_ue_compute_context import CHECK, FIXTURE, INCLUDE, snapshot_declarations

PIPELINE = CHECK.PREFIX + "Private/VulkanPipeline.cpp"
PUBLIC = CHECK.PREFIX + "Public/VulkanDynamicRHI.h"
RHI = CHECK.PREFIX + "Private/VulkanRHI.cpp"


def raw_function(text, signature):
    if text.count(signature) != 1:
        raise AssertionError(f"fragment signature not unique: {signature}")
    start = text.index(signature)
    opening = text.index("{", start)
    depth = 0
    pattern = r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]'
    for match in re.finditer(pattern, text[opening:], re.S):
        if match.group() == "{":
            depth += 1
        elif match.group() == "}":
            depth -= 1
            if not depth:
                return text[start:opening + match.end()]
    raise AssertionError("unterminated source fragment")


SHIMS = r'''
#include <map>
#include <string>
#define TEXT(x) x
#define ANSI_TO_TCHAR(x) x
#define VULKAN_CPU_ALLOCATOR nullptr
#define UE_LOG(...) ((void)0)
#define QUICK_SCOPE_CYCLE_COUNTER(...) ((void)0)
#define LLM_SCOPE_VULKAN(...) ((void)0)
using uint64 = unsigned long long;
using uint32 = unsigned;
using int32 = int;
static bool mixed = false, diagnostics = false, serialized = false;
static std::atomic<int> wrapper_locks{0};
static int history_returns = 0, module_guards = 0, cache_guards = 0;
struct FString {
  std::string value;
  FString() = default;
  FString(const char* text) : value(text) {}
  template<class... T> static FString Printf(const char*, T...) { return FString("shim"); }
  bool IsEmpty() const { return value.empty(); }
  const char* operator*() const { return value.c_str(); }
  FString& operator+=(const FString& other) { value += other.value; return *this; }
};
static FString operator+(const FString& a, const char* b) { return FString((a.value+b).c_str()); }
static FString operator/(const FString& a, const FString& b) { return FString((a.value+b.value).c_str()); }
struct FCriticalSection { std::mutex mutex; };
struct FScopeLock {
  std::lock_guard<std::mutex> lock;
  explicit FScopeLock(FCriticalSection* mutex) : lock(mutex->mutex) { ++wrapper_locks; }
  ~FScopeLock() { --wrapper_locks; }
};
struct FPlatformAtomics {
  static int InterlockedCompareExchange(volatile int* p, int replacement, int compare) {
    const int old = *p; if (old == compare) *p = replacement; return old;
  }
};
struct FPlatformTime {
  static uint64 Cycles64() { return 1; }
  static double Seconds() { return 0; }
};
struct FPlatformTLS { static uint32 GetCurrentThreadId() { return 1; } };
struct IFileManager {
  static IFileManager& Get() { static IFileManager value; return value; }
  void MakeDirectory(const char*, bool) {}
};
struct FFileHelper { static bool SaveStringToFile(const FString&, const char*) { return true; } };
namespace CarlaDriverSerialization { static bool Enabled() { return false; } }
namespace CarlaCacheLifecycle {
  template<class... T> static void Record(T...) {}
}
namespace VulkanRHI {
static VkResult vkCreateComputePipelines(VkDevice d, VkPipelineCache c, uint32 count,
    const VkComputePipelineCreateInfo* info, const VkAllocationCallbacks* allocator,
    VkPipeline* out) {
  check(count == 1 && allocator == nullptr, "exact count/allocator");
  check(module_guards == 1 && cache_guards == 1, "caller guards survive execution");
  return fake_full_body(d, c, *info, out);
}
}
namespace CarlaPipelineHistory {
static FCriticalSection GraphicsCreateLock;
static bool SerializeMixedPipelines() { return mixed; }
static bool Enabled() { return diagnostics; }
static VkPipelineCache SubmittedCache(VkPipelineCache original) { return original; }
static FString Directory() { return FString("cpu"); }
static FString TaskContextSummary() { return FString(); }
static FString AllocatorSummary(const VkAllocationCallbacks*) { return FString(); }
template<class... T> static void Record(T...) { ++history_returns; }
}
struct WrappedObserver : Observe {
  void after_backend_commit(bool fallback) noexcept override {
    check(wrapper_locks == 0, "wrapper lock acquired before handoff");
    Observe::after_backend_commit(fallback);
  }
};
struct FVulkanComputeShader { uint64 GetShaderKey() const { return 42; } };
using FRHIComputeShader = FVulkanComputeShader;
static FVulkanComputeShader* ResourceCast(FRHIComputeShader* shader) { return shader; }
struct FVulkanComputePipeline { VkPipeline Pipeline = VK_NULL_HANDLE; };
static carla_owner::Gate* active_gate = nullptr;
struct FComputePipelineStateRHIRef {
  FVulkanComputePipeline* pointer;
  FComputePipelineStateRHIRef(FVulkanComputePipeline* p) : pointer(p) {
    check(active_gate->snapshot().active == 1, "return reference construction protected");
  }
  FComputePipelineStateRHIRef(const FComputePipelineStateRHIRef& other) : pointer(other.pointer) {
    check(active_gate->snapshot().active == 1, "return copy protected");
  }
};
struct ComputeMap {
  std::map<uint64, FVulkanComputePipeline*> entries;
  FVulkanComputePipeline** Find(uint64 key) {
    auto it = entries.find(key); return it == entries.end() ? nullptr : &it->second;
  }
  FVulkanComputePipeline*& FindOrAdd(uint64 key) { return entries[key]; }
};
enum { SLT_ReadOnly, SLT_Write };
struct FRWScopeLock {
  std::lock_guard<std::mutex> lock;
  FRWScopeLock(std::mutex& mutex, int) : lock(mutex) {
    check(!record->context->on_worker_thread(), "manager guard stays caller");
  }
};
struct FCommandLine { static const char* Get() { return ""; } };
struct FParse { static bool Param(const char*, const char*) { return serialized; } };
struct FVulkanPipelineStateCacheManager;
struct FakeDevice {
  FVulkanPipelineStateCacheManager* PipelineStateCache;
  FVulkanPipelineStateCacheManager* GetPipelineStateCache() { return PipelineStateCache; }
  VkDevice GetInstanceHandle() { return &device; }
};
struct FVulkanPipelineStateCacheManager {
  FakeDevice* Device;
  ComputeMap ComputePipelineEntries;
  std::mutex ComputePipelineLock;
  double HitchTime = 1;
  FVulkanComputePipeline product;
  FVulkanComputePipeline* RHICreateComputePipelineState(FRHIComputeShader*, Context::Call&);
  FVulkanComputePipeline* GetOrCreateComputePipeline(FVulkanComputeShader*, Context::Call&);
  FVulkanComputePipeline* CreateComputePipelineFromShader(FVulkanComputeShader*, Context::Call&);
};
struct FVulkanDynamicRHI {
  carla_owner::Gate CarlaOwnerGate{1};
  const carla_owner::Producer CarlaComputeProducer = CarlaOwnerGate.register_producer();
  WrappedObserver observer;
  std::unique_ptr<Context> CarlaComputeContext{new Context(&observer)};
  FakeDevice* Device;
  FComputePipelineStateRHIRef RHICreateComputePipelineState(FRHIComputeShader*);
};
struct CallerGuard {
  int& count;
  std::thread::id caller = std::this_thread::get_id();
  explicit CallerGuard(int& value) : count(value) { ++count; }
  ~CallerGuard() {
    check(caller == std::this_thread::get_id() && active_gate->snapshot().active == 1,
          "caller guard cleanup before outer token release"); --count;
  }
};
struct FScopedPipelineCache {
  CallerGuard guard{cache_guards};
  VkPipelineCache Get() { return &cache; }
};
#define check(x) check((x), "actual UE check")
'''


class UeComputeSourceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE:
            raise AssertionError("bounded native support required")
        cls.original, cls.before = CHECK.read_sources(CHECK.ORIGINAL)
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-h-extracted-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.declarations = cls.directory / "declarations"
        snapshot_declarations(cls.declarations)
        for name, text in cls.original.items():
            target = cls.directory / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        CHECK.git(cls.directory, "apply", str(CHECK.PATCH))
        cls.patched = {name: (cls.directory / name).read_text() for name in cls.original}
        CHECK.check_hooks(cls.original, cls.patched)
        cls.enabled = {
            name: CHECK.adapter_branch(CHECK.adapter_branch(text, True), True, CHECK.WORKER_MACRO)
            for name, text in cls.patched.items()
        }
        cls.source = cls.make_source()
        cls.binary = cls.build("actual_fragments", cls.source)

    @classmethod
    def tearDownClass(cls):
        text, after = CHECK.read_sources(CHECK.ORIGINAL)
        if text != cls.original or after != cls.before:
            raise AssertionError("ORIGINAL source drift")

    @classmethod
    def make_source(cls):
        pipeline_text = cls.enabled[PIPELINE]
        body = raw_function(pipeline_text, "\tVkResult CreateComputePipelineBody(")
        wrapper = raw_function(pipeline_text, "\tVkResult CreateComputePipeline(VkDevice Device,")
        functions = "\n".join(raw_function(pipeline_text, signature) for signature in (
            "FVulkanComputePipeline* FVulkanPipelineStateCacheManager::RHICreateComputePipelineState(",
            "FComputePipelineStateRHIRef FVulkanDynamicRHI::RHICreateComputePipelineState(",
            "FVulkanComputePipeline* FVulkanPipelineStateCacheManager::GetOrCreateComputePipeline(",
        ))
        create = raw_function(pipeline_text,
                             "FVulkanComputePipeline* FVulkanPipelineStateCacheManager::CreateComputePipelineFromShader(")
        start = create.index("\t\tResult = CarlaPipelineHistory::CreateComputePipeline(")
        end = create.index("// Capture", start) if "// Capture" in create[start:] else create.index(
            "#if !UE_BUILD_SHIPPING", start)
        call = create[start:end]
        return (
            '#define main canonical_fixture_main\n#include "' + str(FIXTURE) +
            '"\n#undef main\n' + SHIMS +
            "\nnamespace CarlaPipelineHistory {\n" + body + "\n" + wrapper + "\n}\n" +
            functions + """
FVulkanComputePipeline* FVulkanPipelineStateCacheManager::CreateComputePipelineFromShader(
    FVulkanComputeShader*, Context::Call& CarlaCall) {
  CallerGuard module_guard(module_guards);
  FScopedPipelineCache PipelineCacheShared;
  auto PipelineInfo = record->input->info;
  record->expected_original = &PipelineInfo;
  auto* Pipeline = &product;
  VkResult Result;
  const uint64 HistoryCall = 1;
""" + call + """
  (void)Result;
  return Pipeline;
}
#undef check
int main(int argc, char** argv) {
  const bool loss = argc == 2 && std::strcmp(argv[1], "loss") == 0;
  const bool null = argc == 2 && std::strcmp(argv[1], "null") == 0;
  for (int route = 0; route != 2; ++route) {
    for (int serial = 0; serial != 2; ++serial) {
      for (int diagnostic = 0; diagnostic != 2; ++diagnostic) {
        FVulkanDynamicRHI rhi;
        FVulkanPipelineStateCacheManager manager;
        FakeDevice owner{&manager};
        rhi.Device = &owner; manager.Device = &owner;
        active_gate = &rhi.CarlaOwnerGate;
        if (route) rhi.CarlaComputeContext->disable();
        Input input;
        Record state;
        state.context = rhi.CarlaComputeContext.get(); state.input = &input;
        state.original = route; state.worker = !route;
        if (loss) state.status = VK_ERROR_DEVICE_LOST;
        if (null) state.output = VK_NULL_HANDLE;
        record = &state;
        serialized = serial; mixed = diagnostic; diagnostics = diagnostic;
        FVulkanComputeShader shader;
        auto first = rhi.RHICreateComputePipelineState(&shader);
        check(first.pointer == &manager.product && first.pointer->Pipeline == &pipeline, "actual publication");
        auto hit = rhi.RHICreateComputePipelineState(&shader);
        check(hit.pointer == first.pointer && state.calls == 1 && rhi.observer.commits == 1,
              "cache hit completes fresh permit without backend");
        check(module_guards == 0 && cache_guards == 0 && wrapper_locks == 0, "caller guard cleanup");
        check(active_gate->snapshot().active == 0 && !active_gate->snapshot().abandoned,
              "one finish with return and local cleanup complete");
        auto retirement = rhi.CarlaComputeContext->shutdown_and_retire(*active_gate);
        cleanup(retirement, *rhi.CarlaComputeContext);
      }
    }
  }
  check(history_returns == 8, "actual caller driver result record once");
  std::puts("UE_SELECTED_COMPUTE_CPU_PASS");
  return 0;
}
""")

    @classmethod
    def build(cls, name, text):
        source = cls.directory / (name + ".cpp")
        source.write_text(text)
        binary = cls.directory / name
        run = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti", "-fno-elide-constructors",
            "-I", str(INCLUDE), "-I", str(cls.declarations), str(source), "-o", str(binary),
        ], compile=True)
        if run.returncode or run.stdout or run.stderr:
            raise AssertionError("selected fragment compile failed:\n" + run.stdout + run.stderr)
        return binary

    def test_exact_full_wrapper_and_outer_manager_branches_with_same_canonical_glue(self):
        run = native_command([str(self.binary)])
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertEqual("UE_SELECTED_COMPUTE_CPU_PASS\n", run.stdout)

    def test_actual_loss_and_success_null_containment_never_emit_pass(self):
        for scenario in ("loss", "null"):
            run = native_command([str(self.binary), scenario])
            self.assertNotEqual(0, run.returncode)
            self.assertNotIn("PASS", run.stdout)

    def test_wrapper_lock_before_handoff_mutation_fails_actual_native_code(self):
        old = "\t\tauto Report = CarlaCall.invoke("
        self.assertEqual(1, self.source.count(old))
        binary = self.build("wrong_lock", self.source.replace(
            old, "\t\tFScopeLock Bad(&CarlaPipelineHistory::GraphicsCreateLock);\n" + old))
        run = native_command([str(binary)])
        self.assertNotEqual(0, run.returncode)
        self.assertIn("wrapper lock acquired before handoff", run.stderr)
        self.assertNotIn("PASS", run.stdout)

    def test_missing_permit_propagation_fails_actual_fragment_compilation(self):
        old = "GetOrCreateComputePipeline(ComputeShader, CarlaCall)"
        self.assertEqual(1, self.source.count(old))
        source = self.directory / "missing_permit.cpp"
        source.write_text(self.source.replace(old, "GetOrCreateComputePipeline(ComputeShader)"))
        run = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti",
            "-I", str(INCLUDE), "-I", str(self.declarations), "-c", str(source),
            "-o", str(self.directory / "missing_permit.o"),
        ], compile=True)
        self.assertNotEqual(0, run.returncode)
        self.assertIn("no matching function", run.stderr)

    def test_wiring_mutations_are_rejected(self):
        mutations = (
            (PIPELINE, "carla_ue::ComputeContext::Call CarlaCall(*CarlaComputeContext, CarlaToken);", ""),
            (PIPELINE, "CreateComputePipelineFromShader(ComputeShader, CarlaCall);",
             "CreateComputePipelineFromShader(ComputeShader);"),
            (PIPELINE, "&Pipeline->Pipeline, CarlaCall);", "&Pipeline->Pipeline);"),
            (PIPELINE, "if (!carla_ue::ComputeContext::enter_body(&CreateComputePipelineBody)) { std::abort(); }", ""),
            (PIPELINE, "auto Report = CarlaCall.invoke(", "FScopeLock Bad(&GraphicsCreateLock);\n\t\tauto Report = CarlaCall.invoke("),
            (RHI, "CarlaComputeContext->shutdown_and_retire(CarlaOwnerGate)", "CarlaOwnerGate.retire()"),
            (PUBLIC, "#error CARLA compute service cannot be enabled:", "// removed compile stop:"),
            (PUBLIC, "#define CARLA_VULKAN_COMPUTE_SERVICE 0", "#define CARLA_VULKAN_COMPUTE_SERVICE 1"),
        )
        for path, old, new in mutations:
            with self.subTest(old=old):
                self.assertIn(old, self.patched[path])
                changed = dict(self.patched)
                changed[path] = changed[path].replace(old, new, 1)
                with self.assertRaises(CHECK.CheckError):
                    CHECK.check_hooks(self.original, changed)

    def test_enabled_guard_is_unconditional_host_compile_error(self):
        public = self.patched[PUBLIC]
        start = public.index("#ifndef CARLA_VULKAN_COMPUTE_SERVICE")
        end = public.index("class FVulkanFramebuffer;", start)
        source = self.directory / "enabled_stop.cpp"
        source.write_text("#define CARLA_VULKAN_COMPUTE_SERVICE 1\n" + public[start:end])
        run = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti", "-fno-elide-constructors",
            "-c", str(source), "-o", str(self.directory / "stop.o"),
        ], compile=True)
        self.assertNotEqual(0, run.returncode)
        self.assertIn("CARLA compute service cannot be enabled:", run.stderr)

    def test_committed_parent_callback_and_h_patches_compose_in_default_apply(self):
        def load(name, file):
            spec = importlib.util.spec_from_file_location(name, INCLUDE / file)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        parent = load("h_parent_composition", "check_parent_admission_patch.py")
        callback = load("h_callback_composition", "check_callback_state_patch.py")
        other_sources = {}
        other_before = {}
        identities = dict(parent.IDENTITIES)
        identities[callback.RELATIVE] = (callback.SIZE, callback.SHA256)
        for name, (size, digest) in identities.items():
            data, identity = CHECK.read_source(CHECK.ORIGINAL / name)
            self.assertEqual((size, digest), (len(data), hashlib.sha256(data).hexdigest()))
            other_sources[name] = data
            other_before[name] = identity
        combined = dict(other_sources)
        combined.update({name: text.encode() for name, text in self.original.items()})
        results = []
        for index, patches in enumerate(((parent.PATCH, callback.PATCH, CHECK.PATCH),
                                         (CHECK.PATCH, callback.PATCH, parent.PATCH))):
            selected = self.directory / f"compose-{index}"
            for name, data in combined.items():
                target = selected / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            for patch in patches:
                CHECK.git(selected, "apply", "--check", str(patch))
                CHECK.git(selected, "apply", str(patch))
            results.append({name: (selected / name).read_bytes() for name in combined})
        self.assertEqual(results[0], results[1])
        parent.check_hooks(
            {name: other_sources[name].decode() for name in parent.IDENTITIES},
            {name: results[0][name].decode() for name in parent.IDENTITIES})
        CHECK.check_hooks(self.original,
                          {name: results[0][name].decode() for name in self.original})
        for name, identity in other_before.items():
            data, after = CHECK.read_source(CHECK.ORIGINAL / name)
            self.assertEqual((other_sources[name], identity), (data, after))


if __name__ == "__main__":
    unittest.main()
