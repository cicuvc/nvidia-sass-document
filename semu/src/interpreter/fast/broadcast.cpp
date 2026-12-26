#include "broadcast.hpp"

#include <algorithm>
#include <bit>

#include <semu/decoder/decoded_access.hpp>
#include <semu/interpreter/interpreter.hpp>

#include "../common/special_registers.hpp"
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
    // Choose the copy size once per warp. A variable copy_n in the lane
    // loop otherwise emits a libc call even for a single register.
    auto scatter = [&]<unsigned N>() {
        for (auto bits = mask; bits; bits &= bits - 1) {
            auto& gpr = w.threads[std::countr_zero(bits)].gpr;
            std::copy_n(value.begin(), N, gpr.begin() + destination);
        }
    };
    if (uniform) {
        std::copy_n(value.begin(), count, w.ur.begin() + destination);
    } else {
        switch (count) {
            case 1: scatter.operator()<1>(); break;
            case 2: scatter.operator()<2>(); break;
            case 4: scatter.operator()<4>(); break;
            default: return false;
        }
    }
    return true;
}

std::optional<IndexOp> IndexOp::lower(const DecodedInstruction& inst) {
    const bool uniform = inst.variant_class == isa::VariantClass::ks2ur_;
    if ((!uniform && inst.variant_class != isa::VariantClass::ks2r_) || inst.guard_pred != kTrue ||
        inst.guard_not || !interpreter_handles(inst)) return {};
    const auto rd = shape::op_value(inst, uniform ? "URd" : "Rd").value_or(-1);
    const auto sr = shape::slot_value(inst, "SRa").value_or(255);
    const bool cta = (37 <= sr && sr <= 39) || (uniform && sr == 136);
    const bool lane = sr == 0 || (33 <= sr && sr <= 35);
    if (rd < 0 || rd >= (uniform ? kNumUrs : kZero) || (!cta && (uniform || !lane))) return {};
    return IndexOp{static_cast<std::uint8_t>(sr), static_cast<std::uint8_t>(rd), uniform};
}

bool IndexOp::execute(WarpState& w, std::uint32_t mask, const LaunchEnv& env,
                      const CtaState& cta) const {
    auto write = [&](unsigned i, unsigned x) { w.threads[i].gpr[destination] = x; };
    if (sr == 136) {
        // S2UR SR_CgaCtaId supplies the high byte of a DSMEM address.
        // With a real cluster only the common path knows its topology.
        if (env.cluster[0] > 1 || env.cluster[1] > 1 || env.cluster[2] > 1) return false;
        w.ur[destination] = 0;
    } else if (sr >= 37) {
        constexpr SpecialReg ids[]{SpecialReg::kCtaidX, SpecialReg::kCtaidY, SpecialReg::kCtaidZ};
        const auto dim = sr - 37;
        const auto x = cta.coordinate_override[dim].value_or(
            resolve_sr(ids[dim], 0, w.warp_id, w.cta_id, env));
        if (uniform) {
            w.ur[destination] = x;
        } else {
            for (auto bits = mask; bits; bits &= bits - 1) write(std::countr_zero(bits), x);
        }
    } else if (sr == 33 && std::has_single_bit(env.block[0])) {
        // In a power-of-two row, even warps spanning rows need no divide.
        const auto first = resolve_sr(SpecialReg::kTidX, 0, w.warp_id, w.cta_id, env);
        for (auto bits = mask; bits; bits &= bits - 1) {
            const auto lane = std::countr_zero(bits);
            write(lane, (first + lane) & (env.block[0] - 1));
        }
    } else {
        constexpr SpecialReg ids[]{SpecialReg::kTidX, SpecialReg::kTidY, SpecialReg::kTidZ};
        const auto reg = sr ? ids[sr - 33] : SpecialReg::kLaneid;
        for (auto bits = mask; bits; bits &= bits - 1) {
            const auto lane = std::countr_zero(bits);
            write(lane, resolve_sr(reg, lane, w.warp_id, w.cta_id, env));
        }
    }
    return true;
}

}  // namespace semu::fast
