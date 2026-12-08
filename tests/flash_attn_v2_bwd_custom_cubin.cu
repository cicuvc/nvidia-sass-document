// Runtime equivalence harness for a FlashAttention v2 backward specialization.

#include "flash.h"

#include <cuda.h>
#include <cuda_fp16.h>
#include <cuda_runtime.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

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
constexpr int kHeads = 1;
constexpr int kSeq = 128;
constexpr int kHeadDim = 64;
constexpr int kThreads = 256;
constexpr int kBlockM = 64;
constexpr int kBlockN = 128;
constexpr int kMainSmem = 73728;
constexpr int kConvertSmem = 8192;
constexpr int kRepeats = 4;
constexpr size_t kAbiParamSize = 0x288;

constexpr char const* kMainSymbol =
    "Flash_bwd_kernel_traitsILi64ELi64ELi128ELi8ELi2ELi4ELi4ELb1ELb0"
    "EN7cutlass6half_tE19Flash_kernel_traitsILi64ELi64ELi128ELi8ES3_E"
    "ELb0ELb0ELb0ELb0ELb1ELb1ELb0EEE";
constexpr char const* kConvertSymbol =
    "flash_bwd_convert_dq_kernelI23Flash_bwd_kernel_traits"
    "ILi64ELi64ELi128ELi8ELi2ELi4ELi4ELb1ELb0EN7cutlass6half_tE"
    "19Flash_kernel_traitsILi64ELi64ELi128ELi8ES3_EEEE";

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
  CUdeviceptr q;
  CUdeviceptr k;
  CUdeviceptr v;
  CUdeviceptr o;
  CUdeviceptr dO;
  CUdeviceptr lse;
  CUdeviceptr dsum;
  CUdeviceptr dQ;
  CUdeviceptr dK;
  CUdeviceptr dV;
  CUdeviceptr dQaccum;
};

struct HostFixture {
  std::vector<__half> q;
  std::vector<__half> k;
  std::vector<__half> v;
  std::vector<__half> o;
  std::vector<__half> dO;
  std::vector<float> lse;
  std::vector<float> dsum;
  std::vector<__half> ref_dQ;
  std::vector<__half> ref_dK;
  std::vector<__half> ref_dV;
};

