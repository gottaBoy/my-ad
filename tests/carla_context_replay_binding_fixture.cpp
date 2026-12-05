#include "carla_parent_admission.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <functional>
#include <iostream>
#include <memory>
#include <new>
#include <optional>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

#if !CARLA_COMPUTE_SHARED_BACKEND_MARKER
#error This fixture requires the reviewed shared provider cohort.
#endif

#define WITH_RHI_BREADCRUMBS 1
#define WITH_ADDITIONAL_CRASH_CONTEXTS 0
#define CPUPROFILERTRACE_ENABLED 0
#define RHI_NEW_GPU_PROFILER 1
#define VULKAN_ENABLE_DRAW_MARKERS 1
#define VULKAN_ENABLE_DUMP_LAYER 0
#define VULKAN_SUPPORTS_GPU_CRASH_DUMPS 0
#define WITH_MGPU 0
#define DO_CHECK 1
#define FORCEINLINE inline
#define FORCEINLINE_DEBUGGABLE inline
#define RHI_API
#define TEXT(value) value
#define SCOPED_NAMED_EVENT(...) ((void)0)
#define TRACE_CPUPROFILER_EVENT_SCOPE_TEXT_ON_CHANNEL(...) ((void)0)

using uint32 = std::uint32_t;
using int32 = std::int32_t;
using TCHAR = char;

class FRHICommandListBase;
using FRHIComputeCommandList = FRHICommandListBase;

static std::vector<std::string> events;
static std::vector<std::uintptr_t> reader_bindings;

static void event(const std::string& name) { events.push_back(name); }

[[noreturn]] static void failed(const char* expression) {
  std::cout << "{\"schema_version\":1,\"status\":\"SOURCE_NATIVE_PARTIAL\","
               "\"source_contract_abort\":true,\"expression\":\""
            << expression
            << "\",\"fake_leaf_events\":" << events.size()
            << ",\"driver_executed\":false,\"gpu_runtime_tested\":false,"
               "\"uaf_confirmed\":false}\n" << std::flush;
  std::abort();
}

template <class T>
static void source_check(const T& value, const char* expression) {
  if (!bool(value)) failed(expression);
}

static void source_check(FRHICommandListBase* value, const char* expression) {
  if (!value) failed(expression);
  if (std::string(expression) == "ExecutingCmdList") {
    event("bind.observed.by.reader");
    event("reader");
    reader_bindings.push_back(reinterpret_cast<std::uintptr_t>(value));
  }
}

#define check(value) source_check((value), #value)
#define checkSlow(value) check(value)
#define checkf(value, ...) check(value)
#define checkfSlow(value, ...) check(value)
#define ensure(value) check(value)
#define checkNoEntry() failed("checkNoEntry")

enum class ERHIPipeline : uint32 { None = 0, Graphics = 1, AsyncCompute = 2, All = 3 };
enum class ERHISubmitFlags : uint32 {
  None = 0, FlushRHIThread = 1, DeleteResources = 2, EndFrame = 4
};

template <class T>
static bool EnumHasAllFlags(T value, T mask) {
  return (uint32(value) & uint32(mask)) == uint32(mask);
}
template <class T>
static bool EnumHasAnyFlags(T value, T mask) {
  return (uint32(value) & uint32(mask)) != 0;
}
static ERHISubmitFlags operator|(ERHISubmitFlags a, ERHISubmitFlags b) {
  return ERHISubmitFlags(uint32(a) | uint32(b));
}
static bool IsSingleRHIPipeline(ERHIPipeline value) {
  const auto bits = uint32(value);
  return bits && !(bits & (bits - 1));
}
static std::vector<ERHIPipeline> MakeFlagsRange(ERHIPipeline value) {
  std::vector<ERHIPipeline> result;
  for (auto bit : {ERHIPipeline::Graphics, ERHIPipeline::AsyncCompute})
    if (EnumHasAnyFlags(value, bit)) result.push_back(bit);
  return result;
}
struct FMath {
  template <class T> static bool IsPowerOfTwo(T value) {
    return value && !(value & (value - 1));
  }
};
struct FRHIGPUMask {
  uint32 bits = 1;
  static FRHIGPUMask All() { return {}; }
  static FRHIGPUMask GPU0() { return {}; }
  bool operator==(FRHIGPUMask other) const { return bits == other.bits; }
};
constexpr int InPlace = 0;

