#include <dlfcn.h>

#include <array>
#include <charconv>
#include <condition_variable>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

using Cells = std::uint64_t* (*)();

namespace {

constexpr int kModuleCount = 2;
constexpr std::uint64_t kGuardBase = 0x12345678u;

struct Config {
  std::string mode;
  std::filesystem::path build_dir;
  int threads = 0;
  int rounds = 0;
  int iterations = 0;
  std::filesystem::path maps_output;
  std::filesystem::path trace_output;
};

struct Observation {
  std::array<std::uintptr_t, kModuleCount> addresses{};
  bool valid = false;
};

struct Job {
  std::array<Cells, kModuleCount> cells{};
  int round = 0;
  bool expect_initial = false;
};

struct Module {
  int id = 0;
  std::filesystem::path path;
  void* handle = nullptr;
  Cells cells = nullptr;

  Module() = default;

  ~Module() {
    if (handle != nullptr) {
      dlclose(handle);
    }
  }

  Module(const Module&) = delete;
  Module& operator=(const Module&) = delete;

  void load(int module_id, const std::filesystem::path& module_path) {
    if (handle != nullptr) {
      throw std::logic_error("module is already loaded");
    }
    id = module_id;
    path = module_path;
    dlerror();
    handle = dlopen(path.c_str(), RTLD_NOW | RTLD_LOCAL);
    if (handle == nullptr) {
      const char* error = dlerror();
      throw std::runtime_error(error == nullptr ? "dlopen failed" : error);
    }

    dlerror();
    void* symbol = dlsym(handle, "tls_pool_cells");
    const char* error = dlerror();
    if (error != nullptr || symbol == nullptr) {
      throw std::runtime_error(error == nullptr ? "TLS accessor is missing" : error);
    }
    cells = reinterpret_cast<Cells>(symbol);

    Dl_info info{};
    if (dladdr(reinterpret_cast<void*>(cells), &info) == 0 ||
        info.dli_fname == nullptr) {
      throw std::runtime_error("dladdr failed for TLS accessor");
    }
    std::error_code canonical_error;
    const auto accessor_path =
        std::filesystem::canonical(info.dli_fname, canonical_error);
    if (canonical_error || accessor_path != path) {
      throw std::runtime_error("TLS accessor came from an unexpected module");
    }
  }

  void close() {
    if (handle == nullptr) {
      throw std::logic_error("module is not loaded");
    }
    if (dlclose(handle) != 0) {
      const char* error = dlerror();
      throw std::runtime_error(error == nullptr ? "dlclose failed" : error);
    }
    handle = nullptr;
    cells = nullptr;
  }
};

class Trace {
 public:
  explicit Trace(const std::filesystem::path& path) : output_(path) {
    if (!output_) {
      throw std::runtime_error("cannot write trace output");
    }
  }

  void module_load(int round, int module) {
    output_ << "{\"event\":\"module_load\",\"round\":" << round
            << ",\"module\":" << module << "}\n";
    finish();
  }

  void module_unload(int round, int module) {
    output_ << "{\"event\":\"module_unload\",\"round\":" << round
            << ",\"module\":" << module << ",\"unmapped\":true}\n";
    finish();
  }

  void round_complete(int round, int jobs) {
    output_ << "{\"event\":\"round_complete\",\"round\":" << round
            << ",\"jobs\":" << jobs << ",\"tls_isolation_verified\":true}\n";
    finish();
  }

 private:
  void finish() {
    output_.flush();
    if (!output_) {
      throw std::runtime_error("cannot finish trace output");
    }
  }

