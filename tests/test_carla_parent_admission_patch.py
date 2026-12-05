"""Actual three-file proposal checks and narrowly selected fake UE compilation."""

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/carla/check_parent_admission_patch.py"
SPEC = importlib.util.spec_from_file_location("parent_patch", SCRIPT)
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


def function(text, signature):
    start = text.index(signature)
    body = text.index("{", start + len(signature))
    depth = 1
    end = body + 1
    while depth:
        depth += (text[end] == "{") - (text[end] == "}")
        end += 1
    return text[start:end]


SHIM = r'''
#include "carla_parent_admission.h"
#include <atomic>
#include <memory>
#include <string>
#include <utility>
#define FORCEINLINE inline
#define LLM_SCOPE(...)
#define TRACE_CPUPROFILER_EVENT_SCOPE_TEXT_CONDITIONAL(...)
#define PLATFORM_WINDOWS 0
#define check(x) carla_parent::detail::require(bool(x))
using uint64 = unsigned long long;
struct FString : std::string { using std::string::string; bool IsEmpty() const { return empty(); } };
struct FRHIComputeShader {};
struct Result { bool IsValid() const { return true; } };
using FComputePipelineStateRHIRef = std::shared_ptr<Result>;
int calls = 0, deleted = 0;
struct FDynamicRHI {
  virtual ~FDynamicRHI() { ++deleted; }
  virtual FComputePipelineStateRHIRef RHICreateComputePipelineState(FRHIComputeShader*) {
    ++calls; return std::make_shared<Result>();
  }
};
FDynamicRHI* GDynamicRHI = nullptr;
bool GUsingNullRHI = false;
carla_parent::Controller<FDynamicRHI> GCarlaRHIParents;
using FCarlaComputeParent = std::shared_ptr<carla_parent::Permit<FDynamicRHI>>;
enum class EPSOPrecacheResult { Active };
struct FPSOCompilationDebugData { FString PSOCompilationEventName; };
struct FGraphicsPipelineStateInitializer {
  bool bFromPSOFileCache = false, bPSOPrecache = false;
  enum class EPSOPrecacheCompileType { NormalPri };
  void SetPSOPrecacheCompileType(EPSOPrecacheCompileType) {}
};
struct FPSOPrecacheRequestID { enum class EType { Compute }; };
struct Event {};
using FGraphEventRef = Event*;
class FPSOPrecacheAsyncTask;
struct FPipelineStateAsync {
  virtual ~FPipelineStateAsync() = default;
  virtual bool IsCompute() const { return true; }
};
struct FComputePipelineState : FPipelineStateAsync {
  FRHIComputeShader* ComputeShader;
  FString Name;
  FComputePipelineStateRHIRef RHIPipeline;
  Event event;
  bool async;
  std::unique_ptr<FPSOPrecacheAsyncTask> pool;
  FComputePipelineState(FRHIComputeShader* shader, bool async) : ComputeShader(shader), async(async) {}
  FGraphEventRef GetCompletionEvent() { return async ? &event : nullptr; }
  void SetPrecompileTask(std::unique_ptr<FPSOPrecacheAsyncTask> task) { pool = std::move(task); }
  FPSOPrecacheAsyncTask* GetPrecompileTask() { return pool.get(); }
};
struct FPrecacheComputeInitializer {
  FRHIComputeShader* shader;
  FString name;
};
struct Precache {
  void PrecacheFinished(const FPrecacheComputeInitializer&, bool) {}
  void MarkPSOAsUsed(const FPrecacheComputeInitializer&) {}
};
Precache precache;
Precache* GPrecacheComputePipelineCache = &precache;
struct FPlatformTime { static uint64 Cycles64() { return 1; } };
bool IsPrecachedPSO(const FGraphicsPipelineStateInitializer&) { return false; }
void CheckAndUpdateHitchCountStat(FPSOPrecacheRequestID::EType, bool,
  const FPSOCompilationDebugData&, uint64, EPSOPrecacheResult) {}
void HandlePipelineCreationFailure(FRHIComputeShader*, bool) { std::abort(); }
struct FPSOPrecacheThreadPool { static bool use; static bool UsePool() { return use; } };
bool FPSOPrecacheThreadPool::use = false;
struct Pool { int value = 0; int& Get() { return value; } } GPSOPrecacheThreadPool;
enum class EQueuedWorkPriority { Normal };
template<class T> using TUniquePtr = std::unique_ptr<T>;
template<class T, class... A> std::unique_ptr<T> MakeUnique(A&&... a) {
  return std::make_unique<T>(std::forward<A>(a)...);
}
template<class T> auto&& MoveTemp(T& value) { return std::move(value); }
// Immediate fake dispatch exists only to type-check the selected launch APIs.
// The canonical fixture separately fixes real thread interleavings with CVs.
class FPSOPrecacheAsyncTask {
  struct Fn { virtual ~Fn() = default; virtual void run(const FPSOPrecacheAsyncTask*) = 0; };
  template<class F> struct Holder : Fn {
    F f;
    explicit Holder(F&& f) : f(std::move(f)) {}
    void run(const FPSOPrecacheAsyncTask* self) override { f(self); }
  };
  std::unique_ptr<Fn> fn;
 public:
  template<class F> explicit FPSOPrecacheAsyncTask(F&& f)
    : fn(new Holder<F>(std::move(f))) {}
  void StartBackgroundTask(int*, EQueuedWorkPriority) { fn->run(this); }
};
'''