template <class T>
struct TArray : std::vector<T> {
  using std::vector<T>::vector;
  template <class U> void Add(U&& value) {
    this->emplace_back(std::forward<U>(value));
  }
  void AddUnique(const T& value) {
    if (std::find(this->begin(), this->end(), value) == this->end())
      this->push_back(value);
  }
  void Append(TArray&& other) {
    for (auto& value : other) this->push_back(std::move(value));
    other.clear();
  }
  bool IsEmpty() const { return this->empty(); }
  int32 Num() const { return int32(this->size()); }
  void Reset() { this->clear(); }
};
template <class T>
struct TRHIPipelineArray {
  std::array<T, 2> data{};
  TRHIPipelineArray() = default;
  TRHIPipelineArray(int, const T& value) { data.fill(value); }
  T& operator[](ERHIPipeline pipeline) {
    return data[pipeline == ERHIPipeline::Graphics ? 0 : 1];
  }
  const T& operator[](ERHIPipeline pipeline) const {
    return data[pipeline == ERHIPipeline::Graphics ? 0 : 1];
  }
  auto begin() { return data.begin(); }
  auto end() { return data.end(); }
};
template <class T> using TUniquePtr = std::unique_ptr<T>;
template <class T, class... Args>
static auto MakeUnique(Args&&... args) {
  return std::make_unique<T>(std::forward<Args>(args)...);
}
template <class T> static auto&& MoveTemp(T& value) { return std::move(value); }
template <class T>
static T&& Forward(std::remove_reference_t<T>& value) {
  return std::forward<T>(value);
}
template <class T>
struct TOptional : std::optional<T> {
  using std::optional<T>::optional;
  TOptional& operator=(const T& value) {
    this->emplace(value);
    return *this;
  }
  void Reset() { this->reset(); }
};

struct BreadcrumbAllocator {
  ~BreadcrumbAllocator() { event("allocator.destroy"); }
};
using FRHIBreadcrumbAllocatorArray = TArray<std::shared_ptr<BreadcrumbAllocator>>;
struct FRHIBreadcrumb {
  struct FBuffer {};
};
struct FRHIBreadcrumbNode {
  static inline FRHIBreadcrumbNode* Sentinel =
      reinterpret_cast<FRHIBreadcrumbNode*>(std::uintptr_t(1));
  struct NameLeaf {
    const char* GetTCHAR(FRHIBreadcrumb::FBuffer&) const { return "source-probe"; }
  } Name;
  std::shared_ptr<BreadcrumbAllocator> Allocator;
  FRHIBreadcrumbNode* parent = nullptr;
  std::array<FRHIBreadcrumbNode*, 2> next{};
  std::atomic<uint32> BeginPipes{0}, EndPipes{0};
  auto GetParent() { return parent; }
  FRHIBreadcrumbNode*& GetNextPtr(ERHIPipeline pipeline) {
    return next[pipeline == ERHIPipeline::Graphics ? 0 : 1];
  }
  static FRHIBreadcrumbNode* FindCommonAncestor(
      FRHIBreadcrumbNode* current, FRHIBreadcrumbNode* target) {
    // This typed leaf supports the one-root/null graph supplied by the case.
    check(!current || !target || current == target);
    return current == target ? current : nullptr;
  }
  static void WalkIn(FRHIBreadcrumbNode*) { event("breadcrumb.walkin"); }
  static void WalkOut(FRHIBreadcrumbNode*) { event("breadcrumb.walkout"); }
};
struct FRHIBreadcrumbNodeRef {
  FRHIBreadcrumbNode* value = nullptr;
  std::shared_ptr<BreadcrumbAllocator> allocation;
  FRHIBreadcrumbNodeRef& operator=(FRHIBreadcrumbNode* next) {
    value = next;
    allocation = next ? next->Allocator : nullptr;
    return *this;
  }
  explicit operator bool() const { return value != nullptr; }
  FRHIBreadcrumbNode* Get() const { return value; }
  FRHIBreadcrumbNode* operator->() const { return value; }
};
struct FRHIBreadcrumbRange {
  FRHIBreadcrumbNode* First = nullptr;
  FRHIBreadcrumbNode* Last = nullptr;
  void InsertAfter(FRHIBreadcrumbNode* node, FRHIBreadcrumbNode* previous,
                   ERHIPipeline pipeline) {
    if (previous) previous->GetNextPtr(pipeline) = node;
    else First = node;
    Last = node;
  }
  void InsertAfter(const FRHIBreadcrumbRange& other,
                   FRHIBreadcrumbNode* previous, ERHIPipeline pipeline) {
    if (!other.First) return;
    if (previous) previous->GetNextPtr(pipeline) = other.First;
    else First = other.First;
    Last = other.Last;
  }
};
struct FColor {
  static const FColor White, Magenta;
};
inline const FColor FColor::White{};
inline const FColor FColor::Magenta{};
struct FLinearColor {
  float R = 1, G = 1, B = 1, A = 1;
  explicit FLinearColor(FColor) {}
};
struct FTCHARToUTF8 {
  const char* value;
  explicit FTCHARToUTF8(const char* text) : value(text) {}
  const char* Get() const { return value; }
};

