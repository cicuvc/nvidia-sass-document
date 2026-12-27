#include <semu/interpreter/interpreter.hpp>

#include "ready_warps.hpp"

#include <algorithm>
#include <bit>
#include <cassert>
#include <cstdint>
#include <limits>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace semu {
namespace {

// In an armed BSSY region, a fall-through path can catch up to the
// taken path's PC and still issue as a separate group. In particular a
// single static BAR.ARV can post two events. BSYNC releases the joined
// mask. An explicit handoff can also reunite groups at a common PC.
std::uint32_t continuing_group(const WarpState& w, std::uint32_t group) {
    if (w.sync_stack.empty()) return group;
    const auto continuing = group & w.preferred_lanes;
    if (continuing == group || !(continuing & w.issue_mask)) return group;
    for (const auto& e : w.sync_stack)
        if (e.pending_lanes & continuing) group &= continuing | ~e.pending_lanes;
    return group;
}

// Uniform registers are warp-wide. Alternating divergent paths at every
// instruction can replace a 64-bit constant between its two UMOVs and
// the eventual consumer. Pick one path, then include all lanes at its PC.
std::uint32_t functional_group(const WarpState& w, std::uint32_t live, std::uint64_t& pc) {
    assert(live);
    const auto preferred = live & w.preferred_lanes;
    pc = w.threads[std::countr_zero(preferred ? preferred : live)].pc;
    std::uint32_t group = 0;
    for (auto bits = live; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        if (w.threads[lane].pc == pc) group |= 1u << lane;
    }
    return continuing_group(w, group);
}

// A suspended warp has no runnable lanes but still owns live state.
bool finished(const WarpState& w) {
    for (const auto& e : w.sync_stack)
        if (e.pending_lanes || e.arrived_lanes) return false;
    for (const auto& t : w.threads)
        if (!t.exited) return false;
    return true;
}

}  // namespace

launch::ReadyWarps::ReadyWarps(std::span<CtaState> ctas)
    : ctas_(ctas), rows_(ctas.size()), warps_(ctas.empty() ? 0 : ctas.front().warps.size()) {
    reset();
}

void launch::ReadyWarps::reset() {
    // A fresh grid or a new streaming slot has at least one live lane per warp.
    const auto ready = static_cast<std::uint32_t>((std::uint64_t{1} << warps_) - 1);
    count_ = rows_.size() * warps_;
    previous_ = rows_.size();
    for (std::size_t i = 1; i <= rows_.size(); ++i)
        rows_[i - 1] = {ready, 0, (i & -i) * warps_};
}

void launch::ReadyWarps::update() {
    // Only the issuer can suspend or exit. BAR, EXIT and warpgroup
    // instructions may also wake previously suspended peers in this CTA.
    // Cross-CTA rendezvous are handled by the full scheduler.
    auto& row = rows_[previous_];
    auto& warps = ctas_[previous_].warps;
    const auto& t = warps[previous_warp_].threads[witness_];
    auto check = row.suspended;
    if (!t.active || t.exited) check |= 1u << previous_warp_;
    if (!check) return;
    const auto before = std::popcount(row.ready);
    for (; check; check &= check - 1) {
        const auto i = std::countr_zero(check);
        auto& w = warps[i];
        if (std::ranges::any_of(w.threads, [](const auto& lane) {
                return lane.active && !lane.exited;
            })) {
            row.ready |= 1u << i;
            row.suspended &= ~(1u << i);
        } else {
            row.ready &= ~(1u << i);
            w.done = w.waiting_barrier < 0 && finished(w);
            if (w.done) row.suspended &= ~(1u << i);
            else row.suspended |= 1u << i;
        }
    }
    const auto after = std::popcount(row.ready);
    if (before == after) return;
    count_ = count_ - before + after;
    for (auto i = previous_ + 1; i <= rows_.size(); i += i & -i) {
        auto& count = rows_[i - 1].count;
        count = count - before + after;
    }
}

