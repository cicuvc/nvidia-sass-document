// Compiled offline by nvcc_arrays.py. Only the small probe() kernel
// participates in the optional native SM120 reference check.
#include <cuda_runtime.h>

extern "C" __global__ void probe(cudaTextureObject_t obj, cudaSurfaceObject_t surf,
                                 float4 *out, float x, float y) {
    out[0] = tex2D<float4>(obj, x, y);
    out[1] = tex2Dgather<float4>(obj, x, y, 0);
    out[2] = tex2Dgather<float4>(obj, x + 0.249f, y, 0);
    out[3] = tex2Dgather<float4>(obj, x, y, 3);
    out[4] = tex2D<float4>(obj, x + 0.5f, y);
    out[5] = tex2D<float4>(obj, x + 5, y - 1.3f);
    out[6] = make_float4(surf2Dread<float>(surf, 0, 2), surf2Dread<float>(surf, 4, 2),
                         surf2Dread<float>(surf, 8, 2), surf2Dread<float>(surf, 12, 2));
    out[7] = tex2D<float4>(obj, x - 0.002f, y - 0.001f);
}

extern "C" __global__ void half_tex(cudaTextureObject_t t, uint2 *o, float x, float y) {
    unsigned a, b;
    asm volatile("tex.2d.v2.f16x2.f32 {%0,%1}, [%2,{%3,%4}];" :
                 "=r"(a), "=r"(b) : "l"(t), "f"(x), "f"(y));
    o[0] = make_uint2(a,b);
}

extern "C" __global__ void sparse(cudaTextureObject_t obj, float *out, float x, float y) {
    bool resident;
    out[0] = tex2D<float>(obj, x, y, &resident);
    out[1] = resident;
}

extern "C" __global__ void handles(const cudaTextureObject_t *objects, uint4 *out) {
    int i = threadIdx.x;
    out[i] = tex1Dfetch<uint4>(objects[i], i);
}

extern "C" __global__ void dim_query(cudaTextureObject_t obj, cudaSurfaceObject_t surf,
                                     unsigned *out) {
    unsigned w, h, d;
    asm volatile("txq.width.b32 %0, [%1];" : "=r"(w) : "l"(obj));
    asm volatile("txq.height.b32 %0, [%1];" : "=r"(h) : "l"(obj));
    asm volatile("suq.width.b32 %0, [%1];" : "=r"(d) : "l"(surf));
    out[0] = w;
    out[1] = h;
    out[2] = d;
}

#ifndef NATIVE_PROBE
// Each non-dimensional query is normally lowered to a constant-qualified
// global load from a relocated descriptor table. Keep both symbols live.
extern "C" __global__ void object_queries(cudaTextureObject_t texture, cudaSurfaceObject_t surface,
                                          unsigned *out) {
    unsigned t[10], s[4];
    asm volatile("txq.addr_mode_0.b32 %0, [%1];" : "=r"(t[0]) : "l"(texture));
    asm volatile("txq.addr_mode_1.b32 %0, [%1];" : "=r"(t[1]) : "l"(texture));
    asm volatile("txq.addr_mode_2.b32 %0, [%1];" : "=r"(t[2]) : "l"(texture));
    asm volatile("txq.filter_mode.b32 %0, [%1];" : "=r"(t[3]) : "l"(texture));
    asm volatile("txq.normalized_coords.b32 %0, [%1];" : "=r"(t[4]) : "l"(texture));
    asm volatile("txq.channel_data_type.b32 %0, [%1];" : "=r"(t[5]) : "l"(texture));
    asm volatile("txq.channel_order.b32 %0, [%1];" : "=r"(t[6]) : "l"(texture));
    asm volatile("txq.array_size.b32 %0, [%1];" : "=r"(t[7]) : "l"(texture));
    asm volatile("txq.num_mipmap_levels.b32 %0, [%1];" : "=r"(t[8]) : "l"(texture));
    asm volatile("txq.num_samples.b32 %0, [%1];" : "=r"(t[9]) : "l"(texture));
    asm volatile("suq.channel_data_type.b32 %0, [%1];" : "=r"(s[0]) : "l"(surface));
    asm volatile("suq.channel_order.b32 %0, [%1];" : "=r"(s[1]) : "l"(surface));
    asm volatile("suq.memory_layout.b32 %0, [%1];" : "=r"(s[2]) : "l"(surface));
    asm volatile("suq.array_size.b32 %0, [%1];" : "=r"(s[3]) : "l"(surface));
    for (unsigned i = 0; i < 10; ++i) out[i] = t[i];
    for (unsigned i = 0; i < 4; ++i) out[10 + i] = s[i];
}
#endif

extern "C" __global__ void layered(cudaTextureObject_t obj, float2 *out,
                                   float x, float y, int layer) {
    const unsigned i = threadIdx.x;
    float4 v = tex2DLayered<float4>(obj, x + i, y, layer);
    out[i] = make_float2(v.z, v.x);
    out[i + 8] = tex1DLayered<float2>(obj, x + i, layer);
}

