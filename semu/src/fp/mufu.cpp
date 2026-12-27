// Portable integer implementation of the bare MUFU data path.
// Adapted from SFU-Sim by its contributors (MIT). See the pinned release,
// arithmetic reference and license in ../../third_party/sfu_sim/.
#include "mufu.hpp"

#include <array>
#include <bit>
#include <cstddef>

#include <semu/fp/fp.hpp>
#include "../../third_party/sfu_sim/coefficients.hpp"

namespace semu::fp {
namespace {

namespace tables = mufu_tables;
using U32 = std::uint32_t;
using U64 = std::uint64_t;
using I64 = std::int64_t;
constexpr U32 sign = 0x80000000;
constexpr U32 one = 0x3f800000;
constexpr U32 infinity = 0x7f800000;
constexpr U32 fraction_mask = (1u << 23) - 1;
constexpr U32 residual_mask = (1u << 17) - 1;

// The quadratic term uses a truncated multiplier. Drop partial products
// in columns 0..13 *before* addition, then drop the guard column. A full
// multiply followed by one shift gives different carries. Cache all 15-bit
// arguments on first use, including when the first launch has many workers.
U32 square(U32 x) {
    static const auto squares = [] {
        std::array<std::uint16_t, 32768> result{};
        for (U32 i = 0; i < result.size(); ++i) {
            U32 sum = 0;
            for (auto bits = i; bits; bits &= bits - 1)
                sum += (i << std::countr_zero(bits)) & ~0x3fffu;
            result[i] = static_cast<std::uint16_t>(sum >> 15);
        }
        return result;
    }();
    return squares[x];
}

// Six segment bits and a 17-bit residual. RCP uses seven and sixteen.
template<unsigned width = 17, int curvature = 1, std::size_t N>
I64 polynomial(const tables::Segment (&segments)[N], U32 fraction) {
    static_assert(N == (1u << (23 - width)));
    const auto& s = segments[fraction >> width];
    const I64 x = fraction & ((1u << width) - 1);
    const I64 xx = square(static_cast<U32>(x) >> (width - 15));
    return s.constant + s.linear * x + curvature * s.quadratic * xx;
}

// Normalize a positive fixed-point magnitude, chopping excess mantissa
// bits. All nonzero inputs from the three callers fit a normal binary32.
U32 normalize(U64 value, int fractional_bits) {
    if (!value) return 0;
    const int top = 63 - std::countl_zero(value);
    const U32 exponent = 127 + top - fractional_bits;
    const auto significand = top >= 23 ? value >> (top - 23) : value << (23 - top);
    return (exponent << 23) | (static_cast<U32>(significand) & fraction_mask);
}

// Low word of the unsigned fixed-point magnitude. The trigonometric
// functions need only the low 25 bits, even for large turn counts.
U32 fixed(U32 bits, int exponent, int places) {
    const int shift = exponent + places - 23;
    if (shift < -23) return 0;
    const U32 m = (1u << 23) | (bits & fraction_mask);
    return shift >= 0 ? m << shift : m >> -shift;
}

U32 trig(U32 bits, bool cosine) {
    if ((bits & ~sign) >= infinity) return kCanonicalNan32;
    const int e = static_cast<int>((bits >> 23) & 255) - 127;
    // Argument in turns. With e >= 23 it is always an integer. Mirroring
    // an odd quadrant uses a one's complement on the whole 23-bit offset.
    const U32 phase = e < 23 ? (fixed(bits, e, 25) & 0x1ffffffu) : 0;
    const unsigned quadrant = (phase >> 23) + static_cast<unsigned>(cosine);
    const U32 offset = ((quadrant & 1) ? ~phase : phase) & fraction_mask;
    const U32 polarity = ((quadrant & 2) << 30) ^ (cosine ? 0u : bits & sign);
    const auto value = polynomial(tables::sine, offset);
    return polarity | (value > 0 ? normalize(value, 37) : 0);
}

U32 exponential(U32 bits) {
    if ((bits & ~sign) > infinity) return kCanonicalNan32;
    const int e = static_cast<int>((bits >> 23) & 255) - 127;
    if (e >= 7) return bits & sign ? 0 : infinity;
    const U32 magnitude = fixed(bits, e, 23);
    U32 fraction = magnitude & fraction_mask;
    int whole = magnitude >> 23;
    if (bits & sign) {
        whole = -whole;
        if (fraction) {
            --whole;
            fraction ^= fraction_mask;
        }
    }
    if (whole < -126) return 0;
    const U32 mantissa = polynomial(tables::exponential, fraction) >> 15;
    return (static_cast<U32>(whole + 127) << 23) | (mantissa & fraction_mask);
}

U32 logarithm(U32 bits) {
    if (!(bits & infinity)) return sign | infinity;
    if (bits == infinity) return infinity;
    if (bits > infinity) return kCanonicalNan32;
    if (bits == one) return 0;
    const int e = static_cast<int>(bits >> 23) - 127;
    const auto f = polynomial<17, -2>(tables::logarithm, bits & fraction_mask);
    const I64 value = e * (I64{1} << 38) + f;
    if (value >= 0) return normalize(value, 38);
    // Negative log results use a complemented magnitude with two low bits
    // dropped. This includes exact powers of two strictly below one.
    return sign | normalize(~static_cast<U64>(value) & ~U64{3}, 38);
}

U32 hyperbolic(U32 bits) {
    const U32 magnitude = bits & ~sign;
    if (magnitude > infinity) return kCanonicalNan32;
    if (magnitude >= 0x41000000) return (bits & sign) | one;
    if (magnitude <= 0x3b800000) return bits;  // includes subnormal inputs
    // The table approximates x - tanh(x), in eleven exponent bands.
    const unsigned band = (magnitude >> 23) - 119;
    const auto& b = tables::tanh_bands[band];
    const U32 m = (magnitude & fraction_mask) >> b.discard;
    const auto& s = tables::tanh_residual[b.start + (m >> 17)];
    const U64 x = m & residual_mask;
    const U64 curve = s.linear * x + U64{4} * s.quadratic * square(x >> 2);
    const U64 correction = s.constant + ((curve + residual_mask) >> 17);
    const U64 input = (U64{1} << (band + 24)) + (U64{m} << (band + b.discard + 1));
    return (bits & sign) | normalize(input - (correction << b.scale), 32);
}

template<unsigned width>
U32 roots(MufuOp op, U32 bits) {
    // The 64H forms consume the high word of a binary64. Use the same
    // normalized 23-bit polynomial input but keep the wider exponent.
    static_assert(width == 20 || width == 23);
    constexpr int bias = (1 << (30 - width)) - 1;
    constexpr U32 inf = (2u * bias + 1) << width;
    const bool reciprocal = op == MufuOp::Reciprocal || op == MufuOp::Reciprocal64H;
    const bool sqrt = op == MufuOp::Sqrt;
    const U32 magnitude = bits & ~sign;
    if (magnitude < (1u << width)) return (bits & sign) | (sqrt ? 0 : inf);
    if (magnitude > inf || (!reciprocal && (bits & sign))) return kCanonicalNan32;
    if (magnitude == inf) return (bits & sign) | (sqrt ? inf : 0);
    const int e = static_cast<int>(magnitude >> width) - bias;
    const bool odd = (e & 1) != 0;
    const U32 fraction = (bits << (23 - width)) & fraction_mask;
    int exponent;
    U32 mantissa;
    if (reciprocal) {
        exponent = -e - 1;
        mantissa = polynomial<16>(tables::reciprocal, fraction) >> 15;
    } else if (sqrt) {
        exponent = e >> 1;
        mantissa = polynomial(odd ? tables::sqrt_odd : tables::sqrt_even, fraction) >> 17;
    } else {
        exponent = -(e >> 1) - 1;
        mantissa = !odd && !fraction ? 1u << 24 :
            polynomial(odd ? tables::rsqrt_odd : tables::rsqrt_even, fraction) >> 16;
    }
    // Every segment result lies in [2^23, 2^24]. The upper endpoint
    // carries into the exponent, including exact reciprocal powers.
    exponent += bias + static_cast<int>(mantissa >> 24);
    if (exponent <= 0) return bits & sign;
    return (bits & sign) | (static_cast<U32>(exponent) << width) |
           ((mantissa & fraction_mask) >> (23 - width));
}

U32 evaluate(MufuOp op, U32 bits) {
    switch (op) {
        case MufuOp::Cos: return trig(bits, true);
        case MufuOp::Sin: return trig(bits, false);
        case MufuOp::Exp2: return exponential(bits);
        case MufuOp::Log2: return logarithm(bits);
        case MufuOp::Reciprocal: case MufuOp::Rsqrt: case MufuOp::Sqrt:
            return roots<23>(op, bits);
        case MufuOp::Reciprocal64H: case MufuOp::Rsqrt64H:
            return roots<20>(op, bits);
        case MufuOp::Tanh: return hyperbolic(bits);
    }
    return kCanonicalNan32;
}

}  // namespace

std::uint32_t mufu(MufuOp op, std::uint32_t bits, MufuFormat format) {
    if (format == MufuFormat::F32) return evaluate(op, bits);
    const auto arg = format == MufuFormat::F16 ?
        f16_to_f32(static_cast<std::uint16_t>(bits)) : bits << 16;
    const U32 result = evaluate(op, arg);
    // Native narrow forms discard low significand bits. A finite result
    // with an overflowing F16 exponent still produces infinity.
    if (result == kCanonicalNan32) return 0x7fff;
    if (format == MufuFormat::BF16) return result >> 16;
    if ((result & ~sign) >= 0x47800000) return ((result >> 16) & 0x8000) | 0x7c00;
    return f32_to_f16(result, Rnd::kRz, false);
}

}  // namespace semu::fp
