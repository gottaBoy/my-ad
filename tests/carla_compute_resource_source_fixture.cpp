// Host shims around EXACT selected classes/functions generated from the patch.
// No engine TU, Vulkan loader, driver, GPU, or substitute request queue.
#include "carla_ue_compute_context.h"
#include <algorithm>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <string>
#include <vector>

using uint8 = unsigned char;
using uint32 = unsigned;
using uint64 = unsigned long long;
using int32 = int;
using ANSICHAR = char;
using TCHAR = char;
#define CARLA_COMPUTE_RESOURCE_LIFETIME 1
#define CARLA_RHI_PARENT_ADMISSION 1
#define CARLA_VULKAN_OWNER_ADAPTER 1
#define CARLA_VULKAN_COMPUTE_SERVICE 1
#define UE_BUILD_SHIPPING 0
#define UE_BUILD_DEBUG 0
#define UE_BUILD_DEVELOPMENT 0
#define RHI_ENABLE_RESOURCE_INFO 0
#define RHI_INCLUDE_SHADER_DEBUG_DATA 0
#define PLATFORM_WINDOWS 0
#define VULKAN_SUPPORTS_VALIDATION_CACHE 0
#define VULKAN_ENABLE_LRU_CACHE 0
#define VULKAN_ENABLE_AGGRESSIVE_STATS 0
#define DO_CHECK 1
#define RHI_API
#define FORCEINLINE inline
#define FORCEINLINE_DEBUGGABLE inline
#define UE_DEPRECATED(...)
#define QUICK_SCOPE_CYCLE_COUNTER(...)
#define SCOPE_CYCLE_COUNTER(...)
#define LLM_SCOPE_VULKAN(...)
#define LLM_SCOPE(...)
#define INC_DWORD_STAT(...)
#define DEC_DWORD_STAT(...)
#define UE_LOG(...)
#define TEXT(x) x
#define VULKAN_CPU_ALLOCATOR nullptr
#define VULKAN_SET_DEBUG_NAME(...)
#define ANSI_TO_TCHAR(x) x
[[noreturn]] static void fail(const char* message) {
  std::fprintf(stderr, "resource_source: %s\n", message); std::exit(2);
}
static void require(bool value, const char* message) { if (!value) fail(message); }
#define check(x) require((x), #x)
#define checkSlow(x) check(x)
#define checkf(x, ...) check(x)
#define ensureMsgf(x, ...) check(x)
#define VERIFYVULKANRESULT(x) check((x) == VK_SUCCESS)
template<class T> T&& MoveTemp(T& value) { return std::move(value); }
template<class T> void Swap(T& left, T& right) { std::swap(left, right); }
template<class T> void ZeroVulkanStruct(T& value, VkStructureType type) { value = {}; value.sType = type; }
struct FString : std::string {
  using std::string::string;
  bool IsEmpty() const { return empty(); }
};
using FName = FString;
struct FSHAHash {};
struct FArchive { template<class T> FArchive& operator<<(T&) { return *this; } };
template<class T> struct TArray : std::vector<T> {
  using std::vector<T>::vector;
  int Num() const { return static_cast<int>(this->size()); }
  bool IsEmpty() const { return this->empty(); }
  void Add(T value) { this->push_back(std::move(value)); }
  void Emplace(T value) { this->push_back(std::move(value)); }
  void Append(const T* begin, int count) { this->insert(this->end(), begin, begin + count); }
  void Empty(int = 0) { this->clear(); }
  void Reset() { this->clear(); }
};
template<class T> struct TArrayView {
  T* data = nullptr; int count = 0;
  TArrayView() = default;
  TArrayView(T* pointer, int size) : data(pointer), count(size) {}
  template<class U> TArrayView(TArray<U>& array) : data(array.data()), count(array.Num()) {}
  T* GetData() const { return data; }
  int Num() const { return count; }
};
class FVulkanShaderModule;
static void before_module_release(int);
static void check_module_base_scope(int);
template<class T> class TRefCountPtr {
 public:
  TRefCountPtr() = default;
  TRefCountPtr(T* value) : value_(value) { if (value_) value_->AddRef(); }
  TRefCountPtr(const TRefCountPtr& other) : TRefCountPtr(other.value_) {}
  TRefCountPtr(TRefCountPtr&& other) noexcept : value_(other.value_) { other.value_ = nullptr; }
  TRefCountPtr& operator=(TRefCountPtr other) { std::swap(value_, other.value_); return *this; }
  ~TRefCountPtr() {
    if (value_) {
      if constexpr (std::is_same<T, FVulkanShaderModule>::value)
        before_module_release(value_->GetRefCount());
      value_->Release();
    }
  }
  T* GetReference() const { return value_; }
  T* operator->() const { return value_; }
  operator T*() const { return value_; }
 private:
  T* value_ = nullptr;
};
template<class K, class V> struct TMap {
  struct Entry { K Key; V Value; };
  std::vector<Entry> entries;
  V* Find(K key) {
    for (auto& entry : entries) if (entry.Key == key) return &entry.Value;
    return nullptr;
  }
  const V* Find(K key) const {
    for (auto& entry : entries) if (entry.Key == key) return &entry.Value;
    return nullptr;
  }
  V& FindOrAdd(K key) {
    if (V* found = Find(key)) return *found;
    entries.push_back({key, V{}}); return entries.back().Value;
  }
  void Add(K key, V value) { FindOrAdd(key) = std::move(value); }
  void Remove(K key) {
    entries.erase(std::remove_if(entries.begin(), entries.end(),
                  [key](const Entry& entry) { return entry.Key == key; }), entries.end());
  }
  void Reset() { entries.clear(); }
  void Empty(int = 0) { entries.clear(); }
  auto begin() { return entries.begin(); }
  auto end() { return entries.end(); }
};
static thread_local int cache_locks = 0;
struct FCriticalSection { std::recursive_mutex mutex; };
using FRWLock = FCriticalSection;
struct FScopeLock {
  FCriticalSection& lock;
  explicit FScopeLock(FCriticalSection* value) : lock(*value) { lock.mutex.lock(); ++cache_locks; }
  ~FScopeLock() { --cache_locks; lock.mutex.unlock(); }
};
enum { SLT_Write, SLT_ReadOnly };
struct FRWScopeLock : FScopeLock {
  FRWScopeLock(FCriticalSection& lock, int) : FScopeLock(&lock) {}
};
struct FThreadSafeCounter {
  mutable std::atomic<int> count;
  explicit FThreadSafeCounter(int value) : count(value) {}
  int Increment() const { return ++count; }
  int Decrement() const { return --count; }
  int GetValue() const { check_module_base_scope(count); return count; }
};
enum ERHIResourceType { RRT_ComputeShader, RRT_ComputePipelineState };
enum EShaderFrequency { SF_Vertex, SF_Pixel, SF_Compute, SF_Geometry, SF_Mesh,
  SF_Amplification, SF_RayCallable, SF_RayGen, SF_RayHitGroup, SF_RayMiss, SF_NumFrequencies };
