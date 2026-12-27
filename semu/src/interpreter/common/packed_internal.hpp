#pragma once

#include <bit>
#include <cstdint>
#include <cmath>
#include <limits>

#include <semu/fp/fp.hpp>
#include "operands.hpp"

namespace semu::packed {
using M = isa::Mnemonic;
using Value = Operands::Value;
using U32 = std::uint32_t;
using U64 = std::uint64_t;

// Source slots are logical A/B/C even when the immediate shares the physical
// B field with a uniform operand or a Hopper constant-bank address.
struct Sources {
    explicit Sources(const Operands& ops)
        : d(ops.find({"Rd", "URd"})), a(ops.find({"Ra", "URa", "Sa"})),
          b(ops.find({"Rb", "URb", "Sb"})), c(ops.find({"Rc", "URc", "Sc"})) {}

    Value d, a, b, c;
};

template <class Fn>
inline void for_lanes(U32 mask, Value dest, Fn fn) {
    // A uniform instruction executes once, including when URd aliases a source.
    if (Operands::uniform(dest)) mask &= -mask;
    for (; mask; mask &= mask - 1) fn(std::countr_zero(mask));
}

inline U32 apply_sign(U32 bits, Value src, U32 sign_bit) {
    if (src && (src->flags & 2)) bits &= ~sign_bit;
    if (src && (src->flags & 1)) bits ^= sign_bit;
    return bits;
}

inline U32 widen_half(U32 h, bool bf16) {
    return bf16 ? h << 16 : fp::f16_to_f32(static_cast<std::uint16_t>(h));
}

inline U32 flush_half(U32 h, bool bf16) {
    return h & (bf16 ? 0x7f80u : 0x7c00u) ? h : (h & 0x8000u);
}

// The product of two binary16 or bfloat16 numbers is exact in binary64.
// A tiny addend can still break a tie at the final precision. Recover the
// residual via FastTwoSum and retain a sticky bit via round-to-odd. This
// also handles cancellation and exponents outside the binary32 range.
inline double fused_sum(double product, double addend) {
    const double sum = product + addend;
    if (!std::isfinite(sum) || (std::bit_cast<U64>(sum) & 1u)) return sum;
    const double residual = std::abs(product) >= std::abs(addend)
        ? addend - (sum - product) : product - (sum - addend);
    if (residual == 0.0) return sum;
    return std::nextafter(sum, std::copysign(std::numeric_limits<double>::infinity(), residual));
}

void convert_integer(Operands& ops, U32 mask, M op);
bool convert_float(Operands& ops, U32 mask, const DecodedInstruction& inst);
bool quad(Operands& ops, U32 mask, M op);

}  // namespace semu::packed
