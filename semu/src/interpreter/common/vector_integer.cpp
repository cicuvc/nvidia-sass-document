#include "integer.hpp"

#include <algorithm>
#include <bit>

namespace semu {
namespace {
using namespace alu;
using M = isa::Mnemonic;

// Interpret one independently signed or unsigned sub-word. Use a wide
// intermediate so .ISAT is applied before any truncation.
SDouble component(Word bits, unsigned width, bool sign) {
    return sign ? static_cast<SDouble>(sign_extend(bits, width)) :
                  static_cast<SDouble>(bits & low_mask(width));
}

Word dot(Word a, Word b, Word c, bool signed_a, bool signed_b, unsigned mode) {
    const unsigned width = mode ? 16 : 8;
    if (mode == 3) b >>= 16;
    for (unsigned i = 0; i < 32 / width; ++i)
        c += static_cast<Word>(component(a >> (width * i), width, signed_a) *
                               component(b >> (8 * i), 8, signed_b));
    return c;
}
}  // namespace

Status execute_vector_int(WarpState& w, std::uint32_t mask,
                          const DecodedInstruction& inst, MemoryService& memory) {
    Operands ops(inst, w, memory);
    if (auto st = ops.resolve(); !st.ok()) return st;
    const auto m = inst.mnemonic;
    const auto d = ops.find({"Rd", "URd"});
    const auto a = ops.find({"Ra", "URa"});
    const auto b = ops.find({"Rb", "Sb", "URb"});
    const auto c = ops.find({"Rc", "Sc", "URc"});
    const auto pu = ops.find({"Pu", "UPu"});
    const auto pv = ops.find({"Pv", "UPv"});
    const auto pp = ops.find({"Pp", "UPp"});
    const auto fmt = static_cast<unsigned>(ops.value("fmt"));
    const bool sat = ops.value("isat");
    const bool relu = ops.value("relu");
    const bool acc = ops.value("red");
    const auto mode = static_cast<unsigned>(ops.value("mode"));
    const bool signed_a = ops.value("SrcAFmt");
    const bool signed_b = ops.value("SrcBFmt");
    const bool add = m == M::kVIADD || m == M::kUVIADD;
    const bool diff = m == M::kVABSDIFF || m == M::kVABSDIFF4;
    // VIADD's low two width/sign bits are reversed relative to VIMNMX.
    const bool sign = (add && fmt < 4) ? (fmt & 2u) != 0 : (fmt & 1u) != 0;
    const unsigned width = m == M::kVABSDIFF4 || fmt >= 4 ? 8 :
                           (add ? fmt & 1u : fmt & 2u) ? 16 : 32;
    const SDouble minval = sign ? -(SDouble{1} << (width - 1)) : 0;
    const SDouble maxval = (SDouble{1} << (width - static_cast<unsigned>(sign))) - 1;
    if (Operands::uniform(d)) mask &= 0u - mask;
    for (; mask; mask &= mask - 1) {
        const auto lane = std::countr_zero(mask);
        const Word va = ops.u32(a, lane), vb = ops.u32(b, lane), vc = ops.u32(c, lane);
        if (m == M::kIDP) {
            ops.write(d, lane, dot(va, vb, modified(vc, c), signed_a, signed_b, mode));
            continue;
        }
        const bool minimum = ops.pred(pp, lane);
        auto select = [minimum](SDouble x, SDouble y) {
            return minimum ? std::min(x, y) : std::max(x, y);
        };
        const bool accumulate = m == M::kVABSDIFF || (m == M::kVABSDIFF4 && acc);
        Double sum = accumulate ? vc : 0;
        Word result = 0;
        bool selected_a = false;
        for (unsigned shift = 0; shift < 32; shift += width) {
            auto x = component(va >> shift, width, sign);
            auto y = component(vb >> shift, width, sign);
            const auto z = component(vc >> shift, width, sign);
            if (Operands::negate(a)) x = -x;
            if (Operands::negate(b)) y = -y;
            SDouble v;
            if (add) v = x + y;
            else if (diff) v = x < y ? y - x : x - y;
            else if (m == M::kVIADDMNMX) {
                // ptxas uses U32 addition of -base followed by MIN to
                // bound jump-table indices. Wrap each sum to its element
                // width before comparing, including packed 16-bit sums.
                const auto wrapped = component(static_cast<Word>(x + y), width, sign);
                v = select(wrapped, z);
            }
            else if (m == M::kVIMNMX3) v = select(select(x, y), z);
            else {
                selected_a = minimum ? x <= y : x > y;
                v = selected_a ? x : y;
            }
            if (relu) v = std::max<SDouble>(v, 0);
            if (sat) v = std::clamp(v, minval, maxval);
            if (accumulate) sum += static_cast<Double>(v);
            else result |= (static_cast<Word>(v) & low_mask(width)) << shift;
        }
        ops.write(d, lane, accumulate ? static_cast<Word>(sum) : result);
        ops.write_pred(pu, lane, diff ? (sum >> 32) != 0 : selected_a);
        ops.write_pred(pv, lane, va != vb);
    }
    return Status::success();
}

}  // namespace semu
