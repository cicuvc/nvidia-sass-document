#include <semu/tensor/matrix.hpp>

#include <bit>

#include <semu/fp/fp.hpp>

#include "fda.hpp"
#include "matrix_integer.hpp"

namespace semu::tensor {
namespace {

constexpr std::uint32_t kNaN = 0x7fffffff;

std::uint32_t fp4_dot(const Product& p, const Vector& a, const Vector& b,
                      std::uint32_t c, std::uint32_t sa, std::uint32_t sb) {
    const unsigned groups = p.count / p.block;
    if (p.scaling == Scaling::kUE4M3) {
        if (p.block != 16) return kNaN;
        return gdfs_ue4m3(c, a.data(), b.data(), p.count, sa, sb,
                          p.negate_a != p.negate_b);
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
    // PTX ISA 9.5 Tables 62 and 67. A TF32 MN-major 128B
    // swizzle uses four 32B atoms per line. Its K tile spans four
    // rows, and the next tile may be separated by a nontrivial SBO.
    const unsigned tile_rows = atom == 32 ? 4 : 8;
    const auto linear = base + row / tile_rows * stride + row % tile_rows * width + x;
    return linear ^ (((linear - phase) / 128 * atom) & (width - atom));
}

std::uint32_t Product::dot(const Vector& av, const Vector& bv, std::uint32_t acc,
                           std::uint32_t sa, std::uint32_t sb) const {
    if (count > av.size() || bits == 0 || bits > 32) return kNaN;
    if (arithmetic == Arithmetic::kInteger || arithmetic == Arithmetic::kSignedFixed) {
        std::int32_t sum = 0;
        for (unsigned k = 0; k < count; ++k)
            sum += detail::byte_value(av[k], signed_a) * detail::byte_value(bv[k], signed_b);
        return detail::finish_integer(*this, sum, acc, sa, sb);
    }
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
    const auto accumulate = [&](const Vector& x) {
        if (half_output)
            return detail::fda_half(fp::f16_to_f32(acc), x.data(), bv.data(), count,
                                    a, b, exponent);
        return fda_mixed(acc, x.data(), bv.data(), count, a, b, exponent);
    };
    if (negate_a != negate_b) {
        Vector neg{};
        const unsigned sign_bit = a == Format::kFp8E2M1 || a == Format::kFp8E3M2 ||
                                  a == Format::kFp8E2M3 ? 5 : bits - 1;
        for (unsigned i = 0; i < count; ++i) neg[i] = av[i] ^ (1u << sign_bit);
        return accumulate(neg);
    }
    return accumulate(av);
}

}  // namespace semu::tensor
