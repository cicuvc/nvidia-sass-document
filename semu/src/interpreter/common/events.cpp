#include <semu/interpreter/interpreter.hpp>
#include <semu/memory/l1tex_model.hpp>

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <numeric>

#include <semu/decoder/decoded_access.hpp>
#include "launch_support.hpp"

namespace semu {
namespace {

// Each CTA has one owner. Its log entries already have increasing ordinals,
// including distinct ordinals for individual lanes. Stable grouping by CTA
// thus gives exactly (CTA, ordinal, lane) order. Index the records in place
// instead of copying or sorting strings, lane sets and access descriptors.
template<class Event, class Visit>
void replay_by_cta(std::span<std::vector<Event>> logs, bool issue_order, Visit visit) {
    std::size_t count = 0;
    std::uint32_t last = 0, highest = 0;
    bool ordered = true;
    if (!issue_order) {
        for (const auto& log : logs) {
            count += log.size();
            for (const auto& ev : log) {
                ordered &= ev.cta >= last;
                last = ev.cta;
                highest = std::max(highest, last);
            }
        }
    }
    if (ordered) {
        for (const auto& log : logs)
            for (const auto& ev : log) visit(ev);
    } else {
        std::vector<std::size_t> offsets(static_cast<std::size_t>(highest) + 1);
        for (const auto& log : logs)
            for (const auto& ev : log) ++offsets[ev.cta];
        std::exclusive_scan(offsets.begin(), offsets.end(), offsets.begin(), std::size_t{0});
        std::vector<const Event*> by_cta(count);
        for (const auto& log : logs)
            for (const auto& ev : log) by_cta[offsets[ev.cta]++] = &ev;
        for (const auto* ev : by_cta) visit(*ev);
    }
    for (auto& log : logs) std::vector<Event>().swap(log);
}

void apply_race_event(RaceDetector& detector, const RaceEvent& ev,
                      std::unique_ptr<GridBarrierClock>& grid) {
    switch (ev.kind) {
        case RaceEvent::kObserve:
        case RaceEvent::kAtomic:
            detector.observe_issued(ev.access, ev.order.write_sb);
            break;
        case RaceEvent::kMbarrier:
            detector.mbarrier(ev.barrier_sync);
            break;
        case RaceEvent::kGridSync:
            if (!grid) grid = std::make_unique<GridBarrierClock>();
            detector.grid_sync(*grid, ev.access, ev.grid_sync);
            break;
        case RaceEvent::kCtaBarrier:
            detector.cta_barrier(ev.cta, ev.sm, ev.warps);
            break;
        case RaceEvent::kFence:
            detector.issue_fence(ev.cta, ev.sm, ev.warp, ev.scope, ev.order.mask,
                                 ev.order.kind, ev.order.waits);
            break;
    }
}

// A noncooperative one-CTA launch has exactly one worker and never issues
// grid.sync. Its issue order already matches replay order. Process events
// as they arrive so persistent kernels don't retain every prior access.
void submit_race_event(const LaunchEnv& env, RaceDetector& detector,
                       std::vector<RaceEvent>& log, RaceEvent&& event) {
    if (!env.cooperative_grid && env.grid == std::array<std::uint32_t, 3>{1, 1, 1}) {
        std::unique_ptr<GridBarrierClock> unused;
        apply_race_event(detector, event, unused);
    } else {
        log.push_back(std::move(event));
    }
}

}  // namespace

void replay_race_logs(RaceDetector& detector, std::span<std::vector<RaceEvent>> logs,
                      bool ordered_exchange) {
    // Remote completions, grid counter polls and fenced flag exchanges
    // must stay between matching releases and acquires. Launch schedules
    // such grids serially so the issue stream is authoritative.
    for (const auto& log : logs) {
        ordered_exchange |= std::any_of(log.begin(), log.end(), [](const auto& ev) {
            return ev.kind == RaceEvent::kGridSync ||
                   (ev.kind == RaceEvent::kMbarrier && ev.cta != ev.barrier_sync.owner) ||
                   ev.access.shared_owner() != ev.access.cta;
        });
    }
    std::unique_ptr<GridBarrierClock> grid;
    replay_by_cta(logs, ordered_exchange, [&](const auto& ev) {
        apply_race_event(detector, ev, grid);
    });
}

// Normalize a merged memory-event stream's ids: the L1 issue events use a
// per-interpreter counter and the L2 engine keeps its own event counter, so
// the two ranges overlap. Renumber every event globally
// (deterministic order preserved) and remap parent references.  Applies to
// BOTH the single-worker and merged parallel streams so event ids are always
// globally unique.
void normalize_memory_event_ids(std::vector<MemoryEvent>& events) {
    if (events.empty()) return;
    // Each source assigns consecutive IDs starting at 0 (L1) or 1 (L2).
    // Keep the most recent mapping when a later source reuses the same ID.
    std::vector<std::uint64_t> remap(events.size() + 1);
    std::uint64_t next_id = 0;
    for (auto& ev : events) {
        if (ev.parent_event_id < remap.size() && remap[ev.parent_event_id])
            ev.parent_event_id = remap[ev.parent_event_id];
        const auto old = ev.event_id;
        ev.event_id = ++next_id;
        remap.at(old) = ev.event_id;
    }
}

void Interpreter::record_memory_event(const WarpState& w,
                                      const DecodedInstruction& inst,
                                      std::uint64_t pc, std::uint32_t mask,
                                      const std::string& request_kind,
                                      std::uint32_t element_width,
                                      AddressSpace space, bool is_write,
                                      const std::vector<LaneByteRange>& lane_ranges,
                                      std::uint32_t committed_mask) {
    if (options_.model.l1tex == L1TexMode::kOff) return;
    const std::uint64_t warp_linear = warp_linear_id(w);
    SubcoreIssueResult ir = issue_on_subcore(l1tex_state_, subcore_mapper_,
                                             warp_linear);
    MemoryEvent ev;
    ev.kind = MemoryEventKind::kL1TexIssue;
    ev.event_id = ir.event_id;
    ev.instruction = executed_;
    ev.sm = sm_of_cta(static_cast<std::uint32_t>(w.cta_id));
    ev.subcore = ir.subcore.id;
    ev.cta = static_cast<std::uint32_t>(w.cta_id);
    ev.warp = static_cast<std::uint32_t>(w.warp_id);
    ev.active_mask = committed_mask != 0 ? committed_mask : mask;
    ev.pc = pc;
    ev.mnemonic = isa::mnemonic_name(inst.mnemonic);
    ev.request_kind = request_kind;
    ev.element_width = element_width;
    ev.issue_tick = ir.issue_tick;
    // No prediction on the ordinary path.
    ev.coupled_l1_to_shared = false;
    ev.prediction = false;
    // Phase 8 refinement: stable variant class + cache-policy contract.  The
    // ordinary LDG/STG/LDS/STS/atomic path always allocates through L1.
    ev.variant_class = isa::variant_class_name(inst.variant_class);
    ev.cache_policy = "default";
    ev.miss_path = "l1-access";
    // Phase 8 backend-neutral raw access stream.
    ev.address_space =
        space == AddressSpace::kShared ? EventAddressSpace::kShared
        : space == AddressSpace::kConstant ? EventAddressSpace::kConstant
        : space == AddressSpace::kLocal ? EventAddressSpace::kLocal
                                        : EventAddressSpace::kGlobal;
    ev.is_write = is_write;
    ev.lane_ranges = lane_ranges;
    memory_events_.push_back(std::move(ev));
}

// Phase 6 Step 2B (Blocker-4): a REAL coupled L1->shared transfer (LDGSTS /
// cp.async) carries the UnifiedV1 prediction.  The interpreter computes the
// per-lane global (goff) and shared (soff) byte offsets, the active mask and
// the element width, calls the estimator, and emits the prediction plus the
// per-token service decomposition.  Trace-only.
void Interpreter::record_coupled_l1_to_shared(const WarpState& w,
                                              const DecodedInstruction& inst,
                                              std::uint64_t pc,
                                              std::uint32_t mask,
                                              const std::uint32_t goff[32],
                                              const std::uint32_t soff[32],
                                              std::uint32_t element_width,
                                              bool prediction_unavailable) {
    if (options_.model.l1tex == L1TexMode::kOff) return;
    const std::uint64_t warp_linear = warp_linear_id(w);
    SubcoreIssueResult ir = issue_on_subcore(l1tex_state_, subcore_mapper_,
                                             warp_linear);
    MemoryEvent ev;
    ev.kind = MemoryEventKind::kL1TexIssue;
    ev.event_id = ir.event_id;
    ev.instruction = executed_;
    ev.sm = sm_of_cta(static_cast<std::uint32_t>(w.cta_id));
    ev.subcore = ir.subcore.id;
    ev.cta = static_cast<std::uint32_t>(w.cta_id);
    ev.warp = static_cast<std::uint32_t>(w.warp_id);
    ev.active_mask = mask;
    ev.pc = pc;
    ev.mnemonic = isa::mnemonic_name(inst.mnemonic);
    ev.request_kind = "coupled";
    ev.element_width = element_width;
    ev.issue_tick = ir.issue_tick;
    ev.coupled_l1_to_shared = true;
    // Phase 8 refinement: the LDGSTS cache-policy contract.  The `loc` typed
    // member (LOC enum) discriminates LOC@ACCESS (default, L1 allocate) from
    // LOC@BYPASS (the .cg / L1-bypass path).  The estimator honors it: "cg"
    // marks the SharedWf / conflict counters unsupported on the profiler path.
    ev.variant_class = isa::variant_class_name(inst.variant_class);

    const bool l1_bypass = shape::slot_value(inst, "loc").value_or(1) == 0;
    ev.cache_policy = l1_bypass ? "cg" : "default";
    ev.miss_path = l1_bypass ? "l1-bypass" : "l1-access";
    // High-2: an address-computation failure (silent-wrap-guard tripped) makes
    // the prediction explicitly unavailable — the estimate covers only the
    // VALID lanes and never fabricates a zero offset for the failed lane.
    ev.prediction = !prediction_unavailable;
    ev.model_version = semu::l1tex::kUnifiedModelVersion;
    // Phase 8: expose the raw per-lane source/dest offsets so the profiler
    // recomputes the extended counters (TWf/Sectors/TagConf/TSetAcc/SharedConf/
    // GlobalConf) without re-execution.
    for (int l = 0; l < 32; ++l) {
        ev.ldgsts_goff.push_back(goff[l]);
        ev.ldgsts_soff.push_back(soff[l]);
    }

    if (ev.prediction) {
        semu::l1tex::UnifiedV1Estimator est;
        semu::l1tex::UnifiedEstimate r = est.estimate(goff, soff,
                                                      static_cast<int>(element_width),
                                                      mask);
        ev.predicted_shared_wf = r.shared_wf;
        for (const auto& ts : r.token_stats) {
            TokenServiceEvent t;
            t.token_id = static_cast<std::uint64_t>(ts.token);
            t.active_lanes = static_cast<std::uint32_t>(ts.lanes);
            t.read_wf = ts.read_wf;
            t.write_wf = ts.write_wf;
            t.overlap_wf = ts.overlap_wf;
            t.shared_wf = ts.shared_wf;
            ev.tokens.push_back(t);
        }
    }
    memory_events_.push_back(std::move(ev));
}

// Phase 6 Step 2C: trace-only L2 access for a global byte range.  Workers do
// NOT touch the L2 engine here (High-2): a shared engine's request/completion/
// event ids and same-sector insertion order would depend on host thread
// scheduling (mutex acquisition order).  Instead a stable per-lane request
// DESCRIPTOR is appended to l2_log_ with a per-CTA ordinal; after all workers
// join, run_result_parallel sorts the merged descriptors by (cta, ordinal,
// lane) and drives a single-threaded launch-level engine to assign ids and the
// seed schedule.  Never changes functional values.
void Interpreter::record_l2_access(const WarpState& w,
                                   const DecodedInstruction& inst,
                                   std::uint64_t pc, std::uint32_t mask,
                                   const std::string& request_kind,
                                   AddressSpace space, std::uint64_t addr,
                                   std::uint64_t len, std::uint32_t lane) {
    (void)mask;
    if (!l2_engine_enabled_ || !l2_engine_ ||
        space != AddressSpace::kGlobal) {
        return;
    }
    const std::uint32_t cta = static_cast<std::uint32_t>(w.cta_id);
    L2RequestDescriptor d;
    d.cta = cta;
    d.sm = sm_of_cta(cta);
    d.subcore = subcore_mapper_.map(warp_linear_id(w)).id;
    d.warp = static_cast<std::uint32_t>(w.warp_id);
    d.lane = lane;
    d.ordinal = l2_ordinal_[cta]++;
    d.pc = pc;
    d.mnemonic = isa::mnemonic_name(inst.mnemonic);
    d.request_kind = request_kind;
    d.addr = addr;
    d.len = len;
    l2_log_.push_back(std::move(d));
}

// Reuse the launch event vector for the whole stream. Workers only
// record descriptors until this point, so the L2 event queue starts empty.
void replay_l2_logs(L2EventEngine& engine, std::span<std::vector<L2RequestDescriptor>> logs,
                    std::vector<MemoryEvent>& events) {
    std::size_t count = 0;
    for (const auto& log : logs) count += log.size();
    if (!count) return;
    engine.events().swap(events);
    // Every nonempty access produces at least a request and a completion.
    engine.events().reserve(engine.events().size() + 2 * count);
    replay_by_cta(logs, false, [&](const auto& d) {
        engine.issue_global(d.sm, d.subcore, d.cta, d.warp, d.pc, d.ordinal,
                            0, d.mnemonic, d.request_kind, d.addr, d.len);
    });
    engine.drain_completions();
    engine.events().swap(events);
}

void Interpreter::flush_l2_events() {
    if (!l2_engine_ || l2_engine_shared_) return;
    replay_l2_logs(*l2_engine_, {&l2_log_, 1}, memory_events_);
}

// Phase 6 Step 2D: record a shared/global access in the race detector.
// Trace-only: never changes functional values, scoreboard, atomic
// linearization or happens-before edges. Replay associates each strong
// load with the scoreboard written at issue.
void Interpreter::record_race_access(const WarpState& w,
                                     const DecodedInstruction& inst,
                                     std::uint64_t pc, std::uint32_t lane,
                                     AddressSpace space, std::uint64_t addr,
                                     std::uint64_t len, bool is_write,
                                     bool is_atomic,
                                     const std::string& mem_order,
                                     const std::string& scope,
                                     const CtaState* shared_owner) {
    if (!race_detector_ || !race_detector_->enabled()) return;
    RaceAccess a;
    a.instruction = executed_;
    a.pc = pc;
    a.mnemonic = isa::mnemonic_name(inst.mnemonic);
    a.space = space;
    a.cta = static_cast<std::uint32_t>(w.cta_id);
    a.sm = sm_of_cta(static_cast<std::uint32_t>(w.cta_id));
    a.warp = static_cast<std::uint32_t>(w.warp_id);
    a.lane = lane;
    a.byte_begin = addr;
    a.byte_end = addr + len;
    a.is_write = is_write;
    a.is_atomic = is_atomic;
    a.atomic_op = is_atomic ? isa::mnemonic_name(inst.mnemonic) : "";
    a.mem_order = mem_order;
    a.scope = scope;
    a.order_scope_ok = classify_order_scope(mem_order, scope);
    if (shared_owner && space == AddressSpace::kShared)
        a.set_shared_owner(shared_owner->cta_id);
    if (space == AddressSpace::kGlobal && memory_) {
        a.alloc_id = memory_->global_allocation_id();
        a.generation = 0;
    }
    RaceEvent ev;
    ev.kind = is_atomic ? RaceEvent::kAtomic : RaceEvent::kObserve;
    ev.order = {0, static_cast<unsigned>(inst.schedule.dst_wr_sb), 0, RaceFence::kMembar};
    // Keep arithmetic-only req traffic out of the replay log. The mask
    // filters candidates only. Replay checks actual publication and scope.
    if (race_release_seen_ && ev.order.write_sb < 6 && (!is_write || is_atomic) &&
        (a.mnemonic == "LDS" || scope == "sm" || scope == "cta" || scope == "nosco"))
        w.race_local_reads |= static_cast<std::uint8_t>(1u << ev.order.write_sb);
    if (env_.cooperative_grid && space == AddressSpace::kGlobal &&
        addr == kGridBarrierWindow + 4 && len == 4 && lane < kLanesPerWarp) {
        // CUDA's grid.sync protocol uses a launch-private u32 sign counter.
        // Read the committed Rd after load_store completed the memory operation.
        using enum isa::Mnemonic;
        const bool arrive = is_atomic && (inst.mnemonic == kATOM || inst.mnemonic == kATOMG) &&
                            shape::slot_value(inst, "op") == 0;
        const bool poll = !is_write && (inst.mnemonic == kLD || inst.mnemonic == kLDG);
        const auto rd = shape::op_value(inst, "Rd").value_or(255);
        if ((arrive || poll) && rd >= 0 && rd < 255 &&
            shape::slot_value(inst, "sem") == 2 && shape::slot_value(inst, "sco") == 4) {
            ev.kind = RaceEvent::kGridSync;
            ev.grid_sync = {w.threads[lane].gpr[rd], env_.grid[0] * env_.grid[1] * env_.grid[2]};
        }
    }
    ev.cta = a.cta;
    ev.sm = a.sm;
    ev.ordinal = race_ordinal_[a.cta]++;
    ev.access = std::move(a);
    submit_race_event(env_, *race_detector_, race_log_, std::move(ev));
}

// Phase 7: capture one committed lane memory access for the current debug
// step (no-op unless a step_group is running with debug capture on).  Calls
// sit at exactly the same commit points as record_race_access, so the
// debugger's memory events match the real effects (faulting accesses never
// appear).
void Interpreter::record_debug_access(const WarpState& w, std::uint32_t lane,
                                      AddressSpace space, std::uint64_t addr,
                                      std::uint64_t len, bool is_write,
                                      bool is_atomic) {
    (void)w;
    if (!debug_capture_) return;
    StepMemAccess a;
    a.lane = lane;
    a.space = space;
    a.address = addr;
    a.width = len;
    a.write = is_write;
    a.atomic = is_atomic;
    debug_step_accesses_.push_back(std::move(a));
}

void Interpreter::record_fence(const WarpState& w, std::uint32_t mask, const char* scope,
                               RaceFence kind, unsigned waits) {
    if (!race_detector_ || !race_detector_->enabled()) return;
    if ((kind == RaceFence::kLocalWait || kind == RaceFence::kInvalidate) && mechanism_) {
        waits &= ~mechanism_->missed_requests();
        if (!waits) return;
    }
    if (kind == RaceFence::kMembar) race_release_seen_ = true;
    if (kind == RaceFence::kLocalWait) {
        waits &= w.race_local_reads;
        if (!waits) return;
        if (mask == w.active_lanes)
            w.race_local_reads &= static_cast<std::uint8_t>(~waits);
    }
    RaceEvent ev;
    ev.kind = RaceEvent::kFence;
    ev.cta = static_cast<std::uint32_t>(w.cta_id);
    ev.sm = sm_of_cta(ev.cta);
    ev.ordinal = race_ordinal_[ev.cta]++;
    ev.warp = static_cast<std::uint32_t>(w.warp_id);
    ev.scope = scope;
    ev.order = {mask, 7, waits, kind};
    submit_race_event(env_, *race_detector_, race_log_, std::move(ev));
}

void Interpreter::record_mbarrier(const WarpState& w, std::uint32_t mask,
                                  const CtaState& owner, std::uint32_t offset,
                                  MbarrierSync::Kind kind, bool completed) {
    if (!race_detector_ || !race_detector_->enabled()) return;
    RaceEvent event;
    event.kind = RaceEvent::kMbarrier;
    event.cta = static_cast<std::uint32_t>(w.cta_id);
    event.sm = sm_of_cta(event.cta);
    event.ordinal = race_ordinal_[event.cta]++;
    event.barrier_sync = {kind, static_cast<std::uint32_t>(owner.cta_id), offset, event.sm,
                          event.cta, static_cast<std::uint32_t>(w.warp_id), mask, completed};
    submit_race_event(env_, *race_detector_, race_log_, std::move(event));
}

}  // namespace semu