def selected_program(patched):
    header = check.branch(patched[check.HEADER], True)
    psc = check.branch(patched[check.PSC], True)
    enroll = function(header, "FORCEINLINE FCarlaComputeParent CarlaEnrollComputeParent()")
    retained = function(header, "FORCEINLINE FComputePipelineStateRHIRef RHICreateComputePipelineState(FRHIComputeShader* ComputeShader,")
    direct = function(header, "FORCEINLINE FComputePipelineStateRHIRef RHICreateComputePipelineState(FRHIComputeShader* ComputeShader)")
    task_start = psc.index("class FCompilePipelineStateTask\n")
    members_start = psc.index("public:", task_start) + len("public:")
    constructor_start = psc.index("\tFCompilePipelineStateTask(", members_start)
    constructor_body = psc.index("\n\t{", constructor_start)
    task_declarations = psc[members_start:constructor_start]
    task_constructor = psc[constructor_start:constructor_body] + " {}"
    compile_start = psc.index("\tvoid CompilePSO(", constructor_body)
    compute = function(psc[compile_start:], "if (Pipeline->IsCompute())")
    internal = function(psc, "static void InternalCreateComputePipelineState(")
    precache = function(psc, "void FPrecacheComputePipelineCache::OnNewPipelineStateCreated(")
    return SHIM + enroll + retained + direct + (
        "\nclass FCompilePipelineStateTask { public:\n" + task_declarations +
        task_constructor + "\nvoid CompilePSO() { " + compute +
        "\nif (CarlaParent) { CarlaParent->consume(); }\n} };\n"
        "template<class T> struct TGraphTask {\n"
        "static TGraphTask CreateTask() { return {}; }\n"
        "template<class... A> void ConstructAndDispatchWhenReady(A&&... a) {\n"
        "T task(std::forward<A>(a)...); task.CompilePSO(); }\n};\n"
        "struct FPrecacheComputePipelineCache {\n"
        "static void OnNewPipelineStateCreated(const FPrecacheComputeInitializer&, "
        "FComputePipelineState*, const FString&, bool, const FCarlaComputeParent&);\n};\n"
    ) + internal + precache + r'''
int main() {
  FRHIComputeShader shader;
  for (int mode = 0; mode < 5; ++mode) {
    std::unique_ptr<FDynamicRHI> object(new FDynamicRHI);
    GDynamicRHI = object.get();
    check(GCarlaRHIParents.publish(object));
    {
      auto parent = CarlaEnrollComputeParent();
      FComputePipelineState state(&shader, mode == 1 || mode == 3 || mode == 4);
      if (mode < 2) {
        InternalCreateComputePipelineState(&shader, mode == 1, false,
          EPSOPrecacheResult::Active, &state, {}, false, parent);
      } else {
        FPSOPrecacheThreadPool::use = mode == 3;
        FPrecacheComputePipelineCache::OnNewPipelineStateCreated(
          {&shader, {}}, &state, {}, mode != 2, parent);
      }
      parent->scheduling_complete();
      check(bool(state.RHIPipeline));
    }
    auto retirement = GCarlaRHIParents.retire(GCarlaRHIParents.key());
    check(retirement.drain_scheduling() && retirement.drain());
    check(retirement.cleanup_complete(true) && retirement.destroy());
    GDynamicRHI = nullptr;
  }
  check(calls == 5 && deleted == 5);
  // Direct synchronous entry uses its own permit and preserves its result.
  std::unique_ptr<FDynamicRHI> object(new FDynamicRHI);
  GDynamicRHI = object.get();
  check(GCarlaRHIParents.publish(object));
  check(bool(RHICreateComputePipelineState(&shader)));
  auto retirement = GCarlaRHIParents.retire(GCarlaRHIParents.key());
  check(retirement.drain_scheduling() && retirement.drain());
  check(retirement.cleanup_complete(true) && retirement.destroy());
  GDynamicRHI = nullptr;
  check(calls == 6 && deleted == 6);
}
'''