bool launch::ReadyWarps::next(std::uint64_t& cursor, int& cta, int& warp,
                              std::uint64_t& pc, std::uint32_t& mask) {
    if (previous_ < rows_.size()) update();
    if (!count_) return false;
    auto rank = cursor % count_;
    cursor = rank + 1 == count_ ? 0 : rank + 1;
    if (count_ == rows_.size() * warps_) {
        cta = static_cast<int>(rank / warps_);
        warp = static_cast<int>(rank % warps_);
    } else {
        // Find the CTA containing this rank in O(log CTAs), then select
        // one of at most 32 ready bits in the CTA. Rank is relative to the
        // new set of warps, just as in next_group after a barrier release.
        std::size_t row = 0;
        for (auto width = std::bit_floor(rows_.size()); width; width >>= 1) {
            const auto next = row + width;
            if (next <= rows_.size() && rows_[next - 1].count <= rank) {
                rank -= rows_[next - 1].count;
                row = next;
            }
        }
        auto bits = rows_[row].ready;
        for (; rank; --rank) bits &= bits - 1;
        cta = static_cast<int>(row);
        warp = std::countr_zero(bits);
    }
    const auto& w = ctas_[cta].warps[warp];
    std::uint32_t live = 0;
    for (int lane = 0; lane < kLanesPerWarp; ++lane)
        if (w.threads[lane].active && !w.threads[lane].exited) live |= 1u << lane;
    mask = functional_group(w, live, pc);
    previous_ = cta;
    previous_warp_ = warp;
    witness_ = std::countr_zero(mask);
    return true;
}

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
                if (ws.waiting_barrier >= 0) scan.any_barrier_wait = true;
                else if (finished(ws)) ws.done = true;
                else scan.any_stalled = true;
                continue;
            }
            // A Blackwell warp may keep runnable lanes while waiting at BAR.
            // Check the selected PC before evaluating any lane predicate,
            // consuming a req, advancing the PC or recording an issue.
            const auto offer = [&](std::uint64_t pc, std::uint32_t mask) {
                if (mechanism_ && ws.waiting_barrier >= 0) {
                    const auto i = pc / 16;
                    if (i >= kernel_.predecoded.size() || !kernel_.predecoded[i].inst ||
                        mechanism_->ready_cycle(ws, sm_of_cta(ws.cta_id), warp_linear_id(ws),
                                                *kernel_.predecoded[i].inst, mask) == UINT64_MAX) {
                        scan.any_barrier_wait = true;
                        return;
                    }
                }
                // A filter-excluded runnable warp still proves the launch is live.
                scan.any_runnable = true;
                if (passes_filter) scan.groups.push_back({ci, wi, pc, mask});
            };
            if (!divergent) {
                offer(first_pc, continuing_group(ws, live_mask));
                continue;
            }
            if (!mechanism_) {
                const auto mask = functional_group(ws, live_mask, first_pc);
                offer(first_pc, mask);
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
                const auto group = continuing_group(ws, mask);
                if (group & preferred) offer(pc, group);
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
            // ARV can contribute without blocking. Divergent senders can
            // contribute more than once, even at the same static PC.
            const auto found = cta.barriers.find(bid);
            const auto* bar = found == cta.barriers.end() ? nullptr : &found->second;
            const auto target = bar ? bar->target_events(cta) : cta.warps.size();
            const auto events = bar ? bar->arrived.size() : warps.size();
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
                std::to_string(events) + "/" + std::to_string(target) +
                " arrival events, waiting warps (ids: ";
            for (std::size_t i = 0; i < warps.size(); ++i) {
                if (i) msg += ",";
                msg += std::to_string(warps[i]);
            }
            msg += "); exited warps: ";
            for (std::size_t i = 0; i < exited_warps.size(); ++i) {
                if (i) msg += ",";
                msg += std::to_string(exited_warps[i]);
            }
            Fault f(FaultKind::kBarrierDeadlock, msg);
            f.set_kernel(kernel_.symbol_name)
                .set_cta(cta.cta_id)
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
