#ifndef CARLA_VULKAN_DEBUG_CALLBACK_STATE_H
#define CARLA_VULKAN_DEBUG_CALLBACK_STATE_H

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>

// Only the debug callback's deduplication and immutable diagnostic option.
// No allocator, engine container, mutex, lazy function static, or sink call.
namespace carla_callback {

enum class PatternStatus : std::uint32_t { Unresolved, Publishing, Ready, TooLong };
enum class PublishResult { Published, AlreadyPublished, Busy, TooLong, Invalid };

class State {
 public:
  static constexpr std::size_t bucket_count = 5;
  static constexpr std::size_t codes_per_bucket = 256;
  static constexpr std::size_t pattern_capacity = 1024;  // Includes the NUL.
  static_assert(std::atomic<std::uint64_t>::is_always_lock_free,
                "callback state requires lock-free 64-bit atomics");
  static_assert(std::atomic<PatternStatus>::is_always_lock_free,
                "callback state requires lock-free publication");

  constexpr State() noexcept = default;
  State(const State&) = delete;
  State& operator=(const State&) = delete;

  bool should_print(std::size_t bucket, std::uint32_t crc, bool unique) noexcept {
    if (!unique || bucket >= bucket_count) return true;
    // Zero means vacant; bit 32 distinguishes every uint32 CRC, including zero.
    const std::uint64_t key = (std::uint64_t{1} << 32) | crc;
    const std::size_t first = crc % codes_per_bucket;
    for (std::size_t probe = 0; probe < codes_per_bucket; ++probe) {
      auto& entry = codes_[bucket][(first + probe) % codes_per_bucket].value;
      std::uint64_t observed = entry.load(std::memory_order_relaxed);
      if (observed == key) return false;
      if (observed == 0) {
        if (entry.compare_exchange_strong(observed, key,
                                          std::memory_order_relaxed,
                                          std::memory_order_relaxed)) {
          return true;  // Claim BEFORE any caller-controlled output/reentry.
        }
        if (observed == key) return false;
      }
    }
    // Saturation never suppresses an unrecorded code. Entries are never evicted.
    return true;
  }

  // Prepare/parse/convert externally, before messenger registration. This call
  // only copies a bounded caller-owned byte span and never invokes user code.
  PublishResult publish_pattern(const char* bytes, std::size_t length) noexcept {
    if (!bytes && length != 0) return PublishResult::Invalid;
    PatternStatus expected = PatternStatus::Unresolved;
    if (!pattern_status_.compare_exchange_strong(
            expected, PatternStatus::Publishing, std::memory_order_acquire,
            std::memory_order_acquire)) {
      return expected == PatternStatus::Publishing ? PublishResult::Busy
                                                  : PublishResult::AlreadyPublished;
    }
    if (length >= pattern_capacity) {
      pattern_status_.store(PatternStatus::TooLong, std::memory_order_release);
      return PublishResult::TooLong;
    }
    for (std::size_t index = 0; index < length; ++index) pattern_[index] = bytes[index];
    pattern_[length] = '\0';
    pattern_status_.store(PatternStatus::Ready, std::memory_order_release);
    return PublishResult::Published;
  }

  const char* pattern() const noexcept {
    // A reader/reentrant callback never waits for a publisher. No reader touches
    // pattern_ until release/acquire publication; it is never written again.
    if (pattern_status_.load(std::memory_order_acquire) != PatternStatus::Ready)
      return nullptr;
    return pattern_.data();
  }

  PatternStatus pattern_status() const noexcept {
    return pattern_status_.load(std::memory_order_acquire);
  }

 private:
  struct Entry {
    std::atomic<std::uint64_t> value{0};
  };
  std::array<std::array<Entry, codes_per_bucket>, bucket_count> codes_{};
  std::atomic<PatternStatus> pattern_status_{PatternStatus::Unresolved};
  std::array<char, pattern_capacity> pattern_{};
};

}  // namespace carla_callback

#endif
