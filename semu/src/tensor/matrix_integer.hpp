#pragma once

#include <algorithm>
#include <cstdint>

#include <semu/tensor/matrix.hpp>

namespace semu::tensor::detail {

inline std::int32_t byte_value(std::uint32_t value, bool sign) {
    return sign ? static_cast<std::int8_t>(value) : static_cast<std::uint8_t>(value);
}

// The largest byte dot is 64 * 255 * 255 and fits in int32. Add C just
// once using wider arithmetic, then saturate or wrap. For MXQMMA only
// the dot is integer; C is an FP32 encoding and E8M0 applies to the dot.
inline std::uint32_t finish_integer(const Product& p, std::int32_t dot, std::uint32_t c,
                                    std::uint32_t scale_a, std::uint32_t scale_b) {
    if (p.arithmetic == Arithmetic::kSignedFixed) {
        int exponent = 0;
        if (p.scaling == Scaling::kE8M0) {
            if ((scale_a & 255) == 255 || (scale_b & 255) == 255) return 0x7fffffffu;
            exponent = e8m0_exp(scale_a) + e8m0_exp(scale_b);
        }
        return s2_6_accumulate(c, dot, exponent);
    }
    if (!p.saturate) return c + static_cast<std::uint32_t>(dot);
    const std::int64_t sum = std::int64_t{dot} + static_cast<std::int32_t>(c);
    return static_cast<std::uint32_t>(std::clamp<std::int64_t>(sum, INT32_MIN, INT32_MAX));
}

}  // namespace semu::tensor::detail
