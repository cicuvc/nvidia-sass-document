// One worker's issue loop and terminal state.
#include "host_workers.hpp"
#include "ready_warps.hpp"
#include "../fast/cta_broadcast.hpp"
#include "../fast/internal.hpp"
#include <semu/interpreter/interpreter.hpp>

#include <cstdio>

#include "isa_data.hpp"

namespace semu {

// All terminal paths use the same state snapshot, including faults and
// instruction limits. Compiled blocks commit only when the entire block
// fits below the limit and when single-issue observation is disabled.
InterpreterResult Interpreter::run_owned(const fast::Program* program,
                                          launch::InstructionBudget* budget) {
    Result r;
    launch::InstructionBudget::Credit credit(budget, limit_);
    int cta = 0, warp = 0;
    std::uint64_t pc = 0;
    std::uint32_t mask = 0;
    const auto* reusable = pending_ctas_ && !cluster_topology_ ? program : nullptr;
    const bool ordered_output = may_print(kernel_);
    const bool throughput = fast_mode() && !ordered_output && !report_trace_ &&
        options_.model.race == RaceMode::kOff &&
        options_.model.l1tex == L1TexMode::kOff && options_.model.l2 == L2Mode::kOff;
    std::optional<launch::ReadyWarps> ready;
    if (!throughput && !ordered_output && !mechanism_ && !cluster_topology_ && !env_.cooperative_grid &&
        !ctas_.empty())
        ready.emplace(ctas_);
    auto choose = [&] {
        if (throughput) return next_fast_group(&cta, &warp, &pc, &mask);
        if (ready) return ready->next(rr_, cta, warp, pc, mask);
        return next_group(&cta, &warp, &pc, &mask);
    };
    const auto broadcast = reusable && !ctas_.empty() ?
        fast::CtaBroadcast::lower(kernel_, env_, options_, memory_.get()) : std::nullopt;
    auto run_fresh_ctas = [&] {
        if (!broadcast) return;
        auto& current = ctas_.front();
        current.cta_id = static_cast<int>(broadcast->grid_id(current.cta_id));
        const unsigned cost = broadcast->issues();
        while (credit.available(cost) >= cost &&
               broadcast->execute(current, *program, env_, *memory_, fast_stats_)) {
            credit.commit(cost);
            executed_ += cost;
            auto next = pending_ctas_->claim();
            if (!next) {
                for (auto& w : current.warps) w.done = true;
                return;
            }
            current.cta_id = static_cast<int>(broadcast->grid_id(*next));
        }
        // A short budget or a declined transfer needs ordinary execution,
        // including the exact faulting warp, PC and lane.
        for (auto& w : current.warps) w.cta_id = current.cta_id;
    };
    run_fresh_ctas();
    for (;;) {
        if (!choose()) {
            if (refill_cta(reusable)) {
                if (ready) ready->reset();
                reusable = cluster_topology_ ? nullptr : program;
                run_fresh_ctas();
                continue;
            }
            break;
        }
        const auto available = credit.available(program ? fast::kBlockLimit : 1);
        if (!available) {
            r.fault = Fault(FaultKind::kInstructionLimit,
                            "dynamic instruction limit " + std::to_string(limit_) + " reached");
            r.limit_reached = true;
            break;
        }
        auto fast_limit = available;
        if (program && !ctas_[cta].async_groups.empty()) {
            // Keep the scalar dispatcher's req retirement. In between
            // waits, execute at most one independent instruction or block.
            const unsigned span = cluster_topology_ || env_.cooperative_grid || options_.memory.fabric
                ? 0 : program->independent_span(kernel_, ctas_[cta], pc);
            fast_limit = span <= available ? span : 0;
        }
        if (program && fast_limit) {
            auto issued = program->execute(ctas_[cta].warps[warp], pc, mask, fast_limit,
                                           fast_stats_, memory_.get(), &env_, &ctas_[cta]);
            if (!issued && !cluster_topology_ && program->execute_shared(ctas_[cta], warp, pc, mask)) {
                // A separate scheduling turn preserves inter-warp order.
                issued = 1;
            }
            if (issued) {
                if (options_.collect_hotspots) [[unlikely]]
                    program->record_hotspots(pc_hotspots_, pc, issued);
                credit.commit(issued);
                executed_ += issued;
                continue;
            }
        }
        std::uint32_t executed_lanes = 0;
        auto st = execute_group(cta, warp, pc, mask, &r.fault, &executed_lanes);
        if (st.failed()) {
            if (!r.fault)
                r.fault = Fault(FaultKind::kInternal, st.error().message(), st.error());
            break;
        }
        // The plan bounds every ALU destination, including when divergence
        // prevents block dispatch. Branch, convergence and named barrier
        // state are reset explicitly. Declined memory transfers are safe
        // only when the guard prevented every lane from accessing memory.
        if (reusable) {
            switch (kernel_.predecoded[pc / 16].inst->mnemonic) {
                case isa::Mnemonic::kBSSY:
                case isa::Mnemonic::kBSYNC:
                case isa::Mnemonic::kEXIT:
                case isa::Mnemonic::kBRA:
                case isa::Mnemonic::kBAR: break;
                case isa::Mnemonic::kLDG: case isa::Mnemonic::kSTG:
                case isa::Mnemonic::kLDL: case isa::Mnemonic::kSTL:
                case isa::Mnemonic::kLDS: case isa::Mnemonic::kSTS:
                    if (executed_lanes) reusable = nullptr;
                    break;
                default:
                    if (!reusable->covers_alu(pc)) reusable = nullptr;
                    break;
            }
        }
        credit.commit(1);
        ++executed_;
        if (report_trace_) {
            const auto& word = kernel_.predecoded[pc / 16];
            const auto text = Decoder::instance(kernel_.architecture).disassemble(
                {word.lo, word.hi});
            char line[192];
            std::snprintf(line, sizeof(line), "w%d pc=0x%llx mask=0x%08x %s",
                          warp, static_cast<unsigned long long>(pc), mask, text.c_str());
            trace_.emplace_back(line);
        }
    }
    if (r.fault) {
        auto& f = *r.fault;
        if (!f.cta()) f.set_cta(ctas_[cta].cta_id);
        if (!f.pc()) f.set_pc(pc);
        if (!f.warp()) f.set_warp(warp);
        if (!f.active_mask()) f.set_active_mask(mask);
        if (pc / 16 < kernel_.predecoded.size()) {
            const auto& w = kernel_.predecoded[pc / 16];
            f.set_instruction({w.lo, w.hi});
            if (w.inst) {
                f.set_mnemonic(isa::mnemonic_name(w.inst->mnemonic));
                f.set_variant(isa::variant_class_name(w.inst->variant_class));
            }
        }
    } else {
        switch (terminal_state()) {
            case ExecutionTerminalState::kBarrierDeadlock:
                r.fault = barrier_deadlock_fault();
                break;
            case ExecutionTerminalState::kNoProgress:
                r.fault = Fault(FaultKind::kNoProgress,
                                "launch has no runnable group and no barrier waiter");
                break;
            default: break;
        }
    }
    if (r.fault && !r.fault->kernel()) r.fault->set_kernel(kernel_.symbol_name);
    r.dynamic_instructions = executed_;
    if (mechanism_) {
        mechanism_->drain(ctas_);
        r.mechanism = mechanism_->take_report();
    }
    if (options_.retain_cta_state) r.ctas = std::move(ctas_);
    else if (!pending_ctas_ && !mechanism_) {
        // Observation logs contain values, never references to finished CTAs.
        // Release their register files before replay creates cache and race state.
        ctas_.clear();
    }
    flush_l2_events();
    r.memory_events = std::move(memory_events_);
    r.trace = std::move(trace_);
    r.device_stdout = std::move(device_stdout_);
    r.device_stdout_truncated = device_stdout_truncated_;
    r.execution_mode = options_.mode;
    r.fast_stats = fast_stats_;
    r.pc_hotspots = std::move(pc_hotspots_);
    r.approximate = fast_mode() && fast_stats_.any_fast_fp;
    return r;
}

}  // namespace semu
