#include <cstdint>

// Two words deliberately exercise a TLS write eight bytes from the base.
thread_local std::uint64_t fixture_cells[2] = {0x12345678u, 0};

extern "C" std::uint64_t* tls_fixture_cells() {
  return fixture_cells;
}
