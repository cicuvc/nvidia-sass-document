#pragma once

#include <cstdint>
#include <functional>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <vector>

#include <semu/core/architecture.hpp>
#include <semu/core/fault.hpp>

namespace semu {

class DecodedInstruction;
struct AtomicOperation;
struct CtaState;
struct LaneByteRange;
struct WarpState;

// Timing is expressed in simulated SM clocks. These are estimates, including
// those derived from a measured forwarding floor. They are independent of the
// memory profiler's request ids and trace-only issue ticks.
enum class HazardPolicy {
    kReport,  // retain precise architectural values, record unsafe accesses
    kTrap,    // stop before executing an unsafe instruction
    kStale,   // write registers in completion order, exposing early reads
};

enum class GroupScheduling {
    kTarget,       // currently run-to-yield on SM90, SM100 and SM120
    kRoundRobin,   // compare all divergent PCs at every issue
    kRunToYield,   // keep the current PC group until an explicit handoff
};

enum class HazardKind {
    kRaw, kWar, kWaw, kScoreboardOverflow, kInvalidScoreboard,
};

enum class RegisterFile {
    kGpr, kUniform, kPredicate, kUniformPredicate, kScoreboard, kShared, kTensorMemory,
    kLocalBase, kGmmaScoreboard,
};

enum class TmemAccess {
    kLoad, kStore, kInput, kAccumulator, kResult, kCopy, kShift, kScale,
};

struct MechanismHazard {
    HazardKind kind{};
    RegisterFile file{};
    std::uint32_t index = 0;
    std::uint32_t sm = 0;
    std::uint32_t cta = 0;
    std::uint32_t warp = 0;
    std::uint32_t mask = 0;
    std::uint64_t source_pc = 0;
    std::uint64_t pc = 0;
    std::uint64_t cycle = 0;
    std::uint64_t ready = 0;
    int scoreboard = 7;  // relevant producer claim, 7 if unclaimed

    std::string describe() const;
};

// Fetches use virtual 128-byte instruction lines. A sequential issue from
// a warp's current line does not consult the target store or the ICC.
enum class InstructionSource { kSequential, kTarget, kIcc, kMiss };

struct InstructionFetchReport {
    std::uint32_t sets = 0;
    std::uint32_t ways = 16;
    std::uint32_t line_bytes = 128;
    std::uint32_t sms_per_cache = 1;
    std::uint64_t sequential = 0;
    std::uint64_t target_probes = 0;
    std::uint64_t target_hits = 0;
    std::uint64_t hits = 0;
    std::uint64_t misses = 0;
    std::uint64_t evictions = 0;
    std::uint64_t invalidations = 0;
    std::uint64_t wait_cycles = 0;
};

struct MechanismIssue {
    std::uint32_t sm = 0;
    std::uint32_t subcore = 0;
    std::uint32_t cta = 0;
    std::uint32_t warp = 0;
    std::uint32_t mask = 0;
    std::uint64_t pc = 0;
    std::uint64_t cycle = 0;
    std::uint64_t read_release = 0;
    std::uint64_t completion = 0;
    std::uint64_t scoreboard_wait = 0;
    std::uint64_t pipe_wait = 0;
    InstructionSource fetch = InstructionSource::kSequential;
    std::uint64_t fetch_wait = 0;
    std::uint64_t barrier_wait = 0;  // named CTA barrier, separate from req waits
};

struct MechanismReport {
    std::uint64_t issued = 0;
    std::uint64_t cycles = 0;
    std::uint64_t scoreboard_wait_cycles = 0;
    std::uint64_t pipe_wait_cycles = 0;
    std::uint64_t barrier_wait_cycles = 0;
    std::uint64_t missed_waits = 0;
    std::uint64_t hazard_count = 0;
    std::vector<MechanismHazard> hazards;
    std::vector<MechanismIssue> issues;
    InstructionFetchReport instruction_cache;

