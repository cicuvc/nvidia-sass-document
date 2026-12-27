#pragma once

#include "operands.hpp"

namespace semu {

// The hardware reduction operates across corresponding elements of replicas.
// A system without a fabric has a single local replica. The read is then
// byte-preserving even for packed floating-point formats.
inline MemWidthInfo multicast_load(const Operands& ops, GlobalAccess& access) {
    using enum MulticastOp;
    using F = MulticastFormat;
    constexpr MemWidthInfo invalid{0, false, false};
    access.multicast = true;
    if (ops.has("intSz")) {
        constexpr MulticastOp operation[]{kAdd, kMin, kMax, kNone, kNone, kAnd, kOr, kXor};
        constexpr F formats[]{F::kU32, F::kS32, F::kU64, F::kS64};
        const auto op = static_cast<unsigned>(ops.value("intOp"));
        const auto size = static_cast<unsigned>(ops.value("intSz"));
        if (op >= std::size(operation) || operation[op] == kNone || size >= std::size(formats))
            return invalid;
        access.reduction = operation[op];
        access.format = formats[size];
        return {size < 2 ? 4u : 8u};
    }
    constexpr MulticastOp operation[]{kAdd, kMin, kMax, kF32Add};
    const auto op = static_cast<unsigned>(ops.value("fpOp"));
    const auto size = static_cast<unsigned>(ops.value("fpSz"));
    if (op >= std::size(operation)) return invalid;
    access.reduction = operation[op];
    if (size <= 2) access.format = F::kF16;
    else if (size <= 5) access.format = F::kBF16;
    else if (size <= 8) access.format = F::kE3M4;
    else if (size >= 12 && size <= 14) access.format = F::kF32;
    else if (size == 15) {
        access.format = F::kF64;
        return {8};
    } else if (size >= 17 && size <= 19) access.format = F::kE5M2;
    else if (size >= 20 && size <= 22) access.format = F::kE4M3;
    else return invalid;
    return {4u << ((size < 17 ? size : size - 17) % 3)};
}

}  // namespace semu
