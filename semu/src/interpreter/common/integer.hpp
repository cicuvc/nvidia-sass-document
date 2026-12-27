#pragma once

#include "integer_bits.hpp"
#include "operands.hpp"

namespace semu {

// Integer instructions use the same ALU across register and uniform forms.
// Each issue only resolves relevant roles. The fast backend can lower any
// supported subset of these instructions to a vector block.
Status execute_integer(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                       MemoryService& memory);
Status execute_bits(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                    MemoryService& memory);
Status execute_register_permute(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                                MemoryService& memory);
Status execute_vector_int(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                          MemoryService& memory);

namespace alu {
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

}  // namespace alu
}  // namespace semu
