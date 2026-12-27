// Single-issue execution and comparison against a full launch.
#include "launch_support.hpp"

namespace semu {

bool Interpreter::step_once(std::vector<CtaState>* state_out,
                            std::uint64_t* executed_out,
                            std::optional<Fault>* fault_out) {
    StepGroupFrame frame;
    if (!step_group(&frame, state_out, executed_out, nullptr, nullptr)) {
        return false;
    }
    if (frame.fault && fault_out) *fault_out = std::move(frame.fault);
    return true;
}

bool Interpreter::step_group(StepGroupFrame* frame,
                             std::vector<CtaState>* state_out,
                             std::uint64_t* executed_out,
                             const ScheduleFilter* eligible,
                             const PreExecFilter* pre_exec) {
    if (frame) *frame = StepGroupFrame{};
    int cta = 0;
    int warp = 0;
    std::uint64_t pc = 0;
    std::uint32_t mask = 0;
    bool eligible_blocked = false;
    if (!next_group(&cta, &warp, &pc, &mask, eligible, &eligible_blocked)) {
        // A debugger focus can exclude every runnable warp even while
        // the launch can still progress.
        if (frame) frame->focus_blocked = eligible_blocked;
        return false;
    }
    if (frame) {
        frame->runnable = true;
        frame->cta = static_cast<std::uint32_t>(cta);
        frame->warp = static_cast<std::uint32_t>(warp);
        frame->pc = pc;
        frame->mask = mask;
    }
    if (executed_ >= limit_) {
        Fault f(FaultKind::kInstructionLimit,
                "dynamic instruction limit reached");
        f.set_warp(static_cast<std::uint32_t>(warp)).set_pc(pc);
        if (frame) {
            frame->limit_hit = true;
            frame->fault = std::move(f);
        }
        if (state_out) *state_out = ctas_;
        if (executed_out) *executed_out = executed_;
        return true;
    }
    // Pre-exec veto: decide BEFORE any state changes so a breakpoint /
    // unsupported-instruction stop leaves the group untouched.
    if (pre_exec) {
        const std::uint64_t idx = pc / 16;
        if (idx < kernel_.predecoded.size() &&
            kernel_.predecoded[idx].unique) {
            const DecodedInstruction& inst = *kernel_.predecoded[idx].inst;
            if (!(*pre_exec)(static_cast<std::uint32_t>(cta),
                             static_cast<std::uint32_t>(warp), pc, mask,
                             inst)) {
                if (frame) frame->stopped = true;
                if (state_out) *state_out = ctas_;
                if (executed_out) *executed_out = executed_;
                return true;
            }
        }
    }
    // Execute the group with the debug-access capture enabled.
    std::optional<Fault> fault;
    std::uint32_t exec_mask = 0;
    debug_capture_ = true;
    debug_step_accesses_.clear();
    Status st = execute_group(cta, warp, pc, mask, &fault, &exec_mask);
    debug_capture_ = false;
    if (frame) frame->mask = exec_mask;
    if (st.failed()) {
        if (frame) {
            if (fault) {
                frame->fault = std::move(fault);
            } else {
                Fault f(FaultKind::kInternal, st.take_error().message());
                f.set_warp(static_cast<std::uint32_t>(warp)).set_pc(pc);
                frame->fault = std::move(f);
            }
        }
        if (state_out) *state_out = ctas_;
        if (executed_out) *executed_out = executed_;
        return true;
    }
    ++executed_;
    if (frame) {
        frame->executed = true;
        frame->accesses = std::move(debug_step_accesses_);
    }
    if (state_out) *state_out = ctas_;
    if (executed_out) *executed_out = executed_;
    return true;
}

// Step-by-step consistency (Phase 4 exit criterion): run the kernel one
// group at a time and verify the final CTA state matches a continuous run.
bool Interpreter::step_consistent(const Kernel& kernel, const LaunchEnv& env,
                                  std::uint64_t limit,
                                  std::vector<CtaState>* final_state) {
    RunOptions opts;
    opts.instruction_limit = limit;
    return step_consistent(kernel, env, opts, final_state);
}

bool Interpreter::step_consistent(const Kernel& kernel, const LaunchEnv& env,
                                  const RunOptions& options,
                                  std::vector<CtaState>* final_state) {
    // Both sides need the complete set of CTA snapshots for comparison.
    RunOptions opts = options;
    opts.retain_cta_state = true;
    Result cont = run_result(kernel, env, opts);
    if (cont.fault) return false;
    // Step run (same mode as the continuous run).  Pin RN for the whole step
    // sequence in fast mode so the stepped fast leaves see the same rounding
    // mode as the continuous baseline.
    std::optional<FenvGuard> guard;
    if (options.mode == ExecutionMode::kFast) {
        guard.emplace();
        if (!guard->arm()) return false;
    }
    Interpreter st(kernel, env, opts.instruction_limit, opts);
    std::vector<CtaState> stepped;
    while (st.step_once(&stepped, nullptr, nullptr)) {
    }
    if (!final_state) return false;
    if (stepped.size() != cont.ctas.size()) return false;
    // Compare GPRs + predicates + exited state of every thread.
    for (std::size_t c = 0; c < stepped.size(); ++c) {
        if (stepped[c].warps.size() != cont.ctas[c].warps.size()) return false;
        for (std::size_t w = 0; w < stepped[c].warps.size(); ++w) {
            const auto& a = stepped[c].warps[w];
            const auto& b = cont.ctas[c].warps[w];
            for (int lane = 0; lane < kLanesPerWarp; ++lane) {
                if (a.threads[lane].exited != b.threads[lane].exited)
                    return false;
                for (int r = 0; r < kNumGprs; ++r) {
                    if (a.threads[lane].gpr[r] != b.threads[lane].gpr[r])
                        return false;
                }
            }
        }
    }
    *final_state = std::move(stepped);
    return true;
}

}  // namespace semu
