// Exact selected bodies and module declaration, with typed UE/driver leaves.
#include "carla_parent_admission.h"
#include <algorithm>
#include <csignal>
#include <cstdint>
#include <cstdlib>
#include <map>
#include <string>
#include <utility>
#include <vector>
#include <unistd.h>

using uint8 = unsigned char;
using uint32 = unsigned;
using uint64 = std::uint64_t;
using VkShaderModule = int;
#define UE_BUILD_SHIPPING 0
#define MoveTemp(x) std::move(x)
#define check(x) verify(bool(x))
static void verify(bool value) { if (!value) std::abort(); }
static volatile std::sig_atomic_t device_reads = 0, stage_reads = 0;
static volatile std::sig_atomic_t factory_reads = 0, manager_reads = 0;
static unsigned enqueued = 0, owner_deletes = 0;
static bool expect_no_device = false, expect_no_stage = false;
static bool expect_one_stage = false;
static void denied(int) {
  if ((!expect_no_device || device_reads == 0) &&
      (!expect_no_stage || stage_reads == 0) &&
      (!expect_one_stage || stage_reads == 1) &&
      factory_reads == 0 && manager_reads == 0) {
    constexpr char message[] = "ENTRY_DENIAL_BEFORE_FACTORY\n";
    const auto written = ::write(STDOUT_FILENO, message, sizeof(message) - 1);
    if (written != sizeof(message) - 1) ::_exit(93);
    ::_exit(90);
  }
  ::_exit(91);
}
static void expect_denial(bool no_device, bool no_stage, bool one_stage = false) {
  device_reads = stage_reads = factory_reads = manager_reads = 0;
  expect_no_device = no_device; expect_no_stage = no_stage; expect_one_stage = one_stage;
  std::signal(SIGABRT, denied);
}
template<class T> struct TArray : std::vector<T> {
  using std::vector<T>::vector;
  int Num() const { return int(this->size()); }
  void Add(T value) { this->push_back(std::move(value)); }
  void Append(const T* data, int count) { this->insert(this->end(), data, data + count); }
  void Empty() { this->clear(); }
  void Reset() { this->clear(); }
};
template<class T> struct TArrayView {
  T* pointer; int count;
  std::size_t Num() const { return std::size_t(count); }
  T* GetData() const { return pointer; }
};
struct FPlatformTime { static uint64 Cycles64() { return 1; } };
struct FThreadSafeRefCountedObject {
  mutable unsigned refs = 0;
  virtual ~FThreadSafeRefCountedObject() = default;
  unsigned AddRef() const { return ++refs; }
  unsigned Release() const { verify(refs); auto count = --refs; if (!count) delete this; return count; }
};
template<class T> class TRefCountPtr {
 public:
  TRefCountPtr() = default;
  TRefCountPtr(T* value) : pointer(value) { if (pointer) pointer->AddRef(); }
  TRefCountPtr(const TRefCountPtr& other) : TRefCountPtr(other.pointer) {}
  TRefCountPtr(TRefCountPtr&& other) noexcept : pointer(other.pointer) { other.pointer = nullptr; }
  TRefCountPtr& operator=(TRefCountPtr other) { std::swap(pointer, other.pointer); return *this; }
  ~TRefCountPtr() { if (pointer) pointer->Release(); }
  T* GetReference() const { return pointer; }
  T* operator->() const { return pointer; }
  operator T*() const { return pointer; }
 private:
  T* pointer = nullptr;
};
template<class K, class V> struct TMap {
  struct Entry { K Key; V Value; };
  std::vector<Entry> entries;
  V* Find(K key) { for (auto& entry : entries) if (entry.Key == key) return &entry.Value; return nullptr; }
  const V* Find(K key) const { for (auto& entry : entries) if (entry.Key == key) return &entry.Value; return nullptr; }
  void Add(K key, V value) { if (auto* found = Find(key)) *found = std::move(value); else entries.push_back({key, std::move(value)}); }
  void Remove(K key) { entries.erase(std::remove_if(entries.begin(), entries.end(), [key](const Entry& e) { return e.Key == key; }), entries.end()); }
  void Reset() { entries.clear(); }
  void Empty(int = 0) { entries.clear(); }
  auto begin() { return entries.begin(); }
  auto end() { return entries.end(); }
};
template<class T> void Swap(T& a, T& b) { std::swap(a, b); }
static unsigned cache_locks = 0;
struct Lock {};
enum { SLT_Write, SLT_ReadOnly };
struct FRWScopeLock {
  FRWScopeLock(Lock&, int) { ++cache_locks; }
  ~FRWScopeLock() { --cache_locks; }
};
struct FScopeLock {
  explicit FScopeLock(Lock*) { ++cache_locks; }
  ~FScopeLock() { --cache_locks; }
};
enum EShaderFrequency { SF_Vertex, SF_Compute, SF_RayCallable, SF_RayGen, SF_RayHitGroup, SF_RayMiss, SF_NumFrequencies };
enum class ERHIInterfaceType { Vulkan, Other };
struct FSHAHash {};
class FVulkanDevice;
class FVulkanDynamicRHI;
class FVulkanShaderFactory;
class FVulkanShaderModule;
class FRHIComputeShader;
using FComputeShaderRHIRef = TRefCountPtr<FRHIComputeShader>;
class FDynamicRHI {
 public:
  virtual ~FDynamicRHI() { ++owner_deletes; }
  virtual ERHIInterfaceType GetInterfaceType() const { return ERHIInterfaceType::Vulkan; }
};
static carla_parent::Controller<FDynamicRHI> parents;
FVulkanDevice* CarlaComputeResourceDevice(const carla_parent::ResourceLease<FDynamicRHI>&);

