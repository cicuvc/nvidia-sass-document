// Bit-exact FP semantics (SIM_PLAN Phase 5).  See fp.hpp.
//
// This translation unit computes FP results under a dynamic rounding mode
// (via fesetround).  The -frounding-math build flag (see
// semu/src/CMakeLists.txt) is the compile contract that keeps the compiler
// from constant-folding or reassociating away the rounding dependence.
// `#pragma STDC FENV_ACCESS ON` is the C99 contract; GCC < 13 warns on it,
// so it is enabled only on compilers that accept it (Clang).
#if defined(__clang__)
#pragma STDC FENV_ACCESS ON
#endif

#include <semu/fp/fp.hpp>

#include <algorithm>
#include <bit>
#include <cfenv>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace semu::fp {
namespace {

std::uint32_t bits_of(float f) {
    std::uint32_t b;
    std::memcpy(&b, &f, 4);
    return b;
}
float float_of(std::uint32_t b) {
    float f;
    std::memcpy(&f, &b, 4);
    return f;
}
std::uint64_t bits_of(double d) {
    std::uint64_t b;
    std::memcpy(&b, &d, 8);
    return b;
}
double double_of(std::uint64_t b) {
    double d;
    std::memcpy(&d, &b, 8);
    return d;
}

int fenv_of(Rnd rnd) {
    switch (rnd) {
        case Rnd::kRn: return FE_TONEAREST;
        case Rnd::kRz: return FE_TOWARDZERO;
        case Rnd::kRm: return FE_DOWNWARD;
        case Rnd::kRp: return FE_UPWARD;
        default: return FE_TONEAREST;
    }
}

constexpr std::uint32_t kF32ExpMask = 0x7f800000;
constexpr std::uint32_t kF32FracMask = 0x007fffff;
constexpr std::uint64_t kF64ExpMask = 0x7ff0000000000000ULL;
constexpr std::uint64_t kF64FracMask = 0x000fffffffffffffULL;

}  // namespace

int push_rounding(Rnd rnd) {
    const int saved = std::fegetround();
    std::fesetround(fenv_of(rnd));
    return saved;
}

void pop_rounding(int saved) { std::fesetround(saved); }

std::uint32_t flush_f32(std::uint32_t bits) {
    if ((bits & kF32ExpMask) == 0 && (bits & kF32FracMask) != 0) {
        // Subnormal: flush to signed zero.
        return bits & 0x80000000u;
    }
    return bits;
}

std::uint64_t flush_f64(std::uint64_t bits) {
    if ((bits & kF64ExpMask) == 0 && (bits & kF64FracMask) != 0) {
        return bits & 0x8000000000000000ULL;
    }
    return bits;
}

std::uint32_t sat_f32(std::uint32_t bits) {
    // Clamp to [0,1] (verified sm120): NaN and negative clamp to +0, >1 to
    // 1.0, +inf to 1.0, -inf to +0; -0 is normalised to +0.
    const float f = float_of(bits);
    if (std::isnan(f)) return 0;
    if (f == 0.0f) return 0;  // -0 -> +0
    const float s = f < 0.0f ? 0.0f : (f > 1.0f ? 1.0f : f);
    return bits_of(s);
}

std::uint64_t sat_f64(std::uint64_t bits) {
    const double d = double_of(bits);
    if (std::isnan(d)) return 0;
    if (d == 0.0) return 0;  // -0 -> +0
    const double s = d < 0.0 ? 0.0 : (d > 1.0 ? 1.0 : d);
    return bits_of(s);
}

std::uint32_t fadd(std::uint32_t a, std::uint32_t b, Rnd rnd, bool flush,
                   bool sat) {
    if (flush) {
        a = flush_f32(a);
        b = flush_f32(b);
    }
    if (std::isnan(float_of(a)) || std::isnan(float_of(b))) {
        // SAT clamps NaN to +0 (verified sm120).
        return sat ? 0 : kCanonicalNan32;
    }
    const RoundingGuard rg(rnd);
    const float r = float_of(a) + float_of(b);
    // FTZ output: flush subnormal results to zero too.
    std::uint32_t out = bits_of(r);
    if (std::isnan(r)) out = kCanonicalNan32;
    if (flush) out = flush_f32(out);
    if (sat) out = sat_f32(out);
    return out;
}

