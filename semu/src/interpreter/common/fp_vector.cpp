// FP comparison, selection, rounding and scalar conversions. Hopper constant
// operands, Blackwell uniform forms, and regular GPR forms use the same path.
#include "fp_vector.hpp"

#include <semu/fp/fast_fp.hpp>

#include "operands.hpp"
#include "packed_float.hpp"
#include "shared.hpp"

namespace semu {
namespace {
using M = isa::Mnemonic;
using Value = Operands::Value;
using U32 = std::uint32_t;
using U64 = std::uint64_t;
using fp::Rnd;

struct Policy {
    const RunOptions& options;
    FastExecutionStats& stats;

    bool fast() const { return options.mode == ExecutionMode::kFast; }
    bool checked() const { return options.fast_fp_fallback == FastFpFallback::kExceptional; }

    // Select/compare are exact except when explicitly ignoring FTZ.
    bool flush(bool requested, unsigned count) const {
        if (fast()) {
            if (requested && options.fast_fp_fallback != FastFpFallback::kNone) {
                stats.precise_fallback_ops += count;
                return true;
            }
            stats.fast_fp_ops += count;
            if (requested) stats.ignored_modifier_ops += count;
            return false;
        }
        return requested;
    }

    void conversion(bool native) const {
        if (!fast()) return;
        if (native) {
            ++stats.fast_fp_ops;
            stats.any_fast_fp = true;
        } else {
            ++stats.precise_fallback_ops;
        }
    }
};

bool combine(int op, bool test, bool p) {
    return op == 1 ? test || p : op == 2 ? test != p : test && p;
}

template <class T>
bool compare(int test, T x, T y) {
    // FCMP is a truth table over LT, EQ, GT, unordered in that order.
    return (test & (x < y ? 1 : x == y ? 2 : x > y ? 4 : 8)) != 0;
}

void compare_select(Operands& ops, U32 mask, M op, Policy policy) {
    const packed::Sources s(ops);
    const auto pp = ops.find({"Pp", "UPp"});
    const auto pu = ops.find({"Pu", "UPu"});
    const auto pv = ops.find({"Pv", "UPv"});
    const auto test = static_cast<int>(ops.value(op == M::kDSETP ? "test" : "fcomp"));
    const auto bop = static_cast<int>(ops.value("bop"));
    const bool propagate = ops.value("nan"), xor_sign = ops.value("xorsign");
    if (Operands::uniform(s.d) || Operands::uniform(pu)) mask &= 0u - mask;
    const bool ftz = policy.flush(ops.value("ftz"), std::popcount(mask));
    for (; mask; mask &= mask - 1) {
        const auto lane = std::countr_zero(mask);
        const bool p = ops.pred(pp, lane);
        auto flags = [&](bool u, bool v) {
            // Latch Pp before Pu/Pv are written, including Pv == Pp.
            ops.write_pred(pu, lane, combine(bop, u, p));
            ops.write_pred(pv, lane, combine(bop, v, p));
        };

        if (op == M::kDSETP) {
            const auto a = std::bit_cast<double>(ops.f64(s.a, lane));
            const auto b = std::bit_cast<double>(ops.f64(s.c, lane));
            if (test == 0 || test == 15) {
                // The endpoints are MIN/MAX selectors. Pv reports two
                // NaNs, needed by the compiler's fmin/fmax lowering.
                const bool an = std::isnan(a), bn = std::isnan(b);
                const bool first = !an && (bn || (test == 0 ? a <= b : a > b));
                flags(first, an && bn);
            } else {
                const bool result = compare(test, a, b);
                flags(result, !result);
            }
            continue;
        }

        auto read = [&](Value v) {
            const U32 raw = ops.f32(v, lane);
            return ftz ? fp::flush_f32(raw) : raw;
        };
        const U32 a = read(s.a), b = read(s.b);
        const float x = std::bit_cast<float>(a), y = std::bit_cast<float>(b);
        if (op == M::kFSEL || op == M::kUFSEL) {
            ops.write(s.d, lane, p ? a : b);
        } else if (op == M::kFMNMX || op == M::kUFMNMX) {
            const bool an = std::isnan(x), bn = std::isnan(y);
            bool first;
            U32 value;
            if (an || bn) {
                first = propagate ? an : bn;
                value = propagate || (an && bn) ? fp::kCanonicalNan32 : an ? b : a;
            } else {
                // Pp true means MIN. Equal numbers with different encodings
                // can only be signed zeros. MIN keeps -0 and MAX keeps +0.
                first = x == y ? (p ? a >= b : a <= b) : (p ? x < y : x > y);
                value = first ? a : b;
                if (xor_sign) {
                    value = (value & 0x7fffffffu) | ((a ^ b) & 0x80000000u);
                    first = value == a; // .IS_A observes the final sign
                }
            }
            ops.write(s.d, lane, value);
            ops.write_pred(pu, lane, first);  // .IS_A
        } else {
            const bool result = compare(test, x, y);
            if (s.d) ops.write(s.d, lane, combine(bop, result, p) ? 0x3f800000u : 0);
            else flags(result, !result);
        }
    }
}

void swizzle_add(Operands& ops, U32 mask, bool ndv) {
    const packed::Sources s(ops);
    const auto pairs = static_cast<U32>(Operands::literal(ops.find({"npCtrl"})));
    const auto rnd = static_cast<Rnd>(ops.value("rnd"));
    const bool ftz = ops.value("ftz");
    for (; mask; mask &= mask - 1) {
        const unsigned lane = std::countr_zero(mask);
        // tests/asm_construct/test_fswzadd.py: NPPNNPPN (0x99) starts
        // with NP on lane 0. Compute kernels without NDV produce +0.
        const unsigned pair = (pairs >> (6 - 2 * (lane & 3))) & 3;
        U32 a = ops.u32(s.a, lane), c = ops.u32(s.c, lane);
        if (pair == 1) c ^= 0x80000000u;
        if (pair == 2) a ^= 0x80000000u;
        if (pair == 3) a = 0;
        ops.write(s.d, lane, ndv ? fp::fadd(a, c, rnd, ftz, false) : 0);
    }
}

// The low three bits of dstfmt.srcfmt name the destination, the next
// three name the source. FRND repeats its format in both fields. Subtract
// one once here to use the floating-point helper numbering.
enum Float : int { F16, F32, F64, BF16, E6M9 };

U64 float_operand(Operands& ops, Value v, unsigned lane, int fmt, unsigned half) {
    if (fmt == F64) return ops.f64(v, lane);
    if (fmt == F32) return ops.f32(v, lane);
    const auto raw = (ops.u32(v, lane) >> (16 * half)) & 0xffffu;
    return packed::apply_sign(raw, v, 0x8000u);
}

U32 widen(U32 bits, int fmt) {
    if (fmt == F32) return bits;
    if (fmt == E6M9) {
        const auto value = packed::unpack(packed::Format::E6M9, bits);
        return std::isnan(value) ? fp::kCanonicalNan32 :
                                   std::bit_cast<U32>(static_cast<float>(value));
    }
    return fp::f2f(bits, F32, fmt, Rnd::kRn, false, false);
}

U64 convert_float(U64 input, int src, int dst, Rnd rnd, bool ftz, Policy policy) {
    const U32 lo = static_cast<U32>(input), hi = static_cast<U32>(input >> 32);
    // A checked native conversion counts once, even if its result must
    // be recomputed due to overflow or underflow in the destination.
    if (policy.fast() && rnd == Rnd::kRn && !ftz && src != E6M9 && dst != E6M9 &&
        (!policy.checked() || !exceptional_f2f_source(src, lo, hi))) {
        U32 out, out_hi;
        if (fp::fast_f2f(lo, hi, dst, src, &out, &out_hi) &&
            (!policy.checked() || !exceptional_f2f_result(dst, out, out_hi))) {
            policy.conversion(true);
            return out | (U64{out_hi} << 32);
        }
    }
    policy.conversion(false);
    if (src == F64) {
        if (dst == F32) return fp::f64_to_f32(input, rnd, ftz, false);
        if (dst == F16) return fp::f64_to_f16(input, rnd, ftz, false);
        return fp::f64_to_bf16(input, rnd, ftz, false);
    }
    if (dst == F64) return fp::f2f64(lo, dst, src, rnd, ftz, false);
    if (src == E6M9) return widen(lo, src);
    if (dst == E6M9) {
        const double x = std::bit_cast<float>(ftz ? fp::flush_f32(lo) : lo);
        // pack() rounds magnitudes. Directed rounding distinguishes sign.
        const int mode = rnd == Rnd::kRn ? 0 : rnd == (x < 0 ? Rnd::kRm : Rnd::kRp) ? 2 : 3;
        return packed::pack(packed::Format::E6M9, x, false, false, {mode});
    }
    return fp::f2f(lo, dst, src, rnd, ftz, false);
}

U64 round_float(U64 input, int fmt, Rnd rnd, bool ftz) {
    if (fmt == F64) {
        const double value = std::bit_cast<double>(input);
        if (std::isnan(value)) return fp::kCanonicalNan64;
        return std::bit_cast<U64>(fp::round_integral(value, rnd));
    }
    const U32 raw = widen(static_cast<U32>(input), fmt);
    const auto x = std::bit_cast<float>(ftz ? fp::flush_f32(raw) : raw);
    if (std::isnan(x)) return fmt == F32 ? fp::kCanonicalNan32 : 0x7fffu;
    const auto result = std::bit_cast<U32>(static_cast<float>(fp::round_integral(x, rnd)));
    return fp::f2f(result, fmt, F32, Rnd::kRn, false, false);
}

U64 to_integer(U64 bits, int src, int dst, Rnd rnd, bool ftz, bool ntz, Policy policy) {
    const auto target = static_cast<fp::IntFormat>(dst);
    if (src == F64) {
        policy.conversion(false);
        return fp::to_integer(std::bit_cast<double>(bits), target, rnd, ntz);
    }
    U32 value = widen(static_cast<U32>(bits), src);
    if (ftz) value = fp::flush_f32(value);
    U32 out;
    if (policy.fast() && !(policy.checked() && exceptional_f32(value)) &&
        fp::fast_f2i(value, dst, static_cast<int>(rnd), false, &out)) {
        policy.conversion(true);
        return out;
    }
    policy.conversion(false);
    return fp::to_integer(std::bit_cast<float>(value), target, rnd, ntz);
}

U64 from_integer(U64 bits, int src, int dst, Rnd rnd, Policy policy) {
    U32 lo, hi;
    if (policy.fast() && src < 6 && rnd == Rnd::kRn &&
        fp::fast_i2f(static_cast<U32>(bits), dst, src, &lo, &hi)) {
        policy.conversion(true);
        return lo | (U64{hi} << 32);
    }
    policy.conversion(false);
    return fp::i2f(bits, dst, static_cast<fp::IntFormat>(src), rnd);
}

Status convert(Operands& ops, U32 mask, M op, Policy policy) {
    const packed::Sources s(ops);
    const bool f2i = op == M::kF2I || op == M::kUF2I;
    const bool i2f = op == M::kI2F || op == M::kUI2F;
    const bool round = op == M::kFRND || op == M::kUFRND;
    const auto rnd = static_cast<Rnd>(ops.value("rnd"));
    const bool ftz = ops.value("ftz"), ntz = ops.value("ntz");
    const unsigned half = ops.value("hsel"), byte = ops.value("bsel");
    int src, dst;
    if (f2i || i2f) {
        src = ops.value("srcfmt") - (f2i ? 1 : 0);
        dst = ops.value("dstfmt") - (i2f ? 1 : 0);
    } else {
        const int combined = ops.value(round ? "fmt" : "dstfmt.srcfmt");
        src = (combined >> 3) - 1;
        dst = (combined & 7) - 1;
    }
    const bool source_pair = i2f ? src >= 6 : src == F64;
    const bool dest_pair = f2i ? dst >= 6 : dst == F64;
    if (src < 0 || src > (i2f ? 7 : E6M9) || dst < 0 || dst > (f2i ? 7 : E6M9) ||
        !s.d || !s.b || half > 1 || byte > 3)
        return Status::failure(Error::invalid_argument("invalid scalar conversion format"));
    if (auto st = ops.resolve(source_pair ? 8 : 4); !st.ok()) return st;
    packed::for_lanes(mask, s.d, [&](unsigned lane) {
        U64 result;
        if (i2f) {
            const auto shift = src < 2 ? byte * 8 : src < 4 ? half * 16 : 0;
            const U64 value = source_pair ? ops.u64(s.b, lane) : ops.u32(s.b, lane) >> shift;
            result = from_integer(value, src, dst, rnd, policy);
        } else {
            const auto bits = float_operand(ops, s.b, lane, src, half);
            if (round) {
                if (policy.fast()) ++policy.stats.fast_fp_ops;
                result = round_float(bits, src, rnd, ftz);
            } else if (f2i) {
                result = to_integer(bits, src, dst, rnd, ftz, ntz, policy);
            } else {
                result = convert_float(bits, src, dst, rnd, ftz, policy);
            }
        }
        if (dest_pair) ops.write_pair(s.d, lane, result);
        else ops.write(s.d, lane, static_cast<U32>(result));
    });
    return Status::success();
}

}  // namespace

Status execute_fp_vector(WarpState& ws, U32 mask, const DecodedInstruction& inst,
                         MemoryService& memory, const RunOptions& options,
                         FastExecutionStats& stats, std::optional<Fault>* fault) {
    Operands ops(inst, ws, memory);
    const Policy policy{options, stats};
    switch (inst.mnemonic) {
        case M::kF2F: case M::kUF2F: case M::kF2I: case M::kUF2I:
        case M::kI2F: case M::kUI2F: case M::kFRND: case M::kUFRND:
            return convert(ops, mask, inst.mnemonic, policy);
        case M::kFSEL: case M::kUFSEL: case M::kFMNMX: case M::kUFMNMX:
        case M::kFSET: case M::kUFSET: case M::kFSETP: case M::kUFSETP:
        case M::kDSETP:
            if (auto st = ops.resolve(inst.mnemonic == M::kDSETP ? 8 : 4); !st.ok()) return st;
            compare_select(ops, mask, inst.mnemonic, policy);
            return Status::success();
        case M::kFSWZADD: {
            const auto div = ops.value("div", ops.value("ndv"));
            if (div < 2) {
                swizzle_add(ops, mask, div == 1);
                return Status::success();
            }
            break;
        }
        default: break;
    }
    if (fault) {
        fault->emplace(FaultKind::kUnsupportedInstruction, "unsupported scalar FP encoding")
            .set_warp(ws.warp_id).set_pc(inst.pc).set_active_mask(mask)
            .set_instruction(inst.word);
    }
    return Status::failure(Error::internal("unsupported scalar FP encoding"));
}

}  // namespace semu
