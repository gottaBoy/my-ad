cmake_minimum_required(VERSION 3.16)
project(carla_tls_fixture LANGUAGES CXX)

if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux"
   OR NOT CMAKE_SYSTEM_PROCESSOR MATCHES "^(aarch64|arm64)$"
   OR NOT CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
  message(FATAL_ERROR "This fixture requires Linux AArch64 and GCC; no GPU SDK.")
endif()

find_package(Threads REQUIRED)
add_library(tls_fixture SHARED module.cpp)
target_compile_features(tls_fixture PRIVATE cxx_std_17)
target_compile_options(tls_fixture PRIVATE
  -Wall -Wextra -Werror -ftls-model=global-dynamic -mtls-dialect=desc)
add_executable(tls_probe probe.cpp)
target_compile_features(tls_probe PRIVATE cxx_std_17)
target_compile_options(tls_probe PRIVATE -Wall -Wextra -Werror)
target_link_libraries(tls_probe PRIVATE Threads::Threads ${CMAKE_DL_LIBS})