void make_fixture(HostFixture& host) {
  size_t const elements = size_t(kSeq) * kHeadDim;
  host.q.resize(elements);
  host.k.resize(elements);
  host.v.resize(elements);
  host.o.resize(elements);
  host.dO.resize(elements);
  host.lse.resize(kSeq);
  host.dsum.resize(kSeq);
  host.ref_dQ.resize(elements);
  host.ref_dK.resize(elements);
  host.ref_dV.resize(elements);

  std::mt19937 rng(0xBAC2);
  std::uniform_real_distribution<float> dist(-1.0f, 1.0f);
  for (size_t i = 0; i < elements; ++i) {
    host.q[i] = __float2half_rn(dist(rng));
    host.k[i] = __float2half_rn(dist(rng));
    host.v[i] = __float2half_rn(dist(rng));
    host.dO[i] = __float2half_rn(dist(rng));
  }

  float const scale = 1.0f / std::sqrt(float(kHeadDim));
  std::vector<float> scores(size_t(kSeq) * kSeq);
  std::vector<float> probs(size_t(kSeq) * kSeq);
  for (int row = 0; row < kSeq; ++row) {
    float max_score = -INFINITY;
    for (int col = 0; col < kSeq; ++col) {
      float dot = 0.0f;
      for (int d = 0; d < kHeadDim; ++d) {
        dot += __half2float(host.q[size_t(row) * kHeadDim + d]) *
               __half2float(host.k[size_t(col) * kHeadDim + d]);
      }
      scores[size_t(row) * kSeq + col] = dot * scale;
      max_score = std::max(max_score, scores[size_t(row) * kSeq + col]);
    }
    float denom = 0.0f;
    for (int col = 0; col < kSeq; ++col) {
      float p = std::exp(scores[size_t(row) * kSeq + col] - max_score);
      probs[size_t(row) * kSeq + col] = p;
      denom += p;
    }
    host.lse[row] = max_score + std::log(denom);
    for (int col = 0; col < kSeq; ++col) {
      probs[size_t(row) * kSeq + col] /= denom;
    }
  }

  for (int row = 0; row < kSeq; ++row) {
    float dsum = 0.0f;
    for (int d = 0; d < kHeadDim; ++d) {
      float o = 0.0f;
      for (int col = 0; col < kSeq; ++col) {
        o += probs[size_t(row) * kSeq + col] *
             __half2float(host.v[size_t(col) * kHeadDim + d]);
      }
      host.o[size_t(row) * kHeadDim + d] = __float2half_rn(o);
      dsum += __half2float(host.o[size_t(row) * kHeadDim + d]) *
              __half2float(host.dO[size_t(row) * kHeadDim + d]);
    }
    host.dsum[row] = dsum;
  }

  for (int col = 0; col < kSeq; ++col) {
    for (int d = 0; d < kHeadDim; ++d) {
      float dv = 0.0f;
      for (int row = 0; row < kSeq; ++row) {
        dv += probs[size_t(row) * kSeq + col] *
              __half2float(host.dO[size_t(row) * kHeadDim + d]);
      }
      host.ref_dV[size_t(col) * kHeadDim + d] = __float2half_rn(dv);
    }
  }

  for (int row = 0; row < kSeq; ++row) {
    for (int d = 0; d < kHeadDim; ++d) {
      float dq = 0.0f;
      for (int col = 0; col < kSeq; ++col) {
        float dp = 0.0f;
        for (int kd = 0; kd < kHeadDim; ++kd) {
          dp += __half2float(host.dO[size_t(row) * kHeadDim + kd]) *
                __half2float(host.v[size_t(col) * kHeadDim + kd]);
        }
        float ds = probs[size_t(row) * kSeq + col] * (dp - host.dsum[row]);
        dq += ds * __half2float(host.k[size_t(col) * kHeadDim + d]);
      }
      host.ref_dQ[size_t(row) * kHeadDim + d] =
          __float2half_rn(dq * scale);
    }
  }

  for (int col = 0; col < kSeq; ++col) {
    for (int d = 0; d < kHeadDim; ++d) {
      float dk = 0.0f;
      for (int row = 0; row < kSeq; ++row) {
        float dp = 0.0f;
        for (int kd = 0; kd < kHeadDim; ++kd) {
          dp += __half2float(host.dO[size_t(row) * kHeadDim + kd]) *
                __half2float(host.v[size_t(col) * kHeadDim + kd]);
        }
        float ds = probs[size_t(row) * kSeq + col] * (dp - host.dsum[row]);
        dk += ds * __half2float(host.q[size_t(row) * kHeadDim + d]);
      }
      host.ref_dK[size_t(col) * kHeadDim + d] =
          __float2half_rn(dk * scale);
    }
  }
}

void allocate_buffers(DeviceBuffers& dev) {
  size_t const half_bytes = size_t(kSeq) * kHeadDim * sizeof(__half);
  size_t const float_bytes = size_t(kSeq) * sizeof(float);
  size_t const accum_bytes = size_t(kSeq) * kHeadDim * sizeof(float);
  CHECK_CU(cuMemAlloc(&dev.q, half_bytes));
  CHECK_CU(cuMemAlloc(&dev.k, half_bytes));
  CHECK_CU(cuMemAlloc(&dev.v, half_bytes));
  CHECK_CU(cuMemAlloc(&dev.o, half_bytes));
  CHECK_CU(cuMemAlloc(&dev.dO, half_bytes));
  CHECK_CU(cuMemAlloc(&dev.lse, float_bytes));
  CHECK_CU(cuMemAlloc(&dev.dsum, float_bytes));
  CHECK_CU(cuMemAlloc(&dev.dQ, half_bytes));
  CHECK_CU(cuMemAlloc(&dev.dK, half_bytes));
  CHECK_CU(cuMemAlloc(&dev.dV, half_bytes));
  CHECK_CU(cuMemAlloc(&dev.dQaccum, accum_bytes));
}

