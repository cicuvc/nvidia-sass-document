#include "shared.hpp"
#include "operands.hpp"

#include <bit>

namespace semu {
Status Interpreter::do_p2r(WarpState& w, std::uint32_t mask,
                            const DecodedInstruction& inst) {
    // P2R[.B0/.B1/.B2/.B3] Rd, PR, Ra, Sb — pack predicates into Rd.
    // Roles: [Rd, Pr, Ra, 2nd].
    const auto& d = *static_cast<const shape::DecodedP2R4*>(&inst);
    const std::uint64_t insert = static_cast<std::uint64_t>(d.insert);
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (!(mask & (1u << lane))) continue;
        ThreadState& t = w.threads[lane];
        if (!t.active || t.exited) continue;
        std::uint32_t base = read_reg_ov(t, d.Ra);
        std::uint32_t sel = src_value(w, t, d.b);
        std::uint32_t out = base;
        const unsigned shift = static_cast<unsigned>(8 * (insert & 3));
        for (int i = 0; i < 8; ++i) {
            if (!(sel & (1u << i))) continue;
            const bool pv = (i == 7) ? true : t.pred[i];  // P7 = PT
            const std::uint32_t bit = 1u << (i + shift);
            if (pv) out |= bit;
            else out &= ~bit;
        }
        write_rd_ov(w, t, d.Rd, out, 0);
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