  std::ofstream output_;
};

int bounded_number(const char* argument, int maximum) {
  const std::string text(argument);
  int value = 0;
  const auto result = std::from_chars(text.data(), text.data() + text.size(), value);
  if (result.ec != std::errc{} || result.ptr != text.data() + text.size() ||
      value < 1 || value > maximum) {
    throw std::invalid_argument("numeric argument outside its bounded range");
  }
  return value;
}

std::filesystem::path canonical_directory(const char* argument) {
  std::error_code error;
  const auto path = std::filesystem::canonical(argument, error);
  if (error || !std::filesystem::is_directory(path)) {
    throw std::invalid_argument("BUILD_DIR must be an existing directory");
  }
  return path;
}

void validate_build_directory(const std::filesystem::path& directory) {
  const std::array<std::string, kModuleCount> names = {
      "libtls_pool_1.so", "libtls_pool_2.so"};
  int module_entries = 0;
  for (const auto& entry : std::filesystem::directory_iterator(directory)) {
    if (entry.path().filename() == "tls_pool_probe") {
      std::error_code error;
      if (!std::filesystem::is_regular_file(entry.symlink_status()) ||
          std::filesystem::canonical(entry.path(), error) != entry.path() ||
          error ||
          !std::filesystem::equivalent(entry.path(), "/proc/self/exe", error) ||
          error) {
        throw std::invalid_argument(
            "BUILD_DIR tls_pool_probe must be the running executable, "
            "with a canonical regular nonsymlink path");
      }
      continue;
    }
    bool expected = false;
    for (const auto& name : names) {
      expected = expected || entry.path().filename() == name;
    }
    if (!expected) {
      throw std::invalid_argument("BUILD_DIR contains an unexpected entry");
    }
    ++module_entries;
    if (std::filesystem::is_symlink(entry.symlink_status())) {
      throw std::invalid_argument("pool module path is not canonical");
    }
    if (!std::filesystem::is_regular_file(entry.path())) {
      throw std::invalid_argument("pool module is not a regular file");
    }
  }
  if (module_entries != kModuleCount) {
    throw std::invalid_argument("BUILD_DIR must contain exactly two pool modules");
  }
  for (const auto& name : names) {
    const auto path = directory / name;
    std::error_code error;
    const auto canonical = std::filesystem::canonical(path, error);
    if (error || canonical != path) {
      throw std::invalid_argument("pool module path is not canonical");
    }
  }
}

Config parse_arguments(int argc, char** argv) {
  if (argc != 8) {
    throw std::invalid_argument(
        "usage: tls_pool_probe MODE BUILD_DIR THREADS ROUNDS ITERATIONS "
        "MAPS_OUTPUT TRACE_OUTPUT");
  }
  Config config;
  config.mode = argv[1];
  if (config.mode != "pool-reuse" && config.mode != "pool-reload" &&
      config.mode != "thread-recreate") {
    throw std::invalid_argument("unknown pool mode");
  }
  config.threads = bounded_number(argv[3], 4);
  config.rounds = bounded_number(argv[4], 20);
  config.iterations = bounded_number(argv[5], 1000);
  config.build_dir = canonical_directory(argv[2]);
  validate_build_directory(config.build_dir);
  config.maps_output = std::filesystem::weakly_canonical(argv[6]);
  config.trace_output = std::filesystem::weakly_canonical(argv[7]);
  if (std::string(argv[6]).empty() || std::string(argv[7]).empty() ||
      config.maps_output == config.trace_output ||
      (std::filesystem::exists(config.maps_output) &&
       std::filesystem::exists(config.trace_output) &&
       std::filesystem::equivalent(config.maps_output, config.trace_output))) {
    throw std::invalid_argument("MAPS_OUTPUT and TRACE_OUTPUT must differ");
  }
  for (const auto& path : {config.maps_output, config.trace_output}) {
    if (path.parent_path() == config.build_dir ||
        (std::filesystem::exists(path) &&
         !std::filesystem::is_regular_file(path))) {
      throw std::invalid_argument("output must be a regular file outside BUILD_DIR");
    }
    if (std::filesystem::exists(path) &&
        std::filesystem::equivalent(path, "/proc/self/exe")) {
      throw std::invalid_argument("output must not overwrite the running executable");
    }
    for (int id = 1; id <= kModuleCount; ++id) {
      if (std::filesystem::exists(path) &&
          std::filesystem::equivalent(
              path, config.build_dir /
                        ("libtls_pool_" + std::to_string(id) + ".so"))) {
        throw std::invalid_argument("output must not overwrite a pool module");
      }
    }
  }
  for (const auto& path : {config.maps_output, config.trace_output}) {
    std::ofstream output(path, std::ios::out | std::ios::trunc);
    output.close();
    if (!output) {
      throw std::invalid_argument("cannot prepare requested observer output");
    }
  }
  return config;
}

void reject_gpu_mappings() {
  std::ifstream maps("/proc/self/maps");
  if (!maps) {
    throw std::runtime_error("cannot inspect this process's library mappings");
  }
  for (std::string line; std::getline(maps, line);) {
    if (line.find("libnvidia") != std::string::npos ||
        line.find("libvulkan") != std::string::npos ||
        line.find("libcuda") != std::string::npos) {
      throw std::runtime_error("GPU library mapped into CPU-only fixture");
    }
  }
  if (!maps.eof()) {
    throw std::runtime_error("cannot finish reading process library mappings");
  }
}

void write_maps(const std::filesystem::path& output) {
  std::ifstream input("/proc/self/maps");
  if (!input) {
    throw std::runtime_error("cannot inspect this process's library mappings");
  }
  std::ofstream saved(output, std::ios::out | std::ios::trunc);
  if (!saved) {
    throw std::runtime_error("cannot write the requested maps output");
  }
  saved << input.rdbuf();
  saved.close();
  if (!saved) {
    throw std::runtime_error("cannot finish writing the requested maps output");
  }
}

std::string mapped_path(const std::string& line) {
  std::istringstream fields(line);
  std::string ignored;
  for (int index = 0; index < 5; ++index) {
    if (!(fields >> ignored)) {
      return {};
    }
  }
  std::string path;
  std::getline(fields, path);
  const auto first = path.find_first_not_of(' ');
  if (first == std::string::npos) {
    return {};
  }
  path.erase(0, first);
  constexpr char deleted_suffix[] = " (deleted)";
  constexpr std::size_t deleted_size = sizeof(deleted_suffix) - 1;
  if (path.size() >= deleted_size &&
      path.compare(path.size() - deleted_size, deleted_size, deleted_suffix) ==
          0) {
    path.erase(path.size() - deleted_size);
  }
  return path;
}

bool mapped_exactly(const std::filesystem::path& path) {
  std::ifstream maps("/proc/self/maps");
  if (!maps) {
    throw std::runtime_error("cannot inspect this process's library mappings");
  }
  const std::string expected = path.string();
  for (std::string line; std::getline(maps, line);) {
    if (mapped_path(line) == expected) {
      return true;
    }
  }
  if (!maps.eof()) {
    throw std::runtime_error("cannot finish reading process library mappings");
  }
  return false;
}

void require_unmapped(const std::filesystem::path& path) {
  if (mapped_exactly(path)) {
    throw std::runtime_error("module remained mapped after dlclose: " +
                             path.string());
  }
}

std::uint64_t token_for(int worker, int module, int round) {
  return static_cast<std::uint64_t>(round * 10000 + (worker + 1) * 100 +
                                    module + 1);
}

bool execute_job(int worker, const Job& job, int iterations,
                 Observation& observation, std::string& error) {
  try {
    if (job.cells[0] == nullptr || job.cells[1] == nullptr) {
      throw std::runtime_error("worker received a null TLS accessor");
    }
    std::array<std::uint64_t*, kModuleCount> cells{};
    for (int module = 0; module < kModuleCount; ++module) {
      cells[module] = job.cells[module]();
      if (cells[module] == nullptr) {
        throw std::runtime_error("TLS accessor returned null");
      }
      const auto expected_guard =
          kGuardBase + static_cast<std::uint64_t>(module + 1);
      if (cells[module][0] != expected_guard) {
        throw std::runtime_error("TLS guard word did not match module identity");
      }
      if (job.expect_initial && cells[module][1] != 0) {
        throw std::runtime_error("new module generation did not initialize TLS");
      }
      if (!job.expect_initial &&
          cells[module][1] != token_for(worker, module, job.round - 1)) {
        throw std::runtime_error("persistent worker TLS value was not retained");
      }
      cells[module][1] = token_for(worker, module, job.round);
      observation.addresses[static_cast<std::size_t>(module)] =
          reinterpret_cast<std::uintptr_t>(cells[module]);
    }
    if (cells[0] == cells[1]) {
      throw std::runtime_error("module TLS addresses were aliased");
    }
    for (int iteration = 0; iteration < iterations; ++iteration) {
      for (int module = 0; module < kModuleCount; ++module) {
        auto* current = job.cells[module]();
        const auto expected_guard =
            kGuardBase + static_cast<std::uint64_t>(module + 1);
        if (current != cells[module] || current[0] != expected_guard ||
            current[1] != token_for(worker, module, job.round)) {
          throw std::runtime_error("TLS isolation or guard retention failed");
        }
      }
    }
    observation.valid = true;
    return true;
  } catch (const std::exception& caught) {
    error = caught.what();
    return false;
  }
}

void verify_observations(const std::vector<Observation>& observations) {
  std::vector<std::uintptr_t> addresses;
  addresses.reserve(observations.size() * kModuleCount);
  for (const auto& observation : observations) {
    if (!observation.valid || observation.addresses[0] == 0 ||
        observation.addresses[1] == 0) {
      throw std::runtime_error("worker TLS observation was incomplete");
    }
    for (auto address : observation.addresses) {
      for (auto other : addresses) {
        if (address == other) {
          throw std::runtime_error("workers or modules shared a TLS address");
        }
      }
      addresses.push_back(address);
    }
  }
}

class PersistentPool {
 public:
  PersistentPool(int count, int iterations)
      : count_(count), iterations_(iterations) {
    workers_.reserve(static_cast<std::size_t>(count_));
    try {
      for (int index = 0; index < count_; ++index) {
        workers_.emplace_back([this, index] { worker(index); });
      }
      std::unique_lock<std::mutex> lock(mutex_);
      changed_.wait(lock, [&] { return ready_ == count_; });
    } catch (...) {
      stop();
      throw;
    }
  }

