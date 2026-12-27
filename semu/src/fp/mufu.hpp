#pragma once

#include <cstdint>

namespace semu::fp {

// SASS MUFU_OP and FMT_F16_BF16 field values. The caller selects H0/H1
// and applies operand modifiers before calling mufu.
enum class MufuOp : unsigned {
    Cos, Sin, Exp2, Log2, Reciprocal, Rsqrt, Reciprocal64H, Rsqrt64H, Sqrt, Tanh
};
enum class MufuFormat : unsigned { F32, F16, BF16 };

std::uint32_t mufu(MufuOp op, std::uint32_t bits, MufuFormat format = MufuFormat::F32);

}  // namespace semu::fp
