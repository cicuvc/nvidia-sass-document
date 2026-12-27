#include <semu/interpreter/interpreter.hpp>

#include <bit>
#include <cstdint>
#include <limits>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace semu {
namespace {

// Uniform registers are warp-wide. Alternating divergent paths at every
// instruction can replace a 64-bit constant between its two UMOVs and
// the eventual consumer. Pick one path, then include all lanes at its PC.
std::uint32_t functional_group(const WarpState& w, std::uint32_t live, std::uint64_t& pc) {
    const auto preferred = live & w.preferred_lanes;
    pc = w.threads[std::countr_zero(preferred ? preferred : live)].pc;
    std::uint32_t group = 0;
    for (auto bits = live; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        if (w.threads[lane].pc == pc) group |= 1u << lane;
    }
    return group;
}

}  // namespace

Interpreter::ScheduleScan Interpreter::scan_schedule(
    const ScheduleFilter* eligible) {
    ScheduleScan scan;
    for (std::size_t ci = 0; ci < ctas_.size(); ++ci) {
        auto& cta = ctas_[ci];
        for (std::size_t wi = 0; wi < cta.warps.size(); ++wi) {
            auto& ws = cta.warps[wi];
            if (ws.done) continue;
            // Phase 7: schedule filter (warp step) — skip ineligible warps.
            // Whether a warp passes the filter must not change the launch-
            // done determination below, so the runnable test is done
            // unconditionally.
            const bool passes_filter =
                !eligible ||
                (*eligible)(static_cast<std::uint32_t>(cta.cta_id),
                            static_cast<std::uint32_t>(ws.warp_id));
            // Most warps have one active PC. Group those lanes in the
            // scan itself, without allocating a map for each candidate.
            std::uint64_t first_pc = 0;
            std::uint32_t live_mask = 0;
            bool divergent = false;
            for (int lane = 0; lane < kLanesPerWarp; ++lane) {
                const auto& thread = ws.threads[lane];
                if (!thread.active || thread.exited) continue;
                if (!live_mask) first_pc = thread.pc;
                else if (thread.pc != first_pc) divergent = true;
                live_mask |= 1u << lane;
            }
            if (!live_mask) {
                // A warp with live lanes is never done; sync-wait lanes are
                // active=false but not exited, so any_live stays true for
                // them via the !exited test above.  A warp whose lanes are
                // all either exited or suspended at a named barrier or a
                // sync-wait waits for the release; only truly all-exited
                // warps become done.
                if (ws.waiting_barrier < 0) {
                    bool any_sync_wait = false;
                    for (const auto& e : ws.sync_stack) {
                        if (e.pending_lanes != 0 || e.arrived_lanes != 0) {
                            any_sync_wait = true;
                            break;
                        }
                    }
                    if (!any_sync_wait) {
                        bool all_exited = true;
                        for (int l = 0; l < kLanesPerWarp; ++l) {
                            if (!ws.threads[l].exited) {
                                all_exited = false;
                                break;
                            }
                        }
                        if (all_exited) ws.done = true;
                        else scan.any_stalled = true;  // warpgroup rendezvous
                    } else {
                        // A warp stuck in a sync-wait with no live lanes
                        // (its participants exited or never arrive) is a
                        // no-progress launch, never a clean completion.
                        scan.any_stalled = true;
                    }
                } else {
                    scan.any_barrier_wait = true;
                }
                continue;
            }
            // This warp has live runnable lanes: the launch is NOT done (the
            // flag is set before the filter so a filtered-out focus warp still
            // proves there is runnable work elsewhere).
            scan.any_runnable = true;
            if (!passes_filter) continue;
            if (!divergent) {
                scan.groups.push_back(ScheduleScan::Group{ci, wi, first_pc, live_mask});
                continue;
            }
            if (!mechanism_) {
                const auto mask = functional_group(ws, live_mask, first_pc);
                scan.groups.push_back(ScheduleScan::Group{ci, wi, first_pc, mask});
                continue;
            }
            // Keep mechanism candidates sorted by PC for round-robin ties.
            std::map<std::uint64_t, std::uint32_t> by_pc;
            for (auto lanes = live_mask; lanes; lanes &= lanes - 1) {
                const auto lane = std::countr_zero(lanes);
                by_pc[ws.threads[lane].pc] |= 1u << lane;
            }
            const auto preferred = mechanism_->preferred_lanes(ws, live_mask);
            for (const auto& [pc, mask] : by_pc) {
                if (mask & preferred)
                    scan.groups.push_back(ScheduleScan::Group{ci, wi, pc, mask});
            }
        }
    }
    return scan;
}

