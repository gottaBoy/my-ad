#include "carla_parent_admission.h"
#include "carla_compute_worker.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <iostream>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <thread>
#include <utility>
#include <vector>

using uint8 = unsigned char;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;
using int32 = std::int32_t;
using int64 = std::int64_t;
using ANSICHAR = char;
using FString = std::string;
template<class T> using TUniquePtr = std::unique_ptr<T>;
template<class T, class... A> auto MakeUnique(A&&... a) {
  return std::make_unique<T>(std::forward<A>(a)...);
}
static void require(bool x) { if (!x) std::abort(); }
static std::vector<std::string> events;
static std::map<std::string, unsigned> live;
static std::string null_at, throw_at;
static std::map<std::string, unsigned> allocation_attempts;
static std::map<std::string, unsigned> event_attempts;
static bool submitted = false, idle = false, native_device = false;
static bool async_compute = true, crash_debug = false, ray_tracing = false;
static unsigned owner_deletes = 0;
static unsigned pipeline_destructor_entries = 0, pipeline_destructor_authorized = 0;
struct Fault {};
static void event(const char* name) {
  events.emplace_back(name);
  const auto attempt = ++event_attempts[name];
  if (throw_at == name || throw_at == std::string(name) + std::to_string(attempt)) {
#if defined(__cpp_exceptions)
    throw Fault{};
#else
    std::abort();
#endif
  }
}
static void* allocate(std::size_t n, const char* name) noexcept {
  const auto attempt = ++allocation_attempts[name];
  if (null_at == name || null_at == std::string(name) + std::to_string(attempt)) return nullptr;
  return std::malloc(n);
}
#define ALLOCATOR(Name) \
  static void* operator new(std::size_t n) noexcept { return allocate(n, Name); } \
  static void operator delete(void* p) noexcept { std::free(p); }
#define check(x) require(bool(x))
#define checkf(x, ...) check(x)
#define ensure(x) check(x)
#define ensureMsgf(x, ...) check(x)
#define UE_LOG(...) ((void)0)
#define LLM_SCOPE_VULKAN(...) ((void)0)
#define TEXT(x) x
#define ZeroVulkanStruct(x, ...) x = {}
#define VULKAN_CPU_ALLOCATOR nullptr
#define VERIFYVULKANRESULT(x) check((x) == VK_SUCCESS)
#define VERIFYVULKANRESULT_EXPANDED(x) VERIFYVULKANRESULT(x)
#define VULKAN_SUPPORTS_GPU_CRASH_DUMPS 1
#define VULKAN_SUPPORTS_VALIDATION_CACHE 1
#define VULKAN_HAS_DEBUGGING_ENABLED 0
#define VULKAN_ENABLE_DUMP_LAYER 0
#define UE_BUILD_DEBUG 0
#define UE_BUILD_DEVELOPMENT 0
#define RHI_NEW_GPU_PROFILER 1
#define MoveTemp(x) std::move(x)
template<class T> T* ResourceCast(T* p) { return p; }
enum class EAllowShrinking { No };
template<class T> struct TArray : std::vector<T> {
  using std::vector<T>::vector;
  int32 Num() const { return int32(this->size()); }
  void Add(const T& x) { this->push_back(x); }
  void Add(T&& x) { this->push_back(std::move(x)); }
  void AddZeroed(std::size_t n) { this->resize(this->size() + n); }
  void AddUninitialized(std::size_t n) { AddZeroed(n); }
  void SetNum(std::size_t n, EAllowShrinking = EAllowShrinking::No) { this->resize(n); }
  T* GetData() { return this->data(); }
  const T* GetData() const { return this->data(); }
  void Reset() { this->clear(); }
  void Empty() { this->clear(); }
};
template<class T> struct StaticArray : std::array<T, 4> {
  int32 Num() const { return 4; }
};
namespace FMemory {
template<class T> void Memzero(T& x) { std::memset(static_cast<void*>(&x), 0, sizeof(x)); }
}
namespace FMath { template<class T> T Max(T a, T b) { return std::max(a, b); } }
struct Var {
  int GetValueOnAnyThread() const { return async_compute; }
  int GetInt() const { return 2; }
};
static Var GRHIAllowAsyncComputeCvar, GAllowPresentOnComputeQueue, var_thread;
struct VarRef { Var* operator->() { return &var_thread; } };
template<class T> using TAutoConsoleVariable = VarRef;
TAutoConsoleVariable<int32> GRHIThreadCvar;
static constexpr int GVulkanTempBlockSize = 64;
struct NativeDevice {}; struct NativeGpu {}; struct NativeQueue {};
struct NativeInstance {}; struct NativeBuffer {}; struct NativeMemory {};
static NativeDevice device_handle; static NativeGpu gpu_handle;
static NativeQueue queue_handle; static NativeInstance instance_handle;
static NativeBuffer buffer_handle; static NativeMemory memory_handle;
using VkDevice = NativeDevice*;
using VkPhysicalDevice = NativeGpu*;
using VkQueue = NativeQueue*;
using VkInstance = NativeInstance*;
using VkBuffer = NativeBuffer*;
using VkDeviceMemory = NativeMemory*;
using VkValidationCacheEXT = void*;
constexpr auto VK_NULL_HANDLE = nullptr;
enum VkResult { VK_SUCCESS, VK_ERROR_INITIALIZATION_FAILED };
enum { VK_QUEUE_GRAPHICS_BIT = 1, VK_QUEUE_COMPUTE_BIT = 2, VK_QUEUE_TRANSFER_BIT = 4,
       VK_BUFFER_USAGE_TRANSFER_DST_BIT = 1, VK_BUFFER_USAGE_TRANSFER_SRC_BIT = 2,
       VK_BUFFER_USAGE_UNIFORM_BUFFER_BIT = 4, VK_BUFFER_USAGE_SHADER_DEVICE_ADDRESS_BIT = 8,
       VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT = 1, VK_MEMORY_PROPERTY_HOST_COHERENT_BIT = 2,
       VULKAN_MEDIUM = 0 };