std::uint32_t fmul(std::uint32_t a, std::uint32_t b, Rnd rnd, bool flush,
                   bool sat) {
    if (flush) {
        a = flush_f32(a);
        b = flush_f32(b);
    }
    if (std::isnan(float_of(a)) || std::isnan(float_of(b))) {
        return sat ? 0 : kCanonicalNan32;
    }
    const RoundingGuard rg(rnd);
    const float r = float_of(a) * float_of(b);
    std::uint32_t out = bits_of(r);
    if (std::isnan(r)) out = kCanonicalNan32;
    if (flush) out = flush_f32(out);
    if (sat) out = sat_f32(out);
    return out;
}

// A binary32 product fits exactly in binary64, including the subnormal
// exponent range and the FMUL D8..M8 adjustment. Scale before rounding so
// that a temporary float overflow or underflow cannot destroy the result.
std::uint32_t fmul_scaled(std::uint32_t a, std::uint32_t b, Rnd rnd,
                          bool flush, bool sat, int scale) {
    if (!scale) return fmul(a, b, rnd, flush, sat);
    if (flush) {
        a = flush_f32(a);
        b = flush_f32(b);
    }
    const RoundingGuard guard(rnd);
    const auto product = static_cast<double>(float_of(a)) * float_of(b);
    const float r = static_cast<float>(std::ldexp(product, scale));
    std::uint32_t out = std::isnan(r) ? kCanonicalNan32 : bits_of(r);
    if (flush) out = flush_f32(out);
    return sat ? sat_f32(out) : out;
}

std::uint32_t ffma(std::uint32_t a, std::uint32_t b, std::uint32_t c,
                   Rnd rnd, int fmz, bool sat) {
    // `fmz` is the fmz field value: 0 = no flush, 1 = FMZ, 2 = FTZ.
    //
    // FTZ: flush ALL THREE denormal inputs sign-preserving.  A subnormal
    // result is flushed sign-preserving to a signed zero; exact +/-0 results
    // keep the IEEE zero-sum sign (host fmaf under the fenv rounding mode
    // already produces those).  Verified matrix on sm120.
    //
    // FMZ: flush the denormal MULTIPLY inputs (a, b) to POSITIVE zero — the
    // multiply path's zero is sign-neutral on sm120 (probed: e.g. FFMA.FMZ
    // with a=-1.0, b=+den*, c=+0 yields +0 under RM, whereas the data
    // product -1.0*+0 would give -0 if the sign were kept).  Flush the
    // denormal ADDEND (c) sign-preserving.  A subnormal PRODUCT is kept
    // uncollapsed in the fused sum (only the addend/result are flushed), so
    // e.g. 2^-126 * 2^-126 + (-2^-149) flushes to +0, not -0.  When the
    // product path is an exact zero and the addend is an exact zero, the
    // zero sum takes the ADDEND's sign under RM and +0 otherwise.  A
    // subnormal result is flushed sign-preserving.  Verified against a
    // 288-combo modifier sweep and directed probes on sm120.
    const auto is_subnormal = [](std::uint32_t bits) {
        return (bits & kF32ExpMask) == 0 && (bits & kF32FracMask) != 0;
    };
    if (fmz == 2) {  // FTZ
        a = flush_f32(a);
        b = flush_f32(b);
        c = flush_f32(c);
    } else if (fmz == 1) {  // FMZ
        if (is_subnormal(a)) a = 0x00000000u;
        if (is_subnormal(b)) b = 0x00000000u;
        c = flush_f32(c);
    }
    if (std::isnan(float_of(a)) || std::isnan(float_of(b)) ||
        std::isnan(float_of(c))) {
        return sat ? 0 : kCanonicalNan32;
    }
    if (fmz == 1 && ((a & 0x7fffffffu) == 0u || (b & 0x7fffffffu) == 0u) &&
        (c & 0x7fffffffu) == 0u) {
        // Exact zero-sum: the multiply path is sign-neutral under FMZ; the
        // result sign is the addend's sign under RM, +0 in all other modes.
        const std::uint32_t out =
            (rnd == Rnd::kRm) ? (c & 0x80000000u) : 0x00000000u;
        return sat ? sat_f32(out) : out;
    }
    const RoundingGuard rg(rnd);
    const float r = std::fma(float_of(a), float_of(b), float_of(c));
    std::uint32_t out = bits_of(r);
    if (std::isnan(r)) out = kCanonicalNan32;
    if (fmz != 0 && (out & kF32ExpMask) == 0 && (out & kF32FracMask) != 0) {
        // Subnormal result: flush sign-preserving, but only under FTZ/FMZ.
        // With fmz==0 (no flush mode) a subnormal fused result is kept intact
        // (matches sm120 and the fast path).
        out = out & 0x80000000u;
    }
    if (sat) out = sat_f32(out);
    return out;
}

