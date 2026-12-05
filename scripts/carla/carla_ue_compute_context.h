#ifndef CARLA_UE_COMPUTE_CONTEXT_H
#define CARLA_UE_COMPUTE_CONTEXT_H

#include "carla_vulkan_compute_adapter.h"
#include "carla_parent_admission.h"

class FDynamicRHI;
namespace carla_ue {

// Private RHI bridge state. Its containing owner must outlive parents, calls,
// accepted tickets, wrapper callbacks, and the final service join.
class ComputeContext {
  struct Backend {
    ComputeContext* context;
    carla_compute::BackendReply<carla_vulkan::ExactResult> operator()(
        const carla_vulkan::Snapshot& snapshot) const noexcept;
  };

 public:
  using Service = carla_compute::Service<
      carla_vulkan::Snapshot, Backend, carla_vulkan::Classifier>;
  using Report = Service::Report;
  using Body = carla_vulkan::CreateComputePipeline;

  // Caller-owned explicit context, passed through every manager layer to the
  // real wrapper. Declare after Token and before all caller guards/results.
  class Call {
   public:
    Call(ComputeContext& context, carla_owner::Token& token)
        : context_(context), caller_(std::this_thread::get_id()),
          permit_(context.service_, token) {}
    Call(ComputeContext& context, carla_owner::Token& token,
         carla_parent::Permit<FDynamicRHI>& parent)
        : context_(context), caller_(std::this_thread::get_id()),
          permit_(context.service_, token), parent_(&parent) {}
    Call(const Call&) = delete;
    Call& operator=(const Call&) = delete;
    ~Call() { permit_.finish(); }
    Report invoke(VkDevice device, VkPipelineCache cache,
                  const VkComputePipelineCreateInfo& info,
                  const VkAllocationCallbacks* allocator, Body body) {
      return context_.invoke(*this, device, cache, info, allocator, body);
    }
    carla_parent::Permit<FDynamicRHI>& parent() const {
      carla_owner::detail::require(parent_ && caller_ == std::this_thread::get_id() &&
                                   !carla_compute::detail::in_backend());
      return *parent_;
    }
    carla_parent::ResourceLease<FDynamicRHI> borrow_resource() const {
      if (!parent_ || caller_ != std::this_thread::get_id() ||
          carla_compute::detail::in_backend()) return {};
      return parent_->borrow_resource();
    }
   private:
    ComputeContext& context_;
    const std::thread::id caller_;
    Service::Permit permit_;
    carla_parent::Permit<FDynamicRHI>* parent_ = nullptr;
    bool invoked_ = false;
    friend class ComputeContext;
  };

  explicit ComputeContext(carla_compute::Observer* observer = nullptr)
      : service_(Backend{this}, {}, observer) {}
  ComputeContext(const ComputeContext&) = delete;
  ComputeContext& operator=(const ComputeContext&) = delete;

  Report invoke(Call& call, VkDevice device, VkPipelineCache cache,
                const VkComputePipelineCreateInfo& info,
                const VkAllocationCallbacks* allocator, Body body) {
    // Check before capture or consuming the original caller's once-only right.
    if (&call.context_ != this || call.caller_ != std::this_thread::get_id() ||
        current() || carla_compute::detail::in_backend() ||
        service_.on_worker_thread() || call.invoked_ || !body) return {};
    call.invoked_ = true;
    auto snapshot = carla_vulkan::Snapshot::capture(
        device, cache, info, allocator, body);
    if (snapshot) {
      auto submission = service_.submit(call.permit_, std::move(*snapshot));
      if (submission.outcome == carla_compute::Outcome::Accepted) {
        // No cancellation, deadline fallback, retry, or accepted-ticket escape.
        return submission.ticket.consume();
      }
      if (submission.outcome != carla_compute::Outcome::Declined) return {};
    }
    // submit is by value: the moved snapshot may be gone on decline. These
    // references are ORIGINAL caller inputs, still held by its module/cache
    // guards; never reconstruct fallback from the moved request.
    return service_.fallback_with(call.permit_, [&]() noexcept {
      Execution scope(*this, body, call);
      VkPipeline pipeline = VK_NULL_HANDLE;
      const VkResult status = body(device, cache, info, &pipeline);
      return carla_compute::BackendReply<carla_vulkan::ExactResult>{
          carla_vulkan::ExactResult{status, pipeline}};
    });
  }

  // The synchronous helper's FIRST statement, before GraphicsCreateLock or
  // dispatch. Private Execution construction supplies authority; backend TLS
  // alone, another service, recursive callbacks and direct calls cannot.
  static bool enter_body(Body body) noexcept {
    Execution* execution = current();
    if (!execution || execution->body != body || execution->entered ||
        !carla_compute::detail::in_backend()) return false;
    const bool identity = execution->caller
        ? (!execution->context.service_.on_worker_thread() &&
           execution->caller->caller_ == std::this_thread::get_id() &&
           &execution->caller->context_ == &execution->context)
        : execution->context.service_.on_worker_thread();
    if (!identity) return false;
    execution->entered = true;
    return true;
  }

  // External G scheduling/parent drains MUST have completed before this call.
  // It joins and drains all permits before asking A to retire the inner owner.
  carla_owner::Retirement shutdown_and_retire(const carla_owner::Gate& gate) {
    return service_.shutdown_and_retire(gate);
  }
  bool shutdown() { return service_.shutdown(); }
  bool joined() const { return service_.joined(); }
  bool on_worker_thread() const noexcept { return service_.on_worker_thread(); }
  void disable() { service_.disable(); }
  void inject_start_failure() { service_.inject_start_failure(); }
  void inject_allocation_failure() { service_.inject_allocation_failure(); }

 private:
  struct Execution {
    Execution(ComputeContext& owner, Body wrapper)
        : context(owner), body(wrapper), caller(nullptr) {
      carla_owner::detail::require(!current() && owner.service_.on_worker_thread());
      current() = this;
    }
    Execution(ComputeContext& owner, Body wrapper, Call& original)
        : context(owner), body(wrapper), caller(&original) {
      carla_owner::detail::require(!current() &&
          &original.context_ == &owner &&
          original.caller_ == std::this_thread::get_id() &&
          !owner.service_.on_worker_thread());
      current() = this;
    }
    ~Execution() {
      carla_owner::detail::require(current() == this && entered);
      current() = nullptr;
    }
    ComputeContext& context;
    const Body body;
    const Call* const caller;
    bool entered = false;
  };
  static Execution*& current() noexcept {
    static thread_local Execution* execution = nullptr;
    return execution;
  }
  Service service_;
};

inline carla_compute::BackendReply<carla_vulkan::ExactResult>
ComputeContext::Backend::operator()(
    const carla_vulkan::Snapshot& snapshot) const noexcept {
  if (!snapshot) return {std::nullopt};
  Execution scope(*context, snapshot.wrapper());
  return carla_vulkan::Backend{}(snapshot);
}

}  // namespace carla_ue
#endif
