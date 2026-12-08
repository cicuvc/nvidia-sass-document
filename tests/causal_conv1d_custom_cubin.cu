// Runtime equivalence harness for causal-conv1d forward/backward cubins.

#include <cuda.h>
#include <cuda_fp16.h>
#include <cuda_runtime.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

#include "causal_conv1d.h"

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

namespace {

constexpr int kBatch = 1;
constexpr int kDim = 64;
constexpr int kSeq = 128;
constexpr int kWidth = 4;
constexpr int kThreads = 128;
constexpr int kSmem = 8192;
constexpr int kRepeats = 4;

constexpr char const* kFwdSymbol =
    "causal_conv1d_fwd_kernelI31Causal_conv1d_fwd_kernel_traits"
    "ILi128ELi4ELb1EN3c104HalfEfEE";
constexpr char const* kBwdSymbol =
    "causal_conv1d_bwd_kernelI31Causal_conv1d_bwd_kernel_traits"
    "ILi128ELi4ELb0ELb1EN3c104HalfEfELb0EE";

std::vector<char> read_file(char const* path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) {
    throw std::runtime_error(std::string("cannot open ") + path);
  }
  return std::vector<char>(std::istreambuf_iterator<char>(in), {});
}

CUfunction find_function(CUmodule module, char const* symbol) {
  unsigned int count = 0;
  CHECK_CU(cuModuleGetFunctionCount(&count, module));
  std::vector<CUfunction> functions(count);
  CHECK_CU(cuModuleEnumerateFunctions(functions.data(), count, module));
  for (CUfunction function : functions) {
    char const* name = nullptr;
    CHECK_CU(cuFuncGetName(&name, function));
    if (std::string(name).find(symbol) != std::string::npos) {
      return function;
    }
  }
  throw std::runtime_error(std::string("selected function not found: ") + symbol);
}

struct DeviceBuffers {
  CUdeviceptr x;
  CUdeviceptr weight;
  CUdeviceptr bias;
  CUdeviceptr out;
  CUdeviceptr dout;
  CUdeviceptr dx;
  CUdeviceptr dweight;
  CUdeviceptr dbias;
};

struct HostFixture {
  std::vector<__half> x;
  std::vector<float> weight;
  std::vector<float> bias;
  std::vector<__half> dout;
  std::vector<__half> ref_out;
  std::vector<__half> ref_dx;
  std::vector<float> ref_dweight;
  std::vector<float> ref_dbias;
};

void make_fixture(HostFixture& host) {
  size_t const elements = size_t(kBatch) * kDim * kSeq;
  host.x.resize(elements);
  host.dout.resize(elements);
  host.weight.resize(size_t(kDim) * kWidth);
  host.bias.resize(kDim);
  host.ref_out.resize(elements);
  host.ref_dx.resize(elements);
  host.ref_dweight.assign(size_t(kDim) * kWidth, 0.0f);
  host.ref_dbias.assign(kDim, 0.0f);

  std::mt19937 rng(0xC0DE);
  std::uniform_real_distribution<float> dist(-1.0f, 1.0f);
  for (size_t i = 0; i < elements; ++i) {
    host.x[i] = __float2half_rn(dist(rng));
    host.dout[i] = __float2half_rn(dist(rng));
  }
  for (float& value : host.weight) {
    value = dist(rng);
  }
  for (float& value : host.bias) {
    value = dist(rng);
  }

  for (int c = 0; c < kDim; ++c) {
    for (int l = 0; l < kSeq; ++l) {
      float value = host.bias[c];
      for (int w = 0; w < kWidth; ++w) {
        int const source_l = l - (kWidth - 1 - w);
        if (source_l >= 0) {
          value += host.weight[c * kWidth + w] *
                   __half2float(host.x[(c * kSeq) + source_l]);
        }
      }
      host.ref_out[c * kSeq + l] = __float2half_rn(value);

      host.ref_dbias[c] += __half2float(host.dout[c * kSeq + l]);
      for (int w = 0; w < kWidth; ++w) {
        int const source_l = l - (kWidth - 1 - w);
        if (source_l >= 0) {
          host.ref_dweight[c * kWidth + w] +=
              __half2float(host.dout[c * kSeq + l]) *
              __half2float(host.x[c * kSeq + source_l]);
        }
      }
    }
  }

  for (int c = 0; c < kDim; ++c) {
    for (int l = 0; l < kSeq; ++l) {
      float value = 0.0f;
      for (int w = 0; w < kWidth; ++w) {
        int const dest_l = l + (kWidth - 1 - w);
        if (dest_l < kSeq) {
          value += host.weight[c * kWidth + w] *
                   __half2float(host.dout[c * kSeq + dest_l]);
        }
      }
      host.ref_dx[c * kSeq + l] = __float2half_rn(value);
    }
  }
}