class IRHIComputeContext {
 private:
#include "replay_context_field.inc"
 public:
  virtual ~IRHIComputeContext() = default;
#include "replay_context_methods.inc"
  bool ShouldEmitBreadcrumbs() const;
  virtual void RHIBeginBreadcrumbGPU(FRHIBreadcrumbNode*) = 0;
  virtual void RHIEndBreadcrumbGPU(FRHIBreadcrumbNode*) = 0;
  std::uintptr_t binding_value_for_probe() const {
    return reinterpret_cast<std::uintptr_t>(ExecutingCmdList);
  }
};
class IRHICommandContext : public IRHIComputeContext {
 public:
#include "replay_graphics_pipeline.inc"
};
struct IRHIUploadContext {};
struct IRHIPlatformCommandList {
  FRHIBreadcrumbAllocatorArray BreadcrumbAllocators;
  FRHIBreadcrumbRange BreadcrumbRange;
  IRHIPlatformCommandList() { event("platform.create"); }
  virtual ~IRHIPlatformCommandList() { event("platform.destroy"); }
};

class FVulkanCommandListContext;
class FVulkanCommandListContextImmediate;
struct FVulkanCmdBuffer {
  bool submitted = false, begun = true, outside = true;
  bool IsSubmitted() { event("buffer.is_submitted"); return submitted; }
  bool HasBegun() { event("buffer.has_begun"); return begun; }
  bool IsOutsideRenderPass() { event("buffer.outside"); return outside; }
  bool IsInsideRenderPass() { event("buffer.inside"); return !outside; }
  void Begin() { event("buffer.begin"); begun = true; }
  std::uintptr_t GetHandle() { event("buffer.handle"); return 7; }
};
struct FVulkanCommandBufferManager {
  FVulkanCmdBuffer storage;
  FVulkanCmdBuffer* active = &storage;
  bool upload = false;
  FVulkanCmdBuffer* GetActiveCmdBuffer() {
    event("buffer.active"); return active;
  }
  void PrepareForNewActiveCommandBuffer() {
    event("buffer.prepare");
    active = &storage;
    storage = {};
    storage.begun = false;
  }
  bool HasPendingUploadCmdBuffer() {
    event("buffer.pending_upload"); return upload;
  }
  void SubmitActiveCmdBuffer() {
    event("buffer.submit"); storage.submitted = true;
  }
  void RefreshFenceStatus() { event("buffer.refresh"); }
};
struct VkDebugUtilsLabelEXT {
  const char* pLabelName = nullptr;
  float color[4]{};
};
constexpr int VK_STRUCTURE_TYPE_DEBUG_UTILS_LABEL_EXT = 1;
template <class T> static void ZeroVulkanStruct(T& value, int) { value = {}; }
static void begin_label(std::uintptr_t, const VkDebugUtilsLabelEXT*) {
  event("marker.begin");
}
static void end_label(std::uintptr_t) { event("marker.end"); }

