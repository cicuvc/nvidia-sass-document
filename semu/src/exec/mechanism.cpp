// Event-driven mechanism mode. There is one outstanding dynamic instruction
// at the interpreter boundary, but many asynchronous operations inside the
// model. No per-cycle loop and no extra execution of an instruction body.
#include <semu/exec/mechanism.hpp>

#include <algorithm>
#include <bit>
#include <cassert>
#include <limits>
#include <memory>
#include <optional>
#include <sstream>
#include <unordered_map>
#include <utility>
#include <vector>

#include <semu/interpreter/interpreter.hpp>

#include "mechanism_state.hpp"
#include "mechanism_shared.hpp"
#include "mechanism_tensor.hpp"

namespace semu {
namespace {

using namespace mechanism_detail;

constexpr unsigned counter_capacity = 63;

// MatrixExecutor writes four warps' accumulator files when the last warp
// reaches the instruction. Keep forwarded sources live for suspended peers
// and capture their actual results only at this rendezvous.
struct GmmaParticipant {
    WarpState* state;
    Warp* timing;
    MechanismIssue event;
    bool commit;
    std::size_t trace_index;
    std::vector<Saved> overlays;
    std::vector<Saved> outputs;
};

std::uint64_t warp_key(const WarpState& w) {
    return (std::uint64_t{static_cast<std::uint32_t>(w.cta_id)} << 32) |
           static_cast<std::uint32_t>(w.warp_id);
}

// The narrow B200 LDTM streams leave five clocks per taken W5
// back edge after service and scoreboard waits. Charge this warp only.
// BRA may test a second predicate inside the control-flow handler,
// so use the resolved PC of every participant, not the guard alone.
void finish_branch(const Dynamic& d, const WarpState& ws) {
    auto& warp = *d.warp;
    const auto& e = d.event;
    if (!e.mask || e.mask != d.group) return;
    for (auto lanes = e.mask; lanes; lanes &= lanes - 1)
        if (ws.threads[std::countr_zero(lanes)].pc >= e.pc) return;
    const auto gap = d.plan->custom_latency ? d.plan->timing.result_latency : 10u;
    warp.next = std::max(warp.next, e.cycle + gap);
}

const char* kind_name(HazardKind kind) {
    switch (kind) {
    case HazardKind::kRaw: return "RAW";
    case HazardKind::kWar: return "WAR";
    case HazardKind::kWaw: return "WAW";
    case HazardKind::kScoreboardOverflow: return "scoreboard_overflow";
    case HazardKind::kInvalidScoreboard: return "invalid_scoreboard";
    }
    return "unknown";
}

const char* file_name(RegisterFile file) {
    switch (file) {
    case RegisterFile::kGpr: return "R";
    case RegisterFile::kUniform: return "UR";
    case RegisterFile::kPredicate: return "P";
    case RegisterFile::kUniformPredicate: return "UP";
    case RegisterFile::kScoreboard: return "SB";
    case RegisterFile::kShared: return "shared+";
    case RegisterFile::kTensorMemory: return "TMEM+";
    case RegisterFile::kLocalBase: return "LMB";
    case RegisterFile::kGmmaScoreboard: return "GMMA_SCOREBOARD";
    }
    return "unknown";
}

}  // namespace

struct Mechanism::Impl {
    Architecture arch;
    MechanismOptions options;
    MechanismReport report;
    InstructionFrontend frontend;
    Cycle now = 0;
    std::unordered_map<std::uint64_t, Warp> warps;
    std::unordered_map<std::uint32_t, Sm> sms;
    SharedPipeline shared;
    std::unique_ptr<TensorPipeline> tensor;
    std::unordered_map<std::uint64_t, std::vector<GmmaParticipant>> groups;
    Dynamic current;

    struct CacheEntry {
        Word128 word;
        Cycle pc;
        isa::Mnemonic mnemonic;
        std::uint32_t shape;
        int guard;
        bool uniform;
        int yield_off;
        Plan plan;
    };
    mutable std::unordered_map<const DecodedInstruction*, CacheEntry> cache;

    Impl(Architecture architecture, const MechanismOptions& config, Cycle code_base)
        : arch(architecture), options(config),
          frontend(arch, code_base, report.instruction_cache), shared(config.policy) {}

    Cycle fetch_ready(const Warp& w, const Fetch& fetch, Cycle earliest) const {
        if (fetch.source != InstructionSource::kMiss || !options.icache_miss_cycles)
            return earliest;
        // Anchor the fill to the warp's prior issue, not to the time of
        // each speculative query. Other runnable warps can hide the delay.
        return std::max(earliest, w.next + options.icache_miss_cycles);
    }

    Cycle resume(const LaneSleep& timer) const {
        if (!timer.owner || timer.deadline <= now) return timer.deadline;
        return shared.resume(*timer.owner, timer.offset, timer.phase, timer.deadline, now);
    }

    Cycle earliest(const Warp& w, Cycle time, Mask mask) const {
        if (!w.sleep || !mask) return time;
        auto first = std::numeric_limits<Cycle>::max();
        for (auto bits = mask; bits; bits &= bits - 1) {
            first = std::min(first, resume((*w.sleep)[std::countr_zero(bits)]));
            if (first <= time) return time;
        }
        return first;
    }

    const Plan& plan_for(const DecodedInstruction& inst) const {
        // Predecoded kernels are immutable. Also tolerate a standalone caller
        // reusing a stack slot for a different decoded instruction.
        auto found = cache.find(&inst);
        if (found != cache.end()) {
            const auto& c = found->second;
            if (c.pc == inst.pc && c.word.lo == inst.word.lo && c.word.hi == inst.word.hi &&
                c.mnemonic == inst.mnemonic && c.shape == inst.shape_variant &&
                c.guard == inst.guard_pred && c.uniform == inst.guard_uniform &&
                c.yield_off == inst.schedule.yield_off)
                return c.plan;
        }
        auto [it, inserted] = cache.insert_or_assign(&inst, CacheEntry{
            inst.word, inst.pc, inst.mnemonic, inst.shape_variant, inst.guard_pred,
            inst.guard_uniform, inst.schedule.yield_off, decode(arch, inst, options)});
        return it->second.plan;
    }

