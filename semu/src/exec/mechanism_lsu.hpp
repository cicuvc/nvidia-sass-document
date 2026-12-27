#pragma once

#include <algorithm>
#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <span>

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
    Cycle available(Architecture arch, LoadPath path) const {
        const auto n = credits(arch, path);
        return starts_.size() < n ? 0 : starts_[starts_.size() - n];
    }

    bool shared_buffered(Cycle slot) const { return shared_handoff_ > slot; }

    Cycle earliest(Cycle collected, unsigned subcore) const {
        return std::max({collected, next_, subcore_[subcore], std::min(paths_[0], paths_[1])});
    }

    // A zero mask or a zero-filled load has no downstream transaction.
    static unsigned duration(Architecture arch, LoadPath path, std::uint32_t mask,
                             std::span<const LaneByteRange> lanes) {
        Words keys;
        unsigned valid = 0, width = 0;
        if (lanes.size() > keys.size()) return 0;
        for (std::size_t i = 0; i < lanes.size(); ++i) {
            const auto& lane = lanes[i];
            if (!(mask & (1u << i)) || !lane.active) continue;
            if (lane.len != 4 && lane.len != 8 && lane.len != 16) return 0;
            if ((width && lane.len != width) || lane.base % lane.len) return 0;
            width = static_cast<unsigned>(lane.len);
            valid |= 1u << i;
            keys[i] = lane.base >> 2;
        }
        if (!valid) return 0;
        if (path == LoadPath::kGlobal) {
            if (width != 4) return 0;
            auto end = keys.begin();
            for (auto bits = valid; bits; bits &= bits - 1)
                *end++ = keys[std::countr_zero(bits)] >> 5;
            std::sort(keys.begin(), end);
            return static_cast<unsigned>(std::unique(keys.begin(), end) - keys.begin());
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
        return waves == 1 ? 1u : 2 * waves;
    }

    void submit(Architecture arch, LoadPath path, Cycle issue, Cycle collected,
                unsigned subcore, unsigned duration) {
        const auto start = earliest(collected, subcore);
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
        next_ = start + duration;
        if (path == LoadPath::kShared && duration > 1) {
            // One source stream drains a shared-data wavefront every
            // two clocks. Two or more together approach one per clock.
            // These are virtual service slots, not a physical pipe count.
            const auto [first, last] = std::minmax_element(paths_.begin(), paths_.end());
            // B200: a burst from one subcore can reserve a train of
            // future wavefronts. If either path would do, reuse the
            // busier one. Keep the earlier opening for another stream.
            const bool split = arch == Architecture::kSm100;
            *(split && *last <= start ? last : first) = next_;
            subcore_[subcore] = next_;
            next_ = (split ? collected : start) + 1;
        }
    }
};

}  // namespace semu::mechanism_detail
