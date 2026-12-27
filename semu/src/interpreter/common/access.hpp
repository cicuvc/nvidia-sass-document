#pragma once

#include "operands.hpp"

namespace semu {

// Report the first failing lane without losing the instruction's full
// execution mask. Address arithmetic overflow has no representable VA.
Status access_failure(Error cause, unsigned lane, std::optional<std::uint64_t> address,
                      std::uint64_t bytes);

// SEM/SCO have the same meaning for the scalar global and cp.async paths.
// Descriptor operands name a pair of uniform registers on all three targets.
inline GlobalAccess global_access(const Operands& ops) {
    GlobalAccess access;
    const auto scope = ops.value("sco");
    const auto order = ops.value("sem", 1);
    if (scope >= 0 && scope <= 5) access.scope = static_cast<AccessScope>(scope);
    if (order >= 0 && order <= 3) access.order = static_cast<AccessOrder>(order);
    if (ops.modifier_type("sco") == "SYSONLY") access.scope = AccessScope::kSystem;
    if (ops.modifier_type("sem") == "STRONGONLY") access.order = AccessOrder::kStrong;
    if (ops.find({"memoryDescriptor"}))
        access.descriptor.va = ops.u64(ops.find({"Ra_URd", "Ra_URc", "Ra_URb"}), 0);
    return access;
}

inline const char* race_scope(AccessScope scope) {
    constexpr const char* names[]{"nosco", "cta", "sm", "vc", "gpu", "sys"};
    return names[static_cast<unsigned>(scope)];
}

inline const char* race_order(AccessOrder order, bool atomic) {
    // SEM=STRONG supplies scoped single-copy atomicity. The surrounding
    // MEMBAR or post-load wait supplies acquire/release ordering.
    if (order == AccessOrder::kStrong) return "strong";
    if (order == AccessOrder::kMmio) return "mmio";
    return atomic ? "relaxed" : "";
}

inline MemValue read_words(const WarpState& w, unsigned lane, Operands::Value reg, unsigned count) {
    MemValue data{};
    if (count > data.size()) count = data.size();
    if (Operands::kind(reg) == Operands::Kind::kUniformRegister) {
        const auto r = reg->v.ureg_idx;
        for (unsigned i = 0; i < count && r + i < kNumUrs; ++i) data[i] = w.ur[r + i];
        return data;
    }
    const auto& t = w.threads[lane];
    if (Operands::kind(reg) != Operands::Kind::kRegister) return data;
    const unsigned r = reg->v.reg_idx;
    for (unsigned i = 0; i < count && r + i < 255; ++i) data[i] = t.gpr[r + i];
    return data;
}

// ATOMS, ATOMG and surface atomics share the integer operation numbers.
inline std::optional<AtomicOperation> integer_atomic(std::int64_t op, bool is_signed, bool u32) {
    switch (op) {
        case 0: return AtomicOperation{AtomicOp::kAdd};
        case 1: return AtomicOperation{is_signed ? AtomicOp::kMinSigned : AtomicOp::kMin};
        case 2: return AtomicOperation{is_signed ? AtomicOp::kMaxSigned : AtomicOp::kMax};
        case 3: if (u32) return AtomicOperation{AtomicOp::kInc}; break;
        case 4: if (u32) return AtomicOperation{AtomicOp::kDec}; break;
        case 5: return AtomicOperation{AtomicOp::kAnd};
        case 6: return AtomicOperation{AtomicOp::kOr};
        case 7: return AtomicOperation{AtomicOp::kXor};
        case 8: return AtomicOperation{AtomicOp::kExch};
        default: break;
    }
    return std::nullopt;
}

}  // namespace semu
