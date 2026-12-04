#include "carla_vulkan_debug_callback_state.h"

#include <atomic>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

// This must be constant-initializable in C++17, without a local-static guard.
[[maybe_unused]] constexpr carla_callback::State constant_state{};

static void require(bool value, const char* message) {
  if (!value) {
    std::fprintf(stderr, "callback_state_fixture: %s\n", message);
    std::exit(2);
  }
}

class Rendezvous {
 public:
  explicit Rendezvous(unsigned count) : remaining_(count) {}
  void arrive() {
    std::unique_lock<std::mutex> lock(mutex_);
    if (--remaining_ == 0) cv_.notify_all();
    else cv_.wait(lock, [this] { return remaining_ == 0; });
  }
 private:
  std::mutex mutex_;
  std::condition_variable cv_;
  unsigned remaining_;
};

static void unique_race() {
  carla_callback::State state;
  Rendezvous ready(4);
  std::atomic<unsigned> printed{0};
  std::vector<std::thread> threads;
  for (unsigned index = 0; index < 4; ++index) {
    threads.emplace_back([&] {
      ready.arrive();
      if (state.should_print(0, 19, true)) ++printed;
    });
  }
  for (auto& thread : threads) thread.join();
  require(printed == 1, "concurrent first code must have exactly one claim");
  require(!state.should_print(0, 19, true), "duplicate claim");
}

static void toggle() {
  carla_callback::State state;
  require(state.should_print(0, 41, false), "disabled must print");
  require(state.should_print(0, 41, true), "disabled must not record");
  require(!state.should_print(0, 41, true), "duplicate not suppressed");
  require(state.should_print(0, 41, false), "toggle off must print a seen code");
  require(!state.should_print(0, 41, true), "toggle must retain prior history");
}

static void buckets() {
  carla_callback::State state;
  for (std::size_t bucket = 0; bucket < state.bucket_count; ++bucket) {
    for (auto crc : {std::uint32_t{0}, std::numeric_limits<std::uint32_t>::max()}) {
      require(state.should_print(bucket, crc, true), "first bucket/CRC");
      require(!state.should_print(bucket, crc, true), "duplicate bucket/CRC");
    }
  }
  for (auto bucket : {state.bucket_count, std::numeric_limits<std::size_t>::max()}) {
    require(state.should_print(bucket, 0, true), "unknown bucket must print");
    require(state.should_print(bucket, 0, true), "unknown bucket must remain unrecorded");
  }
}

static void saturation() {
  carla_callback::State state;
  for (std::size_t index = 0; index < state.codes_per_bucket; ++index) {
    require(state.should_print(4, index * state.codes_per_bucket, true), "collision insertion");
  }
  const auto extra = state.codes_per_bucket * state.codes_per_bucket;
  require(state.should_print(4, extra, true), "saturated new code must print");
  require(state.should_print(4, extra, true), "overflow must fail open, not evict");
  require(!state.should_print(4, 0, true), "recorded zero CRC lost on saturation");
  require(state.should_print(3, extra, true), "bucket capacity must be independent");
}

static void patterns() {
  using carla_callback::PublishResult;
  carla_callback::State state;
  require(state.pattern() == nullptr, "unresolved reader must return immediately");
  require(state.publish_pattern(nullptr, 1) == PublishResult::Invalid, "invalid span accepted");
  require(state.pattern_status() == carla_callback::PatternStatus::Unresolved, "invalid reserved state");
  char text[] = "needle";
  require(state.publish_pattern(text, 6) == PublishResult::Published, "publish pattern");
  text[0] = 'x';
  require(state.pattern() != nullptr, "ready pattern was not published");
  require(std::strcmp(state.pattern(), "needle") == 0, "pattern did not own the bytes");
  require(state.publish_pattern("changed", 7) == PublishResult::AlreadyPublished, "pattern rewritten");
  require(std::strcmp(state.pattern(), "needle") == 0, "immutable pattern changed");
  carla_callback::State empty;
  require(empty.publish_pattern(nullptr, 0) == PublishResult::Published, "empty option rejected");
  require(empty.pattern() && empty.pattern()[0] == '\0', "empty option representation");
  std::array<char, carla_callback::State::pattern_capacity> long_text{};
  long_text.fill('a');
  carla_callback::State maximum;
  require(maximum.publish_pattern(long_text.data(), long_text.size() - 1) == PublishResult::Published,
          "maximum option rejected");
  require(std::strlen(maximum.pattern()) == long_text.size() - 1, "maximum terminator missing");
  carla_callback::State overflow;
  require(overflow.publish_pattern(long_text.data(), long_text.size()) == PublishResult::TooLong,
          "overlong pattern silently truncated");
  require(overflow.pattern() == nullptr, "overflow exposed partial pattern");
  require(overflow.pattern_status() == carla_callback::PatternStatus::TooLong, "overflow not explicit");
  require(overflow.publish_pattern("x", 1) == PublishResult::AlreadyPublished, "overflow state rewritten");
}

