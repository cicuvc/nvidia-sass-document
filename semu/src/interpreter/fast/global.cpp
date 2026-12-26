#include "global.hpp"

#include <array>
#include <bit>
#include <cstring>
#include <limits>

#include <semu/decoder/decoded_access.hpp>
#include <semu/interpreter/interpreter.hpp>

#include "internal.hpp"

namespace semu::fast {

std::optional<GlobalOp> GlobalOp::lower(const DecodedInstruction& inst) {
    using V = isa::VariantClass;
    const auto v = inst.variant_class;
    const bool desc = v == V::kldg_memdesc__Ra64 || v == V::kstg_memdesc__Ra64;
    if (!desc && v != V::kldg__sImmOffset && v != V::kstg__sImmOffset) return {};
    if (std::endian::native != std::endian::little || inst.guard_uniform ||
        inst.guard_pred < 0 || inst.guard_pred > kTrue)
        return {};

    const auto slot = [&](const char* name) { return shape::slot_value(inst, name).value_or(0); };
    // Keep ordering, special cache modes and predicate side effects in the
    // ordinary handler. These variants all use a GPR address pair.
    if (!slot("e") || slot("sem") != 1 || slot("cop") != 1 || slot("sco") ||
        slot("private") || slot("sp2") || slot("order"))
        return {};

    const bool write = inst.mnemonic == isa::Mnemonic::kSTG;
    const auto op = [&](const char* name) { return shape::op_value(inst, name).value_or(-1); };
    if (!write && (op("Pu") != kTrue || op("Pnz") != kTrue || shape::op_flag(inst, "Pnz", 2)))
        return {};
    const auto address = op("Ra"), data = op(write ? "Rb" : "Rd");
    const auto descriptor = desc ? op(write ? "Ra_URc" : "Ra_URb") : kZero;
    const auto disp = op("Ra_offset");
    const auto info = mem_width_info(slot("sz"));
    if (!info.valid || info.bytes == 0 || info.bytes > 16 ||
        address < 0 || address >= kZero - 1 || data < 0 ||
        data + std::int64_t((info.bytes + 3) / 4) > kZero ||
        (desc && (descriptor < 0 || descriptor >= kNumUrs - 1)) ||
        disp < std::numeric_limits<std::int32_t>::min() ||
        disp > std::numeric_limits<std::int32_t>::max())
        return {};
    return GlobalOp{static_cast<std::int32_t>(disp),
                    static_cast<std::uint8_t>(address), static_cast<std::uint8_t>(data),
                    static_cast<std::uint8_t>(descriptor), static_cast<std::uint8_t>(info.bytes),
                    static_cast<std::uint8_t>(inst.guard_pred | (inst.guard_not ? kInvert : 0)),
                    write, info.sign_extend};
}

bool GlobalOp::execute(WarpState& warp, std::uint32_t active, MemoryService& memory) const {
    // The default descriptor is zero in all three launch ABIs. Leave
    // non-default handles to the memory backend's descriptor-aware path.
    if (descriptor != kZero && (warp.ur[descriptor] || warp.ur[descriptor + 1])) return false;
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
    const unsigned first = std::countr_zero(active);
    auto base = [&](unsigned lane) {
        const auto& r = warp.threads[lane].gpr;
        return (std::uint64_t{r[address + 1]} << 32) | r[address];
    };

    // No register writes until all lane addresses have been read. LDG's
    // destination commonly aliases the address itself in compiled kernels.
    const auto start = base(first);
    if (start > std::numeric_limits<std::int64_t>::max()) return false;
    const auto offset = start + static_cast<std::uint64_t>(displacement);
    if ((displacement < 0 && offset > start) || offset % width != 0) return false;
    // A scalar tensor load can broadcast the same bytes to all active
    // lanes, even with sparse predicates. Never fold colliding stores.
    const auto rest = active & (active - 1);
    if (!write && rest && base(std::countr_zero(rest)) == start) {
        for (auto mask = rest & (rest - 1); mask; mask &= mask - 1)
            if (base(std::countr_zero(mask)) != start) return false;
        MemValue value{};
        std::span payload(reinterpret_cast<std::uint8_t*>(value.data()), width);
        if (!memory.global_transfer(offset, payload, false).ok()) return false;
        if (sign_extend && width < 4) {
            const auto sign = 1u << (8 * width - 1);
            value[0] = (value[0] ^ sign) - sign;
        }
        for (auto mask = active; mask; mask &= mask - 1) {
            auto* dest = warp.threads[std::countr_zero(mask)].gpr.data() + data;
            dest[0] = value[0];
            if (width >= 8) dest[1] = value[1];
            if (width == 16) {
                dest[2] = value[2];
                dest[3] = value[3];
            }
        }
        return true;
    }
    const auto bits = active >> first;
    if ((bits & (bits + 1)) != 0) return false;
    const unsigned lanes = std::popcount(bits);
    // Triton often assigns two or four adjacent values to each lane, then
    // loads one component at a time. Keep each scalar issue independent.
    const auto stride = lanes == 1 ? width : base(first + 1) - start;
    if (stride < width || stride > 4u * width || stride % width) return false;
    for (unsigned i = 2; i < lanes; ++i)
        if (base(first + i) != start + i * stride) return false;

    alignas(64) std::array<std::uint8_t, 32 * 16> bytes;
    // MemoryService owns range checks, host synchronization and routing.
    // An invalid range is retried in lane order, preserving partial stores.
    auto transfer = [&] {
        std::span<std::uint8_t> payload(bytes.data(), lanes * width);
        return stride == width
            ? memory.global_transfer(offset, payload, write)
            : memory.global_strided_transfer(offset, payload, width,
                                             static_cast<std::uint32_t>(stride), write);
    };
    // Specialize for one warp-wide element size to inline the unaligned
    // register copies. Narrow stores take the low bytes of a register.
    auto copy = [&]<unsigned N>() {
        for (unsigned i = 0; i < lanes; ++i) {
            auto* reg = warp.threads[first + i].gpr.data() + data;
            auto* element = bytes.data() + i * N;
            if (write) {
                std::memcpy(element, reg, N);
            } else if constexpr (N < 4) {
                std::uint32_t v = 0;
                std::memcpy(&v, element, N);
                const auto sign = sign_extend ? 1u << (N * 8 - 1) : 0;
                *reg = (v ^ sign) - sign;
            } else {
                std::memcpy(reg, element, N);
            }
        }
    };
    if (!write && !transfer().ok()) return false;
    switch (width) {
        case 1: copy.operator()<1>(); break;
        case 2: copy.operator()<2>(); break;
        case 4: copy.operator()<4>(); break;
        case 8: copy.operator()<8>(); break;
        case 16: copy.operator()<16>(); break;
        default: return false;
    }
    return !write || transfer().ok();
}

}  // namespace semu::fast
