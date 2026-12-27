#pragma once

// Live state shared by scheduling, register visibility and issue. Static
// decoded plans live separately in mechanism_internal.hpp.
#include "mechanism_internal.hpp"
#include "mechanism_frontend.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <deque>
#include <memory>
#include <optional>
#include <vector>

#include <semu/interpreter/interpreter.hpp>

namespace semu::mechanism_detail {

using Cycle = std::uint64_t;
using Mask = std::uint32_t;
using Values = std::array<std::uint32_t, kLanesPerWarp>;
inline constexpr Mask all_lanes = 0xffffffffu;
inline constexpr unsigned boards = 6;
// SM90 TABLE_TRUE(GMMA_SCOREBOARD), distinct from the six ordinary SBs.
inline constexpr int gmma_visibility = 6;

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
    Cycle udp_next = 0;
    Cycle uniform_read = 0;
    bool udp_overlap = false;
    Cycle scalar_after_packed = 0;
    Cycle continue_at = 0;
    std::uint64_t continue_warp = 0;
    std::uint64_t reuse_owner = 0;
    Cycle late_rf = 0;
    std::optional<std::uint64_t> handoff;
    std::array<Port, index(Pipe::kCount)> ports;
};

// A producer's spacing (UTCCP, B2R) can exceed the duration of an SM
// grant. A later dispatch by another warp can fill a gap between two
// reservations. Subcore credits bound the number of outstanding slots.
struct ReservationQueue {
    struct Slot { Cycle start, end; };
    std::vector<Slot> active;

    Cycle reserve(Cycle now, Cycle start, unsigned span) {
        auto it = active.begin();
        while (it != active.end() && it->end <= now) ++it;
        it = active.erase(active.begin(), it);
        while (it != active.end() && it->start < start + span) {
            start = std::max(start, it->end);
            ++it;
        }
        active.insert(it, Slot{start, start + span});
        return start;
    }
};

struct Sm {
    ReservationQueue copies, barrier_reads;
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
    bool register_copy;
    bool vote_input;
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
    FetchCursor fetch;
    Cycle next = 0;
    Cycle next_packed = 0;
    Cycle next_state_read = 0;
    Cycle next_barrier_read = 0;
    Mask yielded = 0;
    Mask previous_group = 0;
    std::uint64_t fallthrough = 0;
    bool handoff_group = false;
    struct NamedWait {
        Cycle issued = 0;
        Cycle release = 0;  // 0 inactive, UINT64_MAX awaiting CTA completion
        bool deferred = false;
        bool previous_end_group = false;
    } named;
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
    struct {
        Cycle pc = 0;
        Cycle ready = 0;
    } gmma_fence;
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
    Cycle barrier_wait = 0;
    unsigned missed = 0;
};

struct Saved {
    Register reg;
    Mask lanes;
    Values values{};
};

struct Dynamic {
    Fetch fetch{};
    const DecodedInstruction* inst = nullptr;
    const Plan* plan = nullptr;
    Warp* warp = nullptr;
    Sm* sm = nullptr;
    Mask group = 0;
    unsigned missed = 0;
    unsigned missed_requests = 0;
    int missed_group = -1;
    Cycle tensor_start = 0;
    Cycle tmem_first_pair = 0;
    LoadQueue* load_queue = nullptr;
    Cycle load_collected = 0;
    Cycle load_delay = 0;
    bool tmem_store = false;
    bool tensor_work = false;
    std::optional<MechanismIssue> helper_copy;
    Mask local_lanes = 0;
    std::optional<std::uint64_t> old_backing;
    MechanismIssue event;
    std::vector<Access> accesses;
    std::vector<Saved> overlays;
    std::vector<Saved> outputs;
    std::optional<MechanismHazard> trap;

    bool early_bgmma() const {
        return plan->bgmma_sr && event.mask == all_lanes && event.warp % 4 == 0 &&
               event.cycle < warp->gmma_fence.ready;
    }
};

// Register access, dependency timing and optional stale-value forwarding.
Mask lanes_for(const Access& access, Mask lanes);
Values snapshot(const WarpState& w, Register reg, Mask mask);
void restore(WarpState& w, const std::vector<Saved>& saved);
void retire(WarpState& ws, Warp& warp, Cycle now);
Cycle destination_time(const Plan& plan, const Access& output, const MechanismIssue& issue);
bool holds_vote_input(const Access& access, const Plan& plan);
unsigned predicate_write_gap(const Pending& prior, const Plan& next);
Cycle readable(const Pending& producer, const Plan& consumer, const Access& use);
void forward(WarpState& ws, Dynamic& d, const Access& use);
void select_predicates(const WarpState& ws, Dynamic& d);

// Preview is side-effect free. Reserve service only after selecting a warp.
Slot schedule(const WarpState& ws, const Warp& warp, const Sm& sm, unsigned subcore,
              const Plan& plan, Architecture arch, const DecodedInstruction& inst,
              Cycle now);
void reserve(Dynamic& d, const WarpState& ws);

}  // namespace semu::mechanism_detail
