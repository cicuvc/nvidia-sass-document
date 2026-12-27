#pragma once

#include <semu/interpreter/interpreter.hpp>

#include <algorithm>
#include <stdexcept>
#include <tuple>

#include "../src/interpreter/common/matrix.hpp"

namespace semu_test::simd {

using semu::Word128;

// assemble_flat(...;[7:7:{}:5:1]), sm120. Use the actual decoder so a test
// also checks shape selection, predicate flags, source kinds and modifiers.
inline constexpr Word128 tid{0x0000000000007919, 0x000fca0000002100}; // S2R R0, SR_TID.X
inline constexpr Word128 lt13{0x0000000d0000780c, 0x000fca0003f01070}; // P0 = R0 < 13
inline constexpr Word128 one{0x3f80000000017802, 0x000fca0000000f00}; // R1 = 1.0
inline constexpr Word128 half{0x3f00000000027802, 0x000fca0000000f00}; // R2 = 0.5
inline constexpr Word128 two{0x4000000000037802, 0x000fca0000000f00}; // R3 = 2.0
inline constexpr Word128 from_tid{0x0000000000047202, 0x000fca0000000f00}; // MOV R4, R0
inline constexpr Word128 fma{0x0000000201037223, 0x000fca0000000003}; // R3 = R1 * R2 + R3
inline constexpr Word128 pred_fma{0x0000000201030223, 0x000fca0000000003}; // @P0 FFMA
inline constexpr Word128 add{0x0000000104047810, 0x000fca0007ffe0ff}; // R4 += 1
inline constexpr Word128 pred_add{0x0000000104048810, 0x000fca0007ffe0ff}; // @!P0 IADD3
inline constexpr Word128 mad{0x0000000400047224, 0x000fca00078e0203}; // R4 = R0 * R4 + R3
inline constexpr Word128 stop{0x000000000000794d, 0x000fca0003800000}; // EXIT

inline semu::Kernel kernel(const std::vector<Word128>& words,
                           semu::Architecture arch = semu::Architecture::kSm120) {
    semu::Kernel k;
    k.symbol_name = "simd_test";
    k.architecture = arch;
    k.text_size = words.size() * 16;
    for (const auto& word : words) {
        const auto decoded = semu::Decoder::instance(arch).decode(word);
        if (!decoded.is_unique())
            throw std::runtime_error("invalid SIMD fixture at instruction " +
                                     std::to_string(k.predecoded.size()));
        auto& slot = k.predecoded.emplace_back();
        slot.pc = (k.predecoded.size() - 1) * 16;
        slot.lo = word.lo;
        slot.hi = word.hi;
        slot.unique = true;
        slot.inst = decoded.instruction().clone();
        slot.inst->pc = slot.pc;
    }
    return k;
}

inline semu::RunOptions options(semu::FastBackend backend) {
    semu::RunOptions opts;
    opts.mode = semu::ExecutionMode::kFast;
    opts.fast_fp_fallback = semu::FastFpFallback::kNone;
    opts.fast_backend = backend;
    return opts;
}

inline bool same_synchronization(const semu::CtaState& x, const semu::CtaState& y) {
    // The shared byte image alone omits cached changes to logical mbarriers.
    auto mbarrier = [](const auto& s) {
        return std::tie(s.initialized, s.invalid, s.corrupted, s.locked, s.expected,
                        s.pending, s.pending_tx, s.phase, s.reserved);
    };
    auto arrival = [](const auto& a) {
        return std::tie(a.lanes, a.votes, a.arrive_only, a.complete);
    };
    auto named = [&](const auto& a, const auto& b) {
        return a.expected == b.expected && a.arrived == b.arrived &&
               a.armed == b.armed && a.reduction == b.reduction &&
               std::ranges::equal(a.participants, b.participants, {}, arrival, arrival);
    };
    auto copy = [](const auto& c) { return std::tie(c.committed_bytes, c.lane); };
    auto group = [&](const auto& a, const auto& b) {
        return a.committed_bytes == b.committed_bytes && a.warp_id == b.warp_id &&
               a.scoreboard == b.scoreboard && a.sealed == b.sealed &&
               std::ranges::equal(a.copies, b.copies, {}, copy, copy);
    };
    auto same_map = [](const auto& a, const auto& b, auto equal) {
        return std::ranges::equal(a, b, [&](const auto& l, const auto& r) {
            return l.first == r.first && equal(l.second, r.second);
        });
    };
    return same_map(x.mbarriers, y.mbarriers, [&](const auto& a, const auto& b) {
               return mbarrier(a) == mbarrier(b);
           }) &&
           same_map(x.barriers, y.barriers, named) &&
           x.sb_group_count == y.sb_group_count &&
           group(x.async_open, y.async_open) &&
           same_map(x.async_open_by_warp, y.async_open_by_warp, group) &&
           std::ranges::equal(x.async_groups, y.async_groups, group);
}

inline bool same_matrix(const semu::CtaState& x, const semu::CtaState& y) {
    if (!x.matrix || !y.matrix) return x.matrix == y.matrix;
    const auto& left = *x.matrix;
    const auto& right = *y.matrix;
    auto group = [](const auto& g) { return std::tie(g.pc, g.arrived, g.pending); };
    if (left.sws != right.sws || left.tmem.has_value() != right.tmem.has_value() ||
        (left.tmem && left.tmem->words != right.tmem->words) ||
        !std::ranges::equal(left.groups, right.groups, {}, group, group) ||
        left.collectors.size() != right.collectors.size()) return false;
    for (const auto& [slot, tile] : left.collectors) {
        const auto it = right.collectors.find(slot);
        if (it == right.collectors.end() || tile.count != it->second.count ||
            tile.elements != it->second.elements) return false;
    }
    return true;
}

inline bool same_warp(const semu::WarpState& x, const semu::WarpState& y) {
    auto cluster = [](const auto& s) {
        return std::tie(s.arrived, s.waiting, s.token, s.released, s.ordered, s.aligned);
    };
    auto entry = [](const auto& s) {
        return std::tie(s.return_pc, s.reconverge_pc, s.barrier_register,
                        s.participating_lanes, s.pending_lanes, s.arrived_lanes);
    };
    return x.ur == y.ur && x.upred == y.upred && x.done == y.done &&
           x.active_lanes == y.active_lanes && x.waiting_barrier == y.waiting_barrier &&
           x.barrier_result == y.barrier_result && x.opt_stack == y.opt_stack &&
           x.shared_top == y.shared_top && x.shared_committed_top == y.shared_committed_top &&
           x.register_limit == y.register_limit && x.local_backing == y.local_backing &&
           x.local == y.local && x.lane_local == y.lane_local &&
           cluster(x.cluster_barrier) == cluster(y.cluster_barrier) &&
           std::ranges::equal(x.sync_stack, y.sync_stack, {}, entry, entry);
}

// Compare visible state outside the timed interval, excluding scheduler
// ticks and issue counts. The polling check validates PC counts separately.
inline bool same_architectural_state(const semu::InterpreterResult& a,
                                     const semu::InterpreterResult& b) {
    if (a.ctas.size() != b.ctas.size() || a.approximate != b.approximate ||
        a.device_stdout != b.device_stdout ||
        a.device_stdout_truncated != b.device_stdout_truncated ||
        a.limit_reached != b.limit_reached || a.fault.has_value() != b.fault.has_value() ||
        (a.fault && (a.fault->kind() != b.fault->kind() || a.fault->pc() != b.fault->pc())) ||
        a.fast_stats.fast_fp_ops != b.fast_stats.fast_fp_ops ||
        a.fast_stats.precise_fallback_ops != b.fast_stats.precise_fallback_ops ||
        a.fast_stats.ignored_modifier_ops != b.fast_stats.ignored_modifier_ops)
        return false;
    for (std::size_t i = 0; i < a.ctas.size(); ++i) {
        const auto& x = a.ctas[i];
        const auto& y = b.ctas[i];
        if (x.cta_id != y.cta_id || x.warps.size() != y.warps.size() ||
            x.shared != y.shared || x.coordinate_override != y.coordinate_override ||
            x.dependents_released != y.dependents_released || x.register_pool != y.register_pool ||
            !same_synchronization(x, y) || !same_matrix(x, y)) return false;
        for (std::size_t w = 0; w < x.warps.size(); ++w) {
            const auto& wx = x.warps[w];
            const auto& wy = y.warps[w];
            if (!same_warp(wx, wy)) return false;
            for (int lane = 0; lane < semu::kLanesPerWarp; ++lane) {
                const auto& tx = wx.threads[lane];
                const auto& ty = wy.threads[lane];
                if (tx.gpr != ty.gpr || tx.pred != ty.pred || tx.pc != ty.pc ||
                    tx.exited != ty.exited || tx.active != ty.active ||
                    tx.call_depth != ty.call_depth || tx.rpc != ty.rpc ||
                    tx.fault.has_value() != ty.fault.has_value())
                    return false;
            }
        }
    }
    return true;
}

inline bool same_state(const semu::InterpreterResult& a,
                       const semu::InterpreterResult& b) {
    return a.dynamic_instructions == b.dynamic_instructions &&
           same_architectural_state(a, b);
}

}  // namespace semu_test::simd