static void pattern_concurrency() {
  carla_callback::State state;
  Rendezvous ready(5);
  std::atomic<unsigned> publishers{0};
  std::vector<std::thread> threads;
  for (unsigned index = 0; index < 4; ++index) {
    threads.emplace_back([&] {
      ready.arrive();
      const auto result = state.publish_pattern("needle", 6);
      if (result == carla_callback::PublishResult::Published) ++publishers;
      else require(result == carla_callback::PublishResult::Busy ||
                   result == carla_callback::PublishResult::AlreadyPublished, "publication result");
    });
  }
  ready.arrive();
  for (unsigned index = 0; index < 2000; ++index) {
    const char* pattern = state.pattern();
    require(!pattern || std::strcmp(pattern, "needle") == 0, "partially published pattern");
  }
  for (auto& thread : threads) thread.join();
  require(publishers == 1, "publication winner count");
  require(std::strcmp(state.pattern(), "needle") == 0, "published pattern missing");
}

static void parse_reentry() {
  carla_callback::State state;
  // A stand-in for reentry DURING externally performed parse/conversion.
  // No state reservation exists yet; the callback can decide and return.
  require(state.should_print(0, 7, true), "parse reentry cannot claim");
  require(state.pattern() == nullptr, "parse reentry tried to initialize/wait");
  require(state.publish_pattern("needle", 6) == carla_callback::PublishResult::Published, "post-parse publish");
  require(!state.should_print(0, 7, true), "parse reentry history lost");
}

static std::atomic<unsigned> callback_calls{0}, ensures{0}, stacks{0};
static std::vector<std::string> lines, debug_chunks;
static std::mutex output_mutex;

#ifdef CARLA_CALLBACK_EXTRACTED
// Deliberately limited ASCII/type shims. These are not UE logging, CRC, CVar,
// allocation, ensure or stackwalk implementations; the callback below is exact.
using int32 = std::int32_t;
using uint32 = std::uint32_t;
using TCHAR = char;
using VkBool32 = std::uint32_t;
using VkDebugUtilsMessageSeverityFlagBitsEXT = uint32;
using VkDebugUtilsMessageTypeFlagsEXT = uint32;
struct VkDebugUtilsMessengerCallbackDataEXT {
  const char* pMessageIdName;
  int32 messageIdNumber;
  const char* pMessage;
};
constexpr uint32 VK_DEBUG_UTILS_MESSAGE_SEVERITY_ERROR_BIT_EXT = 0x1000;
constexpr uint32 VK_DEBUG_UTILS_MESSAGE_SEVERITY_WARNING_BIT_EXT = 0x100;
constexpr uint32 VK_DEBUG_UTILS_MESSAGE_SEVERITY_INFO_BIT_EXT = 0x10;
constexpr uint32 VK_DEBUG_UTILS_MESSAGE_SEVERITY_VERBOSE_BIT_EXT = 1;
constexpr uint32 VK_DEBUG_UTILS_MESSAGE_TYPE_GENERAL_BIT_EXT = 1;
constexpr uint32 VK_DEBUG_UTILS_MESSAGE_TYPE_VALIDATION_BIT_EXT = 2;
constexpr uint32 VK_DEBUG_UTILS_MESSAGE_TYPE_PERFORMANCE_BIT_EXT = 4;
constexpr VkBool32 VK_FALSE = 0;
#define VKAPI_ATTR
#define VKAPI_CALL
#define TEXT(text) text
#define ANSI_TO_TCHAR(text) text
#define PLATFORM_ANDROID 0
#define UE_BUILD_SHIPPING 0
#define UE_LOG(category, verbosity, ...) fake_log(__VA_ARGS__)
#define ensure(expression) fake_ensure(bool(expression))
struct CVar {
  std::atomic<int> value{1};
  CVar* operator->() { return this; }
  int GetInt() { return value.load(); }
};
static CVar GCVarUniqueValidationMessages;
struct FCStringAnsi {
  static int Strcmp(const char* left, const char* right) { return std::strcmp(left, right); }
  static const char* Strstr(const char* text, const char* pattern) { return std::strstr(text, pattern); }
};
struct FCrc {
  static uint32 StrCrc32(const char* text) {
    // Deterministic keys only, not a claim to implement UE's CRC.
    uint32 key = 2166136261u;
    while (*text) key = (key ^ static_cast<unsigned char>(*text++)) * 16777619u;
    return key;
  }
};
enum class ELogVerbosity { Warning };
struct FDebug {
  static void DumpStackTraceToLog(ELogVerbosity) { ++stacks; }
};
static bool fake_ensure(bool value) {
  if (!value) ++ensures;
  return value;
}
static void (*after_sink)() = nullptr;
template <typename... Args>
static void fake_log(const char* format, Args... args) {
  char buffer[2048];
  const int length = std::snprintf(buffer, sizeof(buffer), format, args...);
  require(length >= 0 && std::size_t(length) < sizeof(buffer), "fixture output truncated");
  {
    std::lock_guard<std::mutex> lock(output_mutex);
    lines.emplace_back(buffer);
  }
  if (after_sink) after_sink();  // No fixture output mutex across reentry.
}
struct FPlatformMisc {
  static bool debugger;
  static bool IsDebuggerPresent() { return debugger; }
  static void LowLevelOutputDebugString(const char* text) {
    std::lock_guard<std::mutex> lock(output_mutex);
    debug_chunks.emplace_back(text);
  }
  template <typename... Args>
  static void LowLevelOutputDebugStringf(const char* format, Args... args) {
    char buffer[2048];
    const int length = std::snprintf(buffer, sizeof(buffer), format, args...);
    require(length >= 0 && std::size_t(length) < sizeof(buffer), "debug output truncated");
    LowLevelOutputDebugString(buffer);
  }
};
bool FPlatformMisc::debugger = false;

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-parameter"
#include "carla_callback_extracted.inc"
#pragma GCC diagnostic pop

