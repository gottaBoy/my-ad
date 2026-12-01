#include <dlfcn.h>

#include <charconv>
#include <condition_variable>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <mutex>
#include <set>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

using Cells = std::uint64_t* (*)();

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
}

void write_maps(const std::filesystem::path& output) {
  std::ifstream input("/proc/self/maps");
  if (!input) {
    throw std::runtime_error("cannot inspect this process's library mappings");
  }
  std::ofstream saved(output);
  if (!saved) {
    throw std::runtime_error("cannot write the requested maps output");
  }
  saved << input.rdbuf();
  saved.close();
  if (!saved) {
    throw std::runtime_error("cannot finish writing the requested maps output");
  }
}

struct Module {
  void* handle = nullptr;
  Cells cells = nullptr;

  ~Module() {
    if (handle) {
      dlclose(handle);
    }
  }

  void load(const std::filesystem::path& path, bool already_loaded) {
    const int flags = RTLD_NOW | RTLD_LOCAL | (already_loaded ? RTLD_NOLOAD : 0);
    handle = dlopen(path.c_str(), flags);
    if (!handle) {
      const char* error = dlerror();
      throw std::runtime_error(error ? error : "fixture was not preloaded");
    }
    cells = reinterpret_cast<Cells>(dlsym(handle, "tls_fixture_cells"));
    if (!cells) {
      throw std::runtime_error("fixture TLS accessor is missing");
    }
    Dl_info info{};
    if (dladdr(reinterpret_cast<void*>(cells), &info) == 0 ||
        !info.dli_fname ||
        std::filesystem::canonical(info.dli_fname) != path) {
      throw std::runtime_error("accessor came from an unexpected library");
    }
  }
};

struct Observation {
  std::uintptr_t address = 0;
  bool valid = false;
};

int run(const std::string& mode, const std::filesystem::path& path,
        int thread_count, int iterations,
        const std::filesystem::path* maps_output) {
  reject_gpu_mappings();
  Module module;
  if (mode != "late") {
    module.load(path, mode == "preload");
  }

  std::mutex mutex;
  std::condition_variable changed;
  int ready = 0;
  bool released = false;
  bool abort = false;
  std::vector<Observation> observations(static_cast<std::size_t>(thread_count));
  std::vector<std::thread> workers;
  workers.reserve(static_cast<std::size_t>(thread_count));
  const auto release = [&](bool cancelled) {
    {
      std::lock_guard<std::mutex> guard(mutex);
      abort = cancelled;
      released = true;
    }
    changed.notify_all();
  };
  const auto join = [&] {
    for (auto& worker : workers) {
      worker.join();
    }
  };

  try {
    for (int index = 0; index < thread_count; ++index) {
      workers.emplace_back([&, index] {
        {
          std::unique_lock<std::mutex> guard(mutex);
          ++ready;
          changed.notify_all();
          changed.wait(guard, [&] { return released; });
          if (abort) {
            return;
          }
        }
        auto& observation = observations[static_cast<std::size_t>(index)];
        auto* cells = module.cells();
        if (!cells) {
          return;
        }
        observation.address = reinterpret_cast<std::uintptr_t>(cells);
        bool valid = cells[0] == 0x12345678u && cells[1] == 0;
        const auto value = static_cast<std::uint64_t>(index + 1);
        cells[1] = value;
        for (int iteration = 0; iteration < iterations; ++iteration) {
          valid = valid && module.cells() == cells &&
                  cells[0] == 0x12345678u && cells[1] == value;
          std::this_thread::yield();
        }
        observation.valid = valid;
      });
    }
    {
      std::unique_lock<std::mutex> guard(mutex);
      changed.wait(guard, [&] { return ready == thread_count; });
    }
    // In late mode, every worker is already alive and waiting before dlopen.
    if (mode == "late") {
      module.load(path, false);
    }
    release(false);
  } catch (...) {
    release(true);
    join();
    throw;
  }
  join();
  reject_gpu_mappings();
  if (maps_output) {
    // Module is still in scope, so the fixture DSO is present in this snapshot.
    write_maps(*maps_output);
  }

  std::set<std::uintptr_t> addresses;
  for (const auto& observation : observations) {
    if (!observation.valid || observation.address == 0) {
      throw std::runtime_error("TLS initial value, isolation or retention failed");
    }
    addresses.insert(observation.address);
  }
  if (addresses.size() != observations.size()) {
    throw std::runtime_error("workers shared a TLS address");
  }
  std::cout << "{\"status\":\"FIXTURE_PASS\",\"mode\":\"" << mode
            << "\",\"threads\":" << thread_count
            << ",\"iterations\":" << iterations
            << ",\"unique_tls_addresses\":" << addresses.size()
            << ",\"gpu_libraries_mapped\":false"
            << ",\"carla_runtime_accepted\":false}\n";
  return 0;
}

int main(int argc, char** argv) {
  try {
    if (argc != 5 && argc != 6) {
      throw std::invalid_argument(
          "usage: tls_probe early|late|preload MODULE THREADS ITERATIONS [MAPS_OUTPUT]");
    }
    const std::string mode(argv[1]);
    if (mode != "early" && mode != "late" && mode != "preload") {
      throw std::invalid_argument("unknown load-order mode");
    }
    const int threads = bounded_number(argv[3], 4);
    const int iterations = bounded_number(argv[4], 10000);
    const auto path = std::filesystem::canonical(argv[2]);
    if (path.filename() != "libtls_fixture.so") {
      throw std::invalid_argument("only the self-built libtls_fixture.so is supported");
    }
    const std::filesystem::path maps_output =
        argc == 6 ? std::filesystem::path(argv[5]) : std::filesystem::path();
    return run(mode, path, threads, iterations,
               argc == 6 ? &maps_output : nullptr);
  } catch (const std::exception& error) {
    std::cerr << "FIXTURE_FAIL: " << error.what() << '\n';
    return 2;
  }
}
