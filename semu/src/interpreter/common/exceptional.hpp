#pragma once

#include <cstdint>

namespace semu {

// Compare IEEE fields directly. Subnormal detection must be independent
// of the CPU's current denormal mode. NaN and infinities also fall back.
inline bool exceptional_f32(std::uint32_t bits) {
    bits &= 0x7fffffffu;
    return bits >= 0x7f800000u || (bits != 0 && bits < 0x00800000u);
}

inline bool exceptional_f64(std::uint64_t bits) {
    bits &= 0x7fffffffffffffffull;
    return bits >= 0x7ff0000000000000ull || (bits != 0 && bits < 0x0010000000000000ull);
}

inline bool exceptional_f2f(int format, std::uint32_t lo, std::uint32_t hi) {
    if (format == 2) return exceptional_f64((std::uint64_t{hi} << 32) | lo);
    if (format == 1) return exceptional_f32(lo);
    // F16 and BF16 sources and results occupy only the low halfword.
    const unsigned exponent = format == 0 ? 0x7c00u : 0x7f80u;
    const auto value = lo & 0x7fffu;
    return value >= exponent || (value != 0 && (value & exponent) == 0);
}

}  // namespace semu
