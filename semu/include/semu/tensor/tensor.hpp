#pragma once

// Fixed-point tensor arithmetic. The original FDA and E8M0 GDFS paths
// follow tools/hmma_model.py. See docs/MATRIX.md for the distinction
// between measured configurations and extensions of the model.
//
// The original single-lane helpers at the bottom model a repeated lane
// fragment for the numerical oracle. Warp instructions gather from all
// source lanes before writing any destination and use the same dot engine.

#include <cstdint>
#include <cstddef>

namespace semu::tensor {

// Source element formats the math engine understands.
enum class Format : std::uint8_t {
    kF16,        // IEEE fp16 (10b mantissa, 5b exp, bias 15)
    kBf16,       // BFloat16 (7b mantissa, 8b exp, bias 127)
    kFp8E4M3,    // 4-bit exp / 3-bit mantissa, bias 7
    kFp8E5M2,    // 5-bit exp / 2-bit mantissa, bias 15
    kFp8E3M4,    // 3-bit exp / 4-bit mantissa, bias 3
    kFp8E2M3,    // 2-bit exp / 3-bit mantissa, bias 1
    kFp8E3M2,    // 3-bit exp / 2-bit mantissa, bias 3
    kFp8E2M1,    // 2-bit exp / 1-bit mantissa, bias 1 (bits 5:2 of each byte)
    kMxfp4E2M1,  // 4-bit MXFP4 e2m1 (sign bit 3, exp 2:1 bias 1, mantissa bit 0)
    kTf32,       // FP32 storage, use the upper 19 bits
    kE6M9,       // Hopper E6M9 half-width input
};

// Byte containers, including FP6 and FP4 expanded into one byte.
constexpr bool is_fp8(Format f) {
    return f >= Format::kFp8E4M3 && f <= Format::kFp8E2M1;
}

// One output element: d = f(c, a_0..k-1, b_0..k-1) per the FDA model.
// `a_vals`/`b_vals` hold the raw element bits (16-bit for f16/bf16, 8-bit for
// fp8, 4-bit for mxfp4) in the low bits of each entry; both must be the same
// length (the k products).  `c` is the FP32 accumulator bit pattern.  Returns
// the FP32 result bit pattern.
std::uint32_t fda(std::uint32_t c, const std::uint32_t* a_vals,
                  const std::uint32_t* b_vals, std::size_t k, Format fmt);

// Mixed input formats and an optional power-of-two multiplier on A*B.
// The block exponent is applied before alignment with the accumulator.
std::uint32_t fda_mixed(std::uint32_t c, const std::uint32_t* a_vals,
                        const std::uint32_t* b_vals, std::size_t k,
                        Format a, Format b, int scale_exp = 0);

// MXQMMA: products is the sum of signed byte products, before applying
// the two factors of 2^-6. scale_exp is the sum of the E8M0 exponents.
std::uint32_t s2_6_accumulate(std::uint32_t c, std::int32_t products, int scale_exp);

// OMMA GDFS path (MXFP4 e2m1, group-of-16, F=35 fractional bits, E8M0 scale).
// `a_vals`/`b_vals` are 4-bit e2m1 elements (k each); `a_scale_exp` /
// `b_scale_exp` are the *unbiased* exponents of the E8M0 scale columns (as
// returned by e8m0_exp: a NaN scale is the sentinel -128), with two K32 blocks
// or four K16 blocks in a K64 operation.
std::uint32_t gdfs(std::uint32_t c, const std::uint8_t* a_vals,
                   const std::uint8_t* b_vals, std::size_t k,
                   const std::int8_t* a_scale_exp,
                   const std::int8_t* b_scale_exp, std::size_t n_scales);

// Four UE4M3 scale bytes per operand, one per group of 16 FP4 products.
// Element encodings use the low nibble of each input word.
std::uint32_t gdfs_ue4m3(std::uint32_t c, const std::uint32_t* a,
                        const std::uint32_t* b, std::size_t k,
                        std::uint32_t sa, std::uint32_t sb, bool negate);

// E8M0 scale exponent (unbiased): 2^(b-127).  The NaN byte 0xFF maps to the
// sentinel -128 (INT8_MIN), which no valid exponent (-127..127) can hit.
std::int8_t e8m0_exp(std::uint8_t byte);

// Fragment shape descriptor (register counts per lane for the F32-accumulator
// variants the engine implements).
struct Shape {
    int regs_a = 0;    // A fragment register count (32-bit words per lane)
    int regs_b = 0;    // B fragment register count
    int regs_c = 4;    // C/D accumulator register count (F32: always 4)
    int k = 0;         // reduction depth
};

// Shape resolution helpers ----------------------------------------------------
// HMMA (m16n8k8 / m16n8k16): A/B reg count depends on size + srcfmt.
//   size: 0 = 1688 (k8), 1 = 16816 (k16), 2 = 1684 (k4, TF32 only).
//   srcfmt: 0=F16 1=BF16 2=TF32 3=E6M9.
bool hmma_shape(int size, int srcfmt, Shape* out);

// QMMA (m16n8k16 / m16n8k32): size 0 = 16816, 1 = 16832.  F32 accumulator.
bool qmma_shape(int size, Shape* out);

// OMMA.SF: only 16864 (k64, mxfp4 e2m1, 2X block scale).
bool omma_shape(Shape* out);

// Per-lane fragment evaluation -------------------------------------------------
// These mirror tools/hmma_model.py's frag_* functions: given a lane's register
// words they compute that lane's D0..D3 (FP32 bits).  Each register word is 32
// bits; elements are packed little-endian (half-lo/half-hi, byte i, nibble n).
//
// HMMA m16n8k16:  a[4] b[2] c[4]  (8 f16/bf16 A elems, 4 B elems, 4 f32 C)
// HMMA m16n8k8 :  a[2] b[1] c[4]  (4 A elems, 2 B elems)
// QMMA m16n8k32:  a[4] b[2] c[4]  (16 fp8 A elems, 8 B elems)
// QMMA m16n8k16:  a[2] b[1] c[4]  (8 fp8 A elems, 4 B elems)
// OMMA m16n8k64:  a[4] b[2] c[4]  + Re/Rh (E8M0 scale words) + byte-id sel
void hmma_k16(const std::uint32_t a[4], const std::uint32_t b[2],
              const std::uint32_t c[4], Format fmt, std::uint32_t out[4]);
void hmma_k8(const std::uint32_t a[2], const std::uint32_t b[1],
             const std::uint32_t c[4], Format fmt, std::uint32_t out[4]);
void qmma_k32(const std::uint32_t a[4], const std::uint32_t b[2],
              const std::uint32_t c[4], Format fmt, std::uint32_t out[4]);
void qmma_k16(const std::uint32_t a[2], const std::uint32_t b[1],
              const std::uint32_t c[4], Format fmt, std::uint32_t out[4]);
// OMMA: scale words `re`/`rh` (32-bit: byte0 scales k 0..31, byte1 k 32..63),
// `sel` = byte-id selector (only 0 verified legal).
void omma_k64(const std::uint32_t a[4], const std::uint32_t b[2],
              const std::uint32_t c[4], std::uint32_t re, std::uint32_t rh,
              std::uint32_t sel, std::uint32_t out[4]);

}  // namespace semu::tensor
