#pragma once

#include <algorithm>
#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <span>
#include <vector>

#include <semu/core/architecture.hpp>
#include <semu/memory/memory_events.hpp>

namespace semu::mechanism_detail {

enum class LoadPath { kShared, kGlobal, kShuffle, kNone };

// The capacity belongs to the SM. Operand collection and register writeback
// have separate admission limits. GB202 and H800 substitution tests show
// LDS/SHFL traffic competing one-for-one. Keep B200 domains separate until
// equivalent mixed-traffic evidence is available.
class LoadQueue {
    using Cycle = std::uint64_t;
    std::deque<Cycle> starts_;
    Cycle next_ = 0;
    Cycle shared_handoff_ = 0;
    std::array<Cycle, 4> subcore_{};
    std::array<Cycle, 2> paths_{};

    struct TensorReads {
        Cycle start;
        std::array<Cycle, 2> end;
    };
    std::vector<TensorReads> tensor_;
    Cycle bulk_read_ = 0;
    Cycle bulk_write_ = 0;

    // A B200 UBLKCP.G.S stream receives about half of the ordinary
    // read grants while a tensor operand wave is active. At most
    // double the service still left when the wave starts.
    static Cycle missed_grants(Cycle begin, Cycle end, const TensorReads& wave) {
        const auto first = std::max(begin, wave.start);
        if (first >= end || first >= wave.end[0]) return 0;
        return std::min(end - first, (wave.end[0] - first + 1) / 2);
    }

    // Only the saturated multi-stream B200 experiment resolves A and B
    // fetch costs. A lone contender sees very little interference even
    // with a continuous tensor stream. Do not block it for the full tile.
    Cycle vector_turn(Cycle issue, unsigned subcore, unsigned slot, Cycle ready) const {
        if (tensor_.empty()) return ready;
        bool contended = false;
        for (unsigned i = 0; i < subcore_.size(); ++i)
            if (i != subcore && subcore_[i] > issue) contended = true;
        if (!contended) return ready;
        // Grant the tensor read already in progress, then allow one
        // data transaction. A future queued MMA cannot starve a load.
        for (const auto& op : tensor_) {
            if (ready < op.start) break;
            if (ready < op.end[slot]) return op.end[slot];
        }
        return ready;
    }

    static unsigned credits(Architecture arch, LoadPath path) {
        if (arch == Architecture::kSm120) return 16;
        if (arch == Architecture::kSm90) return path == LoadPath::kGlobal ? 27 : 29;
        return path == LoadPath::kShared ? 28 : 30;
    }

    using Words = std::array<Cycle, 32>;

    // An aligned vector occupies an aligned bank group. Two groups
    // overlap precisely when their first banks coincide, and an
    // identical first word implies a broadcast of the entire vector.
    static unsigned passes(const Words& keys, unsigned mask) {
        Words active;
        auto end = active.begin();
        for (auto bits = mask; bits; bits &= bits - 1)
            *end++ = keys[std::countr_zero(bits)];
        std::sort(active.begin(), end);
        end = std::unique(active.begin(), end);
        std::array<unsigned, 32> banks{};
        unsigned ways = 0;
        for (auto it = active.begin(); it != end; ++it)
            ways = std::max(ways, ++banks[*it & 31]);
        return ways;
    }

    static bool mergeable(const Words& word) {
        // Full broadcasts, contiguous power-of-two runs (including
        // rotated runs), and lane pairs sharing bit 1 are routable.
        // Arbitrary permutations with the same bank histogram need more
        // work. Preserve the pass count of each group for other maps.
        bool adjacent = true, rotated = true, bit1 = true;
        for (unsigned lane = 0; lane < 32; lane += 2) {
            adjacent &= word[lane] == word[lane + 1];
            rotated &= word[lane] == word[(lane + 31) % 32];
            bit1 &= word[lane] == word[lane ^ 2] && word[lane + 1] == word[(lane + 1) ^ 2];
        }
        return (adjacent || rotated || bit1) && passes(word, ~0u) == 1;
    }

public:
    // One aggregate 128-byte wavefront per clock, represented by two
    // half-rate slots. A and B together occupy both slots on M128N128.
    // A from TMEM or the collector leaves one slot for regular LDS.
    void tensor_reads(Cycle issue, Cycle start, unsigned interval, unsigned waves,
                      unsigned latency) {
        std::erase_if(tensor_, [=](const auto& op) { return op.end[0] <= issue; });
        // Never revoke a granted load. Tensor reads can move into the
        // pipeline tail, but cannot outlive the instruction's completion.
        const auto limit = start + latency;
        start = std::max({start, paths_[0], paths_[1]});
        if (!tensor_.empty()) start = std::max(start, tensor_.back().end[0]);
        if (start >= limit) return;
        const auto first = std::min(interval, 2 * waves);
        tensor_.push_back({start, {std::min(limit, start + first),
                                   std::min(limit, start + 2 * waves - first)}});
        // Later tensor admissions can displace read grants. Charge
        // those to the next copy without retracting a published event.
        bulk_read_ += missed_grants(issue, bulk_read_, tensor_.back());
    }

    struct Bulk {
        Cycle start = 0;
        Cycle ready = 0;
    };

