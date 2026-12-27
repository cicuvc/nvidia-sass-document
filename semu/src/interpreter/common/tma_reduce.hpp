#pragma once

// Bulk reductions are typed by UBLKRED.sz or by the UTMAREDG tensor map.
// Keep the operation typed across the memory service and fabric boundary.
#include <array>
#include <optional>

#include <semu/memory/memory_service.hpp>

namespace semu::bulk {

enum class Type : unsigned { U32, S32, U64, S64, F16, F32, F32Ftz, F64, BF16 };

inline unsigned width(Type type) {
    switch (type) {
        case Type::F16: case Type::BF16: return 2;
        case Type::U64: case Type::S64: case Type::F64: return 8;
        default: return 4;
    }
}

inline std::optional<Type> tensor_type(unsigned dtype) {
    // Descriptor hardware codes 2..10 follow the UBLKRED size enumeration.
    if (dtype < 2 || dtype > 10) return {};
    return static_cast<Type>(dtype - 2);
}

struct Reduction {
    Type type = Type::U32;
    unsigned op = 0;

    bool valid() const {
        switch (type) {
            case Type::U32: return op <= 7;
            case Type::S32: case Type::U64: return op <= 7 && op != 3 && op != 4;
            case Type::S64: return op == 1 || op == 2;
            case Type::F16: case Type::BF16: return op <= 2;
            case Type::F32: case Type::F32Ftz: case Type::F64: return op == 0;
        }
        return false;
    }

    AtomicOp integer_op() const {
        constexpr std::array codes{AtomicOp::kAdd, AtomicOp::kMin, AtomicOp::kMax,
                                   AtomicOp::kInc, AtomicOp::kDec, AtomicOp::kAnd,
                                   AtomicOp::kOr, AtomicOp::kXor};
        if (type == Type::S32 || type == Type::S64) {
            if (op == 1) return AtomicOp::kMinSigned;
            if (op == 2) return AtomicOp::kMaxSigned;
        }
        return codes[op];
    }

    AtomicOperation operation() const {
        using enum AtomicFormat;
        switch (type) {
            case Type::F16: return {integer_op(), kF16};
            case Type::BF16: return {integer_op(), kBF16};
            case Type::F32: return {AtomicOp::kAdd, kF32};
            case Type::F32Ftz: return {AtomicOp::kAdd, kF32, true};
            case Type::F64: return {AtomicOp::kAdd, kF64};
            default: return {integer_op()};
        }
    }
};

}  // namespace semu::bulk
