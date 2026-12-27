// Validate launch parameters, select workers and merge their results.
#include "host_workers.hpp"
#include "launch_support.hpp"
#include "windows.hpp"

#include <algorithm>
#include <thread>
#include <tuple>

#include <semu/decoder/decoded_access.hpp>

namespace semu {
namespace {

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

}  // namespace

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
    // Pin rounding once per fast run, including the caller's own worker.
    std::optional<FenvGuard> guard;
    if (options.mode == ExecutionMode::kFast) {
        guard.emplace();
        if (!guard->arm()) {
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
    if (launch::shared_window(kernel, options.memory) > UINT32_MAX)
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
        // L1 and L2 each issue IDs from zero.
        normalize_memory_event_ids(r.memory_events);
        return r;
    }
    auto parallel = options;
    parallel.worker_count = static_cast<int>(workers);
    auto result = run_result_parallel(kernel, env, parallel);
    result.workers = workers;
    return result;
}

// Snapshot workers retain a fixed subset. Summary workers draw from one queue.
InterpreterResult Interpreter::run_result_parallel(
    const Kernel& kernel, const LaunchEnv& env, const RunOptions& options) {
    const int nworkers = options.worker_count;
    auto memory = launch::make_memory(kernel, env, options);
    // Workers buffer events. One shared detector replays the merged log.
    auto shared_detector = std::make_shared<RaceDetector>();
    shared_detector->set_enabled(options.model.race == RaceMode::kReport);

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
        // The host floating-point environment is thread-local.
        std::optional<FenvGuard> wguard;
        if (options.mode == ExecutionMode::kFast) {
            wguard.emplace();
            if (!wguard->arm()) {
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

    // A CTA has one owner, so (CTA, ordinal) identifies a unique issue.
    std::vector<RaceEvent> merged_log;
    for (auto& l : worker_logs) {
        merged_log.insert(merged_log.end(), l.begin(), l.end());
    }
    replay_race_log(shared_detector.get(), merged_log);
    std::vector<RaceReport> race_reports = shared_detector->reports();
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
        if (options.collect_hotspots) {
            for (auto& [pc, n] : wr.pc_hotspots) {
                merged.pc_hotspots[pc] += n;
            }
        }
    }
    merged.race_reports = std::move(race_reports);
    // Replay L2 traffic in simulated order, independent of host scheduling.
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
    // Remap worker-local IDs and parent references into the launch stream.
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

}  // namespace semu