  PersistentPool(const PersistentPool&) = delete;
  PersistentPool& operator=(const PersistentPool&) = delete;

  ~PersistentPool() { stop(); }

  void run(const std::array<Cells, kModuleCount>& cells, int round,
           bool expect_initial, std::vector<Observation>& observations) {
    std::unique_lock<std::mutex> lock(mutex_);
    if (stopping_) {
      throw std::runtime_error("persistent worker pool is stopped");
    }
    if (failed_) {
      throw std::runtime_error(error_);
    }
    observations.assign(static_cast<std::size_t>(count_), Observation{});
    observations_ = &observations;
    job_ = Job{cells, round, expect_initial};
    completed_ = 0;
    ++generation_;
    changed_.notify_all();
    changed_.wait(lock, [&] { return completed_ == count_ || stopping_; });
    observations_ = nullptr;
    job_ = Job{};
    if (failed_) {
      throw std::runtime_error(error_);
    }
    if (stopping_ || completed_ != count_) {
      throw std::runtime_error("persistent worker pool stopped during a round");
    }
  }

  void stop() {
    {
      std::lock_guard<std::mutex> lock(mutex_);
      stopping_ = true;
      changed_.notify_all();
    }
    for (auto& worker : workers_) {
      if (worker.joinable()) {
        worker.join();
      }
    }
    workers_.clear();
  }

