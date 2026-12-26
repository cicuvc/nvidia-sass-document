#pragma once

// Bulk reductions are typed by UBLKRED.sz or by the UTMAREDG tensor map.
// Integer operations reuse MemoryService directly. Floating point operations
// use its atomic compare-and-swap so other CPU workers cannot lose updates.
#include <array>
#include <bit>
#include <optional>

#include <semu/fp/fp.hpp>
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

    MemValue floating_result(const MemValue& dst, const MemValue& src) const {
        constexpr auto rn = fp::Rnd::kRn;
        if (type == Type::F64) {
            const auto pair = [](const MemValue& v) {
                return v[0] | (std::uint64_t{v[1]} << 32);
            };
            const auto bits = fp::fadd64(pair(dst), pair(src), rn, false);
            return {static_cast<std::uint32_t>(bits), static_cast<std::uint32_t>(bits >> 32)};
        }
        if (type == Type::F32 || type == Type::F32Ftz)
            return {fp::fadd(dst[0], src[0], rn, type == Type::F32Ftz, false)};
        const auto expand = [&](std::uint32_t x) {
            return type == Type::F16 ? fp::f16_to_f32(static_cast<std::uint16_t>(x)) : x << 16;
        };
        const auto a = expand(dst[0]), b = expand(src[0]);
        if (op != 0) {
            // min/max of two half values requires no intermediate rounding.
            const bool min = op == 1;
            const auto nan = [](std::uint32_t v) { return (v & 0x7fffffff) > 0x7f800000; };
            if (nan(a) && nan(b)) return {0x7fffu};
            if (nan(a)) return src;
            if (nan(b)) return dst;
            if (((a | b) & 0x7fffffff) == 0)
                return {min ? dst[0] | src[0] : dst[0] & src[0]};
            const bool less = std::bit_cast<float>(a) < std::bit_cast<float>(b);
            return less == min ? dst : src;
        }
        auto sum = fp::fadd(a, b, rn, false, false);
        return {type == Type::F16 ? fp::f32_to_f16(sum, rn, false) :
                                    fp::f32_to_bf16(sum, rn, false)};
    }

    Status apply(MemoryService& memory, std::vector<std::uint8_t>* shared,
                 std::uint64_t address, const MemValue& value) const {
        auto bytes = width(type);
        MemValue old{};
        if (!valid()) return Status::failure(Error::invalid_argument("invalid bulk reduction"));
        if (type <= Type::S64) {
            if (shared)
                return MemoryService::atom_shared(*shared, address, bytes, integer_op(), value, old);
            return memory.atom_global(address, bytes, integer_op(), value, old);
        }
        if (shared) return Status::failure(Error(ErrorCode::kNotSupported, "shared FP reduction"));
        // Start with zero as the CAS expectation. On failure, the returned
        // old bits form the next expectation. Compare payloads even for NaNs.
        MemValue expected{};
        for (;;) {
            auto replacement = floating_result(expected, value);
            auto status = memory.atom_global(address, bytes, AtomicOp::kCas,
                                             replacement, old, &expected);
            if (status.failed() || old == expected) return status;
            expected = old;
        }
    }
};

}  // namespace semu::bulk