@unittest.skipUnless(NATIVE and check.ORIGINAL.is_dir(), "reviewed ORIGINAL and host GCC required")
class ParentAdmissionPatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original, cls.identities = check.read_sources(check.ORIGINAL)
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-parent-patch-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        selected = cls.directory / "selected"
        for name, text in cls.original.items():
            target = selected / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        check.git(check.ORIGINAL, "apply", "--check", str(check.PATCH))
        check.git(selected, "apply", str(check.PATCH))
        cls.patched = {name: (selected / name).read_text(encoding="utf-8") for name in cls.original}

    @classmethod
    def tearDownClass(cls):
        sources, identities = check.read_sources(check.ORIGINAL)
        if sources != cls.original or identities != cls.identities:
            raise AssertionError("ORIGINAL changed")

    def test_real_hooks_default_off_and_disjoint_owner_patch(self):
        check.check_hooks(self.original, self.patched)
        self.assertEqual(3, len(self.original))
        self.assertEqual(251903, sum(len(x.encode()) for x in self.original.values()))
        old_patch = (ROOT / "scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch").read_text()
        self.assertFalse(any("+++ b/" + name in old_patch for name in self.original))
        for name in self.original:
            self.assertEqual(check.tokens(self.original[name]),
                             check.tokens(check.branch(self.patched[name], False)))

    def test_actual_cpp_primary_header_precedes_even_disabled_includes(self):
        for name, primary in ((check.PSC, "PipelineStateCache.h"),
                              (check.DYNAMIC, "DynamicRHI.h")):
            with self.subTest(source=name):
                text = self.patched[name]
                check.check_first_include(text, primary)
                changed = text.replace(
                    '#include "' + primary + '"',
                    '#if CARLA_RHI_PARENT_ADMISSION\n#include "Foreign.h"\n#endif\n'
                    '#include "' + primary + '"', 1)
                self.assertNotEqual(text, changed)
                with self.assertRaisesRegex(check.CheckError, "first textual include"):
                    check.check_first_include(changed, primary)
                mutated = dict(self.patched)
                mutated[name] = changed
                with self.assertRaisesRegex(check.CheckError, "first textual include"):
                    check.check_hooks(self.original, mutated)

    def test_selected_compute_fragments_compile_with_fake_task_types_only(self):
        source = self.directory / "selected_fake_ue.cpp"
        source.write_text(selected_program(self.patched), encoding="utf-8")
        binary = self.directory / "selected_fake_ue"
        result = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti", "-Wno-unused-parameter",
            "-I", str(ROOT / "scripts/carla"), str(source), "-o", str(binary),
        ], compile=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stdout + result.stderr)
        result = native_command([str(binary)])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stdout + result.stderr)

    def test_actual_enabled_guard_always_stops_host_preprocessing(self):
        header = self.patched[check.HEADER]
        start = header.index("#ifndef CARLA_RHI_PARENT_ADMISSION")
        end = header.index('\n#include "CoreTypes.h"', start)
        source = self.directory / "enabled_stop.cpp"
        source.write_text(
            "#define CARLA_RHI_PARENT_ADMISSION 1\n" + header[start:end],
            encoding="utf-8")
        result = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti", "-fsyntax-only",
            "-I", str(ROOT / "scripts/carla"), str(source),
        ], compile=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("CARLA parent admission cannot be enabled:", result.stderr)
        self.assertEqual("", result.stdout)

    def test_mutations_cannot_move_or_omit_actual_protection_and_scheduling(self):
        mutations = (
            (check.HEADER, "FDynamicRHI* ProtectedRHI = Parent.access();",
             "FDynamicRHI* ProtectedRHI = GDynamicRHI;"),
            (check.HEADER, "FDynamicRHI* PublishedRHI = GDynamicRHI;",
             "auto NewParent = GCarlaRHIParents.enroll(); FDynamicRHI* PublishedRHI = GDynamicRHI;"),
            (check.HEADER, "Parent.result_ready();", ""),
            (check.HEADER, "Parent.consume();", ""),
            (check.HEADER, "Parent.scheduling_complete();", ""),
            (check.HEADER, "if (GUsingNullRHI) { return {}; }", ""),
            (check.HEADER, "#define CARLA_RHI_PARENT_ADMISSION 0", "#define CARLA_RHI_PARENT_ADMISSION 1"),
            (check.HEADER, "#error CARLA parent admission cannot be enabled:", "// removed:"),
            (check.DYNAMIC, "GCarlaRHIParents.retire(CarlaPublication)", "GCarlaRHIParents.retire({})"),
            (check.DYNAMIC, "if (!CarlaRetirement.drain_scheduling()) { std::abort(); }", ""),
            (check.DYNAMIC, "if (!CarlaRetirement.drain()) { std::abort(); }", ""),
            (check.DYNAMIC, "CarlaRetirement.cleanup_complete(true)", "CarlaRetirement.cleanup_complete(false)"),
            (check.DYNAMIC, "CarlaRetirement.destroy()", "true"),
            (check.DYNAMIC, "GCarlaRHIParents.publish(CarlaRhiOwnership)", "true"),
            (check.DYNAMIC, "CarlaRetiringRHI->Shutdown();", "delete CarlaRetiringRHI;"),
            (check.PSC, "FCarlaComputeParent CarlaParent;", "FCarlaComputeParent CarlaParent = CarlaEnrollComputeParent();"),
            (check.PSC, "CarlaParent(InCarlaParent)", "CarlaParent(CarlaEnrollComputeParent())"),
            (check.PSC, "if (CarlaParent) { CarlaParent->consume(); }", ""),
            (check.PSC, "if (CarlaParent) { CarlaParent->scheduling_complete(); }", ""),
            (check.PSC, "if (CarlaParent) { CarlaParent->not_scheduled(); }", ""),
            (check.PSC, ", CarlaParent\n#endif\n);", "\n#endif\n);"),
            (check.PSC, "MakeUnique<FCompilePipelineStateTask>(CachedState, GraphicsPipelineStateInitializer, EPSOPrecacheResult::Active, false, PSOCompilationDebugData\n#if CARLA_RHI_PARENT_ADMISSION\n, CarlaParent",
             "MakeUnique<FCompilePipelineStateTask>(CachedState, GraphicsPipelineStateInitializer, EPSOPrecacheResult::Active, false, PSOCompilationDebugData\n#if CARLA_RHI_PARENT_ADMISSION\n"),
        )
        for name, old, new in mutations:
            with self.subTest(mutation=old[:70]):
                self.assertIn(old, self.patched[name])
                changed = dict(self.patched)
                changed[name] = changed[name].replace(old, new, 1)
                with self.assertRaises(check.CheckError):
                    check.check_hooks(self.original, changed)

    def test_cli_is_read_only_and_retains_unproved_boundaries(self):
        result = native_command([sys.executable, "-I", "-B", "-S", str(SCRIPT)])
        self.assertEqual(0, result.returncode, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual("PARENT_ADMISSION_PATCH_CHECK_PASS", payload["status"])
        self.assertEqual("PARTIAL", payload["coverage"])
        self.assertEqual("UNBUILT", payload["full_ue_build"])
        for name in ("patch_applied_to_original", "profile_enabled", "engine_runtime_tested",
                     "gpu_runtime_tested", "carla_runtime_accepted"):
            self.assertIs(False, payload[name])
        result = native_command([sys.executable, "-I", "-B", "-S", str(SCRIPT), "--root", "/tmp"])
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)

    def test_changed_identity_symlink_and_target_set_rejected(self):
        root = self.directory / "negative"
        for name, text in self.original.items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        target = root / check.HEADER
        target.write_text(self.original[check.HEADER] + "\n", encoding="utf-8")
        with self.assertRaisesRegex(check.CheckError, "identity differs"):
            check.read_sources(root)
        target.unlink()
        target.symlink_to(check.ORIGINAL / check.HEADER)
        with self.assertRaises(OSError):
            check.read_sources(root)
        changed = dict(self.patched)
        changed.pop(check.HEADER)
        with self.assertRaises(check.CheckError):
            check.check_hooks(self.original, changed)
        with self.assertRaisesRegex(check.CheckError, "only reviewed ORIGINAL"):
            check.verify(root)


if __name__ == "__main__":
    unittest.main()
