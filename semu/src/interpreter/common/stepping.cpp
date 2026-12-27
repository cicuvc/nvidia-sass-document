// Single-issue execution and comparison against a full launch.
#include <algorithm>

#include "launch_support.hpp"
#include "../../fp/environment.hpp"
#include "../../memory/module_storage.hpp"

namespace semu {
namespace {

bool same_architectural_state(const WarpState& a, const WarpState& b) {
    if (a.ur != b.ur || a.upred != b.upred || a.active_lanes != b.active_lanes ||
        a.local != b.local || a.lane_local != b.lane_local)
        return false;
    for (int i = 0; i < kLanesPerWarp; ++i) {
        const auto& x = a.threads[i];
        const auto& y = b.threads[i];
        if (x.gpr != y.gpr || x.pred != y.pred || x.pc != y.pc || x.rpc != y.rpc ||
            x.call_depth != y.call_depth || x.exited != y.exited || x.active != y.active)
            return false;
    }
    return true;
}

bool same_results(const std::vector<CtaState>& a, const std::vector<CtaState>& b) {
    if (a.size() != b.size()) return false;
    for (std::size_t i = 0; i < a.size(); ++i) {
        const auto& x = a[i];
        const auto& y = b[i];
        if (x.cta_id != y.cta_id || x.shared != y.shared || x.warps.size() != y.warps.size())
            return false;
        for (std::size_t j = 0; j < x.warps.size(); ++j)
            if (!same_architectural_state(x.warps[j], y.warps[j])) return false;
    }
    return true;
}

}  // namespace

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
    // next_group advances the round-robin cursor. A pre-execution stop
    // has not consumed an issue slot, so a subsequent continue/step
    // must see the same winner when the runnable set is unchanged.
    const auto cursor = rr_;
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
        rr_ = cursor;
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
                rr_ = cursor;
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
    fp::HostEnvironment guard;
    Status st = guard.ready()
        ? execute_group(cta, warp, pc, mask, &fault, &exec_mask)
        : Status::failure(Error::internal(fp::HostEnvironment::error));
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
    // A fabric has no snapshot protocol. Repeating a remote write or an
    // atomic operation would make this check observable outside the launch.
    if (!final_state || options.memory.fabric) return false;
    auto baseline = options;
    baseline.retain_cta_state = true;
    auto opts = baseline;
    std::vector<std::uint8_t> image, constant, params;
    auto& memory = opts.memory;
    const auto original = memory.global_backing();
    if (original) {
        image.assign(original->begin(), original->end());
        // A borrowed span can overlap any part of the parameter vector.
        // Preserve its pre-launch bytes for the single-step execution.
        if (memory.params) {
            params = *memory.params;
            memory.params = &params;
        }
        memory.global_view.reset();
        memory.global = &image;
        // The caller can construct the borrowed bank from the global image.
        if (!memory.constant0.empty()) {
            constant.assign(memory.constant0.begin(), memory.constant0.end());
            memory.constant0 = constant;
        }
    }
    std::optional<Kernel> replica;
    if (kernel.globals) {
        replica.emplace(kernel);
        replica->globals = kernel.globals->snapshot();
    }

    const auto cont = run_result(kernel, env, baseline);
    if (cont.fault || cont.limit_reached) return false;

    Interpreter st(replica ? *replica : kernel, env, opts.instruction_limit, opts);
    std::optional<Fault> fault;
    while (st.step_once(nullptr, nullptr, &fault))
        if (fault) return false;
    if (st.terminal_state() != ExecutionTerminalState::kDone) return false;
    if (st.mechanism_) st.mechanism_->drain(st.ctas_);
    if (original && !std::ranges::equal(*original, image)) return false;
    if (replica && !kernel.globals->same_writes(*replica->globals)) return false;
    if (st.device_stdout_ != cont.device_stdout ||
        st.device_stdout_truncated_ != cont.device_stdout_truncated) return false;
    if (!same_results(st.ctas_, cont.ctas)) return false;
    *final_state = std::move(st.ctas_);
    return true;
}

}  // namespace semu