    // CUDA multicast helpers on SM120 run behind a CALL. Register
    // dependencies belong to the CALL. The first transmitted fragment
    // reserves a TMA command shared by all targets in this invocation.
    const MechanismIssue* bulk_event() {
        auto& d = current;
        if (!d.inst) return nullptr;
        if (d.plan->bulk_transfer) return &d.event;
        if (!d.helper_copy) return nullptr;
        auto& transfer = *d.helper_copy;
        if (!transfer.completion) {
            auto& port = d.sm->subcores[transfer.subcore].ports[index(Pipe::kTma)];
            auto& next = d.sm->shared_service[index(Pipe::kTma)];
            const auto start = std::max({transfer.cycle, next, port.available(bulk_credits)});
            next = start + bulk_dispatch;
            port.reserve(transfer.cycle, next, next);
            transfer.read_release = next;
            transfer.completion = start + bulk_latency;
            report.cycles = std::max(report.cycles, transfer.completion);
        }
        return &transfer;
    }

    void record(HazardKind kind, Register reg, Mask overlap, Cycle pc, Cycle ready, int sb) {
        auto& d = current;
        const auto& e = d.event;
        MechanismHazard h{kind, reg.file, reg.index, e.sm, e.cta, e.warp,
                          overlap, pc, e.pc, e.cycle, ready, sb};
        ++report.hazard_count;
        if (report.hazards.size() < options.max_hazards) report.hazards.push_back(h);
        if (options.policy == HazardPolicy::kTrap && !d.trap) d.trap = h;
    }

    std::optional<Fault> fault() const {
        if (!current.trap) return std::nullopt;
        const auto& h = *current.trap;
        const auto& inst = *current.inst;
        return Fault(FaultKind::kIllegalState, h.describe())
            .set_pc(h.pc).set_warp(h.warp).set_cta(h.cta).set_active_mask(h.mask)
            .set_instruction(inst.word).set_mnemonic(isa::mnemonic_name(inst.mnemonic))
            .set_variant(isa::variant_class_name(inst.variant_class));
    }

    void check_accesses(std::span<const Access> accesses) {
        auto& d = current;
        for (const auto& access : accesses) {
            const Mask active = access.lanes &
                                (access.role == Role::kGuard ? d.group : d.event.mask);
            if (!active) continue;
            for (const auto& p : d.warp->active) {
                if (p.access.reg != access.reg) continue;
                if (!access.write()) {
                    if (!p.access.write()) continue;
                    const Mask overlap = active & p.latest;
                    const auto ready = readable(p, *d.plan, access);
                    if (overlap && ready > now)
                        record(HazardKind::kRaw, access.reg, overlap, p.pc, ready, p.sb);
                } else {
                    // Use projected physical writeback, not issue, for WAR
                    // and WAW. Two ordered returns can safely overlap.
                    const auto time = destination_time(*d.plan, access, d.event);
                    const Mask overlap = active & p.lanes;
                    if (const auto gap = predicate_write_gap(p, *d.plan)) {
                        if (overlap && now < p.issued + gap)
                            record(p.access.write() ? HazardKind::kWaw : HazardKind::kWar,
                                   access.reg, overlap, p.pc, p.issued + gap, p.sb);
                        continue;
                    }
                    if (overlap && p.until > time)
                        record(p.access.write() ? HazardKind::kWaw : HazardKind::kWar,
                               access.reg, overlap, p.pc, p.until, p.sb);
                }
            }
        }
    }

    void claim(int sb, Cycle end, ClaimKind kind) {
        if (sb == 7) return;
        const Register board{RegisterFile::kScoreboard, static_cast<unsigned>(sb)};
        if (sb < 0 || sb >= static_cast<int>(boards)) {
            record(HazardKind::kInvalidScoreboard, board, current.group,
                   current.event.pc, now, sb);
            return;
        }
        if (end <= now) return;
        auto& claims = current.warp->counters[sb];
        if (claims.size() >= counter_capacity) {
            record(HazardKind::kScoreboardOverflow, board, current.group,
                   current.event.pc, claims.front().until, sb);
            // Overflow has no defined hardware behavior. Keep tracking
            // outstanding claims in reporting modes so a full wait still
            // covers every return, including the overflowing operation.
        }
        claims.push_back({now, end, kind});
    }