// Selected lease binding methods are extracted. Other FRHIResource behavior is a
// typed intrusive-ref leaf; this is not a claim to compile the complete UE base.
class FRHIComputeShader : public FThreadSafeRefCountedObject {
  carla_parent::ResourceLease<FDynamicRHI> CarlaResource;
 public:
#include "entry_resource_bind.inc"
};
#include "entry_module.inc"

struct FString : std::string { bool IsEmpty() const { return empty(); } };
struct FVulkanShaderHeader { FString DebugName; };
struct FShaderResourceTable {};
struct FCrc { static uint32 MemCrc32(const uint8*, int) { return 7; } };
struct FMemoryReaderView {
  FMemoryReaderView(TArrayView<const uint8>, bool) {}
  template<class T> FMemoryReaderView& operator<<(T&) { return *this; }
};
struct FShaderCodeReader { explicit FShaderCodeReader(TArrayView<const uint8>) {} };
template<class T> void ReadShaderOptionalData(FShaderCodeReader&, T*) {}
class FVulkanShader {
 public:
  struct FSpirvContainer {};
  FVulkanShader(FVulkanDevice* owner, uint64 key) : ShaderKey(key), Device(owner) {}
  virtual ~FVulkanShader();
#include "entry_shader_bind.inc"
  FVulkanDevice* CarlaResourceDevice() const;
  void CarlaExtractModules(TArray<TRefCountPtr<FVulkanShaderModule>>&);
  void PurgeShaderModules();
  uint64 GetShaderKey() const { return ShaderKey; }
  uint64 ShaderKey;
  EShaderFrequency Frequency = SF_Compute;
  FVulkanDevice* Device;
  const carla_parent::ResourceLease<FDynamicRHI>* CarlaAuthority = nullptr;
  static Lock VulkanShaderModulesMapCS;
  TMap<uint32, TRefCountPtr<FVulkanShaderModule>> ShaderModules;
};
Lock FVulkanShader::VulkanShaderModulesMapCS;
class FVulkanComputeShader : public FRHIComputeShader, public FVulkanShader {
 public:
  static constexpr EShaderFrequency StaticFrequency = SF_Compute;
  FVulkanComputeShader(FVulkanDevice* device, FShaderResourceTable&&, FVulkanShaderHeader&&,
                       FSpirvContainer&&, uint64 key) : FVulkanShader(device, key) {}
};
class FVulkanShaderFactory {
 public:
  template<class T> T* LookupShader(uint64 key) {
    if (auto* found = ShaderMap[T::StaticFrequency].Find(key)) return static_cast<T*>(*found);
    return nullptr;
  }
  template<class T> T* CreateShader(TArrayView<const uint8>, FVulkanDevice*,
                                  carla_parent::ResourceLease<FDynamicRHI>);
  void OnDeleteShader(const FVulkanShader&);
  void CarlaReleaseComputeCache();
  Lock RWLock[SF_NumFrequencies];
  TMap<uint64, FVulkanShader*> ShaderMap[SF_NumFrequencies];
  TMap<uint64, TRefCountPtr<FRHIComputeShader>> CarlaComputeOwners;
};
class FVulkanPipelineStateCacheManager { public: void inspect() { verify(manager_reads); } };
namespace VulkanRHI { struct FDeferredDeletionQueue2 {
  enum class EType { ShaderModule };
  void EnqueueResource(EType, VkShaderModule) {
    verify(!cache_locks && parents.snapshot().resources > 0 && owner_deletes == 0);
    ++enqueued;
  }
}; }
class FVulkanDevice {
 public:
#include "entry_gpu_enum.inc"
  struct ObservedState {
    ECarlaGpuState state = ECarlaGpuState::Fresh;
    bool operator!=(ECarlaGpuState value) const { ++stage_reads; return state != value; }
  } CarlaGpuState;
  FVulkanShaderFactory Factory;
  FVulkanPipelineStateCacheManager Manager;
  struct ManagerSlot {
    FVulkanPipelineStateCacheManager* value;
    operator FVulkanPipelineStateCacheManager*() const { ++manager_reads; return value; }
  } PipelineStateCache{&Manager};
  FVulkanPipelineStateCacheManager* GetCarlaComputePipelineCache(const carla_parent::ResourceLease<FDynamicRHI>&);
  FVulkanShaderFactory& GetShaderFactory() { ++factory_reads; return Factory; }
  VulkanRHI::FDeferredDeletionQueue2& GetDeferredDeletionQueue() { return Queue; }
  VulkanRHI::FDeferredDeletionQueue2 Queue;
};
class FVulkanDynamicRHI : public FDynamicRHI {
 public:
  struct DeviceSlot {
    FVulkanDevice* value = nullptr;
    explicit operator bool() const { ++device_reads; return value; }
    FVulkanDevice* operator->() const { ++device_reads; return value; }
    operator FVulkanDevice*() const { ++device_reads; return value; }
  } Device;
  ~FVulkanDynamicRHI() override { delete Device.value; }
  FVulkanDevice* GetCarlaComputeDevice(const carla_parent::ResourceLease<FDynamicRHI>&) const;
  FComputeShaderRHIRef CarlaCreateComputeShader(TArrayView<const uint8>, const FSHAHash&,
                                               carla_parent::Permit<FDynamicRHI>&);
};

