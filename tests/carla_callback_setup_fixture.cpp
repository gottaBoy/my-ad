// Exact proposed setup block with narrow UE string/parse/log API shims.
// The real canonical State copies the bytes; no Core header/TU or driver runs.
#include "carla_vulkan_debug_callback_state.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <type_traits>
#include <vector>

#define UE_BUILD_SHIPPING 0
#define TEXT(value) L##value
#define UE_LOG(category, verbosity, message) record_warning(message)
using TCHAR = wchar_t;
using ANSICHAR = char;
using int32 = int;
static_assert(sizeof(TCHAR) > sizeof(ANSICHAR), "exercise distinct source/output units");

static void require(bool condition, const char* message) {
  if (!condition) {
    std::fprintf(stderr, "callback_setup_fixture: %s\n", message);
    std::exit(2);
  }
}
static carla_callback::State CarlaDebugCallbackState{};
static std::wstring command_pattern;
static std::string expected_pattern;
static bool expect_overflow = false, source_alive = false, conversion_alive = false;
static unsigned parsed = 0, converted = 0, get_calls = 0, length_calls = 0;
static unsigned conversion_destroyed = 0, registered = 0, warnings = 0;
static const ANSICHAR* active_conversion_bytes = nullptr;

struct FString {
  std::wstring value;
  FString() { require(!source_alive, "overlapping source scope"); source_alive = true; }
  ~FString() {
    require(!conversion_alive, "source destroyed before conversion");
    source_alive = false;
  }
  const TCHAR* operator*() const { return value.c_str(); }
};
struct FCommandLine {
  static const TCHAR* Get() { return TEXT("fixture command"); }
};
struct FParse {
  static bool Value(const TCHAR* command, const TCHAR* option, FString& out) {
    require(std::wstring(command) == TEXT("fixture command") &&
            std::wstring(option) == TEXT("CarlaVulkanValidationStackTrace="),
            "wrong setup parsing inputs");
    require(source_alive && !conversion_alive &&
            CarlaDebugCallbackState.pattern_status() != carla_callback::PatternStatus::Publishing,
            "parse inside publication reservation");
    out.value = command_pattern;
    ++parsed;
    return !out.value.empty();
  }
};

class Conversion {
 public:
  explicit Conversion(const TCHAR* source) : source_(source), snapshot_(source) {
    require(source_alive && !conversion_alive, "conversion outside live source scope");
    for (TCHAR value : snapshot_) {
      require(static_cast<std::uint32_t>(value) <= 127, "fixture covers ASCII policy only");
      bytes_.push_back(static_cast<ANSICHAR>(value));
    }
    bytes_.push_back('\0');
    active_conversion_bytes = bytes_.data();
    conversion_alive = true;
    ++converted;
  }
  Conversion(const Conversion&) = delete;
  Conversion& operator=(const Conversion&) = delete;
  ~Conversion() {
    require(source_alive && conversion_alive && std::wstring(source_) == snapshot_,
            "source changed or died before conversion destruction");
    conversion_alive = false;
    active_conversion_bytes = nullptr;
    ++conversion_destroyed;
  }
  const ANSICHAR* Get() const {
    require(source_alive && conversion_alive, "borrowed temporary conversion");
    ++get_calls;
    return bytes_.data();
  }
  int32 Length() const {
    require(source_alive && conversion_alive, "length outside conversion lifetime");
    ++length_calls;
    return static_cast<int32>(bytes_.size() - 1);
  }
 private:
  const TCHAR* source_;
  std::wstring snapshot_;
  std::vector<ANSICHAR> bytes_;
};

// This is the supported StringCast signature; deliberately no FTCHARToANSI alias.
template <typename To, int32 DefaultConversionSize = 128, typename From>
auto StringCast(const From* source) {
  static_assert(std::is_same<To, ANSICHAR>::value && std::is_same<From, TCHAR>::value,
                "only the selected conversion API is shimmed");
  return Conversion(source);
}

static void record_warning(const TCHAR* message) {
  require(source_alive && conversion_alive && expect_overflow &&
          std::wstring(message).find(TEXT("exceeds 1023 ANSI bytes")) != std::wstring::npos,
          "unexpected overflow diagnostic or lifetime");
  require(CarlaDebugCallbackState.pattern_status() == carla_callback::PatternStatus::TooLong,
          "warning before overflow publication");
  ++warnings;
}
static void inspect_published_pattern() {
  const char* pattern = CarlaDebugCallbackState.pattern();
  if (expect_overflow) {
    require(pattern == nullptr &&
            CarlaDebugCallbackState.pattern_status() == carla_callback::PatternStatus::TooLong,
            "over-limit bytes were truncated or exposed");
  } else {
    require(pattern && std::string(pattern) == expected_pattern &&
            pattern[expected_pattern.size()] == '\0',
            "published output bytes/length/terminator differ");
    require(pattern != active_conversion_bytes, "State borrowed the conversion buffer");
  }
}
static void register_callback() {
  require(source_alive && conversion_alive && parsed == converted &&
          get_calls == parsed && length_calls == parsed,
          "setup conversion/publication did not precede registration while live");
  inspect_published_pattern();
  ++registered;
}
static void setup() {
#include "carla_callback_setup_extracted.inc"
  register_callback(); // Probe at the original registration's position.
}

int main(int argc, char** argv) {
  if (argc != 2) return 2;
  const std::string scenario = argv[1];
  if (scenario == "empty") expected_pattern = "";
  else if (scenario == "normal" || scenario == "repeat") expected_pattern = "VUID-compute-parameter";
  else if (scenario == "limit") expected_pattern.assign(1023, 'a');
  else if (scenario == "overlimit") {
    expected_pattern.assign(1024, 'a');
    expect_overflow = true;
  } else return 2;
  command_pattern.assign(expected_pattern.begin(), expected_pattern.end());
  setup();
  if (scenario == "repeat") {
    command_pattern = TEXT("later option");
    setup(); // The existing State must not be republished or rewritten.
  }
  const unsigned count = scenario == "repeat" ? 2 : 1;
  require(parsed == count && converted == count && registered == count &&
          conversion_destroyed == count && !source_alive && !conversion_alive,
          "source/conversion scope cleanup mismatch");
  require(warnings == (expect_overflow ? 1U : 0U), "wrong overflow warning count");
  command_pattern = TEXT("source storage reused after setup");
  inspect_published_pattern();
  std::puts("CALLBACK_SETUP_CPU_PASS");
}