namespace {

// H100 and GB202 give the second multiplier priority over the addend,
// then the first multiplier. Quiet the selected payload without raising
// a host exception for a signaling NaN. Invalid non-NaN inputs (0*inf,
// opposing infinities) produce a negative quiet NaN with zero payload.
constexpr std::uint64_t kInvalid64 = 0xfff8000000000000ull;

constexpr bool nan64(std::uint64_t x) {
    return (x & 0x7fffffffffffffffull) > kF64ExpMask;
}

constexpr std::uint64_t quiet64(std::uint64_t x) {
    return x | 0x0008000000000000ull;
}

constexpr std::uint64_t widen_nan64(std::uint32_t bits, unsigned width, unsigned fraction) {
    const auto sign = (std::uint64_t{bits} >> (width - 1)) & 1;
    const auto payload = bits & ((1u << fraction) - 1);
    return (sign << 63) | 0x7ff8000000000000ull | (std::uint64_t{payload} << (52 - fraction));
}

}  // namespace

std::uint64_t fadd64(std::uint64_t a, std::uint64_t b, Rnd rnd, bool sat) {
    if (nan64(a) || nan64(b)) return sat ? 0 : quiet64(nan64(b) ? b : a);
    const RoundingGuard rg(rnd);
    const double r = double_of(a) + double_of(b);
    std::uint64_t out = bits_of(r);
    if (nan64(out)) out = kInvalid64;
    if (sat) out = sat_f64(out);
    return out;
}

std::uint64_t fmul64(std::uint64_t a, std::uint64_t b, Rnd rnd, bool sat) {
    if (nan64(a) || nan64(b)) return sat ? 0 : quiet64(nan64(b) ? b : a);
    const RoundingGuard rg(rnd);
    const double r = double_of(a) * double_of(b);
    std::uint64_t out = bits_of(r);
    if (nan64(out)) out = kInvalid64;
    if (sat) out = sat_f64(out);
    return out;
}

std::uint64_t fma64(std::uint64_t a, std::uint64_t b, std::uint64_t c,
                    Rnd rnd, bool sat) {
    if (nan64(a) || nan64(b) || nan64(c))
        return sat ? 0 : quiet64(nan64(b) ? b : nan64(c) ? c : a);
    const RoundingGuard rg(rnd);
    const double r = std::fma(double_of(a), double_of(b), double_of(c));
    std::uint64_t out = bits_of(r);
    if (nan64(out)) out = kInvalid64;
    if (sat) out = sat_f64(out);
    return out;
}

// --- conversions ----------------------------------------------------------

// SASS format enums for F2F/F2I/I2F.
constexpr int kFmtF16 = 0;
constexpr int kFmtF32 = 1;
constexpr int kFmtF64 = 2;
constexpr int kFmtBf16 = 3;
constexpr int kFmtU32 = 4;
constexpr int kFmtS32 = 5;
constexpr int kFmtU16 = 6;
constexpr int kFmtS16 = 7;
constexpr int kFmtU8 = 8;
constexpr int kFmtS8 = 9;

