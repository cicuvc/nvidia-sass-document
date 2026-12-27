// Register access and dependency visibility. A result can be bypassed
// to one consumer before another consumer or the register file can see it.
#include "mechanism_state.hpp"

#include <algorithm>
#include <bit>

namespace semu::mechanism_detail {

// The uniform files have exactly one copy per warp. Overlapping UR/UP
// accesses from disjoint lane groups can therefore still conflict.
Mask lanes_for(const Access& access, Mask lanes) {
    lanes &= access.lanes;
    return access.reg.uniform() && lanes ? all_lanes : lanes;
}

template <typename Fn>
void each_lane(Register reg, Mask mask, Fn fn) {
    if (reg.uniform()) mask = mask != 0;
    while (mask != 0) {
        const unsigned lane = std::countr_zero(mask);
        fn(lane);
        mask &= mask - 1;
    }
}

Values snapshot(const WarpState& w, Register reg, Mask mask) {
    Values values{};
    each_lane(reg, mask, [&](unsigned lane) {
        switch (reg.file) {
        case RegisterFile::kGpr: values[lane] = w.threads[lane].gpr[reg.index]; break;
        case RegisterFile::kUniform: values[lane] = w.ur[reg.index]; break;
        case RegisterFile::kPredicate: values[lane] = w.threads[lane].pred[reg.index]; break;
        case RegisterFile::kUniformPredicate: values[lane] = w.upred[reg.index]; break;
        default: break;
        }
    });
    return values;
}

static void store(WarpState& w, Register reg, Mask mask, const Values& values) {
    each_lane(reg, mask, [&](unsigned lane) {
        switch (reg.file) {
        case RegisterFile::kGpr: w.threads[lane].gpr[reg.index] = values[lane]; break;
        case RegisterFile::kUniform: w.ur[reg.index] = values[lane]; break;
        case RegisterFile::kPredicate: w.threads[lane].pred[reg.index] = values[lane]; break;
        case RegisterFile::kUniformPredicate: w.upred[reg.index] = values[lane]; break;
        default: break;
        }
    });
}

void restore(WarpState& w, const std::vector<Saved>& saved) {
    for (auto it = saved.rbegin(); it != saved.rend(); ++it)
        store(w, it->reg, it->lanes, it->values);
}

// Apply writebacks in completion order, not dispatch order. For a WAW
// violation a slow older return may overwrite a newer, already-visible word.
void retire(WarpState& ws, Warp& warp, Cycle now) {
    std::vector<const Pending*> due;
    for (const auto& p : warp.active)
        if (p.values && p.until <= now) due.push_back(&p);
    std::stable_sort(due.begin(), due.end(), [](const Pending* a, const Pending* b) {
        return a->until < b->until;
    });
    for (auto* p : due) store(ws, p->access.reg, p->lanes, *p->values);
    std::erase_if(warp.active, [=](const Pending& p) { return p.until <= now; });
    for (auto& claims : warp.counters)
        std::erase_if(claims, [=](const Claim& c) { return c.until <= now; });
    while (!warp.gmma_groups.empty() && warp.gmma_groups.front() <= now)
        warp.gmma_groups.pop_front();
}

Cycle destination_time(const Plan& plan, const Access& output, const MechanismIssue& issue) {
    // Local predicate forwarding precedes the effective guard path. Retain
    // the write through the latter so a consumer can select the right tap.
    if (!plan.custom_latency && plan.bypass != Bypass::kNone &&
        (output.reg.file == RegisterFile::kPredicate ||
         output.reg.file == RegisterFile::kUniformPredicate))
        return std::max(issue.completion, issue.cycle + 13);
    return issue.completion;
}

// TABLE_ANTI(UPRED) has a two-clock VOTEU overwrite hazard for
// explicit uniform predicate sources and SYNCS guards. UDP guards,
// branches and MMA predicate inputs have a one-clock interval.
bool holds_vote_input(const Access& access, const Plan& plan) {
    if (access.reg.file != RegisterFile::kUniformPredicate || access.write() || plan.custom_read)
        return false;
    using Up = UniformPredicateUse;
    if (access.role == Role::kGuard) {
        if (plan.uniform_predicate != Up::kSync) return false;
        // ptxas issues VOTEU one clock after SYNCS.EXCH.64 URZ
        // in all three test_cat_nd targets. Retain the table gap
        // when the exchange returns a value in a real UR pair.
        return std::any_of(plan.accesses.begin(), plan.accesses.end(), [](const Access& a) {
            return a.write() && a.reg.file == RegisterFile::kUniform;
        });
    }
    return plan.uniform_predicate == Up::kUniform || plan.uniform_predicate == Up::kVector;
}

// Fixed predicate writers have multiple read taps. TABLE_OUTPUT
// intervals are independent of the late guard tap. A zero result
// keeps the physical writeback comparison.
unsigned predicate_write_gap(const Pending& prior, const Plan& next) {
    if (next.custom_latency || next.bypass == Bypass::kNone) return 0;
    if (!prior.access.write()) return prior.vote_input && next.bypass == Bypass::kVoteu ? 2 : 0;
    if (prior.bypass == Bypass::kNone) return 0;
    if (prior.access.reg.file == RegisterFile::kUniformPredicate) {
        if (prior.bypass == Bypass::kVoteu)
            return next.bypass == Bypass::kUsetmaxreg && next.architecture != Architecture::kSm90
                       ? 8 : 1;
        if (prior.bypass == Bypass::kUsetmaxreg) return 1;
        if (next.bypass == Bypass::kVoteu) return 7;
        if (next.bypass == Bypass::kUsetmaxreg) return 8;
        return 1;
    }
    if (prior.access.reg.file != RegisterFile::kPredicate) return 0;
    if (next.bypass == Bypass::kElect)
        return (prior.bypass == Bypass::kAlu || prior.bypass == Bypass::kElect) ? 2 : 0;
    return prior.bypass == Bypass::kElect && next.bypass == Bypass::kAlu ? 2 : 0;
}

// TABLE_TRUE(UPRED), combining equal columns on each architecture.
// VOTEU feeds an @UPg guard much earlier than a per-lane comparison.
static unsigned uniform_predicate_gap(Bypass source, const Plan& next, Role role) {
    using Up = UniformPredicateUse;
    if (source == Bypass::kUsetmaxreg) return 1;
    auto use = next.uniform_predicate;
    if (role == Role::kGuard && use != Up::kSync) use = Up::kGuard;
    const bool vote = source == Bypass::kVoteu;
    switch (use) {
        case Up::kVector: return vote ? 1 : 6;
        case Up::kUniform: return vote ? 1 : 4;
        case Up::kBranch: return vote ? 2 : 9;
        case Up::kSync:
            if (vote) return 5;
            return source == Bypass::kUr2up || next.architecture != Architecture::kSm90 ? 6 : 11;
        case Up::kGuard:
        case Up::kLate: return vote ? 5 : 11;
    }
    return 11;
}

// Directed issue-to-use floors. The H100, B200 and GB202 scalar recurrences
// are not separable into independent producer and consumer constants.
Cycle readable(const Pending& producer, const Plan& consumer, const Access& use) {
    if (producer.bypass == Bypass::kNone || use.role == Role::kSelector) return producer.until;
    const auto file = use.reg.file;
    const bool hopper = consumer.architecture == Architecture::kSm90;
    const bool gb202 = consumer.architecture == Architecture::kSm120;
    unsigned gap = 4;
    if (file == RegisterFile::kUniformPredicate) {
        gap = uniform_predicate_gap(producer.bypass, consumer, use.role);
    } else if (file == RegisterFile::kPredicate) {
        if (consumer.pipe == Pipe::kControl || consumer.pipe == Pipe::kControlState ||
            consumer.pipe == Pipe::kStateMove) gap = 13;
        else if (use.role == Role::kGuard)
            gap = consumer.slow_guard || consumer.bypass == Bypass::kNone ? 12 : 5;
        else if (consumer.bypass == Bypass::kR2ur)
            gap = 2;  // PLOP3 -> old Pu of R2UR.OR in divergent handle loops
    } else if (producer.bypass == Bypass::kHopperUldc ||
               producer.bypass == Bypass::kHopperUldc64) {
        // sm_90_latencies.txt TABLE_TRUE(UGPR), ULDC_VOTEU_UMOV_ULEPC.
        if (consumer.depbar) gap = 3;
        else if (producer.bypass == Bypass::kHopperUldc64 &&
                 consumer.collector == Collector::kUniformCopy)
            gap = 2;  // CUDA gradient helpers copy either half of a pointer at W2
        else if (consumer.hopper_uld_gap) gap = consumer.hopper_uld_gap;
        else if (consumer.pipe == Pipe::kUniform || consumer.pipe == Pipe::kTma)
            gap = 2;
        else if (consumer.bypass == Bypass::kAlu || consumer.bypass == Bypass::kFma ||
                 consumer.bypass == Bypass::kHalf || consumer.pipe == Pipe::kLsu)
            gap = 4;
        else gap = 5;
    } else if (producer.bypass == Bypass::kR2ur) {
        // The two words of an LDG descriptor need not arrive together.
        // Triton's ND tensor descriptor stores issue R2UR twice, then
        // consume the low and high words at W15 and W13 respectively.
        gap = consumer.ldg_descriptor && use.word == 1 ? 13 : consumer.r2ur_gap;
    } else if (producer.bypass == Bypass::kUmov) {
        gap = consumer.depbar ? 2 : 1;
    } else if (producer.bypass == Bypass::kVoteu && consumer.collector == Collector::kVoteMask) {
        gap = 2;  // grid.sync feeds FLO.U32, B200 surface reductions feed POPC
    } else if (file == RegisterFile::kUniform) {
        gap = consumer.pipe == Pipe::kUniform ? 2 :
              consumer.collector == Collector::kAddress ? 4 : 3;
    } else if (producer.bypass == Bypass::kGmma) {
        if (consumer.bypass != Bypass::kGmma || use.role != Role::kAccumulator)
            return producer.until;
        gap = producer.tensor.accumulator;
    } else if (producer.bypass == Bypass::kTensor) {
        if (consumer.bypass == Bypass::kTensor)
            gap = use.role == Role::kAccumulator ? producer.tensor.accumulator : 0;
        else if (consumer.pipe == Pipe::kLsu) gap = producer.tensor.memory;
        else gap = producer.tensor.scalar;
        if (!gap) return producer.until;
    } else if (producer.bypass == Bypass::kDouble) {
        // Hopper and B200 feed FP64 conversions and MUFU.RCP64H at
        // W6, and STG.64/.128 and STS.64 data at W7. On B200 only
        // the second STG.256 tuple (Rb2, no reuse slot) is observed
        // at W7. Keep Rb and the address at W8. In butterfly reductions
        // the initial SHFL consumes the low word at W7. The second SHFL
        // reads the high word later and gives no evidence of a bypass.
        if (consumer.double_input) gap = 6;
        else if (consumer.collector == Collector::kWideStore && use.reuse_slot == 2) gap = 7;
        else if (consumer.collector == Collector::kSplitStore && !use.reuse_slot) gap = 7;
        else if (consumer.collector == Collector::kShuffle && producer.access.word == 0) gap = 7;
        else return producer.until;
    } else if (producer.bypass == Bypass::kHalfMma) {
        // H100 schedules store data and texture coordinates at W7.
        // CUDA surface reductions feed the low or high coordinate
        // at W6 under load. Neither rule extends to the other operand.
        if (use.reuse_slot == 2 && (consumer.collector == Collector::kHopperStore ||
                                    consumer.collector == Collector::kWideStore))
            gap = 7;
        // Hopper softmax helpers materialize the high half of
        // RET.REL's pair at W6. Keep the low and absolute taps late.
        else if (consumer.collector == Collector::kRelativeReturn && use.word == 1) gap = 6;
        else if (use.reuse_slot == 1 && consumer.hopper_coord_gap) gap = consumer.hopper_coord_gap;
        else if (use.reuse_slot == 2 && use.word == 0 && consumer.hopper_lod) gap = 7;
        else return producer.until;
    } else if (producer.bypass == Bypass::kClmad) {
        return producer.until;
    } else if (consumer.bypass == Bypass::kDouble || consumer.bypass == Bypass::kClmad ||
               consumer.bypass == Bypass::kHalfMma || consumer.bypass == Bypass::kTensor) {
        gap = 6;
    } else if (consumer.bypass == Bypass::kR2ur) {
        gap = producer.bypass == Bypass::kAlu ? 2 : 3;
    } else if (consumer.fma_w4_slot && use.reuse_slot == consumer.fma_w4_slot &&
               (producer.bypass == Bypass::kFma ||
                (!gb202 && consumer.pipe == Pipe::kConstant && producer.bypass == Bypass::kAlu))) {
        // IMAD or MOV -> LDC.Ra at W4 in jump tables, device constants
        // and gradient calls. Hopper and B200 use VIADD -> F2I.Rb at
        // W4 during integer division, B200 also IMAD -> SYNCS.ARRIVE.Rb.
        gap = 4;
    } else if (consumer.collector == Collector::kBranchHigh && use.word == 1 &&
               producer.bypass == Bypass::kAlu) {
        gap = 4;
    } else if (producer.bypass == Bypass::kAlu &&
               ((consumer.collector == Collector::kPhaseCheck &&
                 (use.reuse_slot == 1 || use.reuse_slot == 2)) ||
                (consumer.collector == Collector::kArrive && use.reuse_slot == 1))) {
        // PHASECHK gets its address from LEA and parity from SHF at
        // four clocks. SM100 ARRIVE receives a PRMT address at W4 too.
        gap = 4;
    } else if (consumer.collector == Collector::kImage &&
               (producer.bypass == Bypass::kAlu || producer.bypass == Bypass::kFma)) {
        gap = 4;  // nvcc FADD -> TEX and MOV -> SULD coordinate inputs
    } else if (consumer.collector == Collector::kTmemStore &&
               (producer.bypass == Bypass::kAlu || producer.bypass == Bypass::kFma)) {
        // SM100 ptxas emits IMAD/IADD3 -> scalar STTM and fills the
        // tail of vector STTM with MOV/VIADD at the same four clocks.
        gap = 4;
    } else if (consumer.collector == Collector::kReciprocal && producer.multiply == WidePart::kNone &&
               (producer.bypass == Bypass::kAlu || producer.bypass == Bypass::kHalf ||
                producer.bypass == Bypass::kFma)) {
        // Non-GB202 reciprocal preparation uses integer, FP16 and FMA
        // producers at W4. The double producer above still requires W8.
        gap = 4;
    } else if (consumer.collector == Collector::kRedux ||
               (consumer.collector == Collector::kFastMio &&
                (producer.bypass == Bypass::kAlu || (gb202 && producer.bypass == Bypass::kFma)))) {
        // ptxas uses IABS -> I2F.RP at four on all targets, plus
        // F2FP.UNPACK -> F2F, I2FP -> FCHK and IADD -> F2I on GB202.
        gap = 4;
    } else if (consumer.collector == Collector::kWideI2f && use.word == 1 &&
               producer.bypass == (gb202 ? Bypass::kFma : Bypass::kAlu)) {
        // The high word comes from SEL on SM90/100 and from an HFMA2
        // zero on SM120. The low word was ready earlier in both cases.
        gap = 4;
    } else if (consumer.collector == Collector::kRelativeReturn &&
               ((use.word == 1 && (producer.bypass == Bypass::kAlu ||
                                   producer.bypass == Bypass::kFma)) ||
                producer.register_copy || (!gb202 && producer.bypass == Bypass::kFma))) {
        // Integer MMA helpers materialize Ra.hi at W4. For Ra.lo we have
        // MOV R,R on all targets, plus SM90/100 IMAD.MOV in helper calls.
        gap = 4;
    } else if (gb202 && consumer.collector == Collector::kAddress && use.reuse_slot == 1) {
        gap = 1;  // late GPR-base collection, distinct from the UR offset
    } else if (gb202 && consumer.collector == Collector::kSleep) {
        gap = 1;
    } else if (gb202 && consumer.collector == Collector::kMufu) {
        gap = 2;
    } else if (!hopper && consumer.collector == Collector::kMufu &&
               producer.bypass == Bypass::kAlu) {
        gap = 4;  // SM100 FMNMX3 -> MUFU.RCP in cube-map normalization
    } else if (producer.multiply != WidePart::kNone) {
        const bool alu = consumer.bypass == Bypass::kAlu;
        if (producer.multiply == WidePart::kLow)
            gap = alu ? (gb202 ? 3 : 2) : 1;
        else
            gap = alu ? (gb202 ? 5 : 3) : (gb202 ? 4 : 2);
    } else if (producer.wide_addend_gap && consumer.wide_multiply &&
               use.role == Role::kAccumulator && use.word == 1) {
        gap = producer.wide_addend_gap;
    } else if (producer.bypass != consumer.bypass) {
        gap = 5;
    }
    return std::min(producer.until, producer.issued + gap);
}

void forward(WarpState& ws, Dynamic& d, const Access& use) {
    const auto lanes = lanes_for(use, use.role == Role::kGuard ? d.group : d.event.mask);
    for (const auto& p : d.warp->active) {
        if (!p.values || p.access.reg != use.reg) continue;
        const auto overlap = p.latest & lanes;
        if (!overlap || readable(p, *d.plan, use) > d.event.cycle) continue;
        d.overlays.push_back({use.reg, overlap, snapshot(ws, use.reg, overlap)});
        store(ws, use.reg, overlap, *p.values);
    }
}

// Filter PR/UPR bits using the actual mask operand, including a forwarded
// register mask. RZ and URZ select no predicates.
void select_predicates(const WarpState& ws, Dynamic& d) {
    const auto selector = *d.plan->predicate_mask;
    Values values{};
    if (selector.file == RegisterFile::kUniform && selector.index < kNumUrs)
        values.fill(ws.ur[selector.index]);
    if (selector.file == RegisterFile::kGpr && selector.index < 255)
        values = snapshot(ws, selector, d.event.mask);
    for (auto& a : d.accesses) {
        if (a.role == Role::kGuard || (a.reg.file != RegisterFile::kPredicate &&
                                      a.reg.file != RegisterFile::kUniformPredicate))
            continue;
        a.lanes = 0;
        for (unsigned lane = 0; lane < kLanesPerWarp; ++lane)
            if (values[lane] & (1u << a.reg.index)) a.lanes |= 1u << lane;
    }
}

}  // namespace semu::mechanism_detail
