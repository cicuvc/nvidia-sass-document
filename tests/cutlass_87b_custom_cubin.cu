// Runtime equivalence harness for CUTLASS example 87b.
//
// Build with CUTLASS_87B_SOURCE pointing at the example .cu.  The cooperative
// and pingpong kernels are each run natively, then replaced through the CUDA
// driver API and compared bit-for-bit.

#include <cuda.h>
#include <cuda_runtime.h>

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

#define main cutlass_87b_sample_main
#include CUTLASS_87B_SOURCE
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

template <class Gemm>
bool run_replacement(Options& options, CUmodule module, char const* label) {
  initialize(options);

  Gemm gemm;
  auto arguments = args_from_options<Gemm>(options);
  size_t workspace_size = Gemm::get_workspace_size(arguments);
  cutlass::device_memory::allocation<uint8_t> workspace(workspace_size);
  CUTLASS_CHECK(gemm.can_implement(arguments));
  CUTLASS_CHECK(gemm.initialize(arguments, workspace.get()));

  CUTLASS_CHECK(gemm.run());
  CUDA_CHECK(cudaDeviceSynchronize());

  size_t output_bytes = size_t(options.m) * options.n * options.l *
                        sizeof(ElementD);
  std::vector<ElementD> native(output_bytes / sizeof(ElementD));
  CUDA_CHECK(cudaMemcpy(native.data(), tensor_D.device_data(), output_bytes,
                        cudaMemcpyDeviceToHost));

  CUTLASS_CHECK(gemm.initialize(arguments, workspace.get()));
  auto params = gemm.params();
  CUDA_CHECK(cudaMemset(tensor_D.device_data(), 0xff, output_bytes));
  CUDA_CHECK(cudaDeviceSynchronize());

  dim3 block = Gemm::GemmKernel::get_block_shape();
  dim3 grid = Gemm::get_grid_shape(params);
  int smem_size = Gemm::GemmKernel::SharedStorageSize;

  char const* kernel_name = nullptr;
  CUDA_CHECK(cudaFuncGetName(
      &kernel_name,
      reinterpret_cast<void const*>(cutlass::device_kernel<typename Gemm::GemmKernel>)));
  std::printf("%s kernel=%s grid=(%u,%u,%u) block=(%u,%u,%u) smem=%d\n",
              label, kernel_name, grid.x, grid.y, grid.z,
              block.x, block.y, block.z, smem_size);

  CUfunction function = nullptr;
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
  std::fprintf(stderr, "%s replacement submitted\n", label);
  CUDA_CHECK(cudaDeviceSynchronize());
  std::fprintf(stderr, "%s replacement synchronized\n", label);

  std::vector<ElementD> replaced(output_bytes / sizeof(ElementD));
  CUDA_CHECK(cudaMemcpy(replaced.data(), tensor_D.device_data(), output_bytes,
                        cudaMemcpyDeviceToHost));
  if (std::memcmp(native.data(), replaced.data(), output_bytes) != 0) {
    for (size_t i = 0; i < replaced.size(); ++i) {
      if (std::memcmp(&native[i], &replaced[i], sizeof(ElementD)) != 0) {
        std::fprintf(stderr,
                     "%s mismatch element %zu: native=%04x replacement=%04x\n",
                     label, i, reinterpret_cast<uint16_t const&>(native[i]),
                     reinterpret_cast<uint16_t const&>(replaced[i]));
        break;
      }
    }
    return false;
  }

  bool reference_ok = verify(options);
  std::printf("%s native=replacement (%zu elements), reference=%s\n",
              label, replaced.size(), reference_ok ? "Passed" : "Failed");
  return reference_ok;
}

int main(int argc, char const** argv) {
  if (argc < 2) {
    std::fprintf(stderr, "usage: %s CUBIN [--m=N --n=N --k=N ...]\n", argv[0]);
    return 2;
  }
  char const* replacement_path = argv[1];
  std::vector<char const*> option_argv;
  option_argv.push_back(argv[0]);
  for (int i = 2; i < argc; ++i) {
    option_argv.push_back(argv[i]);
  }

  Options options;
  options.parse(int(option_argv.size()), option_argv.data());
  seed = 0x87B;
  CUDA_CHECK(cudaFree(nullptr));

  auto image = read_file(replacement_path);
  CUmodule module = nullptr;
  CHECK_CU(cuModuleLoadData(&module, image.data()));
  bool ok = run_replacement<CooperativeGemm>(options, module, "cooperative");
  ok &= run_replacement<PingpongGemm>(options, module, "pingpong");
  CHECK_CU(cuModuleUnload(module));
  return ok ? 0 : 1;
}