constexpr uint64 VK_WHOLE_SIZE = ~uint64(0);
constexpr float VULKAN_MEDIUM_PRIORITY = 0;
#define VULKAN_MEMORY_MEDIUM_PRIORITY 0
using VkBufferUsageFlags = uint32;
struct CoreFeatures { int geometryShader = 0; };
struct Features {
  CoreFeatures Core_1_0;
  void Query(VkPhysicalDevice, int) { event("Probe"); }
};
struct VkPhysicalDeviceFeatures2 { void* pNext = nullptr; };
struct VkPhysicalDeviceProperties {
  uint32 vendorID = 0, apiVersion = 0, driverVersion = 0, deviceID = 0, deviceType = 0;
  char deviceName[8]{};
};
struct VkPhysicalDeviceProperties2KHR {
  void* pNext = nullptr; VkPhysicalDeviceProperties properties;
};
using VkPhysicalDeviceProperties2 = VkPhysicalDeviceProperties2KHR;
struct VkPhysicalDeviceIDPropertiesKHR { void* pNext = nullptr; };
struct VkPhysicalDeviceSubgroupProperties { void* pNext = nullptr; };
struct VkQueueFamilyProperties {
  uint32 queueFlags = 0, queueCount = 1, timestampValidBits = 64;
};
struct VkDeviceQueueCreateInfo {
  int sType = 0; uint32 queueFamilyIndex = 0, queueCount = 0; float* pQueuePriorities = nullptr;
};
enum { VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO = 1 };
struct VkDeviceCreateInfo {
  void* pEnabledFeatures = nullptr;
  uint32 enabledExtensionCount = 0, enabledLayerCount = 0, queueCreateInfoCount = 0;
  const char* const* ppEnabledExtensionNames = nullptr;
  const char* const* ppEnabledLayerNames = nullptr;
  VkDeviceQueueCreateInfo* pQueueCreateInfos = nullptr;
};
struct VkExtent2D { uint32 width = 0, height = 0; };
struct VkPhysicalDeviceFragmentShadingRateKHR { VkExtent2D fragmentSize; };
struct VkBufferCreateInfo { uint64 size = 0; uint32 usage = 0; };
struct VkMemoryRequirements { uint32 memoryTypeBits = 1; };
struct Extensions {
  bool HasKHRFragmentShadingRate = false, HasEXTValidationCache = true;
  bool HasKHRShaderAtomicInt64 = false, HasImageAtomicInt64 = false;
  bool HasBufferDeviceAddress = false;
  bool HasRaytracingExtensions() const { return ray_tracing; }
};
class FVulkanDevice;
class FVulkanDynamicRHI;
struct FVulkanDeviceExtension {
  bool InUse() const { return false; }
  const char* GetExtensionName() const { return ""; }
  void PreCreateDevice(VkDeviceCreateInfo&) {}
  void PrePhysicalDeviceFeatures(VkPhysicalDeviceFeatures2&) {}
  void PostPhysicalDeviceFeatures(Extensions&) {}
  void PrePhysicalDeviceProperties(VkPhysicalDeviceProperties2&) {}
  void PostPhysicalDeviceProperties() {}
  static TArray<TUniquePtr<FVulkanDeviceExtension>> GetUESupportedDeviceExtensions(FVulkanDevice*, int) { return {}; }
};
using FVulkanDeviceExtensionArray = TArray<TUniquePtr<FVulkanDeviceExtension>>;
struct FPlatformMisc {
  static void MessageBoxExt(...) {}
  static void RequestExitWithStatus(bool, int) { std::abort(); }
};
namespace EAppMsgType { constexpr int Ok = 0; }
namespace VulkanRHI {
static VkResult vkCreateDevice(VkPhysicalDevice, VkDeviceCreateInfo*, std::nullptr_t, VkDevice* out) {
  event("CreateDevice");
  if (null_at == "driver") return VK_ERROR_INITIALIZATION_FAILED;
  if (null_at == "null-handle") { *out = nullptr; return VK_SUCCESS; }
  *out = &device_handle; native_device = true; return VK_SUCCESS;
}
static void vkDestroyDevice(VkDevice x, std::nullptr_t) {
  require(native_device && x == &device_handle);
  require(!submitted || idle); event("DestroyDevice"); native_device = false;
}
static void vkGetDeviceQueue(VkDevice x, uint32, uint32, VkQueue* out) {
  require(native_device && x); event("QueueGet"); *out = &queue_handle;
}
static void vkGetPhysicalDeviceProperties2(VkPhysicalDevice, VkPhysicalDeviceProperties2KHR*) {}
static void vkGetPhysicalDeviceQueueFamilyProperties(VkPhysicalDevice, uint32* count, VkQueueFamilyProperties* out) {
  *count = 3;
  if (out) {
    out[0].queueFlags = VK_QUEUE_GRAPHICS_BIT | VK_QUEUE_COMPUTE_BIT;
    out[1].queueFlags = VK_QUEUE_COMPUTE_BIT;
    out[2].queueFlags = VK_QUEUE_TRANSFER_BIT;
  }
}
static void vkGetPhysicalDeviceFeatures2(VkPhysicalDevice, VkPhysicalDeviceFeatures2*) {}
static void vkGetPhysicalDeviceFragmentShadingRatesKHR(VkPhysicalDevice, uint32* n, VkPhysicalDeviceFragmentShadingRateKHR*) { *n = 0; }
static VkResult vkCreateBuffer(VkDevice x, VkBufferCreateInfo*, std::nullptr_t, VkBuffer* out) {
  require(x && native_device); event("CrashBuffer"); *out = &buffer_handle; return VK_SUCCESS;
}
static void vkDestroyBuffer(VkDevice x, VkBuffer, std::nullptr_t) { require(x && native_device); event("DestroyCrashBuffer"); }
static void vkGetBufferMemoryRequirements(VkDevice, VkBuffer, VkMemoryRequirements*) {}
static VkResult vkBindBufferMemory(VkDevice, VkBuffer, VkDeviceMemory, int) { return VK_SUCCESS; }
static VkResult vkDeviceWaitIdle(VkDevice x) { require(x && native_device); idle = true; event("Idle"); return VK_SUCCESS; }
static void* vkGetDeviceProcAddr(VkDevice, const char*) { return nullptr; }
static void vkDestroyInstance(VkInstance, std::nullptr_t) { event("DestroyInstance"); }
static void vkDestroySampler(VkDevice, void*, std::nullptr_t) { event("DestroySampler"); }
}
using PFN_vkDestroyValidationCacheEXT = void(*)(VkDevice, VkValidationCacheEXT, std::nullptr_t);
struct Leaf {
  explicit Leaf(const char* n) : name(n) { ++live[name]; event(n); }
  ~Leaf() { require(live[name]); --live[name]; events.push_back("Delete" + name); }
  std::string name;
};
struct Manager {
  const char* name; bool initialized = false;
  explicit Manager(const char* n, FVulkanDevice* = nullptr) : name(n) {}
  void Init(FVulkanDevice* = nullptr) { event(name); require(native_device); initialized = true; }
  void Deinit() { if (initialized) { require(native_device); events.push_back(std::string("Deinit") + name); initialized = false; } }
};
struct Allocation : Leaf {
  Allocation() : Leaf("CrashAllocation") {}
  void* Map(uint64, int) { static uint32 entry; return &entry; }
  void Unmap() { event("Unmap"); }
  VkDeviceMemory GetHandle() const { return &memory_handle; }
};
struct DeviceMemory : Manager {
  DeviceMemory() : Manager("DeviceMemory") {}
  ~DeviceMemory() { Deinit(); }
  uint64 GetTotalMemory(bool) const { return uint64(1024) * 1024 * 1024; }
  template<class... A> Allocation* Alloc(A...) { return new Allocation; }
  void Free(Allocation* x) { delete x; }
};
struct Memory : Manager { explicit Memory(FVulkanDevice* d) : Manager("Memory", d) {} ~Memory() { Deinit(); } };
struct Fence : Manager { Fence() : Manager("Fence") {} };
struct Staging : Manager { Staging() : Manager("Staging") {} };
struct Deferred {
  explicit Deferred(FVulkanDevice*) {}
  void Clear() { require(native_device); event("DeferredClear"); }
};
struct FVulkanRenderPassManager : Leaf {
  ALLOCATOR("RenderPass")
  explicit FVulkanRenderPassManager(FVulkanDevice*) : Leaf("RenderPass") {}
};
struct FVulkanDescriptorSetCache : Leaf {
  ALLOCATOR("DescriptorCache")
  explicit FVulkanDescriptorSetCache(FVulkanDevice*) : Leaf("DescriptorCache") {}
};
struct FVulkanDescriptorPoolsManager : Leaf {
  ALLOCATOR("DescriptorPools")
  FVulkanDescriptorPoolsManager() : Leaf("DescriptorPools") {}
  void Init(FVulkanDevice*) { event("DescriptorPoolsInit"); }
};
struct FVulkanBindlessDescriptorManager : Leaf {
  ALLOCATOR("Bindless")
  explicit FVulkanBindlessDescriptorManager(FVulkanDevice*) : Leaf("Bindless") {}
  void Init() { event("BindlessInit"); }
  void Deinit() { event("BindlessDeinit"); }
};
struct FVulkanPipelineStateCacheManager : Leaf {
  ALLOCATOR("Pipeline")
  FVulkanDevice* Device;
  explicit FVulkanPipelineStateCacheManager(FVulkanDevice* InDevice)
      : Leaf("Pipeline"), Device(InDevice) {}
  ~FVulkanPipelineStateCacheManager();
  void InitAndLoad(const TArray<FString>&) { event("PipelineLoad"); }
  void CarlaReleaseComputeCache() { event("PipelineCacheRelease"); }
};
struct Factory { void CarlaReleaseComputeCache() { event("ShaderCacheRelease"); } };
struct FVulkanSamplerState : Leaf { void* Sampler = nullptr; FVulkanSamplerState() : Leaf("Sampler") {} };
struct SamplerRef {
  std::shared_ptr<FVulkanSamplerState> object;
  FVulkanSamplerState* GetReference() const { return object.get(); }
};
struct Pair { SamplerRef Value; };
struct SamplerMap : TArray<Pair> {};
struct FSamplerStateInitializerRHI { explicit FSamplerStateInitializerRHI(int) {} };
enum { SF_Point, PF_B8G8R8A8 };
struct FClearValueBinding { static constexpr int None = 0; };
enum class ETextureCreateFlags { RenderTargetable = 1, ShaderResource = 2 };
static ETextureCreateFlags operator|(ETextureCreateFlags a, ETextureCreateFlags b) { return ETextureCreateFlags(int(a) | int(b)); }
enum class ERHIAccess { SRVMask, CopySrc };
struct FRHITextureCreateDesc {
  static FRHITextureCreateDesc Create2D(const char*, int, int, int) { return {}; }
  FRHITextureCreateDesc& SetClearValue(int) { return *this; }
  FRHITextureCreateDesc& SetFlags(ETextureCreateFlags) { return *this; }
  FRHITextureCreateDesc& SetInitialState(ERHIAccess) { return *this; }
};
struct FVulkanTexture : Leaf {
  ALLOCATOR("Texture")
  FVulkanTexture(FVulkanDevice&, const FRHITextureCreateDesc&, std::nullptr_t) : Leaf("Texture") {}
};
struct FVulkanRayTracingCompactionRequestHandler : Leaf {
  ALLOCATOR("RayTracing")
  explicit FVulkanRayTracingCompactionRequestHandler(FVulkanDevice*) : Leaf("RayTracing") {}
};
struct FTaskGraphInterface {
  static FTaskGraphInterface& Get() { static FTaskGraphInterface x; return x; }
  int GetNumWorkerThreads() const { return 2; }
};
static bool RHISupportsRayTracing(int) { return ray_tracing; }
static int GMaxRHIShaderPlatform = 0;
static int GMaxCrashBufferEntries = 8;
namespace UE { namespace RHI { static bool UseGPUCrashDebugging() { return crash_debug; } } }
struct FVulkanPlatform {
  static void InitDevice(FVulkanDevice*) { event("Platform"); }
  static void PostInitGPU(const FVulkanDevice&) { event("Post"); }
  static TArray<FString> GetPSOCacheFilenames() { return {}; }
  static void NotifyFoundDeviceLayersAndExtensions(...) {}
  static void OverridePlatformHandlers(bool) { event("PlatformHandlers"); }
  static void FreeVulkanLibrary() { event("FreeLibrary"); }
};
namespace VulkanRHI {
static FString GetPipelineCacheFilename() { return "fixed"; }
struct FTempBlockAllocator : Leaf {
  FTempBlockAllocator(FVulkanDevice*, int, uint32, uint32) : Leaf("TempAllocator") {}
};
}
struct FVulkanChunkedPipelineCacheManager {
  static void Init() { event("Chunked"); }
  static void Shutdown() { event("ChunkedShutdown"); }
};
static void LoadValidationCache(VkDevice, VkValidationCacheEXT&) { event("Validation"); }
static bool UseVulkanDescriptorCache() { return true; }
static int DelayAcquireBackBuffer() { return 0; }
static int GVulkanDelayAcquireImage = 0;
static VkExtent2D GetBestMatchedShadingRateExtents(uint32, const TArray<VkPhysicalDeviceFragmentShadingRateKHR>&) { return {}; }
enum class EGpuVendorId { Unknown, Test };
static EGpuVendorId RHIConvertToGpuVendorId(uint32) { return EGpuVendorId::Test; }