enum class ERHIInterfaceType { Vulkan, Other };
using FUniformBufferStaticSlot = int;
struct FShaderResourceTable {};
struct FPipelineStateStats;
struct FRHIShaderData;
namespace UE { namespace RHICore { void InitStaticUniformBufferSlots(FRHIShaderData*); } }
struct IRefCountedObject {
  virtual ~IRefCountedObject() = default;
  virtual uint32 AddRef() const = 0;
  virtual uint32 Release() const = 0;
  virtual uint32 GetRefCount() const = 0;
};
struct FVulkanShaderHeader { FString DebugName; uint32 SpirvCRC = 0; };
struct FCStringAnsi { static void Snprintf(char* out, int count, const char*, ...) {
  std::snprintf(out, count, "compute_main");
}};
inline uint32 HashCombine(uint32 a, uint32 b) { return a ^ b; }
struct FGfxPipelineDesc {};
class FVulkanDevice;
class FVulkanLayout { public: int GetDescriptorSetLayoutHash() const { return 1; } };
class FVulkanShader;
class FVulkanRayTracingShader;
namespace ShaderStage { constexpr int NumGraphicsStages = 6; }
class FVulkanPipelineStateCacheManager;
class FVulkanShaderFactory;
class FRHICommandListImmediate;
struct FCommandLine { static const char* Get() { return ""; } };
static bool serialize_compute = false;
struct FParse {
  static bool Param(const char*, const char*) { return serialize_compute; }
  static bool Value(const char*, const char*, FString&) { return false; }
};
struct FPlatformTime {
  static double Seconds() { return 0; }
  static uint64 Cycles64() { return 1; }
};
struct FCrc { static uint32 MemCrc32(const uint8*, uint32) { return 7; } };
struct FMemoryReaderView {
  FMemoryReaderView(TArrayView<const uint8>, bool) {}
  template<class T> FMemoryReaderView& operator>>(T&) { return *this; }
  template<class T> FMemoryReaderView& operator<<(T&) { return *this; }
};
struct FShaderCodeReader { explicit FShaderCodeReader(TArrayView<const uint8>) {} };
template<class T> void ReadShaderOptionalData(FShaderCodeReader&, T*) {}
static bool IsEngineExitRequested() { return false; }

