# Vectorized warp execution is part of the ordinary CPU-only build.
target_sources(semu_core PRIVATE
  ${CMAKE_CURRENT_LIST_DIR}/program.cpp
  ${CMAKE_CURRENT_LIST_DIR}/lower.cpp
  ${CMAKE_CURRENT_LIST_DIR}/loop.cpp
  ${CMAKE_CURRENT_LIST_DIR}/global.cpp
  ${CMAKE_CURRENT_LIST_DIR}/local.cpp
  ${CMAKE_CURRENT_LIST_DIR}/shared.cpp
  ${CMAKE_CURRENT_LIST_DIR}/uniform.cpp
  ${CMAKE_CURRENT_LIST_DIR}/broadcast.cpp
  ${CMAKE_CURRENT_LIST_DIR}/cta_broadcast.cpp
  ${CMAKE_CURRENT_LIST_DIR}/simd.cpp)

option(SEMU_ENABLE_X86_SIMD "Build the optional AVX2 host dispatch for warp arithmetic" ON)
if(NOT SEMU_ENABLE_X86_SIMD)
  set_property(SOURCE ${CMAKE_CURRENT_LIST_DIR}/simd.cpp
                      interpreter/common/matrix_fast.cpp
                      interpreter/common/matrix_fast_hmma.cpp
                      interpreter/common/matrix_fast_integer.cpp
               APPEND PROPERTY COMPILE_DEFINITIONS SEMU_PORTABLE_VECTOR_ONLY=1)
endif()

option(SEMU_ENABLE_LLVM "Enable optional LLVM ORC JIT for fast ALU blocks" OFF)
if(SEMU_ENABLE_LLVM)
  # LLVMConfig probes libedit and FFI with small C programs.
  enable_language(C)
  find_package(LLVM REQUIRED CONFIG)
  message(STATUS "semu: LLVM ${LLVM_PACKAGE_VERSION} ORC JIT enabled")
  add_library(semu_jit OBJECT ${CMAKE_CURRENT_LIST_DIR}/llvm.cpp)
  set_target_properties(semu_jit PROPERTIES POSITION_INDEPENDENT_CODE ON)
  target_link_libraries(semu_jit PRIVATE semu_buildinfo)
  target_compile_options(semu_jit PRIVATE ${SEMU_WARN_FLAGS})
  target_include_directories(semu_jit PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../include)
  target_include_directories(semu_jit SYSTEM PRIVATE ${LLVM_INCLUDE_DIRS})
  if(NOT LLVM_ENABLE_RTTI AND CMAKE_CXX_COMPILER_ID MATCHES "Clang|GNU")
    target_compile_options(semu_jit PRIVATE -fno-rtti)
  endif()
  target_sources(semu_core PRIVATE $<TARGET_OBJECTS:semu_jit>)
  set_property(SOURCE ${CMAKE_CURRENT_LIST_DIR}/program.cpp APPEND
               PROPERTY COMPILE_DEFINITIONS SEMU_WITH_LLVM=1)
  if(TARGET LLVM)
    target_link_libraries(semu_core PRIVATE LLVM)
  else()
    llvm_map_components_to_libnames(SEMU_LLVM_LIBS core orcjit native)
    target_link_libraries(semu_core PRIVATE ${SEMU_LLVM_LIBS})
  endif()
endif()
