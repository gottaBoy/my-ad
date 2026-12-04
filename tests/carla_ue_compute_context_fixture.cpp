#include "carla_ue_compute_context.h"
#include "carla_parent_admission.h"

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>

#ifdef CARLA_UE_ACTUAL_ALLOCATION_NULL
void* operator new(std::size_t, const std::nothrow_t&) noexcept { return nullptr; }
void operator delete(void*, const std::nothrow_t&) noexcept {}
#endif

struct VkDevice_T {};
struct VkPipelineCache_T {};
struct VkShaderModule_T {};
struct VkPipelineLayout_T {};
struct VkPipeline_T {};

namespace {
using Context = carla_ue::ComputeContext;
using carla_compute::Outcome;
VkDevice_T device;
VkPipelineCache_T cache;
VkShaderModule_T module;
VkPipelineLayout_T layout;
VkPipeline_T pipeline;

[[noreturn]] void fail(const char* message) {
  std::fprintf(stderr, "ue_compute_context: %s\n", message);
  std::exit(2);
}
void check(bool value, const char* message) { if (!value) fail(message); }
struct Event {
  std::mutex mutex;
  std::condition_variable cv;
  bool ready = false;
  void set() { std::lock_guard<std::mutex> lock(mutex); ready = true; cv.notify_all(); }
  void wait() {
    std::unique_lock<std::mutex> lock(mutex);
    cv.wait(lock, [&] { return ready; });
  }
};
struct Observe : carla_compute::Observer {
  std::atomic<int> commits{0}, fallbacks{0};
  Event joined, closed;
  void after_backend_commit(bool fallback) noexcept override {
    ++commits;
    if (fallback) ++fallbacks;
  }
  void on_workers_joined() noexcept override { joined.set(); }
  void on_shutdown_closed() noexcept override { closed.set(); }
};
struct Input {
  char entry[24] = "compute_main";
  VkPipelineShaderStageRequiredSubgroupSizeCreateInfo subgroup{
      VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_REQUIRED_SUBGROUP_SIZE_CREATE_INFO, nullptr, 32};
  VkComputePipelineCreateInfo info{};
  Input() {
    info.sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO;
    info.flags = VK_PIPELINE_CREATE_DISABLE_OPTIMIZATION_BIT;
    info.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
    info.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
    info.stage.module = &module;
    info.stage.pName = entry;
    info.stage.pNext = &subgroup;
    info.layout = &layout;
    info.basePipelineIndex = -7;
  }
};
struct Record {
  Context* context = nullptr;
  Input* input = nullptr;
  const VkComputePipelineCreateInfo* expected_original = nullptr;
  bool original = false, worker = true, block = false, recurse = false;
  Context* foreign = nullptr;
  Context::Call* call = nullptr;
  VkResult status = VK_SUCCESS;
  VkPipeline output = &pipeline;
  int calls = 0;
  Event entered, release;
};
Record* record;
VkResult full_wrapper(VkDevice, VkPipelineCache,
                      const VkComputePipelineCreateInfo&, VkPipeline*);
VkResult fake_full_body(VkDevice d, VkPipelineCache c,
                        const VkComputePipelineCreateInfo& info, VkPipeline* out) {
  check(record && d == &device && c == &cache, "exact device/cache");
  check(record->context->on_worker_thread() == record->worker, "actual service TLS identity");
  check(info.flags == VK_PIPELINE_CREATE_DISABLE_OPTIMIZATION_BIT &&
        info.stage.module == &module && info.layout == &layout &&
        info.basePipelineIndex == -7 &&
        std::strcmp(info.stage.pName, "compute_main") == 0, "exact inputs");
  if (record->original) check(&info == (record->expected_original ?
      record->expected_original : &record->input->info), "original fallback input identity");
  else check(&info != &record->input->info &&
             info.stage.pName != record->input->entry, "snapshot owns graph");
  check(out && *out == VK_NULL_HANDLE, "output starts null");
  ++record->calls;
  if (record->recurse) {
    check(!Context::enter_body(&full_wrapper), "recursive body entry rejected");
    auto denied = record->context->invoke(*record->call, d, c, info, nullptr, &full_wrapper);
    check(denied.outcome == Outcome::Rejected && !denied.driver, "recursive submission rejected");
    denied = record->foreign->invoke(*record->call, d, c, info, nullptr, &full_wrapper);
    check(denied.outcome == Outcome::Rejected && !denied.driver, "cross service rejected");
  }
  if (record->block) { record->entered.set(); record->release.wait(); }
  *out = record->output;
  return record->status;
}
VkResult full_wrapper(VkDevice d, VkPipelineCache c,
                      const VkComputePipelineCreateInfo& info, VkPipeline* out) {
  check(Context::enter_body(&full_wrapper), "trusted once-only wrapper entry");
  return fake_full_body(d, c, info, out);
}
void result(const Context::Report& report, VkResult status, VkPipeline out,
            Outcome outcome = Outcome::Completed) {
  check(report.outcome == outcome && report.driver &&
        report.driver->status == status && report.driver->pipeline == out,
        "exact returned status/handle ledger");
}
void cleanup(carla_owner::Retirement& retirement, Context& context) {
  check(context.joined(), "true join precedes every cleanup stage");
  check(retirement.begin_rhi_device_cleanup() == carla_owner::CleanupStep::Run, "pre cleanup");
  retirement.end_rhi_device_cleanup();
  check(retirement.begin_device_destruction() == carla_owner::CleanupStep::Run, "device body");
  retirement.end_device_destruction();
  check(retirement.begin_rhi_tail() == carla_owner::CleanupStep::Run, "RHI tail");
  retirement.end_rhi_tail();
  check(retirement.finish(), "complete cleanup");
}

void routes() {
  for (int mode = 0; mode != 5; ++mode) {
    Observe observer;
    Context context(&observer), other;
    if (mode == 1) context.disable();
    if (mode == 2) context.inject_start_failure();
    if (mode == 3) context.inject_allocation_failure();
    carla_owner::Gate gate(1);
    const auto producer = gate.register_producer();
    {
      auto token = gate.enter(gate.key(), producer);
      check(token.first_access(), "first access before permit/capture");
      Context::Call call(context, token);
      Input input;
      if (mode == 4) input.info.pNext = &input;
      Record state;
      state.context = &context; state.input = &input;
      state.worker = mode == 0; state.original = mode != 0;
#ifdef CARLA_UE_ACTUAL_ALLOCATION_NULL
      state.worker = false; state.original = true;
#endif
      state.recurse = true; state.foreign = &other; state.call = &call;
      record = &state;
      check(!Context::enter_body(&full_wrapper), "forged context has no authority");
      auto denied = other.invoke(call, &device, &cache, input.info, nullptr, &full_wrapper);
      check(denied.outcome == Outcome::Rejected && !denied.driver, "wrong service before capture");
      std::thread foreign([&] {
        auto rejection = call.invoke(&device, &cache, input.info, nullptr, &full_wrapper);
        check(rejection.outcome == Outcome::Rejected && !rejection.driver, "foreign caller denied");
      });
      foreign.join();
      auto report = call.invoke(&device, &cache, input.info, nullptr, &full_wrapper);
      result(report, VK_SUCCESS, &pipeline);
      check(state.calls == 1 && observer.commits == 1, "one commit one complete wrapper");
      auto duplicate = call.invoke(&device, &cache, input.info, nullptr, &full_wrapper);
      check(duplicate.outcome == Outcome::Rejected && !duplicate.driver, "no second dispatch");
      check(gate.snapshot().active == 1, "publication retains outer token");
    }
    check(context.shutdown() && other.shutdown(), "services joined after calls");
    check(!context.on_worker_thread(), "closer is not saved worker id");
  }
}

void results() {
  const VkResult statuses[] = {VK_SUCCESS, VK_ERROR_INITIALIZATION_FAILED,
                              VK_ERROR_DEVICE_LOST, VK_SUCCESS};
  for (int i = 0; i != 4; ++i) {
    Observe observer;
    Context context(&observer);
    carla_owner::Gate gate(1);
    const auto producer = gate.register_producer();
    {
      auto token = gate.enter(gate.key(), producer);
      check(token.first_access(), "result access");
      Context::Call call(context, token);
      Input input;
      Record state;
      state.context = &context; state.input = &input;
      state.status = statuses[i]; state.output = i == 3 ? VK_NULL_HANDLE : &pipeline;
      record = &state;
      auto report = call.invoke(&device, &cache, input.info, nullptr, &full_wrapper);
      result(report, state.status, state.output, i == 3 ? Outcome::Fatal : Outcome::Completed);
      check(gate.snapshot().poisoned == (i >= 2), "loss/fatal poison future commits");
      check(observer.commits == 1 && state.calls == 1, "exact result one dispatch");
    }
    check(context.shutdown(), "result join");
  }
}

void shutdown_parent() {
  struct Owner {
    Observe observer;
    carla_owner::Gate gate{1};
    const carla_owner::Producer producer = gate.register_producer();
    Context context{&observer};
  };
  carla_parent::Controller<Owner> controller;
  auto object = std::make_unique<Owner>();
  check(controller.publish(object), "external ownership publication");
  auto parent = controller.enroll();
  Event published, release_scope, retiring, ended;
  std::thread caller([permit = std::move(parent), &published, &release_scope]() mutable {
    Owner* owner = permit.access();
    auto token = owner->gate.enter(owner->gate.key(), owner->producer);
    check(token.first_access(), "accepted parent enters before inner close");
    {
      Context::Call call(owner->context, token);
      Input input;
      Record state;
      state.context = &owner->context; state.input = &input;
      record = &state;
      result(call.invoke(&device, &cache, input.info, nullptr, &full_wrapper),
             VK_SUCCESS, &pipeline);
      permit.scheduling_complete();
      permit.result_ready(); permit.consume();
      published.set();
      release_scope.wait();
      check(owner->gate.snapshot().active == 1, "publication and local cleanup retain token");
    }
  });
  published.wait();
  std::thread closer([&] {
    auto retirement = controller.retire(controller.key());
    retiring.set();
    check(retirement.drain_scheduling() && retirement.drain(), "external parents drained first");
    Owner* owner = retirement.owner();
    auto inner = owner->context.shutdown_and_retire(owner->gate);
    cleanup(inner, owner->context);
    check(retirement.cleanup_complete(true) && retirement.destroy(), "delete after join and cleanup");
    ended.set();
  });
  retiring.wait();
  check(controller.snapshot().parents == 1, "retained consumed parent blocks deletion");
  release_scope.set();
  caller.join(); closer.join();
  ended.wait();
}

void shutdown_running() {
  Observe observer;
  Context context(&observer);
  carla_owner::Gate gate(1);
  const auto producer = gate.register_producer();
  Input first_input;
  Record first;
  first.context = &context; first.input = &first_input; first.block = true;
  record = &first;
  Event publication, release_publication;
  std::thread first_caller([&] {
    auto token = gate.enter(gate.key(), producer);
    check(token.first_access(), "running first access");
    Context::Call call(context, token);
    result(call.invoke(&device, &cache, first_input.info, nullptr, &full_wrapper), VK_SUCCESS, &pipeline);
    publication.set();
    release_publication.wait();
    check(gate.snapshot().active == 1, "publication guard retains token");
  });
  first.entered.wait();
  std::thread closer([&] {
    auto retirement = context.shutdown_and_retire(gate);
    cleanup(retirement, context);
  });
  observer.closed.wait();
  check(gate.snapshot().lifecycle == carla_owner::Lifecycle::Open &&
        gate.snapshot().active == 1, "no early owner retirement while wrapper running");
  first.release.set();
  publication.wait();
  observer.joined.wait();
  check(gate.snapshot().lifecycle == carla_owner::Lifecycle::Open &&
        gate.snapshot().active == 1, "join still waits publication permit before retirement");
  release_publication.set();
  first_caller.join();
  closer.join();
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 2) fail("one fixed case required");
  if (std::strcmp(argv[1], "routes") == 0) routes();
  else if (std::strcmp(argv[1], "results") == 0) results();
  else if (std::strcmp(argv[1], "shutdown-parent") == 0) shutdown_parent();
  else if (std::strcmp(argv[1], "shutdown-running") == 0) shutdown_running();
  else fail("unknown case");
  std::puts("UE_COMPUTE_CONTEXT_CPU_PASS");
  return 0;
}
