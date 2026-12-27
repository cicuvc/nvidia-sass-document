#include "operands.hpp"
#include "checked.hpp"

#include <bit>

namespace semu {

// LDC, ULDC (Hopper) and LDCU (Blackwell) share byte addressing, including
// when the index comes from a register. The latter two issue once per warp.
// See notes/sm90/instr/{ldc,uldc}.md and tests/asm_construct/probe_ldcu_variants.py.
Status Interpreter::do_ldc(WarpState& w, std::uint32_t mask,
                           const DecodedInstruction& inst, std::uint64_t pc,
                           std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    auto dest = ops.find({"Rd", "URd"});
    auto dest2 = ops.find({"URd2"});
    const bool uniform = Operands::uniform(dest);
    auto bank = ops.find({"Sa_bank"});
    const bool cx = !bank && ops.find({"Sa"});
    const bool va = !cx && !bank;
    auto displacement = Operands::literal(ops.find({"Ra_offset", "Sa_offset", "Sa_addr"}));
    // cuobjdump prints a signed 16-bit displacement even for direct bank
    // addresses. ptxas reaches the top of a large parameter block that way,
    // e.g. c[0][-0x7c88] at byte 0x8378. Keep indexed displacements signed.
    if (inst.variant_class == isa::VariantClass::kldc__RaRZ ||
        inst.variant_class == isa::VariantClass::kuldc_const__RCR)
        displacement = static_cast<std::uint16_t>(displacement);
    auto index = cx ? ops.find({"Rb", "URb"}) : ops.find({"Ra", "URa"});
    auto descriptor = ops.find({"URa"});
    auto zero = ops.find({"UPp", "UPx"});
    const auto width = dest2 ? MemWidthInfo{16} : mem_width_info(ops.value("sz", 4));
    const auto bytes = dest2 ? 32u : static_cast<unsigned>(width.bytes);
    const unsigned selected = static_cast<unsigned>(ops.value("word_mask", 0xff));
    const auto space = bank ? AddressSpace::kConstant : AddressSpace::kGlobal;
    std::vector<LaneByteRange> ranges;
    if (options_.model.l1tex != L1TexMode::kOff) ranges.resize(kLanesPerWarp);

    auto fail = [&](const Error& e, std::uint32_t affected) {
        if (fault)
            *fault = memory_error_to_fault(e, pc, w.warp_id).set_active_mask(affected);
        return Status::failure(e);
    };
    if (!width.valid || !dest)
        return fail(Error::invalid_argument("invalid constant load width or destination"), mask);

    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        const auto affected = uniform ? mask : (1u << lane);
        // In the VA form UPp=true suppresses the read and writes zeros.
        const bool skip = va && ops.pred(zero, lane, false);
        const auto handle = cx ? ops.u64(descriptor, lane) : 0;
        std::uint64_t offset = 0;
        if (!skip) {
            if (va) {
                if (!checked_add(ops.u64(index, lane), displacement, &offset) ||
                    offset > UINT64_MAX - (bytes - 1))
                    return fail(Error(ErrorCode::kBadAddress, "constant address overflow"), affected);
            } else {
                // Register indexing in a constant bank uses 32-bit offsets.
                // Negative indices can cancel a positive displacement.
                offset = ops.u32(index, lane) + static_cast<std::uint32_t>(displacement);
            }
        }
        std::array<MemValue, 2> block{};
        for (unsigned part = 0; !skip && part < (dest2 ? 2u : 1u); ++part) {
            const auto off = offset + part * 16;
            auto& data = block[part];
            const auto st = bank ? memory_->ldc(Operands::literal(bank), off, width, data)
                          : cx ? memory_->ldcx(handle, off, width, data)
                               : memory_->ldg(DevicePtr{0}, off, 0, width, data);
            if (!st.ok()) return fail(st.error(), affected);
        }
        // Both sets of source words must be read before modifying any
        // register. URd can overlap either input register pair.
        if (dest2) {
            for (unsigned part = 0; part < 2; ++part) {
                unsigned target = 0;
                for (unsigned i = 0; i < 4; ++i)
                    if (selected & (1u << (part * 4 + i)))
                        ops.write(part ? dest2 : dest, lane, block[part][i], target++);
            }
        } else {
            for (unsigned i = 0; i * 4 < bytes; ++i)
                ops.write(dest, lane, block[0][i], i);
        }
        if (!skip) {
            const auto address = offset + ((handle & ((std::uint64_t{1} << 51) - 1)) << 6);
            record_debug_access(w, lane, space, address, bytes, false, false);
            if (space == AddressSpace::kGlobal) {
                record_race_access(w, inst, pc, lane, space, address, bytes, false, false, "", "");
                record_l2_access(w, inst, pc, mask, "load", space, address, bytes, lane);
            }
            if (!ranges.empty()) {
                for (auto lanes = affected; lanes; lanes &= lanes - 1)
                    ranges[std::countr_zero(lanes)] = {address, bytes, true};
            }
        }
        if (uniform) break;
    }
    if (!ranges.empty() && (bank || cx || !ops.pred(zero, 0, false)))
        record_memory_event(w, inst, pc, mask, "load", bytes, space, false, ranges, mask);
    return Status::success();
}

}  // namespace semu