bool Interpreter::next_group(int* cta_out, int* warp_out,
                             std::uint64_t* pc_out,
                             std::uint32_t* mask_out,
                             const ScheduleFilter* eligible,
                             bool* eligible_blocked) {
    // Round-robin among the paths eligible for this issue.
    const ScheduleScan scan = scan_schedule(eligible);
    if (scan.groups.empty()) {
        // No group passed the filter.  Distinguish "focus excluded a live
        // launch" (Blocker, Phase 7 re-review) from "launch truly done":
        // `any_runnable` is true exactly when some runnable group exists that
        // the filter vetoed, i.e. clearing the filter would make progress.
        if (eligible_blocked) *eligible_blocked = scan.any_runnable;
        return false;
    }
    // Mechanism mode can deliberately retain a divergent path inside a
    // warp. Round-robin is among the remaining eligible groups.
    const std::uint64_t start = rr_ % scan.groups.size();
    std::size_t selected = start;
    std::uint32_t ready = scan.groups[selected].mask;
    if (mechanism_) {
        // Earliest-ready issue across all SMs. Only a tie on the same
        // subcore can honor a handoff or continue a dense B200 stream.
        const auto now = mechanism_->current_cycle();
        auto earliest = std::numeric_limits<std::uint64_t>::max();
        bool yielded = false;
        std::optional<std::uint64_t> preferred;
        for (std::size_t i = 0; i < scan.groups.size(); ++i) {
            auto pos = (start + i) % scan.groups.size();
            const auto& candidate = scan.groups[pos];
            auto idx = candidate.pc / 16;
            if (candidate.pc % 16 || idx >= kernel_.predecoded.size() ||
                !kernel_.predecoded[idx].inst) {
                selected = pos;  // execute_group will report the invalid PC
                ready = candidate.mask;
                break;
            }
            // Even after finding a winner, check all remaining PCs above.
            if (earliest == now && !yielded && !preferred) continue;
            const auto& w = ctas_[candidate.cta].warps[candidate.warp];
            const auto linear = warp_linear_id(w);
            if (earliest == now && !yielded && preferred != linear) continue;
            const auto sm = sm_of_cta(w.cta_id);
            const auto time = mechanism_->ready_cycle(
                w, sm, linear, *kernel_.predecoded[idx].inst, candidate.mask);
            if (time > earliest || (time == earliest && !yielded && preferred != linear)) continue;
            const auto mask = mechanism_->runnable_mask(w, candidate.mask, time);
            const bool defer = mechanism_->yielded(w, mask);
            if (time == earliest) {
                // A handoff cannot reorder a simultaneous issue on a
                // different scheduler or another SM.
                const auto& prev = scan.groups[selected];
                const auto& other = ctas_[prev.cta].warps[prev.warp];
                if (defer || sm != sm_of_cta(other.cta_id) ||
                    linear % 4 != warp_linear_id(other) % 4) continue;
            }
            selected = pos;
            earliest = time;
            yielded = defer;
            preferred = mechanism_->preferred_peer(sm, linear, time);
            ready = mask;
        }
    }
    const ScheduleScan::Group& g = scan.groups[selected];
    rr_ = (selected + 1) % scan.groups.size();
    *cta_out = static_cast<int>(g.cta);
    *warp_out = static_cast<int>(g.warp);
    *pc_out = g.pc;
    *mask_out = ready;
    return true;
}

