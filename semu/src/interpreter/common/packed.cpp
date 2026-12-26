#include "packed.hpp"
#include "fp_minmax.hpp"

#include "packed_float.hpp"
#include "tma_float.hpp"

namespace semu::packed {
namespace {

enum class HalfOp { Add, Mul, Fma, MinMax, MinMax3, Set, SetPred };

struct HalfSource {
    Value src;
    Value second;
    int swizzle;

    U32 load(const Operands& ops, unsigned lane) const {
        const U32 word = ops.u32(src, lane);
        // Dual half literals are rendered high, low. They are separate
        // FImm16 slots, unlike a packed register or a constant-bank word.
        if (second) return (word << 16) | ops.u32(second, lane);
        return word;
    }

    U32 raw(U32 word, unsigned index) const {
        const unsigned sel = swizzle >= 2 ? (swizzle & 1) : index;
        return (word >> (16 * sel)) & 0xffffu;
    }

    U32 element(U32 word, unsigned index, bool bf16, bool flush) const {
        U32 h = apply_sign(raw(word, index), src, 0x8000u);
        if (flush) h = flush_half(h, bf16);
        return widen_half(h, bf16);
    }
};

U32 narrow_result(double value, bool bf16, bool flush, int saturation) {
    if (std::isnan(value)) return saturation == 1 ? 0 : 0x7fffu;
    if (saturation && value <= 0.0) return 0;
    if (saturation == 1 && value >= 1.0) return bf16 ? 0x3f80u : 0x3c00u;
    const U64 bits = std::bit_cast<U64>(value);
    U32 h = bf16 ? fp::f64_to_bf16(bits, fp::Rnd::kRn, false, false)
                 : fp::f64_to_f16(bits, fp::Rnd::kRn, false, false);
    if (flush) h = flush_half(h, bf16);
    return h;
}

bool compare(float x, float y, int condition) {
    // FCMP is a truth table over <, =, >, unordered, in that bit order.
    return condition & (x < y ? 1 : x == y ? 2 : x > y ? 4 : 8);
}

bool combine(bool x, bool pred, int bop) {
    return bop == 1 ? x || pred : bop == 2 ? x != pred : x && pred;
}

void halves(Operands& ops, U32 mask, HalfOp op) {
    const Sources src(ops);
    const auto pp = ops.find({"Pp"}), pu = ops.find({"Pu"}), pv = ops.find({"Pv"});
    const bool add = op == HalfOp::Add;
    const bool set = op == HalfOp::Set || op == HalfOp::SetPred;
    const bool min = op == HalfOp::MinMax || op == HalfOp::MinMax3;
    const int fmt = ops.value("ofmt");
    const bool bf16 = fmt == 2;
    const int flush_mode = ops.value("fmz", ops.value("ftz") ? 2 : 0);
    // OOB (3) preserves denormals for ordinary arithmetic.
    const int fmz = flush_mode == 3 ? 0 : flush_mode;
    const int sat = ops.value("satrelu", ops.value("sat"));
    const int cmp = ops.value("cmp"), bop = ops.value("bop");
    const bool h_and = ops.value("h_and"), propagate = ops.value("nan");
    const bool xor_sign = ops.value("xorsign");
    const U32 truth = ops.value("bval") ? (bf16 ? 0x3f80u : 0x3c00u) : 0xffffu;
    // On RRI/RRU the B and C fields trade places. The decoded role is
    // unchanged, the swizzle is named for its physical slot.
    const HalfSource a{src.a, nullptr, int(ops.value("iswzA"))};
    const HalfSource b{src.b, ops.find({"Sb1"}), int(ops.value("iswzC_as_B", ops.value("iswzB")))};
    const HalfSource c{src.c ? src.c : src.b, ops.find({"Sc1"}),
                       int(ops.value("iswzB_as_C", ops.value(add || set ? "iswzB" : "iswzC")))};
    for_lanes(mask, src.d, [&](unsigned lane) {
        const bool pred = ops.pred(pp, lane);
        const U32 ra = a.load(ops, lane), rb = b.load(ops, lane), rc = c.load(ops, lane);
        if (add && fmt == 1) {
            const U32 result = c.element(rc, 0, false, fmz != 0);
            ops.write(src.d, lane, sat ? fp::sat_f32(result) : result);
            return;
        }
        U32 out = 0;
        bool flags[2]{};
        for (unsigned i = 0; i != 2; ++i) {
            // HFMA2.OOB suppresses the whole result, including a NaN
            // addend, only when A or B is a TMA padding marker. Test
            // before widening, which would canonicalize the payload.
            if (op == HalfOp::Fma && flush_mode == 3 &&
                (bulk::is_oob_half(a.raw(ra, i)) || bulk::is_oob_half(b.raw(rb, i))))
                continue;
            const U32 x = a.element(ra, i, bf16, fmz != 0);
            const U32 y = b.element(rb, i, bf16, fmz != 0);
            const U32 z = c.element(rc, i, bf16, fmz != 0);
            double value;
            if (set) {
                flags[i] = compare(std::bit_cast<float>(x), std::bit_cast<float>(z), cmp);
                if (combine(flags[i], pred, bop)) out |= truth << (16 * i);
                continue;
            }
            if (min) {
                auto result = fp::select32(x, y, pred, propagate);
                if (op == HalfOp::MinMax3)
                    result = fp::select32(result.bits, z, pred, propagate);
                if (xor_sign) {
                    auto sign = a.raw(ra, i) ^ b.raw(rb, i);
                    if (op == HalfOp::MinMax3) sign ^= c.raw(rc, i);
                    result = fp::xor_sign(result, x, sign << 16);
                }
                flags[i] = result.first;
                value = std::bit_cast<float>(result.bits);
            } else {
                const double ax = std::bit_cast<float>(x), by = std::bit_cast<float>(y);
                const double cz = std::bit_cast<float>(z);
                if (add) {
                    value = ax + cz;
                } else {
                    // FMZ short-circuits a zero multiplicand, including 0 * Inf.
                    const double product = fmz == 1 && (ax == 0 || by == 0) ? 0.0 : ax * by;
                    value = op == HalfOp::Mul ? product : fused_sum(product, cz);
                }
            }
            const int clamp = sat == 2 && !pred ? 0 : sat;
            out |= narrow_result(value, bf16, fmz != 0, clamp) << (16 * i);
        }
        if (op == HalfOp::SetPred) {
            if (h_and) {
                flags[0] = flags[0] && flags[1];
                flags[1] = !flags[0];
            }
            for (bool& flag : flags) flag = combine(flag, pred, bop);
        } else {
            ops.write(src.d, lane, out);
        }
        if (pu) ops.write_pred(pu, lane, flags[0]);
        if (pv) ops.write_pred(pv, lane, flags[1]);
    });
}

void mixed(Operands& ops, U32 mask, bool fma) {
    const Sources s(ops);
    const bool bf16 = ops.value("mode16"), sat = ops.value("sat");
    const auto rnd = static_cast<fp::Rnd>(ops.value("rnd"));
    const HalfSource a{s.a, nullptr, 0}, b{s.b, nullptr, 0};
    const unsigned hi_a = ops.value("extract_a"), hi_b = ops.value("extract_b");
    for_lanes(mask, s.d, [&](unsigned lane) {
        const U32 x = a.element(ops.u32(s.a, lane), hi_a, bf16, false);
        const U32 z = ops.f32(s.c, lane);
        if (fma) {
            const U32 y = b.element(ops.u32(s.b, lane), hi_b, bf16, false);
            ops.write(s.d, lane, fp::ffma(x, y, z, rnd, 0, sat));
        } else {
            ops.write(s.d, lane, fp::fadd(x, z, rnd, false, sat));
        }
    });
}

struct FloatPair {
    Value src;
    int swizzle;
    bool negate_high;

