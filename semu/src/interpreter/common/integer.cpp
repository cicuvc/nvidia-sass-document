#include "integer.hpp"

#include <bit>

namespace semu {
namespace {
using namespace alu;
using M = isa::Mnemonic;

// Do not use host signed overflow or assume a compiler-specific uint128_t.
template<typename T>
struct Sum {
    T value;
    bool carry;
};

template<typename T>
Sum<T> add(T a, T b, bool carry) {
    T partial = a + b;
    T value = partial + static_cast<T>(carry);
    return {value, partial < a || value < partial};
}

// Subtraction in the ISA is an addition with an inverted input and a
// carry-in. Folding that +1 into a width-limited negation loses the carry
// on -0. The extended (.X) forms have explicit ~ and predicate inputs.
template<typename T>
T add_input(T bits, Value source) {
    return Operands::invert(source) || Operands::negate(source) ? ~bits : bits;
}

// Signedness is selected by bit zero of FMT / REDUX_SZ. The upper
// comparison of a multiword .EX chain uses Pr to resolve an equality.
template<typename T>
bool lt(T a, T b, bool is_signed) {
    constexpr auto sign = T{1} << (sizeof(T) * 8 - 1);
    return is_signed ? (a ^ sign) < (b ^ sign) : a < b;
}

bool compare(unsigned test, bool less, bool equal) {
    // ICmpAll is exactly the truth table [GT, EQ, LT].
    return (test & (less ? 1u : equal ? 2u : 4u)) != 0;
}

template<typename T>
void add_words(Operands& ops, unsigned lane, Value d, Value pu, Value pv, T a, T b,
               T c, bool p, bool q, bool xor_c) {
    // GB202: moving the overflowing pair between A/B and B/C never
    // changes Pu. One carry sets Pu, two set both Pu and Pv.
    const auto ab = add(a, b, p);
    const auto abc = xor_c ? Sum<T>{ab.value ^ c, false} : add(ab.value, c, q);
    if constexpr (sizeof(T) == 8) ops.write_pair(d, lane, abc.value);
    else ops.write(d, lane, abc.value);
    ops.write_pred(pu, lane, ab.carry || abc.carry);
    ops.write_pred(pv, lane, ab.carry && abc.carry);
}

template<typename T>
void compare_words(Operands& ops, unsigned lane, T a, T b, bool sign,
                   unsigned code, unsigned bop, Value d, Value pu, Value pv,
                   bool p, bool q, bool extended, bool low) {
    const bool less = lt(a, b, sign);
    if (d) {
        // IMNMX with Pq set forces selection of the source indicated by Pp.
        const bool choose_a = (less || a == b || q) == p;
        if constexpr (sizeof(T) == 8) ops.write_pair(d, lane, choose_a ? a : b);
        else ops.write(d, lane, choose_a ? a : b);
        ops.write_pred(pu, lane, choose_a);
        ops.write_pred(pv, lane, a != b || q);
        return;
    }
    const bool result = (extended && a == b) ? low : compare(code, less, a == b);
    ops.write_pred(pu, lane, combine(bop, result, p));
    ops.write_pred(pv, lane, combine(bop, !result, p));
}

}  // namespace

Status execute_integer(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                       MemoryService& memory) {
    Operands ops(inst, w, memory);
    const auto m = inst.mnemonic;
    auto d = ops.find({"Rd", "URd"});
    const auto a = ops.find({"Ra", "URa"});
    auto b = ops.find({"Rb", "URb", "Sb"});
    const auto c = ops.find({"Rc", "URc", "Sc"});
    const auto pu = ops.find({"Pu", "UPu"});
    const auto pv = ops.find({"Pv", "UPv"});
    const auto pp = ops.find({"Pp", "UPp"});
    const auto pq = ops.find({"Pq", "UPq"});
    const auto pr = ops.find({"Pr", "UPr"});
    const auto format = static_cast<unsigned>(ops.value("fmt"));
    const bool sign = format & 1;
    const auto width = ops.modifier_type("wide");
    const bool high = width.starts_with("HIONLY");
    const bool wide = width == "WIDEONLY";
    const bool pair = ops.has("size") || m == M::kMOV64IUR || m == M::kUIADD3_64 ||
                      format >= 2 || ops.modifier_type("fmt") == "FMT_64_DIST";
    const bool c_pair = (wide || high) && c && shape::is_constant(*c);
    if (auto st = ops.resolve(pair || c_pair ? 8 : 4); !st.ok()) return st;

    // MOV R[URd], src and MOV Rd, R[URb] sample the uniform selector
    // once at issue. Resolve it before the uniform-destination shortcut
    // so the actual data transfer still covers every participating lane.
    shape::OperandValue indexed{};
    if (m == M::kMOV) {
        const bool source = ops.find({"indexURb"});
        if (source || ops.find({"indexURd"})) {
            auto& operand = source ? b : d;
            indexed.kind = static_cast<std::uint8_t>(Operands::Kind::kRegister);
            indexed.v.reg_idx = ops.u32(operand, 0) & 0xffu;
            operand = &indexed;
        }
    }

    if (m == M::kR2UR) {
        // nvcc transfers divergent handles one group at a time. The low
        // word replaces Pu and .OR accumulates mismatches in the high word.
        const bool accumulate = ops.has("OR");
        const auto value = ops.u32(a, std::countr_zero(mask));
        ops.write(d, 0, value);
        for (; mask; mask &= mask - 1) {
            const auto lane = std::countr_zero(mask);
            const bool mismatch = ops.u32(a, lane) != value;
            if (!accumulate || mismatch) ops.write_pred(pu, lane, mismatch);
        }
        return Status::success();
    }

    const bool hi_address = ops.modifier_type("hilo").starts_with("HIONLY");
    const bool sx32 = ops.has("sx32");
    const auto scale = static_cast<unsigned>(ops.value("scaleU5")) & 31;
    const auto cmp = static_cast<unsigned>(ops.value("icmp"));
    const auto bop = static_cast<unsigned>(ops.value("bop"));
    if (Operands::uniform(d) || Operands::uniform(pu)) mask &= 0u - mask;
    for (; mask; mask &= mask - 1) {
        const auto lane = std::countr_zero(mask);
        const auto va = ops.u32(a, lane);
        const auto vb = ops.u32(b, lane);
        const auto vc = ops.u32(c, lane);
        const bool p = ops.pred(pp, lane, false);
        const bool q = ops.pred(pq, lane, false);
        switch (m) {
            case M::kMOV: case M::kMOV32I: case M::kMOV64IUR: case M::kUMOV:
                if (pair) ops.write_pair(d, lane, ops.u64(b, lane));
                else ops.write(d, lane, vb);
                break;
            case M::kSEL: case M::kUSEL:
                if (pair) ops.write_pair(d, lane, ops.u64(p ? a : b, lane));
                else ops.write(d, lane, p ? va : vb);
                break;
            case M::kIADD: case M::kIADD3: case M::kUIADD3: case M::kUIADD3_64: {
                const bool first = p || Operands::negate(a) || Operands::negate(b);
                const bool second = q || Operands::negate(c);
                if (pair)
                    add_words(ops, lane, d, pu, pv, add_input(ops.u64(a, lane), a),
                              add_input(ops.u64(b, lane), b), add_input(ops.u64(c, lane), c),
                              first, second, false);
                else
                    add_words(ops, lane, d, pu, pv, add_input(va, a), add_input(vb, b),
                              add_input(vc, c), first, second, m == M::kIADD && c);
                break;
            }
            case M::kIMAD: case M::kUIMAD: case M::kIMUL: {
                // High and wide take a *pair* for C. The low part can carry
                // into the high word even when the former is discarded.
                const Double product = sign ?
                    static_cast<Double>(SDouble{static_cast<SWord>(va)} * static_cast<SWord>(vb)) :
                    Double{va} * vb;
                if (high || wide) {
                    const auto bits = ops.u64(c, lane);
                    const auto sum = m == M::kIMUL ? Sum<Double>{product ^ modified(bits, c), false} :
                        add(product, add_input(bits, c), p || Operands::negate(c));
                    if (wide) ops.write_pair(d, lane, sum.value);
                    else ops.write(d, lane, static_cast<Word>(sum.value >> 32));
                    ops.write_pred(pu, lane, sum.carry);
                } else {
                    const auto addend = modified(vc, c);
                    const auto lo = static_cast<Word>(product);
                    ops.write(d, lane, m == M::kIMUL ? lo ^ addend : lo + addend + p);
                }
                break;
            }
            case M::kLEA: case M::kULEA: case M::kISCADD: {
                // The funnel shifts {Rc, Ra}. In .HI.X the inversion covers
                // the complete selected word and Pp adds the low-word carry.
                const Word upper = sx32 && (va >> 31) ? 0xffffffffu : vc;
                const Double shifted = ((Double{upper} << 32) | va) << scale;
                const auto part = static_cast<Word>(shifted >> (hi_address ? 32 : 0));
                const auto sum = add(add_input(part, a), add_input(vb, b),
                                     p || Operands::negate(a) || Operands::negate(b));
                ops.write(d, lane, sum.value);
                ops.write_pred(pu, lane, sum.carry);
                break;
            }
            case M::kISETP: case M::kUISETP: case M::kIMNMX: case M::kUIMNMX: {
                const bool control = !pp || p;
                const auto low = ops.pred(pr, lane, false);
                if (pair)
                    compare_words(ops, lane, ops.u64(a, lane), ops.u64(b, lane), sign,
                                  cmp, bop, d, pu, pv, control, q, pr, low);
                else
                    compare_words(ops, lane, va, vb, sign, cmp, bop, d, pu, pv, control,
                                  q, pr, low);
                break;
            }
            default: return Status::failure(Error::internal("invalid integer opcode"));
        }
    }
    return Status::success();
}

}  // namespace semu