static void invoke(const char* name = "sample-id", uint32 type = 2,
                   const char* message = "message") {
  VkDebugUtilsMessengerCallbackDataEXT data{name, 17, message};
  require(DebugUtilsCallback(VK_DEBUG_UTILS_MESSAGE_SEVERITY_WARNING_BIT_EXT, type, &data, nullptr) == VK_FALSE,
          "real callback return changed");
  ++callback_calls;
}

static void expect_lines(std::initializer_list<const char*> expected) {
  require(lines.size() == expected.size(), "callback output count differs");
  std::size_t index = 0;
  for (const char* line : expected)
    require(lines[index++] == line, "exact callback message changed");
}

static std::mutex hold_mutex;
static std::condition_variable hold_cv;
static bool sink_entered = false, release_sink = false;
static std::atomic<bool> hook_used{false};
static void hold_first_sink() {
  if (hook_used.exchange(true)) return;
  std::unique_lock<std::mutex> lock(hold_mutex);
  sink_entered = true;
  hold_cv.notify_all();
  hold_cv.wait(lock, [] { return release_sink; });
}
static void concurrent_first_message() {
  after_sink = hold_first_sink;
  std::thread first([] { invoke(); });
  {
    std::unique_lock<std::mutex> lock(hold_mutex);
    hold_cv.wait(lock, [] { return sink_entered; });
  }
  // The first sink is still running. The duplicate must return before it does.
  std::thread second([] { invoke(); });
  second.join();
  {
    std::lock_guard<std::mutex> lock(hold_mutex);
    release_sink = true;
    hold_cv.notify_all();
  }
  first.join();
  expect_lines({"*** [Warning:Validation(sample-id)] message"});
}
static void duplicate_toggle() {
  invoke();
  invoke();
  GCVarUniqueValidationMessages.value = 0;
  invoke();
  invoke("second-id");
  GCVarUniqueValidationMessages.value = 1;
  invoke("second-id");
  invoke();
  expect_lines({"*** [Warning:Validation(sample-id)] message",
                "*** [Warning:Validation(sample-id)] message",
                "*** [Warning:Validation(second-id)] message",
                "*** [Warning:Validation(second-id)] message"});
}
static void callback_buckets() {
  for (uint32 type : {1u, 3u, 6u, 2u, 4u}) {
    invoke("sample-id", type);
    invoke("sample-id", type);
  }
  for (uint32 type : {0u, 8u}) {
    invoke("sample-id", type);
    invoke("sample-id", type);
  }
  invoke("sample-id", 5);  // Existing ensure still runs for an extra known bit.
  invoke("sample-id", 7);
  expect_lines({"*** [Warning: General(sample-id)] message",
                "*** [Warning: General/Validation(sample-id)] message",
                "*** [Warning:Perf/Validation(sample-id)] message",
                "*** [Warning:Validation(sample-id)] message",
                "*** [Warning:Perf(sample-id)] message",
                "*** [Warning:(sample-id)] message", "*** [Warning:(sample-id)] message",
                "*** [Warning:(sample-id)] message", "*** [Warning:(sample-id)] message"});
  require(ensures == 2, "existing type-bit ensures changed");
}
static void callback_patterns() {
  require(CarlaDebugCallbackState.publish_pattern("needle", 6) == carla_callback::PublishResult::Published,
          "diagnostic publish");
  invoke("sample-id", 2, "a needle b");
  invoke("sample-id", 2, "a needle b");
  invoke("second-id");
  expect_lines({"*** [Warning:Validation(sample-id)] a needle b",
                "CARLA diagnostic: validation call site for sample-id",
                "CARLA diagnostic: validation call site for sample-id",
                "*** [Warning:Validation(second-id)] message"});
  require(stacks == 2, "diagnostic must include suppressed duplicates");
}
static void reenter_sink() {
  if (!hook_used.exchange(true)) invoke("sample-id", 2, "a needle b");
}
static void reentrant_sink() {
  require(CarlaDebugCallbackState.publish_pattern("needle", 6) == carla_callback::PublishResult::Published,
          "diagnostic publish");
  after_sink = reenter_sink;
  invoke("sample-id", 2, "a needle b");
  expect_lines({"*** [Warning:Validation(sample-id)] a needle b",
                "CARLA diagnostic: validation call site for sample-id",
                "CARLA diagnostic: validation call site for sample-id"});
  require(stacks == 2, "reentrant diagnostic count");
}
static void exclusions() {
  invoke(nullptr);
  for (const char* name : {
      "UNASSIGNED-CoreValidation-Shader-OutputNotConsumed", "Undefined-Value-ShaderOutputNotConsumed",
      "VUID-VkSwapchainCreateInfoKHR-imageExtent-01274", "VUID-VkSwapchainCreateInfoKHR-pNext-07781",
      "UNASSIGNED-GPU-Assisted Validation Setup Error.", "VUID-RuntimeSpirv-Fragment-06427",
      "UNASSIGNED-BestPractices-vkCreateDevice-deprecated-extension"}) invoke(name);
  invoke("sample-id", 2, "SPV_GOOGLE_hlsl_functionality1");
  invoke("sample-id", 2, "SPV_GOOGLE_user_type");
  expect_lines({"*** [Warning:Validation(NULL)17] message"});
  require(ensures == 1, "null-ID ensure changed");
}
static void debug_output() {
  FPlatformMisc::debugger = true;
  invoke();
  invoke();
  expect_lines({"*** [Warning:Validation(sample-id)] message"});
  require(debug_chunks == std::vector<std::string>{
      "*** [Warning:Validation(sample-id)] message", "\n"}, "low-level debug chunks changed");
}
static void unresolved_option() {
  invoke("sample-id", 2, "a needle b");
  require(CarlaDebugCallbackState.publish_pattern("needle", 6) == carla_callback::PublishResult::Published,
          "later publish");
  invoke("sample-id", 2, "a needle b");
  expect_lines({"*** [Warning:Validation(sample-id)] a needle b",
                "CARLA diagnostic: validation call site for sample-id"});
  require(stacks == 1, "unresolved option must not wait or lazily parse");
}
#endif