    U32 read(const Operands& ops, unsigned lane, unsigned i) const {
        // ISWZA_fadd2 0 = HI_LO, 1 = LO_HI, 2 = F32 broadcast.
        // Immediate sources carry exactly one FP32 value and have no
        // swizzle field. Both elements consume the same literal.
        const bool scalar = swizzle == 2 || Operands::kind(src) == Operands::Kind::kFImm32;
        const unsigned index = scalar ? 0 : i ^ (swizzle & 1);
        const U32 word = index ? U32(ops.u64(src, lane) >> 32) : ops.u32(src, lane);
        const U32 v = apply_sign(word, src, 0x80000000u);
        return i == 1 && negate_high ? v ^ 0x80000000u : v;
    }
};

void pairs(Operands& ops, U32 mask, M op) {
    const Sources s(ops);
    const FloatPair a{s.a, int(ops.value("iswzA")), ops.value("negA") != 0};
    const FloatPair b{s.b, int(ops.value("iswzB")), false};
    const FloatPair c{s.c, int(ops.value("iswzC")), ops.value("negC") != 0};
    const auto rnd = static_cast<fp::Rnd>(ops.value("rnd"));
    const int fmz = ops.value("fmz", ops.value("ftz") ? 2 : 0);
    for_lanes(mask, s.d, [&](unsigned lane) {
        U64 pair = 0;
        for (unsigned i = 0; i != 2; ++i) {
            const auto x = a.read(ops, lane, i);
            const auto y = b.read(ops, lane, i);
            const auto z = c.read(ops, lane, i);
            U32 out;
            if (op == M::kFADD2) {
                out = fp::fadd(x, z, rnd, fmz != 0, false);
            } else if (op == M::kFMUL2) {
                out = fmz == 1 && (!(x & 0x7f800000u) || !(y & 0x7f800000u))
                    ? 0 : fp::fmul(x, y, rnd, fmz != 0, false);
            } else {
                out = fp::ffma(x, y, z, rnd, fmz, false);
            }
            pair |= U64(out) << (32 * i);
        }
        // Read both source components before overwriting a swapped pair.
        ops.write_pair(s.d, lane, pair);
    });
}

void minmax3(Operands& ops, U32 mask) {
    const Sources s(ops);
    const bool ftz = ops.value("ftz"), propagate = ops.value("nan");
    const auto pp = ops.find({"Pp"});
    for_lanes(mask, s.d, [&](unsigned lane) {
        const bool minimum = ops.pred(pp, lane);
        auto read = [&](Value src) {
            const auto val = ops.f32(src, lane);
            return ftz ? fp::flush_f32(val) : val;
        };
        const auto ab = fp::select32(read(s.a), read(s.b), minimum, propagate);
        ops.write(s.d, lane, fp::select32(ab.bits, read(s.c), minimum, propagate).bits);
    });
}

}  // namespace

namespace {

struct QuadSource {
    Value src;
    Format format;
    unsigned swizzle;

