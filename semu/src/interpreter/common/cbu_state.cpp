// BMOV reads and spills convergence masks. See notes/sm90/arch/cbu_state.md,
// test_breg.py, test_cbu_state.py and test_trpc_write.py.
#include "operands.hpp"

#include <algorithm>
#include <bit>

namespace semu {
namespace {

enum Slot : unsigned {
    Threads = 16, TrapLow = 21, TrapHigh, TrapMask, Exited, Kill, Active,
    AtExitMask, OptStack, CallDepth, AtExitLow, AtExitHigh, Collective
};

auto find_barrier(WarpState& w, unsigned b) {
    return std::find_if(w.sync_stack.rbegin(), w.sync_stack.rend(),
                        [b](const auto& e) { return e.barrier_register == b; });
}

std::uint32_t live_mask(const WarpState& w) {
    std::uint32_t live = 0;
    for (unsigned lane = 0; lane < kLanesPerWarp; ++lane)
        if (!w.threads[lane].exited) live |= 1u << lane;
    return live;
}

std::uint32_t read_slot(WarpState& w, unsigned slot, unsigned lane, std::uint64_t pc) {
    if (slot < Threads) {
        const auto it = find_barrier(w, slot);
        return it == w.sync_stack.rend() ? 0 : it->participating_lanes;
    }
    switch (slot) {
        case Threads: return live_mask(w);
        case TrapLow: case TrapHigh:
            if (!(live_mask(w) & ~w.issue_mask)) return 0;
            return static_cast<std::uint32_t>(slot == TrapLow ? pc : pc >> 32);
        case TrapMask: return live_mask(w) & ~w.issue_mask;
        case Exited: return ~live_mask(w);
        case Active: return w.issue_mask;
        case AtExitMask: return 0xffffffffu;
        case OptStack: return w.opt_stack;
        case CallDepth: return w.threads[lane].call_depth;
        case Collective: return w.collective_mask;
        // Remaining THREAD_STATE_ENUM bits, MKILL and ATEXIT_PC read zero
        // in an ordinary compute context.
        default: return 0;
    }
}

}  // namespace

Status Interpreter::do_cbu_state(WarpState& w, std::uint32_t mask,
                                  const DecodedInstruction& inst, std::uint64_t pc,
                                  std::optional<Fault>* fault) {
    auto reject = [&](const char* message) {
        if (fault)
            *fault = Fault(FaultKind::kInvalidInstruction, message)
                         .set_warp(w.warp_id).set_cta(w.cta_id).set_pc(pc)
                         .set_instruction(inst.word).set_active_mask(mask);
        return Status::failure(Error::invalid_argument(message));
    };
    if (inst.mnemonic == isa::Mnemonic::kRTT)
        return reject("RTT requires a privileged trap context");

    Operands ops(inst, w, *memory_);
    const auto rd = ops.find({"Rd"});
    const bool to_barrier = ops.find({"barReg"}) && ops.at(0) == ops.find({"barReg"});
    const auto state = static_cast<unsigned>(ops.value("cbu_state", ops.value("Ba")));
    const auto barrier = static_cast<unsigned>(ops.value("barReg"));
    const bool from_state = to_barrier || rd;
    const unsigned source = from_state ? state : barrier;
    const unsigned dest = to_barrier ? barrier : state;
    const auto lane = static_cast<unsigned>(std::countr_zero(mask));
    if (ops.has("pquad") && ops.value("pquad"))
        return do_unsupported(w, inst, pc, mask, fault);
    if (!rd && (ops.find({"atexit_pc"}) || dest == TrapLow || dest == TrapHigh ||
                dest == AtExitLow || dest == AtExitHigh))
        return reject("compute code cannot set a trap or at-exit PC");
    if (auto st = ops.resolve(); !st.ok()) return st;
    const auto value = from_state || ops.find({"barReg"}) ?
        read_slot(w, source, lane, env_.code_base + pc) :
        ops.u32(ops.find({"Rb", "Sb", "URb"}), lane);
    // Read and validate before clearing anything. Never lose suspended
    // lanes when a context operation targets a live rendezvous.
    const auto replaceable = [&](unsigned b) {
        const auto it = find_barrier(w, b);
        return it == w.sync_stack.rend() || !it->arrived_lanes;
    };
    const bool clear = ops.value("clear") && source < Threads;
    if ((clear && !replaceable(source)) || (!rd && dest < Threads && !replaceable(dest)))
        return reject("BMOV targets a barrier with suspended lanes");
    if (clear) {
        const auto it = find_barrier(w, source);
        if (it != w.sync_stack.rend()) w.sync_stack.erase(std::next(it).base());
    }
    if (rd) {
        for (auto bits = mask; bits; bits &= bits - 1) {
            const auto i = std::countr_zero(bits);
            ops.write(rd, i, state == CallDepth ? w.threads[i].call_depth : value);
        }
    } else if (dest < Threads) {
        auto it = find_barrier(w, dest);
        if (it != w.sync_stack.rend()) w.sync_stack.erase(std::next(it).base());
        const auto participating = value & live_mask(w);
        if (participating)
            w.sync_stack.push_back({pc + 16, pc + 16, dest, participating, participating, 0});
    } else if (dest == OptStack) {
        w.opt_stack = value;
    } else if (dest == Collective) {
        w.collective_mask = value & live_mask(w);
    } else if (dest == CallDepth) {
        for (auto bits = mask; bits; bits &= bits - 1)
            w.threads[std::countr_zero(bits)].call_depth = value;
    } else if (dest == Exited) {
        // Only transition live lanes to exited. Restoring an exited context
        // would require its saved PCs and scheduler state.
        const auto live = live_mask(w);
        if ((~value & ~live & w.active_lanes) != 0)
            return do_unsupported(w, inst, pc, mask, fault);
        return do_exit(w, inst, live & value, pc);
    } else {
        return do_unsupported(w, inst, pc, mask, fault);
    }
    return Status::success();
}

}  // namespace semu
