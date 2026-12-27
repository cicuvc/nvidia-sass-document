// Common launch and execution loop for all targets.

#include <semu/interpreter/interpreter.hpp>

#include <algorithm>
#include <cfenv>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <tuple>

#include <semu/fp/fast_fp.hpp>
#include <semu/fp/fp.hpp>
#include <semu/memory/l1tex_model.hpp>

#include <semu/decoder/shape_in.hpp>
#include <semu/decoder/decoded_access.hpp>
#include "isa_data.hpp"

#include "launch_support.hpp"
#include "host_workers.hpp"
#include "windows.hpp"
#include "../fast/cta_broadcast.hpp"

namespace semu {
namespace {

// Debugger construction and single-worker fallbacks may receive a different
// requested count. Cluster address translation uses the real count.
RunOptions worker_options(RunOptions options, int workers) {
    options.worker_count = workers;
    return options;
}

std::uint64_t shared_window(const Kernel& kernel, const MemoryConfig& config) {
    if (config.shared_size) return config.shared_size;
    // A zero option asks for the driver-provided window. Static symbols
    // start after the reserved ABI area. SR_SMEMSIZE reports a 128B multiple.
    const auto top = std::uint64_t{0x400} + kernel.meta.static_shared;
    return (top + 127) & ~std::uint64_t{127};
}

bool recycle_ctas(const LaunchEnv& env, const RunOptions& options) {
    // Inter-CTA synchronization, step and observation modes keep the full
    // scheduler view. Only unobserved, independent CTAs can relinquish state.
    return !env.cooperative_grid && !options.retain_cta_state &&
           options.mode != ExecutionMode::kMechanism &&
           !options.report_trace && !options.collect_hotspots &&
           options.model.l1tex == L1TexMode::kOff && options.model.l2 == L2Mode::kOff &&
           options.model.race == RaceMode::kOff;
}

// Sorting per-worker event buffers by CTA would lose the direction of
// communication when a higher-numbered CTA publishes a flag first.
bool scoped_exchange(const Kernel& kernel) {
    using enum isa::Mnemonic;
    bool ordering = false, strong = false;
    for (const auto& word : kernel.predecoded) {
        if (!word.inst) continue;
        switch (word.inst->mnemonic) {
            case kMEMBAR: case kCCTL:
                ordering = true;
                break;
            case kLD: case kLDG: case kST: case kSTG: case kATOM: case kATOMG:
            case kREDG: case kUSTGR: case kUREDGR:
            case kSULD: case kSUST: case kSUATOM: case kSURED:
                strong |= shape::slot_value(*word.inst, "sem") == 2;
                break;
            default: break;
        }
        if (ordering && strong) return true;
    }
    return false;
}

std::shared_ptr<MemoryService> make_memory(const Kernel& kernel,
                                          const LaunchEnv& env,
                                          const RunOptions& options) {
    const auto& config = options.memory;
    LaunchConstants launch{env.grid, env.block, env.cluster, kernel.meta.static_shared};
    // shared_size describes the entire byte-addressable CTA window.
    const auto static_end = std::uint64_t{0x400} + kernel.meta.static_shared;
    if (!config.shared_size)
        launch.static_shared = static_cast<std::uint32_t>(shared_window(kernel, config) - 0x400);
    else if (config.shared_size > static_end)
        launch.dynamic_shared = static_cast<std::uint32_t>(config.shared_size - static_end);
    launch.sm_count = std::max(options.model.simulated_sm_count, 1u);
    launch.cooperative_grid = env.cooperative_grid;
    std::span<const std::uint8_t> params;
    if (config.params) params = *config.params;
    auto memory = std::make_shared<MemoryService>(kernel, launch, params);
    if (!config.constant0.empty()) {
        // Context already materialized the launch ABI. Keep all its driver
        // slots and the cubin's other literal banks.
        memory->write_constant(0, config.constant0.data(), config.constant0.size());
    }
    memory->set_fabric(config.endpoint, config.fabric);
    if (config.global && !config.global->empty()) {
        auto g = memory->setup_global(config.global->size(), kernel.symbol_name);
        if (g.ok()) memory->set_global_backing(config.global);
    }
    memory->install_array_queries(kernel.architecture, config.arrays);
    return memory;
}

}  // namespace

Interpreter::Interpreter(const Kernel& kernel, const LaunchEnv& env,
                         std::uint64_t limit, const RunOptions& options)
    : Interpreter(kernel, env, limit, options, nullptr, 0, 1, nullptr) {}

// A streaming worker starts with CTA worker_id. A snapshot worker owns
// every CTA with cta_id % worker_count == worker_id. When `shared_memory`
// is null the instance owns a fresh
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
                         L2EventEngine* shared_l2, launch::PendingCtas* pending)
    : kernel_(kernel), env_(env), pending_ctas_(pending), limit_(limit),
      options_(worker_options(options, worker_count)) {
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
                                           env_.grid[1], env_.grid[2], kernel_.architecture);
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
    const auto blocks = std::uint64_t{env.grid[0]} * env.grid[1] * env.grid[2];
    if (cluster_topology_ && (pending || worker_count > 1)) {
        const auto size = cluster_topology_->cluster_size();
        const auto count = blocks / size;
        ctas_.reserve(pending ? size : ((count + worker_count - 1) / worker_count) * size);
        for (std::uint64_t cluster = worker_id; cluster < count; cluster += worker_count) {
            for (std::uint64_t rank = 0; rank < size; ++rank) {
                const auto index = static_cast<int>(ctas_.size());
                const auto id = cluster_topology_->grid_cta(cluster, rank);
                initialize_cta(ctas_.emplace_back(), static_cast<int>(id), index);
            }
            if (pending) break;
        }
        return;
    }
    ctas_.reserve(pending ? 1 : (blocks + worker_count - 1) / worker_count);
    for (std::uint64_t id = worker_id; id < blocks; id += worker_count) {
        const auto index = static_cast<int>(ctas_.size());
        initialize_cta(ctas_.emplace_back(), static_cast<int>(id), index);
        if (pending) break;
    }
}