void allocate_buffers(DeviceBuffers& dev) {
  size_t const elements = size_t(kBatch) * kDim * kSeq;
  CHECK_CU(cuMemAlloc(&dev.x, elements * sizeof(__half)));
  CHECK_CU(cuMemAlloc(&dev.weight, size_t(kDim) * kWidth * sizeof(float)));
  CHECK_CU(cuMemAlloc(&dev.bias, size_t(kDim) * sizeof(float)));
  CHECK_CU(cuMemAlloc(&dev.out, elements * sizeof(__half)));
  CHECK_CU(cuMemAlloc(&dev.dout, elements * sizeof(__half)));
  CHECK_CU(cuMemAlloc(&dev.dx, elements * sizeof(__half)));
  CHECK_CU(cuMemAlloc(&dev.dweight, size_t(kDim) * kWidth * sizeof(float)));
  CHECK_CU(cuMemAlloc(&dev.dbias, size_t(kDim) * sizeof(float)));
}

void free_buffers(DeviceBuffers& dev) {
  for (CUdeviceptr* ptr : {&dev.x, &dev.weight, &dev.bias, &dev.out,
                           &dev.dout, &dev.dx, &dev.dweight, &dev.dbias}) {
    cuMemFree(*ptr);
  }
}

void upload_inputs(HostFixture const& host, DeviceBuffers const& dev) {
  size_t const elements = host.x.size();
  CHECK_CU(cuMemcpyHtoD(dev.x, host.x.data(), elements * sizeof(__half)));
  CHECK_CU(cuMemcpyHtoD(dev.weight, host.weight.data(),
                        host.weight.size() * sizeof(float)));
  CHECK_CU(cuMemcpyHtoD(dev.bias, host.bias.data(),
                        host.bias.size() * sizeof(float)));
  CHECK_CU(cuMemcpyHtoD(dev.dout, host.dout.data(), elements * sizeof(__half)));
}

void fill_fwd_params(ConvParamsBase& params, DeviceBuffers const& dev) {
  params.batch = kBatch;
  params.dim = kDim;
  params.seqlen = kSeq;
  params.width = kWidth;
  params.silu_activation = false;
  params.x_batch_stride = kDim * kSeq;
  params.x_c_stride = kSeq;
  params.x_l_stride = 1;
  params.weight_c_stride = kWidth;
  params.weight_width_stride = 1;
  params.out_batch_stride = kDim * kSeq;
  params.out_c_stride = kSeq;
  params.out_l_stride = 1;
  params.x_ptr = reinterpret_cast<void*>(dev.x);
  params.weight_ptr = reinterpret_cast<void*>(dev.weight);
  params.bias_ptr = reinterpret_cast<void*>(dev.bias);
  params.out_ptr = reinterpret_cast<void*>(dev.out);
}

void fill_bwd_params(ConvParamsBwd& params, DeviceBuffers const& dev) {
  fill_fwd_params(params, dev);
  params.out_ptr = nullptr;
  params.dx_batch_stride = kDim * kSeq;
  params.dx_c_stride = kSeq;
  params.dx_l_stride = 1;
  params.dweight_c_stride = kWidth;
  params.dweight_width_stride = 1;
  params.dout_batch_stride = kDim * kSeq;
  params.dout_c_stride = kSeq;
  params.dout_l_stride = 1;
  params.dx_ptr = reinterpret_cast<void*>(dev.dx);
  params.dweight_ptr = reinterpret_cast<void*>(dev.dweight);
  params.dbias_ptr = reinterpret_cast<void*>(dev.dbias);
  params.dout_ptr = reinterpret_cast<void*>(dev.dout);
  params.deterministic = false;
}