class FDynamicRHI { public: virtual ~FDynamicRHI() { ++owner_deletes; } };
bool construction_backend_denied(carla_parent::Construction<FDynamicRHI>&);
bool construction_backend_abandon(std::optional<carla_parent::Construction<FDynamicRHI>>&);
static carla_parent::Controller<FDynamicRHI> GCarlaRHIParents;
static FVulkanDynamicRHI* GVulkanRHI;
static bool GIsRHIInitialized = false, GIsThreadedRendering = false, GIsCriticalError = false;
static bool IsInGameThread() { return true; }
static bool IsInRenderingThread() { return true; }
struct JoinObserver : carla_compute::Observer {
  void on_workers_joined() noexcept override { events.push_back("Join"); }
} observer;
namespace carla_ue {
struct Snap { int value; };
struct Backend {
  carla_compute::BackendReply<int> operator()(const Snap& x) const noexcept { return {x.value}; }
};
struct Classify { carla_compute::ResultClass operator()(int) const noexcept { return carla_compute::ResultClass::Healthy; } };
class ComputeContext {
 public:
  carla_compute::Service<Snap, Backend, Classify> service{{}, {}, &observer};
  bool shutdown() { return service.shutdown(); }
  carla_owner::Retirement shutdown_and_retire(const carla_owner::Gate& gate) { return service.shutdown_and_retire(gate); }
  void run(const carla_owner::Gate& gate) {
    auto producer = gate.register_producer();
    auto token = gate.enter(gate.key(), producer);
    require(token.first_access());
    decltype(service)::Permit permit(service, token);
    auto submitted_job = service.submit(permit, Snap{17});
    require(submitted_job.outcome == carla_compute::Outcome::Accepted);
    require(submitted_job.ticket.consume().driver == 17);
    permit.finish();
  }
};
}
class FVulkanCommandListContext;
struct LayoutManager { LayoutManager(bool, void*) {} };
class FVulkanQueue {
 public:
  ALLOCATOR("Queue")
  FVulkanQueue(FVulkanDevice*, uint32);
  ~FVulkanQueue();
  uint32 GetFamilyIndex() const { return FamilyIndex; }
  void FillSupportedStageBits() {}
  VkQueue Queue; uint32 FamilyIndex, QueueIndex; FVulkanDevice* Device;
  void* LastSubmittedCmdBuffer; uint64 LastSubmittedCmdBufferFenceCounter, SubmitCounter = 0;
  ::LayoutManager LayoutManager;
};
struct Pending : Leaf {
  Pending(FVulkanDevice*, FVulkanCommandListContext&) : Leaf("Pending") {}
};
using FVulkanPendingGfxState = Pending;
using FVulkanPendingComputeState = Pending;
struct CommandBuffer {};
struct FVulkanCommandBufferManager : Leaf {
  FVulkanCommandBufferManager(FVulkanDevice*, FVulkanCommandListContext*) : Leaf("CommandBuffers") {}
  void Init(FVulkanCommandListContext*) {}
  CommandBuffer* GetActiveCmdBuffer() { static CommandBuffer x; return &x; }
  void SubmitActiveCmdBuffer() { submitted = true; event("Submit"); }
  void PrepareForNewActiveCommandBuffer() {}
  void RefreshFenceStatus() { event("RefreshFences"); }
};
struct Slots { static Slots& Get() { static Slots x; return x; } int GetSlotCount() const { return 1; } };
using FUniformBufferStaticSlotRegistry = Slots;
class FVulkanCommandListContext {
 public:
  ALLOCATOR("Context")
  FVulkanCommandListContext(FVulkanDynamicRHI*, FVulkanDevice*, FVulkanQueue*, FVulkanCommandListContext*);
  virtual ~FVulkanCommandListContext();
  void ReleasePendingState();
  bool IsImmediate() const { return Immediate == nullptr; }
  FVulkanCommandBufferManager* GetCommandBufferManager() { return CommandBufferManager; }
  void WriteBeginTimestamp(CommandBuffer*) {}
  FVulkanDynamicRHI* RHI; FVulkanCommandListContext* Immediate;
  FVulkanDevice* Device; FVulkanQueue* Queue;
  bool bSubmitAtNextSafePoint; FVulkanCommandBufferManager* CommandBufferManager;
  Pending* PendingGfxState; Pending* PendingComputeState; uint64 FrameCounter;
  VulkanRHI::FTempBlockAllocator* TempBlockAllocator;
  TArray<int> GlobalUniformBuffers;
};
class FVulkanCommandListContextImmediate : public FVulkanCommandListContext {
 public:
  ALLOCATOR("Immediate")
  FVulkanCommandListContextImmediate(FVulkanDynamicRHI*, FVulkanDevice*, FVulkanQueue*);
};
struct Limits { uint32 minUniformBufferOffsetAlignment = 16; };
using FVulkanOcclusionQueryPool = Leaf;
class FVulkanDevice {
 public:
#include "initgpu_fields.inc"
  FVulkanDevice(FVulkanDynamicRHI*, VkPhysicalDevice);
  ~FVulkanDevice();
  void InitGPU();
  void CreateDevice(TArray<const ANSICHAR*>&, FVulkanDeviceExtensionArray&);
  void Destroy(); void PrepareForDestroy(); void WaitUntilIdle();
  VkDevice GetInstanceHandle() const { return Device; }
  const carla_owner::Gate& GetCarlaOwnerGate() const { return CarlaOwnerGate; }
  Extensions& GetOptionalExtensions() { return OptionalDeviceExtensions; }
  Limits& GetLimits() { static Limits x; return x; }
  DeviceMemory& GetDeviceMemoryManager() { return DeviceMemoryManager; }
  FVulkanCommandListContextImmediate& GetImmediateContext() { require(ImmediateContext); return *ImmediateContext; }
  Factory& GetShaderFactory() { return ShaderFactory; }
  void SetupFormats() { event("Formats"); }
  void SetupDrawMarkers() { event("DrawMarkers"); }
  void ChooseVariableRateShadingMethod() {}
  void CleanUpRayTracing() { delete RayTracingCompactionRequestHandler; RayTracingCompactionRequestHandler = nullptr; }
  static TArray<const ANSICHAR*> SetupDeviceLayers(VkPhysicalDevice, FVulkanDeviceExtensionArray&) { return {}; }
  const carla_owner::Gate CarlaOwnerGate;
  VkDevice Device;
  DeviceMemory DeviceMemoryManager;
  Memory MemoryManager;
  Deferred DeferredDeletionQueue;
  Fence FenceManager;
  Staging StagingManager;
#include "initgpu_renderpass_field.inc"
  Leaf* TransientHeapCache = nullptr;
  FVulkanDescriptorSetCache* DescriptorSetCache = nullptr;
  FVulkanDescriptorPoolsManager* DescriptorPoolsManager = nullptr;
  FVulkanBindlessDescriptorManager* BindlessDescriptorManager = nullptr;
  Factory ShaderFactory;
  FVulkanSamplerState* DefaultSampler;
  FVulkanTexture* DefaultTexture;
  VkPhysicalDevice Gpu; FVulkanDynamicRHI* RHI = nullptr;
  VkPhysicalDeviceProperties GpuProps;
  VkPhysicalDeviceIDPropertiesKHR GpuIdProps;
  VkPhysicalDeviceSubgroupProperties GpuSubgroupProps;
  int FormatProperties[4]{}, PixelFormatComponentMapping[4]{};
  EGpuVendorId VendorId;
  Features PhysicalDeviceFeatures;
  Extensions OptionalDeviceExtensions;
  TArray<const ANSICHAR*> DeviceExtensions;
  TArray<VkQueueFamilyProperties> QueueFamilyProps;
  TArray<VkPhysicalDeviceFragmentShadingRateKHR> FragmentShadingRates;
  StaticArray<VkExtent2D> FragmentSizeMap;
  FVulkanQueue *GfxQueue, *ComputeQueue, *TransferQueue, *PresentQueue;
  bool bAsyncComputeQueue = false;
  uint64 TimestampValidBitsMask = 0;
  FVulkanCommandListContextImmediate *ImmediateContext, *ComputeContext;
  TArray<FVulkanCommandListContext*> CommandContexts;
  FVulkanPipelineStateCacheManager* PipelineStateCache;
  TArray<Leaf*> UsedOcclusionQueryPools, FreeOcclusionQueryPools;
  struct { VkBuffer Buffer = nullptr; ::Allocation* Allocation = nullptr; } CrashMarker;
  VkValidationCacheEXT ValidationCache = nullptr;
  FVulkanRayTracingCompactionRequestHandler* RayTracingCompactionRequestHandler = nullptr;
  ::SamplerMap SamplerMap;
};
static SamplerRef RHICreateSamplerState(const FSamplerStateInitializerRHI&);
static bool GSupportsTimestampRenderQueries = false;
struct FParse { static bool Param(const char*, const char*) { return false; } };
struct FCommandLine { static const char* Get() { return ""; } };
struct FVulkanVertexDeclaration { static void EmptyCache() { event("VertexCache"); } };
struct FRenderResource {
  static void InitPreRHIResources() { event("PreResources"); }
  static void ReleaseRHIForAllResources() { event("ReleaseRHIResources"); }
};
enum class EImmediateFlushType { FlushRHIThreadFlushResources };
struct FRHICommandListImmediate {
  static FRHICommandListImmediate& Get() { static FRHICommandListImmediate x; return x; }
  void ImmediateFlush(EImmediateFlushType) { event("FlushResources"); }
};
struct FRHICommandListExecutor {
  static FRHICommandListImmediate& GetImmediateCommandList() { return FRHICommandListImmediate::Get(); }
};
struct Config { void GetInt(const char*, const char*, int32& out, int) { out = 0; } };
static Config config; static Config* GConfig = &config; static int GEngineIni = 0;
static int32 GPoolSizeVRAMPercentage = 0;
static std::int64_t GTexturePoolSize = 0;
static bool GRHISupportsMultithreading, GRHISupportsMultithreadedResources;
static bool GRHISupportsPipelineFileCache, GRHISupportsPSOPrecaching;
static bool GRHISupportsAsyncTextureCreation = true, GRHINeedsExtraDeletionLatency = false;
static std::size_t GRHITransitionPrivateData_SizeInBytes, GRHITransitionPrivateData_AlignInBytes;
static int GRHIMergeableAccessMask = 0;
static Var CVarAllowVulkanPSOPrecache, CVarEnableVulkanPSOFileCacheWhenPrecachingActive;
static struct { bool SupportsBarycentricsSemantic = false; } GRHIGlobals;
struct FVulkanPipelineBarrier {};
static void EnumRemoveFlags(int&, ERHIAccess) {}
struct IHeadMountedDisplayModule {
  static bool IsAvailable() { return false; }
  static IHeadMountedDisplayModule& Get() { static IHeadMountedDisplayModule x; return x; }
  bool IsStandaloneStereoOnlyDevice() const { return false; }
};
struct ConsoleValue { int GetValueOnAnyThread() const { return 2; } };
struct IConsoleManager {
  static IConsoleManager& Get() { static IConsoleManager x; return x; }
  ConsoleValue* FindTConsoleVariableDataInt(const char*) { static ConsoleValue x; return &x; }
  void UnregisterConsoleObject(int) { event("Unregister"); }
};
struct FGenericPlatformMath { static float TruncToFloat(float f) { return std::trunc(f); } };
class FVulkanDynamicRHI : public FDynamicRHI {
 public:
#include "initgpu_rhi_fields.inc"
  FVulkanDynamicRHI();
  ~FVulkanDynamicRHI();
  void Init(); void InitInstance(); void Shutdown();
  void CarlaInitializeConstruction(carla_parent::Construction<FDynamicRHI>&);
  void CarlaDrainComputeResourcesForShutdown(carla_parent::Retirement<FDynamicRHI>&);
  const carla_owner::Gate& GetCarlaOwnerGate() const { return CarlaOwnerGate; }
  int GetApiVersion() const { return 1; }
  void SetupValidationRequests() { event("ValidationRequests"); }
  void CreateInstance() { event("Instance"); if (null_at != "Instance") Instance = &instance_handle; }
  void SelectDevice() { event("SelectDevice"); if (null_at != "SelectDevice") Device = new FVulkanDevice(this, &gpu_handle); }
  static void SavePipelineCache() { event("Save"); }
  VkInstance Instance;
  carla_owner::Gate CarlaOwnerGate{1};
  std::unique_ptr<carla_ue::ComputeContext> CarlaComputeContext;
  FVulkanDevice* Device;
  void* DrawingViewport;
  bool bIsStandaloneStereoDevice = false;
  void* HMDVulkanExtensions = nullptr;
  int SavePipelineCacheCmd = 1, RebuildPipelineCacheCmd = 2;
};
static void EmptyCachedBoundShaderStates() { event("BoundCache"); }
static void FlushRenderingCommands() { event("FlushRendering"); }
static SamplerRef RHICreateSamplerState(const FSamplerStateInitializerRHI&) {
  if (null_at == "Sampler") return {};
  SamplerRef x{std::make_shared<FVulkanSamplerState>()};
  GVulkanRHI->Device->SamplerMap.Add(Pair{x});
  return x;
}

