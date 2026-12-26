// Warp convergence, exits, named barriers and elections.
#include "operands.hpp"
#include "shared.hpp"

#include <algorithm>
#include <bit>

namespace semu {
Status Interpreter::do_bssy(WarpState& w, const DecodedInstruction& inst,
                            std::uint64_t pc, std::uint32_t mask,
                            std::optional<Fault>* fault) {
    // BSSY arms a participant mask. Its relative Sa displacement is only
    // an annotation. The live PC after a BSYNC is always the fall-through
    // PC of that lane (notes/sm90/instr/bssy.md, "Verified").
    (void)fault;
    Operands ops(inst, w, *memory_);
    const auto participants = ops.find({"Pp"});
    if (participants) {
        for (auto bits = mask; bits; bits &= bits - 1) {
            unsigned lane = std::countr_zero(bits);
            if (!ops.pred(participants, lane)) mask &= ~(1u << lane);
        }
    }
    if (!mask) return Status::success();
    WarpState::SyncEntry entry;
    entry.return_pc = pc + 16;
    entry.reconverge_pc = pc + 16 + 4 * static_cast<std::uint64_t>(ops.value("Sa"));
    entry.barrier_register = static_cast<std::uint32_t>(ops.value("barReg"));
    entry.participating_lanes = mask;
    entry.pending_lanes = mask;
    w.sync_stack.push_back(entry);
    return Status::success();
}

void Interpreter::converge_completed_sync(WarpState& w) {
    std::erase_if(w.sync_stack, [&](const WarpState::SyncEntry& entry) {
        if (entry.pending_lanes) return false;
        for (auto bits = entry.arrived_lanes; bits; bits &= bits - 1) {
            auto& thread = w.threads[std::countr_zero(bits)];
            if (!thread.exited) thread.active = true;
        }
        return true;
    });
}

Status Interpreter::do_bsync(WarpState& w, const DecodedInstruction& inst,
                             std::uint64_t pc, std::uint32_t mask,
                             std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    const auto barreg = static_cast<unsigned>(ops.value("barReg"));
    const auto pp = ops.find({"Pp"});
    const bool peel = inst.mnemonic == isa::Mnemonic::kBREAK;
    auto it = std::find_if(w.sync_stack.rbegin(), w.sync_stack.rend(),
                           [&](const auto& e) { return e.barrier_register == barreg; });
    if (it == w.sync_stack.rend()) {
        if (fault)
            *fault = Fault(FaultKind::kUnsupportedInstruction,
                           std::string(peel ? "BREAK" : "BSYNC") + " B" +
                           std::to_string(barreg) + " with no matching BSSY entry")
                         .set_warp(w.warp_id).set_pc(pc);
        return Status::failure(Error::internal("unarmed convergence barrier"));
    }
    // BREAK peels just the participating lanes that take it. It never
    // branches. Arrivals retain their own PC, advanced by execute_group.
    for (auto bits = mask & it->pending_lanes; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        if (!ops.pred(pp, lane)) continue;
        const auto bit = 1u << lane;
        w.threads[lane].rpc = env_.code_base + pc + (peel ? 16 : 0);
        it->pending_lanes &= ~bit;
        if (peel) {
            it->participating_lanes &= ~bit;
        } else {
            it->arrived_lanes |= bit;
            w.threads[lane].active = false;
        }
    }
    converge_completed_sync(w);
    return Status::success();
}

// WARPSYNC joins at the issuing PC with a programmer-specified member
// mask. A disjoint subset can have its own live barrier at the same PC.
// BSSY names B0..B15. Reserve a separate tag for these anonymous waits.
Status Interpreter::do_warpsync(WarpState& w, const DecodedInstruction& inst,
                                std::uint64_t pc, std::uint32_t mask,
                                std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    auto pp = ops.find({"Pp"});
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        if (!ops.pred(pp, lane)) mask &= ~(1u << lane);
    }
    if (inst.mnemonic == isa::Mnemonic::kENDCOLLECTIVE) {
        w.collective_mask &= ~mask;
        return Status::success();
    }
    auto src = ops.find({"Ra"});
    std::uint32_t live = 0;
    for (unsigned lane = 0; lane < kLanesPerWarp; ++lane)
        if (!w.threads[lane].exited) live |= 1u << lane;
    const bool collective = ops.modifier_type("div") == "COLLECTIVEONLY";
    while (mask) {
        const unsigned lane = std::countr_zero(mask);
        const auto members = src ? ops.u32(src, lane) & live : live;
        if (!(members & (1u << lane))) {
            if (fault)
                *fault = Fault(FaultKind::kInvalidInstruction,
                               "WARPSYNC mask excludes executing lane")
                             .set_warp(w.warp_id).set_pc(pc).set_active_mask(mask);
            return Status::failure(Error::internal("invalid WARPSYNC mask"));
        }
        std::uint32_t arrived = 0;
        for (auto bits = mask & members; bits; bits &= bits - 1) {
            const unsigned l = std::countr_zero(bits);
            if (!src || (ops.u32(src, l) & live) == members) arrived |= 1u << l;
        }
        if (!src)
            for (auto bits = arrived; bits; bits &= bits - 1)
                w.threads[std::countr_zero(bits)].rpc = env_.code_base + pc;
        mask &= ~arrived;
        if (collective) w.collective_mask |= arrived;
        if (arrived == members) continue;
        constexpr auto tag = UINT32_MAX;
        auto it = std::find_if(w.sync_stack.begin(), w.sync_stack.end(), [&](const auto& entry) {
            return entry.barrier_register == tag && entry.return_pc == pc + 16 &&
                   (entry.participating_lanes & live) == members;
        });
        if (it == w.sync_stack.end()) {
            w.sync_stack.push_back({pc + 16, pc + 16, tag, members, members, 0});
            it = w.sync_stack.end() - 1;
        }
        it->pending_lanes &= ~arrived;
        it->arrived_lanes |= arrived;
        for (auto bits = arrived; bits; bits &= bits - 1)
            w.threads[std::countr_zero(bits)].active = false;
    }
    converge_completed_sync(w);
    return Status::success();
}

