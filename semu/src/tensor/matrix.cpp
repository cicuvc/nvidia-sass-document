#include <semu/tensor/matrix.hpp>

#include <algorithm>
#include <bit>
#include <cmath>
#include <limits>

#include <semu/fp/fp.hpp>

namespace semu::tensor {
namespace {

constexpr std::uint32_t kNaN = 0x7fffffff;

float as_float(std::uint32_t v, Format fmt) {
    switch (fmt) {
        case Format::kF16: return std::bit_cast<float>(fp::f16_to_f32(v));
        case Format::kBf16: return std::bit_cast<float>(v << 16);
        case Format::kTf32: return std::bit_cast<float>(v & 0xffffe000u);
        default: break;
    }
    return 0;  // Only the native 16/32-bit inputs use this path.
}

bool native(Format f) {
    return f == Format::kF16 || f == Format::kBf16 || f == Format::kTf32;
}

float fast_dot(const Vector& a, const Vector& b, unsigned count,
               Format af, Format bf) {
    // Independent partial sums permit vectorization without fast-math.
    float partial[8]{};
    for (unsigned k = 0; k < count; ++k)
        partial[k % 8] += as_float(a[k], af) * as_float(b[k], bf);
    float sum = 0;
    for (float x : partial) sum += x;
    return sum;
}

std::int32_t int8(std::uint32_t value, bool sign) {
    return sign ? static_cast<std::int8_t>(value) : static_cast<std::uint8_t>(value);
}

std::uint32_t integer_dot(const Product& p, const Vector& a, const Vector& b,
                          std::uint32_t c) {
    std::int64_t sum = static_cast<std::int32_t>(c);
    for (unsigned k = 0; k < p.count; ++k)
        sum += int8(a[k], p.signed_a) * int8(b[k], p.signed_b);
    if (p.saturate)
        sum = std::clamp<std::int64_t>(sum, INT32_MIN, INT32_MAX);
    return static_cast<std::uint32_t>(sum);
}

float ue4m3(std::uint8_t x) {
    x &= 0x7f;
    if (x == 0x7f) return std::numeric_limits<float>::quiet_NaN();
    const int exp = x >> 3;
    return std::ldexp(float((x & 7) + (exp ? 8 : 0)), (exp ? exp : 1) - 10);
}

float fp4(std::uint32_t bits) {
    constexpr float values[] = {0, .5f, 1, 1.5f, 2, 3, 4, 6};
    const float x = values[bits & 7];
    return (bits & 8) ? -x : x;
}

std::uint32_t fp4_dot(const Product& p, const Vector& a, const Vector& b,
                      std::uint32_t c, std::uint32_t sa, std::uint32_t sb) {
    const unsigned groups = p.count / p.block;
    if (p.scaling == Scaling::kUE4M3) {
        float d = std::bit_cast<float>(c);
        for (unsigned i = 0; i < groups; ++i) {
            float sum = 0;
            for (unsigned k = i * p.block; k < (i + 1) * p.block; ++k)
                sum += fp4(a[k]) * fp4(b[k]);
            if (p.negate_a != p.negate_b) sum = -sum;
            d += sum * ue4m3(sa >> (8 * i)) * ue4m3(sb >> (8 * i));
        }
        return std::isnan(d) ? kNaN : std::bit_cast<std::uint32_t>(d);
    }
    std::uint8_t va[64], vb[64];
    std::int8_t ea[4]{}, eb[4]{};
    for (unsigned i = 0; i < p.count; ++i) {
        va[i] = static_cast<std::uint8_t>(a[i] ^ (p.negate_a != p.negate_b ? 8 : 0));
        vb[i] = static_cast<std::uint8_t>(b[i]);
    }
    for (unsigned i = 0; i < groups; ++i) {
        ea[i] = e8m0_exp(sa >> (8 * i));
        eb[i] = e8m0_exp(sb >> (8 * i));
    }
    return gdfs(c, va, vb, p.count, ea, eb, groups);
}

}  // namespace

Format qmma_format(unsigned value) {
    // See tools/decode_qmma.py. Its bit order [78,83:82] is a rotation
    // of the ISA field [83:82,78], so the extracted value 1 is E5M2.
    constexpr Format formats[] = {
        Format::kFp8E4M3, Format::kFp8E5M2, Format::kFp8E3M4,
        Format::kFp8E3M2, Format::kFp8E2M3, Format::kFp8E2M1};
    return value < std::size(formats) ? formats[value] : formats[0];
}

SharedLayout::SharedLayout(std::uint64_t d)
    : base((d & 0x3fff) << 4), leading(((d >> 16) & 0x3fff) << 4),
      stride(((d >> 32) & 0x3fff) << 4), phase(((d >> 49) & 7) << 7),
      width(std::array{16u, 128u, 128u, 0u, 64u, 0u, 32u, 0u}[d >> 61]),
      atom((d >> 61) == 1 ? 32 : 16) {}

std::uint32_t SharedLayout::address(unsigned row, unsigned byte, bool transposed) const {
    // PTX ISA §9.7.17.5.1.2.1.3. For MN-major interleaved data, the
    // leading and stride offsets exchange their roles. For K-major
    // swizzled data only the stride offset is used.
    if (width == 16) {
        const auto rows = transposed ? leading : stride;
        const auto cols = transposed ? stride : leading;
        return base + row / 8 * rows + row % 8 * 16 + byte / 16 * cols + byte % 16;
    }
    if (!valid()) return UINT32_MAX;
    const auto x = transposed ? byte / width * leading + byte % width : byte;
    const auto linear = base + row / 8 * stride + row % 8 * width + x;
    return linear ^ (((linear - phase) / 128 * atom) & (width - atom));
}

std::uint32_t Product::dot(const Vector& av, const Vector& bv, std::uint32_t acc,
                           std::uint32_t sa, std::uint32_t sb) const {
    if (count > av.size() || bits == 0 || bits > 32) return kNaN;
    if (arithmetic == Arithmetic::kInteger) return integer_dot(*this, av, bv, acc);
    if (arithmetic == Arithmetic::kBinary) {
        for (unsigned k = 0; k < count; ++k) acc += std::popcount(av[k] & bv[k]);
        return acc;
    }
    if (bits == 4) {
        if (block != 16 && block != 32) return kNaN;
        return fp4_dot(*this, av, bv, acc, sa, sb);
    }
    int exponent = 0;
    if (scaling == Scaling::kE8M0) {
        if ((sa & 255) == 255 || (sb & 255) == 255) return kNaN;
        exponent = e8m0_exp(sa) + e8m0_exp(sb);
    }
    if (arithmetic == Arithmetic::kSignedFixed) {
        auto sum = integer_dot(*this, av, bv, 0);
        const auto value = std::ldexp(static_cast<float>(static_cast<std::int32_t>(sum)),
                                      exponent - 12);
        return fp::fadd(acc, std::bit_cast<std::uint32_t>(value), fp::Rnd::kRn, false, false);
    }

    std::uint32_t d = half_output ? fp::f16_to_f32(acc) : acc;
    if (fast && native(a) && native(b)) {
        float sum = fast_dot(av, bv, count, a, b);
        if (negate_a != negate_b) sum = -sum;
        d = std::bit_cast<std::uint32_t>(std::bit_cast<float>(d) + std::ldexp(sum, exponent));
    } else if (negate_a != negate_b) {
        Vector neg{};
        const unsigned sign_bit = a == Format::kFp8E2M1 || a == Format::kFp8E3M2 ||
                                  a == Format::kFp8E2M3 ? 5 : bits - 1;
        for (unsigned i = 0; i < count; ++i) neg[i] = av[i] ^ (1u << sign_bit);
        d = fda_mixed(d, neg.data(), bv.data(), count, a, b, exponent);
    } else {
        d = fda_mixed(d, av.data(), bv.data(), count, a, b, exponent);
    }
    return half_output ? fp::f32_to_f16(d, fp::Rnd::kRn, false) : d;
}

}  // namespace semu::tensor
