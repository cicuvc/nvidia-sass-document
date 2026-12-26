#include "loop.hpp"

#include <algorithm>

#include <semu/decoder/decoded_access.hpp>
#include <semu/interpreter/interpreter.hpp>

namespace semu::fast {
namespace {

using M = isa::Mnemonic;
using V = isa::VariantClass;
using K = shape::OperandKind;
using shape::OperandValue;
using shape::operand_value_as_i64;

bool matches(const OperandValue& v, K kind, unsigned index) {
    return !v.flags && static_cast<K>(v.kind) == kind && operand_value_as_i64(v) == index;
}

bool unconditional(const DecodedInstruction& inst) {
    return inst.guard_pred == kTrue && !inst.guard_not && interpreter_handles(inst);
}

bool counter_add(Loop& loop, const DecodedInstruction& inst) {
    // nvcc increments a uniform counter in both Hopper and Blackwell
    // loops. Keep carry, .X and conditional writes on the general path.
    const auto* d = dynamic_cast<const shape::DecodedUIADD37*>(&inst);
    if (!d || inst.variant_class != V::kuiadd3__URsIUR_RIR || !unconditional(inst) ||
        !matches(d->UPu, K::kUniformPredicate, kTrue) ||
        !matches(d->UPv, K::kUniformPredicate, kTrue) ||
        !matches(d->URc, K::kUniformRegister, kZero) ||
        d->b.flags || static_cast<K>(d->b.kind) != K::kSImm)
        return false;
    const auto reg = operand_value_as_i64(d->URd);
    if (reg < 0 || reg >= kNumUrs || !matches(d->URa, K::kUniformRegister, reg))
        return false;
    loop.counter = static_cast<std::uint8_t>(reg);
    loop.increment = static_cast<std::uint32_t>(operand_value_as_i64(d->b));
    return true;
}

bool uniform_branch(Loop& loop, const DecodedInstruction& test,
                    const DecodedInstruction& branch) {
    const auto* cmp = dynamic_cast<const shape::DecodedUISETP6*>(&test);
    const auto* bra = dynamic_cast<const shape::DecodedBRA3_0*>(&branch);
    if (!cmp || !bra || !unconditional(test) || !unconditional(branch) ||
        branch.variant_class != V::kbra_uniform_pred_ || static_cast<unsigned>(bra->depth) ||
        static_cast<unsigned>(bra->cond) != 1 || static_cast<unsigned>(bra->usel) ||
        !matches(bra->Pp, K::kPredicate, kTrue) || (bra->UPq.flags & ~4) ||
        !matches(cmp->UPv, K::kUniformPredicate, kTrue) ||
        !matches(cmp->UPp, K::kUniformPredicate, kTrue) ||
        static_cast<unsigned>(cmp->bop) != 0 || static_cast<unsigned>(cmp->fmt) > 1 ||
        static_cast<unsigned>(cmp->icmp) > 7 || cmp->URa.flags || cmp->b.flags)
        return false;
    const auto pred = operand_value_as_i64(cmp->UPu);
    const auto lhs = operand_value_as_i64(cmp->URa);
    if (pred < 0 || pred >= kTrue || operand_value_as_i64(bra->UPq) != pred ||
        lhs < 0 || lhs >= kNumUrs || loop.counter == kZero)
        return false;
    const auto rhs = operand_value_as_i64(cmp->b);
    switch (static_cast<K>(cmp->b.kind)) {
        case K::kUniformRegister:
            if (rhs == kZero) loop.rhs = {0, Kind::kLiteral};
            else if (rhs >= 0 && rhs < kNumUrs)
                loop.rhs = {static_cast<std::uint32_t>(rhs), Kind::kUniform};
            else return false;
            break;
        case K::kSImm:
        case K::kUImm:
            loop.rhs = {static_cast<std::uint32_t>(rhs), Kind::kLiteral};
            break;
        default: return false;
    }
    loop.lhs = static_cast<std::uint8_t>(lhs);
    loop.predicate = static_cast<std::uint8_t>(pred);
    loop.inverted = (bra->UPq.flags & 4) != 0;
    loop.uniform = true;
    loop.compare = static_cast<unsigned>(cmp->icmp) | (static_cast<unsigned>(cmp->fmt) << 3);
    return true;
}

bool lane_branch(Loop& loop, const Op& cmp, const DecodedInstruction& branch) {
    const auto* d = dynamic_cast<const shape::DecodedBRA2*>(&branch);
    if (!d || branch.variant_class != V::kbra__CONV_DIV || !interpreter_handles(branch) ||
        branch.guard_uniform || static_cast<unsigned>(d->depth) ||
        static_cast<unsigned>(d->cond))
        return false;
    if (matches(d->Pp, K::kPredicate, kTrue) && branch.guard_pred == cmp.dst) {
        loop.inverted = branch.guard_not;
    } else if (unconditional(branch) && !(d->Pp.flags & ~4) &&
               operand_value_as_i64(d->Pp) == cmp.dst) {
        loop.inverted = (d->Pp.flags & 4) != 0;
    } else return false;
    loop.predicate = cmp.dst;
    return true;
}

bool reads_counter(const Op& op, std::uint8_t counter) {
    for (unsigned i = 0; i < op.src.size(); ++i) {
        const auto& src = op.src[i];
        if (src.kind != Kind::kUniform) continue;
        if (src.value == counter || (op.reads_pair(i) && src.value + 1 == counter))
            return true;
    }
    return false;
}

bool can_delay_compare(const Op& cmp, const Op& op) {
    if ((op.guard & 7) == cmp.dst || (op.select() && (op.aux & 7) == cmp.dst))
        return false;
    if (op.dst == kZero) return true;
    for (const auto& src : cmp.src) {
        if (src.kind != Kind::kGpr) continue;
        if (src.value == op.dst || (op.writes_pair() && src.value == op.dst + 1u))
            return false;
    }
    return true;
}

}  // namespace

std::vector<Target> branch_targets(const Kernel& kernel) {
    std::vector<Target> targets(kernel.predecoded.size());
    for (std::size_t i = 0; i < targets.size(); ++i) {
        const auto& w = kernel.predecoded[i];
        if (!w.unique || !w.inst || w.inst->mnemonic != M::kBRA) continue;
        const auto* offset = shape::op_lookup(*w.inst, "sImm");
        if (!offset) continue;
        const auto disp = operand_value_as_i64(*offset);
        // The operand counts units of four bytes, each SASS word is 16.
        if (disp % 4 != 0) continue;
        const auto target = static_cast<std::int64_t>(i) + 1 + disp / 4;
        if (target < 0 || static_cast<std::uint64_t>(target) >= targets.size()) continue;
        auto& entry = targets[target];
        entry.split = true;
        if (static_cast<std::size_t>(target) < i && !entry.backedge)
            entry.backedge = static_cast<std::uint32_t>(i);
    }
    return targets;
}

std::optional<Loop> Loop::lower(const Kernel& kernel, std::size_t start,
                                std::size_t end, FastFpFallback policy,
                                std::vector<Op>& body) {
    if (end < start + 2 || end >= kernel.predecoded.size()) return {};
    const auto& words = kernel.predecoded;
    for (auto i = start; i <= end; ++i)
        if (!words[i].unique || !words[i].inst) return {};

    Loop loop;
    loop.span = static_cast<std::uint32_t>(end - start + 1);
    std::optional<Op> lane_test;
    const auto& branch = *words[end].inst;
    // nvcc interleaves loop control with independent math, especially in
    // unrolled loops. Move a UIADD3 to the beginning only if earlier math
    // does not use the old counter. Delay the one comparison to the end
    // only if subsequent math neither reads its flag nor changes its inputs.
    for (auto i = start; i < end; ++i) {
        const auto& inst = *words[i].inst;
        if (inst.mnemonic == M::kNOP && interpreter_handles(inst)) continue;
        if (inst.mnemonic == M::kUIADD3) {
            if (loop.counter != kZero || loop.uniform || lane_test ||
                !counter_add(loop, inst)) return {};
            for (const auto& op : body)
                if (reads_counter(op, loop.counter)) return {};
            continue;
        }
        if (inst.mnemonic == M::kUISETP) {
            if (loop.uniform || lane_test || !uniform_branch(loop, inst, branch)) return {};
            continue;
        }
        auto op = fast::lower(inst, policy);
        if (!op) return {};
        if (op->compare()) {
            if (loop.uniform || lane_test || !lane_branch(loop, *op, branch)) return {};
            lane_test = *op;
            continue;
        }
        if (lane_test && !can_delay_compare(*lane_test, *op)) return {};
        body.push_back(*op);
    }
    if (body.empty() || (!lane_test && !loop.uniform)) return {};
    if (lane_test) body.push_back(*lane_test);
    // Uniform loop control writes only the counter and UP predicate.
    // Lowered lane operations cannot consume UP. If they also ignore the
    // counter, we can determine a whole batch's trip count before the ALU.
    loop.independent_counter = loop.uniform &&
        std::none_of(body.begin(), body.end(), [&](const Op& op) {
            return reads_counter(op, loop.counter);
        });
    return loop;
}

std::uint32_t Loop::branch(WarpState& w, Tile& tile, std::uint32_t active) const {
    if (uniform) {
        const auto sign = (compare & 8) ? 0x80000000u : 0;
        const auto a = w.ur[lhs] ^ sign;
        const auto b = (rhs.kind == Kind::kUniform ? w.ur[rhs.value] : rhs.value) ^ sign;
        const bool value = (compare & (a < b ? 1 : a == b ? 2 : 4)) != 0;
        w.upred[predicate] = value;
        return value != inverted ? active : 0;
    }
    const auto value = tile.masks[kResultMask];
    tile.masks[predicate] = active & value;
    tile.masks[predicate | kInvert] = active & ~value;
    return tile.masks[predicate | (inverted ? kInvert : 0)];
}

}  // namespace semu::fast
