// Event-driven mechanism mode. There is one outstanding dynamic instruction
// at the interpreter boundary, but many asynchronous operations inside the
// model. No per-cycle loop and no extra execution of an instruction body.
#include <semu/exec/mechanism.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <cassert>
#include <deque>
#include <limits>
#include <sstream>
#include <unordered_map>
#include <utility>

#include <semu/interpreter/interpreter.hpp>

#include "mechanism_internal.hpp"
#include "mechanism_shared.hpp"
#include "mechanism_tensor.hpp"

namespace semu {
namespace {

using namespace mechanism_detail;
using Cycle = std::uint64_t;
using Mask = std::uint32_t;
using Values = std::array<std::uint32_t, kLanesPerWarp>;
constexpr Mask all_lanes = 0xffffffffu;
constexpr unsigned boards = 6;
constexpr unsigned counter_capacity = 63;
constexpr unsigned commit_capacity_gb202 = 54;

template <typename Enum>
constexpr auto index(Enum key) { return static_cast<unsigned>(key); }

// A clock is shared across SMs only for causal order at the functional
// interpreter boundary. Warp and service-resource clocks advance separately.
struct Port {
    Cycle next = 0;
    std::deque<Cycle> departures;

    Cycle available(unsigned credits) const {
        // Some operations consume the same service with a different window.
        return departures.size() < credits ? 0 : departures[departures.size() - credits];
    }
    void reserve(Cycle issue, Cycle done, Cycle credit) {
        while (!departures.empty() && departures.front() <= issue)
            departures.pop_front();
        if (departures.empty() || credit >= departures.back())
            departures.push_back(credit);
        else
            departures.insert(std::upper_bound(departures.begin(), departures.end(), credit),
                              credit);
        next = done;
    }
};

struct Subcore {
    Cycle next = 0;
    Cycle late_rf = 0;
    std::optional<std::uint64_t> handoff;
    std::array<Port, index(Pipe::kCount)> ports;
};

struct Sm {
    std::array<Subcore, 4> subcores;
    std::array<Cycle, index(Pipe::kCount)> shared_service{};
    std::array<LoadQueue, 2> loads;

    static unsigned domain(const Plan& plan) {
        return plan.architecture == Architecture::kSm100 && plan.load_path == LoadPath::kGlobal;
    }
};

enum class ClaimKind { kOrdinary, kCopyGroup, kBulkGroup };

struct Claim {
    Cycle issued;
    Cycle until;
    ClaimKind kind;
};

struct Pending {
    Access access;
    Mask lanes;
    Mask latest;  // not superseded by a newer destination on these lanes
    Cycle pc;
    Cycle issued;
    Cycle until;  // destination writeback or last source read
    int sb;
    Bypass bypass;
    WidePart multiply;
    std::uint8_t wide_addend_gap;
    TensorGaps tensor;
    std::unique_ptr<Values> values;  // allocated only for kStale destinations
};

struct LaneSleep {
    Cycle deadline = 0;
    const CtaState* owner = nullptr;  // stable for the mechanism launch
    std::uint32_t offset = 0;
    std::uint32_t phase = 0;
};
using SleepSet = std::array<LaneSleep, kLanesPerWarp>;

struct Warp {
    Cycle next = 0;
    Mask yielded = 0;
    Mask previous_group = 0;
    std::uint64_t fallthrough = 0;
    bool handoff_group = false;
    std::unique_ptr<SleepSet> sleep;
    std::array<std::vector<Claim>, boards> counters;
    std::vector<Pending> active;
    std::vector<Cycle> returns; // sorted by completion, across all SBs
    // Completion order only applies inside an evidenced domain. In particular,
    // a hot global load can return before an older miss even on the same SB.
    std::array<Cycle, index(Order::kCount)> read_tail{};
    std::array<Cycle, index(Order::kCount)> write_tail{};
    Cycle copy_tail = 0;
    Cycle bulk_tail = 0;
    Cycle tmem_store = 0;
    std::array<Cycle, 2> tensor_service{};
    std::array<Cycle, 2> tensor_tail{};
    std::array<Cycle, 4> ws_buffers{};
    Cycle gmma_fence = 0;
    Cycle cluster_ready = 0;
    struct {
        Cycle until = 0;
        std::uint64_t pc = 0;
        std::optional<std::uint64_t> previous;
    } local;
    std::deque<Cycle> gmma_groups;
    std::array<int, 3> reused{-1, -1, -1};

