// Issue selection and service accounting. All scheduling queries are
// previews until reserve() commits the selected dynamic instruction.
#include "mechanism_state.hpp"
#include "mechanism_tensor.hpp"

#include <algorithm>
#include <array>
#include <limits>

namespace semu::mechanism_detail {
namespace {

constexpr unsigned commit_capacity_gb202 = 54;

// A counted barrier waits for enough completions in time order. Issuing
// order and membership in the same counter do not imply retirement order.
Cycle until_count(const std::vector<Claim>& claims, Cycle sample,
                  unsigned threshold, bool ordinary, unsigned& missed) {
    if (claims.empty()) return 0;
    std::vector<Cycle> ends;
    Cycle latest = 0;
    for (const auto& claim : claims) {
        if (claim.until <= sample) continue;
        if (ordinary && claim.issued + 2 > sample) {
            ++missed;  // an adjacent stall-1 no-yield req can miss a claim
            continue;
        }
        latest = std::max(latest, claim.until);
        if (threshold != 0) ends.push_back(claim.until);
    }
    if (threshold == 0) return latest;
    if (threshold >= ends.size()) return 0;
    auto target = ends.begin() + (ends.size() - threshold - 1);
    std::nth_element(ends.begin(), target, ends.end());
    return *target;
}

unsigned threshold_at(const Plan& plan, const WarpState& ws,
                      const Warp& warp, Cycle cycle) {
    if (plan.threshold_ur < 0) return plan.threshold;
    const auto ur = static_cast<unsigned>(plan.threshold_ur);
    if (ur >= kNumUrs) return 0;  // URZ
    auto value = ws.ur[ur];
    Cycle latest = 0;
    const Access use{{RegisterFile::kUniform, ur}, Role::kRead};
    std::optional<std::uint32_t> bypass;
    for (const auto& p : warp.active) {
        if (!p.values || p.access.reg != use.reg) continue;
        if (p.until <= cycle && p.until >= latest) {
            value = p.values->front();
            latest = p.until;
        } else if (p.until > cycle && p.latest && readable(p, plan, use) <= cycle) {
            bypass = p.values->front();
        }
    }
    return bypass.value_or(value) & 63u;
}

Cycle wait_until(const DecodedInstruction& inst, const Plan& plan,
                 const WarpState& ws, const Warp& warp, Architecture arch,
                 Cycle sample, unsigned& missed) {
    const auto& sched = inst.schedule;
    Cycle waited = sample;
    for (unsigned b = 0; b < boards; ++b) {
        const auto& claims = warp.counters[b];
        if (claims.empty()) continue;
        if (plan.drain_mask & (1u << b))
            waited = std::max(waited, until_count(claims, sample, 0, false, missed));
        else if (sched.req_bit_set & (1 << b))
            waited = std::max(waited, until_count(claims, sample, 0, true, missed));
        if (plan.commit && arch == Architecture::kSm120 &&
            sched.dst_wr_sb == static_cast<int>(b)) {
            // GB202's 54th incomplete group still issues. 55 waits for room,
            // separately for each SB. Counts are per warp, not per lane.
            unsigned pending = 0;
            Cycle first = std::numeric_limits<Cycle>::max();
            for (const auto& c : claims)
                if (c.kind == ClaimKind::kCopyGroup && c.until > sample) {
                    ++pending;
                    first = std::min(first, c.until);
                }
            if (pending >= commit_capacity_gb202) waited = std::max(waited, first);
        }
    }
    // The dynamic threshold is itself a source operand. Resolve its full
    // req mask first, independent of the relative numbers of the two SBs.
    if (plan.count_sb >= 0 && plan.count_sb < static_cast<int>(boards)) {
        const auto& claims = warp.counters[plan.count_sb];
        const auto n = threshold_at(plan, ws, warp, waited);
        waited = std::max(waited, until_count(claims, waited, n, false, missed));
    }
    // H100 SR BGMMA at W5 can miss the fence entirely. Preserve the
    // measured issue gap and diagnose it at issue, after other stalls.
    if (plan.bypass == Bypass::kGmma && !plan.bgmma_sr)
        waited = std::max(waited, warp.gmma_fence.ready);
    if (plan.gmma_wait >= 0) {
        const auto n = static_cast<unsigned>(plan.gmma_wait);
        if (n < warp.gmma_groups.size())
            waited = std::max(waited, warp.gmma_groups[warp.gmma_groups.size() - n - 1]);
    }
    return waited;
}

// Admission and service are separate. A packed request on Hopper or B200
// occupies a Heavy reservation. It also excludes scalar FMA until one clock
// after the last packed service. Entering packed mode has no extra penalty.
Cycle dispatch_limit(const Subcore& sc, const Warp& warp, const Plan& plan) {
    auto allowed = plan.scalar_udp ? sc.udp_next : sc.next;
    if (plan.uniform_rows) allowed = std::max(allowed, sc.uniform_read);
    // A timed INT burst on H100 includes the occupied INT service
    // ahead of the closing CS2R. Sample only when its port is free.
    if (plan.clock_sample) allowed = std::max(allowed, sc.ports[index(plan.pipe)].next);
    if (plan.architecture == Architecture::kSm120) {
        if (plan.packed)
            allowed = std::max(allowed, sc.ports[index(Pipe::kFmaLite)].available(5));
    } else if (plan.packed) {
        allowed = std::max(allowed, warp.next_packed);
    } else if (plan.pipe == Pipe::kFmaLite) {
        allowed = std::max(allowed, sc.scalar_after_packed);
    }
    return allowed;
}

// Count the other subcores which still have a request outstanding on
// this service. A port is pruned only when its owner issues to it.
unsigned pending_peers(const Dynamic& d) {
    unsigned peers = 0;
    const auto& self = d.sm->subcores[d.event.subcore];
    for (const auto& peer : d.sm->subcores) {
        const auto& port = peer.ports[index(d.plan->pipe)];
        const auto tail = port.departures.empty() ? port.next :
            std::max(port.next, port.departures.back());
        if (&peer != &self && tail > d.event.cycle) ++peers;
    }
    return peers;
}

// B200: a SHFL stream entering an already saturated SM receives its
// first local credit within one turn. A FIFO in global issue order
// would penalize it by up to three subcores' worth of queued requests.
// Keep the shared service reservation for actual result writeback.
Cycle exchange_grant(const Dynamic& d, const Port& port, Cycle start) {
    const auto peers = pending_peers(d);
    auto turn = d.event.cycle + peers;
    if (!port.departures.empty())
        turn = std::max(turn, port.departures.back() + 1 + peers);
    return std::min(turn, start);
}

struct SourceDemand {
    unsigned count;
    unsigned early_cycles;
};

SourceDemand collect_registers(Dynamic& d, Subcore& sc) {
    auto& warp = *d.warp;
    const auto& e = d.event;
    const auto& control = d.inst->schedule;
    // The B200 reuse probe loses all hits when a second warp intervenes.
    // Preserve the older per-warp estimate on the other targets.
    if (d.plan->architecture == Architecture::kSm100) {
        const auto owner = (std::uint64_t{e.cta} << 32) | e.warp;
        if (sc.reuse_owner != owner) warp.reused.fill(-1);
        sc.reuse_owner = owner;
    }
    // Same-parity fixed register reads compete for one early RF port.
    // The MIO collector shares a separate local injection budget with XU.
    std::array<unsigned, 2> bank{};
    std::array<int, 3> reuse{-1, -1, -1};
    unsigned sources = 0;
    for (const auto& access : d.accesses) {
        if (!e.mask || access.write() || access.reg.file != RegisterFile::kGpr)
            continue;
        ++sources;
        const auto reg = static_cast<int>(access.reg.index);
        if (access.reuse_slot && access.word == 0) {
            const auto pos = access.reuse_slot - 1;
            if ((control.batch_t & (1 << pos)) && control.yield_off)
                reuse[pos] = reg;
            if (warp.reused[pos] == reg) continue;
        }
        ++bank[reg & 1];
    }
    warp.reused = reuse;
    return {sources, std::max(bank[0], bank[1])};
}

void reserve_dispatch(Dynamic& d, Subcore& sc, unsigned early_cycles, unsigned stall,
                      bool suppressed, bool sibling_issue, Cycle end) {
    const auto& plan = *d.plan;
    const auto& e = d.event;
    const auto t = e.cycle;
    auto& warp = *d.warp;
    const auto& control = d.inst->schedule;
    const auto arch = plan.architecture;
    // A W1EG dispatch consumes a switch clock even on a lone warp. Larger
    // stalls overlap that clock. Stall=0 drains fixed work, not variable SBs.
    const auto prior = sc.next;
    const auto warp_ready = warp.next;
    sc.next = t + (control.yield_off ? 1 : 2);
    if (plan.bypass == Bypass::kAlu || plan.bypass == Bypass::kFma ||
        plan.bypass == Bypass::kHalf)
        sc.next = std::max(sc.next, t + early_cycles);
    warp.next = t + std::max(suppressed ? 1u : plan.min_gap, stall);
    // With eight B200 streams on four subcores a sibling fills the
    // intervening slot. W1EG sustains two clocks per warp through N=5
    // for broadcast LDS or SHFL and through N=3 for BMOV MACTIVE.
    // The W2 CS2R/B2R stream also allows a sibling in the spare slot:
    // SM100 warps 0 and 4 both produce the first three samples within
    // 14 clocks. Reserving both dispatch clocks can starve one of them.
    if (sibling_issue && !control.yield_off) {
        sc.next = t + 1;
        warp.next = std::max(warp.next, t + 2);
    }
    if (plan.packed && arch != Architecture::kSm120) {
        // Only the next packed instruction in this warp has the two-clock
        // floor. Another warp can take the free slot and fill Heavy credits.
        warp.next_packed = t + plan.timing.issue_interval;
        sc.scalar_after_packed = end + 1;
    }
    if (arch == Architecture::kSm120) {
        // GB202 fixed UDP can alternate with another warp each clock
        // even at W1EG. The same warp still waits two clocks. Leave the
        // ordinary path's register-bank reservation intact across a UDP issue.
        const bool mixed = !control.yield_off &&
            (plan.bypass == Bypass::kAlu || plan.bypass == Bypass::kFma ||
             plan.pipe == Pipe::kLsu || plan.pipe == Pipe::kXU);
        // A GPR-only LDG stream has a four-clock cadence. It does not
        // slow a simultaneous three-row UDP stream to four clocks. When
        // the two tie, allow collection of one row in the GPR grant. This
        // concerns port occupancy only. Source values are read at issue.
        const bool overlap = plan.scalar_udp && plan.uniform_rows > 1 && sc.udp_overlap &&
            sc.udp_next == t && warp_ready < t && !e.scoreboard_wait;
        sc.udp_overlap = mixed && !plan.uniform_rows && sc.uniform_read == t;
        if (plan.scalar_udp) sc.next = std::max(prior, t + 1);
        sc.udp_next = plan.scalar_udp || mixed ? t + 1 : sc.next;
        if (!control.yield_off) warp.next = std::max(warp.next, t + 2);
        // The reservation precedes effective predicate suppression, also
        // for MIO sources. We approximate late collection by admission.
        if (plan.uniform_rows) sc.uniform_read = t + plan.uniform_rows - overlap;
    }
}

void sequence_results(Dynamic& d, unsigned stall) {
    const auto& plan = *d.plan;
    auto& e = d.event;
    auto& warp = *d.warp;
    const auto& control = d.inst->schedule;
    const auto t = e.cycle;
    if (plan.control_wait && e.mask) warp.next = std::max(warp.next, e.completion);
    if (plan.ordered != Order::kNone && plan.carries_scoreboard(e.mask)) {
        auto& read = warp.read_tail[index(plan.ordered)];
        auto& write = warp.write_tail[index(plan.ordered)];
        e.read_release = read = std::max(read, e.read_release);
        e.completion = std::max(e.completion, read);
        if (std::any_of(d.accesses.begin(), d.accesses.end(),
                        [](const Access& a) { return a.write(); }))
            e.completion = write = std::max(write, e.completion);
    }
    if (plan.commit) {
        e.completion = std::max(e.completion, warp.copy_tail);
        warp.copy_tail = e.completion;
    }
    if (e.mask && plan.async_copy) warp.copy_tail = std::max(warp.copy_tail, e.completion);
    if (e.mask && plan.bulk_store) warp.bulk_tail = std::max(warp.bulk_tail, e.completion);
    if (e.mask && plan.bulk_commit) {
        // UTMACMDFLUSH uses the read scoreboard for the committed stores.
        e.read_release = std::max(e.read_release, warp.bulk_tail);
        e.completion = std::max(e.completion, e.read_release);
        warp.bulk_tail = 0;
    }
    if (e.mask && plan.gmma_fence) warp.gmma_fence = {e.pc, t + gmma_visibility};
    if (e.mask && plan.tmem_store_wait) {
        e.completion = std::max(e.completion, warp.tmem_store);
        if (control.dst_wr_sb == 7) warp.next = std::max(warp.next, e.completion);
    }
    if (e.mask && plan.cluster_writer) warp.cluster_ready = t + 6;
    if (e.mask && plan.gmma_commit) warp.gmma_groups.push_back(e.completion);
    if (!stall) {
        for (const auto& p : warp.active)
            if (p.bypass != Bypass::kNone)
                warp.next = std::max(warp.next, p.until);
        if (plan.bypass != Bypass::kNone)
            warp.next = std::max(warp.next, e.completion);
    }
}

}  // namespace

Slot schedule(const WarpState& ws, const Warp& warp, const Sm& sm, unsigned subcore,
              const Plan& plan, Architecture arch, const DecodedInstruction& inst,
              Cycle now) {
    const auto& sc = sm.subcores[subcore];
    const auto& port = sc.ports[index(plan.pipe)];
    Cycle allowed = std::max(dispatch_limit(sc, warp, plan), port.available(plan.credits));
    if (plan.load_path != LoadPath::kNone) {
        // A stream that has already backed up before the collector can
        // absorb requests locally. Its credits are then held until the
        // SM-wide queue accepts them. A lone unsaturated stream sees the
        // downstream knee directly.
        const auto slot = std::max({now, warp.next, sc.next});
        const auto& queue = sm.loads[Sm::domain(plan)];
        // If a backlog already exists, all subcores can use their local
        // window. Granting this only to the subcore that filled it first
        // can starve later streams and waste shared-data bandwidth.
        const bool buffered = (plan.load_path == LoadPath::kShared && queue.shared_buffered(slot)) ||
                              (!port.departures.empty() && port.departures.back() > slot);
        if (!buffered || arch == Architecture::kSm100)
            allowed = std::max(allowed, queue.available(arch, plan.load_path));
    }
    if (const auto n = plan.timing.return_credits; n && warp.returns.size() >= n)
        allowed = std::max(allowed, warp.returns[warp.returns.size() - n]);
    if (plan.cluster_reader) allowed = std::max(allowed, warp.cluster_ready);
    if (plan.tmem_flush)
        allowed = std::max({allowed, warp.tensor_tail[0], warp.tensor_tail[1]});
    if ((plan.wide_multiply && arch != Architecture::kSm90) ||
        (plan.high_multiply && arch == Architecture::kSm120)) {
        // WIDE.low -> WIDE.Ra stretches to seven clocks. GB202 HI -> HI.Ra
        // stretches to nine only after its four-clock correctness floor.
        // Smaller HI gaps can really consume a stale source. Rc.high uses
        // the regular four-clock bypass with no Ra interlock.
        const auto nominal = std::max({now, warp.next, allowed});
        for (const auto& p : warp.active) {
            if (!p.latest) continue;
            if (plan.high_multiply) {
                if (p.multiply != WidePart::kHiProduct || nominal < p.issued + 4) continue;
            } else if (p.multiply != WidePart::kLow) continue;
            for (const auto& use : plan.accesses)
                if (use.reuse_slot == 1 && use.reg == p.access.reg)
                    allowed = std::max(allowed, p.until);
        }
    }
    const auto before = std::max({now, warp.next, allowed});
    Slot slot;
    slot.issue = wait_until(inst, plan, ws, warp, arch, before, slot.missed);
    slot.scoreboard_wait = slot.issue - before;
    slot.pipe_wait = before - std::max(now, warp.next);
    // GB202 and B200 short-distance controls. This classification applies
    // only to issue. In particular it changes neither the execution pipe
    // nor the scoreboard protocol. The guard has not been sampled yet.
    const auto& bar = warp.named;
    if (bar.release && !(bar.deferred && isa::barrier_fixed_issue(inst.shape_variant))) {
        // W1EG already costs two clocks in reserve_dispatch(). It is the
        // immediate predecessor's EG that selects the five/six clock edge.
        const auto visible = bar.issued + 5 + bar.previous_end_group;
        if (slot.issue >= visible || inst.mnemonic == isa::Mnemonic::kBAR) {
            if (bar.release == UINT64_MAX) {
                slot.issue = UINT64_MAX;
            } else {
                // The other warp can move global time forward while this
                // warp waits. Attribute the interval from local readiness
                // to release, excluding the encoded issue spacing.
                const auto start = std::max(visible, warp.next);
                if (bar.release > start) slot.barrier_wait = bar.release - start;
                slot.issue = std::max(slot.issue, bar.release);
            }
        }
    }
    return slot;
}

// Reserve service separately from issue. A backed-up pipeline can accept
// requests while it has credits. SM-wide service still has per-SMSP credits.
void reserve(Dynamic& d, const WarpState& ws) {
    const auto& plan = *d.plan;
    auto& warp = *d.warp;
    auto& e = d.event;
    auto& sc = d.sm->subcores[e.subcore];
    auto& port = sc.ports[index(plan.pipe)];
    const auto service = plan.pipe == Pipe::kStateMove ? Pipe::kControlState : plan.pipe;
    auto& shared = d.sm->shared_service[index(service)];
    auto& lite = sc.ports[index(Pipe::kFmaLite)];
    const auto t = e.cycle;
    const bool suppressed = !e.mask && (service == Pipe::kControlState ||
        service == Pipe::kUmma || service == Pipe::kTmemTransfer || service == Pipe::kTensorCopy);
    Cycle start = suppressed || service == Pipe::kTensorCopy
                      ? t : std::max(t, plan.sm_shared ? shared : port.next);
    if (plan.packed) start = std::max(start, lite.next);

    const auto [sources, early_cycles] = collect_registers(d, sc);
    const auto arch = plan.architecture;
    const bool state_read = plan.pipe == Pipe::kStateMove && arch != Architecture::kSm120 &&
                            !plan.custom_interval;
    if (state_read && !suppressed) {
        start = std::max(start, warp.next_state_read);
        warp.next_state_read = start + 4;
    }
    // Simultaneous B200 B2R streams on four subcores complete their
    // first reads at +0/+2/+4/+6, then keep a 14-clock cadence per warp.
    // Model a common two-clock grant and a separate per-warp interval.
    const bool shared_b2r = plan.pipe == Pipe::kBarrierRead && plan.sm_shared &&
                            !plan.custom_interval;
    if (shared_b2r) {
        start = d.sm->barrier_reads.reserve(t, std::max(t, warp.next_barrier_read), 2);
        warp.next_barrier_read = start + plan.timing.issue_interval;
    }
    const bool early_mufu = arch == Architecture::kSm120 &&
                            d.inst->mnemonic == isa::Mnemonic::kMUFU && !plan.custom_read;
    const bool exchange = arch == Architecture::kSm100 && !plan.custom_interval &&
                          d.inst->mnemonic == isa::Mnemonic::kSHFL;
    auto collected = exchange ? exchange_grant(d, port, start) : start;
    if (plan.late_rf && sources) {
        // GB202 captures the MUFU input on admission. Older requests
        // can postpone the service without extending its WAR window.
        collected = std::max(early_mufu ? t : collected, sc.late_rf);
        start = std::max(start, collected);
        sc.late_rf = collected + 2 * sources;
    }
    TensorPipeline::Timing tensor{plan.timing.result_latency};
    if (plan.uses_tmem() && e.mask) tensor = TensorPipeline::timing(plan, ws.ur);
    // UTCCP and UTCSHIFT share ordering with their own warp's MMA stream.
    // An independent LDTM observer can still see a partially updated tile.
    const bool tc = service == Pipe::kUmma || service == Pipe::kTensorCopy ||
                    d.inst->mnemonic == isa::Mnemonic::kUTCSHIFT;
    auto& tc_start = warp.tensor_service[plan.tmem_pair];
    d.tensor_work = tc && e.mask;
    if (d.tensor_work) {
        start = std::max(start, tc_start);
        if (service == Pipe::kTensorCopy)
            start = d.sm->copies.reserve(t, start, plan.timing.issue_interval);
    }
    if (tensor.turnaround) start = std::max(start, warp.ws_buffers[plan.tmem.buffer]);
    const auto end = start + (tensor.interval ? tensor.interval : plan.timing.issue_interval);
    const bool local_load = arch != Architecture::kSm120 &&
                            (plan.load_path == LoadPath::kShared ||
                             d.inst->mnemonic == isa::Mnemonic::kSHFL);
    if (d.tensor_work) {
        tc_start = end;
        // An independent producer can fill the second half of a
        // single warp's UTCCP source interval.
        if (service == Pipe::kTensorCopy && !plan.custom_interval)
            tc_start += plan.timing.issue_interval;
    }
    if (e.mask && arch == Architecture::kSm100 && tensor.shared_waves &&
        d.inst->mnemonic == isa::Mnemonic::kUTCHMMA)
        d.sm->loads[0].tensor_reads(t, start, tensor.interval, tensor.shared_waves,
                                    tensor.latency);
    LoadQueue::Bulk bulk;
    if (e.mask && plan.bulk_size_ur < ws.ur.size() && !plan.custom_interval) {
        if (const auto blocks = ws.ur[plan.bulk_size_ur] & 0xffffu)
            bulk = d.sm->loads[0].bulk_copy(start, plan.bulk_store, blocks,
                                             plan.timing.result_latency, plan.custom_latency);
    }
    if (tensor.turnaround) warp.ws_buffers[plan.tmem.buffer] = end + tensor.turnaround;
    if (!suppressed) {
        // Admission credits are per subcore. Service at the shared
        // tensor unit and completion at UTCBAR progress independently.
        auto credit = std::max(end, bulk.start);
        if (service == Pipe::kUmma && tensor.interval) credit = start + TensorPipeline::credit_return;
        // B200 coalesced LDG reaches its local knee at N=16 with two
        // address GPRs. MUFU admits two, then blocks until clock 12.
        if (!plan.custom_interval) {
            if (arch != Architecture::kSm120 && plan.load_path == LoadPath::kGlobal &&
                sources == 2) credit = start + 3;
            if (local_load) credit = collected;
            if (state_read) {
                // A lone stream returns its local credit two clocks
                // into service. When SMSPs contend, estimate one turn
                // of the shared arbiter before that credit is reusable.
                const auto peers = pending_peers(d);
                credit = start + 2 + (peers ? peers + 1 : 0);
            }
            if (arch == Architecture::kSm100 && d.inst->mnemonic == isa::Mnemonic::kMUFU)
                credit = start + 12;
            // Four credits returning at service +9 fit the B2R burst
            // prefixes, including the B200 W2 knee at the fifth read.
            if (plan.pipe == Pipe::kBarrierRead ||
                (arch == Architecture::kSm120 && plan.pipe == Pipe::kXU))
                credit = start + 9;
        }
        if (e.mask && plan.load_path != LoadPath::kNone) {
            auto& queue = d.sm->loads[Sm::domain(plan)];
            d.load_collected = std::max(start, queue.available(arch, plan.load_path));
            credit = std::max(credit, d.load_collected);
            d.load_queue = &queue;
        }
        port.reserve(t, end, credit);
        if (plan.sm_shared && !shared_b2r) shared = end;
    }
    if (plan.packed && arch == Architecture::kSm120) lite.reserve(t, end, end);

    const auto stall = static_cast<unsigned>(std::clamp(d.inst->schedule.stall, 0, 15));
    const bool sample_clock = arch == Architecture::kSm100 && plan.clock_sample;
    reserve_dispatch(d, sc, early_cycles, stall, suppressed,
                     local_load || state_read || shared_b2r || sample_clock, end);
    d.tensor_start = service == Pipe::kUmma ? start : 0;
    d.tmem_first_pair = tensor.first_pair || plan.tmem.observed_load ? start + tensor.first_pair : 0;
    if (suppressed) {
        e.read_release = t;
        e.completion = t + 1;
    } else if (plan.bypass == Bypass::kNone) {
        const auto read = exchange ? collected : start;
        e.read_release = early_mufu ? t : read + plan.timing.read_latency;
        // The load address is latched before the TMEM service queue.
        // ptxas overwrites URb on the very next clock, without a wait.
        if (plan.collector == Collector::kTmemLoad && !plan.custom_read)
            e.read_release = t;
        if (plan.late_rf && sources) e.read_release = std::max(e.read_release, sc.late_rf);
        e.completion = std::max(bulk.ready ? bulk.ready : start + tensor.latency, e.read_release);
        if (d.load_queue) {
            const auto ready = d.load_queue->earliest(d.load_collected, e.subcore);
            if (!plan.custom_latency)
                e.completion = std::max(e.completion, ready + tensor.latency);
            if (plan.load_path == LoadPath::kShuffle) {
                d.load_queue->submit(arch, plan.load_path, t, d.load_collected, e.subcore, {1});
                d.load_queue = nullptr;
            }
        }
    } else {
        // Fixed schedules use issue-to-use gaps. Backpressure affects issue
        // admission, not the relative forwarding thresholds.
        e.read_release = t + plan.timing.read_latency;
        e.completion = t + plan.timing.result_latency;
    }
    // Perturb the return and its WR claim, never admission or address
    // release. observe_load() uses the same offset for multi-wave loads.
    e.completion += d.load_delay;
    sequence_results(d, stall);
}

}  // namespace semu::mechanism_detail
