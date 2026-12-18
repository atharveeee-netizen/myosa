cmake_minimum_required(VERSION 3.16)
project(qcrt_core LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

set(QCRT_CORE_SOURCES
    src/types.cpp
    src/config.cpp
    src/dsp.cpp
    src/bootstrap.cpp
    src/gates.cpp
    src/fsm.cpp
    src/protocol.cpp
    src/self_check.cpp
)

add_library(qcrt_core STATIC ${QCRT_CORE_SOURCES})
target_include_directories(qcrt_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)

add_library(qcrt_core_shared SHARED ${QCRT_CORE_SOURCES} src/capi.cpp)
target_include_directories(qcrt_core_shared PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_compile_definitions(qcrt_core_shared PRIVATE QCRT_BUILD_DLL)
set_target_properties(qcrt_core_shared PROPERTIES OUTPUT_NAME "qcrt_core")

enable_testing()
add_executable(test_core ../tests/cpp/test_core.cpp)
target_link_libraries(test_core PRIVATE qcrt_core)
add_test(NAME test_core COMMAND test_core)