void free_buffers(DeviceBuffers& dev) {
  for (CUdeviceptr* ptr : {&dev.q, &dev.k, &dev.v, &dev.o, &dev.dO,
                           &dev.lse, &dev.dsum, &dev.dQ, &dev.dK, &dev.dV,
                           &dev.dQaccum}) {
    cuMemFree(*ptr);
  }
}

void fill_params(flash::Flash_bwd_params& params, DeviceBuffers const& dev) {
  params.q_ptr = reinterpret_cast<void*>(dev.q);
  params.k_ptr = reinterpret_cast<void*>(dev.k);
  params.v_ptr = reinterpret_cast<void*>(dev.v);
  params.o_ptr = reinterpret_cast<void*>(dev.o);
  params.do_ptr = reinterpret_cast<void*>(dev.dO);
  params.dq_ptr = reinterpret_cast<void*>(dev.dQ);
  params.dk_ptr = reinterpret_cast<void*>(dev.dK);
  params.dv_ptr = reinterpret_cast<void*>(dev.dV);
  params.dq_accum_ptr = reinterpret_cast<void*>(dev.dQaccum);
  params.softmax_lse_ptr = reinterpret_cast<void*>(dev.lse);
  params.dsoftmax_sum = reinterpret_cast<void*>(dev.dsum);

  params.q_batch_stride = int64_t(kSeq) * kHeads * kHeadDim;
  params.k_batch_stride = int64_t(kSeq) * kHeads * kHeadDim;
  params.v_batch_stride = int64_t(kSeq) * kHeads * kHeadDim;
  params.o_batch_stride = int64_t(kSeq) * kHeads * kHeadDim;
  params.do_batch_stride = int64_t(kSeq) * kHeads * kHeadDim;
  params.dq_batch_stride = int64_t(kSeq) * kHeads * kHeadDim;
  params.dk_batch_stride = int64_t(kSeq) * kHeads * kHeadDim;
  params.dv_batch_stride = int64_t(kSeq) * kHeads * kHeadDim;
  params.q_row_stride = kHeads * kHeadDim;
  params.k_row_stride = kHeads * kHeadDim;
  params.v_row_stride = kHeads * kHeadDim;
  params.o_row_stride = kHeads * kHeadDim;
  params.do_row_stride = kHeads * kHeadDim;
  params.dq_row_stride = kHeads * kHeadDim;
  params.dk_row_stride = kHeads * kHeadDim;
  params.dv_row_stride = kHeads * kHeadDim;
  params.q_head_stride = kHeadDim;
  params.k_head_stride = kHeadDim;
  params.v_head_stride = kHeadDim;
  params.o_head_stride = kHeadDim;
  params.do_head_stride = kHeadDim;
  params.dq_head_stride = kHeadDim;
  params.dk_head_stride = kHeadDim;
  params.dv_head_stride = kHeadDim;

  params.b = kBatch;
  params.h = kHeads;
  params.h_k = kHeads;
  params.h_h_k_ratio = 1;
  params.seqlen_q = kSeq;
  params.seqlen_k = kSeq;
  params.seqlen_q_rounded = kSeq;
  params.seqlen_k_rounded = kSeq;
  params.d = kHeadDim;
  params.d_rounded = kHeadDim;
  params.total_q = kBatch * kSeq;

  float const scale = 1.0f / std::sqrt(float(kHeadDim));
  params.scale_softmax = scale;
  params.scale_softmax_log2 = scale * 1.4426950408889634f;
  params.p_dropout = 1.0f;
  params.p_dropout_in_uint8_t = 255;
  params.rp_dropout = 1.0f;
  params.scale_softmax_rp_dropout = scale;
  params.window_size_left = -1;
  params.window_size_right = -1;
  params.softcap = 0.0f;
  params.philox_args = at::PhiloxCudaState(2024, 0);
  params.is_bf16 = false;
  params.is_causal = false;
  params.is_seqlens_k_cumulative = true;
  params.is_rotary_interleaved = false;
  params.num_splits = 1;
  params.unpadded_lse = false;
  params.seqlenq_ngroups_swapped = false;
  params.deterministic = false;
  params.dq_accum_split_stride = int64_t(kSeq) * kHeads * kHeadDim;
}

