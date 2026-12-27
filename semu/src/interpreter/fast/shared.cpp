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
    const bool matrix = v == V::kldsm__sImmOffset || v == V::kldsm__UR_sI_R ||
                        v == V::kstsm__sImmOffset || v == V::kstsm__UR_sI_R;
    const bool uniform = v == V::klds_uniform_ || v == V::ksts_uniform_ ||
                         v == V::kldsm__UR_sI_R || v == V::kstsm__UR_sI_R;
    if (!matrix && !uniform && v != V::klds__sImmOffset && v != V::klds__uImmOffset &&
        v != V::ksts__sImmOffset && v != V::ksts__uImmOffset) return {};
    if (std::endian::native != std::endian::little || inst.guard_uniform ||
        inst.guard_pred < 0 || inst.guard_pred > kTrue || !interpreter_handles(inst))
        return {};
    const bool write = inst.mnemonic == isa::Mnemonic::kSTS || inst.mnemonic == isa::Mnemonic::kSTSM;
    const auto op = [&](const char* name) { return shape::op_value(inst, name).value_or(-1); };
    const auto data = op(write ? "Rb" : "Rd");
    const auto base = op("Ra");
    const auto ur = uniform ? op(write ? "Ra_URc" : "Ra_URb") : kZero;
    const auto disp = op("Ra_offset");
    const auto sz = shape::slot_value(inst, "sz").value_or(255);
    if (base < 0 || base > kZero || ur < 0 || (ur != kZero && ur >= kNumUrs) ||
        disp < std::numeric_limits<std::int32_t>::min() ||
        disp > std::numeric_limits<std::int32_t>::max() || data < 0 || data > kZero)
        return {};
    if (matrix) {
        const auto mode = shape::slot_value(inst, "mode").value_or(255);
        const auto num = shape::slot_value(inst, "num").value_or(255);
        if (sz != 0 || mode > 1 || num > 2 || inst.guard_pred != kTrue || inst.guard_not)
            return {};
        const auto count = 1u << num;
        if (data % count || data + count > kZero) return {};
        return SharedOp{static_cast<std::int32_t>(disp), static_cast<std::uint8_t>(base),
                        static_cast<std::uint8_t>(ur), static_cast<std::uint8_t>(data),
                        16, 1, kTrue, write, false, static_cast<std::uint8_t>(count), mode == 1};
    }
    const auto info = mem_width_info(sz);
    const auto stride = shape::slot_value(inst, "stride").value_or(0);
    const bool zero_store = write && data == kZero;
    if (!info.valid || info.bytes == 0 || info.bytes > 16 || stride > 3 ||
        (!zero_store && data + std::int64_t((info.bytes + 3) / 4) > kZero)) return {};
    return SharedOp{static_cast<std::int32_t>(disp), static_cast<std::uint8_t>(base),
                    static_cast<std::uint8_t>(ur), static_cast<std::uint8_t>(data),
                    static_cast<std::uint8_t>(info.bytes),
                    static_cast<std::uint8_t>(stride ? 2u << stride : 1u),
                    static_cast<std::uint8_t>(inst.guard_pred | (inst.guard_not ? kInvert : 0)),
                    write, info.sign_extend};
}

bool SharedOp::transfer_matrix(WarpState& warp, std::span<std::uint8_t> shared,
                               std::size_t bound) const {
    // Eight lanes supply the row addresses of each matrix. LDSM can
    // overwrite those same registers, even in a different matrix group.
    // The matrix address adder wraps at 32 bits, unlike the LDS path.
    const auto bias = static_cast<std::uint32_t>(displacement) +
                      (uniform == kZero ? 0 : warp.ur[uniform]);
    std::array<std::uint32_t, kLanesPerWarp> rows;
    for (unsigned lane = 0; lane < 8u * matrices; ++lane) {
        const auto offset = bias + (address == kZero ? 0 : warp.threads[lane].gpr[address]);
        if (offset % 16 || offset > bound - 16) return false;
        rows[lane] = offset;
    }

    // In M88 a lane owns two adjacent columns. In MT88 it owns two
    // adjacent rows. Preserve group, lane, halfword order for STSM
    // even when multiple rows map to the same shared address.
    auto transfer = [&]<bool Store, bool Transpose>() {
        for (unsigned g = 0; g < matrices; ++g) {
            const auto* row = rows.data() + 8 * g;
            for (unsigned lane = 0; lane < kLanesPerWarp; ++lane) {
                const unsigned q = lane / 4, p = lane % 4;
                auto& word = warp.threads[lane].gpr[data + g];
                if constexpr (Transpose) {
                    auto* lo = shared.data() + row[2 * p] + 2 * q;
                    auto* hi = shared.data() + row[2 * p + 1] + 2 * q;
                    auto* bytes = reinterpret_cast<std::uint8_t*>(&word);
                    if constexpr (Store) {
                        std::memcpy(lo, bytes, 2);
                        std::memcpy(hi, bytes + 2, 2);
                    } else {
                        std::memcpy(bytes, lo, 2);
                        std::memcpy(bytes + 2, hi, 2);
                    }
                } else {
                    auto* ptr = shared.data() + row[q] + 4 * p;
                    if constexpr (Store) std::memcpy(ptr, &word, 4);
                    else std::memcpy(&word, ptr, 4);
                }
            }
        }
    };
    if (transpose) {
        if (write) transfer.operator()<true, true>();
        else transfer.operator()<false, true>();
    } else {
        if (write) transfer.operator()<true, false>();
        else transfer.operator()<false, false>();
    }
    return true;
}

bool SharedOp::execute(WarpState& warp, std::uint32_t active, std::span<std::uint8_t> shared) const {
    const auto bound = std::min<std::size_t>(warp.shared_limit(shared.size()), 1u << 24);
    if (bound < width) return false;
    if (matrices) return active == ~0u && transfer_matrix(warp, shared, bound);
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