 private:
  void worker(int index) {
    std::unique_lock<std::mutex> lock(mutex_);
    ++ready_;
    changed_.notify_all();
    std::uint64_t seen_generation = 0;
    while (true) {
      changed_.wait(lock, [&] {
        return stopping_ || generation_ > seen_generation;
      });
      if (stopping_) {
        return;
      }
      Job job = job_;
      const std::uint64_t this_generation = generation_;
      auto* observations = observations_;
      lock.unlock();

      Observation observation;
      std::string error;
      const bool okay =
          execute_job(index, job, iterations_, observation, error);
      // Do not carry accessor pointers into the next wait or round.
      job = Job{};

      lock.lock();
      seen_generation = this_generation;
      if (observations != nullptr) {
        (*observations)[static_cast<std::size_t>(index)] = observation;
      }
      if (!okay && !failed_) {
        failed_ = true;
        error_ = error;
      }
      ++completed_;
      changed_.notify_all();
    }
  }

  const int count_;
  const int iterations_;
  std::vector<std::thread> workers_;
  std::mutex mutex_;
  std::condition_variable changed_;
  int ready_ = 0;
  int completed_ = 0;
  std::uint64_t generation_ = 0;
  bool stopping_ = false;
  bool failed_ = false;
  std::string error_;
  Job job_{};
  std::vector<Observation>* observations_ = nullptr;
};

void run_fresh_threads(int count, int iterations,
                       const std::array<Cells, kModuleCount>& cells, int round,
                       std::vector<Observation>& observations) {
  std::mutex mutex;
  std::condition_variable changed;
  int ready = 0;
  int completed = 0;
  bool released = false;
  bool retire = false;
  bool cancelled = false;
  bool failed = false;
  std::string error;
  observations.assign(static_cast<std::size_t>(count), Observation{});
  std::vector<std::thread> workers;
  workers.reserve(static_cast<std::size_t>(count));
  try {
    for (int index = 0; index < count; ++index) {
      workers.emplace_back([&, index] {
        {
          std::unique_lock<std::mutex> lock(mutex);
          ++ready;
          changed.notify_all();
          changed.wait(lock, [&] { return released; });
          if (cancelled) {
            return;
          }
        }
        Observation observation;
        std::string worker_error;
        const bool okay = execute_job(
            index, Job{cells, round, true}, iterations, observation,
            worker_error);
        {
          std::lock_guard<std::mutex> lock(mutex);
          observations[static_cast<std::size_t>(index)] = observation;
          if (!okay && !failed) {
            failed = true;
            error = worker_error;
          }
          ++completed;
        }
        changed.notify_all();
        std::unique_lock<std::mutex> lock(mutex);
        changed.wait(lock, [&] { return retire; });
      });
    }
    {
      std::unique_lock<std::mutex> lock(mutex);
      changed.wait(lock, [&] { return ready == count; });
      released = true;
    }
    changed.notify_all();
    {
      std::unique_lock<std::mutex> lock(mutex);
      changed.wait(lock, [&] { return completed == count; });
    }
    // Keep every thread's TLS alive until the address checks have completed.
    if (!failed) {
      verify_observations(observations);
    }
    {
      std::lock_guard<std::mutex> lock(mutex);
      retire = true;
    }
    changed.notify_all();
  } catch (...) {
    {
      std::lock_guard<std::mutex> lock(mutex);
      released = true;
      retire = true;
      cancelled = true;
    }
    changed.notify_all();
    for (auto& worker : workers) {
      if (worker.joinable()) {
        worker.join();
      }
    }
    throw;
  }
  for (auto& worker : workers) {
    worker.join();
  }
  if (failed) {
    throw std::runtime_error(error);
  }
}

void load_modules(std::array<Module, kModuleCount>& modules,
                  const std::filesystem::path& build_dir, int round,
                  Trace& trace) {
  for (int index = 0; index < kModuleCount; ++index) {
    modules[static_cast<std::size_t>(index)].load(
        index + 1, build_dir / ("libtls_pool_" + std::to_string(index + 1) +
                                ".so"));
    if (!mapped_exactly(modules[static_cast<std::size_t>(index)].path)) {
      throw std::runtime_error("loaded module was absent from exact-path maps");
    }
    reject_gpu_mappings();
    trace.module_load(round, index + 1);
  }
}

void unload_modules(std::array<Module, kModuleCount>& modules, int round,
                    Trace& trace) {
  for (int index = 0; index < kModuleCount; ++index) {
    auto& module = modules[static_cast<std::size_t>(index)];
    const auto path = module.path;
    module.close();
    require_unmapped(path);
    trace.module_unload(round, index + 1);
  }
}

void run_probe(const Config& config) {
  reject_gpu_mappings();
  Trace trace(config.trace_output);
  std::array<Module, kModuleCount> modules;
  std::unique_ptr<PersistentPool> persistent;
  int module_loads = 0;
  int module_closes = 0;
  int unload_checks = 0;
  std::vector<Observation> observations;

  try {
    if (config.mode == "pool-reload") {
      // Threads exist before the first dlopen in this scenario.
      persistent =
          std::make_unique<PersistentPool>(config.threads, config.iterations);
      for (int round = 1; round <= config.rounds; ++round) {
        load_modules(modules, config.build_dir, round, trace);
        module_loads += kModuleCount;
        std::array<Cells, kModuleCount> cells = {
            modules[0].cells, modules[1].cells};
        persistent->run(cells, round, true, observations);
        verify_observations(observations);
        trace.round_complete(round, config.threads);
        if (round == config.rounds) {
          persistent->stop();
          write_maps(config.maps_output);
        }
        cells = {};
        observations.clear();
        unload_modules(modules, round, trace);
        module_closes += kModuleCount;
        unload_checks += kModuleCount;
      }
    } else if (config.mode == "pool-reuse") {
      load_modules(modules, config.build_dir, 1, trace);
      module_loads = kModuleCount;
      persistent =
          std::make_unique<PersistentPool>(config.threads, config.iterations);
      std::array<Cells, kModuleCount> cells = {modules[0].cells,
                                             modules[1].cells};
      std::vector<Observation> previous;
      for (int round = 1; round <= config.rounds; ++round) {
        persistent->run(cells, round, round == 1, observations);
        verify_observations(observations);
        if (round > 1) {
          for (std::size_t index = 0; index < observations.size(); ++index) {
            if (observations[index].addresses != previous[index].addresses) {
              throw std::runtime_error("persistent worker TLS address changed");
            }
          }
        }
        previous = observations;
        trace.round_complete(round, config.threads);
      }
      persistent->stop();
      write_maps(config.maps_output);
      cells = {};
      observations.clear();
      previous.clear();
      unload_modules(modules, config.rounds, trace);
      module_closes = kModuleCount;
      unload_checks = kModuleCount;
    } else {
      for (int round = 1; round <= config.rounds; ++round) {
        load_modules(modules, config.build_dir, round, trace);
        module_loads += kModuleCount;
        std::array<Cells, kModuleCount> cells = {
            modules[0].cells, modules[1].cells};
        run_fresh_threads(config.threads, config.iterations, cells, round,
                          observations);
        verify_observations(observations);
        trace.round_complete(round, config.threads);
        if (round == config.rounds) {
          write_maps(config.maps_output);
        }
        cells = {};
        observations.clear();
        unload_modules(modules, round, trace);
        module_closes += kModuleCount;
        unload_checks += kModuleCount;
      }
    }
    reject_gpu_mappings();
  } catch (...) {
    if (persistent != nullptr) {
      persistent->stop();
    }
    throw;
  }

  persistent.reset();
  const int jobs_completed = config.threads * config.rounds;
  std::cout << "{\"status\":\"POOL_FIXTURE_PASS\",\"mode\":\""
            << config.mode << "\",\"threads\":" << config.threads
            << ",\"rounds\":" << config.rounds
            << ",\"iterations\":" << config.iterations << ",\"modules\":2"
            << ",\"jobs_completed\":" << jobs_completed
            << ",\"module_loads\":" << module_loads
            << ",\"module_closes\":" << module_closes
            << ",\"unload_checks\":" << unload_checks
            << ",\"gpu_libraries_mapped\":false"
            << ",\"carla_runtime_accepted\":false"
            << ",\"fault_reproduced\":false}\n";
}

}  // namespace

int main(int argc, char** argv) {
  try {
    const Config config = parse_arguments(argc, argv);
    run_probe(config);
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "POOL_FIXTURE_FAIL: " << error.what() << '\n';
    return 2;
  }
}