    void remember(WarpState& ws) {
        auto& d = current;
        const auto& control = d.inst->schedule;
        const auto& plan = *d.plan;
        const auto& e = d.event;
        for (const auto& access : d.accesses) {
            const bool vote_input = holds_vote_input(access, plan);
            if ((access.role == Role::kGuard && !vote_input) ||
                (access.role == Role::kSelector && !plan.custom_read)) continue;
            // Sample addresses, descriptors and GB202 FP64 constants
            // before queued GPR collection. For example, libdevice reuses
            // URb/URc directly after DFMA even with redirect requests pending.
            if (!access.write() && access.reg.uniform() && !plan.custom_read && plan.early_uniform &&
                !vote_input) continue;
            auto until = access.write() ? destination_time(plan, access, e) : e.read_release;
            if (vote_input) until = e.cycle + 2;
            // SM90 ptxas can reassign a SULD handle with ULDC.64 at W1.
            // Sample the handle before the texture queue. GPR coordinates
            // and store data still live until the queued read releases.
            // UMMA's accumulate predicate is sampled ahead of tensor
            // service. VOTEU can overwrite it while the SM is busy.
            if (!access.write() && access.reg.uniform() && !plan.custom_read &&
                (plan.collector == Collector::kImage ||
                 (plan.pipe == Pipe::kUmma && access.reg.file == RegisterFile::kUniformPredicate)))
                until = std::min(until, e.cycle + plan.timing.read_latency);
            if (until <= now) continue;
            const auto lanes = lanes_for(access, access.role == Role::kGuard ? d.group : e.mask);
            if (!lanes) continue;
            std::unique_ptr<Values> values;
            if (access.write()) {
                for (auto& old : d.warp->active)
                    if (old.access.write() && old.access.reg == access.reg)
                        old.latest &= ~lanes;
                if (options.policy == HazardPolicy::kStale)
                    values = std::make_unique<Values>(snapshot(ws, access.reg, lanes));
                report.cycles = std::max(report.cycles, until);
            }
            auto multiply = WidePart::kNone;
            if (access.write() && access.reg.file == RegisterFile::kGpr && !plan.custom_latency) {
                if (plan.wide_multiply) multiply = access.word ? WidePart::kHigh : WidePart::kLow;
                if (plan.high_multiply) multiply = WidePart::kHiProduct;
            }
            d.warp->active.push_back({
                access, lanes, lanes, e.pc, now, until,
                access.write() ? control.dst_wr_sb : control.src_rel_sb,
                plan.custom_latency ? Bypass::kNone : plan.bypass,
                multiply, plan.wide_addend_gap, d.inst->variant_class == isa::VariantClass::kmov__RR,
                vote_input, plan.tensor, std::move(values)});
        }
    }

    void finish_participant(GmmaParticipant& peer, const MechanismIssue* final) {
        auto& warp = *peer.timing;
        auto& ws = *peer.state;
        const auto& ev = peer.event;
        if (!final) {
            // Mismatched PCs, an exited peer, or a launch limit aborted the
            // group before arithmetic. No result should retire on drain.
            std::erase_if(warp.active, [&](const Pending& p) { return p.issued == ev.cycle; });
        } else {
            // The next scheduled gap begins when all four warps actually
            // issue the group, including accumulation on that same result.
            warp.next += final->cycle - ev.cycle;
            for (auto& p : warp.active) {
                if (p.issued != ev.cycle) continue;
                p.issued = final->cycle;
                p.until = p.access.write() ? final->completion : final->read_release;
                if (p.values) *p.values = snapshot(ws, p.access.reg, p.lanes);
            }
            for (auto& claims : warp.counters)
                for (auto& claim : claims)
                    if (claim.issued == ev.cycle)
                        claim.until = claim.until == ev.completion ?
                                      final->completion : final->read_release;
            if (peer.commit && !warp.gmma_groups.empty())
                warp.gmma_groups.back() = final->completion;
            warp.read_tail[index(Order::kGmma)] = final->read_release;
            warp.write_tail[index(Order::kGmma)] = final->completion;
            if (peer.trace_index < report.issues.size()) {
                auto& entry = report.issues[peer.trace_index];
                entry.read_release = final->read_release;
                entry.completion = final->completion;
            }
        }
        restore(ws, peer.outputs);
        restore(ws, peer.overlays);
    }