int main(int argc, char** argv) {
  require(argc == 2, "one scenario required");
#ifdef CARLA_CALLBACK_FORCE_FAILURE
  require(false, "forced always-on assertion failure");
#endif
  const std::string scenario = argv[1];
  if (scenario == "unique-race") unique_race();
  else if (scenario == "toggle") toggle();
  else if (scenario == "buckets") buckets();
  else if (scenario == "saturation") saturation();
  else if (scenario == "patterns") patterns();
  else if (scenario == "pattern-concurrency") pattern_concurrency();
  else if (scenario == "parse-reentry") parse_reentry();
#ifdef CARLA_CALLBACK_EXTRACTED
  else if (scenario == "concurrent-first-message") concurrent_first_message();
  else if (scenario == "duplicate-toggle") duplicate_toggle();
  else if (scenario == "callback-buckets") callback_buckets();
  else if (scenario == "callback-patterns") callback_patterns();
  else if (scenario == "reentrant-sink") reentrant_sink();
  else if (scenario == "exclusions") exclusions();
  else if (scenario == "debug-output") debug_output();
  else if (scenario == "unresolved-option") unresolved_option();
#endif
  else require(false, "unknown scenario");
  std::printf(
      "{\"status\":\"CALLBACK_STATE_CPU_PASS\",\"scenario\":\"%s\","
      "\"callback_calls\":%u,\"log_lines\":%zu,\"debug_chunks\":%zu,"
      "\"ensure_failures\":%u,\"stack_calls\":%u,"
      "\"engine_integration\":false,\"bridge\":\"NOT_IMPLEMENTED\","
      "\"profile_enabled\":false,\"gpu_runtime_tested\":false,"
      "\"carla_runtime_accepted\":false,\"fault_reproduced\":false}\n",
      argv[1], callback_calls.load(), lines.size(), debug_chunks.size(), ensures.load(), stacks.load());
}