#include "resource_rhi.inc"

using FComputeShaderRHIRef = TRefCountPtr<FRHIComputeShader>;
using FComputePipelineStateRHIRef = TRefCountPtr<FRHIComputePipelineState>;
class FDynamicRHI {
 public:
  virtual ~FDynamicRHI() = default;
  virtual ERHIInterfaceType GetInterfaceType() const { return ERHIInterfaceType::Other; }
  virtual FComputePipelineStateRHIRef CarlaCreateComputePipelineState(
      FRHIComputeShader*, carla_parent::Permit<FDynamicRHI>&) { std::abort(); }
  virtual FComputeShaderRHIRef CarlaCreateComputeShader(TArrayView<const uint8>,
      const FSHAHash&, carla_parent::Permit<FDynamicRHI>&) { std::abort(); }
  virtual void CarlaDrainComputeResourcesForShutdown(carla_parent::Retirement<FDynamicRHI>&) { std::abort(); }
  static void Flush();
};
carla_parent::Controller<FDynamicRHI> GCarlaRHIParents;
FDynamicRHI* GDynamicRHI = nullptr;
static bool GIsRHIInitialized = true;
static int32 GRHIResourceLifetimeRefCount = 0;
static std::thread::id control_thread;
static bool IsInGameThread() { return std::this_thread::get_id() == control_thread; }
static bool IsInRenderingThread() { return IsInGameThread(); }
static std::size_t module_base_resources = 0;
static void before_module_release(int refs) {
  if (refs == 1) module_base_resources = GCarlaRHIParents.snapshot().resources;
}
static void check_module_base_scope(int refs) {
  if (refs == 0 && module_base_resources != 0) {
    check(GCarlaRHIParents.snapshot().resources == module_base_resources);
    module_base_resources = 0;
  }
}
namespace UE {
template<class T> struct TConsumeAllMpmcQueue {
  std::mutex mutex;
  std::vector<T> items;
  void ProduceItem(T item) { std::lock_guard<std::mutex> lock(mutex); items.push_back(item); }
  template<class F> void ConsumeAllLifo(F&& function) {
    std::vector<T> local;
    { std::lock_guard<std::mutex> lock(mutex); local.swap(items); }
    for (T item : local) function(item);
  }
};
}
UE::TConsumeAllMpmcQueue<FRHIResource*> PendingDeletes, PendingDeletesWithLifetimeExtension;
bool GRenderDocFound = false;
static int SPipelineCount = 0;
static int module_calls = 0, pipeline_calls = 0, notifications = 0;
static int pipeline_enqueues = 0, module_enqueues = 0, device_deletes = 0;
static VkResult pipeline_status = VK_SUCCESS;
static bool use_fallback = false;
struct VkDevice_T {};
struct VkShaderModule_T {};
struct VkPipelineLayout_T {};
struct VkPipeline_T {};
static VkDevice_T vk_device;
static VkShaderModule_T vk_module;
static VkPipelineLayout_T vk_layout;
static VkPipeline_T vk_pipeline;
namespace CarlaDriverSerialization { struct FDriverCallScope { ~FDriverCallScope() {} }; }
namespace CarlaCacheLifecycle { template<class... T> void RecordObject(T...) {} }
namespace VulkanRHI {
struct FDeferredDeletionQueue2 {
  enum class EType { Pipeline, ShaderModule };
  void EnqueueResource(EType, VkPipeline pipeline) {
    check(pipeline == &vk_pipeline && notifications == 1); ++pipeline_enqueues;
  }
  void EnqueueResource(EType, VkShaderModule module) {
    check(module == &vk_module); ++module_enqueues;
  }
};
inline VkResult vkCreateShaderModule(VkDevice device, const VkShaderModuleCreateInfo* info,
                                    const VkAllocationCallbacks* allocator, VkShaderModule* out) {
  check(device == &vk_device && allocator == nullptr &&
        info->sType == VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO && info->flags == 0);
  *out = &vk_module; ++module_calls; return VK_SUCCESS;
}
inline void vkCmdBindPipeline(VkCommandBuffer, VkPipelineBindPoint, VkPipeline) {}
}