    LaneSleep& timer(unsigned lane) {
        if (!sleep) sleep = std::make_unique<SleepSet>();
        return (*sleep)[lane];
    }
};

struct Slot {
    Cycle issue = 0;
    Cycle scoreboard_wait = 0;
    Cycle pipe_wait = 0;
    unsigned missed = 0;
};

struct Saved {
    Register reg;
    Mask lanes;
    Values values{};
};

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

struct Dynamic {
    const DecodedInstruction* inst = nullptr;
    const Plan* plan = nullptr;
    Warp* warp = nullptr;
    Sm* sm = nullptr;
    Mask group = 0;
    unsigned missed = 0;
    unsigned missed_requests = 0;
    int missed_group = -1;
    Cycle tmem_first_pair = 0;
    LoadQueue* load_queue = nullptr;
    Cycle load_collected = 0;
    bool tmem_store = false;
    bool tensor_work = false;
    Mask local_lanes = 0;
    std::optional<std::uint64_t> old_backing;
    MechanismIssue event;
    std::vector<Access> accesses;
    std::vector<Saved> overlays;
    std::vector<Saved> outputs;
    std::optional<MechanismHazard> trap;
};

std::uint64_t warp_key(const WarpState& w) {
    return (std::uint64_t{static_cast<std::uint32_t>(w.cta_id)} << 32) |
           static_cast<std::uint32_t>(w.warp_id);
}

// The uniform files have exactly one copy per warp. Overlapping UR/UP
// accesses from disjoint lane groups can therefore still conflict.
Mask lanes_for(const Access& access, Mask lanes) {
    lanes &= access.lanes;
    return access.reg.uniform() && lanes ? all_lanes : lanes;
}

template <typename Fn>
void each_lane(Register reg, Mask mask, Fn fn) {
    if (reg.uniform()) mask = mask != 0;
    while (mask != 0) {
        const unsigned lane = std::countr_zero(mask);
        fn(lane);
        mask &= mask - 1;
    }
}

Values snapshot(const WarpState& w, Register reg, Mask mask) {
    Values values{};
    each_lane(reg, mask, [&](unsigned lane) {
        switch (reg.file) {
        case RegisterFile::kGpr: values[lane] = w.threads[lane].gpr[reg.index]; break;
        case RegisterFile::kUniform: values[lane] = w.ur[reg.index]; break;
        case RegisterFile::kPredicate: values[lane] = w.threads[lane].pred[reg.index]; break;
        case RegisterFile::kUniformPredicate: values[lane] = w.upred[reg.index]; break;
        default: break;
        }
    });
    return values;
}

void store(WarpState& w, Register reg, Mask mask, const Values& values) {
    each_lane(reg, mask, [&](unsigned lane) {
        switch (reg.file) {
        case RegisterFile::kGpr: w.threads[lane].gpr[reg.index] = values[lane]; break;
        case RegisterFile::kUniform: w.ur[reg.index] = values[lane]; break;
        case RegisterFile::kPredicate: w.threads[lane].pred[reg.index] = values[lane]; break;
        case RegisterFile::kUniformPredicate: w.upred[reg.index] = values[lane]; break;
        default: break;
        }
    });
}

void restore(WarpState& w, const std::vector<Saved>& saved) {
    for (auto it = saved.rbegin(); it != saved.rend(); ++it)
        store(w, it->reg, it->lanes, it->values);
}

// Apply writebacks in completion order, not dispatch order. For a WAW
// violation a slow older return may overwrite a newer, already-visible word.
void retire(WarpState& ws, Warp& warp, Cycle now) {
    std::vector<const Pending*> due;
    for (const auto& p : warp.active)
        if (p.values && p.until <= now) due.push_back(&p);
    std::stable_sort(due.begin(), due.end(), [](const Pending* a, const Pending* b) {
        return a->until < b->until;
    });
    for (auto* p : due) store(ws, p->access.reg, p->lanes, *p->values);
    std::erase_if(warp.active, [=](const Pending& p) { return p.until <= now; });
    for (auto& claims : warp.counters)
        std::erase_if(claims, [=](const Claim& c) { return c.until <= now; });
    while (!warp.gmma_groups.empty() && warp.gmma_groups.front() <= now)
        warp.gmma_groups.pop_front();
}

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

Cycle readable(const Pending& producer, const Plan& consumer, const Access& use);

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
    if (plan.bypass == Bypass::kGmma) waited = std::max(waited, warp.gmma_fence);
    if (plan.gmma_wait >= 0) {
        const auto n = static_cast<unsigned>(plan.gmma_wait);
        if (n < warp.gmma_groups.size())
            waited = std::max(waited, warp.gmma_groups[warp.gmma_groups.size() - n - 1]);
    }
    return waited;
}

Slot schedule(const WarpState& ws, const Warp& warp, const Sm& sm, unsigned subcore,
              const Plan& plan, Architecture arch, const DecodedInstruction& inst,
              Cycle now) {
    const auto& sc = sm.subcores[subcore];
    const auto& port = sc.ports[index(plan.pipe)];
    Cycle allowed = std::max(sc.next, port.available(plan.credits));
    if (plan.load_path != LoadPath::kNone) {
        // A stream that has already backed up before the collector can
        // absorb requests locally. Its credits are then held until the
        // SM-wide queue accepts them. A lone unsaturated stream sees the
        // downstream knee directly.
        const bool buffered = !port.departures.empty() &&
                              port.departures.back() > std::max({now, warp.next, sc.next});
        if (!buffered || arch == Architecture::kSm100) {
            const auto& queue = sm.loads[Sm::domain(plan)];
            allowed = std::max(allowed, queue.available(arch, plan.load_path));
        }
    }
    if (const auto n = plan.timing.return_credits; n && warp.returns.size() >= n)
        allowed = std::max(allowed, warp.returns[warp.returns.size() - n]);
    if (plan.cluster_reader) allowed = std::max(allowed, warp.cluster_ready);
    if (plan.tmem_flush)
        allowed = std::max({allowed, warp.tensor_tail[0], warp.tensor_tail[1]});
    if (plan.packed)
        allowed = std::max(allowed, sc.ports[index(Pipe::kFmaLite)].available(5));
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
    return slot;
}

Cycle destination_time(const Plan& plan, const Access& output, const MechanismIssue& issue) {
    // Local predicate forwarding precedes the effective guard path. Retain
    // the write through the latter so a consumer can select the right tap.
    if (!plan.custom_latency && plan.bypass != Bypass::kNone &&
        (output.reg.file == RegisterFile::kPredicate ||
         output.reg.file == RegisterFile::kUniformPredicate))
        return std::max(issue.completion, issue.cycle + 13);
    return issue.completion;
}

// Fixed predicate writers have multiple read taps. The actual WAW
// interval comes from TABLE_OUTPUT(PRED/UPRED), independently of the
// late guard tap. A zero result keeps the physical writeback comparison.
unsigned predicate_waw(const Pending& prior, const Plan& next) {
    if (!prior.access.write() || next.custom_latency || prior.bypass == Bypass::kNone ||
        next.bypass == Bypass::kNone) return 0;
    if (prior.access.reg.file == RegisterFile::kUniformPredicate) {
        if (prior.bypass == Bypass::kVoteu || prior.bypass == Bypass::kUsetmaxreg) return 1;
        if (next.bypass == Bypass::kVoteu) return 7;
        if (next.bypass == Bypass::kUsetmaxreg) return 8;
        return 1;
    }
    if (prior.access.reg.file != RegisterFile::kPredicate) return 0;
    if (next.bypass == Bypass::kElect)
        return (prior.bypass == Bypass::kAlu || prior.bypass == Bypass::kElect) ? 2 : 0;
    return prior.bypass == Bypass::kElect && next.bypass == Bypass::kAlu ? 2 : 0;
}

// sm_90_latencies.txt TABLE_TRUE(UPRED), combining equal columns.
// VOTEU feeds an @UPg guard much earlier than a per-lane comparison.
unsigned uniform_predicate_gap(Bypass source, const Plan& next, Role role) {
    using Up = UniformPredicateUse;
    if (source == Bypass::kUsetmaxreg) return 1;
    auto use = next.uniform_predicate;
    if (role == Role::kGuard && use != Up::kSync) use = Up::kGuard;
    const bool vote = source == Bypass::kVoteu;
    switch (use) {
        case Up::kVector: return vote ? 1 : 6;
        case Up::kUniform: return vote ? 1 : 4;
        case Up::kBranch: return vote ? 2 : 9;
        case Up::kSync:
            if (source == Bypass::kUr2up) return 6;
            [[fallthrough]];
        case Up::kGuard:
        case Up::kLate: return vote ? 5 : 11;
    }
    return 11;
}

// Directed issue-to-use floors. The H100, B200 and GB202 scalar recurrences
// are not separable into independent producer and consumer constants.
Cycle readable(const Pending& producer, const Plan& consumer, const Access& use) {
    if (producer.bypass == Bypass::kNone || use.role == Role::kSelector) return producer.until;
    const auto file = use.reg.file;
    const bool hopper = consumer.architecture == Architecture::kSm90;
    const bool gb202 = consumer.architecture == Architecture::kSm120;
    unsigned gap = 4;
    if (file == RegisterFile::kUniformPredicate) {
        gap = uniform_predicate_gap(producer.bypass, consumer, use.role);
    } else if (file == RegisterFile::kPredicate) {
        if (consumer.pipe == Pipe::kControl || consumer.pipe == Pipe::kControlState ||
            consumer.pipe == Pipe::kStateMove) gap = 13;
        else if (use.role == Role::kGuard)
            gap = consumer.slow_guard || consumer.bypass == Bypass::kNone ? 12 : 5;
        else if (consumer.bypass == Bypass::kR2ur)
            gap = 2;  // PLOP3 -> old Pu of R2UR.OR in divergent handle loops
    } else if (producer.bypass == Bypass::kHopperUldc ||
               producer.bypass == Bypass::kHopperUldc64) {
        // sm_90_latencies.txt TABLE_TRUE(UGPR), ULDC_VOTEU_UMOV_ULEPC.
        if (consumer.depbar) gap = 3;
        else if (producer.bypass == Bypass::kHopperUldc64 &&
                 consumer.collector == Collector::kUniformCopy)
            gap = 2;  // CUDA gradient helpers copy either half of a pointer at W2
        else if (consumer.hopper_uld_gap) gap = consumer.hopper_uld_gap;
        else if (consumer.pipe == Pipe::kUniform || consumer.pipe == Pipe::kTma)
            gap = 2;
        else if (consumer.bypass == Bypass::kAlu || consumer.bypass == Bypass::kFma ||
                 consumer.bypass == Bypass::kHalf || consumer.pipe == Pipe::kLsu)
            gap = 4;
        else gap = 5;
    } else if (producer.bypass == Bypass::kR2ur) {
        // The two words of an LDG descriptor need not arrive together.
        // Triton's ND tensor descriptor stores issue R2UR twice, then
        // consume the low and high words at W15 and W13 respectively.
        gap = consumer.ldg_descriptor && use.word == 1 ? 13 : consumer.r2ur_gap;
    } else if (producer.bypass == Bypass::kUmov) {
        gap = consumer.depbar ? 2 : 1;
    } else if (producer.bypass == Bypass::kVoteu && consumer.collector == Collector::kVoteMask) {
        gap = 2;  // grid.sync feeds FLO.U32, B200 surface reductions feed POPC
    } else if (file == RegisterFile::kUniform) {
        gap = consumer.pipe == Pipe::kUniform ? 2 :
              consumer.collector == Collector::kAddress ? 4 : 3;
    } else if (producer.bypass == Bypass::kGmma) {
        if (consumer.bypass != Bypass::kGmma || use.role != Role::kAccumulator)
            return producer.until;
        gap = producer.tensor.accumulator;
    } else if (producer.bypass == Bypass::kTensor) {
        if (consumer.bypass == Bypass::kTensor)
            gap = use.role == Role::kAccumulator ? producer.tensor.accumulator : 0;
        else if (consumer.pipe == Pipe::kLsu) gap = producer.tensor.memory;
        else gap = producer.tensor.scalar;
        if (!gap) return producer.until;
    } else if (producer.bypass == Bypass::kDouble) {
        // Hopper and B200 feed FP64 conversions and MUFU.RCP64H at
        // W6, and STG.64 data at W7. Ordinary reads still require W8.
        if (consumer.double_input) gap = 6;
        else if (consumer.collector == Collector::kStore64 && use.reuse_slot == 2) gap = 7;
        else return producer.until;
    } else if (producer.bypass == Bypass::kClmad) {
        return producer.until;
    } else if (consumer.bypass == Bypass::kDouble || consumer.bypass == Bypass::kClmad ||
               consumer.bypass == Bypass::kTensor) {
        gap = 6;
    } else if (consumer.bypass == Bypass::kR2ur) {
        gap = producer.bypass == Bypass::kAlu ? 2 : 3;
    } else if (consumer.fma_w4_slot && use.reuse_slot == consumer.fma_w4_slot &&
               (producer.bypass == Bypass::kFma ||
                (!gb202 && consumer.pipe == Pipe::kConstant && producer.bypass == Bypass::kAlu))) {
        // IMAD or MOV -> LDC.Ra at W4 in jump tables, device constants
        // and gradient calls. Hopper and B200 use VIADD -> F2I.Rb at
        // W4 during integer division, B200 also IMAD -> SYNCS.ARRIVE.Rb.
        gap = 4;
    } else if (consumer.collector == Collector::kBranchHigh && use.word == 1 &&
               producer.bypass == Bypass::kAlu) {
        gap = 4;
    } else if (consumer.collector == Collector::kPhaseCheck &&
               (use.reuse_slot == 1 || use.reuse_slot == 2) &&
               producer.bypass == Bypass::kAlu) {
        // ptxas on all three targets feeds the shared address from LEA
        // and the shifted parity from SHF.L.U32 at four clocks.
        gap = 4;
    } else if (consumer.collector == Collector::kImage &&
               (producer.bypass == Bypass::kAlu || producer.bypass == Bypass::kFma)) {
        gap = 4;  // nvcc FADD -> TEX and MOV -> SULD coordinate inputs
    } else if (consumer.collector == Collector::kTmemStore &&
               (producer.bypass == Bypass::kAlu || producer.bypass == Bypass::kFma)) {
        // SM100 ptxas emits IMAD/IADD3 -> scalar STTM and fills the
        // tail of vector STTM with MOV/VIADD at the same four clocks.
        gap = 4;
    } else if (consumer.collector == Collector::kRedux ||
               (consumer.collector == Collector::kFastMio &&
                (producer.bypass == Bypass::kAlu || (gb202 && producer.bypass == Bypass::kFma)))) {
        // ptxas uses IABS -> I2F.RP at four on all targets, plus
        // F2FP.UNPACK -> F2F on Hopper/B200 and IADD -> F2I on GB202.
        gap = 4;
    } else if (consumer.collector == Collector::kWideI2f && use.word == 1 &&
               producer.bypass == (gb202 ? Bypass::kFma : Bypass::kAlu)) {
        // The high word comes from SEL on SM90/100 and from an HFMA2
        // zero on SM120. The low word was ready earlier in both cases.
        gap = 4;
    } else if (consumer.collector == Collector::kRelativeReturn &&
               ((use.word == 1 && (producer.bypass == Bypass::kAlu ||
                                   producer.bypass == Bypass::kFma)) ||
                (consumer.architecture == Architecture::kSm100 &&
                 producer.bypass == Bypass::kFma))) {
        // Helpers for integer MMA materialize Ra.hi just four clocks
        // before RET.REL. B200 ptxas also schedules IMAD.MOV -> Ra.lo at W4.
        gap = 4;
    } else if (gb202 && consumer.collector == Collector::kAddress && use.reuse_slot == 1) {
        gap = 1;  // late GPR-base collection, distinct from the UR offset
    } else if (gb202 && consumer.collector == Collector::kSleep) {
        gap = 1;
    } else if (gb202 && consumer.collector == Collector::kMufu) {
        gap = 2;
    } else if (!hopper && consumer.collector == Collector::kMufu &&
               producer.bypass == Bypass::kAlu) {
        gap = 4;  // SM100 FMNMX3 -> MUFU.RCP in cube-map normalization
    } else if (producer.multiply != WidePart::kNone) {
        const bool alu = consumer.bypass == Bypass::kAlu;
        if (producer.multiply == WidePart::kLow)
            gap = alu ? (gb202 ? 3 : 2) : 1;
        else
            gap = alu ? (gb202 ? 5 : 3) : (gb202 ? 4 : 2);
    } else if (producer.wide_addend_gap && consumer.wide_multiply &&
               use.role == Role::kAccumulator && use.word == 1) {
        gap = producer.wide_addend_gap;
    } else if (producer.bypass != consumer.bypass) {
        gap = 5;
    }
    return std::min(producer.until, producer.issued + gap);
}

void forward(WarpState& ws, Dynamic& d, const Access& use) {
    const auto lanes = lanes_for(use, use.role == Role::kGuard ? d.group : d.event.mask);
    for (const auto& p : d.warp->active) {
        if (!p.values || p.access.reg != use.reg) continue;
        const auto overlap = p.latest & lanes;
        if (!overlap || readable(p, *d.plan, use) > d.event.cycle) continue;
        d.overlays.push_back({use.reg, overlap, snapshot(ws, use.reg, overlap)});
        store(ws, use.reg, overlap, *p.values);
    }
}

// Filter PR/UPR bits using the actual mask operand, including a forwarded
// register mask. RZ and URZ select no predicates.
void select_predicates(const WarpState& ws, Dynamic& d) {
    const auto selector = *d.plan->predicate_mask;
    Values values{};
    if (selector.file == RegisterFile::kUniform && selector.index < kNumUrs)
        values.fill(ws.ur[selector.index]);
    if (selector.file == RegisterFile::kGpr && selector.index < 255)
        values = snapshot(ws, selector, d.event.mask);
    for (auto& a : d.accesses) {
        if (a.role == Role::kGuard || (a.reg.file != RegisterFile::kPredicate &&
                                      a.reg.file != RegisterFile::kUniformPredicate))
            continue;
        a.lanes = 0;
        for (unsigned lane = 0; lane < kLanesPerWarp; ++lane)
            if (values[lane] & (1u << a.reg.index)) a.lanes |= 1u << lane;
    }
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
    const auto& control = d.inst->schedule;
    const auto t = e.cycle;
    const bool suppressed = !e.mask && (service == Pipe::kControlState || service == Pipe::kUmma);
    Cycle start = suppressed ? t : std::max(t, plan.sm_shared ? shared : port.next);
    if (plan.packed) start = std::max(start, lite.next);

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
    const auto arch = plan.architecture;
    const bool early_mufu = arch == Architecture::kSm120 &&
                            d.inst->mnemonic == isa::Mnemonic::kMUFU && !plan.custom_read;
    if (plan.late_rf && sources) {
        // GB202 captures the MUFU input on admission. Older requests
        // can postpone the service without extending its WAR window.
        const auto read = std::max(early_mufu ? t : start, sc.late_rf);
        start = std::max(start, read);
        sc.late_rf = read + 2 * sources;
    }
    TensorPipeline::Timing tensor{plan.timing.result_latency};
    if (plan.uses_tmem() && e.mask) tensor = TensorPipeline::timing(plan, ws.ur);
    // UTCCP and UTCSHIFT share ordering with their own warp's MMA stream.
    // An independent LDTM observer can still see a partially updated tile.
    const bool tc = service == Pipe::kUmma || d.inst->mnemonic == isa::Mnemonic::kUTCCP ||
                    d.inst->mnemonic == isa::Mnemonic::kUTCSHIFT;
    auto& tc_start = warp.tensor_service[plan.tmem_pair];
    d.tensor_work = tc && e.mask;
    if (d.tensor_work) start = std::max(start, tc_start);
    if (tensor.turnaround) start = std::max(start, warp.ws_buffers[plan.tmem.buffer]);
    const auto end = start + (tensor.interval ? tensor.interval : plan.timing.issue_interval);
    const bool local_load = arch != Architecture::kSm120 &&
                            (plan.load_path == LoadPath::kShared ||
                             d.inst->mnemonic == isa::Mnemonic::kSHFL);
    if (d.tensor_work) tc_start = end;
    if (tensor.turnaround) warp.ws_buffers[plan.tmem.buffer] = end + tensor.turnaround;
    if (!suppressed) {
        // Admission credits are per subcore. Service at the shared
        // tensor unit and completion at UTCBAR progress independently.
        auto credit = end;
        if (tensor.interval) credit = start + TensorPipeline::credit_return;
        // B200 coalesced LDG reaches its local knee at N=16 with two
        // address GPRs. MUFU admits two, then blocks until clock 12.
        if (!plan.custom_interval) {
            if (arch != Architecture::kSm120 && plan.load_path == LoadPath::kGlobal &&
                sources == 2) credit = start + 3;
            if (local_load) credit = start;
            if (arch == Architecture::kSm100 && d.inst->mnemonic == isa::Mnemonic::kMUFU)
                credit = start + 12;
            if (arch == Architecture::kSm120 && plan.pipe == Pipe::kXU)
                credit = start + 9;
        }
        if (e.mask && plan.load_path != LoadPath::kNone) {
            auto& queue = d.sm->loads[Sm::domain(plan)];
            d.load_collected = std::max(start, queue.available(arch, plan.load_path));
            credit = std::max(credit, d.load_collected);
            d.load_queue = &queue;
        }
        port.reserve(t, end, credit);
        if (plan.sm_shared) shared = end;
    }
    if (plan.packed) lite.reserve(t, end, end);

    // A W1EG dispatch consumes a switch clock even on a lone warp. Larger
    // stalls overlap that clock. Stall=0 drains fixed work, not variable SBs.
    const auto stall = static_cast<unsigned>(std::clamp(control.stall, 0, 15));
    sc.next = t + (control.yield_off ? 1 : 2);
    if (plan.bypass == Bypass::kAlu || plan.bypass == Bypass::kFma ||
        plan.bypass == Bypass::kHalf)
        sc.next = std::max(sc.next, t + std::max(bank[0], bank[1]));
    warp.next = t + std::max(suppressed ? 1u : plan.min_gap, stall);
    // Eight B200 broadcast LDS or SHFL streams on four subcores sustain
    // the two-clock per-warp cadence through N=5. A sibling may occupy
    // the intervening slot on these paths.
    if (local_load && !control.yield_off) {
        sc.next = t + 1;
        warp.next = std::max(warp.next, t + 2);
    }
    d.tmem_first_pair = tensor.first_pair ? start + tensor.first_pair : 0;
    if (suppressed) {
        e.read_release = t;
        e.completion = t + 1;
    } else if (plan.bypass == Bypass::kNone) {
        e.read_release = early_mufu ? t : start + plan.timing.read_latency;
        // The load address is latched before the TMEM service queue.
        // ptxas overwrites URb on the very next clock, without a wait.
        if (plan.collector == Collector::kTmemLoad && !plan.custom_read)
            e.read_release = t;
        if (plan.late_rf && sources) e.read_release = std::max(e.read_release, sc.late_rf);
        e.completion = std::max(start + tensor.latency, e.read_release);
        if (d.load_queue) {
            const auto ready = d.load_queue->earliest(d.load_collected, e.subcore);
            if (!plan.custom_latency)
                e.completion = std::max(e.completion, ready + tensor.latency);
            if (plan.load_path == LoadPath::kShuffle) {
                d.load_queue->submit(arch, plan.load_path, t, d.load_collected, e.subcore, 1);
                d.load_queue = nullptr;
            }
        }
    } else {
        // Fixed schedules use issue-to-use gaps. Backpressure affects issue
        // admission, not the relative forwarding thresholds.
        e.read_release = t + plan.timing.read_latency;
        e.completion = t + plan.timing.result_latency;
    }
    if (plan.control_wait && e.mask) warp.next = std::max(warp.next, e.completion);
    if (e.mask && plan.ordered != Order::kNone) {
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
    if (e.mask && plan.gmma_fence) warp.gmma_fence = t + 6;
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
    }
    return "unknown";
}

}  // namespace

