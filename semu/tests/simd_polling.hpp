#pragma once

#include <semu/decoder/decoded_access.hpp>
#include <semu/interpreter/interpreter.hpp>

namespace semu_test::simd {

// Only accept a plain 'SYNCS.PHASECHK.TRYWAIT Pn' immediately followed
// by '@!Pn BRA' targeting that same poll. The displacement is in words
// of four bytes, relative to the instruction after the branch.
inline bool polling_pair(const semu::Kernel& kernel, std::uint64_t pc) {
    using namespace semu;
    using shape::operand_value_as_i64;
    const auto i = pc / 16;
    if (pc % 16 || i + 1 >= kernel.predecoded.size()) return false;
    const auto& lhs = kernel.predecoded[i];
    const auto& rhs = kernel.predecoded[i + 1];
    if (!lhs.unique || !rhs.unique) return false;
    const auto* poll = dynamic_cast<const shape::DecodedSYNCS5_0*>(lhs.inst.get());
    const auto* jump = dynamic_cast<const shape::DecodedBRA2*>(rhs.inst.get());
    return poll && jump && poll->variant_class == isa::VariantClass::ksyncs_phasechk_ &&
           poll->wait == shape::WAIT::kTRYWAIT && !poll->guard_uniform &&
           poll->guard_pred == 7 && !poll->guard_not && !poll->Pu.flags &&
           jump->variant_class == isa::VariantClass::kbra__CONV_DIV &&
           jump->depth == shape::DEPTH::knodepth &&
           jump->cond == shape::COND__DIV_CONV::knocond__div_conv &&
           !jump->guard_uniform && jump->guard_not && jump->guard_pred < 7 &&
           jump->guard_pred == operand_value_as_i64(poll->Pu) &&
           operand_value_as_i64(jump->Pp) == 7 && !jump->Pp.flags &&
           operand_value_as_i64(jump->sImm) == -8;
}

struct PollDifference {
    std::uint64_t pc;
    std::uint64_t scalar_visits;
    std::uint64_t visits;
};

// Each backend must have issued every PC seen on the other, and each
// varying pair must have equal positive poll and branch counts on both.
inline std::optional<std::vector<PollDifference>> polling_differences(
    const semu::Kernel& kernel,
    const std::map<std::uint64_t, std::uint64_t>& reference,
    const std::map<std::uint64_t, std::uint64_t>& observed) {
    if (reference.size() != observed.size()) return std::nullopt;
    std::vector<PollDifference> differences;
    auto b = observed.begin();
    for (auto a = reference.begin(); a != reference.end(); ++a, ++b) {
        if (a->first != b->first || !a->second || !b->second) return std::nullopt;
        if (a->second == b->second) continue;
        const auto pc = a->first;
        if (!polling_pair(kernel, pc)) return std::nullopt;
        const auto scalar = a->second, visits = b->second;
        ++a;
        ++b;
        if (a == reference.end() || a->first != pc + 16 || b->first != pc + 16 ||
            a->second != scalar || b->second != visits)
            return std::nullopt;
        differences.push_back({pc, scalar, visits});
    }
    return differences;
}

}  // namespace semu_test::simd