#include "entry_bodies.inc"

static void complete(carla_parent::Permit<FDynamicRHI>& parent) {
  parent.result_ready(); parent.consume(); parent.scheduling_complete();
}
struct Adopted {
  FVulkanDevice& device;
  FVulkanDynamicRHI* owner;
  std::optional<carla_parent::Construction<FDynamicRHI>> construction;
  Adopted() : device(*new FVulkanDevice) {
    std::unique_ptr<FDynamicRHI> object = std::make_unique<FVulkanDynamicRHI>();
    owner = static_cast<FVulkanDynamicRHI*>(object.get());
    owner->Device.value = &device;
    auto adopted = parents.adopt_for_construction(object);
    construction.emplace(std::move(*adopted));
    verify(bool(construction));
  }
};
static FComputeShaderRHIRef create_shader(Adopted& a) {
  auto parent = parents.enroll(); verify(bool(parent)); verify(parent.access() == a.owner);
  const uint8 bytes[] = {1, 2};
  auto shader = a.owner->CarlaCreateComputeShader({bytes, 2}, {}, parent);
  verify(shader && parents.snapshot().resources == 1);
  auto lease = parent.borrow_resource();
  auto* manager = a.device.GetCarlaComputePipelineCache(lease);
  verify(manager == &a.device.Manager); manager->inspect();
  auto* actual = static_cast<FVulkanComputeShader*>(shader.GetReference());
  actual->ShaderModules.Add(1, new FVulkanShaderModule(&a.device, 17, parent.borrow_resource()));
  complete(parent);
  return shader;
}
static void success(const std::string& mode) {
  Adopted a;
  a.device.CarlaGpuState.state = FVulkanDevice::ECarlaGpuState::Ready;
  auto bootstrap_pin = a.construction->borrow_resource();
  verify(a.owner->GetCarlaComputeDevice(bootstrap_pin) == &a.device);
  bootstrap_pin = {};
  verify(a.construction->publish());
  auto shader = create_shader(a);
  verify(parents.snapshot().parents == 0 && parents.snapshot().resources == 2);
  auto* actual = static_cast<FVulkanComputeShader*>(shader.GetReference());
  TRefCountPtr<FVulkanShaderModule> returned_module = *actual->ShaderModules.Find(1);
  if (mode == "failed") {
    { auto abandoned = parents.enroll(); verify(abandoned.access() == a.owner); abandoned.fail(); }
    verify(parents.snapshot().lifecycle == carla_parent::Lifecycle::Failed);
    a.device.Factory.CarlaReleaseComputeCache();
    shader = {}; verify(parents.snapshot().resources == 1);
    returned_module = {};
    verify(enqueued == 1 && parents.snapshot().resources == 0 && owner_deletes == 0);
    verify(parents.retire(parents.key()).kind() == carla_parent::RetirementKind::Failed);
    return; // Failed adopted ownership is deliberately retained, not recovered.
  }
  auto retirement = parents.retire(parents.key());
  verify(retirement.drain_scheduling() && retirement.drain());
  verify(!retirement.cleanup_complete(true) && !retirement.destroy());
  a.device.Factory.CarlaReleaseComputeCache();
  verify(retirement.drain_resources([&] { shader = {}; returned_module = {}; return true; }));
  verify(enqueued == 1 && parents.snapshot().resources == 0 && owner_deletes == 0);
  verify(retirement.cleanup_complete(true) && retirement.destroy());
  verify(owner_deletes == 1);
}
static void rejected(const std::string& mode) {
  Adopted a;
  if (mode == "stale") {
    const auto old_key = parents.key();
    verify(a.construction->publish());
    auto retirement = parents.retire(old_key);
    verify(retirement.drain_scheduling() && retirement.drain());
    verify(retirement.drain_resources([] { return true; }));
    verify(retirement.cleanup_complete(true) && retirement.destroy());
    Adopted replacement;
    verify(parents.key().generation == old_key.generation + 1);
    auto old_parent = parents.enroll(old_key);
    auto lease = old_parent.borrow_resource();
    expect_denial(true, true);
    replacement.owner->GetCarlaComputeDevice(lease);
  } else if (mode == "early" || mode == "partial") {
    a.device.CarlaGpuState.state = (mode == "early" ? FVulkanDevice::ECarlaGpuState::Fresh :
                                    FVulkanDevice::ECarlaGpuState::Failed);
    auto lease = a.construction->borrow_resource();
    expect_denial(false, false, true);
    a.device.GetCarlaComputePipelineCache(lease);
  } else if (mode == "null-device") {
    auto lease = a.construction->borrow_resource();
    a.owner->Device.value = nullptr;
    expect_denial(false, true);
    a.owner->GetCarlaComputeDevice(lease);
  } else if (mode == "foreign" || mode == "wrong-thread" || mode == "abandoned") {
    carla_parent::ResourceLease<FDynamicRHI> lease;
    carla_parent::Controller<FDynamicRHI> other;
    std::unique_ptr<FDynamicRHI> foreign = std::make_unique<FDynamicRHI>();
    if (mode == "foreign") {
      auto cap = other.adopt_for_construction(foreign);
      lease = cap->borrow_resource();
    } else if (mode == "wrong-thread") {
      std::thread thread([&] { lease = a.construction->borrow_resource(); }); thread.join();
    } else if (mode == "abandoned") {
      a.construction.reset();
    }
    expect_denial(true, true);
    a.owner->GetCarlaComputeDevice(lease);
  } else std::abort();
  ::_exit(92);
}
static void backend(const std::string& mode) {
  Adopted a; a.device.CarlaGpuState.state = FVulkanDevice::ECarlaGpuState::Ready;
  verify(a.construction->publish());
  auto parent = parents.enroll(); verify(parent.access() == a.owner);
  struct Snapshot {};
  struct Backend {
    FVulkanDynamicRHI* owner; carla_parent::Permit<FDynamicRHI>* parent;
    carla_compute::BackendReply<int> operator()(const Snapshot&) const noexcept {
      const uint8 code[] = {1};
      owner->CarlaCreateComputeShader({code, 1}, {}, *parent); return {0};
    }
  };
  struct Classify { carla_compute::ResultClass operator()(int) const noexcept { return carla_compute::ResultClass::Healthy; } };
  using Service = carla_compute::Service<Snapshot, Backend, Classify>;
  Service service(Backend{a.owner, &parent}, {});
  carla_owner::Gate gate(1);
  auto producer = gate.register_producer(); auto token = gate.enter(gate.key(), producer);
  verify(token.first_access()); Service::Permit permit(service, token);
  expect_denial(true, true);
  if (mode == "backend") { auto result = service.submit(permit, {}); result.ticket.consume(); }
  else service.fallback(permit, {});
  ::_exit(92);
}
int main(int argc, char** argv) {
  if (argc != 2) return 2;
  const std::string mode = argv[1];
  if (mode == "normal" || mode == "failed") success(mode);
  else if (mode == "backend" || mode == "fallback") backend(mode);
  else rejected(mode);
  constexpr char message[] = "ENTRY_CPU_PASS\n";
  const auto written = ::write(STDOUT_FILENO, message, sizeof(message) - 1);
  verify(written == sizeof(message) - 1);
}
