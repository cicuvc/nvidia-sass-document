#pragma once

#include <cstdint>

namespace semu::alu {

using Word = std::uint32_t;
using Double = std::uint64_t;
using SWord = std::int32_t;
using SDouble = std::int64_t;

// Bit n is selected by (A[n] << 2) | (B[n] << 1) | C[n]. Apply the
// three mux layers to 32 bit positions in parallel.
constexpr Word lut3(Word a, Word b, Word c, unsigned table) {
    auto pair = [c, table](unsigned start) {
        const auto lo = 0u - ((table >> start) & 1u);
        const auto hi = 0u - ((table >> (start + 1)) & 1u);
        return (lo & ~c) | (hi & c);
    };
    return (~a & ((~b & pair(0)) | (b & pair(2)))) |
           (a & ((~b & pair(4)) | (b & pair(6))));
}

constexpr Word low_mask(unsigned width) {
    return width >= 32 ? 0xffffffffu : (1u << width) - 1;
}

constexpr SWord sign_extend(Word bits, unsigned width) {
    if (!width) return 0;
    if (width >= 32) return static_cast<SWord>(bits);
    const auto sign = 1u << (width - 1);
    return static_cast<SWord>(((bits & low_mask(width)) ^ sign) - sign);
}

constexpr Word sgxt(Word value, Word length, bool sign, bool wrap) {
    const auto width = wrap ? length & 31 : length;
    return sign ? static_cast<Word>(sign_extend(value, width)) : value & low_mask(width);
}

}  // namespace semu::alu
