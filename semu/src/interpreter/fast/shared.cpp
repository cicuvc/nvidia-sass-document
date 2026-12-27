#include "shared.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cstring>
#include <limits>

#include <semu/decoder/decoded_access.hpp>
#include <semu/interpreter/interpreter.hpp>

#include "internal.hpp"

namespace semu::fast {

std::optional<SharedOp> SharedOp::lower(const DecodedInstruction& inst) {
    using V = isa::VariantClass;
    const auto v = inst.variant_class;
    const bool uniform = v == V::klds_uniform_ || v == V::ksts_uniform_;
    if (!uniform && v != V::klds__sImmOffset && v != V::klds__uImmOffset &&
        v != V::ksts__sImmOffset && v != V::ksts__uImmOffset) return {};
    if (std::endian::native != std::endian::little || inst.guard_uniform ||
        inst.guard_pred < 0 || inst.guard_pred > kTrue || !interpreter_handles(inst))
        return {};
    const bool write = inst.mnemonic == isa::Mnemonic::kSTS;
    const auto op = [&](const char* name) { return shape::op_value(inst, name).value_or(-1); };
    const auto data = op(write ? "Rb" : "Rd");
    const auto base = op("Ra");
    const auto ur = uniform ? op(write ? "Ra_URc" : "Ra_URb") : kZero;
    const auto disp = op("Ra_offset");
    const auto info = mem_width_info(shape::slot_value(inst, "sz").value_or(255));
    const auto stride = shape::slot_value(inst, "stride").value_or(0);
    const bool zero_store = write && data == kZero;
    if (!info.valid || info.bytes == 0 || info.bytes > 16 ||
        data < 0 || (!zero_store && data + std::int64_t((info.bytes + 3) / 4) > kZero) ||
        base < 0 || base > kZero || ur < 0 || (ur != kZero && ur >= kNumUrs) ||
        disp < std::numeric_limits<std::int32_t>::min() ||
        disp > std::numeric_limits<std::int32_t>::max() || stride > 3)
        return {};
    return SharedOp{static_cast<std::int32_t>(disp), static_cast<std::uint8_t>(base),
                    static_cast<std::uint8_t>(ur), static_cast<std::uint8_t>(data),
                    static_cast<std::uint8_t>(info.bytes),
                    static_cast<std::uint8_t>(stride ? 2u << stride : 1u),
                    static_cast<std::uint8_t>(inst.guard_pred | (inst.guard_not ? kInvert : 0)),
                    write, info.sign_extend};
}

bool SharedOp::execute(WarpState& warp, std::uint32_t active, std::span<std::uint8_t> shared) const {
    const auto bound = std::min<std::size_t>(warp.shared_limit(shared.size()), 1u << 24);
    if (bound < width) return false;
    const unsigned p = guard & 7;
    if (p != kTrue) {
        const bool negate = guard & kInvert;
        for (auto bits = active; bits; bits &= bits - 1) {
            const unsigned lane = std::countr_zero(bits);
            if (warp.threads[lane].pred[p] == negate) active &= ~(1u << lane);
        }
    } else if (guard & kInvert) {
        return false;
    }
    if (!active) return false;

    // Only the lane register is scaled. The scalar address calculation
    // multiplies in 32 bits before adding the uniform base and signed
    // displacement. A negative result fails the unsigned bound check.
    const auto last = bound - width;
    const auto common = std::int64_t{displacement} + (uniform == kZero ? 0 : warp.ur[uniform]);
    std::array<std::uint32_t, kLanesPerWarp> offsets;
    auto invalid = [&](unsigned lane) {
        const std::uint32_t base = address == kZero ? 0 : warp.threads[lane].gpr[address];
        const auto offset = static_cast<std::uint64_t>(common + base * scale);
        offsets[lane] = static_cast<std::uint32_t>(offset);
        return offset > last || (offset & (width - 1)) != 0;
    };
    if (active == ~0u) {
        unsigned bad = 0;
        for (unsigned i = 0; i < kLanesPerWarp; ++i) bad |= invalid(i);
        if (bad) return false;
    } else {
        for (auto bits = active; bits; bits &= bits - 1)
            if (invalid(std::countr_zero(bits))) return false;
    }

    // LDS may overwrite its address. Same-address STS must keep scalar
    // lane order, including repeated stores through one uniform base.
    auto transfer = [&]<unsigned N>() {
        for (auto bits = active; bits; bits &= bits - 1) {
            const auto lane = std::countr_zero(bits);
            auto* bytes = shared.data() + offsets[lane];
            auto* r = warp.threads[lane].gpr.data() + data;
            if (write) {
                if (data == kZero) std::memset(bytes, 0, N);
                else std::memcpy(bytes, r, N);
            } else if constexpr (N < 4) {
                std::uint32_t value = 0;
                std::memcpy(&value, bytes, N);
                const auto sign = sign_extend ? 1u << (N * 8 - 1) : 0;
                *r = (value ^ sign) - sign;
            } else {
                std::memcpy(r, bytes, N);
            }
        }
    };
    switch (width) {
        case 1: transfer.operator()<1>(); break;
        case 2: transfer.operator()<2>(); break;
        case 4: transfer.operator()<4>(); break;
        case 8: transfer.operator()<8>(); break;
        case 16: transfer.operator()<16>(); break;
        default: return false;
    }
    return true;
}

}  // namespace semu::fast