FVulkanPipelineStateCacheManager::~FVulkanPipelineStateCacheManager() {
  ++pipeline_destructor_entries;
#include "initgpu_pipeline_destructor_guard.inc"
  ++pipeline_destructor_authorized;
}

#include "initgpu_bodies.inc"
// The capability/memory/stereo tail in CarlaInit is exact. The platform-wide
// capability middle of InitInstance is a named opaque leaf in this fixture.
#include "initgpu_instance.inc"

static std::unique_ptr<FDynamicRHI> create_owner() {
  auto result = std::make_unique<FVulkanDynamicRHI>();
  GVulkanRHI = result.get();
  return result;
}
static void normal(bool alias) {
  async_compute = !alias;
  crash_debug = true;
  ray_tracing = true;
  auto object = create_owner();
  auto construction = GCarlaRHIParents.adopt_for_construction(object);
  require(construction && !object && !GCarlaRHIParents.enroll());
  GVulkanRHI->CarlaInitializeConstruction(*construction);
  require(GIsRHIInitialized && GTexturePoolSize == 2 * 1024 * 1024);
  require(GVulkanRHI->Device->CarlaInitGPUComplete(*construction, *GVulkanRHI));
  if (alias) require(GVulkanRHI->Device->ComputeContext == GVulkanRHI->Device->ImmediateContext);
  else require(GVulkanRHI->Device->ComputeContext != GVulkanRHI->Device->ImmediateContext);
  GVulkanRHI->CarlaComputeContext->run(GVulkanRHI->CarlaOwnerGate);
  require(construction->publish());
  auto retirement = GCarlaRHIParents.retire(construction->key());
  require(retirement.drain_scheduling() && retirement.drain());
  GVulkanRHI->CarlaDrainComputeResourcesForShutdown(retirement);
  require(retirement.drain_resources([] { FRHICommandListImmediate::Get().ImmediateFlush(EImmediateFlushType::FlushRHIThreadFlushResources); return true; }));
  GVulkanRHI->Shutdown();
  require(!native_device && !GIsRHIInitialized && idle && !GVulkanRHI->Device);
  require(retirement.cleanup_complete(true) && retirement.destroy() && owner_deletes == 1);
  require(pipeline_destructor_entries == 1 && pipeline_destructor_authorized == 1);
  auto position = [](const char* x) {
    auto it = std::find(events.begin(), events.end(), x);
    require(it != events.end()); return std::size_t(it - events.begin());
  };
  require(position("Join") < position("PipelineCacheRelease"));
  require(position("ShaderCacheRelease") < position("Idle"));
  require(position("Idle") < position("DestroyDevice"));
  require(position("DestroyDevice") < position("DestroyInstance"));
  for (const auto& pair : live) require(pair.second == 0);
}