std::array<unsigned char, kAbiParamSize>
abi_params(flash::Flash_bwd_params const& params) {
  // The wheel was built against a torch PhiloxCudaState eight bytes larger
  // than the local torch headers. Preserve the compiled KPARAM layout.
  static_assert(sizeof(flash::Flash_bwd_params) == kAbiParamSize - 8);
  size_t const philox =
      reinterpret_cast<unsigned char const*>(&params.philox_args) -
      reinterpret_cast<unsigned char const*>(&params);
  size_t const philox_size = sizeof(params.philox_args);
  size_t const tail = philox + philox_size;
  std::array<unsigned char, kAbiParamSize> result{};
  std::memcpy(result.data(), &params, philox);
  std::memcpy(result.data() + philox, reinterpret_cast<unsigned char const*>(&params) + philox,
              philox_size);
  std::memcpy(result.data() + tail + 8,
              reinterpret_cast<unsigned char const*>(&params) + tail,
              sizeof(params) - tail);
  return result;
}

void upload_inputs(HostFixture const& host, DeviceBuffers const& dev) {
  size_t const half_bytes = host.q.size() * sizeof(__half);
  CHECK_CU(cuMemcpyHtoD(dev.q, host.q.data(), half_bytes));
  CHECK_CU(cuMemcpyHtoD(dev.k, host.k.data(), half_bytes));
  CHECK_CU(cuMemcpyHtoD(dev.v, host.v.data(), half_bytes));
  CHECK_CU(cuMemcpyHtoD(dev.o, host.o.data(), half_bytes));
  CHECK_CU(cuMemcpyHtoD(dev.dO, host.dO.data(), half_bytes));
  CHECK_CU(cuMemcpyHtoD(dev.lse, host.lse.data(), host.lse.size() * sizeof(float)));
  CHECK_CU(cuMemcpyHtoD(dev.dsum, host.dsum.data(), host.dsum.size() * sizeof(float)));
  CHECK_CU(cuMemsetD8(dev.dQ, 0, half_bytes));
  CHECK_CU(cuMemsetD8(dev.dK, 0, half_bytes));
  CHECK_CU(cuMemsetD8(dev.dV, 0, half_bytes));
  CHECK_CU(cuMemsetD8(dev.dQaccum, 0, host.q.size() * sizeof(float)));
}

void run_backward(CUfunction main_function, CUfunction convert_function,
                  flash::Flash_bwd_params& params,
                  HostFixture const& host, DeviceBuffers const& dev,
                  std::vector<__half>& dQ, std::vector<__half>& dK,
                  std::vector<__half>& dV) {
  upload_inputs(host, dev);
  CHECK_CU(cuFuncSetAttribute(
      main_function, CU_FUNC_ATTRIBUTE_MAX_DYNAMIC_SHARED_SIZE_BYTES, kMainSmem));
  auto abi = abi_params(params);
  void* main_args[] = {abi.data()};
  int const n_blocks = (kSeq + kBlockN - 1) / kBlockN;
  CHECK_CU(cuLaunchKernel(main_function, n_blocks, kBatch, kHeads,
                          kThreads, 1, 1, kMainSmem, nullptr, main_args, nullptr));
  int const split_count = 1;
  void* convert_args[] = {abi.data(), const_cast<int*>(&split_count)};
  int const m_blocks = (kSeq + kBlockM - 1) / kBlockM;
  CHECK_CU(cuFuncSetAttribute(
      convert_function, CU_FUNC_ATTRIBUTE_MAX_DYNAMIC_SHARED_SIZE_BYTES,
      kConvertSmem));
  CHECK_CU(cuLaunchKernel(convert_function, m_blocks, kBatch, kHeads,
                          kThreads, 1, 1, kConvertSmem, nullptr, convert_args, nullptr));
  CHECK_CU(cuCtxSynchronize());

  size_t const half_bytes = dQ.size() * sizeof(__half);
  CHECK_CU(cuMemcpyDtoH(dQ.data(), dev.dQ, half_bytes));
  CHECK_CU(cuMemcpyDtoH(dK.data(), dev.dK, half_bytes));
  CHECK_CU(cuMemcpyDtoH(dV.data(), dev.dV, half_bytes));
}

