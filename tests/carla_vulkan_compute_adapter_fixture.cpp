#include "carla_vulkan_compute_adapter.h"

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <thread>
#include <type_traits>
#include <vector>

#include <sys/mman.h>
#include <unistd.h>

// Explicit CPU-only sentinels complete the real opaque declaration types.
// Their addresses are never supplied to a driver.
struct VkDevice_T { char sentinel; };
struct VkPipelineCache_T { char sentinel; };
struct VkShaderModule_T { char sentinel; };
struct VkPipelineLayout_T { char sentinel; };
struct VkPipeline_T { char sentinel; };

namespace {

using carla_compute::Outcome;
using carla_vulkan::Snapshot;
using carla_vulkan::Service;
using carla_vulkan::ExactResult;
using Reply = carla_compute::BackendReply<ExactResult>;

static_assert(VK_HEADER_VERSION == 290, "fixture pins the local declarations");
static_assert(VK_ERROR_DEVICE_LOST == -4, "real Vulkan device loss");
static_assert(VK_PIPELINE_COMPILE_REQUIRED == 1000297000, "retain compile required");
static_assert(std::is_pointer<VkPipeline>::value, "local 64-bit typed sentinel");
static_assert(!std::is_copy_constructible<Snapshot>::value, "move-only capture");
static_assert(!std::is_copy_assignable<Snapshot>::value, "move-only capture");
static_assert(std::is_nothrow_move_constructible<Snapshot>::value, "queue move");
static_assert(std::is_nothrow_move_assignable<Snapshot>::value, "queue move");

VkDevice_T device_sentinel{};
VkPipelineCache_T cache_sentinel{};
VkShaderModule_T module_sentinel{};
VkPipelineLayout_T layout_sentinel{};
VkPipeline_T pipeline_a{}, pipeline_b{};
int wrapper_calls = 0;
int caller_cleanups = 0;

[[noreturn]] void fail(const char* message) {
  std::fprintf(stderr, "vulkan_adapter_fixture: %s\n", message);
  std::exit(2);
}
void check(bool value, const char* message) {
  if (!value) fail(message);
}
void move_assign(Snapshot& destination, Snapshot& source) {
  destination = std::move(source);
}

class Event {
 public:
  void set() {
    std::lock_guard<std::mutex> lock(mutex_);
    set_ = true;
    cv_.notify_all();
  }
  void wait() {
    std::unique_lock<std::mutex> lock(mutex_);
    cv_.wait(lock, [&] { return set_; });
  }
 private:
  std::mutex mutex_;
  std::condition_variable cv_;
  bool set_ = false;
};

struct Input {
  char entry[24] = "compute_main";
  VkPipelineShaderStageRequiredSubgroupSizeCreateInfo subgroup{
      VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_REQUIRED_SUBGROUP_SIZE_CREATE_INFO,
      nullptr, 32};
  VkComputePipelineCreateInfo info{};
  explicit Input(bool with_subgroup = true) {
    info.sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO;
    info.flags = VK_PIPELINE_CREATE_DISABLE_OPTIMIZATION_BIT |
                 VK_PIPELINE_CREATE_ALLOW_DERIVATIVES_BIT;
    info.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
    info.stage.flags = VK_PIPELINE_SHADER_STAGE_CREATE_ALLOW_VARYING_SUBGROUP_SIZE_BIT |
                       VK_PIPELINE_SHADER_STAGE_CREATE_REQUIRE_FULL_SUBGROUPS_BIT;
    info.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
    info.stage.module = &module_sentinel;
    info.stage.pName = entry;
    info.stage.pNext = with_subgroup ? &subgroup : nullptr;
    info.layout = &layout_sentinel;
    info.basePipelineIndex = -7;
  }
  Input(const Input&) = delete;
  Input& operator=(const Input&) = delete;
};

struct Record {
  Input* original = nullptr;
  VkPipelineCache cache = &cache_sentinel;
  VkResult status = VK_SUCCESS;
  VkPipeline output = &pipeline_a;
  const char* entry = "compute_main";
  int base_index = -7;
  bool with_subgroup = true;
  bool original_only = false;
  bool block = false;
  int calls = 0;
  std::thread::id thread;
  Event entered;
  Event release;
};
Record* record_a = nullptr;
Record* record_b = nullptr;

void check_info(const VkComputePipelineCreateInfo& info, const Record& record) {
  check(info.sType == VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO, "root sType");
  check(info.pNext == nullptr, "root pNext");
  check(info.flags == (VK_PIPELINE_CREATE_DISABLE_OPTIMIZATION_BIT |
                       VK_PIPELINE_CREATE_ALLOW_DERIVATIVES_BIT), "root flags");
  check(info.stage.sType == VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
        "stage sType");
  check(info.stage.flags == (
      VK_PIPELINE_SHADER_STAGE_CREATE_ALLOW_VARYING_SUBGROUP_SIZE_BIT |
      VK_PIPELINE_SHADER_STAGE_CREATE_REQUIRE_FULL_SUBGROUPS_BIT), "stage flags");
  check(info.stage.stage == VK_SHADER_STAGE_COMPUTE_BIT, "compute stage");
  check(info.stage.module == &module_sentinel, "module handle");
  check(info.layout == &layout_sentinel, "layout handle");
  check(info.basePipelineHandle == VK_NULL_HANDLE, "base handle");
  check(info.basePipelineIndex == record.base_index, "base index");
  check(info.stage.pSpecializationInfo == nullptr, "specialization");
  check(std::strcmp(info.stage.pName, record.entry) == 0, "owned entry bytes");
  if (record.original) {
    check(info.stage.pName != record.original->entry, "entry ownership");
    check(info.stage.pNext != &record.original->subgroup, "subgroup ownership");
  }
  if (record.with_subgroup) {
    check(info.stage.pNext != nullptr, "subgroup present");
    const auto* node =
        static_cast<const VkPipelineShaderStageRequiredSubgroupSizeCreateInfo*>(
            info.stage.pNext);
    check(node->sType ==
        VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_REQUIRED_SUBGROUP_SIZE_CREATE_INFO,
        "subgroup sType");
    check(node->pNext == nullptr && node->requiredSubgroupSize == 32,
          "owned subgroup values");
  } else {
    check(info.stage.pNext == nullptr, "absent subgroup");
  }
}

VkResult invoke(Record& record, VkDevice device, VkPipelineCache cache,
                const VkComputePipelineCreateInfo& info, VkPipeline* output) noexcept {
  check(device == &device_sentinel, "device handle");
  check(cache == record.cache, "exact original cache");
  check(output && *output == VK_NULL_HANDLE, "output initialized null");
  if (record.original_only) {
    check(record.original && &info == &record.original->info, "original input identity");
  } else {
    check_info(info, record);
  }
  ++record.calls;
  ++wrapper_calls;
  record.thread = std::this_thread::get_id();
  if (record.block) {
    record.entered.set();
    record.release.wait();
  }
  *output = record.output;
  return record.status;
}

VkResult wrapper_a(VkDevice device, VkPipelineCache cache,
                   const VkComputePipelineCreateInfo& info, VkPipeline* output) {
  check(record_a != nullptr, "dispatch A identity");
  return invoke(*record_a, device, cache, info, output);
}
VkResult wrapper_b(VkDevice device, VkPipelineCache cache,
                   const VkComputePipelineCreateInfo& info, VkPipeline* output) {
  check(record_b != nullptr, "dispatch B identity");
  return invoke(*record_b, device, cache, info, output);
}

auto capture(Input& input, VkPipelineCache cache = &cache_sentinel,
             carla_vulkan::CreateComputePipeline wrapper = wrapper_a,
             const VkAllocationCallbacks* allocator = nullptr) {
  return Snapshot::capture(&device_sentinel, cache, input.info, allocator, wrapper);
}

Reply original_call(Input& input, VkPipelineCache cache,
                    carla_vulkan::CreateComputePipeline wrapper) noexcept {
  VkPipeline pipeline = VK_NULL_HANDLE;
  const VkResult status = wrapper(&device_sentinel, cache, input.info, &pipeline);
  return {ExactResult{status, pipeline}};
}

void exact(const carla_compute::Result<ExactResult>& result, Outcome outcome,
           VkResult status, VkPipeline pipeline) {
  check(result.outcome == outcome && result.driver.has_value(), "actual result present");
  check(result.driver->status == status, "exact VkResult");
  check(result.driver->pipeline == pipeline, "exact pipeline including errors");
}
void no_result(const carla_compute::Result<ExactResult>& result, Outcome outcome) {
  check(result.outcome == outcome && !result.driver, "no fabricated API result");
}
void joined(Service& service) {
  check(service.shutdown() && service.joined(), "canonical worker joined");
}
void cleanup(const carla_compute::Result<ExactResult>& result) {
  if (result.driver && result.driver->pipeline != VK_NULL_HANDLE) {
    // The existing caller owns this decision, including non-null error output.
    ++caller_cleanups;
  }
}
void finish_retirement(carla_owner::Retirement& retirement) {
  check(retirement.may_teardown(), "retirement owns cleanup");
  check(retirement.begin_rhi_device_cleanup() == carla_owner::CleanupStep::Run,
        "live device cleanup");
  retirement.end_rhi_device_cleanup();
  check(retirement.begin_device_destruction() == carla_owner::CleanupStep::Run,
        "device cleanup");
  retirement.end_device_destruction();
  check(retirement.begin_rhi_tail() == carla_owner::CleanupStep::Run, "RHI cleanup");
  retirement.end_rhi_tail();
  check(retirement.finish(), "whole cleanup finished");
}

void snapshot_moves() {
  Service service({}, {});
  carla_owner::Gate gate(1);
  const auto producer = gate.register_producer();
  {
    auto token = gate.enter(gate.key(), producer);
    check(token.first_access(), "admit before capture");
    Service::Permit permit(service, token);
    Input input;
    Record record;
    record.original = &input;
    record_a = &record;
    auto captured = capture(input);
    check(captured.has_value(), "supported capture");
    const char* first_entry = captured->info().stage.pName;
    const void* first_subgroup = captured->info().stage.pNext;
    input.entry[0] = 'X';
    input.subgroup.requiredSubgroupSize = 128;
    input.subgroup.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    input.subgroup.pNext = &input.subgroup;
    input.info.flags = 0;
    input.info.stage.module = VK_NULL_HANDLE;
    check_info(captured->info(), record);
    Snapshot first(std::move(*captured));
    check(!*captured && captured->info().stage.pName == nullptr, "moved-from invalid");
    check(first.info().stage.pName != first_entry &&
          first.info().stage.pNext != first_subgroup, "constructor rebind");
    check_info(first.info(), record);
    auto second = std::move(first);
    check_info(second.info(), record);
    first = std::move(second);
    check_info(first.info(), record);
    move_assign(first, first);
    check_info(first.info(), record);
    std::vector<Snapshot> values;
    values.reserve(1);
    values.emplace_back(std::move(first));
    check_info(values.front().info(), record);
    values.reserve(4);
    check_info(values.front().info(), record);
    std::optional<Snapshot> final(std::move(values.front()));
    check_info(final->info(), record);
    check(final->wrapper() == wrapper_a && final->device() == &device_sentinel &&
          final->cache() == &cache_sentinel, "typed snapshot values");
    auto submission = service.submit(permit, std::move(*final));
    check(submission.outcome == Outcome::Accepted, "move into actual queue");
    auto result = submission.ticket.consume();
    exact(result, Outcome::Completed, VK_SUCCESS, &pipeline_a);
    check(record.thread == service.worker_id() &&
          record.thread != std::this_thread::get_id(), "real dedicated thread");
    no_result(submission.ticket.consume(), Outcome::Rejected);
    cleanup(result);
    permit.finish();
  }
  joined(service);
}

class GuardedBytes {
 public:
  GuardedBytes() {
    const long size = sysconf(_SC_PAGESIZE);
    check(size > 0, "host page size");
    page_ = static_cast<std::size_t>(size);
    memory_ = mmap(nullptr, 2 * page_, PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    check(memory_ != MAP_FAILED, "private CPU guard allocation");
    check(mprotect(tail(), page_, PROT_NONE) == 0, "CPU guard page");
  }
  ~GuardedBytes() { check(munmap(memory_, 2 * page_) == 0, "release CPU guard"); }
  char* tail() const { return static_cast<char*>(memory_) + page_; }
  char* last(std::size_t bytes) const { return tail() - bytes; }
 private:
  void* memory_;
  std::size_t page_;
};

void unsupported_shapes() {
  Service service({}, {});
  carla_owner::Gate gate(2);
  auto producer = gate.register_producer();
  GuardedBytes guard;
  const VkStructureType unknown = VK_STRUCTURE_TYPE_APPLICATION_INFO;
  std::memcpy(guard.last(sizeof(unknown)), &unknown, sizeof(unknown));
  for (int scenario = 0; scenario != 16; ++scenario) {
    auto token = gate.enter(gate.key(), producer);
    check(token.first_access(), "unsupported outer admission");
    Service::Permit permit(service, token);
    Input input;
    VkAllocationCallbacks allocator{};
    VkSpecializationInfo specialization{};
    char oversized[25];
    std::memset(oversized, 'a', 24);
    oversized[24] = '\0';
    const VkAllocationCallbacks* allocation = nullptr;
    auto wrapper = wrapper_a;
    switch (scenario) {
      case 0: input.info.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO; break;
      case 1: input.info.stage.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO; break;
      case 2: input.info.stage.stage = VK_SHADER_STAGE_VERTEX_BIT; break;
      case 3: input.info.pNext = guard.tail(); break;
      case 4: input.info.stage.pNext = guard.last(sizeof(unknown)); break;
      case 5: input.subgroup.pNext = guard.tail(); break;
      case 6: input.subgroup.pNext = &input.subgroup; break;
      case 7: input.info.flags |= VK_PIPELINE_CREATE_DERIVATIVE_BIT; break;
      case 8: input.info.basePipelineHandle = &pipeline_b; break;
      case 9: input.info.stage.pSpecializationInfo = &specialization; break;
      case 10: allocation = &allocator; break;
      case 11: input.info.stage.pName = nullptr; break;
      case 12:
        std::memset(guard.last(24), 'a', 24);
        input.info.stage.pName = guard.last(24);
        break;
      case 13:
        std::memset(input.entry, 'a', 24);
        break;
      case 14: wrapper = nullptr; break;
      case 15: input.info.stage.pName = oversized; break;
    }
    unsigned char before_info[sizeof(input.info)];
    unsigned char before_subgroup[sizeof(input.subgroup)];
    std::memcpy(before_info, &input.info, sizeof(input.info));
    std::memcpy(before_subgroup, &input.subgroup, sizeof(input.subgroup));
    char before_entry[sizeof(input.entry)];
    std::memcpy(before_entry, input.entry, sizeof(input.entry));
    check(!capture(input, &cache_sentinel, wrapper, allocation), "unsupported declines");
    check(std::memcmp(before_info, &input.info, sizeof(input.info)) == 0 &&
          std::memcmp(before_subgroup, &input.subgroup, sizeof(input.subgroup)) == 0 &&
          std::memcmp(before_entry, input.entry, sizeof(input.entry)) == 0,
          "decline leaves original input untouched");
    if (wrapper) {
      Record record;
      record.original = &input;
      record.original_only = true;
      record.status = VK_ERROR_INITIALIZATION_FAILED;
      record_a = &record;
      auto result = service.fallback_with(permit, [&]() noexcept {
        return original_call(input, &cache_sentinel, wrapper);
      });
      exact(result, Outcome::Completed, record.status, record.output);
      check(record.calls == 1 && record.thread == std::this_thread::get_id(),
            "original same-thread call once");
      no_result(service.fallback_with(permit, [&]() noexcept {
        return original_call(input, &cache_sentinel, wrapper);
      }), Outcome::Rejected);
      cleanup(result);
    }
    permit.finish();
  }
  joined(service);
}

void dispatch_identity() {
  Service service({}, {});
  carla_owner::Gate gate(3);
  const auto producer = gate.register_producer();
  for (int i = 0; i != 2; ++i) {
    auto token = gate.enter(gate.key(), producer);
    check(token.first_access(), "dispatch admission");
    Service::Permit permit(service, token);
    Input input(false);
    std::memset(input.entry, 'x', 23);
    input.entry[23] = '\0';
    input.info.basePipelineIndex = 42;
    Record record;
    record.original = &input;
    record.with_subgroup = false;
    record.base_index = 42;
    record.entry = "xxxxxxxxxxxxxxxxxxxxxxx";
    record.cache = i == 0 ? VK_NULL_HANDLE : &cache_sentinel;
    record.output = i == 0 ? &pipeline_a : &pipeline_b;
    auto wrapper = i == 0 ? wrapper_a : wrapper_b;
    if (i == 0) record_a = &record;
    else record_b = &record;
    auto snapshot = capture(input, record.cache, wrapper);
    check(snapshot.has_value() && snapshot->wrapper() == wrapper, "function identity");
    auto submission = service.submit(permit, std::move(*snapshot));
    check(submission.ticket.accepted(), "dispatch accepted");
    auto result = submission.ticket.consume();
    exact(result, Outcome::Completed, VK_SUCCESS, record.output);
    check(record.calls == 1 && record.thread == service.worker_id() &&
          record.thread != std::this_thread::get_id(), "dispatch thread and count");
    cleanup(result);
    permit.finish();
  }
  joined(service);
}

void exact_results() {
  const VkResult statuses[] = {VK_SUCCESS, VK_ERROR_INITIALIZATION_FAILED,
      VK_SUCCESS, VK_ERROR_DEVICE_LOST, VK_PIPELINE_COMPILE_REQUIRED,
      VK_ERROR_INCOMPATIBLE_DRIVER};
  VkPipeline outputs[] = {&pipeline_a, &pipeline_b, VK_NULL_HANDLE,
      &pipeline_b, VK_NULL_HANDLE, &pipeline_a};
  for (int i = 0; i != 6; ++i) {
    Service service({}, {});
    carla_owner::Gate gate(4);
    const auto producer = gate.register_producer();
    {
      auto token = gate.enter(gate.key(), producer);
      check(token.first_access(), "result admission");
      Service::Permit permit(service, token);
      Input input;
      Record record;
      record.original = &input;
      record.status = statuses[i];
      record.output = outputs[i];
      record_a = &record;
      auto snapshot = capture(input);
      check(snapshot.has_value(), "result capture");
      auto submission = service.submit(permit, std::move(*snapshot));
      check(submission.ticket.accepted(), "result accepted");
      auto result = submission.ticket.consume();
      exact(result, i == 2 ? Outcome::Fatal : Outcome::Completed, statuses[i], outputs[i]);
      check(gate.snapshot().poisoned == (i == 2 || i == 3), "real classification");
      check(record.calls == 1 && record.thread == service.worker_id(), "result call once");
      cleanup(result);
      no_result(service.fallback_with(permit, [&]() noexcept {
        return original_call(input, &cache_sentinel, wrapper_a);
      }), Outcome::Rejected);
      permit.finish();
    }
    joined(service);
  }
}

void synchronous_fallback() {
  Service service({}, {});
  service.disable();
  carla_owner::Gate gate(5);
  const auto producer = gate.register_producer();
  for (int i = 0; i != 2; ++i) {
    auto token = gate.enter(gate.key(), producer);
    check(token.first_access(), "fallback admission");
    Service::Permit permit(service, token);
    Input input;
    Record record;
    record.original = &input;
    record.original_only = i == 0;
    record.cache = VK_NULL_HANDLE;
    record_a = &record;
    auto snapshot = capture(input, VK_NULL_HANDLE);
    check(snapshot.has_value(), "fallback capture");
    carla_compute::Result<ExactResult> result;
    if (i == 0) {
      auto submission = service.submit(permit, std::move(*snapshot));
      check(submission.outcome == Outcome::Declined, "preaccept decline");
      result = service.fallback_with(permit, [&]() noexcept {
        return original_call(input, VK_NULL_HANDLE, wrapper_a);
      });
    } else {
      result = service.fallback(permit, *snapshot);
    }
    exact(result, Outcome::Completed, VK_SUCCESS, &pipeline_a);
    check(record.calls == 1 && record.thread == std::this_thread::get_id(),
          "fallback original caller thread");
    cleanup(result);
    permit.finish();
  }
  joined(service);
}

void admission_rejection() {
  Service service({}, {});
  carla_owner::Gate gate(6);
  const auto producer = gate.register_producer();
  auto stale_key = gate.key();
  ++stale_key.generation;
  check(!gate.enter(stale_key, producer), "stale generation denied");
  stale_key = gate.key();
  ++stale_key.identity;
  check(!gate.enter(stale_key, producer), "stale identity denied");
  carla_owner::Token invalid;
  check(!invalid.first_access(), "invalid admission denied");
  std::thread closer;
  {
    auto token = gate.enter(gate.key(), producer);
    closer = std::thread([&] {
      auto retirement = service.shutdown_and_retire(gate);
      finish_retirement(retirement);
    });
    gate.wait_for_closing();
    check(!token.first_access(), "close won before first access");
    token.finish();
  }
  closer.join();
  check(!gate.enter(gate.key(), producer), "closed owner denied");
  check(service.joined(), "closed service joined");
  {
    Service poison_service({}, {});
    carla_owner::Gate poison_gate(7);
    auto poison_producer = poison_gate.register_producer();
    {
      auto token = poison_gate.enter(poison_gate.key(), poison_producer);
      check(token.first_access(), "permission before poison");
      Service::Permit permit(poison_service, token);
      poison_gate.poison();
      no_result(poison_service.fallback_with(permit, []() noexcept -> Reply {
        fail("poison cannot invoke fallback");
      }), Outcome::Rejected);
      permit.finish();
    }
    check(!poison_gate.enter(poison_gate.key(), poison_producer), "poison admission denied");
    joined(poison_service);
  }
}

void queued_poison() {
  Service service({}, {});
  carla_owner::Gate gate(8);
  const auto producer = gate.register_producer();
  {
    auto first = gate.enter(gate.key(), producer);
    check(first.first_access(), "first poison admission");
    Service::Permit first_permit(service, first);
    Input first_input, second_input;
    Record first_record, second_record;
    first_record.original = &first_input;
    first_record.status = VK_ERROR_DEVICE_LOST;
    first_record.block = true;
    second_record.original = &second_input;
    record_a = &first_record;
    record_b = &second_record;
    auto first_snapshot = capture(first_input);
    check(first_snapshot.has_value(), "first poison capture");
    auto first_submission = service.submit(first_permit, std::move(*first_snapshot));
    check(first_submission.ticket.accepted(), "first poison accepted");
    first_record.entered.wait();
    auto second = gate.enter(gate.key(), producer);
    check(second.first_access(), "independent queued admission");
    Service::Permit second_permit(service, second);
    auto second_snapshot = capture(second_input, &cache_sentinel, wrapper_b);
    check(second_snapshot.has_value(), "second poison capture");
    auto second_submission = service.submit(second_permit, std::move(*second_snapshot));
    check(second_submission.ticket.accepted() && gate.snapshot().active == 2,
          "two independent tokens queued");
    first_record.release.set();
    auto result = first_submission.ticket.consume();
    exact(result, Outcome::Completed, VK_ERROR_DEVICE_LOST, &pipeline_a);
    no_result(second_submission.ticket.consume(), Outcome::Rejected);
    no_result(service.fallback_with(second_permit, []() noexcept -> Reply {
      fail("queued poison cannot fall back");
    }), Outcome::Rejected);
    check(first_record.calls == 1 && second_record.calls == 0, "poison prevents dispatch");
    check(!gate.enter(gate.key(), producer), "future poison admission denied");
    cleanup(result);
    second_permit.finish();
    first_permit.finish();
  }
  joined(service);
  auto retirement = gate.retire();
  finish_retirement(retirement);
}

void cancel_fallback() {
  Service service({}, {});
  carla_owner::Gate gate(9);
  const auto producer = gate.register_producer();
  {
    auto first = gate.enter(gate.key(), producer);
    check(first.first_access(), "first cancel admission");
    Service::Permit first_permit(service, first);
    Input first_input, second_input;
    Record first_record, second_record;
    first_record.original = &first_input;
    first_record.block = true;
    second_record.original = &second_input;
    record_a = &first_record;
    record_b = &second_record;
    auto first_snapshot = capture(first_input);
    check(first_snapshot.has_value(), "first cancel capture");
    auto first_submission = service.submit(first_permit, std::move(*first_snapshot));
    check(first_submission.ticket.accepted(), "first cancel accepted");
    first_record.entered.wait();
    auto second = gate.enter(gate.key(), producer);
    check(second.first_access(), "second cancel admission");
    Service::Permit second_permit(service, second);
    auto second_snapshot = capture(second_input, &cache_sentinel, wrapper_b);
    check(second_snapshot.has_value(), "second cancel capture");
    auto second_submission = service.submit(second_permit, std::move(*second_snapshot));
    check(second_submission.ticket.accepted(), "queued cancel accepted");
    check(second_submission.ticket.cancel_queued(), "cancel won while queued");
    no_result(service.fallback_with(second_permit, []() noexcept -> Reply {
      fail("cancel must be consumed before fallback");
    }), Outcome::Rejected);
    no_result(second_submission.ticket.consume(), Outcome::Cancelled);
    auto fallback_snapshot = capture(second_input, &cache_sentinel, wrapper_b);
    check(fallback_snapshot.has_value(), "capture after acknowledged cancel");
    auto fallback = service.fallback(second_permit, *fallback_snapshot);
    exact(fallback, Outcome::Completed, VK_SUCCESS, &pipeline_a);
    check(second_record.calls == 1 &&
          second_record.thread == std::this_thread::get_id(), "cancel fallback on caller");
    first_record.release.set();
    auto first_result = first_submission.ticket.consume();
    exact(first_result, Outcome::Completed, VK_SUCCESS, &pipeline_a);
    check(first_record.calls == 1 && first_record.thread == service.worker_id(),
          "running request executed once");
    cleanup(fallback);
    cleanup(first_result);
    second_permit.finish();
    first_permit.finish();
  }
  joined(service);
}

void unknown_result() {
  Service service({}, {});
  carla_owner::Gate gate(10);
  const auto producer = gate.register_producer();
  {
    auto token = gate.enter(gate.key(), producer);
    check(token.first_access(), "unknown admission");
    Service::Permit permit(service, token);
    Input input;
    auto snapshot = capture(input);
    check(snapshot.has_value(), "unknown capture");
    Snapshot retained(std::move(*snapshot));
    check(static_cast<bool>(retained) && !*snapshot, "deliberate moved-from request");
    check(!carla_vulkan::Backend{}(*snapshot).value, "empty reply has no VkResult");
    auto submission = service.submit(permit, std::move(*snapshot));
    check(submission.ticket.accepted(), "canonical unknown terminal path");
    no_result(submission.ticket.consume(), Outcome::Unknown);
    check(gate.snapshot().poisoned, "unknown contains future work");
    no_result(service.fallback_with(permit, []() noexcept -> Reply {
      fail("unknown invocation cannot retry");
    }), Outcome::Rejected);
    permit.finish();
  }
  joined(service);
}

}  // namespace

int main(int argc, char** argv) {
#ifdef CARLA_VULKAN_ADAPTER_FORCE_FAILURE
  fail("forced always-on assertion failure");
#endif
  if (argc != 2) fail("expected one fixed scenario");
  const char* scenario = argv[1];
  if (std::strcmp(scenario, "snapshot-moves") == 0) snapshot_moves();
  else if (std::strcmp(scenario, "unsupported-shapes") == 0) unsupported_shapes();
  else if (std::strcmp(scenario, "dispatch-identity") == 0) dispatch_identity();
  else if (std::strcmp(scenario, "exact-results") == 0) exact_results();
  else if (std::strcmp(scenario, "synchronous-fallback") == 0) synchronous_fallback();
  else if (std::strcmp(scenario, "admission-rejection") == 0) admission_rejection();
  else if (std::strcmp(scenario, "queued-poison") == 0) queued_poison();
  else if (std::strcmp(scenario, "cancel-fallback") == 0) cancel_fallback();
  else if (std::strcmp(scenario, "unknown-result") == 0) unknown_result();
  else fail("unknown fixed scenario");
  std::printf(
      "{\"status\":\"VULKAN_ADAPTER_CPU_PASS\",\"scenario\":\"%s\","
      "\"wrapper_calls\":%d,\"caller_cleanups\":%d,"
      "\"canonical_service\":true,\"all_workers_joined\":true,"
      "\"engine_integration\":false,\"profile_enabled\":false,"
      "\"gpu_runtime_tested\":false,\"carla_runtime_accepted\":false,"
      "\"fault_reproduced\":false}\n",
      scenario, wrapper_calls, caller_cleanups);
  return 0;
}