static void null_failure(const char* stage) {
  auto object = create_owner();
  auto construction = GCarlaRHIParents.adopt_for_construction(object);
  require(bool(construction));
  null_at = stage;
  ray_tracing = !std::strcmp(stage, "RayTracing");
  const bool ready = GVulkanRHI->Device->CarlaTryInitGPU(*construction, *GVulkanRHI);
  require(!ready);
  const bool before_pipeline = !std::strncmp(stage, "Queue", 5) || !std::strcmp(stage, "RenderPass") ||
      !std::strcmp(stage, "DescriptorCache") || !std::strcmp(stage, "DescriptorPools") ||
      !std::strcmp(stage, "Bindless") || !std::strcmp(stage, "Pipeline");
  if (before_pipeline) {
    require(GVulkanRHI->Device->CarlaGpuState == FVulkanDevice::ECarlaGpuState::RolledBack);
    require(!native_device && !submitted);
    require(GVulkanRHI->Device->CarlaRollbackInitGPU(*construction, *GVulkanRHI));
    auto lease = construction->borrow_resource();
    require(lease && !GVulkanRHI->Device->CarlaRollbackInitGPU(*construction, *GVulkanRHI));
    lease = {};
    require(GVulkanRHI->Device->CarlaRollbackInitGPU(*construction, *GVulkanRHI));
    GVulkanRHI->Device->Destroy();
    GVulkanRHI->Device->Destroy();
    require(pipeline_destructor_entries == 0 && pipeline_destructor_authorized == 0);
    for (const auto& pair : live) require(pair.second == 0);
    auto position = [](const char* name) {
      auto it = std::find(events.begin(), events.end(), name);
      require(it != events.end()); return std::size_t(it - events.begin());
    };
    if (std::find(events.begin(), events.end(), "BindlessDeinit") != events.end()) {
      require(position("BindlessDeinit") < position("DeleteBindless"));
      require(position("DeleteBindless") < position("DeleteDescriptorPools"));
      require(position("DeleteDescriptorPools") < position("DeleteRenderPass"));
    }
    require(position("DeferredClear") < position("DestroyDevice"));
    if (std::find(events.begin(), events.end(), "DeinitStaging") != events.end()) {
      require(position("DeinitStaging") < position("DeferredClear"));
      require(position("DeferredClear") < position("DeinitFence"));
      require(position("DeinitFence") < position("DeinitMemory"));
      require(position("DeinitMemory") < position("DeinitDeviceMemory"));
      require(position("DeinitDeviceMemory") < position("DestroyDevice"));
    }
  } else {
    auto* device = GVulkanRHI->Device;
    require(device->CarlaGpuState == FVulkanDevice::ECarlaGpuState::Failed);
    require(pipeline_destructor_entries == 0 && pipeline_destructor_authorized == 0);
    if (!std::strcmp(stage, "Immediate1")) {
      // Construction cannot authorize the real A/H pipeline destructor.
      require(native_device && !submitted && !device->ImmediateContext);
      require(device->PipelineStateCache && device->BindlessDescriptorManager &&
              device->DescriptorPoolsManager && device->DescriptorSetCache && device->RenderPassManager &&
              device->GfxQueue && device->ComputeQueue && device->TransferQueue);
      require(device->DeviceMemoryManager.initialized && device->MemoryManager.initialized &&
              device->FenceManager.initialized && device->StagingManager.initialized);
      require(live["Pipeline"] == 1 && live["Bindless"] == 1 &&
              live["DescriptorPools"] == 1 && live["DescriptorCache"] == 1 && live["RenderPass"] == 1);
      require(device->GetCarlaOwnerGate().snapshot().lifecycle == carla_owner::Lifecycle::Open &&
              !device->GetCarlaOwnerGate().owns_device_destruction());
      const auto retained_events = events;
      const auto retained_live = live;
      require(!device->CarlaRollbackInitGPU(*construction, *GVulkanRHI));
      require(!device->CarlaRollbackInitGPU(*construction, *GVulkanRHI));
      require(events == retained_events && live == retained_live &&
              pipeline_destructor_entries == 0 && native_device && owner_deletes == 0);
    } else {
      require(native_device && submitted); // No pretend rollback of queued work.
    }
  }
  require(construction->fail() && !construction->publish() && owner_deletes == 0);
  require(!GCarlaRHIParents.enroll());
}