#include "resource_shader.inc"

class FVulkanDevice {
 public:
  FVulkanPipelineStateCacheManager* PipelineStateCache = nullptr;
  FVulkanShaderFactory factory;
  VulkanRHI::FDeferredDeletionQueue2 deferred;
  VkDevice GetInstanceHandle() const {
    check(!device_deletes && GCarlaRHIParents.snapshot().resources > 0); return &vk_device;
  }
  VulkanRHI::FDeferredDeletionQueue2& GetDeferredDeletionQueue() {
    check(!device_deletes && GCarlaRHIParents.snapshot().resources > 0); return deferred;
  }
  FVulkanShaderFactory& GetShaderFactory() {
    check(!device_deletes && GCarlaRHIParents.snapshot().resources > 0); return factory;
  }
  FVulkanPipelineStateCacheManager* GetCarlaComputePipelineCache(const carla_parent::ResourceLease<FDynamicRHI>&);
  void NotifyDeletedComputePipeline(class FVulkanComputePipeline*);
};
class FVulkanDynamicRHI : public FDynamicRHI {
 public:
  static void* operator new(std::size_t size) {
    alignas(std::max_align_t) static unsigned char storage[4096];
    check(size <= sizeof(storage));
    return storage; // Deterministic address reuse across fully retired generations.
  }
  static void operator delete(void*) noexcept {}
  carla_owner::Gate CarlaOwnerGate{1};
  const carla_owner::Producer CarlaComputeProducer = CarlaOwnerGate.register_producer();
  std::unique_ptr<carla_ue::ComputeContext> CarlaComputeContext{new carla_ue::ComputeContext};
  FVulkanDevice* Device = nullptr;
  ERHIInterfaceType GetInterfaceType() const final { return ERHIInterfaceType::Vulkan; }
  FVulkanDevice* GetCarlaComputeDevice(const carla_parent::ResourceLease<FDynamicRHI>&) const;
  FComputeShaderRHIRef CarlaCreateComputeShader(TArrayView<const uint8>, const FSHAHash&,
      carla_parent::Permit<FDynamicRHI>&) final;
  FComputePipelineStateRHIRef CarlaCreateComputePipelineState(FRHIComputeShader*,
      carla_parent::Permit<FDynamicRHI>&) final;
  FComputePipelineStateRHIRef RHICreateComputePipelineState(FRHIComputeShader*);
  FComputeShaderRHIRef RHICreateComputeShader(TArrayView<const uint8>, const FSHAHash&);
  void CarlaDrainComputeResourcesForShutdown(carla_parent::Retirement<FDynamicRHI>&) final;
  ~FVulkanDynamicRHI() {
    check(GCarlaRHIParents.snapshot().resources == 0 && CarlaComputeContext->joined());
  }
};
template<class T> FVulkanComputeShader* ResourceCast(T* shader) {
  return static_cast<FVulkanComputeShader*>(shader);
}
#include "resource_pipeline.inc"
class FVulkanPipelineStateCacheManager {
 public:
  FVulkanDevice* Device;
  FRWLock ComputePipelineLock;
  FVulkanLayout stable_layout;
  TMap<uint64, TRefCountPtr<FVulkanComputePipeline>> ComputePipelineEntries;
  void CarlaReleaseComputeCache();
  void RebuildCache();
  void DestroyCache() { fail("unsupported cache rebuild reached destruction"); }
  void NotifyDeletedComputePipeline(FVulkanComputePipeline*);
  FVulkanComputePipeline* RHICreateComputePipelineState(FRHIComputeShader*, carla_ue::ComputeContext::Call&);
  FVulkanComputePipeline* GetOrCreateComputePipeline(FVulkanComputeShader*, carla_ue::ComputeContext::Call&);
  FVulkanComputePipeline* CreateComputePipelineFromShader(FVulkanComputeShader*, carla_ue::ComputeContext::Call&);
};
static const double HitchTime = 1;
static void FlushRenderingCommands() { fail("unsupported cache rebuild reached flush"); }
static carla_ue::ComputeContext::Call* current_call = nullptr;
static VkResult full_wrapper(VkDevice device, VkPipelineCache,
                             const VkComputePipelineCreateInfo& info, VkPipeline* out) {
  check(carla_ue::ComputeContext::enter_body(&full_wrapper));
  check(current_call && !current_call->borrow_resource());
  auto rejected = current_call->invoke(device, VK_NULL_HANDLE, info, nullptr, &full_wrapper);
  check(rejected.outcome == carla_compute::Outcome::Rejected && !rejected.driver);
  auto* owner = static_cast<FVulkanDynamicRHI*>(GDynamicRHI);
  check(owner->CarlaComputeContext->on_worker_thread() == !use_fallback);
  check(device == &vk_device && info.stage.module == &vk_module && info.layout == &vk_layout);
  *out = &vk_pipeline; ++pipeline_calls; return pipeline_status;
}

