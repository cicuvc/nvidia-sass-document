#include "cta_broadcast.hpp"

#include <semu/decoder/decoded_access.hpp>
#include <semu/interpreter/interpreter.hpp>

#include "../common/integer.hpp"
#include "broadcast.hpp"
#include "internal.hpp"
#include "uniform.hpp"

namespace semu::fast {
namespace {

using M = isa::Mnemonic;

bool uniform_integer(const DecodedInstruction& inst) {
    switch (inst.mnemonic) {
        case M::kUIADD3: case M::kUIADD3_64: case M::kULEA:
        case M::kUIMAD: case M::kUMOV: case M::kUSHF: break;
        default: return false;
    }
    // Reject implicit constant operands and any conversion from a lane
    // register. Only UR, UP and integer literals can feed these operations.
    if (inst.shape_variant >= isa::kNumVariants) return false;
    for (unsigned i = 0; i < inst.n_ops; ++i) {
        const auto* field = shape::operand_field(inst.shape_variant, &inst, i);
        if (!field) return false;
        using K = shape::OperandKind;
        switch (static_cast<K>(field->kind)) {
            case K::kUniformRegister: case K::kUniformPredicate:
            case K::kSImm: case K::kUImm: break;
            default: return false;
        }
    }
    return true;
}

bool plain_exit(const DecodedInstruction& inst) {
    return inst.mnemonic == M::kEXIT && !inst.guard_uniform &&
           shape::op_value(inst, "Pp") == kTrue && !shape::op_flag(inst, "Pp", 2);
}

// The only thread-varying value allowed before EXIT is TID.X, consumed
// solely by one integer comparison against a literal. Evaluate the guard
// for the entire block, including warps that will have no surviving lane.
std::optional<unsigned> elect(const Op& op, unsigned tid, unsigned threads, bool keep_set) {
    if (op.code != Code::kCompare || op.logical || op.condition != kTrue ||
        tid == kZero || op.src[0] != Source{tid, Kind::kGpr}) return {};
    const auto& rhs = op.src[1];
    if (rhs.kind != Kind::kLiteral && rhs != Source{}) return {};
    const auto sign = (op.aux & 8) ? 0x80000000u : 0;
    const auto y = sign ^ (rhs.kind == Kind::kLiteral ? rhs.value : 0u);
    std::optional<unsigned> survivor;
    for (unsigned i = 0; i < threads; ++i) {
        const auto x = sign ^ i;
        const bool pred = op.aux & (x < y ? 1 : x == y ? 2 : 4);
        if (pred != keep_set) continue;
        if (survivor) return {};
        survivor = i;
    }
    return survivor;
}

void accumulate(FastExecutionStats& total, const FastExecutionStats& warp, unsigned count) {
    total.fast_fp_ops += count * warp.fast_fp_ops;
    total.precise_fallback_ops += count * warp.precise_fallback_ops;
    total.ignored_modifier_ops += count * warp.ignored_modifier_ops;
    total.any_fast_fp |= warp.any_fast_fp;
    total.simd_instructions += count * warp.simd_instructions;
    total.jit_instructions += count * warp.jit_instructions;
    total.broadcast_instructions += count * warp.broadcast_instructions;
    total.coalesced_instructions += count * warp.coalesced_instructions;
}

}  // namespace

std::optional<CtaBroadcast> CtaBroadcast::lower(const Kernel& kernel, const LaunchEnv& env,
                                                 const RunOptions& options) {
    const auto threads = env.block[0];
    if (threads < 64 || threads % 32 || env.block[1] != 1 || env.block[2] != 1 ||
        !options.memory.global || options.memory.fabric || options.retain_cta_state)
        return {};
    CtaBroadcast plan;
    const auto& words = kernel.predecoded;
    auto get = [&](unsigned i) -> const DecodedInstruction* {
        return i < words.size() && words[i].unique ? words[i].inst.get() : nullptr;
    };
    unsigned tid = kZero;
    std::optional<Op> test;
    bool loaded = false;
    unsigned start = 0;
    auto flush = [&](unsigned end) {
        if (end > start) plan.steps_.push_back({start * 16, end - start, nullptr});
    };
    for (unsigned i = 0; i < 128; ++i) {
        const auto* inst = get(i);
        if (!inst || !interpreter_handles(*inst)) return {};
        if (plain_exit(*inst)) {
            if (!loaded || !test || inst->guard_pred != test->dst) return {};
            const auto survivor = elect(*test, tid, threads, inst->guard_not);
            const auto* write = get(i + 1);
            const auto* end = get(i + 2);
            if (!survivor || !write || !end || !plain_exit(*end) ||
                end->guard_pred != kTrue || end->guard_not) return {};
            const auto store = GlobalOp::lower(*write);
            if (!store || !store->write || store->guard != kTrue) return {};
            flush(i);
            plan.issues_ = (i + 1) * (threads / 32) + 2;
            plan.survivor_ = *survivor;
            plan.predicate_ = test->dst;
            plan.keep_set_ = inst->guard_not;
            plan.store_ = *store;
            return plan;
        }
        if (inst->guard_pred != kTrue || inst->guard_not) return {};
        if (inst->mnemonic == M::kNOP) continue;
        if (const auto op = UniformOp::lower(*inst)) {
            // An instruction writing a UR may still consume TID.X or
            // another lane-varying value (R2UR, REDUX).
            if (op->reads_lanes()) return {};
            continue;
        }
        if (uniform_integer(*inst)) {
            flush(i);
            plan.steps_.push_back({i * 16, 1, inst});
            start = i + 1;
            continue;
        }
        // Once TID.X appears, reject any other read or overwrite of it,
        // including an implicit high word of a register pair.
        auto overlaps = [&](unsigned reg, unsigned count = 1) {
            return tid != kZero && reg <= tid && tid - reg < count;
        };
        if (const auto index = IndexOp::lower(*inst)) {
            if (index->sr == 33 && tid == kZero) tid = index->destination;
            else if (index->sr < 37 || (!index->uniform && overlaps(index->destination)))
                return {};
            continue;
        }
        if (const auto b = Broadcast::lower(*inst)) {
            if (!b->uniform && overlaps(b->destination, (mem_width_info(b->size).bytes + 3) / 4))
                return {};
            continue;
        }
        if (const auto load = GlobalOp::lower(*inst)) {
            if (load->write || overlaps(load->address, 2) ||
                overlaps(load->data, (load->width + 3) / 4)) return {};
            loaded = true;
            continue;
        }
        const auto op = fast::lower(*inst, options.fast_fp_fallback);
        if (!op || op->condition != kTrue || op->carry_in2 != kFalse || op->collective())
            return {};
        if (op->predicate_writes()) {
            if (test || tid == kZero || op->code != Code::kCompare) return {};
            test = *op;
            continue;
        }
        if (overlaps(op->dst, op->writes_pair() ? 2 : 1)) return {};
        for (unsigned j = 0; j < op->src.size(); ++j) {
            const auto& src = op->src[j];
            if (src.kind == Kind::kGpr && overlaps(src.value, op->reads_pair(j) ? 2 : 1))
                return {};
        }
    }
    return {};
}

bool CtaBroadcast::execute(CtaState& cta, const Program& program, const LaunchEnv& env,
                           MemoryService& memory, FastExecutionStats& total) const {
    auto& warp = cta.warps[survivor_ / 32];
    warp.cta_id = cta.cta_id;
    FastExecutionStats stats;
    auto issue = [&] {
        for (const auto& s : steps_) {
            if (s.uniform) {
                const auto op = s.uniform->mnemonic == M::kUSHF ? execute_bits : execute_integer;
                if (!op(warp, ~0u, *s.uniform, memory).ok()) return false;
            } else if (program.execute(warp, s.pc, ~0u, s.words, stats, &memory, &env, &cta) !=
                       s.words) return false;
        }
        const auto lane = survivor_ % 32;
        for (unsigned i = 0; i < 32; ++i)
            if ((warp.threads[i].pred[predicate_] == keep_set_) != (i == lane)) return false;
        // This is the first externally visible write. A declined store
        // changes no bytes and the regular scheduler can retry the CTA.
        return store_.execute(warp, 1u << lane, memory);
    };
    const bool success = issue();
    // A uniform scalar step can only define UR/UP. Every GPR write
    // belongs to the ordinary plan, even if the store was declined.
    program.reset_warp(warp, ~0u);
    if (!success) return false;
    accumulate(total, stats, cta.warps.size());
    ++total.coalesced_instructions; // one surviving warp executes STG
    return true;
}

}  // namespace semu::fast
