#include "fp_minmax.hpp"
#include "operands.hpp"

#include <array>
#include <bit>

namespace semu {
Status Interpreter::do_shfl(WarpState& w, std::uint32_t mask,
                            const DecodedInstruction& inst) {
    Operands ops(inst, w, *memory_);
    const auto rd = ops.find({"Rd"}), pu = ops.find({"Pu"});
    const auto ra = ops.find({"Ra"}), b = ops.find({"Rb", "Sb"}), c = ops.find({"Rc", "Sc"});
    const auto mode = ops.value("shflmd");
    // Read every source before writing any destination. A butterfly often
    // shuffles a register in place.
    std::array<std::uint32_t, kLanesPerWarp> values{};
    for (auto bits = mask; bits; bits &= bits - 1) {
        const int lane = std::countr_zero(bits);
        values[lane] = ops.u32(ra, lane);
    }
    for (auto bits = mask; bits; bits &= bits - 1) {
        const int lane = std::countr_zero(bits);
        const int index = ops.u32(b, lane) & 31;
        const unsigned control = ops.u32(c, lane);
        const int segment = (control >> 8) & 31;
        const int base = lane & segment;
        const int clamp = base | (static_cast<int>(control & 31) & ~segment);
        int source = base | (index & ~segment);
        if (mode == 1) source = lane - index;
        if (mode == 2) source = lane + index;
        if (mode == 3) source = lane ^ index;
        const bool valid = mode == 1 ? source >= clamp : source <= clamp;
        // Pu describes the clamp. For undefined inactive sources choose self.
        const bool available = valid && (mask & (1u << source));
        ops.write(rd, lane, values[available ? source : lane]);
        ops.write_pred(pu, lane, valid);
    }
    return Status::success();
}

Status Interpreter::do_vote(WarpState& w, std::uint32_t mask,
                             const DecodedInstruction& inst) {
    Operands ops(inst, w, *memory_);
    auto rd = ops.find({"Rd", "URd"});
    auto pu = ops.find({"Pu", "UPu"});
    auto pp = ops.find({"Pp"});
    const auto mode = ops.value("voteop");
    std::uint32_t ballot = 0;
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        if (ops.pred(pp, lane)) ballot |= 1u << lane;
    }
    const bool result = mode == 0 ? ballot == mask :
                        mode == 1 ? ballot != 0 : ballot == mask || !ballot;
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        ops.write(rd, lane, ballot);
        ops.write_pred(pu, lane, result);
        if (Operands::uniform(rd)) break;
    }
    return Status::success();
}

Status Interpreter::do_elect(WarpState& w, std::uint32_t mask,
                              const DecodedInstruction& inst) {
    Operands ops(inst, w, *memory_);
    auto candidates = mask;
    if (const auto ur = ops.find({"URa"})) {
        const auto members = ops.u32(ur, 0);
        candidates &= Operands::invert(ur) ? ~members : members;
    } else {
        const auto pp = ops.find({"Pp"});
        for (auto bits = mask; bits; bits &= bits - 1) {
            const int lane = std::countr_zero(bits);
            if (!ops.pred(pp, lane)) candidates &= ~(1u << lane);
        }
    }
    // The device picks the lowest participating candidate. Keep the legacy
    // sentinel for the unspecified case where the candidate set is empty.
    const int leader = candidates ? std::countr_zero(candidates) : -1;
    ops.write(ops.find({"URd"}), 0, static_cast<std::uint32_t>(leader));
    const auto pu = ops.find({"Pu"});
    for (auto bits = mask; bits; bits &= bits - 1) {
        const int lane = std::countr_zero(bits);
        ops.write_pred(pu, lane, lane == leader);
    }
    return Status::success();
}

Status Interpreter::do_match(WarpState& w, std::uint32_t mask,
                              const DecodedInstruction& inst) {
    Operands ops(inst, w, *memory_);
    const auto rd = ops.find({"Rd"}), ra = ops.find({"Ra"}), pu = ops.find({"Pu"});
    const bool wide = ops.value("sz") == 1;
    const auto key = [&](unsigned lane) {
        return wide ? ops.u64(ra, lane) : ops.u32(ra, lane);
    };
    // Remove a whole equivalence class before updating it. No remaining
    // comparisons use a lane whose value may already have been overwritten.
    for (auto remaining = mask; remaining;) {
        const auto first = key(std::countr_zero(remaining));
        std::uint32_t matches = 0;
        for (auto bits = remaining; bits; bits &= bits - 1) {
            const int lane = std::countr_zero(bits);
            if (key(lane) == first) matches |= 1u << lane;
        }
        const bool unanimous = matches == mask;
        // The .ALL shape always includes Pu, even when the destination is PT.
        auto group = pu ? mask : matches;
        remaining &= ~group;
        for (; group; group &= group - 1) {
            const int lane = std::countr_zero(group);
            ops.write(rd, lane, pu && !unanimous ? 0 : matches);
            ops.write_pred(pu, lane, unanimous);
        }
    }
    return Status::success();
}

Status Interpreter::do_redux(WarpState& w, std::uint32_t mask,
                              const DecodedInstruction& inst) {
    Operands ops(inst, w, *memory_);
    const auto ra = ops.find({"Ra"});
    const auto op = ops.value("op");
    const auto size = ops.value("sz");
    const bool coupled = inst.mnemonic == isa::Mnemonic::kCREDUX;
    const bool minimum = coupled ? op >= 2 : op == 4;
    const bool absolute = coupled && (op & 1);
    const bool propagate = ops.value("NaN") != 0;
    const bool floating = coupled && size == 2;
    if (!coupled && op > 5)
        return Status::failure(Error::invalid_argument("invalid REDUX operation"));
    std::uint32_t acc = 0;
    for (auto bits = mask; bits; bits &= bits - 1) {
        auto value = ops.u32(ra, std::countr_zero(bits));
        if (floating) {
            if (absolute) value &= 0x7fffffffu;
            if ((value & 0x7fffffffu) > 0x7f800000u) value = fp::kCanonicalNan32;
        } else if (absolute && size == 1 && (value >> 31)) {
            value = 0u - value;
        }
        if (bits == mask) acc = value;
        else if (floating) acc = fp::select32(acc, value, minimum, propagate).bits;
        else if (coupled || op >= 4) {
            const auto sign = size == 1 && !absolute ? 0x80000000u : 0u;
            if (((value ^ sign) < (acc ^ sign)) == minimum) acc = value;
        } else if (op == 0) acc &= value;
        else if (op == 1) acc |= value;
        else if (op == 2) acc ^= value;
        else acc += value;
    }
    if (mask) ops.write(ops.find({"URd"}), 0, acc);
    return Status::success();
}

}  // namespace semu
