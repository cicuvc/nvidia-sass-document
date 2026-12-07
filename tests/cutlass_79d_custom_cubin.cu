// Runtime equivalence harness for CUTLASS 79d grouped NVFP4 GEMM.

#include <cuda.h>
#include <cuda_runtime.h>

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

#define main cutlass_79d_sample_main
#include CUTLASS_79D_SOURCE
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

template <class Element>
static size_t tensor_bytes(cutlass::HostTensor<Element, cutlass::layout::PackedVectorLayout> const& tensor) {
  return (size_t(tensor.capacity()) * cutlass::sizeof_bits<Element>::value + 7) / 8;
}

template <class Gemm>
bool run_replacement(Options& options, CUmodule module, char const* label) {
  Gemm gemm;
  auto arguments = args_from_options<Gemm>(options, false);
  size_t workspace_size = Gemm::get_workspace_size(arguments);
  cutlass::device_memory::allocation<uint8_t> workspace(workspace_size);
  CUTLASS_CHECK(gemm.can_implement(arguments));
  CUTLASS_CHECK(gemm.initialize(arguments, workspace.get()));
  CUTLASS_CHECK(gemm.run(nullptr, nullptr, options.use_pdl));
  CUDA_CHECK(cudaDeviceSynchronize());

  std::vector<std::vector<uint8_t>> native_d(options.groups);
  std::vector<std::vector<uint8_t>> native_sfd(options.groups);
  for (int group = 0; group < options.groups; ++group) {
    size_t d_bytes = tensor_bytes(block_D.at(group));
    size_t sfd_bytes = tensor_bytes(block_SFD.at(group));
    native_d[group].resize(d_bytes);
    native_sfd[group].resize(sfd_bytes);
    CUDA_CHECK(cudaMemcpy(native_d[group].data(), block_D.at(group).device_data(),
                          d_bytes, cudaMemcpyDeviceToHost));
    CUDA_CHECK(cudaMemcpy(native_sfd[group].data(), block_SFD.at(group).device_data(),
                          sfd_bytes, cudaMemcpyDeviceToHost));
  }

  CUTLASS_CHECK(gemm.initialize(arguments, workspace.get()));
  auto params = gemm.params();
  for (int group = 0; group < options.groups; ++group) {
    CUDA_CHECK(cudaMemset(block_D.at(group).device_data(), 0xff,
                          tensor_bytes(block_D.at(group))));
    CUDA_CHECK(cudaMemset(block_SFD.at(group).device_data(), 0xff,
                          tensor_bytes(block_SFD.at(group))));
  }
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
  config.attrs = &attribute;
  config.numAttrs = 1;

  void* kernel_params[] = {&params};
  CHECK_CU(cuLaunchKernelEx(&config, function, kernel_params, nullptr));
  std::fprintf(stderr, "%s replacement submitted\n", label);
  CUDA_CHECK(cudaDeviceSynchronize());
  std::fprintf(stderr, "%s replacement synchronized\n", label);

  for (int group = 0; group < options.groups; ++group) {
    std::vector<uint8_t> got_d(native_d[group].size());
    std::vector<uint8_t> got_sfd(native_sfd[group].size());
    CUDA_CHECK(cudaMemcpy(got_d.data(), block_D.at(group).device_data(),
                          got_d.size(), cudaMemcpyDeviceToHost));
    CUDA_CHECK(cudaMemcpy(got_sfd.data(), block_SFD.at(group).device_data(),
                          got_sfd.size(), cudaMemcpyDeviceToHost));
    if (std::memcmp(got_d.data(), native_d[group].data(), got_d.size()) != 0) {
      std::fprintf(stderr, "%s group %d D mismatch\n", label, group);
      return false;
    }
    if (std::memcmp(got_sfd.data(), native_sfd[group].data(), got_sfd.size()) != 0) {
      std::fprintf(stderr, "%s group %d SFD mismatch\n", label, group);
      return false;
    }
  }

  bool reference_ok = verify(options);
  std::printf("%s native=replacement (%d groups), reference=%s\n",
              label, options.groups, reference_ok ? "Passed" : "Failed");
  return reference_ok;
}

int main(int argc, char const** argv) {
  if (argc < 2) {
    std::fprintf(stderr, "usage: %s CUBIN [--m=N --n=N --k=N --groups=N]\n",
                 argv[0]);
    return 2;
  }
  std::vector<char const*> option_argv = {argv[0]};
  for (int i = 2; i < argc; ++i) {
    option_argv.push_back(argv[i]);
  }
  Options options;
  options.parse(int(option_argv.size()), option_argv.data());
  allocate(options);
  initialize(options);

  auto image = read_file(argv[1]);
  CUmodule module = nullptr;
  CHECK_CU(cuModuleLoadData(&module, image.data()));
  bool ok = run_replacement<Gemm>(options, module, "cooperative");
  ok &= run_replacement<GemmPingpong>(options, module, "pingpong");
  CHECK_CU(cuModuleUnload(module));
  return ok ? 0 : 1;
}
