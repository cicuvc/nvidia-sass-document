#include "predicate.hpp"

#include <bit>

#include "operands.hpp"

namespace semu {
namespace {

using enum isa::Mnemonic;

bool source_bit(const Operands& ops, Operands::Value value, unsigned lane) {
    const auto kind = Operands::kind(value);
    if (kind == Operands::Kind::kPredicate || kind == Operands::Kind::kUniformPredicate)
        return ops.pred(value, lane);
    // Register, uniform and CBU inputs to PLOP3 are all SIGNONLY.
    return ops.u32(value, lane) >> 31;
}

void lookup(Operands& ops, std::uint32_t mask) {
    const auto pu = ops.find({"Pu", "UPu"}), pv = ops.find({"Pv", "UPv"});
    const auto p = ops.find({"Pp", "UPp", "Ra", "URa"});
    const auto q = ops.find({"Pq", "UPq", "Rb", "URb", "Sb"});
    const auto r = ops.find({"Pr", "UPr", "Rc", "URc"});
    // Named AND/XOR/SEL/OR encodings are the same LUT with vimm8=0.
    const unsigned lut_u = ops.value("uimm8", ops.value("lop") >> 8);
    const unsigned lut_v = ops.value("vimm8");
    for (; mask; mask &= mask - 1) {
        const unsigned lane = std::countr_zero(mask);
        // Read all sources before either output overwrites a predicate.
        const unsigned index = (source_bit(ops, p, lane) << 2) |
                               (source_bit(ops, q, lane) << 1) | source_bit(ops, r, lane);
        ops.write_pred(pu, lane, (lut_u >> index) & 1);
        ops.write_pred(pv, lane, (lut_v >> index) & 1);
    }
}

template<class PredicateFile>
void transfer(PredicateFile& file, Operands& ops, Operands::Value rd,
              unsigned lane, unsigned shift, std::uint32_t base,
              unsigned select, bool uniform) {
    // Only the seven writable predicates participate. PT/UPT is not bit 7.
    if (!rd) {
        for (unsigned i = 0; i < 7; ++i)
            if ((select >> i) & 1) file[i] = (base >> (i + shift)) & 1;
        return;
    }
    std::uint32_t bits = 0;
    for (unsigned i = 0; i < 7; ++i) bits |= unsigned(file[i]) << i;
    const auto selected = (bits & select) << shift;
    // GB202 P2R merges individual bits, including clearing selected bit
    // 7. For UP2UR follow the addend model in test_up2ur.py.
    const auto result = uniform ? base + selected
                                : (base & ~(select << shift)) | selected;
    ops.write(rd, lane, result);
}

}  // namespace

Status execute_predicate(WarpState& warp, std::uint32_t mask,
                         const DecodedInstruction& inst, MemoryService& memory) {
    if (!mask) return Status::success();
    Operands ops(inst, warp, memory);
    const auto status = ops.resolve();
    if (!status.ok()) return status;
    const auto op = inst.mnemonic;
    const bool uniform = op == kUPLOP3 || op == kUP2UR || op == kUR2UP;
    if (uniform) mask = 1;  // One issue even if only an elected lane executes.
    if (op == kPLOP3 || op == kUPLOP3) {
        lookup(ops, mask);
        return Status::success();
    }
    const auto rd = ops.find({"Rd", "URd"});
    const auto a = ops.find({"Ra", "URa"});
    const auto b = ops.find({"Sb", "Rb", "URb"});
    const unsigned byte = ops.value("insert", ops.value("a_bsel", ops.value("ur2up_selA")));
    for (; mask; mask &= mask - 1) {
        const unsigned lane = std::countr_zero(mask);
        const auto base = ops.u32(a, lane);
        const unsigned select = b ? ops.u32(b, lane) & 255 : 255;
        if (uniform)
            transfer(warp.upred, ops, rd, lane, byte * 8, base, select, true);
        else
            transfer(warp.threads[lane].pred, ops, rd, lane, byte * 8, base, select, false);
    }
    return Status::success();
}

}  // namespace semu