float max_error(std::vector<__half> const& got,
                std::vector<__half> const& want) {
  float result = 0.0f;
  for (size_t i = 0; i < got.size(); ++i) {
    result = std::max(result, std::fabs(__half2float(got[i]) -
                                        __half2float(want[i])));
  }
  return result;
}

}  // namespace

int main(int argc, char const** argv) {
  if (argc != 3) {
    std::fprintf(stderr, "usage: %s NATIVE_CUBIN RESCHEDULED_CUBIN\n", argv[0]);
    return 2;
  }

  CHECK_CU(cuInit(0));
  CUdevice device;
  CUcontext context;
  CUctxCreateParams context_params{};
  CHECK_CU(cuDeviceGet(&device, 0));
  CHECK_CU(cuCtxCreate(&context, &context_params, 0, device));

  auto native_image = read_file(argv[1]);
  auto replacement_image = read_file(argv[2]);
  CUmodule native_module = nullptr;
  CUmodule replacement_module = nullptr;
  CHECK_CU(cuModuleLoadData(&native_module, native_image.data()));
  CHECK_CU(cuModuleLoadData(&replacement_module, replacement_image.data()));
  CUfunction native_main = find_function(native_module, kMainSymbol);
  CUfunction native_convert = find_function(native_module, kConvertSymbol);
  CUfunction replacement_main = find_function(replacement_module, kMainSymbol);
  CUfunction replacement_convert = find_function(replacement_module, kConvertSymbol);

  HostFixture host;
  make_fixture(host);
  DeviceBuffers dev{};
  allocate_buffers(dev);
  flash::Flash_bwd_params params{};
  fill_params(params, dev);

  size_t const elements = host.q.size();
  std::vector<__half> native_dQ(elements), native_dK(elements), native_dV(elements);
  std::vector<__half> replacement_dQ(elements), replacement_dK(elements), replacement_dV(elements);
  float max_runtime_dQ = 0.0f;
  float max_runtime_dK = 0.0f;
  float max_runtime_dV = 0.0f;

  for (int repeat = 0; repeat < kRepeats; ++repeat) {
    run_backward(native_main, native_convert, params, host, dev,
                 native_dQ, native_dK, native_dV);
    run_backward(replacement_main, replacement_convert, params, host, dev,
                 replacement_dQ, replacement_dK, replacement_dV);
    max_runtime_dQ = std::max(max_runtime_dQ,
                              max_error(replacement_dQ, native_dQ));
    max_runtime_dK = std::max(max_runtime_dK,
                              max_error(replacement_dK, native_dK));
    max_runtime_dV = std::max(max_runtime_dV,
                              max_error(replacement_dV, native_dV));
  }

  float const ref_dQ = max_error(native_dQ, host.ref_dQ);
  float const ref_dK = max_error(native_dK, host.ref_dK);
  float const ref_dV = max_error(native_dV, host.ref_dV);
  std::printf("native-vs-replacement dQ=%.6g dK=%.6g dV=%.6g\n",
              max_runtime_dQ, max_runtime_dK, max_runtime_dV);
  std::printf("native-vs-ref dQ=%.6g dK=%.6g dV=%.6g\n",
              ref_dQ, ref_dK, ref_dV);

  free_buffers(dev);
  CHECK_CU(cuModuleUnload(native_module));
  CHECK_CU(cuModuleUnload(replacement_module));
  CHECK_CU(cuCtxDestroy(context));

  return max_runtime_dQ <= 0.02f && max_runtime_dK <= 0.02f &&
                 max_runtime_dV <= 0.02f && ref_dQ <= 0.08f &&
                 ref_dK <= 0.08f && ref_dV <= 0.08f
             ? 0
             : 1;
}