    // SM100 linear copy experiment, 4 KiB over the same addresses.
    // Model the shared interfaces separately from command admission.
    // G.S waits for the shared read, S.G for arrival from global.
    Bulk bulk_copy(Cycle command, bool store, unsigned blocks, unsigned latency,
                   bool custom_latency) {
        auto& next = store ? bulk_read_ : bulk_write_;
        const auto begin = std::max(command, next);
        const unsigned per_clock = store ? 2 : 8;  // 16-byte blocks
        next = begin + (blocks + per_clock - 1) / per_clock;
        if (store)
            for (const auto& op : tensor_)
                next += missed_grants(begin, next, op);
        if (custom_latency) return {begin, begin + latency};
        return {begin, store ? std::max(command + latency, next) : next + latency};
    }

    Cycle available(Architecture arch, LoadPath path) const {
        const auto n = credits(arch, path);
        return starts_.size() < n ? 0 : starts_[starts_.size() - n];
    }

    bool shared_buffered(Cycle slot) const { return shared_handoff_ > slot; }

    Cycle earliest(Cycle collected, unsigned subcore) const {
        return std::max({collected, next_, subcore_[subcore], std::min(paths_[0], paths_[1])});
    }

    struct Work {
        unsigned duration = 0;
        bool vector128 = false;
    };

    // A zero mask or a zero-filled load has no downstream transaction.
    static Work work(Architecture arch, LoadPath path, std::uint32_t mask,
                     std::span<const LaneByteRange> lanes) {
        Words keys;
        unsigned valid = 0, width = 0;
        if (lanes.size() > keys.size()) return {};
        for (std::size_t i = 0; i < lanes.size(); ++i) {
            const auto& lane = lanes[i];
            if (!(mask & (1u << i)) || !lane.active) continue;
            if (lane.len != 4 && lane.len != 8 && lane.len != 16) return {};
            if ((width && lane.len != width) || lane.base % lane.len) return {};
            width = static_cast<unsigned>(lane.len);
            valid |= 1u << i;
            keys[i] = lane.base >> 2;
        }
        if (!valid) return {};
        if (path == LoadPath::kGlobal) {
            if (width != 4) return {};
            auto end = keys.begin();
            for (auto bits = valid; bits; bits &= bits - 1)
                *end++ = keys[std::countr_zero(bits)] >> 5;
            std::sort(keys.begin(), end);
            return {static_cast<unsigned>(std::unique(keys.begin(), end) - keys.begin())};
        }
        unsigned waves = 0;
        // Only GB202 has evidence of cross-group vector broadcasts.
        // H800 and B200 drain the four 128 B groups of a consecutive
        // LDS.128 separately, with no corresponding merge tests.
        if (arch == Architecture::kSm120 && width > 4 && valid == ~0u && mergeable(keys)) {
            waves = width / 8;
        } else {
            const auto group = 128 / width;
            const auto bits = ~0u >> (32 - group);
            for (unsigned lane = 0; lane < 32; lane += group)
                waves += passes(keys, valid & (bits << lane));
        }
        return {waves == 1 ? 1u : 2 * waves, width == 16};
    }

    // Return the last occupied clock plus one, including any contention.
    Cycle submit(Architecture arch, LoadPath path, Cycle issue, Cycle collected,
                 unsigned subcore, Work request) {
        const auto [duration, vector128] = request;
        auto start = earliest(collected, subcore);
        unsigned slot = paths_[1] < paths_[0];
        const bool split = arch == Architecture::kSm100 &&
                           path == LoadPath::kShared && duration > 1;
        if (split) {
            // Keep the earlier opening for another stream if either
            // path would do. Account for tensor reads on each path.
            const auto grant = [&](unsigned i) {
                const auto ready = std::max(start, paths_[i]);
                return vector128 ? vector_turn(issue, subcore, i, ready) : ready;
            };
            const auto a = grant(0), b = grant(1);
            slot = b < a || (b == a && paths_[1] > paths_[0]);
            start = std::min(a, b);
        }
        if (path == LoadPath::kShared) shared_handoff_ = std::max(shared_handoff_, collected);
        while (!starts_.empty() && starts_.front() <= issue) starts_.pop_front();
        // Effective pressure onset, independent of first result latency.
        // B200 LDS: 92 - 7 (harness) - 64 (service) = 21 clocks. GB202
        // k=2,4,8 LDS bursts constrain the analogous estimate to 25.
        unsigned startup = 0;
        if (path == LoadPath::kGlobal)
            startup = arch == Architecture::kSm100 ? 4 : 4 * (duration - 1);
        else if (duration > 1)
            startup = arch == Architecture::kSm120 ? 25 : 21;
        // A request which leaves immediately at the collector handoff has
        // no downstream occupancy, even if still waiting in a local port.
        // Independent data slots may service a later request first.
        // Admission credits still retire in submission order.
        if (start > collected || startup)
            starts_.push_back(std::max(start + startup, starts_.empty() ? 0 : starts_.back()));
        const auto end = start + duration;
        next_ = end;
        if (path == LoadPath::kShared && duration > 1) {
            // One source stream drains a shared-data wavefront every
            // two clocks. Two or more together approach one per clock.
            // These are virtual service slots, not a physical pipe count.
            paths_[slot] = end;
            subcore_[subcore] = end;
            next_ = (split ? collected : start) + 1;
        }
        return end;
    }
};

}  // namespace semu::mechanism_detail
