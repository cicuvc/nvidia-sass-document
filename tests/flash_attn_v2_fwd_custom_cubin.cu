// Runtime equivalence harness for two FlashAttention v2 forward specializations.

#include "flash.h"

#include <cuda.h>
#include <cuda_fp16.h>
#include <cuda_runtime.h>

#include <algorithm>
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

struct Fixture {
  int seq;
  int smem;
  bool causal;
  char const* symbol;
};
static constexpr int kHeads = 1;
static constexpr int kBatch = 1;
static constexpr int kHeadDim = 64;
static constexpr int kThreads = 128;
static constexpr Fixture causal = {128, 32768, true,
    "Flash_fwd_kernel_traitsILi64ELi128ELi64ELi4ELb0ELb0EN7cutlass6half_tE"
    "19Flash_kernel_traitsILi64ELi128ELi64ELi4ES3_E"
    "ELb1ELb1ELb0ELb0ELb1ELb1ELb0ELb0EEE"};
static constexpr Fixture noncausal = {193, 49152, false,
    "Flash_fwd_kernel_traitsILi64ELi128ELi128ELi4ELb0ELb0EN7cutlass6half_tE"
    "19Flash_kernel_traitsILi64ELi128ELi128ELi4ES3_E"
    "ELb0ELb0ELb0ELb0ELb0ELb0ELb0ELb0EEE"};

static std::vector<char> read_file(char const* path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) {
    throw std::runtime_error(std::string("cannot open ") + path);
  }
  return std::vector<char>(std::istreambuf_iterator<char>(in), {});
}

static CUfunction find_function(CUmodule module, Fixture const& test) {
  unsigned int count = 0;
  CHECK_CU(cuModuleGetFunctionCount(&count, module));
  std::vector<CUfunction> functions(count);
  CHECK_CU(cuModuleEnumerateFunctions(functions.data(), count, module));
  for (CUfunction function : functions) {
    char const* name = nullptr;
    CHECK_CU(cuFuncGetName(&name, function));
    if (std::string(name).find(test.symbol) != std::string::npos) {
      return function;
    }
  }
  throw std::runtime_error("selected FlashAttention forward kernel not found");
}

static void launch(CUfunction function, flash::Flash_fwd_params& params, Fixture const& test) {
  CHECK_CU(cuFuncSetAttribute(
      function, CU_FUNC_ATTRIBUTE_MAX_DYNAMIC_SHARED_SIZE_BYTES, test.smem));
  void* args[] = {&params};
  CHECK_CU(cuLaunchKernel(function, (test.seq + 127) / 128, kBatch, kHeads, kThreads, 1, 1,
                          test.smem, nullptr, args, nullptr));
  CHECK_CU(cuCtxSynchronize());
}