#include "resource_bodies.inc"

void FVulkanDevice::NotifyDeletedComputePipeline(FVulkanComputePipeline* pipeline) {
  check(!device_deletes && GCarlaRHIParents.snapshot().resources > 0);
  PipelineStateCache->NotifyDeletedComputePipeline(pipeline);
  ++notifications;
}
enum class ERHISubmitFlags { None = 0, SubmitToGPU = 1, FlushRHIThread = 2, DeleteResources = 4 };
static ERHISubmitFlags operator|(ERHISubmitFlags left, ERHISubmitFlags right) {
  return static_cast<ERHISubmitFlags>(static_cast<int>(left) | static_cast<int>(right));
}
static void EnumAddFlags(ERHISubmitFlags& left, ERHISubmitFlags right) { left = left | right; }
static bool EnumHasAllFlags(ERHISubmitFlags left, ERHISubmitFlags right) {
  return (static_cast<int>(left) & static_cast<int>(right)) == static_cast<int>(right);
}
namespace EImmediateFlushType {
enum Type { WaitForOutstandingTasksOnly, DispatchToRHIThread, FlushRHIThread, FlushRHIThreadFlushResources };
}
class FRHICommandListImmediate {
 public:
  void ImmediateFlush(EImmediateFlushType::Type, ERHISubmitFlags = ERHISubmitFlags::None);
};
struct FRHICommandListExecutor {
  static void ActualSubmitDeletion(ERHISubmitFlags);
  static FRHICommandListImmediate& GetImmediateCommandList() { static FRHICommandListImmediate value; return value; }
  void WaitForTasks() { fail("unselected wait-only flush"); }
  void Submit(std::initializer_list<int>, ERHISubmitFlags flags) {
    check(cache_locks == 0);
    check(EnumHasAllFlags(flags, ERHISubmitFlags::SubmitToGPU |
                         ERHISubmitFlags::FlushRHIThread | ERHISubmitFlags::DeleteResources));
    ActualSubmitDeletion(flags); // GPU submission/task graph are explicit host shims.
  }
};
static FRHICommandListExecutor GRHICommandList;
#include "resource_flush.inc"
void FDynamicRHI::Flush() {
  check(cache_locks == 0 && IsInGameThread() && GRHIResourceLifetimeRefCount == 0);
  FRHICommandListExecutor::GetImmediateCommandList().ImmediateFlush(
      EImmediateFlushType::FlushRHIThreadFlushResources);
}

#include "resource_entry.inc"

