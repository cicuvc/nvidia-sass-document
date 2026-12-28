cmake_minimum_required(VERSION 3.20)
project(SASSGlobalISel LANGUAGES C CXX)
find_package(LLVM CONFIG REQUIRED)
if(NOT LLVM_VERSION_MAJOR EQUAL 23)
  message(FATAL_ERROR "This out-of-tree target requires LLVM 23")
endif()
find_program(SASS_TABLEGEN llvm-tblgen HINTS "${LLVM_TOOLS_BINARY_DIR}" REQUIRED)
set(tablegen_includes)
foreach(dir IN LISTS LLVM_INCLUDE_DIRS)
  list(APPEND tablegen_includes -I "${dir}")
endforeach()
function(sass_tablegen name generator)
  set(output "${CMAKE_CURRENT_BINARY_DIR}/SASSGen${name}.inc")
  add_custom_command(OUTPUT "${output}"
    COMMAND "${SASS_TABLEGEN}" "-gen-${generator}" ${tablegen_includes} -I "${CMAKE_CURRENT_SOURCE_DIR}"
            "${CMAKE_CURRENT_SOURCE_DIR}/SASS.td" -o "${output}" -d "${output}.d"
    DEPENDS SASS.td DEPFILE "${output}.d" VERBATIM)
  set(generated ${generated} "${output}" PARENT_SCOPE)
endfunction()
sass_tablegen(RegisterInfo register-info)
sass_tablegen(InstrInfo instr-info)
sass_tablegen(SubtargetInfo subtarget)
sass_tablegen(RegisterBank register-bank)

add_executable(sass-llc ${generated}
  Driver.cpp Target.cpp Lowering.cpp
  IRPrepare.cpp IRVectors.cpp IRMemory.cpp IRFloat.cpp FP32Division.cpp Double.cpp VariableDivision.cpp BFloat.cpp
  Bindings.cpp Validate.cpp PrivateMemory.cpp ConstantMemory.cpp Shared.cpp Async.cpp Tensor.cpp Packed.cpp Vector.cpp TuplePHI.cpp
  BitOps.cpp Float.cpp Approx.cpp FP32.cpp Refine.cpp ConstantDivision.cpp Legalizer.cpp
  HighMultiply.cpp Address.cpp SharedAddress.cpp WideMemory.cpp Combine.cpp
  Selector.cpp SelectLogic.cpp SelectAtomic.cpp SelectMemory.cpp
  SelectIntrinsic.cpp Eliminate.cpp SinkConstants.cpp Convergence.cpp Export.cpp)
target_include_directories(sass-llc SYSTEM PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
target_include_directories(sass-llc SYSTEM PRIVATE ${LLVM_INCLUDE_DIRS})
target_compile_features(sass-llc PRIVATE cxx_std_17)
target_compile_options(sass-llc PRIVATE -Wall -Wextra -fno-exceptions)
if(NOT LLVM_ENABLE_RTTI)
  target_compile_options(sass-llc PRIVATE -fno-rtti)
endif()
if(LLVM_ENABLE_ASSERTIONS)
  # NDEBUG affects layout of LLVM objects in the public headers.
  target_compile_options(sass-llc PRIVATE -UNDEBUG)
else()
  target_compile_definitions(sass-llc PRIVATE NDEBUG)
endif()
# The LLVM 23 development series renamed the machine uniformity hook.
include(CheckCXXSourceCompiles)
set(CMAKE_REQUIRED_INCLUDES ${LLVM_INCLUDE_DIRS})
check_cxx_source_compiles("#include <llvm/ADT/Uniformity.h>
int main() { (void)llvm::ValueUniformity::Default; }" SASS_VALUE_UNIFORMITY)
unset(CMAKE_REQUIRED_INCLUDES)
if(SASS_VALUE_UNIFORMITY)
  target_compile_definitions(sass-llc PRIVATE SASS_VALUE_UNIFORMITY)
endif()
# Some GlobalISel extension points have hidden visibility in libLLVM.so.
llvm_map_components_to_libnames(llvm_libs GlobalISel IRReader CodeGen SelectionDAG ScalarOpts InstCombine TransformUtils)
target_link_libraries(sass-llc PRIVATE ${llvm_libs})
install(TARGETS sass-llc RUNTIME DESTINATION bin)

include(CTest)
if(BUILD_TESTING)
  find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
  add_test(NAME sassllvm
    COMMAND "${CMAKE_COMMAND}" -E env "SASS_LLC=$<TARGET_FILE:sass-llc>"
            "${Python3_EXECUTABLE}" -m unittest discover -s tests/sassllvm -v
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/..")
endif()