void Interpreter::initialize_cta(CtaState& cta, int id, int local_index) {
    cta.cta_id = id;
    const auto size = shared_window(kernel_, options_.memory);
    if (!pending_ctas_) {
        // The debugger and traces can inspect each distinct address map.
        // Summary executions address shared storage by its local byte offset.
        auto base = memory_->register_cta_shared(size, id);
        if (base.ok()) cta.shared_base = base.value();
    }
    cta.shared.assign(size, 0);
    // CUDA 13.1 AT_ENTRY_FRAGMENT_TMEM_CTA2_V2. The matching nvcc
    // prologue in tests/utcatomsws_test.cu alternates a one-arrival
    // rendezvous between CTA partners. Infer the initial parity from
    // which rank publishes the first transaction. This is a model of
    // that entry fragment, not a general initialization of shared bytes.
    const auto& fragments = kernel_.meta.entry_fragments;
    constexpr std::uint32_t tmem_cta2_v2 = 7, rendezvous = 0x48;
    if (kernel_.meta.tcgen05_cta2 && cluster_topology_ && size >= rendezvous + 8 &&
        std::find(fragments.begin(), fragments.end(), tmem_cta2_v2) != fragments.end()) {
        const bool odd = cluster_topology_->cta_rank(id) & 1;
        const auto word = MbarrierState::from_init_word(
            0x1ffffeull | (odd ? 0 : 1ull << 63)).encode();
        for (unsigned i = 0; i < 8; ++i)
            cta.shared[rendezvous + i] = static_cast<std::uint8_t>(word >> (i * 8));
    }
    const auto threads = env_.block[0] * env_.block[1] * env_.block[2];
    const unsigned warps = (threads + kLanesPerWarp - 1) / kLanesPerWarp;
    const auto local_size = options_.memory.local_size ? options_.memory.local_size :
        std::max(4096u, window::LocalFrame(kernel_.meta).bytes());
    cta.warps.reserve(warps);
    for (unsigned w = 0; w < warps; ++w) {
        // C++20 aggregate initialization supplies the three IDs. An empty
        // emplace_back() would first zero the entire WarpState and then
        // initialize the same 32 register files again through their defaults.
        auto& ws = cta.warps.emplace_back(static_cast<int>(w), id, local_index);
        ws.register_limit = kernel_.meta.regcount ? (kernel_.meta.regcount + 7) & ~7u : 256u;
        ws.local.resize(local_size);
        const unsigned live = std::min<unsigned>(kLanesPerWarp, threads - w * kLanesPerWarp);
        ws.active_lanes = (std::uint64_t{1} << live) - 1;
        for (unsigned lane = live; lane < kLanesPerWarp; ++lane) {
            ws.threads[lane].active = false;
            ws.threads[lane].exited = true;
        }
    }
}

