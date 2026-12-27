// CTA named barriers. See notes/sm120/arch/named_barrier_state.md,
// notes/sm90/instr/bar.md and PTX "barrier" for the synchronization contract.
#include "operands.hpp"

#include <algorithm>
#include <bit>

namespace semu {
namespace {

using Sync = MbarrierSync::Kind;
using Operation = CtaState::NamedBarrier::Operation;

// The shared mbarrier clock namespace uses actual 24-bit byte offsets.
// Give named barriers their own range, separate from the cluster clock.
constexpr std::uint32_t clock_base = 0xf0000000u;

bool timed_barriers(Architecture arch) {
    return arch == Architecture::kSm100 || arch == Architecture::kSm120;
}

std::uint32_t live_lanes(const WarpState& w) {
    std::uint32_t live = 0;
    for (unsigned lane = 0; lane < kLanesPerWarp; ++lane)
        if (!w.threads[lane].exited) live |= 1u << lane;
    return live;
}

std::uint32_t suspend(WarpState& w) {
    // The blocking obligation covers the whole warp, including other PCs
    // and predicated-off lanes. Preserve preexisting BSYNC suspensions.
    std::uint32_t mask = 0;
    for (unsigned lane = 0; lane < kLanesPerWarp; ++lane) {
        auto& t = w.threads[lane];
        if (t.active && !t.exited) {
            mask |= 1u << lane;
            t.active = false;
        }
    }
    return mask;
}

void resume(WarpState& w, std::uint32_t lanes) {
    for (auto bits = lanes; bits; bits &= bits - 1) {
        auto& t = w.threads[std::countr_zero(bits)];
        if (!t.exited) t.active = true;
    }
    w.waiting_barrier = -1;
}

}  // namespace

std::size_t CtaState::NamedBarrier::target_events(const CtaState& cta) const {
    if (expected) return expected / kLanesPerWarp;
    // An implicit target shrinks only when the last live lane of an
    // unrepresented warp exits. Never count both its exit and its arrival.
    auto target = cta.warps.size();
    if (arrived.size() == target) return target;
    for (const auto& w : cta.warps) {
        if (std::ranges::any_of(w.threads, [](const auto& t) { return !t.exited; })) continue;
        if (std::ranges::none_of(arrived, [&](const auto& a) { return a.warp == w.warp_id; }))
            --target;
    }
    return target;
}

std::uint32_t CtaState::NamedBarrier::visible_word() const {
    if (arrived.empty()) return 0;
    const auto mode = operation == Operation::kScan ? Operation::kPopc : operation;
    return 0x80000000u | (static_cast<std::uint32_t>(mode) << 28) |
           ((expected / kLanesPerWarp) << 20) | (accumulator << 8) |
           static_cast<std::uint32_t>(arrived.size());
}

void Interpreter::advance_barrier(CtaState& cta, std::uint32_t id, WarpState& changed) {
    auto& bar = cta.barriers.at(id);
    if (bar.arrived.size() < bar.target_events(cta)) return;

    // Publish only the clocks captured at arrival. In particular ARV does
    // not publish subsequent stores and does not acquire peer stores.
    record_mbarrier(changed, 0, cta, clock_base + id, Sync::kComplete);
    auto result = bar.accumulator;
    if (bar.operation == Operation::kAnd) result = result == 0 ? UINT32_MAX : 0;
    if (bar.operation == Operation::kOr) result = result != 0 ? UINT32_MAX : 0;
    const bool final_arv = !bar.arrived.back().blocking && bar.operation == Operation::kSync;
    // A B200 POPC completion has the same response as ARV. Use this
    // estimate also for AND/OR pending separate measurements.
    const bool slow_response = final_arv ||
        (kernel_.architecture == Architecture::kSm100 && bar.operation != Operation::kSync);
    for (const auto& p : bar.arrived) {
        auto& w = cta.warps[p.warp];
        if (p.blocking) {
            w.barrier_result = result;
            record_mbarrier(w, p.lanes, cta, clock_base + id, Sync::kAcquire);
            if (mechanism_ && timed_barriers(kernel_.architecture))
                mechanism_->release_named_barrier(w, slow_response);
            resume(w, p.suspended);
        }
    }
    // Only the completing ARV writes a result. Earlier senders may now be
    // waiting at another ID. SCAN retains each sender's exclusive prefix.
    if (final_arv) cta.warps[bar.arrived.back().warp].barrier_result = result;
    bar.arrived.clear();
    bar.accumulator = 0;
    bar.expected = 0;
    bar.operation = Operation::kSync;
}

Status Interpreter::do_bar(WarpState& w, const DecodedInstruction& inst,
                           std::uint32_t mask, std::uint64_t pc,
                           std::optional<Fault>* fault) {
    auto reject = [&](const char* why, FaultKind kind = FaultKind::kIllegalState) {
        if (fault) *fault = Fault(kind, why)
                            .set_pc(pc).set_cta(w.cta_id).set_warp(w.warp_id)
                            .set_active_mask(mask ? mask : w.issue_mask).set_instruction(inst.word);
        return Status::failure(Error::invalid_argument(why));
    };
    if (inst.mnemonic == isa::Mnemonic::kR2B)
        return reject("R2B faults in compute launches (CUDA 715)", FaultKind::kInvalidInstruction);

    auto& cta = ctas_[w.local_cta_id];
    Operands ops(inst, w, *memory_);
    if (inst.mnemonic == isa::Mnemonic::kB2R) {
        const auto mode = ops.value("mode");
        auto value = w.barrier_result;
        if (mode == 0) {
            const auto id = ops.u32(ops.find({"barname"}), 0);
            const auto it = cta.barriers.find(id);
            value = it == cta.barriers.end() ? 0 : it->second.visible_word();
        } else if (mode == 2) {
            value &= 0x7ff;
        } else if (mode != 1) {
            return do_unsupported(w, inst, pc, mask, fault);
        }
        const auto rd = ops.find({"Rd"}), pu = ops.find({"Pu"});
        for (auto bits = mask; bits; bits &= bits - 1) {
            const int lane = std::countr_zero(bits);
            ops.write(rd, lane, value);
            if (mode == 1) ops.write_pred(pu, lane, value != 0);
        }
        return Status::success();
    }
    const auto mode = ops.value("barmode");
    const bool blocking = mode != 1 && mode != 3;  // ARV and SCAN do not wait
    Operation operation = Operation::kSync;
    if (mode == 3) operation = Operation::kScan;
    if (mode == 2) {
        switch (ops.value("op")) {
            case 0: operation = Operation::kPopc; break;
            case 1: operation = Operation::kAnd; break;
            case 2: operation = Operation::kOr; break;
            default: return reject("invalid named barrier reduction", FaultKind::kInvalidInstruction);
        }
    }
    const auto b = ops.find({"Rb", "Sb"}), c = ops.find({"Rc", "Sc"});
    // In the RR form both operands name the same source. nvcc packs the
    // count in the high half and the index in the low nibble (bar_reg.cu).
    const bool packed = Operands::kind(b) == Operands::Kind::kRegister &&
                        Operands::kind(c) == Operands::Kind::kRegister;
    const auto operands = [&](unsigned lane) {
        const auto x = ops.u32(b, lane);
        return packed ? std::pair{x & 15u, x >> 16} : std::pair{x, ops.u32(c, lane)};
    };
    const auto first = operands(std::countr_zero(mask));
    const auto [id, count] = first;
    if (id >= 16 || count % kLanesPerWarp || (!blocking && !count))
        return reject("illegal named barrier id or count (CUDA 715)", FaultKind::kInvalidInstruction);
    // The implicit allocator rendezvous can fail with 719. With an explicit
    // count of 64 B200 instead admits two successive groups from the same
    // warp at the same PC when a peer completes both rounds.
    if (mechanism_ && inst.architecture == Architecture::kSm100 && mode == 0 && !count &&
        w.issue_mask != live_lanes(w))
        return reject("sm100 implicit BAR.SYNC reached by a divergent warp");
    if (w.waiting_barrier >= 0) return reject("warp already waiting at a named barrier");

    // Check all register operands before publishing an arrival. AND tracks
    // the number of false lanes. POPC, SCAN and OR track true lanes.
    const bool registers = Operands::kind(b) == Operands::Kind::kRegister ||
                           Operands::kind(c) == Operands::Kind::kRegister;
    std::uint32_t increment = std::popcount(mask);
    if (registers || operation != Operation::kSync) {
        const auto pp = operation != Operation::kSync ? ops.find({"Pp"}) : nullptr;
        for (auto bits = mask; bits; bits &= bits - 1) {
            const int lane = std::countr_zero(bits);
            if (registers && operands(lane) != first)
                return reject("nonuniform named barrier id or count");
            if (pp && ops.pred(pp, lane) == (operation == Operation::kAnd)) --increment;
        }
    }
    auto& bar = cta.barriers[id];
    if (bar.arrived.empty()) {
        bar.expected = count;
        bar.operation = operation;
    } else if (bar.expected != count || bar.operation != operation) {
        return reject("inconsistent count or reduction at named barrier");
    }
    if (operation == Operation::kScan) w.barrier_result = bar.accumulator;
    bar.accumulator += increment;
    record_mbarrier(w, mask, cta, clock_base + id, Sync::kRelease);
    std::uint32_t suspended = 0;
    if (blocking) {
        w.waiting_barrier = static_cast<int>(id);
        if (mechanism_ && timed_barriers(inst.architecture))
            mechanism_->begin_named_barrier(ops.value("defer_blocking") != 0);
        else
            suspended = suspend(w);
    }
    bar.arrived.push_back({w.warp_id, mask, suspended, blocking});
    advance_barrier(cta, id, w);
    return Status::success();
}

}  // namespace semu
