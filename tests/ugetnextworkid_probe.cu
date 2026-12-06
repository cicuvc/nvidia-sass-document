#include <cstdint>
#include <cstdio>
#include <cuda_runtime.h>

__device__ __forceinline__ uint32_t shared_addr(void const* ptr) {
  return static_cast<uint32_t>(__cvta_generic_to_shared(ptr));
}

extern "C" __global__ void __cluster_dims__(1, 1, 1)
ugetnextworkid_probe(uint4* out, int* status) {
  __shared__ alignas(16) uint4 response;
  __shared__ alignas(8) uint64_t barrier;

  uint32_t response_addr = shared_addr(&response);
  uint32_t barrier_addr = shared_addr(&barrier);

  if (threadIdx.x == 0) {
    asm volatile("mbarrier.init.shared::cta.b64 [%0], 1;"
                 :: "r"(barrier_addr) : "memory");
    asm volatile("fence.mbarrier_init.release.cluster;" ::: "memory");
    // CLC completes the response as a 16-byte transaction.  An initialized
    // barrier without this expectation does not signal completion.
    asm volatile("mbarrier.arrive.expect_tx.shared::cta.b64 _, [%0], 16;"
                 :: "r"(barrier_addr) : "memory");
  }
  __syncthreads();
  asm volatile("barrier.cluster.arrive.aligned;"
               "barrier.cluster.wait.aligned;" ::: "memory");

  if (threadIdx.x == 0) {
    asm volatile(
        "clusterlaunchcontrol.try_cancel.async.shared::cta."
        "mbarrier::complete_tx::bytes.b128 "
        "[%0], [%1];"
        :: "r"(response_addr), "r"(barrier_addr) : "memory");

    uint32_t done = 0;
    for (int i = 0; i < 1000000 && !done; ++i) {
      asm volatile(
          "{ .reg .pred p;"
          "  mbarrier.try_wait.parity.shared::cta.b64 p, [%1], 0;"
          "  selp.u32 %0, 1, 0, p; }"
          : "=r"(done) : "r"(barrier_addr) : "memory");
    }
    if (!done) {
      status[5 * blockIdx.x] = -1;
      return;
    }

    uint32_t canceled = 0;
    uint32_t ctaid[3] = {};
    asm volatile(
        "{ .reg .pred p;"
        "  .reg .b128 h;"
        "  ld.shared.b128 h, [%4];"
        "  clusterlaunchcontrol.query_cancel.is_canceled.pred.b128 p, h;"
        "  selp.u32 %3, 1, 0, p;"
        "  @p clusterlaunchcontrol.query_cancel.get_first_ctaid.v4.b32.b128 "
        "     {%0, %1, %2, _}, h; }"
        : "+r"(ctaid[0]), "+r"(ctaid[1]), "+r"(ctaid[2]), "=r"(canceled)
        : "r"(response_addr) : "memory");

    out[blockIdx.x] = response;
    status[5 * blockIdx.x + 1] = static_cast<int>(canceled);
    status[5 * blockIdx.x + 2] = static_cast<int>(ctaid[0]);
    status[5 * blockIdx.x + 3] = static_cast<int>(ctaid[1]);
    status[5 * blockIdx.x + 4] = static_cast<int>(ctaid[2]);
    status[5 * blockIdx.x] = 0;
  }
}

int main() {
  uint4* out = nullptr;
  int* status = nullptr;
  cudaMalloc(&out, sizeof(uint4));
  cudaMalloc(&status, 5 * sizeof(int));
  cudaMemset(out, 0, sizeof(uint4));
  cudaMemset(status, 0xff, 5 * sizeof(int));

  ugetnextworkid_probe<<<1, 32>>>(out, status);
  auto err = cudaDeviceSynchronize();
  std::printf("sync=%s\n", cudaGetErrorString(err));

  uint4 host_out{};
  int host_status[5]{};
  cudaMemcpy(&host_out, out, sizeof(host_out), cudaMemcpyDeviceToHost);
  cudaMemcpy(host_status, status, sizeof(host_status), cudaMemcpyDeviceToHost);
  std::printf("handle=%08x %08x %08x %08x\n",
              host_out.x, host_out.y, host_out.z, host_out.w);
  std::printf("status=%d canceled=%d ctaid=(%d,%d,%d)\n",
              host_status[0], host_status[1], host_status[2],
              host_status[3], host_status[4]);

  cudaFree(out);
  cudaFree(status);
  return err == cudaSuccess && (host_status[0] == 0 ||
                                host_status[0] == -1) ? 0 : 1;
}
