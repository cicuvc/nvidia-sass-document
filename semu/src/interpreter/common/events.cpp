#include <semu/interpreter/interpreter.hpp>
#include <semu/memory/l1tex_model.hpp>

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdio>
#include <cstring>

#include <semu/decoder/shape_in.hpp>
#include "shared.hpp"

namespace semu {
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

    std::uint64_t loc = 1;
    if (inst.variant_class == isa::VariantClass::kldgsts__desc_RRU) {
        // LDGSTS6 split: 0 = RUR, 1 = RR32U/RR64U (same `loc` member).
        loc = (inst.variant_class == isa::VariantClass::kldgsts__RUR ||
               inst.variant_class == isa::VariantClass::kldgsts_no_ra__RUR)
                  ? static_cast<std::uint64_t>(
                        static_cast<const shape::DecodedLDGSTS6_0*>(&inst)->loc)
                  : static_cast<std::uint64_t>(
                        static_cast<const shape::DecodedLDGSTS6_1*>(&inst)->loc);
    } else if (inst.variant_class == isa::VariantClass::kldgsts_memdesc_) {
        loc = static_cast<std::uint64_t>(
            static_cast<const shape::DecodedLDGSTS8*>(&inst)->loc);
    } else {  // LDGSTS6 (RUR/RR32U/RR64U/no-ra)
        loc = (inst.variant_class == isa::VariantClass::kldgsts__RUR ||
               inst.variant_class == isa::VariantClass::kldgsts_no_ra__RUR)
                  ? static_cast<std::uint64_t>(
                        static_cast<const shape::DecodedLDGSTS6_0*>(&inst)->loc)
                  : static_cast<std::uint64_t>(
                        static_cast<const shape::DecodedLDGSTS6_1*>(&inst)->loc);
    }
    const bool l1_bypass = loc == 0;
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

// Append any pending L2 events (requests + completions) to memory_events_
// (trace-only).  A worker on a SHARED engine does not drain (that would
// consume other workers' in-flight requests); the launch drains once after
// all workers join.  For an OWNED engine (single worker) the buffered
// descriptors are sorted and replayed through the engine first, so the trace
// is identical to the parallel path's deterministic (cta, ordinal, lane)
// order.
void Interpreter::flush_l2_events() {
    if (!l2_engine_ || l2_engine_shared_) return;
    std::sort(l2_log_.begin(), l2_log_.end(),
              [](const L2RequestDescriptor& a, const L2RequestDescriptor& b) {
                  if (a.cta != b.cta) return a.cta < b.cta;
                  if (a.ordinal != b.ordinal) return a.ordinal < b.ordinal;
                  return a.lane < b.lane;
              });
    for (const auto& d : l2_log_) {
        l2_engine_->issue_global(d.sm, d.subcore, d.cta, d.warp, d.pc,
                                 d.ordinal, 0, d.mnemonic, d.request_kind,
                                 d.addr, d.len);
    }
    l2_log_.clear();
    l2_engine_->drain_completions();
    for (auto& ev : l2_engine_->events()) {
        memory_events_.push_back(std::move(ev));
    }
    l2_engine_->events().clear();
}

// Phase 6 Step 2D: record a shared/global access in the race detector.
// Trace-only: never changes functional values, scoreboard, atomic
// linearization or happens-before edges.  Atomic accesses are buffered as
// kAtomic events so the replay dispatches them through atomic_rmw (release/
// acquire clock bookkeeping), plain accesses as kObserve.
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
    // Buffer the event; the run result replays the log into the detector in
    // deterministic (cta, ordinal) order (see replay_race_log).
    RaceEvent ev;
    ev.kind = is_atomic ? RaceEvent::kAtomic : RaceEvent::kObserve;
    ev.cta = a.cta;
    ev.sm = a.sm;
    ev.ordinal = race_ordinal_[a.cta]++;
    ev.access = std::move(a);
    race_log_.push_back(std::move(ev));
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
    race_log_.push_back(std::move(event));
}

}  // namespace semu