// Phase 7 re-review (round 2, Blocker-2): classify why no group is runnable.
ExecutionTerminalState Interpreter::terminal_state(
    const ScheduleFilter* eligible) {
    const ScheduleScan scan = scan_schedule(eligible);
    if (!scan.groups.empty())
        return ExecutionTerminalState::kRunning;
    if (scan.any_runnable)
        return ExecutionTerminalState::kFocusBlocked;
    if (scan.any_barrier_wait)
        return ExecutionTerminalState::kBarrierDeadlock;
    if (scan.any_stalled)
        return ExecutionTerminalState::kNoProgress;
    return ExecutionTerminalState::kDone;
}

// The descriptive barrier-deadlock fault (first stuck CTA/barrier), shared by
// the normal runner and the debugger so both report the identical message.
std::optional<Fault> Interpreter::barrier_deadlock_fault() const {
    for (const auto& cta : ctas_) {
        // Collect waiting warps per barrier id within this CTA.
        std::map<int, std::vector<int>> waiting_by_bar;
        for (const auto& ws : cta.warps) {
            if (ws.waiting_barrier >= 0)
                waiting_by_bar[ws.waiting_barrier].push_back(ws.warp_id);
        }
        if (waiting_by_bar.empty()) continue;
        const int nwarps = static_cast<int>(cta.warps.size());
        for (const auto& [bid, warps] : waiting_by_bar) {
            // Participants expected = all warps that did NOT exit early.
            std::vector<int> exited_warps;
            for (int w = 0; w < nwarps; ++w) {
                bool any_live = false;
                for (const auto& t : cta.warps[w].threads) {
                    if (!t.exited) { any_live = true; break; }
                }
                if (!any_live) exited_warps.push_back(w);
            }
            std::string msg =
                "barrier deadlock in CTA " + std::to_string(cta.cta_id) +
                " at barrier " + std::to_string(bid) + ": " +
                std::to_string(warps.size()) + "/" +
                std::to_string(nwarps) + " warps arrived/waiting (ids: ";
            for (std::size_t i = 0; i < warps.size(); ++i) {
                if (i) msg += ",";
                msg += std::to_string(warps[i]);
            }
            msg += "); exited without arriving: ";
            for (std::size_t i = 0; i < exited_warps.size(); ++i) {
                if (i) msg += ",";
                msg += std::to_string(exited_warps[i]);
            }
            msg += "; expected participants " + std::to_string(nwarps);
            Fault f(FaultKind::kBarrierDeadlock, msg);
            f.set_kernel(kernel_.symbol_name)
                .set_warp(static_cast<std::uint32_t>(warps[0]));
            return f;
        }
    }
    return std::nullopt;
}


bool Interpreter::next_fast_group(int* cta, int* warp, std::uint64_t* pc,
                                  std::uint32_t* mask) {
    if (ctas_.empty()) return false;
    const std::size_t per_cta = ctas_.front().warps.size();
    const std::size_t count = ctas_.size() * per_cta;
    for (std::size_t scanned = 0; scanned < count; ++scanned) {
        auto id = rr_++;
        if (rr_ == count) rr_ = 0;
        auto& ws = ctas_[id / per_cta].warps[id % per_cta];
        if (ws.done || ws.waiting_barrier >= 0) continue;
        std::uint32_t runnable = 0;
        bool exited = true;
        for (int i = 0; i < kLanesPerWarp; ++i) {
            const auto& t = ws.threads[i];
            if (!t.exited) {
                exited = false;
                if (t.active) runnable |= 1u << i;
            }
        }
        if (!runnable) {
            ws.done = exited;
            continue;
        }
        *mask = functional_group(ws, runnable, *pc);
        *cta = static_cast<int>(id / per_cta);
        *warp = static_cast<int>(id % per_cta);
        return true;
    }
    return false;
}

}  // namespace semu