void run_forward(CUfunction function, ConvParamsBase& params,
                 HostFixture const& host, DeviceBuffers const& dev,
                 std::vector<__half>& out) {
  upload_inputs(host, dev);
  CHECK_CU(cuMemsetD8(dev.out, 0, out.size() * sizeof(__half)));
  CHECK_CU(cuFuncSetAttribute(
      function, CU_FUNC_ATTRIBUTE_MAX_DYNAMIC_SHARED_SIZE_BYTES, kSmem));
  void* args[] = {&params};
  CHECK_CU(cuLaunchKernel(function, kBatch, kDim, 1, kThreads, 1, 1,
                          kSmem, nullptr, args, nullptr));
  CHECK_CU(cuCtxSynchronize());
  CHECK_CU(cuMemcpyDtoH(out.data(), dev.out, out.size() * sizeof(__half)));
}

void run_backward(CUfunction function, ConvParamsBwd& params,
                  HostFixture const& host, DeviceBuffers const& dev,
                  std::vector<__half>& dx, std::vector<float>& dweight,
                  std::vector<float>& dbias) {
  upload_inputs(host, dev);
  size_t const elements = dx.size();
  CHECK_CU(cuMemsetD8(dev.dx, 0, elements * sizeof(__half)));
  CHECK_CU(cuMemsetD8(dev.dweight, 0, dweight.size() * sizeof(float)));
  CHECK_CU(cuMemsetD8(dev.dbias, 0, dbias.size() * sizeof(float)));
  CHECK_CU(cuFuncSetAttribute(
      function, CU_FUNC_ATTRIBUTE_MAX_DYNAMIC_SHARED_SIZE_BYTES, kSmem));
  void* args[] = {&params};
  CHECK_CU(cuLaunchKernel(function, kBatch, kDim, 1, kThreads, 1, 1,
                          kSmem, nullptr, args, nullptr));
  CHECK_CU(cuCtxSynchronize());
  CHECK_CU(cuMemcpyDtoH(dx.data(), dev.dx, elements * sizeof(__half)));
  CHECK_CU(cuMemcpyDtoH(dweight.data(), dev.dweight,
                        dweight.size() * sizeof(float)));
  CHECK_CU(cuMemcpyDtoH(dbias.data(), dev.dbias, dbias.size() * sizeof(float)));
}

float max_half_error(std::vector<__half> const& got,
                     std::vector<__half> const& want) {
  float result = 0.0f;
  for (size_t i = 0; i < got.size(); ++i) {
    result = std::max(result, std::fabs(__half2float(got[i]) -
                                        __half2float(want[i])));
  }
  return result;
}

float max_float_error(std::vector<float> const& got,
                      std::vector<float> const& want) {
  float result = 0.0f;
  for (size_t i = 0; i < got.size(); ++i) {
    result = std::max(result, std::fabs(got[i] - want[i]));
  }
  return result;
}

}  // namespace