bool Interpreter::refill_cta(const fast::Program* registers_only) {
    if (!pending_ctas_) return false;
    for (const auto& cta : ctas_)
        for (const auto& warp : cta.warps)
            if (!warp.done) return false;  // preserve deadlock diagnostics
    const auto next = pending_ctas_->claim();
    if (!next) return false;

    if (registers_only && !cluster_topology_) {
        registers_only->reset_registers(ctas_.front(), static_cast<int>(*next));
    } else {
        // Reuse only storage. Reconstruct every state object so no predicates,
        // barriers, queued copies or matrix fragments leak into the next CTA.
        for (std::size_t rank = 0; rank < ctas_.size(); ++rank) {
            auto& cta = ctas_[rank];
            const auto id = cluster_topology_ ? cluster_topology_->grid_cta(*next, rank) : *next;
            auto storage = std::move(cta.warps);
            auto shared = std::move(cta.shared);
            storage.clear();
            cta = CtaState{};
            cta.warps = std::move(storage);
            cta.shared = std::move(shared);
            initialize_cta(cta, static_cast<int>(id), static_cast<int>(rank));
        }
    }
    rr_ = 0;
    std::fill(lane_cursor_.begin(), lane_cursor_.end(), 0);
    return true;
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
    if (!options.memory.constant0.empty() &&
        (options.memory.params || options.memory.constant0.size() != 0x10000u))
        return invalid("constant0 must be a 64 KiB bank supplied without params");
    if (options.memory.params && options.memory.params->size() >
        0x10000u - architecture_info(kernel.architecture).param_base)
        return invalid("parameter bytes exceed constant bank");
    if (options.memory.arrays) {
        for (const auto& [handle, view] : *options.memory.arrays)
            if (auto error = view.validation_error(); !error.empty())
                return invalid("array " + std::to_string(handle) + ": " + error);
    }
    if (shared_window(kernel, options.memory) > UINT32_MAX)
        return invalid("shared memory window exceeds 32-bit address space");
    if (options.memory.local_size > kWindowBytes ||
        window::LocalFrame::required(kernel.meta) > kStackPointer)
        return invalid("local memory exceeds 24-bit address space");
    if (options.worker_count < 0 || options.worker_count > 256)
        return invalid("invalid worker count");
    unsigned workers = options.worker_count;
    if (!workers)
        workers = options.mode == ExecutionMode::kFast
                    ? std::clamp(std::thread::hardware_concurrency(), 1u, 256u) : 1u;
    unsigned clusters = static_cast<unsigned>(blocks);
    if (env.cluster != std::array<std::uint32_t, 3>{1,1,1}) {
        auto topo = ClusterTopology::build(env.cluster, env.grid[0], env.grid[1],
                                           env.grid[2], kernel.architecture);
        if (topo.failed()) return invalid(topo.take_error().describe());
        clusters /= topo.value().cluster_size();
        // Remote releases and completions need the original issue stream.
        if (options.model.race != RaceMode::kOff || options.report_trace) workers = 1;
    }
    workers = std::min(workers, clusters);
    // A cooperative block may spin until every other CTA reaches grid.sync().
    // Keep the complete grid visible to the fair warp scheduler.
    const bool ordered_exchange = blocks > 1 &&
        (options.model.race == RaceMode::kReport || options.mode == ExecutionMode::kMechanism) &&
        scoped_exchange(kernel);
    if (env.cooperative_grid || options.mode == ExecutionMode::kMechanism || ordered_exchange)
        workers = 1;
    if (workers == 1) {
        launch::PendingCtas queue(clusters, 1);
        Interpreter it(kernel, env, options.instruction_limit, options, nullptr, 0, 1,
                       nullptr, nullptr, recycle_ctas(env, options) ? &queue : nullptr);
        it.report_trace_ = options.report_trace;
        const auto program = fast::Program::build(kernel, options);
        Result r = it.run_owned(program.get());
        replay_race_log(it.race_detector_.get(), it.race_log_, ordered_exchange);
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

// Each worker owns its active CTAs. Summary workers draw new CTAs from
// one launch queue. All workers share one global buffer via MemoryService.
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

    std::vector<Result> results(nworkers);
    std::vector<std::vector<RaceEvent>> worker_logs(nworkers);
    std::vector<std::vector<L2RequestDescriptor>> worker_l2_logs(nworkers);
    const auto program = fast::Program::build(kernel, options);
    launch::InstructionBudget budget(options.instruction_limit);
    const auto blocks = env.grid[0] * env.grid[1] * env.grid[2];
    const auto cluster_size = env.cluster[0] * env.cluster[1] * env.cluster[2];
    launch::PendingCtas queue(blocks / cluster_size, nworkers);
    auto* pending = recycle_ctas(env, options) ? &queue : nullptr;
    launch::run_workers(nworkers, [&](int w) {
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
                results[w] = std::move(r);
                return;
            }
        }
        Interpreter it(kernel, env, options.instruction_limit, options,
                       memory.get(), w, nworkers, shared_detector.get(),
                       shared_l2.get(), pending);
        it.report_trace_ = options.report_trace;
        results[w] = it.run_owned(program.get(), &budget);
        worker_logs[w] = std::move(it.race_log_);
        worker_l2_logs[w] = std::move(it.l2_log_);
    });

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
    Result* winning = nullptr;
    std::size_t retained = 0;
    for (auto& wr : results) {
        retained += wr.ctas.size();
        if (!wr.fault) continue;
        // Prefer a real execution fault to a worker that ran out of issues.
        auto key = [](const Result& r) {
            return std::tuple{r.limit_reached, r.fault->cta().value_or(0),
                              r.dynamic_instructions};
        };
        if (!winning || key(wr) < key(*winning)) winning = &wr;
    }
    if (winning) {
        merged.fault = std::move(winning->fault);
        merged.limit_reached = winning->limit_reached;
    }
    // Account for every committed issue and snapshot, even on a fault.
    // Cluster ranks need not be contiguous grid IDs. A temporary pointer
    // table restores grid order without sorting large register files.
    merged.ctas.reserve(retained);
    if (retained && cluster_size > 1) {
        std::vector<CtaState*> ordered(blocks);
        for (auto& wr : results)
            for (auto& cta : wr.ctas) ordered.at(cta.cta_id) = &cta;
        for (auto* cta : ordered)
            if (cta) merged.ctas.emplace_back(std::move(*cta));
    } else {
        for (std::size_t i = 0; merged.ctas.size() < retained; ++i)
            for (auto& wr : results)
                if (i < wr.ctas.size()) merged.ctas.emplace_back(std::move(wr.ctas[i]));
    }
    for (auto& wr : results) {
        merged.dynamic_instructions += wr.dynamic_instructions;
        for (auto& line : wr.trace) merged.trace.push_back(std::move(line));
        for (auto& ev : wr.memory_events) {
            merged.memory_events.push_back(std::move(ev));
        }
        // Phase 10 hotspot profile (opt-in): every worker profiled its own CTA
        // subset; summing the per-PC counts yields the launch-wide profile.
        if (options.collect_hotspots) {
            for (auto& [pc, n] : wr.pc_hotspots) {
                merged.pc_hotspots[pc] += n;
            }
        }
    }
    merged.race_reports = std::move(race_reports);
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
        merged.fast_stats.fast_fp_ops += wr.fast_stats.fast_fp_ops;
        merged.fast_stats.simd_instructions += wr.fast_stats.simd_instructions;
        merged.fast_stats.coalesced_instructions += wr.fast_stats.coalesced_instructions;
        merged.fast_stats.broadcast_instructions += wr.fast_stats.broadcast_instructions;
        merged.fast_stats.jit_instructions += wr.fast_stats.jit_instructions;
        merged.fast_stats.precise_fallback_ops +=
            wr.fast_stats.precise_fallback_ops;
        merged.fast_stats.ignored_modifier_ops +=
            wr.fast_stats.ignored_modifier_ops;
        merged.fast_stats.any_fast_fp =
            merged.fast_stats.any_fast_fp || wr.fast_stats.any_fast_fp;
    }
    merged.approximate = options.mode == ExecutionMode::kFast &&
                         merged.fast_stats.any_fast_fp;
    return merged;
}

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
    const auto* registers_only = pending_ctas_ && !cluster_topology_ ? program : nullptr;
    const bool throughput = fast_mode() && !report_trace_ &&
        options_.model.race == RaceMode::kOff &&
        options_.model.l1tex == L1TexMode::kOff && options_.model.l2 == L2Mode::kOff;
    const auto broadcast = registers_only && !ctas_.empty() ?
        fast::CtaBroadcast::lower(kernel_, env_, options_) : std::nullopt;
    auto run_fresh_ctas = [&] {
        if (!broadcast) return;
        auto& current = ctas_.front();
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
            current.cta_id = static_cast<int>(*next);
        }
        // A short budget or a declined transfer needs ordinary execution,
        // including the exact faulting warp, PC and lane.
        for (auto& w : current.warps) w.cta_id = current.cta_id;
    };
    run_fresh_ctas();
    for (;;) {
        const bool runnable = throughput ? next_fast_group(&cta, &warp, &pc, &mask)
                                         : next_group(&cta, &warp, &pc, &mask);
        if (!runnable) {
            if (refill_cta(registers_only)) {
                registers_only = cluster_topology_ ? nullptr : program;
                run_fresh_ctas();
                continue;
            }
            break;
        }
        const auto available = credit.available();
        if (!available) {
            r.fault = Fault(FaultKind::kInstructionLimit,
                            "dynamic instruction limit " + std::to_string(limit_) + " reached");
            r.limit_reached = true;
            break;
        }
        // An issue's req mask can retire LDGDEPBAR groups even on a
        // pure ALU instruction. The scalar dispatcher owns that state.
        if (program && ctas_[cta].async_groups.empty()) {
            auto issued = program->execute(ctas_[cta].warps[warp], pc, mask, available,
                                           fast_stats_, memory_.get(), &env_, &ctas_[cta]);
            if (!issued && !cluster_topology_ && program->execute_shared(ctas_[cta], warp, pc, mask)) {
                // A separate scheduling turn preserves inter-warp order.
                // Neither shared bytes nor LDS destinations may survive reuse.
                registers_only = nullptr;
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
        auto st = execute_group(cta, warp, pc, mask, &r.fault);
        if (st.failed()) {
            if (!r.fault)
                r.fault = Fault(FaultKind::kInternal, st.error().message(), st.error());
            break;
        }
        // On a fresh, unclustered CTA these control operations can only
        // change the warp reconvergence stack, lane status, PC and RPC.
        // Any other scalar issue, including a declined memory access,
        // forces full reconstruction before the next CTA.
        if (registers_only) {
            switch (kernel_.predecoded[pc / 16].inst->mnemonic) {
                case isa::Mnemonic::kBSSY:
                case isa::Mnemonic::kBSYNC:
                case isa::Mnemonic::kEXIT: break;
                default: registers_only = nullptr; break;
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
