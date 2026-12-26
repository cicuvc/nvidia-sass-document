// Common launch and execution loop for all targets.

#include <semu/interpreter/interpreter.hpp>

#include <algorithm>
#include <cfenv>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>

#include <semu/fp/fast_fp.hpp>
#include <semu/fp/fp.hpp>
#include <semu/memory/l1tex_model.hpp>

#include <semu/decoder/shape_in.hpp>
#include "isa_data.hpp"

#include "shared.hpp"

namespace semu {
namespace {

std::shared_ptr<MemoryService> make_memory(const Kernel& kernel,
                                          const LaunchEnv& env,
                                          const RunOptions& options) {
    const auto& config = options.memory;
    LaunchConstants launch{env.grid, env.block, env.cluster, kernel.meta.static_shared};
    // shared_size describes the entire byte-addressable CTA window.
    const auto static_end = std::uint64_t{0x400} + kernel.meta.static_shared;
    if (config.shared_size > static_end)
        launch.dynamic_shared = static_cast<std::uint32_t>(config.shared_size - static_end);
    launch.sm_count = std::max(options.model.simulated_sm_count, 1u);
    std::span<const std::uint8_t> params;
    if (config.params) params = *config.params;
    auto memory = std::make_shared<MemoryService>(kernel, launch, params);
    memory->set_fabric(config.endpoint, config.fabric);
    if (config.global && !config.global->empty()) {
        auto g = memory->setup_global(config.global->size(), kernel.symbol_name);
        if (g.ok()) memory->set_global_backing(config.global);
    }
    return memory;
}

}  // namespace

Interpreter::Interpreter(const Kernel& kernel, const LaunchEnv& env,
                         std::uint64_t limit, const RunOptions& options)
    : Interpreter(kernel, env, limit, options, nullptr, 0, 1, nullptr) {}

// Worker-subset constructor: builds CTAs where cta_id % worker_count ==
// worker_id.  When `shared_memory` is null the instance owns a fresh
// MemoryService; otherwise it shares the caller's (parallel workers see one
// global buffer).  When `shared_detector` is null the instance owns a fresh
// RaceDetector; otherwise it shares the caller's (parallel workers submit
// their race-event logs to one detector merged in deterministic order).
// When `shared_l2` is null the instance owns a fresh L2EventEngine;
// otherwise it shares the caller's (parallel workers get globally unique
// L2 request/completion/event ids).
Interpreter::Interpreter(const Kernel& kernel, const LaunchEnv& env,
                         std::uint64_t limit, const RunOptions& options,
                         MemoryService* shared_memory, int worker_id,
                         int worker_count, RaceDetector* shared_detector,
                         L2EventEngine* shared_l2)
    : kernel_(kernel), env_(env), limit_(limit), options_(options) {
    if (options_.mode == ExecutionMode::kMechanism) {
        mechanism_ = std::make_unique<Mechanism>(kernel.architecture, options_.mechanism);
        mechanism_->set_mbarrier_callback([this](const CtaState& c, std::uint32_t off) {
            if (!c.warps.empty())
                record_mbarrier(c.warps.front(), 0, c, off, MbarrierSync::Kind::kComplete);
        });
    }
    if (shared_memory) {
        memory_ = std::shared_ptr<MemoryService>(shared_memory, [](MemoryService*) {});
    } else {
        memory_ = make_memory(kernel, env, options_);
    }
    // Phase 6 Step 2C: trace-only L2 engine (per run; simulated_sm_count from
    // model options).  Parallel workers share ONE engine so request/
    // completion/event ids are globally unique (High-3); a single worker
    // owns a fresh engine.
    if (shared_l2) {
        l2_engine_ = std::shared_ptr<L2EventEngine>(
            shared_l2, [](L2EventEngine*) {});
        l2_engine_shared_ = true;
    } else {
        l2_engine_ = std::make_shared<L2EventEngine>(
            options_.model.simulated_sm_count > 0
                ? options_.model.simulated_sm_count
                : 1,
            options_.model.deterministic_seed);
    }
    l2_engine_enabled_ = options_.model.l2 == L2Mode::kFunctionalEvents;
    // Phase 9 subset: build the cluster topology when the launch declares
    // cluster dimensions (DSMEM / cross-CTA shared + mbarrier RED arrive).
    if (env_.cluster[0] > 1 || env_.cluster[1] > 1 || env_.cluster[2] > 1) {
        auto topo = ClusterTopology::build(env_.cluster, env_.grid[0],
                                           env_.grid[1], env_.grid[2]);
        if (topo.ok()) cluster_topology_ = topo.value();
    }
    // Phase 6 Step 2D: trace-only race detector (enabled only in kReport).
    // Parallel workers share one detector so cross-CTA/global accesses are
    // observed together; each worker only buffers events (race_log_) and the
    // run result replays them in deterministic order after all workers join.
    if (shared_detector) {
        // Shared across parallel workers: enable/disable is decided ONCE by
        // run_result_parallel before the threads are spawned (calling
        // set_enabled here from each worker thread would be a host data race).
        race_detector_ = std::shared_ptr<RaceDetector>(
            shared_detector, [](RaceDetector*) {});
    } else {
        race_detector_ = std::make_shared<RaceDetector>();
        race_detector_->set_enabled(mechanism_ || options_.model.race == RaceMode::kReport);
    }
    // Phase 6 Step 2: build this instance's CTAs from the grid dimensions.
    // Worker 0 (or a single worker) owns every CTA; worker w > 0 owns CTAs
    // with cta_id % worker_count == w, so each CTA stays on one worker.
    const std::uint64_t nthreads = static_cast<std::uint64_t>(env_.block[0]) *
                                   env_.block[1] * env_.block[2];
    const int nwarps = static_cast<int>((nthreads + kLanesPerWarp - 1) /
                                        kLanesPerWarp);
    const std::uint64_t nctas = static_cast<std::uint64_t>(env_.grid[0]) *
                                env_.grid[1] * env_.grid[2];
    ctas_.reserve((nctas + worker_count - 1) / worker_count);
    for (std::uint64_t cta_id = worker_id; cta_id < nctas;
         cta_id += worker_count) {
        CtaState cta;
        cta.cta_id = static_cast<int>(cta_id);
        cta.warps.reserve(nwarps);
        const std::uint64_t sh_size =
            options_.memory.shared_size > 0
                ? options_.memory.shared_size
                : kernel.shared ? kernel.shared->size : kernel.meta.static_shared;
        if (sh_size > 0) {
            auto sh = memory_->register_cta_shared(sh_size, cta_id);
            if (sh.ok()) {
                cta.shared.resize(sh_size, 0);
                cta.shared_base = sh.value();
            }
        }
        for (int w = 0; w < nwarps; ++w) {
            WarpState ws;
            ws.warp_id = w;
            ws.register_limit = kernel.meta.regcount ? (kernel.meta.regcount + 7) & ~7u : 256u;
            ws.cta_id = static_cast<int>(cta_id);
            ws.local_cta_id = static_cast<int>(ctas_.size());
            const std::uint64_t local_size = options_.memory.local_size > 0
                ? options_.memory.local_size
                : 4096;
            ws.local.resize(local_size, 0);
            for (int lane = 0; lane < kLanesPerWarp; ++lane) {
                const int tid = w * kLanesPerWarp + lane;
                if (tid < static_cast<int>(nthreads)) {
                    ws.threads[lane].pc = 0;
                    ws.threads[lane].active = true;
                    ws.active_lanes |= (1u << lane);
                } else {
                    ws.threads[lane].active = false;
                    ws.threads[lane].exited = true;
                }
            }
            cta.warps.push_back(std::move(ws));
        }
        ctas_.push_back(std::move(cta));
    }
}

// ---------------------------------------------------------------------------
// Phase 5.5 fast FP
// ---------------------------------------------------------------------------

Interpreter::Fp32Plan Interpreter::plan_fp32(int op, int rnd,
                                              bool flush) const {
    (void)op;
    Fp32Plan p;
    if (!fast_mode()) return p;
    const bool modifiers_ok = rnd == 0 && !flush;
    switch (options_.fast_fp_fallback) {
        case FastFpFallback::kNone:
            // Fastest: never fall back.  Non-RN/FTZ/FMZ run as RN and are
            // counted as ignored modifiers (per lane).
            p.use_fast = true;
            p.ignored_modifier = !modifiers_ok;
            break;
        case FastFpFallback::kStrictModifiers:
            // Fall back only for non-RN / FTZ / FMZ / exact-NaN needs.
            p.use_fast = modifiers_ok;
            break;
        case FastFpFallback::kExceptional:
        default:
            if (modifiers_ok) {
                p.use_fast = true;
                p.need_exceptional = true;  // classify inputs per lane
            } else {
                p.use_fast = false;
            }
            break;
    }
    return p;
}

// High-4: uniform FP-leaf accounting — implemented inline in interpreter.hpp
// (per-lane hot path).
// ---------------------------------------------------------------------------
// Public entry points
// ---------------------------------------------------------------------------

std::optional<Fault> Interpreter::run(const Kernel& kernel,
                                      const LaunchEnv& env,
                                      std::uint64_t limit,
                                      bool report_trace) {
    return run_result(kernel, env, limit, report_trace).fault;
}

std::optional<Fault> Interpreter::run(const Kernel& kernel,
                                      const LaunchEnv& env,
                                      const RunOptions& options) {
    return run_result(kernel, env, options).fault;
}

std::optional<Fault> Interpreter::run_shared(
    const Kernel& kernel, const LaunchEnv& env,
    std::vector<std::uint8_t>* shared_out, std::uint64_t limit) {
    Result r = run_result(kernel, env, limit, false);
    if (shared_out && !r.ctas.empty()) {
        *shared_out = r.ctas[0].shared;
    }
    return r.fault;
}

// Execute exactly one dynamic warp instruction (step mode); returns true
// if a step was taken.  Exposes internal state for the step-vs-continuous
// consistency test.  Delegate to the Phase 7 step_group primitive.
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

// Phase 7: one-step execution with an optional schedule filter and an
// optional pre-exec veto (see StepGroupFrame / PreExecFilter in the header).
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
        // No runnable group.  Two distinct cases (Blocker, Phase 7 re-review):
        //   - the launch is truly done / deadlocked (eligible_blocked false);
        //   - the launch still has runnable warps but the `eligible` focus
        //     filter excluded every one of them (eligible_blocked true).  The
        //     latter is NOT launch done: the caller must keep the session
        //     alive so clearing focus can continue.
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
    // Continuous run.
    Result cont = run_result(kernel, env, options);
    if (cont.fault) return false;
    // Step run (same mode as the continuous run).  Pin RN for the whole step
    // sequence in fast mode so the stepped fast leaves see the same rounding
    // mode as the continuous baseline.
    std::optional<FenvGuard> guard;
    if (options.mode == ExecutionMode::kFast) {
        guard.emplace();
        if (!guard->arm()) return false;
    }
    RunOptions opts = options;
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

InterpreterResult Interpreter::run_result(const Kernel& kernel,
                                            const LaunchEnv& env,
                                            std::uint64_t limit,
                                            bool report_trace) {
    RunOptions opts;
    opts.instruction_limit = limit;
    opts.report_trace = report_trace;
    return run_result(kernel, env, opts);
}

InterpreterResult Interpreter::run_result(const Kernel& kernel,
                                            const LaunchEnv& env,
                                            const RunOptions& options) {
    // Run-scope fenv guard: the fast path relies on host round-to-nearest
    // for all its arithmetic; pin it once for the whole run and restore the
    // caller's mode afterwards (never per-instruction).  Only created in fast
    // mode; fegetround/fesetround failures are detected (they are required
    // for correctness of the fast path).  Constructed directly in the optional
    // (no copy) so the RN pin survives until the interpreter finishes.
    std::optional<FenvGuard> guard;
    if (options.mode == ExecutionMode::kFast) {
        guard.emplace();
        if (!guard->arm()) {
            // fenv control unavailable: refuse to run fast (result would not
            // be under the pinned RN the fast path depends on).
            guard.reset();
            Fault f(FaultKind::kInternal,
                    "fast mode requires host rounding-mode control "
                    "(fegetround/fesetround failed)");
            f.set_kernel(kernel.symbol_name);
            Result r;
            r.fault = std::move(f);
            r.execution_mode = options.mode;
            return r;
        }
    }
    auto invalid = [&](std::string message) {
        Result r;
        r.fault = Fault(FaultKind::kIllegalState, std::move(message));
        r.fault->set_kernel(kernel.symbol_name);
        r.execution_mode = options.mode;
        return r;
    };
    std::uint64_t threads = 1, blocks = 1;
    for (unsigned i = 0; i < 3; ++i) {
        if (!env.grid[i] || !env.block[i] || threads > 1024u / env.block[i] ||
            blocks > static_cast<unsigned>(INT32_MAX) / env.grid[i])
            return invalid("invalid launch dimensions");
        if (kernel.meta.required_block && (*kernel.meta.required_block)[i] != env.block[i])
            return invalid("block dimensions do not match EIATTR_REQNTID");
        if (kernel.meta.max_block && (*kernel.meta.max_block)[i] < env.block[i])
            return invalid("block dimensions exceed EIATTR_MAX_THREADS");
        threads *= env.block[i];
        blocks *= env.grid[i];
    }
    if (options.memory.params && options.memory.params->size() >
        0x10000u - architecture_info(kernel.architecture).param_base)
        return invalid("parameter bytes exceed constant bank");
    if (options.worker_count < 0 || options.worker_count > 256)
        return invalid("invalid worker count");
    unsigned workers = options.worker_count;
    if (!workers)
        workers = options.mode == ExecutionMode::kFast
                    ? std::clamp(std::thread::hardware_concurrency(), 1u, 256u) : 1u;
    workers = std::min(workers, static_cast<unsigned>(blocks));
    // DSMEM requires all CTAs of a cluster in the same address-space view.
    if (env.cluster != std::array<std::uint32_t, 3>{1,1,1}) {
        auto topo = ClusterTopology::build(env.cluster, env.grid[0], env.grid[1], env.grid[2]);
        if (topo.failed()) return invalid(topo.take_error().describe());
        workers = 1;
    }
    if (options.mode == ExecutionMode::kMechanism) workers = 1;
    if (workers == 1) {
        // Deterministic single worker: one interpreter, all CTAs interleaved
        // by the round-robin scheduler on the calling thread.
        Interpreter it(kernel, env, options.instruction_limit, options);
        it.report_trace_ = options.report_trace;
        const auto program = fast::Program::build(kernel, options);
        Result r = it.run_owned(program.get());
        // Phase 6 Step 2D: replay the buffered race-event log (sorted by
        // (cta_id, ordinal)) into the detector so the report order is the
        // same deterministic (cta, ordinal) order the parallel path uses.
        replay_race_log(it.race_detector_.get(), it.race_log_);
        r.race_reports = it.race_detector_ ? it.race_detector_->reports()
                                           : std::vector<RaceReport>{};
        // High-3: L1-issue and L2-engine event ids both start at 0; renumber
        // globally so the stream has unique ids (same as the parallel path).
        normalize_memory_event_ids(r.memory_events);
        return r;
    }
    auto parallel = options;
    parallel.worker_count = static_cast<int>(workers);
    auto result = run_result_parallel(kernel, env, parallel);
    result.workers = workers;
    return result;
}

// Phase 6 Step 2A: parallel worker pool.  Each worker owns a fixed subset of
// CTAs (cta_id % worker_count == worker_id) and runs them on its own thread;
// all workers share one MemoryService so they observe a single global buffer.
// Race-free workloads must produce byte-identical results for any worker
// count.  Fault selection is deterministic: the worker with the smallest
// (cta_id, dynamic-instruction) fault wins.
InterpreterResult Interpreter::run_result_parallel(
    const Kernel& kernel, const LaunchEnv& env, const RunOptions& options) {
    const int nworkers = options.worker_count;
    // Shared MemoryService: params + global backing set up once.
    auto memory = make_memory(kernel, env, options);
    // Shared RaceDetector: every worker buffers its race events into a
    // per-worker log (race_log_) instead of observing live; after all workers
    // join, run_result_parallel merges the logs and replays them into this one
    // detector sorted by (cta_id, ordinal).  This is thread-safe (replay is
    // single-threaded after join) and deterministic: cross-CTA/global races
    // are always observed together and the report JSON is byte-for-byte
    // identical for any worker count.
    auto shared_detector = std::make_shared<RaceDetector>();
    shared_detector->set_enabled(options.model.race == RaceMode::kReport);

    // High-3: ONE launch-level L2 event engine shared by every worker, so
    // request/completion/event ids are globally unique (per-worker engines
    // collided).  It is mutex-guarded for the parallel issue path.
    auto shared_l2 = std::make_shared<L2EventEngine>(
        options.model.simulated_sm_count > 0 ? options.model.simulated_sm_count
                                             : 1,
        options.model.deterministic_seed);

    struct WorkerResult {
        InterpreterResult r;
        int worker_id = 0;
    };
    std::vector<WorkerResult> results(nworkers);
    std::vector<std::vector<RaceEvent>> worker_logs(nworkers);
    std::vector<std::vector<L2RequestDescriptor>> worker_l2_logs(nworkers);
    std::vector<std::thread> threads;
    threads.reserve(nworkers);
    const auto program = fast::Program::build(kernel, options);
    for (int w = 0; w < nworkers; ++w) {
        threads.emplace_back([&, w]() {
            // Each worker runs its CTA subset; the memory service, race
            // detector and L2 engine are shared.
            // Fast mode pins RN on this worker thread for the whole subset run
            // (per-worker fenv guard — fenv is thread-local on the host).
            std::optional<FenvGuard> wguard;
            if (options.mode == ExecutionMode::kFast) {
                wguard.emplace();
                if (!wguard->arm()) {
                    // Medium: consistent with the single-worker path, a fast
                    // run that cannot pin RN must fail with a structured fault
                    // instead of silently running without the pinned mode.
                    wguard.reset();
                    Result r;
                    r.fault = Fault(FaultKind::kInternal,
                                    "fast mode requires host rounding-mode "
                                    "control (fegetround/fesetround failed)");
                    r.execution_mode = options.mode;
                    results[w] = {std::move(r), w};
                    return;
                }
            }
            Interpreter it(kernel, env, options.instruction_limit, options,
                           memory.get(), w, nworkers, shared_detector.get(),
                           shared_l2.get());
            it.report_trace_ = options.report_trace;
            results[w] = {it.run_owned(program.get()), w};
            worker_logs[w] = std::move(it.race_log_);
            worker_l2_logs[w] = std::move(it.l2_log_);
        });
    }
    for (auto& th : threads) th.join();

    // Deterministic race-event merge: concatenate all workers' logs and replay
    // them sorted by (cta_id, ordinal) into the single shared detector.  Each
    // CTA lives on exactly one worker, so (cta_id, ordinal) is unique and the
    // merged order equals the single-worker (deterministic) replay order.
    std::vector<RaceEvent> merged_log;
    for (auto& l : worker_logs) {
        merged_log.insert(merged_log.end(), l.begin(), l.end());
    }
    replay_race_log(shared_detector.get(), merged_log);
    std::vector<RaceReport> race_reports = shared_detector->reports();
    // Merge: collect every CTA, ordered by cta_id.  If any worker faulted,
    // select the deterministic minimum (cta_id, dynamic instruction count).
    Result merged;
    bool have_fault = false;
    Result* winning = nullptr;
    for (auto& wr : results) {
        if (wr.r.fault) {
            if (!have_fault) {
                have_fault = true;
                winning = &wr.r;
            } else if (wr.r.fault->cta().value_or(0) <
                           winning->fault->cta().value_or(0) ||
                       (wr.r.fault->cta().value_or(0) ==
                            winning->fault->cta().value_or(0) &&
                        wr.r.dynamic_instructions <
                            winning->dynamic_instructions)) {
                winning = &wr.r;
            }
        }
    }
    if (have_fault) {
        merged.fault = std::move(winning->fault);
        merged.dynamic_instructions = winning->dynamic_instructions;
        merged.ctas = std::move(winning->ctas);
        merged.trace = std::move(winning->trace);
        merged.memory_events = std::move(winning->memory_events);
        merged.race_reports = std::move(race_reports);
        merged.execution_mode = options.mode;
        merged.fast_stats = winning->fast_stats;
        // Phase 10 hotspot profile (opt-in): the winning worker's subset is
        // the deterministic minimum, so its profile is the report.
        if (options.collect_hotspots) merged.pc_hotspots = winning->pc_hotspots;
        merged.approximate = options.mode == ExecutionMode::kFast &&
                             winning->fast_stats.any_fast_fp;
        return merged;
    }
    merged.dynamic_instructions = 0;
    for (auto& wr : results) {
        merged.dynamic_instructions += wr.r.dynamic_instructions;
        for (auto& cta : wr.r.ctas) merged.ctas.push_back(std::move(cta));
        for (auto& ev : wr.r.memory_events) {
            merged.memory_events.push_back(std::move(ev));
        }
        // Phase 10 hotspot profile (opt-in): every worker profiled its own CTA
        // subset; summing the per-PC counts yields the launch-wide profile.
        if (options.collect_hotspots) {
            for (auto& [pc, n] : wr.r.pc_hotspots) {
                merged.pc_hotspots[pc] += n;
            }
        }
    }
    merged.race_reports = std::move(race_reports);
    std::sort(merged.ctas.begin(), merged.ctas.end(),
              [](const CtaState& a, const CtaState& b) {
                  return a.cta_id < b.cta_id;
              });
    // High-2: the L2 trace must be byte-for-byte deterministic and independent
    // of host thread scheduling.  Workers only BUFFERED request descriptors
    // (never touched the shared engine during execution — mutex acquisition
    // order is not deterministic).  Merge every worker's descriptors, sort by
    // (cta, per-CTA ordinal, lane) — the same deterministic order a single
    // worker produces — and drive the launch-level engine SINGLE-THREADED so
    // request/completion/event ids and the seed schedule are stable.  Then
    // drain once and append the L2 events.
    if (options.model.l2 == L2Mode::kFunctionalEvents) {
        std::vector<L2RequestDescriptor> l2_log;
        for (auto& l : worker_l2_logs) {
            l2_log.insert(l2_log.end(), l.begin(), l.end());
        }
        std::stable_sort(l2_log.begin(), l2_log.end(),
                         [](const L2RequestDescriptor& a,
                            const L2RequestDescriptor& b) {
                             if (a.cta != b.cta) return a.cta < b.cta;
                             if (a.ordinal != b.ordinal)
                                 return a.ordinal < b.ordinal;
                             return a.lane < b.lane;
                         });
        for (const auto& d : l2_log) {
            shared_l2->issue_global(d.sm, d.subcore, d.cta, d.warp, d.pc,
                                    d.ordinal, 0, d.mnemonic, d.request_kind,
                                    d.addr, d.len);
        }
        shared_l2->drain_completions();
        std::vector<MemoryEvent> l2_events = shared_l2->events();
        shared_l2->events().clear();
        for (auto& ev : l2_events) {
            merged.memory_events.push_back(std::move(ev));
        }
    }
    // High-3: the L1 issue event ids are worker-local (each worker's
    // l1tex_state_ starts at 0), so after the merge they collide across
    // workers (and with the L2 engine's own counter).  Renumber every event
    // globally (deterministic for a fixed worker count) and remap parent
    // references so the merged L1/L2 streams carry globally stable, unique
    // ids — identical to the single-worker normalization.
    normalize_memory_event_ids(merged.memory_events);
    merged.execution_mode = options.mode;
    for (auto& wr : results) {
        merged.fast_stats.fast_fp_ops += wr.r.fast_stats.fast_fp_ops;
        merged.fast_stats.simd_instructions += wr.r.fast_stats.simd_instructions;
        merged.fast_stats.coalesced_instructions += wr.r.fast_stats.coalesced_instructions;
        merged.fast_stats.broadcast_instructions += wr.r.fast_stats.broadcast_instructions;
        merged.fast_stats.jit_instructions += wr.r.fast_stats.jit_instructions;
        merged.fast_stats.precise_fallback_ops +=
            wr.r.fast_stats.precise_fallback_ops;
        merged.fast_stats.ignored_modifier_ops +=
            wr.r.fast_stats.ignored_modifier_ops;
        merged.fast_stats.any_fast_fp =
            merged.fast_stats.any_fast_fp || wr.r.fast_stats.any_fast_fp;
    }
    merged.approximate = options.mode == ExecutionMode::kFast &&
                         merged.fast_stats.any_fast_fp;
    return merged;
}

// All terminal paths use the same state snapshot, including faults and
// instruction limits. Compiled blocks commit only when the entire block
// fits below the limit and when single-issue observation is disabled.
InterpreterResult Interpreter::run_owned(const fast::Program* program) {
    Result r;
    int cta = 0, warp = 0;
    std::uint64_t pc = 0;
    std::uint32_t mask = 0;
    const bool throughput = fast_mode() && !report_trace_ &&
        !options_.collect_hotspots && options_.model.race == RaceMode::kOff &&
        options_.model.l1tex == L1TexMode::kOff && options_.model.l2 == L2Mode::kOff;
    while (throughput ? next_fast_group(&cta, &warp, &pc, &mask)
                      : next_group(&cta, &warp, &pc, &mask)) {
        if (executed_ >= limit_) {
            r.fault = Fault(FaultKind::kInstructionLimit,
                            "dynamic instruction limit " + std::to_string(limit_) + " reached");
            r.limit_reached = true;
            break;
        }
        if (program) {
            const auto issued = program->execute(ctas_[cta].warps[warp], pc,
                                                  mask, limit_ - executed_, fast_stats_, memory_.get());
            if (issued) {
                executed_ += issued;
                continue;
            }
        }
        auto st = execute_group(cta, warp, pc, mask, &r.fault);
        if (st.failed()) {
            if (!r.fault)
                r.fault = Fault(FaultKind::kInternal, st.error().message(), st.error());
            break;
        }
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
    r.ctas = std::move(ctas_);
    flush_l2_events();
    r.memory_events = std::move(memory_events_);
    r.trace = std::move(trace_);
    r.execution_mode = options_.mode;
    r.fast_stats = fast_stats_;
    r.pc_hotspots = std::move(pc_hotspots_);
    r.approximate = fast_mode() && fast_stats_.any_fast_fp;
    return r;
}

}  // namespace semu