// Round fp32 to fp16 (RN/RZ/RM/RP) returning the 16-bit half pattern.
// Implements IEEE-754 directed rounding with full discarded-bit accounting,
// including the subnormal fp16 path (values < 2^-14).  Verified against the
// GPU in tools/diff_phase5.py over FP16 subnormal boundaries.
std::uint16_t f32_to_f16(std::uint32_t bits, Rnd rnd, bool ftz) {
    if (ftz) bits = flush_f32(bits);
    // f16 sign lives at bit 15 (not the f32's bit 31).
    const std::uint32_t sign = (bits & 0x80000000u) >> 16;
    const std::uint32_t exp = (bits >> 23) & 0xff;
    const std::uint32_t frac = bits & 0x7fffffu;
    const bool negative = sign != 0;

    if (exp == 0xff) {  // inf / nan
        if (frac != 0) return 0x7fffu;  // SM120 F2F.F16.F32
        return static_cast<std::uint16_t>(sign | 0x7c00u);
    }
    if (exp == 0 && frac == 0) return static_cast<std::uint16_t>(sign);  // +/-0

    // Full 24-bit mantissa; value = M * 2^(E-150).
    const std::uint32_t M = exp ? (0x800000u | frac) : frac;
    const int E = static_cast<int>(exp);

    // Rounding decision from the discarded bits `rem` (0 <= rem < 2^shift)
    // vs the halfway value `half = 2^(shift-1)`, given the retained value's
    // parity (for ties-to-even).  Returns true when retained increments.
    auto round_up = [&](std::uint32_t rem, std::uint32_t half,
                        bool retained_odd) -> bool {
        switch (rnd) {
            case Rnd::kRn: return rem > half || (rem == half && retained_odd);
            case Rnd::kRz: return false;
            case Rnd::kRm: return negative && rem != 0;
            case Rnd::kRp: return !negative && rem != 0;
            default: return false;
        }
    };

    // Overflow helper: value >= 2^16 (or rounds up to it).
    auto overflow_result = [&]() -> std::uint16_t {
        // RN and away-from-sign-rounding overflow to inf; the opposite
        // directed mode saturates to the max finite fp16 (65504).
        const bool to_inf = (rnd == Rnd::kRn) ||
                            (rnd == Rnd::kRp && !negative) ||
                            (rnd == Rnd::kRm && negative);
        return static_cast<std::uint16_t>(sign | (to_inf ? 0x7c00u : 0x7bffu));
    };

    // fp16 exponent field ef: value = 1.f * 2^(ef-15).  ef = E - 112.
    const int ef = E - 112;
    if (ef >= 31) return overflow_result();

    if (ef >= 1) {
        // Normal fp16: keep 10 explicit fraction bits out of 23.
        const int shift = 23 - 10;
        std::uint32_t retained = M >> shift;  // 11 bits (implicit 1 + 10 frac)
        const std::uint32_t rem = M & ((1u << shift) - 1u);
        if (round_up(rem, 1u << (shift - 1), retained & 1u)) {
            ++retained;
            if (retained == 0x800u) {  // fraction overflow -> exponent bump
                if (ef + 1 >= 31) return overflow_result();
                return static_cast<std::uint16_t>(sign |
                                                  ((ef + 1) << 10));
            }
        }
        return static_cast<std::uint16_t>(sign | (ef << 10) |
                                          (retained & 0x3ffu));
    }

    // Subnormal or zero: value < 2^-14.  fp16 subnormal m (0..1023) = m*2^-24,
    // so m = value*2^24 = M*2^(E-126).  sh = 126 - E (>= 14 for E <= 112).
    const int sh = 126 - E;
    std::uint32_t retained = (sh >= 24) ? 0 : (M >> sh);
    std::uint32_t rem = (sh >= 24) ? M : (M & ((1u << sh) - 1u));
    bool carry = false;
    if (rnd == Rnd::kRn) {
        // half = 2^(sh-1).  For sh >= 26, half >= 2^25 > rem (rem < 2^24),
        // so the value is below the halfway point and never rounds up.
        if (sh <= 25) {
            carry = round_up(rem, 1u << (sh - 1), retained & 1u);
        }
    } else {
        carry = round_up(rem, 0, retained & 1u);  // RZ never carries; RM/RP
    }
    if (carry) ++retained;
    if (retained == 1024u) {
        // Rounded up to the smallest normal fp16 (2^-14, ef=1, frac=0).
        return static_cast<std::uint16_t>(sign | 0x400u);
    }
    return static_cast<std::uint16_t>(sign | retained);
}

std::uint32_t f16_to_f32(std::uint16_t half) {
    const std::uint32_t sign = (half & 0x8000u) << 16;
    const std::uint32_t exp = (half >> 10) & 0x1f;
    const std::uint32_t frac = half & 0x3ffu;
    if (exp == 0x1f) {
        if (frac != 0) return kCanonicalNan32;   // NaN (canonicalized)
        return sign | 0x7f800000u;                 // inf
    }
    if (exp == 0) {
        if (frac == 0) return sign;  // +/-0
        // subnormal half -> normal f32
        int e = -14;
        std::uint32_t m = frac;
        while (!(m & 0x400u)) { m <<= 1; --e; }
        m &= 0x3ffu;
        const std::uint32_t f32exp = static_cast<std::uint32_t>(e + 127);
        return sign | (f32exp << 23) | (m << 13);
    }
    return sign | ((exp + 112) << 23) | (frac << 13);
}

