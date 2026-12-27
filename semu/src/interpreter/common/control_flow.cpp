// Warp convergence and exits.
#include "operands.hpp"

#include <algorithm>
#include <bit>

namespace semu {
namespace {
constexpr auto warp_sync_tag = UINT32_MAX;
}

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
        if (entry.barrier_register == warp_sync_tag && entry.arrived_lanes)
            record_mbarrier(w, entry.arrived_lanes, ctas_[w.local_cta_id], 0,
                            MbarrierSync::Kind::kWarpSync);
        w.preferred_lanes |= entry.arrived_lanes;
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
        if (arrived == members) {
            record_mbarrier(w, members, ctas_[w.local_cta_id], 0, MbarrierSync::Kind::kWarpSync);
            continue;
        }
        auto it = std::find_if(w.sync_stack.begin(), w.sync_stack.end(), [&](const auto& entry) {
            return entry.barrier_register == warp_sync_tag && entry.return_pc == pc + 16 &&
                   (entry.participating_lanes & live) == members;
        });
        if (it == w.sync_stack.end()) {
            w.sync_stack.push_back({pc + 16, pc + 16, warp_sync_tag, members, members, 0});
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
    auto& cta = ctas_[w.local_cta_id];
    for (const auto& [id, bar] : cta.barriers)
        if (!bar.arrived.empty() && !bar.expected) advance_barrier(cta, id, w);
    if (cluster_topology_ || w.cluster_barrier.arrived) advance_cluster(w);
    return Status::success();
}

}  // namespace semu
