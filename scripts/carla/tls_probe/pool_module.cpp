#include <cstdint>

#ifndef TLS_POOL_ID
#error "TLS_POOL_ID must be defined as 1 or 2"
#endif

#if TLS_POOL_ID != 1 && TLS_POOL_ID != 2
#error "TLS_POOL_ID must be 1 or 2"
#endif

namespace {

// Internal linkage keeps the TLS object private to each DSO.  Hidden visibility
// also prevents an accidentally exported TLS symbol from being interposed.
__attribute__((visibility("hidden"))) thread_local std::uint64_t pool_cells[2] = {
    static_cast<std::uint64_t>(0x12345678u + TLS_POOL_ID), 0};

}  // namespace

extern "C" __attribute__((visibility("default"))) std::uint64_t* tls_pool_cells() {
  return pool_cells;
}