static void null_handle() {
  auto object = create_owner();
  auto construction = GCarlaRHIParents.adopt_for_construction(object);
  null_at = "null-handle";
  require(!GVulkanRHI->Device->CarlaTryInitGPU(*construction, *GVulkanRHI));
  require(GVulkanRHI->Device->CarlaGpuState == FVulkanDevice::ECarlaGpuState::Failed);
  require(!native_device && !submitted && allocation_attempts["Queue"] == 0);
  require(construction->fail() && !construction->publish() && owner_deletes == 0);
}

static void rejected_capability(const std::string& mode) {
  auto object = create_owner();
  auto construction = GCarlaRHIParents.adopt_for_construction(object);
  require(bool(construction));
  auto* device = GVulkanRHI->Device;
  require(!device->RenderPassManager && device->CarlaGpuCompleted == 0);
  if (mode == "resource-held") {
    auto lease = construction->borrow_resource();
    require(bool(lease));
    null_at = "RenderPass";
    require(!device->CarlaTryInitGPU(*construction, *GVulkanRHI));
    require(device->CarlaGpuState == FVulkanDevice::ECarlaGpuState::Failed && native_device && !submitted);
    require(lease.access() == GVulkanRHI && construction->fail() && lease.access() == GVulkanRHI);
    return;
  }
  if (mode == "closed-cap") {
    require(GCarlaRHIParents.close(construction->key()) == carla_parent::CloseResult::Failed);
    require(!device->CarlaTryInitGPU(*construction, *GVulkanRHI));
  } else {
    carla_parent::Controller<FDynamicRHI> foreign;
    std::unique_ptr<FDynamicRHI> other = std::make_unique<FVulkanDynamicRHI>();
    auto* owner = static_cast<FVulkanDynamicRHI*>(other.get());
    auto cap = foreign.adopt_for_construction(other);
    require(bool(cap));
    require(!device->CarlaTryInitGPU(*cap, *GVulkanRHI));
    require(!device->CarlaTryInitGPU(*cap, *owner));
    require(cap->fail());
    require(construction->fail());
  }
  require(device->CarlaGpuState == FVulkanDevice::ECarlaGpuState::Fresh &&
          device->CarlaGpuCompleted == 0 && !native_device && !submitted);
}

