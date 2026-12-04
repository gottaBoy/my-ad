#ifndef CARLA_VULKAN_COMPUTE_ADAPTER_H
#define CARLA_VULKAN_COMPUTE_ADAPTER_H

#ifndef VK_NO_PROTOTYPES
#define VK_NO_PROTOTYPES
#endif
#include <vulkan/vulkan_core.h>

#include "carla_compute_worker.h"

#include <array>
#include <cstddef>
#include <cstring>
#include <optional>
#include <utility>

namespace carla_vulkan {

// Matches the original complete CarlaPipelineHistory wrapper, not a loader API.
// The supplied wrapper and its callbacks must not throw through this adapter.
using CreateComputePipeline = VkResult (*)(
    VkDevice, VkPipelineCache, const VkComputePipelineCreateInfo&, VkPipeline*);

struct ExactResult {
  VkResult status;
  VkPipeline pipeline;
};

class Snapshot {
 public:
  static constexpr std::size_t entry_capacity = 24;

  // Call only after first_access and construction of the canonical scoped
  // Service::Permit. The caller keeps the readable input graph alive here,
  // and the original module/cache/owner guards through consume and cleanup.
  static std::optional<Snapshot> capture(
      VkDevice device, VkPipelineCache cache,
      const VkComputePipelineCreateInfo& info,
      const VkAllocationCallbacks* allocator,
      CreateComputePipeline wrapper) noexcept {
    if (!wrapper || allocator ||
        info.sType != VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO ||
        info.pNext ||
        (info.flags & VK_PIPELINE_CREATE_DERIVATIVE_BIT) ||
        info.basePipelineHandle != VK_NULL_HANDLE ||
        info.stage.sType != VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO ||
        info.stage.stage != VK_SHADER_STAGE_COMPUTE_BIT ||
        info.stage.pSpecializationInfo || !info.stage.pName) {
      return std::nullopt;
    }

    VkPipelineShaderStageRequiredSubgroupSizeCreateInfo subgroup{};
    const bool has_subgroup = info.stage.pNext != nullptr;
    if (has_subgroup) {
      // Inspect only the first node's type. Unknown nodes and non-null tails
      // are rejected without reading a tail or traversing a chain.
      VkStructureType type;
      std::memcpy(&type, info.stage.pNext, sizeof(type));
      if (type !=
          VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_REQUIRED_SUBGROUP_SIZE_CREATE_INFO) {
        return std::nullopt;
      }
      const auto* node =
          static_cast<const VkPipelineShaderStageRequiredSubgroupSizeCreateInfo*>(
              info.stage.pNext);
      if (node->pNext) return std::nullopt;
      subgroup = *node;
    }

    std::array<char, entry_capacity> entry{};
    for (std::size_t i = 0; i != entry.size(); ++i) {
      entry[i] = info.stage.pName[i];
      if (entry[i] == '\0') {
        return Snapshot(device, cache, info, wrapper, entry, subgroup, has_subgroup);
      }
    }
    return std::nullopt;
  }

  Snapshot(const Snapshot&) = delete;
  Snapshot& operator=(const Snapshot&) = delete;
  Snapshot(Snapshot&& other) noexcept { take(other); }
  Snapshot& operator=(Snapshot&& other) noexcept {
    if (this != &other) take(other);
    return *this;
  }

  explicit operator bool() const noexcept { return wrapper_ != nullptr; }
  VkDevice device() const noexcept { return device_; }
  VkPipelineCache cache() const noexcept { return cache_; }
  const VkComputePipelineCreateInfo& info() const noexcept { return info_; }
  CreateComputePipeline wrapper() const noexcept { return wrapper_; }

 private:
  Snapshot(
      VkDevice device, VkPipelineCache cache,
      const VkComputePipelineCreateInfo& info, CreateComputePipeline wrapper,
      const std::array<char, entry_capacity>& entry,
      const VkPipelineShaderStageRequiredSubgroupSizeCreateInfo& subgroup,
      bool has_subgroup) noexcept
      : device_(device), cache_(cache), info_(info), wrapper_(wrapper),
        entry_(entry), subgroup_(subgroup), has_subgroup_(has_subgroup) {
    rebind();
  }

  void rebind() noexcept {
    info_.stage.pName = wrapper_ ? entry_.data() : nullptr;
    info_.stage.pNext = wrapper_ && has_subgroup_ ? &subgroup_ : nullptr;
  }
  void take(Snapshot& other) noexcept {
    device_ = other.device_;
    cache_ = other.cache_;
    info_ = other.info_;
    wrapper_ = other.wrapper_;
    entry_ = other.entry_;
    subgroup_ = other.subgroup_;
    has_subgroup_ = other.has_subgroup_;
    rebind();
    other.wrapper_ = nullptr;
    other.rebind();
  }

  VkDevice device_ = VK_NULL_HANDLE;
  VkPipelineCache cache_ = VK_NULL_HANDLE;
  VkComputePipelineCreateInfo info_{};
  CreateComputePipeline wrapper_ = nullptr;
  std::array<char, entry_capacity> entry_{};
  VkPipelineShaderStageRequiredSubgroupSizeCreateInfo subgroup_{};
  bool has_subgroup_ = false;
};

struct Backend {
  carla_compute::BackendReply<ExactResult> operator()(
      const Snapshot& snapshot) const noexcept {
    // An invalid/moved-from request has no actual API result. Never invent one.
    if (!snapshot) return {std::nullopt};
    VkPipeline pipeline = VK_NULL_HANDLE;
    const VkResult status = snapshot.wrapper()(
        snapshot.device(), snapshot.cache(), snapshot.info(), &pipeline);
    return {ExactResult{status, pipeline}};
  }
};

struct Classifier {
  carla_compute::ResultClass operator()(const ExactResult& result) const noexcept {
    if (result.status == VK_ERROR_DEVICE_LOST) return carla_compute::ResultClass::Poison;
    if (result.status == VK_SUCCESS && result.pipeline == VK_NULL_HANDLE) {
      return carla_compute::ResultClass::Fatal;
    }
    return carla_compute::ResultClass::Healthy;
  }
};

using Service = carla_compute::Service<Snapshot, Backend, Classifier>;

}  // namespace carla_vulkan

#endif
