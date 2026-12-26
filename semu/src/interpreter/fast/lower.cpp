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
           operand_value_as_i64(p) == kTrue;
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

    auto emit = [&](Code code, const OperandValue& dst, const OperandValue& a,
                    const OperandValue* b = nullptr,
                    const OperandValue* c = nullptr) -> std::optional<Op> {
        if (static_cast<OperandKind>(dst.kind) != OperandKind::kRegister ||
            dst.flags != 0 || operand_value_as_i64(dst) < 0 ||
            operand_value_as_i64(dst) > kZero)
            return {};
        op.dst = static_cast<std::uint8_t>(operand_value_as_i64(dst));
        op.code = code;
        const bool fp = op.arithmetic() || code == Code::kFSelect;
        if (!source(op.src[0], a, fp) ||
            (b && !source(op.src[1], *b, fp)) ||
            (c && !source(op.src[2], *c, fp)))
            return {};
        if (op.ignored_modifier && policy != FastFpFallback::kNone)
            return {};  // scalar path applies the requested mode and accounting
        return op;
    };

    // Keep the shape checks here, at plan creation, so a new architecture's
    // alternative encoding cannot turn into an unchecked downcast at issue.
    // See notes/sm120/instr/{mov,iadd3,imad,lop3,fadd,fmul,ffma,fsel}.md.
    switch (inst.mnemonic) {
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
        case M::kIADD3: {
            const auto* d = dynamic_cast<const DecodedIADD36*>(&inst);
            if (!d || !is_pt(d->Pu) || !is_pt(d->Pv)) return {};
            return emit(Code::kAdd3, d->Rd, d->Ra, &d->b, &d->Rc);
        }
        case M::kIMAD: {
            const auto* d = dynamic_cast<const DecodedIMAD4*>(&inst);
            if (!d || d->subclass != 0) return {};  // LO, no carry in/out
            return emit(Code::kMad, d->Rd, d->Ra, &d->b, &d->c);
        }
        case M::kLEA: {
            if (inst.variant_class != V::klea_lo_imm__RuIR_RIR &&
                inst.variant_class != V::klea_lo_noimm__RRR_RRR &&
                inst.variant_class != V::klea_lo_noimm__RUR_RUR)
                return {};
            const auto* d = dynamic_cast<const DecodedLEA5*>(&inst);
            if (!d || !is_pt(d->Pu) || d->Ra.flags || d->b.flags) return {};
            const auto shift = operand_value_as_i64(d->scaleU5);
            if (shift < 0 || shift >= 32) return {};
            auto lowered = emit(Code::kMad, d->Rd, d->Ra, nullptr, &d->b);
            if (lowered) lowered->src[1] = {1u << shift, Kind::kLiteral};
            return lowered;
        }
        case M::kIABS: {
            const auto* d = dynamic_cast<const DecodedIABS2*>(&inst);
            if (!d) return {};
            return emit(Code::kAbs, d->Rd, d->b);
        }
        case M::kLOP3: {
            auto lut = [&](const auto& d) -> std::optional<Op> {
                if (!is_pt(d.Pu)) return {};
                op.aux = static_cast<std::uint8_t>(operand_value_as_i64(d.imm8));
                return emit(Code::kLut, d.Rd, d.Ra, &d.b, &d.Rc);
            };
            if (const auto* d = dynamic_cast<const DecodedLOP37*>(&inst))
                return lut(*d);
            if (const auto* d = dynamic_cast<const DecodedLOP36_1*>(&inst))
                return lut(*d);
            return {};
        }
        case M::kSEL: {
            if (inst.variant_class != V::ksel__RRR_RRR &&
                inst.variant_class != V::ksel__RuIR_RIR &&
                inst.variant_class != V::ksel__RUR_RUR)
                return {};  // SEL.64 reads and writes pairs.
            const auto* d = dynamic_cast<const DecodedSEL4*>(&inst);
            if (!d || d->Ra.flags || d->b.flags ||
                static_cast<OperandKind>(d->Pp.kind) != OperandKind::kPredicate ||
                operand_value_as_i64(d->Pp) > kTrue)
                return {};
            op.aux = static_cast<std::uint8_t>(operand_value_as_i64(d->Pp) |
                                               ((d->Pp.flags & 4) ? kInvert : 0));
            return emit(Code::kSelect, d->Rd, d->Ra, &d->b);
        }
        case M::kFSEL: {
            const auto* d = dynamic_cast<const DecodedFSEL4*>(&inst);
            if (!d || static_cast<OperandKind>(d->Pp.kind) != OperandKind::kPredicate ||
                operand_value_as_i64(d->Pp) > kTrue)
                return {};
            op.aux = static_cast<std::uint8_t>(operand_value_as_i64(d->Pp) |
                                               ((d->Pp.flags & 4) ? kInvert : 0));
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
        default:
            return {};
    }
}

}  // namespace semu::fast