class FVulkanDevice {
 public:
  FVulkanCommandListContextImmediate* ImmediateContext = nullptr;
  FVulkanCommandListContext* deferred = nullptr;
#include "replay_device_methods.inc"
  FVulkanCommandListContext* AcquireDeferredContext() {
    event("pool.acquire"); return deferred;
  }
  void ReleaseDeferredContext(FVulkanCommandListContext*) { event("pool.release"); }
  auto GetCmdBeginDebugLabel() { event("device.begin_label"); return &begin_label; }
  auto GetCmdEndDebugLabel() { event("device.end_label"); return &end_label; }
};
class FVulkanCommandListContext : public IRHICommandContext {
 public:
  FVulkanDevice* Device;
  FVulkanCommandListContext* Immediate;
  FVulkanCommandBufferManager* CommandBufferManager;
  bool bSubmitAtNextSafePoint = true;
  FVulkanCommandListContext(FVulkanDevice* device,
                           FVulkanCommandBufferManager* manager,
                           FVulkanCommandListContext* immediate)
      : Device(device), Immediate(immediate), CommandBufferManager(manager) {}
#include "replay_vulkan_context_methods.inc"
  void RequestSubmitCurrentCommands() { event("context.request_submit.leaf"); }
  void InternalSubmitActiveCmdBuffer() { event("context.internal_submit.leaf"); }
  void RHIBeginBreadcrumbGPU(FRHIBreadcrumbNode*) override;
  void RHIEndBreadcrumbGPU(FRHIBreadcrumbNode*) override;
};
class FVulkanCommandListContextImmediate : public FVulkanCommandListContext {
 public:
  FVulkanCommandListContextImmediate(FVulkanDevice* device,
                                   FVulkanCommandBufferManager* manager)
      : FVulkanCommandListContext(device, manager, nullptr) {}
};

class FDynamicRHI {
 public:
  struct FRHIFinalizeContextArgs {
    TArray<IRHIComputeContext*> Contexts;
    IRHIUploadContext* UploadContext = nullptr;
  };
  struct FRHISubmitCommandListsArgs {
    TArray<IRHIPlatformCommandList*> CommandLists;
  };
  struct FRHIEndFrameArgs {
    uint32 FrameNumber;
    TRHIPipelineArray<FRHIBreadcrumbNode*> GPUBreadcrumbs;
  };
  virtual ~FDynamicRHI() = default;
  virtual IRHICommandContext* RHIGetDefaultContext() = 0;
  virtual IRHIComputeContext* RHIGetCommandContext(ERHIPipeline, FRHIGPUMask) = 0;
  virtual void RHIFinalizeContext(
      FRHIFinalizeContextArgs&&, TRHIPipelineArray<IRHIPlatformCommandList*>&) = 0;
  virtual void RHISubmitCommandLists(FRHISubmitCommandListsArgs&&) = 0;
  void RHIProcessDeleteQueue() { event("resource.process_delete.leaf"); }
  void RHIEndFrame(const FRHIEndFrameArgs&) { event("frame.end.leaf"); }
};
class FVulkanDynamicRHI : public FDynamicRHI {
 public:
  FVulkanDevice* Device;
  explicit FVulkanDynamicRHI(FVulkanDevice* device) : Device(device) {}
  IRHICommandContext* RHIGetDefaultContext() override;
  IRHIComputeContext* RHIGetCommandContext(ERHIPipeline, FRHIGPUMask) override;
  void RHIFinalizeContext(
      FRHIFinalizeContextArgs&&, TRHIPipelineArray<IRHIPlatformCommandList*>&) override;
  void RHISubmitCommandLists(FRHISubmitCommandListsArgs&&) override;
};
static FDynamicRHI* GDynamicRHI = nullptr;
static IRHICommandContext* RHIGetDefaultContext() {
  event("dispatch.default.leaf");
  return GDynamicRHI->RHIGetDefaultContext();
}
template <class T> struct TVulkanResourceTraits;
#include "replay_platform_type.inc"
template <class T>
static auto ResourceCast(T* value) {
  return static_cast<typename TVulkanResourceTraits<T>::TConcreteType*>(value);
}

struct FRHIDrawStats {
  void Accumulate(const FRHIDrawStats&) { event("stats.accumulate.leaf"); }
  void ProcessAsFrameStats() { event("stats.frame.leaf"); }
};
struct MemoryLeaf {
  std::vector<void*> blocks;
  void* Alloc(int32 bytes, int32) {
    void* result = ::operator new(std::size_t(bytes));
    blocks.push_back(result);
    return result;
  }
  ~MemoryLeaf() {
    for (void* block : blocks) ::operator delete(block);
  }
};
static bool GRHISupportsShaderBundleParallel = true;
#include "replay_command_types.inc"

