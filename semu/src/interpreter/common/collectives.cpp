#include "shared.hpp"
#include "operands.hpp"

#include <bit>

namespace semu {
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

Status Interpreter::do_redux(WarpState& w, std::uint32_t mask,
                             const DecodedInstruction& inst) {
    // REDUX.op.sz URd, Ra — reduce active-lane Ra values into URd.
    const auto& d = *static_cast<const shape::DecodedREDUX2*>(&inst);
    const std::uint64_t op = static_cast<std::uint64_t>(d.op);
    bool first = true;
    std::uint32_t acc = 0;
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (!(mask & (1u << lane))) continue;
        const ThreadState& t = w.threads[lane];
        const std::uint32_t v = read_reg_ov(t, d.Ra);
        if (first) { acc = v; first = false; }
        else {
            switch (op) {
                case 0: acc &= v; break;  // AND
                case 1: acc |= v; break;  // OR
                case 2: acc ^= v; break;  // XOR
                case 4: acc = (v < acc) ? v : acc; break;  // MIN
                case 5: acc = (v > acc) ? v : acc; break;  // MAX
                default: acc += v; break;  // SUM
            }
        }
    }
    if (!first) {
        const std::uint64_t r =
            static_cast<std::uint64_t>(shape::operand_value_as_i64(d.URd));
        if (r < kNumUrs) w.ur[r] = acc;
    }
    return Status::success();
}

}  // namespace semu
