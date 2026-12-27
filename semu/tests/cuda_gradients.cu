#include <cuda_runtime.h>

// CUDA 13 lowers these gradients to external calls. Keep the x and y
// differentials independent and vary the caller's local arguments by lane.
extern "C" __global__ void volume_grad(cudaTextureObject_t obj, float4* out, bool* resident) {
    const unsigned t = threadIdx.x;
    const float x = (t & 1) ? 0.625f : 0.125f;
    const float y = (t & 2) ? 0.625f : 0.125f;
    const float z = (t & 4) ? 0.625f : 0.125f;
    const float4 dx = make_float4(0, 0, t & 1 ? 0.5f : 0, 1);
    const float4 dy = make_float4(0, t & 2 ? 0.5f : 0, 0, 1);
    out[t] = tex3DGrad<float4>(obj, x, y, z, dx, dy);
    out[t + 8] = tex3DGrad<float4>(obj, x, y, z, dx, dy, resident + t);
}

extern "C" __global__ void cube_grad(cudaTextureObject_t obj, float4* out) {
    const float4 zero = make_float4(0, 0, 0, 0);
    out[0] = texCubemapGrad<float4>(obj, 1, 0, 0, make_float4(0, 1, 0, 0), zero);
    out[1] = texCubemapLayeredGrad<float4>(obj, 0, -1, 0, 1, zero, make_float4(0, 0, 1, 0));
    // A radial derivative changes the length but not the selected direction.
    out[2] = texCubemapGrad<float4>(obj, 1, 0.25f, 0.5f, make_float4(4, 1, 2, 0), zero);
}

extern "C" __global__ void integer_grad(cudaTextureObject_t a, cudaTextureObject_t b,
                                       int4* x, uint4* y) {
    const float4 zero = make_float4(0, 0, 0, 0);
    *x = tex3DGrad<int4>(a, 0.25f, 0.75f, 0.75f, zero, zero);
    *y = texCubemapGrad<uint4>(b, 0.5f, 0.5f, -1, zero, zero);
}

extern "C" __global__ void volume_offset_grad(cudaTextureObject_t obj, float4* out,
                                             uint2* half_out, int x, int y, int z) {
    float4 dst;
    asm volatile("tex.grad.3d.v4.f32.f32 {%0,%1,%2,%3}, [%4,{%5,%6,%6,%6}],"
                 " {%7,%7,%7,%7}, {%7,%7,%7,%7}, {%8,%9,%10,%10};"
                 : "=f"(dst.x), "=f"(dst.y), "=f"(dst.z), "=f"(dst.w)
                 : "l"(obj), "f"(0.375f), "f"(0.625f), "f"(0.f), "r"(x), "r"(y), "r"(z));
    *out = dst;
    uint2 packed;
    asm volatile("tex.grad.3d.v2.f16x2.f32 {%0,%1}, [%2,{%3,%4,%4,%4}],"
                 " {%5,%5,%5,%5}, {%5,%5,%5,%5};"
                 : "=r"(packed.x), "=r"(packed.y)
                 : "l"(obj), "f"(0.375f), "f"(0.625f), "f"(0.f));
    *half_out = packed;
}

// TXD routes the array layer and coordinate offsets through the same
// source word. Test overlapping destinations with independent gradients.
extern "C" __global__ void layered_grad(cudaTextureObject_t obj, float4* out,
                                       int layer, int dx, int dy) {
    float4 p;
    asm volatile("tex.grad.a2d.v4.f32.f32 {%0,%1,%2,%3}, [%4,{%5,%6,%7,%7}],"
                 " {%8,%9}, {%9,%9}, {%10,%11};"
                 : "=f"(p.x), "=f"(p.y), "=f"(p.z), "=f"(p.w)
                 : "l"(obj), "r"(layer), "f"(0.375f), "f"(0.625f),
                   "f"(0.125f), "f"(0.f), "r"(dx), "r"(dy));
    out[0] = p;
    out[1] = tex2DLayeredGrad<float4>(obj, 0.625f, 0.125f, layer,
                                     make_float2(0.5f, 0), make_float2(0, 0));
}

extern "C" __global__ void planar_grad(cudaTextureObject_t line, cudaTextureObject_t image,
                                      float4* out, int dx, int dy) {
    float4 p;
    asm volatile("tex.grad.1d.v4.f32.f32 {%0,%1,%2,%3}, [%4,{%5}], {%6}, {%7}, {%8};"
                 : "=f"(p.x), "=f"(p.y), "=f"(p.z), "=f"(p.w)
                 : "l"(line), "f"(0.25f), "f"(0.125f), "f"(0.f), "r"(dx));
    out[0] = p;
    asm volatile("tex.grad.2d.v4.f32.f32 {%0,%1,%2,%3}, [%4,{%5,%6}],"
                 " {%7,%7}, {%7,%8}, {%9,%10};"
                 : "=f"(p.x), "=f"(p.y), "=f"(p.z), "=f"(p.w)
                 : "l"(image), "f"(0.125f), "f"(0.625f),
                   "f"(0.f), "f"(0.5f), "r"(dx), "r"(dy));
    out[1] = p;
}
