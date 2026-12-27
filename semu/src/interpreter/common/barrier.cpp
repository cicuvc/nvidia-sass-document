// CTA named barriers. See notes/sm90/instr/{bar,b2r}.md and PTX
// "Parallel Synchronization and Communication Instructions: bar".
// Counted barriers count warp arrivals. An uncounted barrier also tolerates
// an entire warp exiting, even if its siblings were already suspended.
#include "operands.hpp"

#include <algorithm>
#include <bit>

namespace semu {
namespace {

using Sync = MbarrierSync::Kind;

// The shared mbarrier clock namespace uses actual 24-bit byte offsets.
// Give named barriers their own range, separate from the cluster clock.
constexpr std::uint32_t clock_base = 0xf0000000u;

std::uint32_t live_lanes(const WarpState& w) {
    std::uint32_t live = 0;
    for (unsigned lane = 0; lane < kLanesPerWarp; ++lane)
        if (!w.threads[lane].exited) live |= 1u << lane;
    return live;
}

void resume(WarpState& w, std::uint32_t lanes) {
    for (auto bits = lanes; bits; bits &= bits - 1) {
        auto& t = w.threads[std::countr_zero(bits)];
        if (!t.exited) t.active = true;
    }
    w.waiting_barrier = -1;
}

}  // namespace

void Interpreter::advance_barrier(CtaState& cta, std::uint32_t id, WarpState& changed) {
    auto& bar = cta.barriers.at(id);
    auto& arrival = bar.participants[changed.warp_id];
    if (arrival.lanes && !arrival.complete &&
        (arrival.lanes == ~0u || !(live_lanes(changed) & ~arrival.lanes))) {
        arrival.complete = true;
        bar.arrived.push_back(changed.warp_id);
        if (arrival.arrive_only) resume(changed, arrival.lanes);
    }
    if (bar.expected) {
        if (bar.arrived.size() * kLanesPerWarp < bar.expected) return;
    } else {
        // An incomplete warp blocks release as soon as one live lane
        // remains. It need not be runnable or waiting at this barrier.
        for (const auto& warp : cta.warps) {
            if (!bar.participants[warp.warp_id].complete &&
                std::ranges::any_of(warp.threads, [](const auto& t) { return !t.exited; }))
                return;
        }
    }

    // Publish only the clocks captured at arrival. In particular ARV does
    // not publish subsequent stores and does not acquire peer stores.
    record_mbarrier(changed, 0, cta, clock_base + id, Sync::kComplete);
    std::uint32_t votes = 0, count = 0;
    if (bar.reduction >= 0) {
        for (auto wi : bar.arrived) {
            const auto& p = bar.participants[wi];
            votes += std::popcount(p.votes);
            count += std::popcount(p.lanes);
        }
    }
    for (auto wi : bar.arrived) {
        auto& w = cta.warps[wi];
        const auto& p = bar.participants[wi];
        if (p.arrive_only) continue;
        if (bar.reduction == 0) w.barrier_result = votes;
        if (bar.reduction == 1) w.barrier_result = votes == count;
        if (bar.reduction == 2) w.barrier_result = votes != 0;
        record_mbarrier(w, p.lanes, cta, clock_base + id, Sync::kAcquire);
        resume(w, p.lanes);
    }
    bar.arrived.clear();
    bar.participants.clear();
}

Status Interpreter::do_bar(WarpState& w, const DecodedInstruction& inst,
                           std::uint32_t mask, std::uint64_t pc,
                           std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    if (inst.mnemonic == isa::Mnemonic::kB2R) {
        // B2R/R2B save/restore encodings have no known public bit layout.
        if (ops.value("mode") != 1) return do_unsupported(w, inst, pc, mask, fault);
        const auto rd = ops.find({"Rd"}), pu = ops.find({"Pu"});
        for (auto bits = mask; bits; bits &= bits - 1) {
            const int lane = std::countr_zero(bits);
            ops.write(rd, lane, w.barrier_result);
            ops.write_pred(pu, lane, w.barrier_result != 0);
        }
        return Status::success();
    }
    const int mode = ops.value("barmode");
    if (mode == 3) return do_unsupported(w, inst, pc, mask, fault);
    const bool arrive_only = mode == 1;
    const int reduction = mode == 2 ? static_cast<int>(ops.value("op")) : -1;
    const auto b = ops.find({"Rb", "Sb"}), c = ops.find({"Rc", "Sc"});
    // In the RR form both operands name the same source. nvcc packs the
    // count in the high half and the index in the low nibble (bar_reg.cu).
    const bool packed = Operands::kind(b) == Operands::Kind::kRegister &&
                        Operands::kind(c) == Operands::Kind::kRegister;
    const auto operands = [&](unsigned lane) {
        const auto x = ops.u32(b, lane);
        return packed ? std::pair{x & 15u, x >> 16} : std::pair{x, ops.u32(c, lane)};
    };
    const auto first = operands(std::countr_zero(mask));
    const auto [id, count] = first;
    auto reject = [&](const char* why) {
        if (fault) *fault = Fault(FaultKind::kIllegalState, why)
                            .set_pc(pc).set_cta(w.cta_id).set_warp(w.warp_id)
                            .set_active_mask(mask).set_instruction(inst.word);
        return Status::failure(Error::invalid_argument(why));
    };
    if (id >= 16 || count % kLanesPerWarp || (arrive_only && !count) || reduction > 2)
        return reject("illegal named barrier id, count or operation");
    if (mechanism_ && inst.architecture == Architecture::kSm100 && mode == 0 &&
        w.issue_mask != live_lanes(w))
        return reject("sm100 BAR.SYNC reached by a divergent warp");
    std::uint32_t votes = 0;
    // Immediate operands have the same value in every lane. Register
    // forms must still reject non-uniform IDs and counts before arrival.
    const bool registers = Operands::kind(b) == Operands::Kind::kRegister ||
                           Operands::kind(c) == Operands::Kind::kRegister;
    if (registers || reduction >= 0) {
        const auto pp = reduction >= 0 ? ops.find({"Pp"}) : nullptr;
        for (auto bits = mask; bits; bits &= bits - 1) {
            const int lane = std::countr_zero(bits);
            if (registers && operands(lane) != first)
                return reject("nonuniform named barrier id or count");
            if (reduction >= 0 && ops.pred(pp, lane)) votes |= 1u << lane;
        }
    }
    auto& cta = ctas_[w.local_cta_id];
    auto& bar = cta.barriers[id];
    if (bar.participants.empty()) {
        bar.expected = count;
        bar.reduction = reduction;
        bar.participants.resize(cta.warps.size());
    } else if (bar.expected != count || bar.reduction != reduction) {
        return reject("inconsistent count or reduction at named barrier");
    }
    auto& arrival = bar.participants[w.warp_id];
    if ((arrival.lanes & mask) || (arrival.lanes && arrival.arrive_only != arrive_only))
        return reject("duplicate or inconsistent named barrier arrival");
    arrival.lanes |= mask;
    arrival.votes |= votes;
    arrival.arrive_only = arrive_only;
    record_mbarrier(w, mask, cta, clock_base + id, Sync::kRelease);
    if (mask == ~0u) {
        for (auto& t : w.threads) t.active = false;
    } else {
        for (auto bits = mask; bits; bits &= bits - 1)
            w.threads[std::countr_zero(bits)].active = false;
    }
    if (mask == ~0u || arrival.lanes == live_lanes(w)) w.waiting_barrier = static_cast<int>(id);
    advance_barrier(cta, id, w);
    return Status::success();
}

}  // namespace semu