std::uint32_t f32_to_bf16(std::uint32_t bits, Rnd rnd, bool ftz) {
    if (ftz) bits = flush_f32(bits);
    // SM120 F2F.BF16.F32 canonicalizes NaNs before the rounding step.
    // Rounding a negative NaN's mantissa could otherwise wrap to +0.
    if ((bits & 0x7fffffffu) > 0x7f800000u) return 0x7fffu;
    const std::uint32_t lower = bits & 0xffffu;
    std::uint32_t hi = bits >> 16;
    const std::uint32_t halfway = 0x8000u;
    const bool sign = (bits & 0x80000000u) != 0;
    switch (rnd) {
        case Rnd::kRn:
            if (lower > halfway || (lower == halfway && (hi & 1))) {
                hi = (bits + 0x8000u) >> 16;
            }
            break;
        case Rnd::kRz: break;
        case Rnd::kRm:
            if (sign && lower != 0) hi++;
            break;
        case Rnd::kRp:
            if (!sign && lower != 0) hi++;
            break;
        default: break;
    }
    return hi;
}

std::uint32_t f2f(std::uint32_t src_bits, int dstfmt, int srcfmt, Rnd rnd,
                  bool ftz, bool sat) {
    // Both 16-bit formats are passed in the low half after HSEL.  They
    // widen to binary32 exactly, with no intermediate precision loss.
    if (srcfmt == kFmtF16 && dstfmt == kFmtBf16) {
        const auto f = f16_to_f32(static_cast<std::uint16_t>(src_bits));
        return f32_to_bf16(f, rnd, ftz);
    }
    if (srcfmt == kFmtBf16 && dstfmt == kFmtF16) {
        const auto f = src_bits << 16;
        return f32_to_f16(f, rnd, ftz);
    }
    if (srcfmt == kFmtF32 && dstfmt == kFmtF32) {
        std::uint32_t r = ftz ? flush_f32(src_bits) : src_bits;
        return sat ? sat_f32(r) : r;
    }
    if (srcfmt == kFmtF32 && dstfmt == kFmtF64) {
        // f32 -> f64 exact.
        std::uint32_t s = ftz ? flush_f32(src_bits) : src_bits;
        std::uint64_t d = bits_of(static_cast<double>(float_of(s)));
        return static_cast<std::uint32_t>(d >> 32);
    }
    if (srcfmt == kFmtF32 && dstfmt == kFmtF16) {
        return f32_to_f16(src_bits, rnd, ftz);
    }
    if (srcfmt == kFmtF32 && dstfmt == kFmtBf16) {
        return f32_to_bf16(src_bits, rnd, ftz);
    }
    if (srcfmt == kFmtF16 && dstfmt == kFmtF32) {
        return f16_to_f32(static_cast<std::uint16_t>(src_bits & 0xffffu));
    }
    if (srcfmt == kFmtBf16 && dstfmt == kFmtF32) {
        // BF16 lives in the low 16 bits; F32 result zero-extends it
        // (verified: F2F.F32.BF16 0xBF80 -> 0xBF800000).  BF16 NaN/inf map
        // to the F32 NaN (canonical) / inf.
        const std::uint32_t bf = src_bits & 0xffffu;
        const std::uint32_t exp = (bf >> 7) & 0xff;
        if (exp == 0xff) {
            if (bf & 0x7f) return kCanonicalNan32;
            return (bf & 0x8000u) ? 0xff800000u : 0x7f800000u;
        }
        return bf << 16;
    }
    if (srcfmt == kFmtF16 && dstfmt == kFmtF16) return src_bits & 0xffffu;
    if (srcfmt == kFmtBf16 && dstfmt == kFmtBf16) {
        return src_bits & 0xffffu;
    }
    // Unsupported combination: return a canonical NaN.
    return 0x7fc00000u;
}

std::uint64_t f2f64(std::uint32_t src_bits, int dstfmt, int srcfmt, Rnd rnd,
                    bool ftz, bool sat) {
    (void)dstfmt;
    (void)rnd;
    // Used when dstfmt == F64.  f32->f64 exact; f16/bf16->f64 via f32.
    std::uint32_t f32 = src_bits;
    if (srcfmt == kFmtF16) {
        const auto half = static_cast<std::uint16_t>(src_bits);
        // Direct F16 -> F64 retains payload bits that a standalone
        // F16 -> F32 instruction would canonicalize.
        if ((half & 0x7fffu) > 0x7c00u)
            return sat ? 0 : widen_nan64(half, 16, 10);
        f32 = f16_to_f32(half);
    }
    if (srcfmt == kFmtBf16) f32 = src_bits << 16;
    if ((f32 & 0x7fffffffu) > kF32ExpMask)
        return sat ? 0 : widen_nan64(f32, 32, 23);
    if (ftz) f32 = flush_f32(f32);
    std::uint64_t out = bits_of(static_cast<double>(float_of(f32)));
    if (sat) out = sat_f64(out);
    return out;
}

