#include "operands.hpp"
#include "exceptional.hpp"

#include <bit>
#include <semu/fp/fast_fp.hpp>

namespace semu {

Interpreter::Fp32Plan Interpreter::plan_fp32(int op, int rnd,
                                              bool flush) const {
    (void)op;
    Fp32Plan p;
    if (!fast_mode()) return p;
    const bool modifiers_ok = rnd == 0 && !flush;
    switch (options_.fast_fp_fallback) {
        case FastFpFallback::kNone:
            // Fastest: never fall back.  Non-RN/FTZ/FMZ run as RN and are
            // counted as ignored modifiers (per lane).
            p.use_fast = true;
            p.ignored_modifier = !modifiers_ok;
            break;
        case FastFpFallback::kStrictModifiers:
            // Fall back only for non-RN / FTZ / FMZ / exact-NaN needs.
            p.use_fast = modifiers_ok;
            break;
        case FastFpFallback::kExceptional:
        default:
            if (modifiers_ok) {
                p.use_fast = true;
                p.need_exceptional = true;  // classify inputs per lane
            } else {
                p.use_fast = false;
            }
            break;
    }
    return p;
}

// All three ISAs use A,C for ADD, A,B for MUL and A,B,C for FMA. Read
// immediates as IEEE bits and apply |-x| and negation to the sign bit.
// Sources are latched before the destination, including overlapping pairs.
Status Interpreter::do_fp_arithmetic(WarpState& w, std::uint32_t mask,
                                     const DecodedInstruction& inst) {
    using M = isa::Mnemonic;
    const auto m = inst.mnemonic;
    const bool dbl = m == M::kDADD || m == M::kDMUL || m == M::kDFMA;
    const bool add = m == M::kFADD || m == M::kUFADD || m == M::kDADD;
    const bool mul = m == M::kFMUL || m == M::kUFMUL || m == M::kDMUL;
    Operands ops(inst, w, *memory_);
    if (auto st = ops.resolve(dbl ? 8 : 4); !st.ok()) return st;
    const auto dst = ops.find({"Rd", "URd"});
    const auto src_a = ops.find({"Ra", "URa"});
    const auto src_b = ops.find({"Rb", "URb", "Sb"});
    const auto src_c = ops.find({"Rc", "URc", "Sc"});
    const auto rnd = static_cast<fp::Rnd>(ops.value("rnd"));
    const auto fmz = static_cast<int>(ops.value("fmz"));
    const bool flush = fmz || ops.value("ftz");
    const bool sat = ops.value("sat");
    const int scale = mul ? static_cast<int>(ops.value("scale", 4)) - 4 : 0;
    const int code = add ? 0 : mul ? 1 : 2;
    const auto plan = plan_fp32(code, static_cast<int>(rnd), flush);
    if (Operands::uniform(dst)) mask &= 0u - mask;

    // The policy runs once per issue. Only the exceptional fallback checks
    // each active lane's inputs and native result.
    auto compute = [&](auto a, auto b, auto c, auto exceptional,
                       auto fast, auto precise) {
        if (plan.use_fast && !scale &&
            !(plan.need_exceptional && (exceptional(a) || exceptional(b) || exceptional(c)))) {
            if (plan.ignored_modifier) ++fast_stats_.ignored_modifier_ops;
            auto result = fast(a, b, c);
            if (!plan.need_exceptional || !exceptional(result)) {
                note_fast_leaf(true);
                return result;
            }
        }
        if (fast_mode()) ++fast_stats_.precise_fallback_ops;
        return precise(a, b, c);
    };
    for (auto bits = mask; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        if (dbl) {
            const auto a = ops.f64(src_a, lane);
            const auto b = ops.f64(src_b, lane);
            const auto c = ops.f64(src_c, lane);
            const auto result = compute(a, b, c, exceptional_f64,
                [&](auto x, auto y, auto z) {
                    const int r = static_cast<int>(rnd);
                    if (add) return fp::fast_fadd64(x, z, r, sat);
                    if (mul) return fp::fast_fmul64(x, y, r, sat);
                    return fp::fast_fma64(x, y, z, r, sat);
                }, [&](auto x, auto y, auto z) {
                    if (add) return fp::fadd64(x, z, rnd, sat);
                    if (mul) return fp::fmul64(x, y, rnd, sat);
                    return fp::fma64(x, y, z, rnd, sat);
                });
            ops.write_pair(dst, lane, result);
        } else {
            const auto a = ops.f32(src_a, lane);
            const auto b = ops.f32(src_b, lane);
            const auto c = ops.f32(src_c, lane);
            const auto result = compute(a, b, c, exceptional_f32,
                [&](auto x, auto y, auto z) {
                    const int r = static_cast<int>(rnd);
                    if (add) return fp::fast_fadd(x, z, r, flush, sat);
                    if (mul) return fp::fast_fmul(x, y, r, flush, sat);
                    return fp::fast_ffma(x, y, z, r, flush, sat);
                }, [&](auto x, auto y, auto z) {
                    if (add) return fp::fadd(x, z, rnd, flush, sat);
                    if (mul) return fp::fmul_scaled(x, y, rnd, flush, sat, scale);
                    return fp::ffma(x, y, z, rnd, fmz, sat);
                });
            ops.write(dst, lane, result);
        }
    }
    return Status::success();
}

}  // namespace semu
