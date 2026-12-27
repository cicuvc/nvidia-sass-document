#pragma once

#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <vector>

#include <semu/exec/mechanism.hpp>
#include <semu/memory/array.hpp>
#include <semu/memory/fabric.hpp>

// The kernel selects the GPU target. A launch selects the execution policy.
// All modes consume the same decoded instructions and report the same
// architectural fault types. Fast FP may differ on directed rounding,
// signed zero, NaNs, subnormals, FTZ/FMZ and intermediate precision.

namespace semu {

enum class ExecutionMode {
    kPrecise,  // target FP and tensor arithmetic (default)
    kFast,     // host FP + masked warp execution
    kMechanism,  // precise math + issue/completion model and race detection
};

enum class FastBackend { kScalar, kSimd, kLlvm };

// When to route a single FP leaf operation to the precise helper inside a
// fast run.  The decision is made per lane after its operands are read; it
// never restarts the whole launch.
enum class FastFpFallback {
    kNone,             // never fall back (fastest; for --fast perf measurement)
    kExceptional,      // fall back when an operand / result is NaN/Inf/subnormal
                       // or the instruction requests non-RN / FTZ / FMZ
                       // (suggested library default)
    kStrictModifiers,  // fall back only for non-RN / FTZ / FMZ / exact-NaN
                       // payload needs; ordinary exceptional values stay native
};

// Fast-mode execution counters surfaced on Result.
struct FastExecutionStats {
    std::uint64_t fast_fp_ops = 0;        // FP leaves computed natively
    std::uint64_t precise_fallback_ops = 0;  // routed to the precise helper
    std::uint64_t ignored_modifier_ops = 0;  // RN executed a non-RN / FTZ / FMZ
    bool any_fast_fp = false;             // true once any fast FP leaf ran
    std::uint64_t simd_instructions = 0;  // accelerated warp issues
    std::uint64_t jit_instructions = 0;
    std::uint64_t coalesced_instructions = 0;
    std::uint64_t broadcast_instructions = 0;
};

// Memory buffers are borrowed until run_result returns. For a normal launch,
// supply packed parameters. The loader inserts them at the constant0 offset
// of the target (0x210 on SM90, 0x380 on SM100 and SM120).
struct MemoryConfig {
    std::vector<std::uint8_t>* global = nullptr;  // global buffer backing
    std::vector<std::uint8_t>* params = nullptr;  // kernel params (constant0)
    std::uint64_t shared_size = 0;                // per-CTA shared window
    std::uint64_t local_size = 0;                 // per-warp local window
    FabricEndpoint endpoint{};                   // local (node, device)
    IMemoryFabric* fabric = nullptr;              // optional, borrowed until return
    const ArrayBindings* arrays = nullptr;        // immutable for the duration of the run
    // An alternative to params for runtimes that prepare the complete
    // 64 KiB bank, including driver slots and the parameter payload.
    std::span<const std::uint8_t> constant0{};
    // For callers with a mapped region or a slice of existing storage.
    // Supply either global or global_view. A present, zero-length window
    // faults on every access, just like a pointer to an empty vector.
    std::optional<std::span<std::uint8_t>> global_view{};

    bool has_global() const { return global || global_view.has_value(); }
    std::optional<std::span<std::uint8_t>> global_backing() const {
        if (global) return std::span{*global};
        return global_view;
    }
    bool enabled() const { return has_global() || params || fabric || !constant0.empty(); }
};

// Phase 6 Step 2B: L1TEX performance-estimation mode.  These are TRACE-ONLY
// toggles: they never change functional memory values, scoreboard completion,
// atomic linearization, or happens-before edges.  The UnifiedV1 estimator is
// only applied to explicit coupled L1-read -> shared-write transfers
// (LDGSTS / cp.async); ordinary LDG/STG/LDS/STS/atomic/constant paths never
// feed it.
enum class L1TexMode {
    kOff,             // no estimator events (default)
    kTraceOnly,       // emit model-versioned prediction events; no timing
};

// Phase 6 Step 2C: L2 event mode.  Functional value is always decoupled from
// L2 event scheduling; these toggles only control whether trace events are
// produced.
enum class L2Mode {
    kOff,            // no L2 trace events (default)
    kFunctionalEvents,  // emit L2 request/completion events (trace-only)
};

// Phase 6 Step 2D: data-race detection mode.
enum class RaceMode {
    kOff,     // no shadow allocation, no reports (default)
    kReport,  // detect and report data races (trace-only; no functional effect)
};

// Phase 6 Step 2B memory-model options (separate from a vague `timing=true`).
struct MemoryModelOptions {
    L1TexMode l1tex = L1TexMode::kOff;
    L2Mode l2 = L2Mode::kOff;
    RaceMode race = RaceMode::kOff;
    std::string l1tex_model = "unified-v1";
    std::uint32_t simulated_sm_count = 1;
    std::uint64_t deterministic_seed = 0;
};

// Run configuration for Interpreter::run_result & friends.
struct RunOptions {
    ExecutionMode mode = ExecutionMode::kPrecise;
    FastFpFallback fast_fp_fallback = FastFpFallback::kExceptional;
    std::uint64_t instruction_limit = 1000000;
    bool report_trace = false;
    // Phase 6 memory setup (defaults to compute-only).
    MemoryConfig memory;
    // Zero selects host concurrency in fast mode and one otherwise.
    // Each cluster stays on one worker. Ordered or traced launches can
    // restrict concurrency. Check the result for the effective count.
    int worker_count = 0;
    // Phase 6 Step 2B: performance-estimation mode (trace-only).
    MemoryModelOptions model;

    // Phase 10: collect per-static-instruction dynamic counts (hotspot
    // profile) into Result::pc_hotspots.  OPT-IN: every dynamic dispatch does
    // one extra map increment, so the flag must stay off for throughput
    // measurements (the throughput benchmark runs hotspots in a separate,
    // untimed probe).  Never changes functional results.
    bool collect_hotspots = false;
    FastBackend fast_backend = FastBackend::kSimd;
    MechanismOptions mechanism;
    // Leave false when callers only observe memory, statistics and faults.
    // Independent CTAs can then recycle their private state during execution.
    bool retain_cta_state = true;

    // Fast runs allow approximate arithmetic even if all operations in a
    // particular kernel happen to match the precise result.
    bool approximate() const { return mode == ExecutionMode::kFast; }
};

}  // namespace semu
