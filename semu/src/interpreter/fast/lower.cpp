#include "internal.hpp"

#include <semu/decoder/shape_in.hpp>
#include <semu/interpreter/interpreter.hpp>

namespace semu::fast {
namespace {

using shape::OperandKind;
using shape::OperandValue;
using shape::operand_value_as_i64;

bool is_pt(const OperandValue& p) {
    return static_cast<OperandKind>(p.kind) == OperandKind::kPredicate &&
           operand_value_as_i64(p) == kTrue && p.flags == 0;
}

bool predicate(std::uint8_t& out, const OperandValue& p) {
    const auto value = operand_value_as_i64(p);
    if (static_cast<OperandKind>(p.kind) != OperandKind::kPredicate ||
        value < 0 || value > kTrue || (p.flags & ~4u)) return false;
    out = static_cast<std::uint8_t>(value | ((p.flags & 4) ? kInvert : 0));
    return true;
}

bool valid_pair(const Source& s) {
    if (s.mod != Mod::kNone) return false;
    if (s.kind == Kind::kLiteral || s.value == kZero) return true;
    return !(s.value & 1) &&
           s.value + 1 < (s.kind == Kind::kGpr ? kZero : kNumUrs);
}

// Dual packed literals are encoded high half first. Some ISA format
// declarations use F64Imm for the two raw 16-bit fields.
std::optional<Source> half_literals(const OperandValue& high, const OperandValue& low) {
    const auto hi = static_cast<std::uint64_t>(operand_value_as_i64(high));
    const auto lo = static_cast<std::uint64_t>(operand_value_as_i64(low));
    if (high.flags || low.flags || hi > 0xffff || lo > 0xffff) return {};
    return Source{static_cast<std::uint32_t>((hi << 16) | lo), Kind::kLiteral};
}

// Reject every source with an implicit memory access, a different width, or
// an operand modifier whose meaning is not represented by the block IR.
bool source(Source& out, const OperandValue& in, bool fp) {
    const auto value = operand_value_as_i64(in);
    switch (static_cast<OperandKind>(in.kind)) {
        case OperandKind::kRegister:
            if (value < 0 || value > kZero) return false;
            out.kind = Kind::kGpr;
            break;
        case OperandKind::kUniformRegister:
            if (value == kZero) {
                out.kind = Kind::kGpr;  // URZ -> RZ
            } else {
                if (value < 0 || value >= kNumUrs) return false;
                out.kind = Kind::kUniform;
            }
            break;
        case OperandKind::kFImm32:
            if (!fp) return false;
            [[fallthrough]];
        case OperandKind::kUImm:
        case OperandKind::kSImm:
            out.kind = Kind::kLiteral;
            break;
        default:
            return false;
    }
    out.value = static_cast<std::uint32_t>(value);
    if (in.flags == 0) return true;
    if (fp) {
        switch (in.flags) {
            case 1: out.mod = Mod::kNeg; break;
            case 2: out.mod = Mod::kAbs; break;
            case 3: out.mod = Mod::kNegAbs; break;
            default: return false;
        }
    } else {
        if (in.flags != 1) return false;
        out.mod = Mod::kIntNeg;
    }
    return true;
}

}  // namespace

std::optional<Op> lower(const DecodedInstruction& inst, FastFpFallback policy) {
    using namespace shape;
    using M = isa::Mnemonic;
    using V = isa::VariantClass;
    if (!interpreter_handles(inst) || inst.guard_uniform ||
        inst.guard_pred < 0 || inst.guard_pred > kTrue)
        return {};

    Op op;
    op.guard = static_cast<std::uint8_t>(inst.guard_pred |
                                         (inst.guard_not ? kInvert : 0));

    auto destination = [&](Code code, const OperandValue& dst) {
        if (static_cast<OperandKind>(dst.kind) != OperandKind::kRegister ||
            dst.flags != 0 || operand_value_as_i64(dst) < 0 ||
            operand_value_as_i64(dst) > kZero)
            return false;
        op.dst = static_cast<std::uint8_t>(operand_value_as_i64(dst));
        op.code = code;
        return true;
    };
    auto emit = [&](Code code, const OperandValue& dst, const OperandValue& a,
                    const OperandValue* b = nullptr,
                    const OperandValue* c = nullptr) -> std::optional<Op> {
        if (!destination(code, dst)) return {};
        const bool fp = op.arithmetic() || code == Code::kFSelect || code == Code::kTruncate;
        if (!source(op.src[0], a, fp) ||
            (b && !source(op.src[1], *b, fp)) ||
            (c && !source(op.src[2], *c, fp)))
            return {};
        if (op.writes_pair() && ((op.dst & 1) || op.dst + 1 >= kZero)) return {};
        for (unsigned j = 0; j < op.src.size(); ++j) {
            if (op.fp64() && op.src[j].kind == Kind::kLiteral) return {};
            if (op.reads_pair(j) && !valid_pair(op.src[j])) return {};
        }
        if (op.ignored_modifier && policy != FastFpFallback::kNone)
            return {};  // scalar path applies the requested mode and accounting
        return op;
    };

    auto add_with_carry = [&](const OperandValue& dst, const OperandValue& pu,
                              const OperandValue* pv, const OperandValue& a,
                              const OperandValue& b, const OperandValue* c,
                              const OperandValue* pp, const OperandValue* pq) -> std::optional<Op> {
        if (!destination(Code::kAddCarry, dst) ||
            !predicate(op.pu, pu) || op.pu > kTrue ||
            (pv && (!predicate(op.pv, *pv) || op.pv > kTrue)) ||
            (op.guard != kTrue && op.predicate_writes())) return {};
        op.condition = kFalse;
        if ((pp && !predicate(op.condition, *pp)) ||
            (pq && !predicate(op.carry_in2, *pq))) return {};
        // -R is ~R plus a carry-in, including the otherwise lost carry
        // on -0. The .X forms have explicit complement and predicate bits.
        auto input = [&](unsigned index, OperandValue v) {
            if (v.flags != 0 && v.flags != 1 && v.flags != 8) return false;
            const bool complement = v.flags != 0;
            if (v.flags == 1) {
                if (index == 2) op.carry_in2 = kTrue;
                else op.condition = kTrue;
            }
            v.flags = 0;
            if (!source(op.src[index], v, false)) return false;
            if (complement) op.src[index].mod = Mod::kComplement;
            return true;
        };
        if (!input(0, a) || !input(1, b) || (c && !input(2, *c))) return {};
        return op;
    };

    // Keep the shape checks here, at plan creation, so a new architecture's
    // alternative encoding cannot turn into an unchecked downcast at issue.
    // See notes/sm120/instr/{mov,iadd3,imad,lop3,fadd,fmul,ffma,fsel}.md.
    switch (inst.mnemonic) {
        case M::kCS2R: {
            // Only SRZ is independent of the issue clock and launch state.
            const auto* d = dynamic_cast<const DecodedCS2R2*>(&inst);
            if (!d || d->SRa.flags || operand_value_as_i64(d->SRa) != 255) return {};
            const bool pair = d->sz == QInteger::k_64;
            if (!destination(pair ? Code::kZeroPair : Code::kMov, d->Rd) ||
                (pair && ((op.dst & 1) || op.dst + 1 >= kZero))) return {};
            return op;
        }
        case M::kPLOP3: {
            // One predicate result, three predicate inputs. SIGN register
            // sources, uniform input and dual writes use the common path.
            if (op.guard != kTrue) return {};
            auto table = [&](const auto& d, const OperandValue& dst,
                             const OperandValue& lut) -> std::optional<Op> {
                if (!predicate(op.dst, dst) || op.dst >= kTrue ||
                    !predicate(op.predicate_inputs[0], d.Pp) ||
                    !predicate(op.predicate_inputs[1], d.Pq) ||
                    !predicate(op.predicate_inputs[2], d.Pr)) return {};
                op.code = Code::kPredicateLut;
                op.aux = static_cast<std::uint8_t>(operand_value_as_i64(lut));
                return op;
            };
            if (inst.variant_class == V::kplop3_lut_1out_) {
                if (const auto* d = dynamic_cast<const DecodedPLOP35_0*>(&inst))
                    return table(*d, d->Pu, d->uimm8);
            } else if (inst.variant_class == V::kplop3_lut_2out_) {
                if (const auto* d = dynamic_cast<const DecodedPLOP37_0*>(&inst)) {
                    if (is_pt(d->Pv)) return table(*d, d->Pu, d->uimm8);
                    if (is_pt(d->Pu)) return table(*d, d->Pv, d->vimm8);
                }
            }
            return {};
        }
        case M::kMOV: {
            if (inst.variant_class != V::kmov__RI &&
                inst.variant_class != V::kmov__RR &&
                inst.variant_class != V::kmov__RU)
                return {};  // indexed RF, SPILLONLY, or wide
            if (const auto* d = dynamic_cast<const DecodedMOV2*>(&inst))
                return emit(Code::kMov, d->Rd, d->b);
            if (const auto* d = dynamic_cast<const DecodedMOV3*>(&inst);
                d && operand_value_as_i64(d->PixMaskU04) == 15)
                return emit(Code::kMov, d->Rd, d->b);
            return {};
        }
        case M::kMOV32I: {
            const auto* d = dynamic_cast<const DecodedMOV32I3*>(&inst);
            if (!d || operand_value_as_i64(d->PixMaskU04) != 15) return {};
            return emit(Code::kMov, d->Rd, d->Sb);
        }
        case M::kIADD: {
            switch (inst.variant_class) {
                case V::kiadd_imm__RsIR_RIR:
                case V::kiadd_noimm__RRR_RRR:
                case V::kiadd_noimm__RUR_RUR: {
                    const auto* d = dynamic_cast<const DecodedIADD4*>(&inst);
                    if (!d) return {};
                    if (is_pt(d->Pu) && !(d->Ra.flags && d->b.flags))
                        return emit(Code::kAdd3, d->Rd, d->Ra, &d->b);
                    return add_with_carry(d->Rd, d->Pu, nullptr, d->Ra, d->b, nullptr,
                                          nullptr, nullptr);
                }
                case V::kiadd_x_imm__RIR_RIR:
                case V::kiadd_x_noimm__RRR_RRR:
                case V::kiadd_x_noimm__RUR_RUR: {
                    const auto* d = dynamic_cast<const DecodedIADD5*>(&inst);
                    if (!d) return {};
                    return add_with_carry(d->Rd, d->Pu, nullptr, d->Ra, d->b, nullptr,
                                          &d->Pp, nullptr);
                }
                case V::kiadd_64_imm__RsIR_RIR:
                case V::kiadd_64_noimm__RRR_RRR:
                case V::kiadd_64_noimm__RUR_RUR: {
                    const auto* d = dynamic_cast<const DecodedIADD4*>(&inst);
                    if (!d || !is_pt(d->Pu)) return {};
                    return emit(Code::kAddPair, d->Rd, d->Ra, &d->b);
                }
                default: return {};
            }
        }
        case M::kIADD3: {
            if (const auto* d = dynamic_cast<const DecodedIADD36*>(&inst)) {
                if (is_pt(d->Pu) && is_pt(d->Pv) && !(d->Ra.flags && d->b.flags))
                    return emit(Code::kAdd3, d->Rd, d->Ra, &d->b, &d->Rc);
                return add_with_carry(d->Rd, d->Pu, &d->Pv, d->Ra, d->b, &d->Rc,
                                      nullptr, nullptr);
            }
            if (const auto* d = dynamic_cast<const DecodedIADD38*>(&inst))
                return add_with_carry(d->Rd, d->Pu, &d->Pv, d->Ra, d->b, &d->Rc,
                                      &d->Pp, &d->Pq);
            return {};
        }
        case M::kIMNMX:
        case M::kVIMNMX: {
            // Only plain word comparisons. Negation and ReLU in vector
            // formats act before truncation, and Pu/Pv make ties visible.
            auto compare = [&](const auto& d) -> std::optional<Op> {
                const auto fmt = static_cast<unsigned>(d.fmt);
                if (fmt > 1 || d.Ra.flags || d.b.flags || !predicate(op.condition, d.Pp))
                    return {};
                op.aux = static_cast<std::uint8_t>(fmt);
                return emit(Code::kMinMax, d.Rd, d.Ra, &d.b);
            };
            if (const auto* d = dynamic_cast<const DecodedIMNMX4*>(&inst))
                return compare(*d);
            if (const auto* d = dynamic_cast<const DecodedVIMNMX4*>(&inst)) {
                if (d->relu == RELU::knorelu) return compare(*d);
            }
            if (const auto* d = dynamic_cast<const DecodedVIMNMX6*>(&inst)) {
                if (d->relu == RELU::knorelu && is_pt(d->Pu) && is_pt(d->Pv))
                    return compare(*d);
            }
            return {};
        }
        case M::kVIADD: {
            // Both word formats wrap modulo 2^32, including negated inputs.
            const auto* d = dynamic_cast<const DecodedVIADD3*>(&inst);
            if (!d || d->isat != ISAT::knoisat ||
                (d->fmt != FMT_viadd::kU32 && d->fmt != FMT_viadd::kS32)) return {};
            return emit(Code::kAdd3, d->Rd, d->Ra, &d->b);
        }
        case M::kIMAD: {
            if (const auto* d = dynamic_cast<const DecodedIMAD5_4*>(&inst)) {
                // Only the low word consumes Pp without writing a
                // carry-out. The high and wide forms read a pair for C.
                switch (inst.variant_class) {
                    case V::kimad_x__RRR_RRR:
                    case V::kimad_x__RUR_RUR:
                    case V::kimad_x__RRU_RRU:
                    case V::kimad_x__RsIR_RIR:
                    case V::kimad_x__RRsI_RRI: break;
                    default: return {};
                }
                if (d->Ra.flags || d->b.flags || (d->c.flags & ~8u) ||
                    !predicate(op.condition, d->Pp)) return {};
                auto c = d->c;
                c.flags = 0;
                auto mad = emit(Code::kMadCarry, d->Rd, d->Ra, &d->b, &c);
                if (mad && d->c.flags) mad->src[2].mod = Mod::kComplement;
                return mad;
            }
            if (const auto* d = dynamic_cast<const DecodedIMAD4*>(&inst)) {
                if (d->subclass != 0 || d->Ra.flags || d->b.flags) return {};
                return emit(Code::kMad, d->Rd, d->Ra, &d->b, &d->c);
            }
            const auto* d = dynamic_cast<const DecodedIMAD5_0*>(&inst);
            if (!d || !is_pt(d->Pu) || d->Ra.flags || d->b.flags) return {};
            op.aux = static_cast<std::uint8_t>(d->fmt);
            if (op.aux > 1) return {};
            switch (inst.variant_class) {
                case V::kimad_wide__RRR_RRR:
                case V::kimad_wide__RUR_RUR:
                case V::kimad_wide__RRU_RRU:
                case V::kimad_wide__RsIR_RIR:
                    return emit(Code::kMadWide, d->Rd, d->Ra, &d->b, &d->c);
                case V::kimad_hi__RRR_RRR:
                case V::kimad_hi__RUR_RUR:
                case V::kimad_hi__RRU_RRU:
                case V::kimad_hi__RsIR_RIR:
                    return emit(Code::kMadHigh, d->Rd, d->Ra, &d->b, &d->c);
                default: return {};
            }
        }
        case M::kISETP: {
            // A single, unguarded output defines the whole active mask.
            const auto* d = dynamic_cast<const DecodedISETP5*>(&inst);
            if (!d || op.guard != kTrue || !is_pt(d->Pv) ||
                !predicate(op.dst, d->Pu) || op.dst >= kTrue || !predicate(op.condition, d->Pp) ||
                static_cast<unsigned>(d->fmt) > 1 || static_cast<unsigned>(d->bop) > 2 ||
                static_cast<unsigned>(d->icmp) > 7 || d->Ra.flags || d->b.flags ||
                !source(op.src[0], d->Ra, false) || !source(op.src[1], d->b, false))
                return {};
            op.code = Code::kCompare;
            op.logical = static_cast<std::uint8_t>(d->bop);
            op.aux = static_cast<unsigned>(d->icmp) | (static_cast<unsigned>(d->fmt) << 3);
            return op;
        }
        case M::kFSETP: {
            // Reading Pp first handles compiler-generated P0 = cmp || P0 chains.
            if (op.guard != kTrue) return {};
            auto compare = [&](const auto& d) -> std::optional<Op> {
                if (!predicate(op.dst, d.Pu) || op.dst >= kTrue ||
                    !source(op.src[0], d.Ra, true) || !source(op.src[1], d.b, true) ||
                    static_cast<unsigned>(d.fcomp) > 15) return {};
                op.ignored_modifier = static_cast<unsigned>(d.ftz) != 0;
                if (op.ignored_modifier && policy != FastFpFallback::kNone) return {};
                op.code = Code::kFCompare;
                op.aux = static_cast<std::uint8_t>(d.fcomp);
                return op;
            };
            if (const auto* d = dynamic_cast<const DecodedFSETP5*>(&inst)) {
                if (!is_pt(d->Pv) || !predicate(op.condition, d->Pp) ||
                    static_cast<unsigned>(d->bop) > 2) return {};
                op.logical = static_cast<std::uint8_t>(d->bop);
                return compare(*d);
            }
            if (const auto* d = dynamic_cast<const DecodedFSETP3*>(&inst)) return compare(*d);
            return {};
        }
        case M::kLEA: {
            // A plain low-word shift discards the overflow before adding
            // the base. Only that addition produces the address carry.
            auto plain = [&](const auto* d) {
                if (!d || d->Ra.flags || d->b.flags) return false;
                const auto shift = operand_value_as_i64(d->scaleU5);
                if (shift < 0 || shift >= 32) return false;
                op.aux = static_cast<std::uint8_t>(shift);
                return true;
            };
            switch (inst.variant_class) {
                case V::klea_lo_imm__RuIR_RIR:
                case V::klea_lo_noimm__RRR_RRR:
                case V::klea_lo_noimm__RUR_RUR: {
                    const auto* d = dynamic_cast<const DecodedLEA5*>(&inst);
                    if (!plain(d)) return {};
                    if (is_pt(d->Pu)) {
                        auto lowered = emit(Code::kMad, d->Rd, d->Ra, nullptr, &d->b);
                        if (lowered) lowered->src[1] = {1u << op.aux, Kind::kLiteral};
                        return lowered;
                    }
                    if (op.guard != kTrue || !predicate(op.pu, d->Pu) || op.pu >= kTrue)
                        return {};
                    return emit(Code::kLeaLow, d->Rd, d->Ra, &d->b);
                }
                case V::klea_hi_imm_sx32__RuIR_RIR:
                case V::klea_hi_noimm_sx32__RRR_RRR:
                case V::klea_hi_noimm_sx32__RUR_RUR: {
                    const auto* d = dynamic_cast<const DecodedLEA5*>(&inst);
                    if (!plain(d) || !is_pt(d->Pu)) return {};
                    op.condition = kFalse;  // the non-.X forms have no carry input
                    return emit(Code::kLeaSignedHigh, d->Rd, d->Ra, &d->b);
                }
                case V::klea_hi_imm__RRuI_RRI:
                case V::klea_hi_imm__RuIR_RIR:
                case V::klea_hi_noimm__RRR_RRR:
                case V::klea_hi_noimm__RUR_RUR: {
                    const auto* d = dynamic_cast<const DecodedLEA6_0*>(&inst);
                    if (!plain(d) || d->c.flags || !is_pt(d->Pu)) return {};
                    op.condition = kFalse;
                    return emit(Code::kLeaHigh, d->Rd, d->Ra, &d->b, &d->c);
                }
                case V::klea_hi_imm_sx32_x__RuIR_RIR:
                case V::klea_hi_noimm_sx32_x__RRR_RRR:
                case V::klea_hi_noimm_sx32_x__RUR_RUR: {
                    const auto* d = dynamic_cast<const DecodedLEA6_1*>(&inst);
                    if (!plain(d) || !is_pt(d->Pu) || !predicate(op.condition, d->Pp))
                        return {};
                    return emit(Code::kLeaSignedHigh, d->Rd, d->Ra, &d->b);
                }
                case V::klea_hi_imm_x__RRuI_RRI:
                case V::klea_hi_imm_x__RuIR_RIR:
                case V::klea_hi_noimm_x__RRR_RRR:
                case V::klea_hi_noimm_x__RUR_RUR: {
                    const auto* d = dynamic_cast<const DecodedLEA7*>(&inst);
                    if (!plain(d) || d->c.flags || !is_pt(d->Pu) ||
                        !predicate(op.condition, d->Pp)) return {};
                    return emit(Code::kLeaHigh, d->Rd, d->Ra, &d->b, &d->c);
                }
                default: return {};
            }
        }
        case M::kIABS: {
            const auto* d = dynamic_cast<const DecodedIABS2*>(&inst);
            if (!d) return {};
            return emit(Code::kAbs, d->Rd, d->b);
        }
        case M::kPOPC: {
            const auto* d = dynamic_cast<const DecodedPOPC2*>(&inst);
            if (!d || d->b.flags) return {};
            return emit(Code::kPopcount, d->Rd, d->b);
        }
        case M::kSGXT: {
            const auto* d = dynamic_cast<const DecodedSGXT3*>(&inst);
            if (!d || inst.variant_class != V::ksgxt__RuIR_RIR || d->Ra.flags || d->b.flags)
                return {};
            auto width = static_cast<unsigned>(operand_value_as_i64(d->b));
            if (static_cast<int>(d->cw)) width &= 31;
            if (width >= 32) return emit(Code::kMov, d->Rd, d->Ra);
            if (!width) {
                if (!destination(Code::kMov, d->Rd)) return {};
                return op; // zero-width extraction always reads RZ
            }
            if (static_cast<int>(d->fmt)) {
                op.aux = static_cast<std::uint8_t>(32 - width);
                return emit(Code::kSignExtend, d->Rd, d->Ra);
            }
            op.aux = 0xc0; // A & B
            op.src[1] = {(1u << width) - 1, Kind::kLiteral};
            return emit(Code::kLut, d->Rd, d->Ra);
        }
        case M::kSHF: {
            // The low half of a left shift and the high half of a right
            // shift have no cross-word input for distances below 32.
            const auto* d = dynamic_cast<const DecodedSHF4*>(&inst);
            if (!d || inst.variant_class != V::kshf__RuIR_RIR ||
                static_cast<int>(d->xor_) || d->Ra.flags || d->b.flags || d->c.flags)
                return {};
            const auto shift = operand_value_as_i64(d->b);
            if (shift < 0 || shift > 31) return {};
            op.aux = static_cast<std::uint8_t>(shift);
            const bool right = static_cast<int>(d->dir);
            if (right != static_cast<bool>(d->hilo)) return {};
            if (!right) return emit(Code::kShiftLeft, d->Rd, d->Ra);
            return emit((static_cast<int>(d->fmt) & 1) ? Code::kShiftRight :
                        Code::kShiftSigned, d->Rd, d->c);
        }
        case M::kPRMT: {
            const auto* d = dynamic_cast<const DecodedPRMT4*>(&inst);
            if (!d || static_cast<int>(d->pmode) || d->Ra.flags || d->b.flags || d->c.flags)
                return {};
            if (inst.variant_class == V::kprmt__RuIR_RIR) {
                op.bytes = static_cast<std::uint16_t>(operand_value_as_i64(d->b));
                if (!(op.bytes & 0x8888u))
                    return emit(Code::kPermute, d->Rd, d->Ra, &d->c);
            }
            // The four nibbles of B select from the eight bytes in A/C.
            // The generic form also handles immediate sign replication.
            return emit(Code::kDynamicPermute, d->Rd, d->Ra, &d->b, &d->c);
        }
        case M::kSHFL: {
            const auto* d = dynamic_cast<const DecodedSHFL5*>(&inst);
            if (!d || !is_pt(d->Pu) || d->Ra.flags || d->b.flags || d->c.flags)
                return {};
            const auto mode = static_cast<unsigned>(d->shflmd);
            const bool zero = inst.variant_class == V::kshfl__RIR &&
                              operand_value_as_i64(d->c) == kZero;
            if (!zero && inst.variant_class != V::kshfl__RII) return {};
            const auto clamp = zero ? 0 : operand_value_as_i64(d->c);
            if (mode > 3 || clamp != (mode == 1 ? 0 : 31)) return {};
            constexpr Code ops[]{Code::kShuffleIndex, Code::kShuffleUp,
                                 Code::kShuffleDown, Code::kButterfly};
            op.aux = static_cast<std::uint8_t>(operand_value_as_i64(d->b) & 31);
            return emit(ops[mode], d->Rd, d->Ra);
        }
        case M::kVOTE: {
            const auto* d = dynamic_cast<const DecodedVOTE3*>(&inst);
            if (!d || inst.variant_class != V::kvote_ || !is_pt(d->Pu) ||
                !predicate(op.condition, d->Pp) || !destination(Code::kBallot, d->Rd))
                return {};
            return op; // ALL, ANY and EQ differ only in their discarded Pu
        }
        case M::kLOP3: {
            auto lut = [&](const auto& d, const OperandValue* p, bool and_pred) -> std::optional<Op> {
                op.aux = static_cast<std::uint8_t>(operand_value_as_i64(d.imm8));
                auto result = emit(Code::kLut, d.Rd, d.Ra, &d.b, &d.Rc);
                if (!result || is_pt(d.Pu)) return result;
                if (op.guard != kTrue || !predicate(result->pu, d.Pu) || result->pu >= kTrue)
                    return {};
                if (result->dst == kZero) {
                    // A discarded register leaves one predicate output.
                    result->code = Code::kLutPredicate;
                    result->dst = result->pu;
                    result->pu = kTrue;
                }
                if (p) {
                    if (!predicate(result->condition, *p)) return {};
                    result->logical = and_pred ? 0 : 1;
                }
                return result;
            };
            if (const auto* d = dynamic_cast<const DecodedLOP37*>(&inst))
                return lut(*d, &d->Pp, static_cast<bool>(d->pop));
            if (const auto* d = dynamic_cast<const DecodedLOP36_1*>(&inst))
                return lut(*d, nullptr, false);
            return {};
        }
        case M::kSEL: {
            if (inst.variant_class != V::ksel__RRR_RRR &&
                inst.variant_class != V::ksel__RuIR_RIR &&
                inst.variant_class != V::ksel__RUR_RUR)
                return {};  // SEL.64 reads and writes pairs.
            const auto* d = dynamic_cast<const DecodedSEL4*>(&inst);
            if (!d || d->Ra.flags || d->b.flags || !predicate(op.condition, d->Pp))
                return {};
            return emit(Code::kSelect, d->Rd, d->Ra, &d->b);
        }
        case M::kFSEL: {
            const auto* d = dynamic_cast<const DecodedFSEL4*>(&inst);
            if (!d || !predicate(op.condition, d->Pp)) return {};
            op.ignored_modifier = static_cast<int>(d->ftz) != 0;
            return emit(Code::kFSelect, d->Rd, d->Ra, &d->b);
        }
        case M::kFADD: {
            const auto* d = dynamic_cast<const DecodedFADD3*>(&inst);
            if (!d) return {};
            op.sat = static_cast<int>(d->sat) != 0;
            op.ignored_modifier = static_cast<int>(d->rnd) != 0 ||
                                  static_cast<int>(d->ftz) != 0;
            return emit(Code::kFAdd, d->Rd, d->Ra, &d->c);
        }
        case M::kFMUL: {
            const auto* d = dynamic_cast<const DecodedFMUL3*>(&inst);
            if (!d || d->scale != Scale::knoscale) return {};
            op.sat = static_cast<int>(d->sat) != 0;
            op.ignored_modifier = static_cast<int>(d->rnd) != 0 ||
                                  static_cast<int>(d->fmz) != 0;
            return emit(Code::kFMul, d->Rd, d->Ra, &d->b);
        }
        case M::kFFMA: {
            const auto* d = dynamic_cast<const DecodedFFMA4*>(&inst);
            if (!d) return {};
            op.sat = static_cast<int>(d->sat) != 0;
            op.ignored_modifier = static_cast<int>(d->rnd) != 0 ||
                                  static_cast<int>(d->fmz) != 0;
            return emit(Code::kFma, d->Rd, d->Ra, &d->b, &d->c);
        }
        // FP64 uses consecutive register pairs. The generic path handles
        // literals, sign/absolute modifiers and directed rounding modes.
        case M::kDADD: {
            const auto* d = dynamic_cast<const DecodedDADD3*>(&inst);
            if (!d || static_cast<unsigned>(d->rnd)) return {};
            return emit(Code::kDAdd, d->Rd, d->Ra, &d->c);
        }
        case M::kDMUL: {
            const auto* d = dynamic_cast<const DecodedDMUL3*>(&inst);
            if (!d || static_cast<unsigned>(d->rnd)) return {};
            return emit(Code::kDMul, d->Rd, d->Ra, &d->b);
        }
        case M::kDFMA: {
            const auto* d = dynamic_cast<const DecodedDFMA4*>(&inst);
            if (!d || static_cast<unsigned>(d->rnd)) return {};
            return emit(Code::kDFma, d->Rd, d->Ra, &d->b, &d->c);
        }
        case M::kI2F:
        case M::kI2FP: {
            auto integer_to_float = [&](const auto& d, Code code) -> std::optional<Op> {
                const auto src = static_cast<unsigned>(d.srcfmt);
                if (static_cast<unsigned>(d.dstfmt) != 2 || (src != 4 && src != 5) ||
                    static_cast<unsigned>(d.rnd) != 0 || d.b.flags)
                    return {};
                op.aux = src == 5;  // S32
                return emit(code, d.Rd, d.b);
            };
            if (auto* d = dynamic_cast<const DecodedI2F2*>(&inst))
                return integer_to_float(*d, Code::kI2F);
            if (auto* d = dynamic_cast<const DecodedI2FP2*>(&inst))
                return integer_to_float(*d, Code::kI2FP);
            return {};
        }
        case M::kF2I: {
            const auto* d = dynamic_cast<const DecodedF2I2*>(&inst);
            if (!d || static_cast<unsigned>(d->dstfmt) != 5 ||
                static_cast<unsigned>(d->srcfmt) != 2 || static_cast<unsigned>(d->rnd) != 3 ||
                static_cast<unsigned>(d->ftz))
                return {};
            op.aux = static_cast<unsigned>(d->ntz);  // NaN -> zero
            return emit(Code::kTruncate, d->Rd, d->b);
        }
        case M::kF2F: {
            const auto* d = dynamic_cast<const DecodedF2F2*>(&inst);
            if (!d || d->b.flags || static_cast<int>(d->ftz) || static_cast<int>(d->rnd))
                return {};
            const auto format = static_cast<unsigned>(d->dstfmt_srcfmt);
            if (inst.variant_class == V::kf2f_f32_downconvert__RRR_RRR && format == 20)
                return emit(Code::kBfloat, d->Rd, d->b);
            if (inst.variant_class != V::kf2f_f32_upconvert__RRR_RRR ||
                static_cast<unsigned>(d->hsel) > 1) return {};
            op.aux = static_cast<unsigned>(d->hsel);
            if (format == 12) return emit(Code::kHalfToBfloat, d->Rd, d->b);
            if (format == 33) return emit(Code::kBfloatToHalf, d->Rd, d->b);
            return {};
        }
        case M::kHADD2: {
            const auto* d = dynamic_cast<const DecodedHADD23*>(&inst);
            if (inst.variant_class != V::khadd2_F32__RR || !d ||
                operand_value_as_i64(d->Ra) != kZero || d->Ra.flags != 1 ||
                d->c.flags || static_cast<int>(d->sat) || static_cast<int>(d->ftz))
                return {};
            const auto swizzle = static_cast<unsigned>(d->iswzB_as_C);
            if (swizzle != 2 && swizzle != 3) return {};
            op.aux = swizzle & 1;
            return emit(Code::kWidenHalf, d->Rd, d->c);
        }
        case M::kF2FP: {
            if (inst.variant_class == V::kf2fp_f32_to_8b_downconvert__RRR) {
                const auto* d = dynamic_cast<const DecodedF2FP4*>(&inst);
                if (!d || d->Ra.flags || d->b.flags || d->c.flags ||
                    static_cast<int>(d->srcfmt) || static_cast<int>(d->merge) != 5 ||
                    static_cast<int>(d->satfinite) != 1 || static_cast<int>(d->relu) ||
                    static_cast<int>(d->rndMode) || static_cast<unsigned>(d->extract) > 1)
                    return {};
                // The input fields are identical but Hopper's decoded
                // destination codes are 4/5. Blackwell uses 8/9.
                const unsigned e5m2 = inst.architecture == Architecture::kSm90 ? 4 : 8;
                const auto dst = static_cast<unsigned>(d->dstfmt);
                if (dst != e5m2 && dst != e5m2 + 1) return {};
                op.aux = static_cast<std::uint8_t>(d->extract);
                return emit(dst == e5m2 ? Code::kPackE5M2 : Code::kPackE4M3,
                            d->Rd, d->Ra, &d->b, &d->c);
            }
            if (inst.variant_class == V::kf2fp_8b_upconvert__RRR) {
                const auto* d = dynamic_cast<const DecodedF2FP2*>(&inst);
                if (!d || d->b.flags || static_cast<int>(d->dstfmt) ||
                    static_cast<int>(d->merge) != 2 || static_cast<int>(d->relu) ||
                    static_cast<int>(d->satfinite) || static_cast<int>(d->rndMode) ||
                    static_cast<unsigned>(d->extract_B) > 1) return {};
                op.aux = static_cast<unsigned>(d->extract_B);
                switch (static_cast<unsigned>(d->srcfmt)) {
                    case 2: return emit(Code::kUnpackE5M2, d->Rd, d->b);
                    case 3: return emit(Code::kUnpackE4M3, d->Rd, d->b);
                    default: return {};
                }
            }
            const auto* d = dynamic_cast<const DecodedF2FP3_0*>(&inst);
            if (inst.variant_class != V::kf2fp__RRR || !d ||
                static_cast<unsigned>(d->dstfmt) > 1 || static_cast<int>(d->srcfmt) ||
                static_cast<int>(d->rndMode) || static_cast<int>(d->satfinite) ||
                static_cast<int>(d->relu) || static_cast<int>(d->merge) ||
                d->Ra.flags || d->b.flags)
                return {};
            op.aux = static_cast<unsigned>(d->dstfmt);
            return emit(Code::kPack16, d->Rd, d->Ra, &d->b);
        }
        case M::kHMUL2: {
            auto product = [&](const auto& d, const OperandValue* rhs, unsigned b)
                -> std::optional<Op> {
                if (d.Ra.flags || (rhs && rhs->flags) || static_cast<int>(d.sat) ||
                    static_cast<int>(d.fmz)) return {};
                const auto a = static_cast<unsigned>(d.iswzA);
                if (a == 1 || a > 3 || b == 1 || b > 3) return {};
                op.aux = static_cast<std::uint8_t>(a | (b << 2));
                switch (static_cast<unsigned>(d.ofmt)) {
                    case 0: return emit(Code::kHalfMul, d.Rd, d.Ra, rhs);
                    case 2: return emit(Code::kBfloatMul, d.Rd, d.Ra, rhs);
                    default: return {};
                }
            };
            if (inst.variant_class == V::khmul2__RI) {
                const auto* d = dynamic_cast<const DecodedHMUL24*>(&inst);
                if (!d) return {};
                const auto rhs = half_literals(d->Sb, d->Sb1);
                if (!rhs) return {};
                op.src[1] = *rhs;
                return product(*d, nullptr, 0);
            }
            const auto* d = dynamic_cast<const DecodedHMUL23*>(&inst);
            if (!d || (inst.variant_class != V::khmul2__RR && inst.variant_class != V::khmul2__RU))
                return {};
            return product(*d, &d->b, static_cast<unsigned>(d->iswzB));
        }
        case M::kHFMA2:
        case M::kHFMA2_MMA: {
            // -0 * +0 + C preserves every non-NaN half, including signed
            // zeros and subnormals. Triton uses this to load small integers
            // by bit pattern.
            if (inst.variant_class != V::khfma2__RRI &&
                inst.variant_class != V::khfma2_mma__RRI) return {};
            auto literal = [&](const auto& d) -> std::optional<Op> {
                if (static_cast<int>(d.ofmt) != 0 || static_cast<int>(d.fmz) != 0 ||
                    static_cast<int>(d.satrelu) != 0 || d.Ra.flags != 1 || d.Rb.flags ||
                    operand_value_as_i64(d.Ra) != kZero || operand_value_as_i64(d.Rb) != kZero ||
                    !destination(Code::kMov, d.Rd)) return {};
                const auto packed = half_literals(d.Sc, d.Sc1);
                if (!packed || ((packed->value >> 16) & 0x7fff) > 0x7c00 ||
                    (packed->value & 0x7fff) > 0x7c00) return {};
                op.src[0] = *packed;
                return op;
            };
            if (const auto* d = dynamic_cast<const DecodedHFMA25_2*>(&inst))
                return literal(*d);
            if (const auto* d = dynamic_cast<const DecodedHFMA2_MMA5_2*>(&inst))
                return literal(*d);
            return {};
        }
        default:
            return {};
    }
}

}  // namespace semu::fast
