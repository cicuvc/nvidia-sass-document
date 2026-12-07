// Runtime equivalence harness for CUTLASS example 87a.
//
// Build with CUTLASS_87A_SOURCE pointing at the example .cu.  The harness
// reuses the example's own types, tensor initialization and Params lowering,
// runs the statically linked native kernel once, then loads a replacement
// cubin and launches it with the same Params/grid/block/shared memory.

#include <cuda.h>
#include <cuda_runtime.h>

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

#define main cutlass_87a_sample_main
#include CUTLASS_87A_SOURCE
#undef main

#define CHECK_CU(expr)                                                        \
  do {                                                                        \
    CUresult _r = (expr);                                                     \
    if (_r != CUDA_SUCCESS) {                                                 \
      const char* _s = nullptr;                                               \
      cuGetErrorString(_r, &_s);                                              \
      throw std::runtime_error(std::string(#expr) + ": " +                   \
                               (_s ? _s : "unknown CUDA driver error"));       \
    }                                                                         \
  } while (0)

static std::vector<char> read_file(char const* path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) {
    throw std::runtime_error(std::string("cannot open ") + path);
  }
  return std::vector<char>(std::istreambuf_iterator<char>(in), {});
}

int main(int argc, char const** argv) {
  if (argc < 2) {
    std::fprintf(stderr, "usage: %s CUBIN [--m=N --n=N --k=N ...]\n", argv[0]);
    return 2;
  }
  char const* replacement_path = argv[1];

  Options options;
  std::vector<char const*> option_argv;
  option_argv.push_back(argv[0]);
  for (int i = 2; i < argc; ++i) {
    option_argv.push_back(argv[i]);
  }
  options.parse(int(option_argv.size()), option_argv.data());

  // The stock example leaves this static global zero-initialized.
  seed = 0x87A;
  initialize(options);

  Gemm gemm;
  auto arguments = args_from_options(options);
  size_t workspace_size = Gemm::get_workspace_size(arguments);
  cutlass::device_memory::allocation<uint8_t> workspace(workspace_size);
  CUTLASS_CHECK(gemm.can_implement(arguments));

  CUTLASS_CHECK(gemm.initialize(arguments, workspace.get()));
  auto params = gemm.params();
  dim3 block = GemmKernel::get_block_shape();
  dim3 grid = Gemm::get_grid_shape(params);
  int smem_size = GemmKernel::SharedStorageSize;

  CUTLASS_CHECK(gemm.run());
  CUDA_CHECK(cudaDeviceSynchronize());

  size_t output_bytes = size_t(options.m) * options.n * options.l *
                        sizeof(ElementD);
  std::vector<ElementD> native(output_bytes / sizeof(ElementD));
  CUDA_CHECK(cudaMemcpy(native.data(), tensor_D.device_data(), output_bytes,
                        cudaMemcpyDeviceToHost));

  // Give the replacement a fresh scheduler workspace and make a skipped
  // output store observable. The native launch left its result in tensor_D.
  CUTLASS_CHECK(gemm.initialize(arguments, workspace.get()));
  params = gemm.params();
  CUDA_CHECK(cudaMemset(tensor_D.device_data(), 0xff, output_bytes));
  CUDA_CHECK(cudaDeviceSynchronize());

  const char* kernel_name = nullptr;
  CUDA_CHECK(cudaFuncGetName(
      &kernel_name,
      reinterpret_cast<void const*>(cutlass::device_kernel<GemmKernel>)));
  std::printf("kernel=%s grid=(%u,%u,%u) block=(%u,%u,%u) smem=%d\n",
              kernel_name, grid.x, grid.y, grid.z, block.x, block.y, block.z,
              smem_size);

  auto image = read_file(replacement_path);
  CUmodule module = nullptr;
  CUfunction function = nullptr;
  CHECK_CU(cuModuleLoadData(&module, image.data()));
  CHECK_CU(cuModuleGetFunction(&function, module, kernel_name));
  CHECK_CU(cuFuncSetAttribute(function,
                              CU_FUNC_ATTRIBUTE_MAX_DYNAMIC_SHARED_SIZE_BYTES,
                              smem_size));

  CUlaunchAttribute attribute{};
  attribute.id = CU_LAUNCH_ATTRIBUTE_CLUSTER_DIMENSION;
  attribute.value.clusterDim.x = 1;
  attribute.value.clusterDim.y = 1;
  attribute.value.clusterDim.z = 1;

  CUlaunchConfig config{};
  config.gridDimX = grid.x;
  config.gridDimY = grid.y;
  config.gridDimZ = grid.z;
  config.blockDimX = block.x;
  config.blockDimY = block.y;
  config.blockDimZ = block.z;
  config.sharedMemBytes = smem_size;
  config.hStream = nullptr;
  config.attrs = &attribute;
  config.numAttrs = 1;

  void* kernel_params[] = {&params};
  CHECK_CU(cuLaunchKernelEx(&config, function, kernel_params, nullptr));
  std::fprintf(stderr, "replacement submitted\n");
  CUDA_CHECK(cudaDeviceSynchronize());
  std::fprintf(stderr, "replacement synchronized\n");

  std::vector<ElementD> replaced(output_bytes / sizeof(ElementD));
  CUDA_CHECK(cudaMemcpy(replaced.data(), tensor_D.device_data(), output_bytes,
                        cudaMemcpyDeviceToHost));
  if (std::memcmp(native.data(), replaced.data(), output_bytes) != 0) {
    for (size_t i = 0; i < replaced.size(); ++i) {
      if (std::memcmp(&native[i], &replaced[i], sizeof(ElementD)) != 0) {
        std::fprintf(stderr,
                     "mismatch element %zu: native=%04x replacement=%04x\n",
                     i, reinterpret_cast<uint16_t const&>(native[i]),
                     reinterpret_cast<uint16_t const&>(replaced[i]));
        break;
      }
    }
    return 1;
  }

  bool reference_ok = verify(options);
  std::printf("native=replacement (%zu elements), reference=%s\n",
              replaced.size(), reference_ok ? "Passed" : "Failed");

  CHECK_CU(cuModuleUnload(module));
  return reference_ok ? 0 : 1;
}