    std::string to_json() const;
};

struct MechanismTiming {
    std::uint32_t read_latency = 0;
    std::uint32_t result_latency = 1;
    std::uint32_t issue_interval = 1;
    // Per-warp pending returns shared by participating instructions.
    // Zero bypasses the window, independent of the destination scoreboard.
    std::uint32_t return_credits = 0;
};

// A replaceable, deterministic timing source. Queries may be repeated when
// two warps compete for the same slot. It must be free of side effects.
class IMechanismTiming {
public:
    virtual ~IMechanismTiming() = default;
    virtual MechanismTiming timing(Architecture architecture,
                                   const DecodedInstruction& instruction,
                                   MechanismTiming defaults) const = 0;
};

struct MechanismOptions {
    HazardPolicy policy = HazardPolicy::kReport;
    std::uint64_t max_hazards = 1024;  // cap details only, counters keep going
    bool capture_issues = false;
    std::uint64_t max_issues = 65536;
    std::shared_ptr<const IMechanismTiming> timing;
    std::uint32_t clock_khz = 1000000;  // nominal 1 GHz for NANOSLEEP
    GroupScheduling group_schedule = GroupScheduling::kTarget;
    // Default to observing fetches without injecting an uncalibrated
    // miss penalty. Nonzero values model a fill starting at warp readiness.
    std::uint32_t icache_miss_cycles = 0;
    // Optional skew for reproducible races on an unchanged cubin. Extra
    // return latency applies to every LDG of this CTA-local warp.
    struct LoadDelay {
        std::uint32_t cta;
        std::uint32_t warp;
        std::uint32_t cycles;
    };
    std::vector<LoadDelay> ldg_delays;
};

// One deterministic, event-driven timeline per launch, shared by all SMs.
// The interpreter retains ownership of the architectural state. The model
// delays register and shared writes in kStale. Async barrier readiness is
// timed in every mechanism policy, so polling and data readiness agree.
class Mechanism {
public:
    Mechanism(Architecture architecture, const MechanismOptions& options);
    Mechanism(Architecture architecture, const MechanismOptions& options,
              std::uint64_t code_base);
    ~Mechanism();
    Mechanism(const Mechanism&) = delete;
    Mechanism& operator=(const Mechanism&) = delete;

    // Select the lowest ready cycle among runnable groups. A preview
    // must not consume waits or write back pending state. UINT64_MAX
    // denotes a pending CTA barrier without a known release cycle.
    std::uint64_t ready_cycle(const WarpState& warp, std::uint32_t sm,
                              std::uint64_t warp_linear_id,
                              const DecodedInstruction& inst,
                              std::uint32_t group_mask = 0xffffffffu) const;
    std::uint32_t runnable_mask(const WarpState& warp, std::uint32_t group_mask,
                                std::uint64_t cycle) const;
    // On divergence, intersect the returned mask with each PC's lanes
    // to decide which PC groups may compete for this warp's next issue.
    std::uint32_t preferred_lanes(const WarpState& warp, std::uint32_t active) const;
    bool yielded(const WarpState& warp, std::uint32_t group_mask) const;
    // A same-subcore peer can win a tie at the next slot. This preference
    // never delays a ready warp or overrides an explicit YIELD.
    std::optional<std::uint64_t> preferred_peer(std::uint32_t sm, std::uint64_t linear,
                                                 std::uint64_t cycle) const;
    // Called by the instruction body. Zero duration still hands off once.
    void sleep_lanes(std::uint32_t mask, std::uint32_t ns);
    void yield_lanes(std::uint32_t mask);
    // SM100 and SM120. A blocking arrival may still issue fixed instructions or
    // instructions in the short window before the interlock is visible.
    void begin_named_barrier(bool deferred);
    void release_named_barrier(const WarpState& warp, bool slow_response);
    // Hopper can sample the register-B bands before all four ARRIVEs
    // become visible. The arithmetic still needs a complete warpgroup.
    bool overlap_gmma_arrive(const DecodedInstruction& next) const;
    bool sample_early_bgmma(CtaState& cta, unsigned arrived);
    // A failed TRYWAIT arms the lane for a subsequent NANOSLEEP.SYNCS.
    void watch_phase(std::uint32_t lane, const CtaState& owner,
                     std::uint32_t offset, bool pending);