struct Event {
  std::mutex mutex; std::condition_variable cv; bool ready = false;
  void set() { std::lock_guard<std::mutex> lock(mutex); ready = true; cv.notify_all(); }
  void wait() { std::unique_lock<std::mutex> lock(mutex); cv.wait(lock, [&] { return ready; }); }
};
static std::string case_name;
static void* first_address = nullptr;
static carla_parent::Key first_generation;
static carla_parent::ResourceWake<FDynamicRHI> retired_wake;
static void run(bool external, bool lost_wake, bool error) {
  control_thread = std::this_thread::get_id();
  auto vulkan = std::make_unique<FVulkanDynamicRHI>();
  FVulkanDevice device;
  FVulkanPipelineStateCacheManager manager;
  manager.Device = &device; device.PipelineStateCache = &manager; vulkan->Device = &device;
  if (case_name == "rebuild") {
    manager.RebuildCache();
    fail("unsupported cache rebuild returned");
  }
  std::unique_ptr<FDynamicRHI> owner(vulkan.release());
  check(GCarlaRHIParents.publish(owner));
  // Access through a real accepted parent, before reading any owner member.
  FComputePipelineStateRHIRef result;
  FComputeShaderRHIRef shader;
  {
    auto parent = GCarlaRHIParents.enroll();
    GDynamicRHI = parent.access();
    auto getter = parent.borrow_resource();
    if (!first_address) {
      first_address = GDynamicRHI;
      first_generation = getter.key();
      retired_wake = getter.wake();
    } else {
      check(first_address == GDynamicRHI && !getter.access(first_generation));
      const auto epoch = GCarlaRHIParents.snapshot().resource_epoch;
      retired_wake.notify();
      check(GCarlaRHIParents.snapshot().resource_epoch == epoch);
    }
    if (case_name == "unprotected") {
      static_cast<FVulkanDynamicRHI*>(GDynamicRHI)->RHICreateComputeShader({}, {});
      fail("unprotected shader path returned");
    }
    if (case_name == "foreign-getter") {
      carla_parent::Controller<FDynamicRHI> foreign;
      auto foreign_owner = std::make_unique<FDynamicRHI>();
      check(foreign.publish(foreign_owner));
      auto foreign_parent = foreign.enroll();
      foreign_parent.access();
      auto foreign_lease = foreign_parent.borrow_resource();
      static_cast<FVulkanDynamicRHI*>(GDynamicRHI)->GetCarlaComputeDevice(foreign_lease);
      fail("foreign getter returned");
    }
    const uint8 bytes[] = {0, 1, 2, 3};
    shader = RHICreateComputeShader({bytes, 4}, {});
    auto alias = RHICreateComputeShader({bytes, 4}, {});
    check(alias.GetReference() == shader.GetReference());
    parent.result_ready(); parent.consume(); parent.scheduling_complete();
    if (case_name == "consumed-parent") {
      static_cast<FVulkanComputeShader*>(shader.GetReference())->CarlaGetOrCreateComputeHandle(
          &manager.stable_layout, 1, parent);
      fail("consumed parent minted a module lease");
    }
  }
  {
    auto parent = GCarlaRHIParents.enroll();
    auto* protected_owner = parent.access();
    if (case_name == "foreign-shader") {
      carla_parent::Controller<FDynamicRHI> foreign;
      auto foreign_owner = std::make_unique<FDynamicRHI>();
      check(foreign.publish(foreign_owner));
      auto foreign_parent = foreign.enroll();
      foreign_parent.access();
      FRHIComputeShader alien;
      alien.CarlaBindResource(foreign_parent.borrow_resource());
      protected_owner->CarlaCreateComputePipelineState(&alien, parent);
      fail("foreign shader reached Vulkan fields");
    }
    if (use_fallback) static_cast<FVulkanDynamicRHI*>(protected_owner)->CarlaComputeContext->disable();
    pipeline_status = error ? VK_ERROR_INITIALIZATION_FAILED : VK_SUCCESS;
    result = protected_owner->CarlaCreateComputePipelineState(shader, parent);
    check(result->IsValid() == !error);
    parent.result_ready(); parent.consume(); parent.scheduling_complete();
  }
  {
    auto parent = GCarlaRHIParents.enroll();
    auto* protected_owner = parent.access();
    auto hit = protected_owner->CarlaCreateComputePipelineState(shader, parent);
    check(hit.GetReference() == result.GetReference() && pipeline_calls == 1);
    parent.result_ready(); parent.consume(); parent.scheduling_complete();
  }
  shader = {};
  if (!external) result = {};
  Event flushed, released;
  std::thread last_ref;
  if (external) {
    last_ref = std::thread([held = std::move(result), &flushed, &released,
                           expected_layout = &manager.stable_layout]() mutable {
      flushed.wait();
      check(GCarlaRHIParents.snapshot().lifecycle == carla_parent::Lifecycle::Closing);
      auto* pipeline = static_cast<FVulkanComputePipeline*>(held.GetReference());
      check(&pipeline->GetLayout() == expected_layout && pipeline->GetHandle() == &vk_pipeline);
      held = {}; // Actual extracted FRHIResource::Release copies wake while live.
      released.set();
    });
  }
  auto retirement = GCarlaRHIParents.retire(GCarlaRHIParents.key());
  check(retirement.drain_scheduling() && retirement.drain());
  auto* exact_owner = static_cast<FVulkanDynamicRHI*>(retirement.owner());
  int progresses = 0;
  if (case_name == "extended" || case_name == "affinity") {
    if (case_name == "extended") GRHIResourceLifetimeRefCount = 1;
    else control_thread = {};
    PerformResourceProgress(retirement, exact_owner);
    fail("unsupported extended lifetime returned");
  }
  if (case_name == "standard") {
    PerformResourceProgress(retirement, exact_owner);
  } else {
    exact_owner->CarlaDrainComputeResourcesForShutdown(retirement);
    check(retirement.drain_resources([&] {
    check(++progresses < 6);
    FDynamicRHI::Flush();
    if (external && progresses == 1) {
      flushed.set();
      if (lost_wake) released.wait();
    }
    return true;
    }));
  }
  if (external) last_ref.join();
  check(GCarlaRHIParents.cleanup_ready(exact_owner));
  auto inner = exact_owner->CarlaComputeContext->shutdown_and_retire(exact_owner->CarlaOwnerGate);
  check(inner.begin_rhi_device_cleanup() == carla_owner::CleanupStep::Run);
  inner.end_rhi_device_cleanup();
  check(inner.begin_device_destruction() == carla_owner::CleanupStep::Run);
  check(pipeline_enqueues == 1 && module_enqueues == 1 && notifications == 1 &&
        module_calls == 1 && pipeline_calls == 1 && cache_locks == 0);
  ++device_deletes; // CPU ledger for the existing Device deferred Clear / native destroy.
  inner.end_device_destruction();
  check(inner.begin_rhi_tail() == carla_owner::CleanupStep::Run);
  inner.end_rhi_tail(); check(inner.finish());
  check(retirement.cleanup_complete(true) && retirement.destroy());
  GDynamicRHI = nullptr;
}
int main(int argc, char** argv) {
  if (argc != 2) return 2;
  const std::string scenario = argv[1];
  const char* cases[] = {"external", "cache-only", "lost-wake", "error", "fallback",
      "serialized", "standard", "replacement", "foreign-getter", "unprotected",
      "extended", "partial-global", "rebuild", "consumed-parent", "affinity", "foreign-shader"};
  if (std::none_of(std::begin(cases), std::end(cases),
                   [&](const char* value) { return scenario == value; })) return 2;
  if (scenario == "partial-global") {
    struct Probe : FDynamicRHI {
      FComputeShaderRHIRef CarlaCreateComputeShader(TArrayView<const uint8>, const FSHAHash&,
          carla_parent::Permit<FDynamicRHI>&) final {
        fail("unpublished global owner was virtually accessed");
      }
    } unpublished;
    GDynamicRHI = &unpublished;
    RHICreateComputeShader({}, {});
    fail("unpublished shader creation returned");
  }
  case_name = scenario;
  GRHIResourceLifetimeRefCount = 1; // Host policy probe, never a real UE global mutation.
  check(!ActualIncludesExtendedResources());
  GRHIResourceLifetimeRefCount = 0;
  check(ActualIncludesExtendedResources());
  use_fallback = scenario == "fallback";
  serialize_compute = scenario == "serialized";
  run(scenario != "cache-only" && scenario != "standard" && scenario != "replacement",
      scenario == "lost-wake", scenario == "error");
  if (scenario == "replacement") {
    pipeline_calls = 0; module_calls = 0; notifications = 0;
    pipeline_enqueues = 0; module_enqueues = 0; device_deletes = 0;
    run(false, false, false);
  }
  std::puts("SELECTED_COMPUTE_RESOURCE_CPU_PASS");
  return 0;
}