namespace {

// The original public integer helpers use a combined floating/integer
// numbering scheme. Keep it at the boundary of those overloads.
IntFormat integer_code(int code) {
    switch (code) {
        case kFmtU32: return IntFormat::kU32;
        case kFmtS32: return IntFormat::kS32;
        case kFmtU16: return IntFormat::kU16;
        case kFmtS16: return IntFormat::kS16;
        case kFmtU8: return IntFormat::kU8;
        case kFmtS8: return IntFormat::kS8;
        default: return IntFormat::kU32;
    }
}

unsigned integer_width(IntFormat format) {
    return 8u << ((static_cast<unsigned>(format) >> 1) & 3);
}

}  // namespace

std::uint64_t i2f(std::uint64_t src, int dstfmt, IntFormat srcfmt, Rnd rnd) {
    // A uint64_t can lose information even in double. Round the original
    // integer significand once, including ties at the U64/S64 boundaries.
    using U = std::uint64_t;
    const unsigned width = integer_width(srcfmt);
    const U mask = ~U{0} >> (64 - width);
    const bool negative = (static_cast<unsigned>(srcfmt) & 1) &&
                          ((src >> (width - 1)) & 1);
    const U magnitude = (negative ? U{0} - src : src) & mask;
    if (!magnitude) return 0;

    const unsigned fraction = dstfmt == kFmtF16 ? 10 : dstfmt == kFmtBf16 ? 7 :
                              dstfmt == kFmtF64 ? 52 : 23;
    const unsigned exponent = dstfmt == kFmtF16 ? 5 : dstfmt == kFmtF64 ? 11 : 8;
    const unsigned bias = (1u << (exponent - 1)) - 1;
    const U sign = U{negative} << (fraction + exponent);
    unsigned exp = 63 - std::countl_zero(magnitude);
    U significand;
    if (exp <= fraction) {
        significand = magnitude << (fraction - exp);
    } else {
        const auto shift = exp - fraction;
        significand = magnitude >> shift;
        const U discarded = magnitude & ((U{1} << shift) - 1);
        const U half = U{1} << (shift - 1);
        const bool up = rnd == Rnd::kRn
            ? discarded > half || (discarded == half && (significand & 1))
            : discarded && rnd == (negative ? Rnd::kRm : Rnd::kRp);
        if (up) ++significand;
        if (significand == (U{2} << fraction)) {
            significand >>= 1;
            ++exp;
        }
    }
    if (exp > bias) {
        const U infinity = ((U{1} << exponent) - 1) << fraction;
        const bool infinite = rnd == Rnd::kRn || rnd == (negative ? Rnd::kRm : Rnd::kRp);
        return sign | (infinity - !infinite);
    }
    return sign | (U{exp + bias} << fraction) | (significand & ((U{1} << fraction) - 1));
}

std::uint64_t i2f(std::uint64_t src, int dstfmt, int srcfmt, Rnd rnd,
                  bool sat) {
    const auto result = i2f(src, dstfmt, integer_code(srcfmt), rnd);
    if (sat && dstfmt == kFmtF32) return sat_f32(static_cast<std::uint32_t>(result));
    if (sat && dstfmt == kFmtF64) return sat_f64(result);
    return result;
}

double round_integral(double value, Rnd rnd) {
    const auto bits = bits_of(value);
    if (nan64(bits)) return double_of(quiet64(bits));
    if (rnd == Rnd::kRm) return std::floor(value);
    if (rnd == Rnd::kRp) return std::ceil(value);
    if (rnd == Rnd::kRz) return std::trunc(value);
    const RoundingGuard guard(Rnd::kRn);
    return std::nearbyint(value);
}

std::uint64_t to_integer(double value, IntFormat dstfmt, Rnd rnd, bool ntz) {
    using U = std::uint64_t;
    const unsigned width = integer_width(dstfmt);
    const bool sign = static_cast<unsigned>(dstfmt) & 1;
    const auto high_bit = U{1} << (width - 1);
    const U mask = ~U{0} >> (64 - width);
    if (std::isnan(value)) return ntz ? 0 : high_bit;
    const auto rounded = round_integral(value, rnd);
    // Compare against an exact, exclusive power-of-two bound. UINT64_MAX
    // itself would round up to 2^64 as a double and make a cast unsafe.
    const double limit = std::ldexp(1., width - sign);
    if (rounded >= limit) return sign ? high_bit - 1 : mask;
    if (!sign) return rounded > 0 ? static_cast<U>(rounded) : 0;
    // S8 and S16 sign-extend the saturated result into the full 32-bit
    // register. The NaN sentinel above is instead zero-extended.
    const U result = rounded <= -limit ? U{0} - high_bit :
        static_cast<U>(static_cast<std::int64_t>(rounded));
    return width == 64 ? result : static_cast<std::uint32_t>(result);
}