    // begin() precedes guard evaluation. issue() receives the post-guard mask
    // (including zero) and runs before any PC update. For a trap do not call
    // finish(). Otherwise pair every issue with finish(), including faults.
    void begin(WarpState& warp, std::uint32_t sm, std::uint64_t warp_linear_id,
               std::uint64_t pc, std::uint32_t group_mask,
               const DecodedInstruction& inst);
    // Valid between begin and finish. A one-cycle req can sample before
    // the previous instruction's claims appear. Only unretired claims
    // count here. A single instruction can append at most one FIFO marker.
    unsigned missed_requests() const;
    int missed_group_board() const;  // -1 when all requested markers retired
    std::optional<Fault> issue(WarpState& warp, std::uint32_t exec_mask);
    void finish(WarpState& warp, bool success);

    // A resolved external call has an ABI in addition to its explicit
    // target. Each register mask names R0..R31. Register these accesses
    // between issue and the synchronous handler for the given lanes.
    std::optional<Fault> external_gprs(WarpState& warp, std::uint32_t lanes,
                                       std::uint32_t inputs, std::uint32_t outputs);

    // Between issue and finish, supply one resolved footprint for a
    // modeled load. Share the profiler's address capture without issuing
    // profiler events when tracing is disabled.
    bool needs_load_addresses() const;
    void observe_load(std::span<const LaneByteRange> lanes);

    // LDGSTS has already checked the shared destination and read the global
    // bytes. Return true if the normal, immediate shared write must be
    // deferred. Register the footprint in every policy to catch early uses.
    bool stage_async_copy(std::uint64_t offset,
                          std::span<const std::uint32_t> words,
                          std::uint32_t bytes);
    // Bulk transfers can target a remote CTA. Source ranges stay live until
    // the store engine consumes them. Check shared_access before staging.
    bool stage_bulk_copy(const CtaState& target, std::uint64_t offset,
                         std::span<const std::uint32_t> words, std::uint32_t bytes,
                         const AtomicOperation* reduction = nullptr);
    void stage_bulk_source(std::uint64_t offset, std::uint32_t bytes);
    // One checked 16-byte matrix line. Preserve its physical owner and
    // logical tile position for source lifetime estimates, including .2CTA.
    void stage_matrix_source(const CtaState& owner, std::uint32_t address,
                             unsigned row, unsigned first_column);

    // True when an asynchronous completion replaces the immediate notify.
    // The callback runs only for a deferred phase transition. The issuer's
    // release clock is captured separately, at submission.
    using MbarrierCallback = std::function<void(const CtaState&, std::uint32_t)>;
    void set_mbarrier_callback(MbarrierCallback callback);
    bool defer_mbarrier(const CtaState& target, std::uint32_t offset,
                        std::uint32_t arrivals, std::uint64_t bytes,
                        CtaState* data_owner = nullptr);
    std::optional<Fault> reset_mbarrier(CtaState& target, std::uint32_t offset,
                                        std::uint32_t mask);
    void advance_shared(CtaState& cta);
    std::optional<Fault> shared_access(CtaState& cta, std::uint32_t lane,
                                       std::uint64_t offset,
                                       std::uint64_t bytes, bool write, bool atomic = false);
    // Called on resolved local accesses only. An unsettled SETLMEMBASE
    // can select the previous backing for this lane in stale mode.
    std::optional<Fault> local_access(std::uint32_t lane,
                                      std::optional<std::uint64_t>& backing);
    // One logical TMEM transaction, after bounds checks and before mutation.
    // Storage is row-major with 512 words per row. Each address packs the
    // row in the high 16 bits and the column in the low 16 bits.
    std::optional<Fault> tmem_access(CtaState& owner, std::span<std::uint32_t> words,
                                     std::span<const std::uint32_t> addresses, TmemAccess kind);

    std::uint64_t current_cycle() const;
    const MechanismReport& report() const;
    void drain(std::span<CtaState> ctas);
    MechanismReport take_report();

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

}  // namespace semu
