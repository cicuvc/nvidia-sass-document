#pragma once

#include <cstdint>

namespace semu::bulk {

// The descriptor's NAN_REQUEST_ZERO_FMA fill is repeated at 16-bit
// granularity for every floating type. HFMA2.OOB tests either sign.
inline constexpr std::uint32_t kOobHalf = 0x7ff7u;
inline constexpr std::uint32_t kOobWord = kOobHalf | (kOobHalf << 16);

constexpr bool is_oob_half(std::uint32_t bits) {
    return (bits & 0x7fffu) == kOobHalf;
}

// GB202 UTMALDG converts in-bounds TFLOAT32 elements to nearest-even. Both
// descriptor variants preserve a rounded subnormal. Keep the raw sign bit
// for zero and infinity, and canonicalize NaNs before dropping low bits.
constexpr std::uint32_t tf32_load(std::uint32_t x) {
    if ((x & 0x7fffffffu) > 0x7f800000u) return 0x7fffe000u;
    return (x + 0xfffu + ((x >> 13) & 1u)) & 0xffffe000u;
}

}  // namespace semu::bulk