std::uint64_t f2i(std::uint32_t src_bits, int dstfmt, int srcfmt, Rnd rnd,
                  bool ftz, bool ntz) {
    if (srcfmt == kFmtF16 || srcfmt == kFmtBf16)
        src_bits = f2f(src_bits, kFmtF32, srcfmt, Rnd::kRn, false, false);
    if (ftz) src_bits = flush_f32(src_bits);
    return to_integer(float_of(src_bits), integer_code(dstfmt), rnd, ntz);
}

// FP64 -> narrow float direct bit-pattern conversions (F64.F32 / F64.F16 /
// F64.BF16).  These round DIRECTLY from the FP64 sign/exponent/53-bit
// significand to the target precision — never through an FP32 intermediate
// (which would double-round).  `fmt` selects the target:
//   0 = FP16 (5-bit exp, 10-bit frac, bias 15, subnormal unit 2^-24)
//   1 = FP32 (8-bit exp, 23-bit frac, bias 127, subnormal unit 2^-149)
//   2 = BF16 (8-bit exp, 7-bit frac, bias 127, subnormal unit 2^-133)
// Returns the raw register pattern: FP32 in [31:0]; FP16/BF16 in [15:0].
std::uint32_t f64_down_round(std::uint64_t bits, Rnd rnd, int fmt,
                             bool ftz, bool sat) {
    const int frac_bits = (fmt == 0) ? 10 : (fmt == 2) ? 7 : 23;
    const int bias = (fmt == 0) ? 15 : 127;
    const int exp_bits = (fmt == 0) ? 5 : 8;
    const int max_exp = (1 << exp_bits) - 1;           // all-ones exp field
    const int max_norm = max_exp - 1;                  // largest normal
    const int sub_unit = 1 - bias - frac_bits;         // subnormal unit 2^..
    const bool negative = (bits >> 63) & 1;
    const int exp = static_cast<int>((bits >> 52) & 0x7FF);
    const std::uint64_t frac = bits & 0xFFFFFFFFFFFFFULL;

    auto sign_bit = [&]() -> std::uint32_t {
        // F32 keeps the sign at bit 31; F16/BF16 results live in bits [15:0]
        // with the sign at bit 15 (the high half stays zero).
        return negative ? (fmt == 1 ? 0x80000000u : 0x8000u) : 0;
    };
    // SAT finalize for a FINITE F32 target pattern: applied on every exit
    // (including zero, mantissa-carry and subnormal->smallest-normal paths,
    // which previously bypassed the clamp).  sm120 rules: +0 normalization
    // (-0 -> +0), >1 -> 1.0, negative -> +0.
    auto sat_final = [&](std::uint32_t out) -> std::uint32_t {
        if (!sat || fmt != 1) return out;
        return sat_f32(out);
    };
    auto overflow_result = [&]() -> std::uint32_t {
        // RN and away-from-sign overflow to inf; the opposite directed mode
        // saturates to max finite (65504 for FP16, 3.4e38 for FP32/BF16).
        // Under SAT (F32 only) any overflowed magnitude clamps: positive ->
        // 1.0, negative -> +0.
        if (sat && fmt == 1) return negative ? 0 : 0x3f800000u;
        const bool to_inf = (rnd == Rnd::kRn) ||
                            (rnd == Rnd::kRp && !negative) ||
                            (rnd == Rnd::kRm && negative);
        std::uint32_t inf = sign_bit() |
                            (static_cast<std::uint32_t>(max_exp) << frac_bits);
        std::uint32_t maxf = sign_bit() |
                             (static_cast<std::uint32_t>(max_norm) << frac_bits) |
                             ((1u << frac_bits) - 1);
        return to_inf ? inf : maxf;
    };

    if (exp == 0x7FF) {  // inf / nan
        if (frac != 0) {
            // All three widths retain the sign and the top bits of the
            // FP64 payload, setting the quiet bit even after truncation.
            if (sat && fmt == 1) return 0;
            return sign_bit() |
                   (static_cast<std::uint32_t>(max_exp) << frac_bits) |
                   (static_cast<std::uint32_t>(frac >> (52 - frac_bits))) |
                   (1u << (frac_bits - 1));
        }
        // Inf under SAT clamps: +inf -> 1.0, -inf -> +0 (sm120 verified).
        if (sat && fmt == 1) return negative ? 0 : 0x3f800000u;
        return sign_bit() | (static_cast<std::uint32_t>(max_exp) << frac_bits);
    }
    if (exp == 0 && frac == 0) return sat_final(sign_bit());  // +/-0 (SAT -> +0)

    // Normalize: subnormal f64 -> E=1, M=frac; normal -> E=exp, M=(1<<52)|frac.
    const std::uint64_t M = exp ? ((1ULL << 52) | frac) : frac;
    const int E = exp ? exp : 1;
    // value = M * 2^(E-1075).  Target normal exponent field ef = E-1023+bias.
    const int ef = E - 1023 + bias;

    // Directed-rounding carry from the discarded low bits.
    auto carry = [&](std::uint64_t rem, int shift, std::uint64_t m) -> bool {
        if (rnd == Rnd::kRn) {
            // For shift >= 64 the halfway value 2^(shift-1) exceeds the
            // 53-bit significand, so rem (<= 2^53-1) can never reach it and
            // there is no round-up (avoids 1ULL<<N UB for N >= 64).
            if (shift <= 0) return false;
            if (shift >= 64) return false;
            const std::uint64_t half = 1ULL << (shift - 1);
            return rem > half || (rem == half && (m & 1));
        }
        if (rnd == Rnd::kRz) return false;
        if (rnd == Rnd::kRm) return negative && rem != 0;
        return !negative && rem != 0;  // kRp
    };

    if (ef >= max_exp) return overflow_result();  // >= 2^(max_norm+1-bias)

    if (ef >= 1) {  // normal: keep (frac_bits+1) bits out of 53
        const int shift = 52 - frac_bits;
        std::uint64_t m = M >> shift;
        const std::uint64_t rem = M & ((1ULL << shift) - 1);
        if (carry(rem, shift, m)) {
            ++m;
            if (m == (1ULL << (frac_bits + 1))) {  // mantissa carry -> exp bump
                if (ef + 1 >= max_exp) return sat_final(overflow_result());
                return sat_final(sign_bit() |
                                 (static_cast<std::uint32_t>(ef + 1) << frac_bits));
            }
        }
        std::uint32_t out = sign_bit() |
                            (static_cast<std::uint32_t>(ef) << frac_bits) |
                            static_cast<std::uint32_t>(m & ((1u << frac_bits) - 1));
        return sat_final(out);
    }

    // Subnormal / zero: m = value / 2^sub_unit, where
    //   value = M * 2^(E-1075)  and  sub_unit = 1-bias-frac_bits.
    // So m = M * 2^(E-1075 - sub_unit); the integer part drops
    // m_shift = 1075 + sub_unit - E bits of M.
    const int m_shift = 1075 + sub_unit - E;
    std::uint64_t m;
    std::uint64_t rem;
    if (m_shift >= 53) {
        m = 0;
        rem = M;
    } else if (m_shift > 0) {
        m = M >> m_shift;
        rem = M & ((1ULL << m_shift) - 1);
    } else {  // m_shift <= 0 (value is an exact small multiple of the unit)
        m = M << (-m_shift);
        rem = 0;
    }
    if (carry(rem, m_shift > 0 ? m_shift : 0, m)) ++m;
    if (m >= (1ULL << frac_bits)) {
        // rounds up to the smallest normal (exp field 1, frac 0)
        return sat_final(sign_bit() | (1u << frac_bits));
    }
    std::uint32_t out = sign_bit() |
                        static_cast<std::uint32_t>(m & ((1u << frac_bits) - 1));
    // FTZ: a subnormal/zero target result flushes; RN/RP/RZ -> +0, RM keeps
    // the sign (sm120 rule).  F16/BF16 keep the sign at bit 15.
    if (ftz && (out & (static_cast<std::uint32_t>(max_exp) << frac_bits)) == 0) {
        out = (rnd == Rnd::kRm) ? (out & (fmt == 1 ? 0x80000000u : 0x8000u)) : 0;
    }
    return sat_final(out);
}

std::uint32_t f64_to_f32(std::uint64_t bits, Rnd rnd, bool ftz, bool sat) {
    return f64_down_round(bits, rnd, 1, ftz, sat);
}

std::uint32_t f64_to_f16(std::uint64_t bits, Rnd rnd, bool ftz, bool sat) {
    return f64_down_round(bits, rnd, 0, ftz, sat);
}

std::uint32_t f64_to_bf16(std::uint64_t bits, Rnd rnd, bool ftz, bool sat) {
    return f64_down_round(bits, rnd, 2, ftz, sat);
}

}  // namespace semu::fp