    double read(U32 word, unsigned i) const {
        // B3210 passes through a packed word. B3..B0 broadcast. N7654
        // and N3210 select four consecutive nibbles, N6420 the even ones.
        unsigned shift = i * 8;
        if (swizzle >= 1 && swizzle <= 4) shift = (4 - swizzle) * 8;
        if (swizzle == 5 || swizzle == 6) shift = (swizzle == 5 ? 16 : 0) + i * 4;
        double x = unpack(format, word >> shift);
        if (src && (src->flags & 2)) x = std::abs(x);
        if (src && (src->flags & 1)) x = -x;
        return x;
    }
};

}  // namespace

bool quad(Operands& ops, U32 mask, M op) {
    const Sources s(ops);
    using enum Format;
    constexpr Format formats[] = {E5M2, E4M3, E3M4, E3M2, E2M3, E2M1, E0M3, E8};
    const unsigned fa = ops.value("Afmt"), fb = ops.value("Bfmt");
    const unsigned fd = ops.value("CDfmt", ops.value("Dfmt"));
    if (fa >= std::size(formats) || fb >= std::size(formats) || fd > 2) return false;
    const QuadSource a{s.a, formats[fa], unsigned(ops.value("iswzA"))};
    const QuadSource b{s.b, formats[fb], unsigned(ops.value("iswzC_as_B", ops.value("iswzB")))};
    const QuadSource c{s.c, formats[fd], unsigned(ops.value("iswzC"))};
    const bool sat = ops.value("SATFINITE");
    for_lanes(mask, s.d, [&](unsigned lane) {
        const U32 x = ops.u32(s.a, lane), y = ops.u32(s.b, lane), z = ops.u32(s.c, lane);
        U32 out = 0;
        for (unsigned i = 0; i < 4; ++i) {
            const double ax = a.read(x, i);
            double value;
            if (op == M::kQADD4) {
                value = ax + c.read(z, i);
            } else {
                const double product = ax * b.read(y, i);
                value = op == M::kQMUL4 ? product : fused_sum(product, c.read(z, i));
            }
            out |= pack(formats[fd], value, sat, false) << (8 * i);
        }
        ops.write(s.d, lane, out);
    });
    return true;
}

}  // namespace semu::packed