class FRHICommandListBase {
 public:
  MemoryLeaf MemManager;
  FRHICommandBase* Root = nullptr;
  FRHICommandBase** CommandLink = &Root;
  uint32 NumCommands = 0;
  bool bExecuting = false, bAllowParallelTranslate = true;
  bool bUsesLockFence = false, bUsesSetTrackedAccess = false, bUsesShaderBundles = false;
  ERHIPipeline ActivePipelines = ERHIPipeline::None;
  ERHIPipeline AllowedPipelines = ERHIPipeline::All;
  IRHICommandContext* GraphicsContext = nullptr;
  IRHIComputeContext* ComputeContext = nullptr;
  IRHIUploadContext* UploadContext = nullptr;
  TRHIPipelineArray<IRHIComputeContext*> Contexts{InPlace, nullptr};
  struct PersistentLeaf {
    bool bImmediate = true;
    FRHIGPUMask CurrentGPUMask, InitialGPUMask;
    FRHIBreadcrumbNode* LocalBreadcrumb = nullptr;
  } PersistentState;
  struct CpuBreadcrumbLeaf {
    FRHIBreadcrumbNode* Current = nullptr;
    bool bEmitBreadcrumbs = true;
  } CPUBreadcrumbState;
  struct GpuBreadcrumbLeaf {
    FRHIBreadcrumbNode* Current = nullptr;
    TOptional<FRHIBreadcrumbNode*> Latest;
    FRHIBreadcrumbNode* Prev = nullptr;
    FRHIBreadcrumbRange Range;
  };
  TRHIPipelineArray<GpuBreadcrumbLeaf> GPUBreadcrumbState;
  FRHIBreadcrumbAllocatorArray BreadcrumbAllocatorRefs;
  FRHIDrawStats DrawStats;
#include "replay_pipeline_command.inc"
  struct {
    FActivatePipelineCommand* First = nullptr;
    FActivatePipelineCommand* Prev = nullptr;
  } ActivatePipelineCommands;
  ~FRHICommandListBase() { event("cmd.destroy"); }
  bool IsImmediate() const { return PersistentState.bImmediate; }
  bool Bypass() const;
  template <class T> void* Alloc() {
    return MemManager.Alloc(sizeof(T), alignof(T));
  }
#include "replay_command_methods.inc"
  ERHIPipeline SwitchPipeline(ERHIPipeline);
  void ActivatePipelines(ERHIPipeline);
  void Execute();
};

// Typed iterator leaf: no extra commands, reset, reference or deletion.
class FRHICommandListIterator {
  FRHICommandBase* current;
 public:
  explicit FRHICommandListIterator(FRHICommandListBase& list) : current(list.Root) {}
  bool HasCommandsLeft() const { return current != nullptr; }
  FRHICommandBase* NextCommand() {
    auto* result = current;
    current = result->Next;
    return result;
  }
};
#include "replay_should_emit.inc"