struct Mechanism::Impl {
    Architecture arch;
    MechanismOptions options;
    MechanismReport report;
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

    Impl(Architecture architecture, const MechanismOptions& config)
        : arch(architecture), options(config), shared(config.policy) {}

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

    void check_accesses() {
        auto& d = current;
        for (const auto& access : d.accesses) {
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
                    if (const auto gap = predicate_waw(p, *d.plan)) {
                        if (overlap && now < p.issued + gap)
                            record(HazardKind::kWaw, access.reg, overlap, p.pc,
                                   p.issued + gap, p.sb);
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
            if (access.role == Role::kGuard ||
                (access.role == Role::kSelector && !plan.custom_read)) continue;
            // Sample addresses, descriptors and GB202 FP64 constants
            // before queued GPR collection. For example, libdevice reuses
            // URb/URc directly after DFMA even with redirect requests pending.
            if (!access.write() && access.reg.uniform() && !plan.custom_read && plan.early_uniform)
                continue;
            auto until = access.write() ? destination_time(plan, access, e) : e.read_release;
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
            const auto lanes = lanes_for(access, e.mask);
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
                multiply, plan.wide_addend_gap, plan.tensor, std::move(values)});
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
    : impl_(std::make_unique<Impl>(arch, options)) {}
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
    return schedule(ws, warp, target, linear % 4, plan, m.arch, inst,
                    m.earliest(warp, m.now, group)).issue;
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
    const auto slot = schedule(ws, *d.warp, *d.sm, subcore, *d.plan, m.arch, inst,
                               m.earliest(*d.warp, m.now, group));
    m.now = slot.issue;
    if (d.warp->sleep) {
        for (auto bits = group; bits; bits &= bits - 1) {
            auto& timer = (*d.warp->sleep)[std::countr_zero(bits)];
            if (timer.deadline) timer = {};
        }
    }
    d.missed = slot.missed;
    d.event = {sm, subcore, static_cast<unsigned>(ws.cta_id),
               static_cast<unsigned>(ws.warp_id), 0, pc, slot.issue, 0, 0,
               slot.scoreboard_wait, slot.pipe_wait};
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
    reserve(d, ws);
    m.check_accesses();

    const auto& sched = d.inst->schedule;
    if (d.event.mask) {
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
    const auto duration = LoadQueue::duration(path, e.mask, lanes);
    if (!duration) return;
    queue->submit(d.plan->architecture, path, e.cycle, d.load_collected, e.subcore, duration);
    if (duration == 1 || d.plan->custom_latency) return;
    // One service clock was already included in the scalar latency.
    // This instruction owns the most recent WR claim, after any RD claim.
    e.completion += duration - 1;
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
        ++report.issued;
        report.scoreboard_wait_cycles += d.event.scoreboard_wait;
        report.pipe_wait_cycles += d.event.pipe_wait;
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
    if (!m.current.inst || !m.current.plan->bulk_transfer) return false;
    return m.shared.stage(m.current.event, target.cta_id, offset, words, bytes, reduction);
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
    if (d.plan->bulk_transfer) end = d.event.completion;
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
    issue.first_pair = kind == TmemAccess::kResult ? d.tmem_first_pair : 0;
    issue.observed_load = kind == TmemAccess::kLoad && d.plan->tmem.width &&
                          !d.plan->custom_latency;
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
    out << R"({"issued":)" << issued << R"(,"cycles":)" << cycles
        << R"(,"scoreboard_wait_cycles":)" << scoreboard_wait_cycles
        << R"(,"pipe_wait_cycles":)" << pipe_wait_cycles
        << R"(,"missed_waits":)" << missed_waits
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
        out << R"({"sm":)" << e.sm << R"(,"subcore":)" << e.subcore
            << R"(,"cta":)" << e.cta << R"(,"warp":)" << e.warp
            << R"(,"mask":)" << e.mask << R"(,"pc":)" << e.pc
            << R"(,"cycle":)" << e.cycle << R"(,"read_release":)" << e.read_release
            << R"(,"completion":)" << e.completion
            << R"(,"scoreboard_wait":)" << e.scoreboard_wait
            << R"(,"pipe_wait":)" << e.pipe_wait << '}';
    }
    out << "]}";
    return out.str();
}

}  // namespace semu
