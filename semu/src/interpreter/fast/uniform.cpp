#include "uniform.hpp"

#include <bit>

#include <semu/decoder/shape_in.hpp>
#include <semu/interpreter/interpreter.hpp>

#include "../common/integer.hpp"
#include "internal.hpp"

namespace semu::fast {

std::optional<UniformOp> UniformOp::lower(const DecodedInstruction& inst) {
    using namespace shape;
    using M = isa::Mnemonic;
    using V = isa::VariantClass;
    using Kind = OperandKind;
    if (inst.guard_pred != kTrue || inst.guard_not) return {};
    UniformOp op;
    auto reg = [](std::uint8_t& out, const OperandValue& v, bool pair) {
        const auto r = operand_value_as_i64(v);
        if (v.flags || static_cast<Kind>(v.kind) != Kind::kUniformRegister ||
            r < 0 || r >= kNumUrs || (pair && ((r & 1) || r + 1 >= kNumUrs)))
            return false;
        out = static_cast<std::uint8_t>(r);
        return true;
    };
    bool has_literal = false;
    auto read = [&](unsigned slot, const OperandValue& v, bool pair = false) {
        if (v.flags) return false;
        const auto value = operand_value_as_i64(v);
        const auto kind = static_cast<Kind>(v.kind);
        if (kind == Kind::kUniformRegister)
            return value == kZero || reg(op.src[slot], v, pair);
        if (has_literal || (kind != Kind::kSImm && kind != Kind::kUImm)) return false;
        has_literal = true;
        op.literal = static_cast<std::uint64_t>(value);
        op.src[slot] = kImmediate;
        return true;
    };
    auto upt = [](const OperandValue& v) {
        return !v.flags && static_cast<Kind>(v.kind) == Kind::kUniformPredicate &&
               operand_value_as_i64(v) == kTrue;
    };
    auto lane_input = [&](const OperandValue& d, const OperandValue& a) {
        const auto r = operand_value_as_i64(a);
        if (!reg(op.dst, d, false) || static_cast<Kind>(a.kind) != Kind::kRegister ||
            a.flags || r < 0 || r >= kZero) return false;
        op.aux = static_cast<std::uint8_t>(r);
        return true;
    };
    const auto variant = inst.variant_class;
    switch (inst.mnemonic) {
        case M::kR2UR: {
            const auto* d = dynamic_cast<const DecodedR2UR3*>(&inst);
            // A live Pu compares every participating lane to the leader.
            if (!d || variant != V::kr2ur__noOR || d->Pu.flags ||
                static_cast<Kind>(d->Pu.kind) != Kind::kPredicate ||
                operand_value_as_i64(d->Pu) != kTrue || !lane_input(d->URd, d->Ra))
                return {};
            op.code = Code::kReadFirst;
            break;
        }
        case M::kREDUX: {
            const auto* d = dynamic_cast<const DecodedREDUX2*>(&inst);
            if (!d || d->op != REDUX_OP::kSUM || !lane_input(d->URd, d->Ra)) return {};
            op.code = Code::kReduceSum;
            break;
        }
        case M::kULOP3: {
            const auto* d = dynamic_cast<const DecodedULOP38*>(&inst);
            if (!d || !upt(d->UPu) || !reg(op.dst, d->URd, false) || !read(0, d->URa) ||
                !read(1, d->b) || !read(2, d->URc)) return {};
            op.aux = static_cast<std::uint8_t>(operand_value_as_i64(d->imm8));
            op.code = Code::kLut;
            break;
        }
        case M::kUSGXT: {
            const auto* d = dynamic_cast<const DecodedUSGXT4*>(&inst);
            if (!d || !reg(op.dst, d->URd, false) || !read(0, d->URa) || !read(1, d->b))
                return {};
            op.code = d->fmt == FMT::kS32 ? Code::kExtendSigned : Code::kExtend;
            op.aux = d->cw == CWMode::kW;
            break;
        }
        case M::kUMOV: {
            const auto* d = dynamic_cast<const DecodedUMOV3*>(&inst);
            if (!d || (variant != V::kumov__UI && variant != V::kumov__UR) ||
                !reg(op.dst, d->URd, false) || !read(0, d->b)) return {};
            break;
        }
        case M::kUIADD3:
        case M::kUIADD3_64: {
            const bool pair = inst.mnemonic == M::kUIADD3_64;
            auto lower = [&](const auto* d) {
                return d && upt(d->UPu) && upt(d->UPv) && reg(op.dst, d->URd, pair) &&
                       read(0, d->URa, pair) && read(1, d->b, pair) && read(2, d->URc, pair);
            };
            if (pair) {
                if ((variant != V::kuiadd3_64__URURUR_URURUR && variant != V::kuiadd3_64__URsIUR_RIR) ||
                    !lower(dynamic_cast<const DecodedUIADD3_647*>(&inst))) return {};
            } else if ((variant != V::kuiadd3__URURUR_URURUR && variant != V::kuiadd3__URsIUR_RIR) ||
                       !lower(dynamic_cast<const DecodedUIADD37*>(&inst))) return {};
            op.code = pair ? Code::kAdd64 : Code::kAdd;
            break;
        }
        case M::kUIMAD: {
            if (const auto* d = dynamic_cast<const DecodedUIMAD5*>(&inst)) {
                if (!reg(op.dst, d->URd, false) || !read(0, d->URa) || !read(1, d->b) ||
                    !read(2, d->c)) return {};
                op.code = Code::kMad;
                break;
            }
            const auto* d = dynamic_cast<const DecodedUIMAD6_0*>(&inst);
            if (!d || (variant != V::kuimad_wide__URURUR_URURUR && variant != V::kuimad_wide__URsIUR_URIUR) ||
                !upt(d->UPu) || !reg(op.dst, d->URd, true) || !read(0, d->URa) ||
                !read(1, d->b) || !read(2, d->URc, true))
                return {};
            op.code = static_cast<unsigned>(d->fmt) & 1 ? Code::kMadSigned64 : Code::kMadUnsigned64;
            break;
        }
        case M::kULEA: {
            auto plain = [&](const auto* d) {
                if (!d || !reg(op.dst, d->URd, false) || !read(0, d->URa) || !read(1, d->b))
                    return false;
                const auto shift = operand_value_as_i64(d->scaleU5);
                if (shift < 0 || shift >= 32) return false;
                op.aux = static_cast<std::uint8_t>(shift);
                return true;
            };
            auto pred = [](std::uint8_t& out, const OperandValue& p, bool input) {
                const auto n = operand_value_as_i64(p);
                if (static_cast<Kind>(p.kind) != Kind::kUniformPredicate ||
                    n < 0 || n > kTrue || (p.flags && (!input || p.flags != 4))) return false;
                out = static_cast<std::uint8_t>(n | (p.flags ? kInvert : 0));
                return true;
            };
            switch (variant) {
                case V::kulea_lo_imm__URuIUR_URIUR:
                case V::kulea_lo_noimm__URURUR_URURUR: {
                    const auto* d = dynamic_cast<const DecodedULEA6*>(&inst);
                    if (!plain(d) || !pred(op.carry_out, d->UPu, false)) return {};
                    op.code = Code::kLea;
                    break;
                }
                case V::kulea_hi_imm_sx32_x__RuIR_URIUR:
                case V::kulea_hi_noimm_sx32_x__URURUR_URURUR: {
                    const auto* d = dynamic_cast<const DecodedULEA7_1*>(&inst);
                    if (!plain(d) || !upt(d->UPu) || !pred(op.carry_in, d->UPp, true)) return {};
                    op.code = Code::kLeaSignedHigh;
                    break;
                }
                case V::kulea_hi_imm_x__RRuI_RRI:
                case V::kulea_hi_imm_x__RuIR_URIR:
                case V::kulea_hi_noimm_x__URURUR_URURUR: {
                    const auto* d = dynamic_cast<const DecodedULEA8*>(&inst);
                    if (!plain(d) || !read(2, d->c) || !upt(d->UPu) ||
                        !pred(op.carry_in, d->UPp, true)) return {};
                    op.code = Code::kLeaHigh;
                    break;
                }
                default: return {};
            }
            break;
        }
        case M::kUSHF: {
            const auto* d = dynamic_cast<const DecodedUSHF5*>(&inst);
            if (!d || variant != V::kushf__URuIUR_URIR || d->b.flags || d->URa.flags || d->c.flags ||
                !reg(op.dst, d->URd, false)) return {};
            const auto amount = operand_value_as_i64(d->b);
            const bool right = static_cast<bool>(d->dir);
            if (amount < 0 || amount > 31 || right != static_cast<bool>(d->hilo) ||
                !read(0, right ? d->c : d->URa)) return {};
            op.aux = static_cast<std::uint8_t>(amount);
            op.code = !right ? Code::kLea :
                (static_cast<unsigned>(d->fmt) & 1) ? Code::kShiftRight : Code::kShiftSigned;
            break;
        }
        default: return {};
    }
    if (!interpreter_handles(inst)) return {};
    return op;
}

void UniformOp::execute(WarpState& w, std::uint32_t mask) const {
    auto read = [&](unsigned i, bool pair = false) -> std::uint64_t {
        const auto r = src[i];
        if (r == kZero) return 0;
        if (r == kImmediate) return pair ? literal : static_cast<std::uint32_t>(literal);
        const auto high = pair ? std::uint64_t{w.ur[r + 1]} << 32 : 0;
        return high | w.ur[r];
    };
    const bool add64 = code == Code::kAdd64;
    const bool pair = add64 || code == Code::kMadSigned64 || code == Code::kMadUnsigned64;
    const auto a = read(0, add64), b = read(1, add64), c = read(2, pair);
    std::uint64_t result = 0;
    switch (code) {
        case Code::kReadFirst:
            result = w.threads[std::countr_zero(mask)].gpr[aux];
            break;
        case Code::kReduceSum:
            // .S32 and .U32 both wrap at the same 32-bit destination.
            for (; mask; mask &= mask - 1)
                result += w.threads[std::countr_zero(mask)].gpr[aux];
            break;
        case Code::kLut: result = alu::lut3(a, b, c, aux); break;
        case Code::kExtend:
        case Code::kExtendSigned: {
            const auto width = static_cast<unsigned>(aux ? b & 31 : b);
            result = code == Code::kExtendSigned ?
                static_cast<std::uint32_t>(alu::sign_extend(a, width)) : a & alu::low_mask(width);
            break;
        }
        case Code::kMove: result = a; break;
        case Code::kAdd:
        case Code::kAdd64: result = a + b + c; break;
        case Code::kMad:
        case Code::kMadUnsigned64: result = a * b + c; break;
        case Code::kMadSigned64: {
            const auto x = static_cast<std::int32_t>(a), y = static_cast<std::int32_t>(b);
            result = static_cast<std::uint64_t>(std::int64_t{x} * y) + c;
            break;
        }
        case Code::kLea:
            result = static_cast<std::uint32_t>(a << aux) + b;
            if (carry_out != kTrue) w.upred[carry_out] = result >> 32;
            break;
        case Code::kLeaHigh:
        case Code::kLeaSignedHigh: {
            const auto hi = code == Code::kLeaSignedHigh ? 0u - (a >> 31) : c;
            const auto part = (((hi << 32) | a) << aux) >> 32;
            const auto p = carry_in & 7;
            const bool carry = (p == kTrue || w.upred[p]) != ((carry_in & kInvert) != 0);
            result = part + b + carry;
            break;
        }
        case Code::kShiftRight: result = static_cast<std::uint32_t>(a) >> aux; break;
        case Code::kShiftSigned: result = static_cast<std::int32_t>(a) >> aux; break;
    }
    w.ur[dst] = static_cast<std::uint32_t>(result);
    if (pair) w.ur[dst + 1] = static_cast<std::uint32_t>(result >> 32);
}

}  // namespace semu::fast