static void opaque_failure(const char* stage) {
  auto object = create_owner();
  auto construction = GCarlaRHIParents.adopt_for_construction(object);
  require(bool(construction));
  throw_at = stage;
  crash_debug = true;
  ray_tracing = true;
#if defined(__cpp_exceptions)
  bool caught = false;
  try { GVulkanRHI->Device->CarlaTryInitGPU(*construction, *GVulkanRHI); }
  catch (const Fault&) { caught = true; }
  require(caught && GVulkanRHI->Device->CarlaGpuState == FVulkanDevice::ECarlaGpuState::Failed);
  require(owner_deletes == 0 && construction->fail() && !construction->publish());
#else
  GVulkanRHI->Device->CarlaTryInitGPU(*construction, *GVulkanRHI);
  std::abort();
#endif
}

static void rhi_opaque_failure(const char* stage) {
  auto object = create_owner();
  auto construction = GCarlaRHIParents.adopt_for_construction(object);
  throw_at = stage;
#if defined(__cpp_exceptions)
  bool caught = false;
  try { GVulkanRHI->CarlaInitializeConstruction(*construction); }
  catch (const Fault&) { caught = true; }
  require(caught && owner_deletes == 0 && !construction->publish() &&
          !GCarlaRHIParents.enroll());
  require(GVulkanRHI->CarlaRhiInit == FVulkanDynamicRHI::ECarlaRhiInit::Failed);
  require(GVulkanRHI->Device->CarlaGpuState == FVulkanDevice::ECarlaGpuState::Ready);
  require(GCarlaRHIParents.snapshot().lifecycle == carla_parent::Lifecycle::Failed);
#else
  GVulkanRHI->CarlaInitializeConstruction(*construction);
  std::abort();
#endif
}