static void run_attention(std::vector<__half> const& q,
                          std::vector<__half> const& k,
                          std::vector<__half> const& v,
                          std::vector<__half>& out,
                          std::vector<float>& lse,
                          CUfunction function,
                          CUdeviceptr q_d, CUdeviceptr k_d, CUdeviceptr v_d,
                          CUdeviceptr o_d, CUdeviceptr lse_d,
                          CUdeviceptr rng_d, Fixture const& test) {
  flash::Flash_fwd_params params{};
  params.q_ptr = reinterpret_cast<void*>(q_d);
  params.k_ptr = reinterpret_cast<void*>(k_d);
  params.v_ptr = reinterpret_cast<void*>(v_d);
  params.o_ptr = reinterpret_cast<void*>(o_d);
  params.softmax_lse_ptr = reinterpret_cast<void*>(lse_d);

  params.q_batch_stride = int64_t(test.seq) * kHeads * kHeadDim;
  params.k_batch_stride = int64_t(test.seq) * kHeads * kHeadDim;
  params.v_batch_stride = int64_t(test.seq) * kHeads * kHeadDim;
  params.o_batch_stride = int64_t(test.seq) * kHeads * kHeadDim;
  params.q_row_stride = kHeads * kHeadDim;
  params.k_row_stride = kHeads * kHeadDim;
  params.v_row_stride = kHeads * kHeadDim;
  params.o_row_stride = kHeads * kHeadDim;
  params.q_head_stride = kHeadDim;
  params.k_head_stride = kHeadDim;
  params.v_head_stride = kHeadDim;
  params.o_head_stride = kHeadDim;

  params.b = kBatch;
  params.h = kHeads;
  params.h_k = kHeads;
  params.h_h_k_ratio = 1;
  params.seqlen_q = test.seq;
  params.seqlen_k = test.seq;
  params.seqlen_q_rounded = (test.seq + 127) / 128 * 128;
  params.seqlen_k_rounded = params.seqlen_q_rounded;
  params.d = kHeadDim;
  params.d_rounded = kHeadDim;
  params.total_q = kBatch * test.seq;

  float const scale = 1.0f / std::sqrt(float(kHeadDim));
  params.scale_softmax = scale;
  params.scale_softmax_log2 = scale * 1.4426950408889634f;
  params.p_dropout = 1.0f;
  params.p_dropout_in_uint8_t = 255;
  params.rp_dropout = 1.0f;
  params.scale_softmax_rp_dropout = scale;
  params.window_size_left = -1;
  params.window_size_right = test.causal ? 0 : -1;
  params.softcap = 0.0f;
  params.philox_args = at::PhiloxCudaState(2024, 0);
  params.rng_state = reinterpret_cast<uint64_t*>(rng_d);
  params.is_bf16 = false;
  params.is_causal = test.causal;
  params.is_seqlens_k_cumulative = true;
  params.num_splits = 1;
  params.unpadded_lse = false;
  params.seqlenq_ngroups_swapped = false;

  CHECK_CU(cuMemcpyHtoD(q_d, q.data(), q.size() * sizeof(__half)));
  CHECK_CU(cuMemcpyHtoD(k_d, k.data(), k.size() * sizeof(__half)));
  CHECK_CU(cuMemcpyHtoD(v_d, v.data(), v.size() * sizeof(__half)));
  CHECK_CU(cuMemsetD8(o_d, 0, out.size() * sizeof(__half)));
  CHECK_CU(cuMemsetD8(lse_d, 0, lse.size() * sizeof(float)));
  CHECK_CU(cuMemsetD8(rng_d, 0, 2 * sizeof(uint64_t)));
  launch(function, params, test);
  CHECK_CU(cuMemcpyDtoH(out.data(), o_d, out.size() * sizeof(__half)));
  CHECK_CU(cuMemcpyDtoH(lse.data(), lse_d, lse.size() * sizeof(float)));
}

static void reference(std::vector<__half> const& q,
                      std::vector<__half> const& k,
                      std::vector<__half> const& v,
                      std::vector<__half>& out,
                      std::vector<float>& lse, Fixture const& test) {
  float const scale = 1.0f / std::sqrt(float(kHeadDim));
  std::vector<float> scores(test.seq);
  for (int row = 0; row < test.seq; ++row) {
    int const columns = test.causal ? row + 1 : test.seq;
    float max_score = -INFINITY;
    for (int col = 0; col < columns; ++col) {
      float dot = 0.0f;
      for (int d = 0; d < kHeadDim; ++d) {
        dot += __half2float(q[row * kHeadDim + d]) *
               __half2float(k[col * kHeadDim + d]);
      }
      scores[col] = dot * scale;
      max_score = std::max(max_score, scores[col]);
    }
    float denom = 0.0f;
    for (int col = 0; col < columns; ++col) {
      scores[col] = std::exp(scores[col] - max_score);
      denom += scores[col];
    }
    lse[row] = max_score + std::log(denom);
    for (int d = 0; d < kHeadDim; ++d) {
      float acc = 0.0f;
      for (int col = 0; col < columns; ++col) {
        acc += scores[col] / denom * __half2float(v[col * kHeadDim + d]);
      }
      out[row * kHeadDim + d] = __float2half_rn(acc);
    }
  }
}

