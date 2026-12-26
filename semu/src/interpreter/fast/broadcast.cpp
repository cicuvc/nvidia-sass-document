#include "broadcast.hpp"

#include <algorithm>
#include <bit>

#include <semu/decoder/decoded_access.hpp>
#include <semu/interpreter/interpreter.hpp>

#include "internal.hpp"

namespace semu::fast {

std::optional<Broadcast> Broadcast::lower(const DecodedInstruction& inst) {
    using V = isa::VariantClass;
    const auto v = inst.variant_class;
    if (v != V::kldc__RaRZ && v != V::kldcu_const_RCR_ && v != V::kuldc_const__RCR)
        return {};
    // Predicated constants and dynamic indexing go to the ordinary path.
    if (inst.guard_pred != kTrue || inst.guard_not || !interpreter_handles(inst)) return {};
    const bool uniform = v != V::kldc__RaRZ;
    auto op = [&](const char* name) { return shape::op_value(inst, name).value_or(-1); };
    if (v != V::kuldc_const__RCR && op(uniform ? "URa" : "Ra") != kZero) return {};
    const auto bank = op("Sa_bank");
    const auto displacement = op(v == V::kuldc_const__RCR ? "Sa_addr" :
                                 uniform ? "Sa_offset" : "Ra_offset");
    const auto dst = op(uniform ? "URd" : "Rd");
    const auto size = shape::slot_value(inst, "sz").value_or(255);
    const auto width = mem_width_info(size);
    const auto words = static_cast<int>((width.bytes + 3) / 4);
    if (!width.valid || !words || words > 4 || bank < 0 || bank > 31 ||
        displacement < 0 || displacement > UINT32_MAX ||
        dst < 0 || dst + words > (uniform ? kNumUrs : kZero))
        return {};
    return Broadcast{static_cast<std::uint32_t>(displacement), static_cast<std::uint8_t>(bank),
                     static_cast<std::uint8_t>(dst), static_cast<std::uint8_t>(size), uniform};
}

bool Broadcast::execute(WarpState& w, std::uint32_t mask, MemoryService& memory) const {
    const auto width = mem_width_info(size);
    MemValue value;
    if (!memory.ldc(bank, displacement, width, value).ok()) return false;
    const unsigned count = (width.bytes + 3) / 4;
    if (uniform) {
        std::copy_n(value.begin(), count, w.ur.begin() + destination);
    } else {
        for (auto bits = mask; bits; bits &= bits - 1) {
            auto& gpr = w.threads[std::countr_zero(bits)].gpr;
            std::copy_n(value.begin(), count, gpr.begin() + destination);
        }
    }
    return true;
}

}  // namespace semu::fast