static void backend_abandon() {
  auto object = create_owner();
  auto construction = GCarlaRHIParents.adopt_for_construction(object);
  struct Snapshot {};
  struct Backend {
    decltype(construction)* capability;
    carla_compute::BackendReply<bool> operator()(const Snapshot&) const noexcept {
      return {construction_backend_abandon(*capability)};
    }
  };
  struct Classifier {
    carla_compute::ResultClass operator()(bool) const noexcept { return carla_compute::ResultClass::Healthy; }
  };
  using Service = carla_compute::Service<Snapshot, Backend, Classifier>;
  Service service(Backend{&construction}, {});
  auto producer = GVulkanRHI->CarlaOwnerGate.register_producer();
  {
    auto token = GVulkanRHI->CarlaOwnerGate.enter(GVulkanRHI->CarlaOwnerGate.key(), producer);
    require(token.first_access());
    Service::Permit permit(service, token);
    auto submission = service.submit(permit, Snapshot{});
    require(submission.outcome == carla_compute::Outcome::Accepted && submission.ticket.consume().driver);
    permit.finish();
  }
  require(service.shutdown());
  const auto state = GCarlaRHIParents.snapshot();
  require(state.lifecycle == carla_parent::Lifecycle::Failed &&
          state.failure == carla_parent::Failure::AbandonedConstruction &&
          state.constructions == 0 && !state.parents && !state.resources);
  require(!construction && owner_deletes == 0 && !GCarlaRHIParents.cleanup_ready(GVulkanRHI) &&
          GCarlaRHIParents.retire(state.key).kind() == carla_parent::RetirementKind::Failed);
}

static void backend_denial() {
  auto object = create_owner();
  auto construction = GCarlaRHIParents.adopt_for_construction(object);
  require(bool(construction));
  struct Snapshot {};
  struct Backend {
    carla_parent::Construction<FDynamicRHI>* construction;
    carla_compute::BackendReply<bool> operator()(const Snapshot&) const noexcept {
      const bool denied = construction_backend_denied(*construction);
      const bool stage = !GVulkanRHI->Device->CarlaTryInitGPU(*construction, *GVulkanRHI);
      return {denied && stage};
    }
  };
  struct Classifier {
    carla_compute::ResultClass operator()(bool) const noexcept { return carla_compute::ResultClass::Healthy; }
  };
  using Service = carla_compute::Service<Snapshot, Backend, Classifier>;
  Service service(Backend{&*construction}, {});
  auto producer = GVulkanRHI->CarlaOwnerGate.register_producer();
  {
    auto token = GVulkanRHI->CarlaOwnerGate.enter(GVulkanRHI->CarlaOwnerGate.key(), producer);
    require(token.first_access());
    Service::Permit permit(service, token);
    auto submission = service.submit(permit, Snapshot{});
    require(submission.outcome == carla_compute::Outcome::Accepted);
    require(submission.ticket.consume().driver == true);
    permit.finish();
  }
  {
    auto token = GVulkanRHI->CarlaOwnerGate.enter(GVulkanRHI->CarlaOwnerGate.key(), producer);
    require(token.first_access());
    Service::Permit permit(service, token);
    require(service.fallback(permit, Snapshot{}).driver == true); // Actual caller BackendScope.
    permit.finish();
  }
  require(service.shutdown());
  require(GVulkanRHI->Device->CarlaGpuState == FVulkanDevice::ECarlaGpuState::Fresh);
  require(!native_device && !submitted && GCarlaRHIParents.snapshot().constructions == 1);
  require(construction->fail());
}

int main(int argc, char** argv) {
  if (argc != 2) return 2;
  const std::string mode = argv[1];
  if (mode == "normal" || mode == "alias") normal(mode == "alias");
  else if (mode == "null-handle") null_handle();
  else if (mode.rfind("null-", 0) == 0) {
    null_failure(mode.c_str() + 5);
    if (mode == "null-Immediate1") {
      require(GCarlaRHIParents.snapshot().constructions == 0 && owner_deletes == 0 &&
              pipeline_destructor_entries == 0 && live["Pipeline"] == 1 && native_device);
    }
  }
  else if (mode.rfind("opaque-", 0) == 0) opaque_failure(mode.c_str() + 7);
  else if (mode.rfind("rhi-opaque-", 0) == 0) rhi_opaque_failure(mode.c_str() + 11);
  else if (mode == "foreign-cap" || mode == "closed-cap" || mode == "resource-held") rejected_capability(mode);
  else if (mode == "backend") backend_denial();
  else if (mode == "backend-abandon") backend_abandon();
  else if (mode == "driver") { auto x = create_owner(); auto c = GCarlaRHIParents.adopt_for_construction(x); null_at = "driver"; GVulkanRHI->Device->CarlaTryInitGPU(*c, *GVulkanRHI); return 1; }
  else if (mode == "legacy-init") { auto x = create_owner(); GVulkanRHI->Init(); return 1; }
  else if (mode == "legacy-gpu") { auto x = create_owner(); GVulkanRHI->Device->InitGPU(); return 1; }
  else if (mode == "reentry") { auto x = create_owner(); auto c = GCarlaRHIParents.adopt_for_construction(x); GVulkanRHI->CarlaInitializeConstruction(*c); GVulkanRHI->CarlaInitializeConstruction(*c); return 1; }
  else if (mode == "Instance" || mode == "SelectDevice") { null_at = mode; auto x = create_owner(); return 1; }
  else return 2;
  std::cout << "SELECTED_INITGPU_CPU_PASS\n";
}