    void finish_gmma(WarpState& ws) {
        auto& d = current;
        const auto key = warp_key(ws) & ~std::uint64_t{3};
        if (!ws.threads[0].active) {
            groups[key].push_back({&ws, d.warp, d.event, d.plan->gmma_commit, report.issues.size(),
                                   std::move(d.overlays), std::move(d.outputs)});
            return;
        }
        auto found = groups.find(key);
        if (found == groups.end()) return;
        for (auto& p : found->second) finish_participant(p, &d.event);
        groups.erase(found);
    }
};

Mechanism::Mechanism(Architecture arch, const MechanismOptions& options)
    : Mechanism(arch, options, 0) {}
Mechanism::Mechanism(Architecture arch, const MechanismOptions& options, Cycle code_base)
    : impl_(std::make_unique<Impl>(arch, options, code_base)) {}
Mechanism::~Mechanism() = default;

Cycle Mechanism::ready_cycle(const WarpState& ws, std::uint32_t sm,
                             std::uint64_t linear, const DecodedInstruction& inst,
                             Mask group) const {
    const auto& m = *impl_;
    const auto& plan = m.plan_for(inst);
    const auto actor = m.warps.find(warp_key(ws));
    const auto device = m.sms.find(sm);
    static const Warp empty_warp;
    static const Sm empty_sm;
    const auto& warp = actor == m.warps.end() ? empty_warp : actor->second;
    const auto& target = device == m.sms.end() ? empty_sm : device->second;
    auto start = m.earliest(warp, m.now, group);
    if (m.options.icache_miss_cycles) {
        const auto fetch = m.frontend.preview(warp.fetch, sm, linear % 4, inst.pc);
        start = m.fetch_ready(warp, fetch, start);
    }
    return schedule(ws, warp, target, linear % 4, plan, m.arch, inst, start).issue;
}

Mask Mechanism::runnable_mask(const WarpState& ws, Mask group, Cycle cycle) const {
    const auto actor = impl_->warps.find(warp_key(ws));
    if (actor == impl_->warps.end() || !actor->second.sleep) return group;
    for (auto bits = group; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        if (impl_->resume((*actor->second.sleep)[lane]) > cycle) group &= ~(1u << lane);
    }
    return group;
}

Mask Mechanism::preferred_lanes(const WarpState& ws, Mask active) const {
    const auto& m = *impl_;
    const auto policy = m.options.group_schedule;
    if (policy == GroupScheduling::kRoundRobin) return active;
    const auto actor = m.warps.find(warp_key(ws));
    if (actor == m.warps.end()) return active;
    const auto& w = actor->second;
    const auto continuing = active & w.previous_group;
    if (!continuing) return active;  // exited or at a blocking rendezvous

    // GB202 spin probes follow the fallthrough group after a predicated
    // split, retaining that group even through an LDG scoreboard stall.
    Mask linear = 0;
    for (auto bits = continuing; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        if (ws.threads[lane].pc == w.fallthrough) linear |= 1u << lane;
    }
    const auto owner = linear ? linear : continuing;
    const auto peers = active & ~owner;
    if (!peers) return owner;
    // Explicit YIELD/NANOSLEEP hand off inside the warp even when a
    // different resident warp takes the next subcore issue slot.
    const auto now = std::max(m.now, w.next);
    const auto resume = m.earliest(w, now, owner);
    const auto alternate = m.earliest(w, now, peers);
    if (alternate < resume || (w.handoff_group && alternate == resume)) return peers;
    return owner;
}

std::optional<std::uint64_t> Mechanism::preferred_peer(std::uint32_t sm,
                                                       std::uint64_t linear, Cycle cycle) const {
    const auto& m = *impl_;
    if (m.arch != Architecture::kSm100 || m.options.group_schedule != GroupScheduling::kTarget ||
        !cycle) return std::nullopt;
    const auto device = m.sms.find(sm);
    if (device == m.sms.end()) return std::nullopt;
    const auto& sc = device->second.subcores[linear % 4];
    if (sc.handoff || sc.continue_at != cycle || sc.continue_warp == linear) return std::nullopt;
    return sc.continue_warp;
}

bool Mechanism::yielded(const WarpState& ws, Mask group) const {
    const auto actor = impl_->warps.find(warp_key(ws));
    return actor != impl_->warps.end() && group && !(group & ~actor->second.yielded);
}

void Mechanism::yield_lanes(Mask mask) {
    auto& d = impl_->current;
    if (!d.inst || !mask) return;
    d.warp->yielded |= mask;
    d.warp->handoff_group = !(d.group & ~d.warp->yielded);
    d.sm->subcores[d.event.subcore].handoff =
        (std::uint64_t{d.event.cta} << 32) | d.event.warp;
}

void Mechanism::begin_named_barrier(bool deferred) {
    auto& m = *impl_;
    m.current.warp->named = {m.now, UINT64_MAX, deferred, !m.current.inst->schedule.yield_off};
}

void Mechanism::release_named_barrier(const WarpState& ws, bool slow_response) {
    auto& m = *impl_;
    auto& wait = m.warps.at(warp_key(ws)).named;
    // Estimate the response after subtracting the helper clock's stall.
    // B200 W8 gives 32 for ARV/POPC and 22 for SYNC. GB202 gives 38
    // (W13 + ARV) and 19 (W5 + SYNC). The actual release stage is unknown.
    const auto slow = m.arch == Architecture::kSm100 ? 24u : 25u;
    wait.release = m.now + (slow_response ? slow : 14u);
}

bool Mechanism::overlap_gmma_arrive(const DecodedInstruction& next) const {
    const auto& d = impl_->current;
    // Only split the rendezvous for the measured straight-line pair.
    // All participants must make the same decision, independent of skew.
    return d.inst && d.plan->gmma_fence && d.inst->schedule.stall < gmma_visibility &&
           next.guard_pred == 7 && !next.guard_not && impl_->plan_for(next).bgmma_sr;
}

bool Mechanism::sample_early_bgmma(CtaState& cta, unsigned arrived) {
    auto& m = *impl_;
    const auto& d = m.current;
    if (!d.inst || m.options.policy != HazardPolicy::kStale || !d.early_bgmma()) return false;
    // Sleeping peers have not passed through begin() at this clock.
    // Retire only completed writes. Already suspended GMMA participants
    // have their forwarded inputs installed until the rendezvous.
    for (unsigned i = 1; i < 4; ++i) {
        if (arrived & (1u << i)) continue;
        auto& peer = cta.warps[d.event.warp + i];
        if (auto it = m.warps.find(warp_key(peer)); it != m.warps.end())
            retire(peer, it->second, m.now);
    }
    return true;
}

void Mechanism::sleep_lanes(Mask mask, std::uint32_t ns) {
    auto& m = *impl_;
    if (!m.current.inst || !mask) return;
    // PTX nanosleep is a hint, capped approximately at one millisecond.
    // Use the requested value deterministically, including a zero handoff.
    const auto duration = std::min<std::uint64_t>(ns, 1000000);
    const auto cycles = (duration * m.options.clock_khz + 999999) / 1000000;
    for (auto bits = mask; bits; bits &= bits - 1) {
        auto& timer = m.current.warp->timer(std::countr_zero(bits));
        if (!m.current.plan->sync_sleep) timer = {};
        timer.deadline = m.now + cycles;
    }
    yield_lanes(mask);
}

void Mechanism::watch_phase(std::uint32_t lane, const CtaState& owner,
                            std::uint32_t offset, bool pending) {
    auto& d = impl_->current;
    if (!d.inst || lane >= kLanesPerWarp || (!pending && !d.warp->sleep)) return;
    auto& timer = d.warp->timer(lane);
    timer = {};
    if (!pending) return;
    if (auto it = owner.mbarriers.find(offset); it != owner.mbarriers.end()) {
        timer.owner = &owner;
        timer.offset = offset;
        timer.phase = it->second.phase;
    }
}

void Mechanism::begin(WarpState& ws, std::uint32_t sm, std::uint64_t linear,
                      std::uint64_t pc, Mask group, const DecodedInstruction& inst) {
    auto& m = *impl_;
    auto& d = m.current;
    assert(!d.inst && "finish previous mechanism issue");
    d.inst = &inst;
    d.local_lanes = 0;
    d.load_queue = nullptr;
    d.tmem_store = false;
    d.tensor_work = false;
    d.helper_copy.reset();
    if (inst.mnemonic == isa::Mnemonic::kSETLMEMBASE)
        d.old_backing = ws.local_backing;
    d.plan = &m.plan_for(inst);
    d.warp = &m.warps[warp_key(ws)];
    d.warp->previous_group = group;
    d.warp->fallthrough = pc + 16;
    d.warp->handoff_group = false;
    d.sm = &m.sms[sm];
    d.group = group;
    d.trap.reset();
    d.overlays.clear();
    d.outputs.clear();
    d.accesses = d.plan->accesses;
    const auto subcore = static_cast<unsigned>(linear % 4);
    auto& sc = d.sm->subcores[subcore];
    if (sc.handoff) {
        m.warps.at(*sc.handoff).yielded = 0;
        sc.handoff.reset();
    }
    d.fetch = m.frontend.preview(d.warp->fetch, sm, subcore, pc);
    const auto start = m.earliest(*d.warp, m.now, group);
    const auto fetched = m.fetch_ready(*d.warp, d.fetch, start);
    const auto slot = schedule(ws, *d.warp, *d.sm, subcore, *d.plan, m.arch, inst, fetched);
    assert(slot.issue != UINT64_MAX);
    m.now = slot.issue;
    auto& wait = d.warp->named;
    if (wait.release) {
        if (m.now >= wait.release) wait = {};
        else wait.previous_end_group = !inst.schedule.yield_off;
    }
    if (m.arch == Architecture::kSm100 && m.options.group_schedule == GroupScheduling::kTarget) {
        // A dense B200 W1 stream can retain the next slot. A blocked
        // successor loses this one-clock preference immediately.
        sc.continue_at = inst.schedule.yield_off && inst.schedule.stall == 1 ? m.now + 1 : 0;
        sc.continue_warp = linear;
    }
    if (d.warp->sleep) {
        for (auto bits = group; bits; bits &= bits - 1) {
            auto& timer = (*d.warp->sleep)[std::countr_zero(bits)];
            if (timer.deadline) timer = {};
        }
    }
    d.missed = slot.missed;
    d.event = {sm, subcore, static_cast<unsigned>(ws.cta_id),
               static_cast<unsigned>(ws.warp_id), 0, pc, slot.issue, 0, 0,
               slot.scoreboard_wait, slot.pipe_wait, d.fetch.source,
               std::max(fetched, d.warp->next) - std::max(start, d.warp->next), slot.barrier_wait};
    retire(ws, *d.warp, m.now);
    d.missed_requests = 0;
    d.missed_group = -1;
    if (d.missed) {
        // Another scoreboard may have delayed this instruction long
        // enough to cover the early sample. Only flags still outstanding
        // at actual issue should inhibit an acquire or FIFO retirement.
        for (unsigned b = 0; b < boards; ++b) {
            if (!(inst.schedule.req_bit_set & (1 << b))) continue;
            for (const auto& claim : d.warp->counters[b]) {
                d.missed_requests |= 1u << b;
                if (claim.kind != ClaimKind::kOrdinary) d.missed_group = static_cast<int>(b);
            }
        }
    }

    // An explicit predicate source can use an earlier tap than the guard of
    // the same instruction. Expose only the guard path until issue().
    if (m.options.policy == HazardPolicy::kStale)
        for (const auto& use : d.accesses)
            if (use.role == Role::kGuard) forward(ws, d, use);
}

unsigned Mechanism::missed_requests() const { return impl_->current.missed_requests; }
int Mechanism::missed_group_board() const { return impl_->current.missed_group; }

std::optional<Fault> Mechanism::issue(WarpState& ws, Mask exec_mask) {
    auto& m = *impl_;
    auto& d = m.current;
    assert(d.inst);
    // DEPBAR and LDGDEPBAR act once per issued group, even with @!PT.
    d.event.mask = (d.plan->depbar || d.plan->commit) ? d.group : (d.group & exec_mask);
    const bool stale = m.options.policy == HazardPolicy::kStale;
    if (stale) {
        restore(ws, d.overlays);
        d.overlays.clear();
        for (const auto& use : d.accesses)
            if (!use.write() && use.role != Role::kGuard) forward(ws, d, use);
    }
    if (d.plan->predicate_mask) select_predicates(ws, d);
    for (const auto& index : d.plan->indexed) {
        const unsigned base = index.ur < kNumUrs ? (ws.ur[index.ur] & 0xffu) : 0;
        for (unsigned n = 0; n < index.words && base + n < 255; ++n) {
            const Access a{{RegisterFile::kGpr, base + n}, index.role, n};
            d.accesses.push_back(a);
            if (stale && !a.write()) forward(ws, d, a);
        }
    }
    d.load_delay = 0;
    if (d.event.mask && d.inst->mnemonic == isa::Mnemonic::kLDG) {
        for (const auto& delay : m.options.ldg_delays)
            if (delay.cta == d.event.cta && delay.warp == d.event.warp)
                d.load_delay = delay.cycles;
    }
    reserve(d, ws);
    // Delaying only the leader prevents a torn B on H100. Account for
    // this read once per warpgroup, even when all B words happen to be ready.
    if (d.early_bgmma()) {
        const auto& fence = d.warp->gmma_fence;
        ++d.missed;
        m.record(HazardKind::kRaw, {RegisterFile::kGmmaScoreboard, d.event.warp / 4},
                 d.event.mask, fence.pc, fence.ready, 7);
    }
    m.check_accesses(d.accesses);

    const auto& sched = d.inst->schedule;
    if (d.plan->carries_scoreboard(d.event.mask)) {
        m.claim(sched.src_rel_sb, d.event.read_release,
                d.plan->bulk_commit ? ClaimKind::kBulkGroup : ClaimKind::kOrdinary);
        m.claim(sched.dst_wr_sb, d.event.completion,
                d.plan->commit ? ClaimKind::kCopyGroup : ClaimKind::kOrdinary);
    }
    if (d.trap) {
        auto fault = m.fault();
        d.inst = nullptr;
        return fault;
    }
    if (m.options.policy == HazardPolicy::kStale && d.event.mask) {
        for (const auto& a : d.accesses) {
            if (!a.write()) continue;
            const auto mask = lanes_for(a, d.event.mask);
            d.outputs.push_back({a.reg, mask, snapshot(ws, a.reg, mask)});
        }
    }
    return std::nullopt;
}

std::optional<Fault> Mechanism::external_gprs(WarpState& ws, Mask lanes,
                                                Mask inputs, Mask outputs) {
    auto& m = *impl_;
    auto& d = m.current;
    assert(d.inst && d.inst->mnemonic == isa::Mnemonic::kCALL);
    d.helper_copy.reset();
    lanes &= d.event.mask;
    if (!lanes) return std::nullopt;
    if (m.arch == Architecture::kSm120 && !outputs) {
        d.helper_copy = d.event;
        d.helper_copy->mask = lanes;
        d.helper_copy->completion = 0;  // lazy admission via bulk_event()
    }
    // A register-indirect call may target a different helper per lane.
    // Track the resolved ABI on this issue only, outside the static plan.
    const auto add = [&](Mask bits, Role role) {
        for (; bits; bits &= bits - 1) {
            const auto r = static_cast<unsigned>(std::countr_zero(bits));
            Access a{{RegisterFile::kGpr, r}, role, 0, 0, lanes};
            auto prior = std::find_if(d.accesses.begin(), d.accesses.end(), [&](const auto& p) {
                return p.reg == a.reg && p.write() == a.write();
            });
            if (prior != d.accesses.end()) {
                a.lanes &= ~prior->lanes;
                if (!a.lanes) continue;  // same GPR as the explicit address
                prior->lanes |= a.lanes;
            } else d.accesses.push_back(a);
            m.check_accesses({&a, 1});
            if (m.options.policy != HazardPolicy::kStale) continue;
            if (a.write())
                d.outputs.push_back({a.reg, a.lanes, snapshot(ws, a.reg, a.lanes)});
            else
                forward(ws, d, a);
        }
    };
    add(inputs, Role::kRead);
    add(outputs, Role::kWrite);
    // The host helper returns synchronously. It cannot be overtaken by
    // the fall-through instruction even if the encoded stall is shorter.
    d.warp->next = std::max(d.warp->next, d.event.completion);
    return m.fault();
}

bool Mechanism::needs_load_addresses() const {
    const auto& d = impl_->current;
    return d.inst && d.load_queue;
}

void Mechanism::observe_load(std::span<const LaneByteRange> lanes) {
    if (!needs_load_addresses()) return;
    auto& d = impl_->current;
    const auto path = d.plan->load_path;
    auto* queue = std::exchange(d.load_queue, nullptr);
    auto& e = d.event;
    const auto work = LoadQueue::work(d.plan->architecture, path, e.mask, lanes);
    if (!work.duration) return;
    const auto end = queue->submit(d.plan->architecture, path, e.cycle, d.load_collected,
                                   e.subcore, work);
    if (work.duration == 1 || d.plan->custom_latency) return;
    // Do not add this operation's waves to an older ordered return.
    // This instruction owns the most recent WR claim, after any RD claim.
    e.completion = std::max({e.completion, end + d.plan->timing.result_latency - 1 + d.load_delay,
                             e.read_release + work.duration - 1 + d.load_delay});
    if (d.plan->ordered != Order::kNone)
        d.warp->write_tail[index(d.plan->ordered)] = e.completion;
    const auto sb = static_cast<unsigned>(d.inst->schedule.dst_wr_sb);
    if (sb < boards) {
        auto& claims = d.warp->counters[sb];
        assert(!claims.empty() && claims.back().issued == e.cycle);
        claims.back().until = e.completion;
    }
}

void Mechanism::finish(WarpState& ws, bool success) {
    auto& m = *impl_;
    auto& d = m.current;
    assert(d.inst);
    if (m.tensor) m.tensor->finish(success);
    m.shared.finish_sources(d.event.pc, success);
    if (d.local_lanes && !d.trap) {
        const auto& local = d.warp->local;
        m.record(HazardKind::kRaw, {RegisterFile::kLocalBase, 0}, d.local_lanes,
                 local.pc, local.until, 7);
    }
    if (success) {
        if (d.event.mask && d.plan->timing.return_credits) {
            auto& pending = d.warp->returns;
            pending.erase(pending.begin(), std::upper_bound(pending.begin(), pending.end(),
                                                           d.event.cycle));
            pending.insert(std::upper_bound(pending.begin(), pending.end(), d.event.completion),
                           d.event.completion);
        }
        if (m.arch == Architecture::kSm100 && d.inst->mnemonic == isa::Mnemonic::kBRA)
            finish_branch(d, ws);
        if (d.tmem_store)
            d.warp->tmem_store = std::max(d.warp->tmem_store, d.event.completion);
        if (d.tensor_work) {
            auto& tail = d.warp->tensor_tail[d.plan->tmem_pair];
            tail = std::max(tail, d.event.completion);
        }
        if (d.event.mask && m.arch == Architecture::kSm120 &&
            d.inst->mnemonic == isa::Mnemonic::kSETLMEMBASE && ws.local_backing != d.old_backing)
            d.warp->local = {d.event.completion, d.event.pc, d.old_backing};
        m.remember(ws);
        if (d.plan->pipe == Pipe::kGmma && d.event.mask == all_lanes) m.finish_gmma(ws);
        auto& report = m.report;
        m.frontend.commit(d.warp->fetch, d.fetch, d.event, *d.inst);
        ++report.issued;
        report.scoreboard_wait_cycles += d.event.scoreboard_wait;
        report.pipe_wait_cycles += d.event.pipe_wait;
        report.barrier_wait_cycles += d.event.barrier_wait;
        report.missed_waits += d.missed;
        report.cycles = std::max(report.cycles, d.event.completion);
        if (m.options.capture_issues && report.issues.size() < m.options.max_issues)
            report.issues.push_back(d.event);
    }
    restore(ws, d.outputs);
    restore(ws, d.overlays);
    d.inst = nullptr;
}

bool Mechanism::stage_async_copy(std::uint64_t offset,
                                 std::span<const std::uint32_t> words,
                                 std::uint32_t bytes) {
    auto& m = *impl_;
    if (!m.current.inst || !m.current.plan->async_copy) return false;
    return m.shared.stage(m.current.event, m.current.event.cta, offset, words, bytes);
}

bool Mechanism::stage_bulk_copy(const CtaState& target, std::uint64_t offset,
                                std::span<const std::uint32_t> words, std::uint32_t bytes,
                                const AtomicOperation* reduction) {
    auto& m = *impl_;
    const auto* transfer = m.bulk_event();
    return transfer && m.shared.stage(*transfer, target.cta_id, offset, words, bytes, reduction);
}

void Mechanism::stage_bulk_source(std::uint64_t offset, std::uint32_t bytes) {
    auto& m = *impl_;
    if (m.current.inst && m.current.plan->bulk_transfer)
        m.shared.source(m.current.event.cta, m.current.event.completion, offset, bytes);
}

void Mechanism::stage_matrix_source(const CtaState& owner, std::uint32_t address,
                                    unsigned row, unsigned first_column) {
    auto& m = *impl_;
    auto& d = m.current;
    if (!d.inst || !d.event.mask) return;
    Cycle end = d.event.completion;
    if (d.plan->uses_tmem()) {
        d.tensor_work = true;
        if (d.tmem_first_pair && row < 256 && first_column < 16)
            end = TensorPipeline::source_ready(d.tmem_first_pair, row, first_column);
    } else if (d.plan->pipe != Pipe::kGmma) {
        return;
    }
    if (end > m.now) m.shared.source(owner.cta_id, end, address, 16);
}

void Mechanism::set_mbarrier_callback(MbarrierCallback callback) {
    impl_->shared.set_callback(std::move(callback));
}

bool Mechanism::defer_mbarrier(const CtaState& target, std::uint32_t offset,
                              std::uint32_t arrivals, std::uint64_t bytes,
                              CtaState* data_owner) {
    auto& m = *impl_;
    const auto& d = m.current;
    if (!d.inst) return false;
    Cycle end = 0;
    if (const auto* transfer = m.bulk_event()) end = transfer->completion;
    else if (d.inst->mnemonic == isa::Mnemonic::kARRIVES) end = d.warp->copy_tail;
    else if (d.inst->mnemonic == isa::Mnemonic::kUTCBAR)
        end = d.warp->tensor_tail[d.plan->tmem_pair];
    if (end <= m.now) return false;
    m.shared.defer(target, end, {d.event.pc, offset, arrivals, bytes, data_owner});
    return true;
}

std::optional<Fault> Mechanism::reset_mbarrier(CtaState& target, std::uint32_t offset,
                                              std::uint32_t mask) {
    auto& m = *impl_;
    if (!m.current.inst) return std::nullopt;
    m.shared.reset(target, m.now, offset, [&](Cycle pc, Cycle end) {
        m.record(HazardKind::kWaw, {RegisterFile::kShared, offset}, mask, pc, end, 7);
        return m.current.trap.has_value();
    });
    return m.fault();
}

void Mechanism::advance_shared(CtaState& cta) {
    impl_->shared.advance(cta, impl_->now);
}

std::optional<Fault> Mechanism::shared_access(CtaState& cta, std::uint32_t lane,
                                               std::uint64_t offset,
                                               std::uint64_t bytes, bool write, bool atomic) {
    auto& m = *impl_;
    if (!m.current.inst || !bytes || lane >= kLanesPerWarp) return std::nullopt;
    m.shared.access(cta, m.now, offset, bytes, write, atomic,
        [&](HazardKind kind, std::uint64_t byte, Cycle pc, Cycle end) {
            m.record(kind, {RegisterFile::kShared, static_cast<unsigned>(byte)},
                     1u << lane, pc, end, 7);
            return m.current.trap.has_value();
        });
    return m.fault();
}

std::optional<Fault> Mechanism::local_access(std::uint32_t lane,
                                             std::optional<std::uint64_t>& backing) {
    auto& m = *impl_;
    auto& d = m.current;
    if (!d.inst || lane >= kLanesPerWarp || m.now >= d.warp->local.until)
        return std::nullopt;
    const auto& local = d.warp->local;
    d.local_lanes |= 1u << lane;
    if (m.options.policy == HazardPolicy::kTrap) {
        m.record(HazardKind::kRaw, {RegisterFile::kLocalBase, 0}, d.local_lanes,
                 local.pc, local.until, 7);
        return m.fault();
    }
    // One reproducible GB202 outcome. Keep the warp's architectural
    // binding intact while the other lanes observe the previous mapping.
    if (m.options.policy == HazardPolicy::kStale && lane != 0) backing = local.previous;
    return std::nullopt;
}

std::optional<Fault> Mechanism::tmem_access(CtaState& owner, std::span<std::uint32_t> words,
                                            std::span<const std::uint32_t> addresses,
                                            TmemAccess kind) {
    auto& m = *impl_;
    auto& d = m.current;
    if (!d.inst || addresses.empty()) return std::nullopt;
    for (const auto address : addresses) {
        const auto row = address >> 16;
        const auto col = address & 0xffff;
        if (col >= 512 || row * 512 + col >= words.size())
            return Fault(FaultKind::kIllegalMemoryAccess, "TMEM footprint out of bounds")
                .set_pc(d.event.pc).set_warp(d.event.warp).set_cta(d.event.cta)
                .set_active_mask(d.event.mask).set_instruction(d.inst->word);
    }
    if (!m.tensor) m.tensor = std::make_unique<TensorPipeline>();
    const auto& e = d.event;
    TensorPipeline::Issue issue;
    issue.owner = owner.cta_id;
    issue.issuer = (std::uint64_t{e.cta} << 32) | e.warp;
    issue.pc = e.pc;
    issue.ready = e.completion;
    issue.kind = kind;
    issue.pair = d.plan->tmem_pair;
    issue.copy4 = d.plan->tmem_copy4;
    issue.tensor_start = d.tensor_start;
    issue.observed_load = kind == TmemAccess::kLoad && d.plan->tmem.observed_load &&
                          !d.plan->custom_latency;
    if (issue.observed_load || kind == TmemAccess::kResult)
        issue.first_pair = d.tmem_first_pair;
    issue.addresses.assign(addresses.begin(), addresses.end());
    m.tensor->access(std::move(issue), words, m.now, m.options.policy,
        [&](HazardKind type, unsigned address, Cycle pc, Cycle ready) {
            m.record(type, {RegisterFile::kTensorMemory, address}, e.mask, pc, ready, 7);
        });
    if (kind == TmemAccess::kStore) d.tmem_store = true;
    else if (kind != TmemAccess::kLoad) d.tensor_work = true;
    return m.fault();
}

Cycle Mechanism::current_cycle() const { return impl_->now; }
const MechanismReport& Mechanism::report() const { return impl_->report; }
MechanismReport Mechanism::take_report() { return std::move(impl_->report); }

void Mechanism::drain(std::span<CtaState> ctas) {
    const auto end = std::numeric_limits<Cycle>::max();
    for (auto& [_, group] : impl_->groups)
        for (auto& p : group) impl_->finish_participant(p, nullptr);
    impl_->groups.clear();
    for (auto& cta : ctas) {
        impl_->shared.advance(cta, end);
        for (auto& ws : cta.warps) {
            auto it = impl_->warps.find(warp_key(ws));
            if (it != impl_->warps.end()) retire(ws, it->second, end);
        }
    }
}

std::string MechanismHazard::describe() const {
    std::ostringstream out;
    out << kind_name(kind) << ' ' << file_name(file) << index
        << " at pc=0x" << std::hex << pc << " after pc=0x" << source_pc
        << " lanes=0x" << mask << std::dec << " cycle=" << cycle << " ready=" << ready;
    if (scoreboard >= 0 && scoreboard < 6) out << " SB" << scoreboard;
    return out.str();
}

std::string MechanismReport::to_json() const {
    std::ostringstream out;
    const auto& ic = instruction_cache;
    out << R"({"issued":)" << issued << R"(,"cycles":)" << cycles
        << R"(,"scoreboard_wait_cycles":)" << scoreboard_wait_cycles
        << R"(,"pipe_wait_cycles":)" << pipe_wait_cycles
        << R"(,"barrier_wait_cycles":)" << barrier_wait_cycles
        << R"(,"missed_waits":)" << missed_waits
        << R"(,"instruction_cache":{"sets":)" << ic.sets << R"(,"ways":)" << ic.ways
        << R"(,"line_bytes":)" << ic.line_bytes << R"(,"sms_per_cache":)" << ic.sms_per_cache
        << R"(,"sequential":)" << ic.sequential << R"(,"target_probes":)" << ic.target_probes
        << R"(,"target_hits":)" << ic.target_hits << R"(,"hits":)" << ic.hits
        << R"(,"misses":)" << ic.misses << R"(,"evictions":)" << ic.evictions
        << R"(,"invalidations":)" << ic.invalidations << R"(,"wait_cycles":)" << ic.wait_cycles << '}'
        << R"(,"hazard_count":)" << hazard_count << R"(,"hazards":[)";
    bool first = true;
    for (const auto& h : hazards) {
        if (!first) out << ',';
        first = false;
        out << R"({"kind":")" << kind_name(h.kind) << R"(","file":")" << file_name(h.file)
            << R"(","index":)" << h.index << R"(,"sm":)" << h.sm
            << R"(,"cta":)" << h.cta << R"(,"warp":)" << h.warp
            << R"(,"mask":)" << h.mask << R"(,"source_pc":)" << h.source_pc
            << R"(,"pc":)" << h.pc << R"(,"cycle":)" << h.cycle
            << R"(,"ready":)" << h.ready << R"(,"scoreboard":)" << h.scoreboard << '}';
    }
    out << R"(],"issues":[)";
    first = true;
    for (const auto& e : issues) {
        if (!first) out << ',';
        first = false;
        constexpr const char* sources[]{"sequential", "target", "icc", "miss"};
        out << R"({"sm":)" << e.sm << R"(,"subcore":)" << e.subcore
            << R"(,"cta":)" << e.cta << R"(,"warp":)" << e.warp
            << R"(,"mask":)" << e.mask << R"(,"pc":)" << e.pc
            << R"(,"cycle":)" << e.cycle << R"(,"read_release":)" << e.read_release
            << R"(,"completion":)" << e.completion
            << R"(,"scoreboard_wait":)" << e.scoreboard_wait
            << R"(,"barrier_wait":)" << e.barrier_wait
            << R"(,"pipe_wait":)" << e.pipe_wait
            << R"(,"fetch":")" << sources[static_cast<unsigned>(e.fetch)] << '"'
            << R"(,"fetch_wait":)" << e.fetch_wait << '}';
    }
    out << "]}";
    return out.str();
}

}  // namespace semu