int main(int argc, char const** argv) {
  if (argc != 5) {
    std::fprintf(stderr,
                 "usage: %s NATIVE_FWD RESCHEDULED_FWD "
                 "NATIVE_BWD RESCHEDULED_BWD\n",
                 argv[0]);
    return 2;
  }

  CHECK_CU(cuInit(0));
  CUdevice device;
  CUcontext context;
  CUctxCreateParams context_params{};
  CHECK_CU(cuDeviceGet(&device, 0));
  CHECK_CU(cuCtxCreate(&context, &context_params, 0, device));

  auto native_fwd_image = read_file(argv[1]);
  auto replacement_fwd_image = read_file(argv[2]);
  auto native_bwd_image = read_file(argv[3]);
  auto replacement_bwd_image = read_file(argv[4]);
  CUmodule native_fwd_module = nullptr;
  CUmodule replacement_fwd_module = nullptr;
  CUmodule native_bwd_module = nullptr;
  CUmodule replacement_bwd_module = nullptr;
  CHECK_CU(cuModuleLoadData(&native_fwd_module, native_fwd_image.data()));
  CHECK_CU(cuModuleLoadData(&replacement_fwd_module, replacement_fwd_image.data()));
  CHECK_CU(cuModuleLoadData(&native_bwd_module, native_bwd_image.data()));
  CHECK_CU(cuModuleLoadData(&replacement_bwd_module, replacement_bwd_image.data()));
  CUfunction native_fwd = find_function(native_fwd_module, kFwdSymbol);
  CUfunction replacement_fwd = find_function(replacement_fwd_module, kFwdSymbol);
  CUfunction native_bwd = find_function(native_bwd_module, kBwdSymbol);
  CUfunction replacement_bwd = find_function(replacement_bwd_module, kBwdSymbol);

  HostFixture host;
  make_fixture(host);
  DeviceBuffers dev{};
  allocate_buffers(dev);
  ConvParamsBase fwd_params{};
  ConvParamsBwd bwd_params{};
  fill_fwd_params(fwd_params, dev);
  fill_bwd_params(bwd_params, dev);

  size_t const elements = host.x.size();
  std::vector<__half> native_out(elements), replacement_out(elements);
  std::vector<__half> native_dx(elements), replacement_dx(elements);
  std::vector<float> native_dweight(kDim * kWidth), replacement_dweight(kDim * kWidth);
  std::vector<float> native_dbias(kDim), replacement_dbias(kDim);
  float fwd_runtime = 0.0f;
  float dx_runtime = 0.0f;
  float dweight_runtime = 0.0f;
  float dbias_runtime = 0.0f;

  for (int repeat = 0; repeat < kRepeats; ++repeat) {
    run_forward(native_fwd, fwd_params, host, dev, native_out);
    run_forward(replacement_fwd, fwd_params, host, dev, replacement_out);
    run_backward(native_bwd, bwd_params, host, dev,
                 native_dx, native_dweight, native_dbias);
    run_backward(replacement_bwd, bwd_params, host, dev,
                 replacement_dx, replacement_dweight, replacement_dbias);
    fwd_runtime = std::max(fwd_runtime,
                           max_half_error(replacement_out, native_out));
    dx_runtime = std::max(dx_runtime,
                          max_half_error(replacement_dx, native_dx));
    dweight_runtime = std::max(
        dweight_runtime, max_float_error(replacement_dweight, native_dweight));
    dbias_runtime = std::max(
        dbias_runtime, max_float_error(replacement_dbias, native_dbias));
  }

  float const fwd_ref = max_half_error(native_out, host.ref_out);
  float const dx_ref = max_half_error(native_dx, host.ref_dx);
  float const dweight_ref = max_float_error(native_dweight, host.ref_dweight);
  float const dbias_ref = max_float_error(native_dbias, host.ref_dbias);
  std::printf("native-vs-replacement y=%.6g dx=%.6g dweight=%.6g dbias=%.6g\n",
              fwd_runtime, dx_runtime, dweight_runtime, dbias_runtime);
  std::printf("native-vs-ref y=%.6g dx=%.6g dweight=%.6g dbias=%.6g\n",
              fwd_ref, dx_ref, dweight_ref, dbias_ref);

  free_buffers(dev);
  CHECK_CU(cuModuleUnload(native_fwd_module));
  CHECK_CU(cuModuleUnload(replacement_fwd_module));
  CHECK_CU(cuModuleUnload(native_bwd_module));
  CHECK_CU(cuModuleUnload(replacement_bwd_module));
  CHECK_CU(cuCtxDestroy(context));

  return fwd_runtime <= 0.001f && dx_runtime <= 0.001f &&
                 dweight_runtime <= 0.001f && dbias_runtime <= 0.001f &&
                 fwd_ref <= 0.002f && dx_ref <= 0.002f &&
                 dweight_ref <= 0.001f && dbias_ref <= 0.001f
             ? 0
             : 1;
}
