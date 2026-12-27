#pragma once

#include <semu/tensor/tensor.hpp>

namespace semu::tensor::detail {

inline constexpr int kFdaFractionBits = 25;

// Round the aligned integer times 2^power toward zero. The leading
// bit is already included in the subnormal fraction. Values smaller
// than 2^-149 return positive zero, including negative underflow.
template<class Unsigned>
std::uint32_t pack_fp32(Unsigned mag, int bits, bool negative, int power) {
    if (!mag) return 0;
    const int exponent = power + bits - 1;
    const std::uint32_t sign = negative ? 0x80000000u : 0;
    if (exponent >= 128) return sign | 0x7f800000u;
    if (exponent < -149) return 0;
    if (exponent < -126) {
        const int shift = power + 149;
        const auto tail = shift >= 0 ? mag << shift : mag >> -shift;
        return sign | static_cast<std::uint32_t>(tail);
    }
    const auto normalized = bits >= 24 ? mag >> (bits - 24) : mag << (24 - bits);
    return sign | (static_cast<std::uint32_t>(exponent + 127) << 23) |
           (static_cast<std::uint32_t>(normalized) & 0x7fffffu);
}

// C is the exact FP32 widening of an FP16 accumulator. Round the final
// fixed-point sum once to binary16, with no intermediate FP32 rounding.
std::uint32_t fda_half(std::uint32_t c, const std::uint32_t* a, const std::uint32_t* b,
                       std::size_t k, Format format_a, Format format_b, int scale_exp);

}  // namespace semu::tensor::detail