struct EventLeaf {
  bool complete = false;
  void DispatchSubsequents() { event("completion.dispatch"); complete = true; }
};
using FGraphEventRef = std::shared_ptr<EventLeaf>;
using FGraphEventArray = TArray<FGraphEventRef>;
template <class T> using TFunction = std::function<T>;
namespace ENamedThreads {
enum Type { AnyHiPriThreadHiPriTask, RenderingLocal, RHIThread };
static Type GetRenderThread_Local() { return RenderingLocal; }
}
struct FRHIResource {
  static void GatherResourcesToDelete(TArray<FRHIResource*>&, bool) {
    event("resource.gather.leaf");
  }
  static void DeleteResources(TArray<FRHIResource*>&) {
    event("resource.delete.leaf");
  }
};
class FRHICommandListExecutor {
 public:
  struct FTaskPipe {
    void Enqueue(ENamedThreads::Type thread, FGraphEventArray&&,
                 TFunction<void()>&& lambda) {
      event("pipe.enqueue.leaf:" + std::to_string(int(thread)));
      lambda();
    }
    FGraphEventRef Close() {
      event("pipe.close.leaf"); return std::make_shared<EventLeaf>();
    }
  };
  struct FTranslateState {
    struct FPipelineState {
      FRHIBreadcrumbRange Range;
      IRHIComputeContext* Context = nullptr;
      IRHIPlatformCommandList* FinalizedCmdList = nullptr;
    };
    TRHIPipelineArray<FPipelineState> PipelineStates;
    IRHIUploadContext* UploadContextState = nullptr;
    FRHIBreadcrumbAllocatorArray BreadcrumbAllocatorRefs;
    FTaskPipe TranslatePipe;
    bool bParallel = false;
    FRHIDrawStats DrawStats;
    ~FTranslateState() { event("translate.destroy"); }
    FTaskPipe* EnqueueTranslateTask(FGraphEventArray&&, TFunction<void()>&&);
    void Translate(FRHICommandListBase*);
    FGraphEventRef Finalize();
  };
  struct FSubmitState {
    struct FSubmitArgs {
      TRHIPipelineArray<FRHIBreadcrumbNode*> GPUBreadcrumbs;
    };
    TArray<TUniquePtr<FTranslateState>> TranslateJobs;
    ERHISubmitFlags SubmitFlags = ERHISubmitFlags::None;
    TArray<FRHIResource*> ResourcesToDelete;
    bool bIncludeExtendedLifetimeResources = false;
    FGraphEventRef CompletionEvent = std::make_shared<EventLeaf>();
    ~FSubmitState() { event("submit.destroy"); }
    void Submit(const FSubmitArgs&);
  };
  FTaskPipe RHIThreadPipe;
  bool fixture_bypass = false;
  bool AllowParallel() const { return true; }
  bool Bypass() const { return fixture_bypass; }
  struct BreadcrumbStateLeaf {
    FRHIBreadcrumbNodeRef Current, Last;
  };
  struct {
    TRHIPipelineArray<BreadcrumbStateLeaf> GPU;
  } Breadcrumbs;
  FRHIDrawStats FrameDrawStats;
  uint32 FrameNumber = 0;
};
static FRHICommandListExecutor GRHICommandList;
bool FRHICommandListBase::Bypass() const {
  return GRHICommandList.Bypass() && IsImmediate();
}

#include "replay_bodies.inc"

static std::size_t count(const std::string& value) {
  return std::count(events.begin(), events.end(), value);
}
static void verify(bool condition) {
  if (!condition) failed("fixture_observation");
}
static bool readers_precede_destroy() {
  auto end = std::find(events.begin(), events.end(), "cmd.destroy");
  return end != events.end() &&
         std::find(end, events.end(), "reader") == events.end();
}
static void output(const std::string& scenario, bool retained,
                   bool after_finalize, bool completion) {
  std::cout << "{\"schema_version\":1,\"status\":\"SOURCE_NATIVE_PARTIAL\","
               "\"scenario\":\"" << scenario << "\","
               "\"binding_observed_by_reader\":" << (reader_bindings.size() == 2)
            << ",\"binding_value_retained_after_cmd_destroy\":" << retained
            << ",\"binding_value_retained_after_finalize\":" << after_finalize
            << ",\"binding_reset_or_restore_observed\":" << (!retained || !after_finalize)
            << ",\"reader_calls\":" << count("reader")
            << ",\"readers_before_cmd_destroy\":" << readers_precede_destroy()
            << ",\"owned_cmd_destroyed\":" << count("cmd.destroy")
            << ",\"owned_platform_destroyed\":" << count("platform.destroy")
            << ",\"owned_submit_destroyed\":" << count("submit.destroy")
            << ",\"owned_translate_destroyed\":" << count("translate.destroy")
            << ",\"completion_dispatched\":" << completion
            << ",\"prepare_calls\":" << count("buffer.prepare")
            << ",\"begin_calls\":" << count("buffer.begin")
            << ",\"pool_releases\":" << count("pool.release")
            << ",\"internal_submit_calls\":" << count("context.internal_submit.leaf")
            << ",\"marker_begin_calls\":" << count("marker.begin")
            << ",\"marker_end_calls\":" << count("marker.end")
            << ",\"canonical_shared_marker_mode\":1,"
               "\"source_methods_unchanged\":true,\"fake_task_executes_inline\":true,"
               "\"post_delete_dereference_performed\":false,"
               "\"initialization_proved\":false,\"ue_compiled\":false,"
               "\"ue_linked\":false,\"driver_executed\":false,"
               "\"gpu_runtime_tested\":false,\"uaf_confirmed\":false,"
               "\"bootstrap_factory_proved\":false,\"dso_verified\":false,"
               "\"events\":[";
  for (std::size_t i = 0; i < events.size(); ++i) {
    if (i) std::cout << ',';
    std::cout << '"' << events[i] << '"';
  }
  std::cout << "]}\n";
}