int main(int argc, char const** argv) {
  if (argc != 3 && !(argc == 4 && std::string(argv[3]) == "--noncausal")) {
    std::fprintf(stderr, "usage: %s NATIVE_CUBIN RESCHEDULED_CUBIN [--noncausal]\n", argv[0]);
    return 2;
  }
  auto const& test = argc == 4 ? noncausal : causal;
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
  CUfunction native_function = find_function(native_module, test);
  CUfunction replacement_function = find_function(replacement_module, test);

  std::mt19937 rng(0xFA2);
  std::uniform_real_distribution<float> dist(-1.0f, 1.0f);
  size_t elements = size_t(test.seq) * kHeadDim;
  std::vector<__half> q(elements), k(elements), v(elements);
  for (size_t i = 0; i < elements; ++i) {
    q[i] = __float2half_rn(dist(rng));
    k[i] = __float2half_rn(dist(rng));
    v[i] = __float2half_rn(dist(rng));
  }

  CUdeviceptr q_d, k_d, v_d, o_d, lse_d, rng_d;
  CHECK_CU(cuMemAlloc(&q_d, q.size() * sizeof(__half)));
  CHECK_CU(cuMemAlloc(&k_d, k.size() * sizeof(__half)));
  CHECK_CU(cuMemAlloc(&v_d, v.size() * sizeof(__half)));
  CHECK_CU(cuMemAlloc(&o_d, q.size() * sizeof(__half)));
  CHECK_CU(cuMemAlloc(&lse_d, test.seq * sizeof(float)));
  CHECK_CU(cuMemAlloc(&rng_d, 2 * sizeof(uint64_t)));

  std::vector<__half> native_out(elements), replacement_out(elements);
  std::vector<float> native_lse(test.seq), replacement_lse(test.seq);
  run_attention(q, k, v, native_out, native_lse, native_function,
                q_d, k_d, v_d, o_d, lse_d, rng_d, test);
  run_attention(q, k, v, replacement_out, replacement_lse, replacement_function,
                q_d, k_d, v_d, o_d, lse_d, rng_d, test);

  if (std::memcmp(native_out.data(), replacement_out.data(),
                  elements * sizeof(__half)) != 0 ||
      std::memcmp(native_lse.data(), replacement_lse.data(),
                  test.seq * sizeof(float)) != 0) {
    std::fprintf(stderr, "native/replacement mismatch\n");
    return 1;
  }

  std::vector<__half> ref_out(elements);
  std::vector<float> ref_lse(test.seq);
  reference(q, k, v, ref_out, ref_lse, test);
  float max_error = 0.0f;
  float max_lse_error = 0.0f;
  for (size_t i = 0; i < elements; ++i) {
    max_error = std::max(
        max_error, std::fabs(__half2float(native_out[i]) -
                             __half2float(ref_out[i])));
  }
  for (int i = 0; i < test.seq; ++i) {
    max_lse_error = std::max(max_lse_error,
                             std::fabs(native_lse[i] - ref_lse[i]));
  }
  std::printf("native=replacement, O_max_abs=%.6g LSE_max_abs=%.6g\n",
              max_error, max_lse_error);
  if (max_error > 0.02f || max_lse_error > 0.02f) {
    return 1;
  }

  CHECK_CU(cuMemFree(q_d));
  CHECK_CU(cuMemFree(k_d));
  CHECK_CU(cuMemFree(v_d));
  CHECK_CU(cuMemFree(o_d));
  CHECK_CU(cuMemFree(lse_d));
  CHECK_CU(cuMemFree(rng_d));
  CHECK_CU(cuModuleUnload(native_module));
  CHECK_CU(cuModuleUnload(replacement_module));
  CHECK_CU(cuCtxDestroy(context));
  return 0;
}
