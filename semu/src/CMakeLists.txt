add_library(semu_core
  core/status.cpp
  core/fault.cpp
  core/word.cpp
  core/capability.cpp
  core/version.cpp
  memory/memory.cpp
  memory/module_storage.cpp
  memory/array.cpp
  context/context.cpp
  context/interpreter_backend.cpp
  exec/cluster.cpp
  exec/mechanism.cpp
  exec/mechanism_frontend.cpp
  exec/mechanism_decode.cpp
  exec/mechanism_registers.cpp
  exec/mechanism_schedule.cpp
  interpreter/common/launch.cpp
  interpreter/common/cta.cpp
  interpreter/common/run.cpp
  interpreter/common/stepping.cpp
  interpreter/common/host_workers.cpp
  interpreter/common/operands.cpp
  interpreter/common/packed.cpp
  interpreter/common/packed_convert.cpp
  interpreter/common/scheduler.cpp
  interpreter/common/dispatch.cpp
  interpreter/common/async_groups.cpp
  interpreter/common/async_control.cpp
  interpreter/common/events.cpp
  interpreter/common/registry.cpp
  interpreter/common/control_flow.cpp
  interpreter/common/barrier.cpp
  interpreter/common/cbu_state.cpp
  interpreter/common/branch.cpp
  interpreter/common/device_printf.cpp
  interpreter/common/fp_vector.cpp
  interpreter/common/predicate.cpp
  interpreter/common/fp_arithmetic.cpp
  interpreter/common/integer.cpp
  interpreter/common/bit_ops.cpp
  interpreter/common/register_permute.cpp
  interpreter/common/vector_integer.cpp
  interpreter/common/collectives.cpp
  interpreter/common/cluster.cpp
  interpreter/common/constant.cpp
  interpreter/common/memory.cpp
  interpreter/common/array.cpp
  interpreter/common/array_sampler.cpp
  interpreter/common/surface.cpp
  interpreter/common/texture.cpp
  interpreter/common/load_store.cpp
  interpreter/common/special.cpp
  interpreter/common/sfu.cpp
  interpreter/common/mbarrier.cpp
  interpreter/common/tensor.cpp
  interpreter/common/matrix.cpp
  interpreter/common/matrix_fast.cpp
  interpreter/common/matrix_fast_hmma.cpp
  interpreter/common/matrix_fast_integer.cpp
  interpreter/common/warpgroup.cpp
  interpreter/common/tmem.cpp
  interpreter/common/umma.cpp
  interpreter/common/tma.cpp
  exec/debugger.cpp
  tensor/tensor_map.cpp
  tensor/tensor.cpp
  tensor/matrix.cpp
  tensor/mbarrier.cpp
  fp/fp.cpp
  fp/mufu.cpp
  fp/fast_fp.cpp
  memory/memory_service.cpp
  memory/atomic.cpp
  memory/global.cpp
  context/mock_backend.cpp
  memory/l1tex_model.cpp
  memory/shared_bank.cpp
  memory/global_model.cpp
  profiler/profiler.cpp
  exec/subcore_scheduler.cpp
  memory/l2_events.cpp
  core/hb_clock.cpp
  memory/race_detector.cpp
  decoder/expr.cpp
  decoder/plan.cpp
  decoder/decoder.cpp
  decoder/render.cpp
  cubin/loader.cpp
  ${CMAKE_CURRENT_SOURCE_DIR}/../generated/capability_data.cpp
  ${CMAKE_CURRENT_SOURCE_DIR}/../generated/isa_data.cpp
)

include(interpreter/fast/fast.cmake)

# Keep exceptions for generated ISA expressions local to this translation unit.
if(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  # Condition thunks can have constant operands on either side of ||.
  set_source_files_properties(
    ${CMAKE_CURRENT_SOURCE_DIR}/../generated/isa_data.cpp
    PROPERTIES COMPILE_OPTIONS
              "-Wno-constant-logical-operand;-Wno-overlength-strings")
elseif(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
  # Size predicates compare extracted unsigned fields with the full ISA enum,
  # including -1 and values that cannot fit in a particular encoding.
  set_source_files_properties(
    ${CMAKE_CURRENT_SOURCE_DIR}/../generated/isa_data.cpp
    PROPERTIES COMPILE_OPTIONS
              "-Wno-tautological-compare;-Wno-sign-compare")
endif()
target_include_directories(semu_core PUBLIC
  ${CMAKE_CURRENT_SOURCE_DIR}/../include
  ${CMAKE_CURRENT_SOURCE_DIR}/../generated
)
find_package(Threads REQUIRED)
target_link_libraries(semu_core PUBLIC semu_buildinfo Threads::Threads)
target_compile_features(semu_core PUBLIC cxx_std_20)
target_compile_options(semu_core PRIVATE ${SEMU_WARN_FLAGS})

# fp.cpp computes FP results under a dynamic fenv rounding mode; this flag
# (with `#pragma STDC FENV_ACCESS ON`) is the compile contract that stops the
# optimizer from folding/reassociating the rounding-mode-dependent arithmetic.
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
  set_source_files_properties(fp/fp.cpp PROPERTIES
    COMPILE_OPTIONS "-frounding-math")
  # tensor.cpp uses __int128 for the FDA/GDFS fixed-point accumulators (the
  # worst-case OMMA scale alignment needs >64 bits); __int128 is a GNU/Clang
  # extension so -Wpedantic is relaxed for this translation unit only.
  set_source_files_properties(tensor/tensor.cpp PROPERTIES
    COMPILE_OPTIONS "-Wno-pedantic")
endif()