extern "C" __global__ void mip(cudaTextureObject_t obj, float4 *out,
                               float x, float y, float level) {
    out[0] = tex2DLod<float4>(obj, x, y, level);
    out[1] = tex2DGrad<float4>(obj, x, y, make_float2(0.25f, 0.25f), make_float2(0, 0.5f));
}

extern "C" __global__ void offsets(cudaTextureObject_t obj, float4 *out, float x, float y,
                                   int dx, int dy) {
    float4 v;
    asm volatile("tex.2d.v4.f32.f32 {%0,%1,%2,%3}, [%4,{%5,%6}], {%7,%8};"
                 : "=f"(v.x), "=f"(v.y), "=f"(v.z), "=f"(v.w)
                 : "l"(obj), "f"(x), "f"(y), "r"(dx), "r"(dy));
    out[0] = v;
    asm volatile("tex.2d.v4.f32.s32 {%0,%1,%2,%3}, [%4,{%5,%6}];"
                 : "=f"(v.x), "=f"(v.y), "=f"(v.z), "=f"(v.w)
                 : "l"(obj), "r"(dy), "r"(dy));
    out[1] = v;
}

extern "C" __global__ void cube(cudaTextureObject_t obj, float4 *out,
                                float x, float y, float z, int i) {
    out[0] = texCubemap<float4>(obj, x, y, z);
    out[1] = texCubemapLayered<float4>(obj, x, y, z, i);
}

extern "C" __global__ void volume(cudaTextureObject_t obj, float4 *out, float x, float y, float z) {
    out[0] = tex3D<float4>(obj, x, y, z);
}

extern "C" __global__ void surface(cudaSurfaceObject_t surf, uint4 *out, int y, int layer) {
    int i = threadIdx.x;
    int x = i * 16;
    out[i] = surf1Dread<uint4>(surf, x);
    out[i + 8] = surf2Dread<uint4>(surf, x, y, cudaBoundaryModeZero);
    out[i + 16] = surf3Dread<uint4>(surf, x, y, layer, cudaBoundaryModeClamp);
    out[i + 24] = surf2DLayeredread<uint4>(surf, x, y, layer);
    surf2Dwrite(out[i], surf, x, y, cudaBoundaryModeZero);
}

extern "C" __global__ void store(cudaSurfaceObject_t obj, int x, int y, float4 v) {
    asm volatile("sust.p.2d.v4.b32.trap [%0,{%1,%2}], {%3,%4,%5,%6};"
                 :: "l"(obj), "r"(x), "r"(y), "f"(v.x), "f"(v.y), "f"(v.z), "f"(v.w)
                 : "memory");
}

extern "C" __global__ void reduce(cudaSurfaceObject_t obj, unsigned x, unsigned y) {
    asm volatile("sured.b.add.2d.u32.trap [%0, {%1,%2}], %3;"
                 :: "l"(obj), "r"(x), "r"(y), "r"(3u) : "memory");
}

#ifdef NATIVE_PROBE
#include <cstdio>
#include <cstdlib>
#include <initializer_list>
#define CK(call) do { auto e = (call); if (e != cudaSuccess) { \
    std::fprintf(stderr, "%s %s\n", #call, cudaGetErrorString(e)); return 1; } } while (0)
int main() {
    float data[16];
    for (int i = 0; i < 16; ++i) data[i] = float(i + 1);
    cudaArray_t arr;
    auto ch = cudaCreateChannelDesc<float>();
    CK(cudaMallocArray(&arr, &ch, 4, 4, cudaArrayTextureGather | cudaArraySurfaceLoadStore));
    CK(cudaMemcpy2DToArray(arr, 0, 0, data, 16, 16, 4, cudaMemcpyHostToDevice));
    cudaResourceDesc res{};
    res.resType = cudaResourceTypeArray;
    res.res.array.array = arr;
    cudaSurfaceObject_t surf;
    CK(cudaCreateSurfaceObject(&surf, &res));
    float4 *o, got[8];
    CK(cudaMalloc(&o, sizeof(got)));
    for (auto filt : {cudaFilterModePoint, cudaFilterModeLinear}) {
        cudaTextureDesc desc{};
        desc.filterMode = filt;
        desc.readMode = cudaReadModeElementType;
        desc.addressMode[0] = desc.addressMode[1] = cudaAddressModeClamp;
        cudaTextureObject_t tex;
        CK(cudaCreateTextureObject(&tex, &res, &desc, nullptr));
        probe<<<1, 1>>>(tex, surf, o, 1.25f, 2.0f);
        CK(cudaGetLastError());
        CK(cudaMemcpy(got, o, sizeof(got), cudaMemcpyDeviceToHost));
        if (std::fwrite(got, sizeof(got), 1, stdout) != 1) return 1;
        CK(cudaDestroyTextureObject(tex));
    }
    CK(cudaFree(o));
    CK(cudaDestroySurfaceObject(surf));
    CK(cudaFreeArray(arr));
}
#endif
