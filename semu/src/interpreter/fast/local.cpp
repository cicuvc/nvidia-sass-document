#include "local.hpp"

#include <array>
#include <bit>
#include <limits>

#include <semu/decoder/decoded_access.hpp>

#include "lane_transfer.hpp"

namespace semu::fast {

std::optional<LocalOp> LocalOp::lower(const DecodedInstruction& inst) {
    using V = isa::VariantClass;
    const auto v = inst.variant_class;
    const bool ur = v == V::kldl_uniform_ || v == V::kstl_uniform_;
    if (!ur && v != V::kldl__sImmOffset && v != V::kldl__uImmOffset &&
        v != V::kstl__sImmOffset && v != V::kstl__uImmOffset) return {};
    if (std::endian::native != std::endian::little || inst.guard_uniform ||
        inst.guard_pred < 0 || inst.guard_pred > kTrue || !interpreter_handles(inst))
        return {};

    // The default cache policy and LDL.LU have identical effects on
    // private bytes when the cache and tracing models are disabled.
    const bool write = inst.mnemonic == isa::Mnemonic::kSTL;
    const auto cop = shape::slot_value(inst, "cop");
    if (cop != 1 && (write || cop != 3)) return {};
    const auto operand = [&](const char* name) { return shape::op_value(inst, name).value_or(-1); };
    const auto base = operand("Ra");
    const auto uniform = ur ? operand(write ? "Ra_URc" : "Ra_URb") : kZero;
    const auto disp = shape::op_value(inst, "Ra_offset");
    const auto data = operand(write ? "Rb" : "Rd");
    const auto info = mem_width_info(shape::slot_value(inst, "sz").value_or(255));
    if (!disp || *disp < std::numeric_limits<std::int32_t>::min() ||
        *disp > std::numeric_limits<std::int32_t>::max() || base < 0 || base > kZero ||
        uniform < 0 || (uniform != kZero && uniform >= kNumUrs) ||
        !info.valid || !info.bytes || info.bytes > 16 || data < 0 ||
        (!(write && data == kZero) && data + std::int64_t((info.bytes + 3) / 4) > kZero))
        return {};
    return LocalOp{static_cast<std::int32_t>(*disp),
                   static_cast<std::uint8_t>(base), static_cast<std::uint8_t>(uniform),
                   static_cast<std::uint8_t>(data), static_cast<std::uint8_t>(info.bytes),
                   static_cast<std::uint8_t>(inst.guard_pred | (inst.guard_not ? kInvert : 0)),
                   write, info.sign_extend};
}

bool LocalOp::execute(WarpState& warp, std::uint32_t active) const {
    const auto size = warp.local.size();
    if (warp.local_backing || size > kWindowBytes || size < width) return false;
    active = guarded_lanes(warp, active, guard);
    if (!active) return false;

    // R1 normally points near the top of the 24-bit window. The scalar
    // path also accepts raw offsets. Normalize before checking alignment,
    // and never wrap an underflow or a carry into another window.
    const auto begin = kWindowBytes - size;
    const auto common = std::int64_t{displacement} + (uniform == kZero ? 0 : warp.ur[uniform]);
    auto offset_of = [&](std::uint32_t base) {
        auto offset = static_cast<std::uint64_t>(common + base);
        if (offset >= begin && offset < kWindowBytes) offset -= begin;
        return offset;
    };
    auto valid = [&](std::uint64_t offset) {
        return offset <= size - width && (offset & (width - 1)) == 0;
    };

    // Spills normally use the same stack pointer in every lane. Validate
    // the offset once if the whole warp already owns equal-sized buffers.
    // A different base or a lazy allocation takes the general path below.
    if (active == ~0u && address != kZero &&
        warp.threads[0].gpr[address] == warp.threads[1].gpr[address]) {
        const auto base = warp.threads[0].gpr[address];
        unsigned mismatch = 0;
        for (unsigned lane = 1; lane < kLanesPerWarp; ++lane) {
            mismatch |= warp.threads[lane].gpr[address] ^ base;
            mismatch |= warp.lane_local[lane - 1].size() != size;
        }
        if (!mismatch) {
            const auto offset = offset_of(base);
            if (!valid(offset)) return false;
            return transfer_lanes(*this, warp, active, [&](unsigned lane) {
                return (lane ? warp.lane_local[lane - 1] : warp.local).data() + offset;
            });
        }
    }
    std::array<std::uint32_t, kLanesPerWarp> offsets;
    for (auto bits = active; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        if (lane) {
            const auto& bytes = warp.lane_local[lane - 1];
            if (!bytes.empty() && bytes.size() != size) return false;
        }
        const auto base = address == kZero ? 0 : warp.threads[lane].gpr[address];
        const auto offset = offset_of(base);
        if (!valid(offset)) return false;
        offsets[lane] = static_cast<std::uint32_t>(offset);
    }
    // local_for() may allocate a lane's backing on its first touch.
    // Defer even that mutation until every lane passed validation.
    return transfer_lanes(*this, warp, active, [&](unsigned lane) {
        return warp.local_for(lane).data() + offsets[lane];
    });
}

}  // namespace semu::fast