int main(int argc, char** argv) {
  const std::vector<std::string> cases{
      "immediate", "immediate-no-emit", "immediate-not-begun",
      "immediate-no-safe-point", "bypass", "deferred-null",
      "deferred-submitted", "deferred-unbegun", "deferred-begun",
      "unsupported-async"};
  if (argc != 2 ||
      std::find(cases.begin(), cases.end(), argv[1]) == cases.end()) {
    std::cerr << "context replay probe: one fixed scenario required\n";
    return 2;
  }
  std::cout << std::boolalpha;
  const std::string scenario(argv[1]);
  verify(carla_compute_backend_marker_v1() == &carla_compute::detail::in_backend());
  verify(!carla_compute::detail::in_backend());
  FVulkanDevice device;
  FVulkanCommandBufferManager immediate_manager, deferred_manager;
  FVulkanCommandListContextImmediate immediate(&device, &immediate_manager);
  FVulkanCommandListContext deferred(&device, &deferred_manager, &immediate);
  device.ImmediateContext = &immediate;
  device.deferred = &deferred;
  FVulkanDynamicRHI rhi(&device);
  GDynamicRHI = &rhi;
  if (scenario == "unsupported-async") {
    rhi.RHIGetCommandContext(ERHIPipeline::AsyncCompute, FRHIGPUMask::All());
    return 4;
  }
  const bool use_deferred = scenario.rfind("deferred-", 0) == 0;
  if (scenario == "deferred-null") deferred_manager.active = nullptr;
  if (scenario == "deferred-submitted") deferred_manager.storage.submitted = true;
  if (scenario == "deferred-unbegun") deferred_manager.storage.begun = false;
  if (scenario == "immediate-not-begun") immediate_manager.storage.begun = false;
  if (scenario == "immediate-no-safe-point") immediate.bSubmitAtNextSafePoint = false;
  GRHICommandList.fixture_bypass = scenario == "bypass";
  FRHIBreadcrumbNode node;
  node.Allocator = std::make_shared<BreadcrumbAllocator>();
  auto* commands = new FRHICommandListBase();
  const auto address = reinterpret_cast<std::uintptr_t>(commands);
  commands->PersistentState.bImmediate = !use_deferred;
  commands->CPUBreadcrumbState.Current = &node;
  commands->CPUBreadcrumbState.bEmitBreadcrumbs = scenario != "immediate-no-emit";
  commands->SwitchPipeline(ERHIPipeline::Graphics);
  commands->EndBreadcrumbGPU(&node, ERHIPipeline::Graphics);
  auto* submit = new FRHICommandListExecutor::FSubmitState();
  auto job = MakeUnique<FRHICommandListExecutor::FTranslateState>();
  auto* translate = job.get();
  translate->bParallel = commands->AllowParallelTranslate();
  submit->TranslateJobs.Add(MoveTemp(job));
  translate->Translate(commands);
  auto& selected_context = use_deferred
      ? static_cast<IRHIComputeContext&>(deferred)
      : static_cast<IRHIComputeContext&>(immediate);
  const bool retained = selected_context.binding_value_for_probe() == address;
  event("binding.value.observed.after-translate");
  translate->Finalize();
  const bool finalized = selected_context.binding_value_for_probe() == address;
  event("binding.value.observed.after-finalize");
  auto completion = submit->CompletionEvent;
  submit->Submit({});
  verify(retained && finalized && completion->complete);
  verify(reader_bindings.size() == 2);
  verify(std::all_of(reader_bindings.begin(), reader_bindings.end(),
                     [address](auto observed) { return observed == address; }));
  verify(readers_precede_destroy());
  verify(count("cmd.destroy") == 1 && count("platform.destroy") == 1);
  verify(count("submit.destroy") == 1 && count("translate.destroy") == 1);
  if (use_deferred) verify(count("pool.release") == 1);
  output(scenario, retained, finalized, completion->complete);
  return 0;
}
