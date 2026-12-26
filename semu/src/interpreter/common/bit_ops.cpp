#include "integer.hpp"

#include <algorithm>
#include <bit>

namespace semu {
namespace {
using namespace alu;
using M = isa::Mnemonic;

// Bit n is selected by (A[n] << 2) | (B[n] << 1) | C[n]. Apply the
// three mux layers to 32 bit positions in parallel.
Word lut3(Word a, Word b, Word c, unsigned table) {
    auto pair = [c, table](unsigned start) {
        const auto lo = 0u - ((table >> start) & 1u);
        const auto hi = 0u - ((table >> (start + 1)) & 1u);
        return (lo & ~c) | (hi & c);
    };
    return (~a & ((~b & pair(0)) | (b & pair(2)))) |
           (a & ((~b & pair(4)) | (b & pair(6))));
}

Word funnel(Word a, Word b, Word c, unsigned fmt, bool right, bool high, bool wrap) {
    // See tests/asm_construct/test_shf.py. The 32-bit pair of formats
    // clamps the shift, but still operates on the complete 64-bit funnel.
    const unsigned shift = wrap ? b & 31 : std::min(b, fmt >= 2 ? 32u : 64u);
    const Double pair = Double{a} | (Double{c} << 32);
    Double shifted;
    if (shift == 64)
        shifted = right && !(fmt & 1u) && (c >> 31) ? ~Double{0} : 0;
    else if (!right) shifted = pair << shift;
    else if (fmt & 1u) shifted = pair >> shift;
    else shifted = static_cast<Double>(static_cast<SDouble>(pair) >> shift);
    return static_cast<Word>(shifted >> (high ? 32 : 0));
}

Word byte_permute(Word a, Word select, Word c, unsigned mode) {
    // PRMT RIR: B is the selector, A and C provide the eight source bytes.
    // Specialized rows are the checked selectors in test_prmt.py.
    static constexpr unsigned selectors[6][4] = {
        {0x3210, 0x4321, 0x5432, 0x6543},
        {0x5670, 0x6701, 0x7012, 0x0123},
        {0x0000, 0x1111, 0x2222, 0x3333},
        {0x3210, 0x3211, 0x3222, 0x3333},
        {0x0000, 0x1110, 0x2210, 0x3210},
        {0x1010, 0x3232, 0x1010, 0x3232},
    };
    if (mode >= 1 && mode <= 6) select = selectors[mode - 1][select & 3];
    const Double bytes = (Double{c} << 32) | a;
    Word out = 0;
    for (unsigned i = 0; i < 4; ++i, select >>= 4) {
        Word byte = (bytes >> (8 * (select & 7))) & 255;
        if (select & 8) byte = (byte & 128) ? 255 : 0;
        out |= byte << (i * 8);
    }
    return out;
}

Word reverse_bits(Word x) {
    x = ((x & 0x55555555u) << 1) | ((x >> 1) & 0x55555555u);
    x = ((x & 0x33333333u) << 2) | ((x >> 2) & 0x33333333u);
    x = ((x & 0x0f0f0f0fu) << 4) | ((x >> 4) & 0x0f0f0f0fu);
    x = ((x & 0x00ff00ffu) << 8) | ((x >> 8) & 0x00ff00ffu);
    return (x << 16) | (x >> 16);
}

Double clmad(Double a, Double b, Double c, bool high) {
    while (b) {
        const unsigned shift = std::countr_zero(b);
        if (!high) c ^= a << shift;
        else if (shift != 0) c ^= a >> (64 - shift);
        b &= b - 1;
    }
    return c;
}
}  // namespace

Status execute_bits(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                    MemoryService& memory) {
    Operands ops(inst, w, memory);
    const auto m = inst.mnemonic;
    if (auto st = ops.resolve(m == M::kCLMAD ? 8 : 4); !st.ok()) return st;
    const auto d = ops.find({"Rd", "URd"});
    const auto a = ops.find({"Ra", "URa"});
    const auto b = ops.find({"Rb", "Sb", "URb"});
    const auto c = ops.find({"Rc", "Sc", "URc"});
    const auto pu = ops.find({"Pu", "UPu"});
    const auto pp = ops.find({"Pp", "UPp"});
    const auto fmt = static_cast<unsigned>(ops.value("fmt"));
    const auto table = static_cast<unsigned>(ops.value("imm8"));
    const auto permute_mode = static_cast<unsigned>(ops.value("pmode"));
    const bool and_predicate = ops.value("pop");
    const bool right = ops.value("dir");
    const bool high = ops.value("hilo");
    const bool wrap = ops.value("cw");
    const bool leading_zeros = ops.value("sh");
    const bool xor_halves = ops.value("xor");
    if (Operands::uniform(d)) mask &= 0u - mask;
    for (; mask; mask &= mask - 1) {
        const unsigned lane = std::countr_zero(mask);
        const auto va = modified(ops.u32(a, lane), a);
        const auto vb = modified(ops.u32(b, lane), b);
        const auto vc = modified(ops.u32(c, lane), c);
        Word out = 0;
        switch (m) {
            case M::kLOP3: case M::kULOP3: case M::kLOP: {
                out = lut3(va, vb, vc, table);
                const bool p = ops.pred(pp, lane, false);
                ops.write_pred(pu, lane, and_predicate ? (out && p) : (out || p));
                break;
            }
            case M::kSHF: case M::kUSHF:
                out = funnel(va, vb, vc, fmt, right, high, wrap);
                if (xor_halves) out ^= funnel(va, vb, vc, fmt, right, !high, wrap);
                break;
            case M::kPRMT: case M::kUPRMT:
                out = byte_permute(va, vb, vc, permute_mode);
                break;
            case M::kFLO: case M::kUFLO: {
                const auto value = fmt && (vb >> 31) ? ~vb : vb;
                const unsigned count = std::countl_zero(value);
                out = !value ? ~0u : leading_zeros ? count : 31 - count;
                ops.write_pred(pu, lane, value != 0);
                break;
            }
            case M::kBMSK: case M::kUBMSK: {
                const unsigned start = wrap ? va & 31 : va;
                if (start < 32) out = low_mask(wrap ? vb & 31 : vb) << start;
                break;
            }
            case M::kSGXT: case M::kUSGXT: {
                const auto length = wrap ? vb & 31 : vb;
                out = fmt ? static_cast<Word>(sign_extend(va, length)) : va & low_mask(length);
                break;
            }
            case M::kIABS: case M::kUIABS: out = (vb >> 31) ? 0u - vb : vb; break;
            case M::kBREV: case M::kUBREV: out = reverse_bits(vb); break;
            case M::kPOPC: case M::kUPOPC: out = std::popcount(vb); break;
            case M::kCLMAD:
                ops.write_pair(d, lane, clmad(ops.u64(a, lane), ops.u64(b, lane),
                                               ops.u64(c, lane), high));
                continue;
            case M::kUCLEA:
                // The field constSize does not affect this address on GB202.
                ops.write_pair(d, lane, (ops.u64(a, lane) << 6) + vb);
                ops.write_pred(pu, lane, false);
                continue;
            default: return Status::failure(Error::internal("invalid bit operation"));
        }
        ops.write(d, lane, out);
    }
    return Status::success();
}

}  // namespace semu