Status Interpreter::do_exit(WarpState& w, const DecodedInstruction& inst,
                            std::uint32_t mask, std::uint64_t pc) {
    (void)pc;
    Operands ops(inst, w, *memory_);
    const auto pp = ops.find({"Pp"});
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        if (!ops.pred(pp, lane)) continue;
        auto& t = w.threads[lane];
        t.exited = true;
        t.active = false;
        for (auto& e : w.sync_stack) {
            e.pending_lanes &= ~(1u << lane);
            e.arrived_lanes &= ~(1u << lane);
        }
    }
    converge_completed_sync(w);
    if (cluster_topology_ || w.cluster_barrier.arrived) advance_cluster(w);
    return Status::success();
}

Status Interpreter::do_bar(WarpState& w, const DecodedInstruction& inst,
                           std::uint32_t mask, std::uint64_t pc,
                           std::optional<Fault>* fault) {
    (void)mask;
    (void)pc;
    (void)fault;
    // BAR.SYNC n: all participating warps arrive at barrier n; the warp
    // waits (suspended) until every warp in the CTA has arrived.

    // BAR3 (RED/SCAN forms) vs BAR2 (ARV/SYNC forms): the barrier-id field is
    // a typed member of the concrete struct — select by variant class.
    const bool is_bar3 =
        inst.variant_class == isa::VariantClass::kbar__RED_II_optionalCount_II ||
        inst.variant_class == isa::VariantClass::kbar__RED_IR_optionalCount_IR ||
        inst.variant_class == isa::VariantClass::kbar__RED_RI_optionalCount_RI ||
        inst.variant_class == isa::VariantClass::kbar__RED_RR_RR ||
        inst.variant_class == isa::VariantClass::kbar__RED_dfrBlk_II_optionalCount_II ||
        inst.variant_class == isa::VariantClass::kbar__RED_dfrBlk_IR_optionalCount_IR ||
        inst.variant_class == isa::VariantClass::kbar__RED_dfrBlk_RI_optionalCount_RI ||
        inst.variant_class == isa::VariantClass::kbar__RED_dfrBlk_RR_RR ||
        inst.variant_class == isa::VariantClass::kbar__SCAN_II_II ||
        inst.variant_class == isa::VariantClass::kbar__SCAN_IR_IR ||
        inst.variant_class == isa::VariantClass::kbar__SCAN_RI_RI ||
        inst.variant_class == isa::VariantClass::kbar__SCAN_RR_RR;
    const std::uint64_t bid =
        is_bar3
            ? static_cast<std::uint64_t>(
                  static_cast<const shape::DecodedBAR3*>(&inst)->barname)
            : static_cast<std::uint64_t>(
                  static_cast<const shape::DecodedBAR2*>(&inst)->barname);
    CtaState& cta = ctas_[w.local_cta_id];
    auto& bar = cta.barriers[bid];
    if (std::find(bar.arrived.begin(), bar.arrived.end(), w.warp_id) ==
        bar.arrived.end()) {
        bar.arrived.push_back(w.warp_id);
    }
    const std::uint64_t total_threads = static_cast<std::uint64_t>(
        env_.block[0]) * env_.block[1] * env_.block[2];
    const int nwarps = static_cast<int>((total_threads + kLanesPerWarp - 1) /
                                        kLanesPerWarp);
    if (static_cast<int>(bar.arrived.size()) >= nwarps) {
        // All warps arrived: release every warp suspended at this barrier.
        // Phase 6 Step 2D: the barrier establishes happens-before across all
        // participating warps (race detector merges their clocks).  Buffered
        // as a race event so it is replayed in deterministic order.
        if (race_detector_ && race_detector_->enabled()) {
            std::vector<std::uint32_t> warps;
            for (int wi = 0; wi < nwarps; ++wi) warps.push_back(
                static_cast<std::uint32_t>(wi));
            RaceEvent ev;
            ev.kind = RaceEvent::kCtaBarrier;
            ev.cta = static_cast<std::uint32_t>(cta.cta_id);
            ev.sm = sm_of_cta(static_cast<std::uint32_t>(cta.cta_id));
            ev.ordinal = race_ordinal_[ev.cta]++;
            ev.warps = std::move(warps);
            race_log_.push_back(std::move(ev));
        }
        bar.arrived.clear();
        for (auto& ws : cta.warps) {
            if (ws.waiting_barrier == static_cast<int>(bid)) {
                for (auto& t : ws.threads) {
                    if (t.exited) continue;
                    t.active = true;  // resume
                }
                ws.waiting_barrier = -1;
            }
        }
        return Status::success();
    }
    // Suspend this warp at the barrier: its active lanes stop being
    // runnable until released by the last arrival.
    w.waiting_barrier = static_cast<int>(bid);
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (w.threads[lane].active && !w.threads[lane].exited) {
            w.threads[lane].active = false;  // suspended at barrier
        }
    }
    return Status::success();
}

