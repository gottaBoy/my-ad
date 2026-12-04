#ifndef CARLA_BRIDGE_CPU_MOCK_BRIDGE_H
#define CARLA_BRIDGE_CPU_MOCK_BRIDGE_H

#include <array>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <thread>

#include "carla_compute_worker.h"

namespace bridge_mock {

// These are mock values, not graphics API types or result codes.
constexpr std::uint32_t compute_stage = 7;
constexpr std::uint32_t subgroup_type = 11;
constexpr std::uint32_t derivative_flag = 1;
constexpr int success = 0;
constexpr int device_lost = -9;

struct Chain {
  std::uint32_t type = subgroup_type;
  const Chain* next = nullptr;
  std::uint32_t subgroup_size = 0;
};

struct Input {
  std::uint32_t type = 21;
  std::uint32_t stage_type = 22;
  const Chain* next = nullptr;
  std::uint32_t flags = 0;
  std::uint32_t stage_flags = 0;
  std::uint32_t stage = compute_stage;
  std::uint64_t device = 101;
  std::uint64_t cache = 102;
  std::uint64_t module = 103;
  std::uint64_t layout = 104;
  const char* name = "main";
  const Chain* stage_next = nullptr;
  const void* specialization = nullptr;
  const void* allocator = nullptr;
  std::uint64_t base_handle = 0;
  int base_index = 0;
};

class Snapshot {
 public:
  static std::optional<Snapshot> capture(const Input& input);
  Snapshot(Snapshot&& other) noexcept;
  Snapshot& operator=(Snapshot&& other) noexcept;
  Snapshot(const Snapshot&) = delete;
  Snapshot& operator=(const Snapshot&) = delete;
  const Input& input() const { return input_; }

 private:
  Snapshot() = default;
  void rebind() noexcept;
  Input input_;
  std::array<char, 24> name_{};
  Chain subgroup_;
  bool has_subgroup_ = false;
};

struct DriverResult {
  int status;
  std::uint64_t handle;
};

using Outcome = carla_compute::Outcome;
using Result = carla_compute::Result<DriverResult>;

class Bridge;

class Admission {
 public:
  Admission() = default;
  explicit operator bool() const { return static_cast<bool>(state_); }

 private:
  struct State;
  explicit Admission(std::shared_ptr<State> state);
  std::shared_ptr<State> state_;
  friend class Bridge;
  friend class Ticket;
};

struct Payload {
  Snapshot snapshot;
  Admission admission;
};
struct Execute {
  Bridge* bridge;
  Result operator()(Payload& payload) noexcept;
};
using Core = carla_compute::detail::Queue<Payload, Result, Execute>;

// Hooks are local deterministic test injection points. They cannot change results.
struct Hooks {
  std::function<void(const Input&)> after_dispatch_commit;
  std::function<void()> before_final_unlock;
  std::function<void()> on_shutdown_closed;
  std::function<void()> on_workers_joined;
};

class Ticket {
 public:
  Ticket() = default;
  bool accepted() const { return ticket_.accepted(); }
  bool cancel_queued();
  bool diagnose_running_deadline();
  Result consume();
  void notify_spurious();
  void wait_for_predicate_checks(std::size_t count);
  void wait_for_terminal();

 private:
  explicit Ticket(Core::Ticket ticket);
  Core::Ticket ticket_;
  friend class Bridge;
};

struct Submission {
  Outcome outcome = Outcome::Rejected;
  Ticket ticket;
};

class Bridge : private carla_compute::Observer {
 public:
  using Backend = std::function<DriverResult(const Input&)>;
  explicit Bridge(Backend backend, Hooks hooks = {});
  ~Bridge();
  Bridge(const Bridge&) = delete;
  Bridge& operator=(const Bridge&) = delete;

  // Admission begins before accessing/capturing input and retains outer owners.
  Admission admit(std::uint64_t generation, std::shared_ptr<void> owners);
  Submission submit(const Admission& admission, const Input& input);
  Result fallback(const Admission& admission, const Input& input);
  void shutdown();
  std::uint64_t generation() const { return generation_; }
  bool joined() const;
  bool poisoned() const;
  std::thread::id worker_id() const;
  void disable();
  void inject_start_failure();
  void inject_allocation_failure();

 private:
  bool allowed(const Admission& admission) const;
  void release_admission();
  void poison();
  Result invoke(const Input& input) noexcept;
  void before_final_unlock() noexcept override;
  void on_shutdown_closed() noexcept override;
  void on_workers_joined() noexcept override;

  Backend backend_;
  const std::uint64_t generation_ = 1;
  Hooks hooks_;
  mutable std::mutex owner_mutex_;
  std::condition_variable owner_cv_;
  std::size_t active_ = 0;
  bool closed_ = false;
  bool poisoned_ = false;
  Core core_;
  std::mutex shutdown_mutex_;
  friend struct Admission::State;
  friend class Ticket;
  friend struct Execute;
};

}  // namespace bridge_mock

#endif
