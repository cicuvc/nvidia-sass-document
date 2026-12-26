#include "operands.hpp"

#include <algorithm>
#include <bit>

namespace semu {

// FIFO group accounting follows notes/sm120/instr/ldgdepbar.md. The
// mechanism model owns the timeline and actual deferred visibility.
void Interpreter::seal_async_group(WarpState& w, int scoreboard) {
    auto& cta = ctas_[w.local_cta_id];
    if (scoreboard < 0 || scoreboard >= static_cast<int>(cta.sb_group_count.size())) return;
    auto& open = cta.open_group(w.warp_id);
    open.warp_id = w.warp_id;
    open.scoreboard = scoreboard;
    open.sealed = true;
    cta.async_groups.push_back(std::move(open));  // empty commits count too
    ++cta.sb_group_count[scoreboard];
    record_mbarrier(w, 0, cta, scoreboard, MbarrierSync::Kind::kCommitCopies);
    open = {};
}

void Interpreter::do_ldgdepbar(WarpState& w, const DecodedInstruction& inst,
                               std::uint64_t) {
    seal_async_group(w, inst.schedule.dst_wr_sb);
}

void Interpreter::drain_async_groups(CtaState& cta, int warp, unsigned waits,
                                     int partial, unsigned keep) {
    if (cta.async_groups.empty()) return;
    if (mechanism_ && partial < 0) {
        // An ordinary req can miss the immediately preceding marker.
        // It still covers any older commits on the same scoreboard.
        const int missed = mechanism_->missed_group_board();
        if (missed >= 0 && (waits & (1u << missed))) {
            waits &= ~(1u << missed);
            partial = missed;
            keep = 1;
        }
    }
    auto& w = cta.warps[warp];
    auto converged = w.issue_mask;
    // The wait is independent of @Pg. A divergent subgroup does not
    // prove that its siblings have reached a common issue point.
    if (race_detector_ && race_detector_->enabled()) {
        for (auto bits = ~converged; bits; bits &= bits - 1)
            if (!w.threads[std::countr_zero(bits)].exited) {
                converged = 0;
                break;
            }
    }
    std::size_t pending = 0;
    if (partial >= 0) {
        for (const auto& group : cta.async_groups)
            if (group.warp_id == warp && group.scoreboard == partial) ++pending;
    }
    std::erase_if(cta.async_groups, [&](const CtaState::AsyncGroup& group) {
        const int sb = group.scoreboard;
        if (group.warp_id != warp || sb < 0 || sb >= 6) return false;
        // An explicit list wait takes precedence over a partial wait.
        if (!(waits & (1u << sb)) && (sb != partial || pending <= keep)) return false;
        if (sb == partial) --pending;
        --cta.sb_group_count[sb];
        record_mbarrier(w, converged, cta, sb, MbarrierSync::Kind::kWaitGroup);
        return true;
    });
}

void Interpreter::do_depbar(WarpState& w, const DecodedInstruction& inst, std::uint64_t) {
    Operands ops(inst, w, *memory_);
    auto count = ops.find({"cnt", "URb"});
    const auto keep = ops.u32(count, 0) & 63u;
    const int partial = static_cast<int>(ops.value("sbidx", -1));
    const auto waits = static_cast<unsigned>(ops.value("scoreboard_list", 0x3f));
    drain_async_groups(ctas_[w.local_cta_id], w.warp_id, waits, partial, keep);
    // A positive threshold need not cover the response of any particular
    // flag load. Only a complete drain can stand in for its ordinary req.
    const unsigned full = waits | (!keep && partial >= 0 && partial < 6 ? 1u << partial : 0);
    if (w.race_local_reads & full)
        record_fence(w, w.issue_mask, "sm", RaceFence::kLocalWait, full);
    if (waits || !keep) memory_->drain();
}

}  // namespace semu