Status Interpreter::do_elect(WarpState& w, std::uint32_t mask,
                             const DecodedInstruction& inst) {
    // ELECT Pu, URd, Pp: leader election — lowest active lane with Pp.
    // Roles: [Pu, URd, <Pp|URa>] (the third role is Pp on the Pp form,
    // URa on the source form).
    const shape::OperandValue* pu = nullptr;
    const shape::OperandValue* urd = nullptr;
    const shape::OperandValue* src = nullptr;
    if (inst.variant_class == isa::VariantClass::kelect_Pp_) {
        const auto& d = *static_cast<const shape::DecodedELECT3_0*>(&inst);
        pu = &d.Pu; urd = &d.URd; src = &d.Pp;
    } else {
        const auto& d = *static_cast<const shape::DecodedELECT3_1*>(&inst);
        pu = &d.Pu; urd = &d.URd; src = &d.URa;
    }
    const bool has_pp =
        static_cast<shape::OperandKind>(src->kind) ==
        shape::OperandKind::kPredicate;
    const std::uint64_t r =
        static_cast<std::uint64_t>(shape::operand_value_as_i64(*urd));
    int leader = -1;
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (!(mask & (1u << lane))) continue;
        const ThreadState& t = w.threads[lane];
        bool p = false;
        if (has_pp) read_pred_ov(t, *src, &p);
        if (p) { leader = lane; break; }
    }
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (!(mask & (1u << lane))) continue;
        ThreadState& t = w.threads[lane];
        if (!t.active || t.exited) continue;
        const bool is_leader = (lane == leader);
        write_pred_ov(t, *pu, is_leader);
        // URd = leader lane id for all lanes.
        if (r < kNumUrs)
            w.ur[r] = static_cast<std::uint32_t>(leader);
    }
    return Status::success();
}


}  // namespace semu
