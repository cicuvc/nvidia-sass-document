#pragma once

#include <semu/interpreter/interpreter.hpp>

#include <stdexcept>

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

// Full state comparison outside the timed interval. Also used by the unit
// suite to catch a missed guard, partial-warp overwrite or skipped issue.
inline bool same_architectural_state(const semu::InterpreterResult& a,
                                     const semu::InterpreterResult& b) {
    if (a.ctas.size() != b.ctas.size() || a.approximate != b.approximate ||
        a.fast_stats.fast_fp_ops != b.fast_stats.fast_fp_ops ||
        a.fast_stats.precise_fallback_ops != b.fast_stats.precise_fallback_ops ||
        a.fast_stats.ignored_modifier_ops != b.fast_stats.ignored_modifier_ops)
        return false;
    for (std::size_t i = 0; i < a.ctas.size(); ++i) {
        const auto& x = a.ctas[i];
        const auto& y = b.ctas[i];
        if (x.cta_id != y.cta_id || x.warps.size() != y.warps.size()) return false;
        for (std::size_t w = 0; w < x.warps.size(); ++w) {
            const auto& wx = x.warps[w];
            const auto& wy = y.warps[w];
            if (wx.ur != wy.ur || wx.upred != wy.upred) return false;
            for (int lane = 0; lane < semu::kLanesPerWarp; ++lane) {
                const auto& tx = wx.threads[lane];
                const auto& ty = wy.threads[lane];
                if (tx.gpr != ty.gpr || tx.pred != ty.pred || tx.pc != ty.pc ||
                    tx.exited != ty.exited || tx.active != ty.active ||
                    tx.call_depth != ty.call_depth || tx.rpc != ty.rpc)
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
