#pragma once

#include "operands.hpp"

namespace semu {

// Integer instructions use the same ALU across register and uniform forms.
// Each issue only resolves relevant roles. The fast backend can lower any
// supported subset of these instructions to a vector block.
Status execute_integer(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                       MemoryService& memory);
Status execute_bits(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                    MemoryService& memory);
Status execute_vector_int(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                          MemoryService& memory);

namespace alu {
using Word = std::uint32_t;
using Double = std::uint64_t;
using SWord = std::int32_t;
using SDouble = std::int64_t;
using Value = Operands::Value;

inline bool combine(unsigned op, bool a, bool b) {
    switch (op) {
        case 0: return a && b;
        case 1: return a || b;
        case 2: return a != b;
        default: return false;
    }
}

template<typename T>
constexpr T modified(T value, Value v) {
    if (Operands::invert(v)) return ~value;
    if (Operands::negate(v)) return T{0} - value;
    return value;
}

// Bit n is selected by (A[n] << 2) | (B[n] << 1) | C[n]. Apply the
// three mux layers to 32 bit positions in parallel.
inline Word lut3(Word a, Word b, Word c, unsigned table) {
    auto pair = [c, table](unsigned start) {
        const auto lo = 0u - ((table >> start) & 1u);
        const auto hi = 0u - ((table >> (start + 1)) & 1u);
        return (lo & ~c) | (hi & c);
    };
    return (~a & ((~b & pair(0)) | (b & pair(2)))) |
           (a & ((~b & pair(4)) | (b & pair(6))));
}

inline Word low_mask(unsigned width) {
    return width >= 32 ? 0xffffffffu : (1u << width) - 1;
}

inline SWord sign_extend(Word bits, unsigned width) {
    if (!width) return 0;
    if (width >= 32) return static_cast<SWord>(bits);
    const auto sign = 1u << (width - 1);
    return static_cast<SWord>(((bits & low_mask(width)) ^ sign) - sign);
}
}  // namespace alu
}  // namespace semu