namespace semu {
Status execute_packed(WarpState& ws, std::uint32_t mask, const DecodedInstruction& inst,
                      MemoryService& memory, ExecutionMode, std::optional<Fault>* fault) {
    using namespace packed;
    Operands ops(inst, ws, memory);
    if (auto status = ops.resolve(); !status.ok()) return status;
    switch (inst.mnemonic) {
        case M::kHADD2: case M::kHADD2_32I: halves(ops, mask, HalfOp::Add); break;
        case M::kHMUL2: case M::kHMUL2_32I: halves(ops, mask, HalfOp::Mul); break;
        case M::kHFMA2: case M::kHFMA2_32I: case M::kHFMA2_MMA:
            halves(ops, mask, HalfOp::Fma); break;
        case M::kHSET2: halves(ops, mask, HalfOp::Set); break;
        case M::kHSETP2: halves(ops, mask, HalfOp::SetPred); break;
        case M::kHMNMX2: halves(ops, mask, HalfOp::MinMax); break;
        case M::kVHMNMX: halves(ops, mask, HalfOp::MinMax3); break;
        case M::kI2I: case M::kUI2I: case M::kI2FP: case M::kUI2FP:
        case M::kI2IP: case M::kUI2IP: case M::kF2IP: case M::kUF2IP:
            convert_integer(ops, mask, inst.mnemonic); break;
        case M::kFADD2: case M::kFMUL2: case M::kFFMA2:
            pairs(ops, mask, inst.mnemonic); break;
        case M::kFMNMX3: minmax3(ops, mask); break;
        case M::kFHADD: case M::kUFHADD: mixed(ops, mask, false); break;
        case M::kFHFMA: case M::kUFHFMA: mixed(ops, mask, true); break;
        case M::kF2FP: case M::kUF2FP:
        case M::kQFMA4: case M::kQADD4: case M::kQMUL4: {
            const bool cvt = inst.mnemonic == M::kF2FP || inst.mnemonic == M::kUF2FP;
            if (cvt ? convert_float(ops, mask, inst) : quad(ops, mask, inst.mnemonic)) break;
            [[fallthrough]];
        }
        default:
            if (fault) {
                fault->emplace(FaultKind::kUnsupportedInstruction, "unmodeled packed format")
                    .set_warp(ws.warp_id).set_pc(inst.pc).set_active_mask(mask)
                    .set_instruction(inst.word);
            }
            return Status::failure(Error::internal("unmodeled packed format"));
    }
    return Status::success();
}

}  // namespace semu
