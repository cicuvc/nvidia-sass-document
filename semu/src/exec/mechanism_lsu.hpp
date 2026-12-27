#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <deque>
#include <span>

#include <semu/memory/memory_events.hpp>

namespace semu::mechanism_detail {

enum class LoadPath { kShared, kGlobal, kNone };

// B200 scalar-load burst measurements constrain backlog ahead of service,
// separately from subcore operand collection and eventual register writeback.
// The experiments do not establish a shared queue between LDS and LDG.
class LoadQueue {
    using Cycle = std::uint64_t;
    std::deque<Cycle> starts_;
    Cycle next_ = 0;

public:
    Cycle available(LoadPath path) const {
        const auto credits = path == LoadPath::kShared ? 28u : 30u;
        return starts_.size() < credits ? 0 : starts_[starts_.size() - credits];
    }

    Cycle earliest(Cycle collected) const { return std::max(collected, next_); }

    // A zero mask or a zero-filled load has no downstream transaction.
    static unsigned duration(LoadPath path, std::uint32_t mask,
                             std::span<const LaneByteRange> lanes) {
        std::array<Cycle, 32> keys;
        auto end = keys.begin();
        if (lanes.size() > keys.size()) return 0;
        for (std::size_t i = 0; i < lanes.size(); ++i) {
            const auto& lane = lanes[i];
            if (!(mask & (1u << i)) || !lane.active) continue;
            if (lane.len != 4 || (lane.base & 3)) return 0;
            *end++ = lane.base >> (path == LoadPath::kShared ? 2 : 7);
        }
        if (end == keys.begin()) return 0;
        std::sort(keys.begin(), end);
        end = std::unique(keys.begin(), end);
        if (path == LoadPath::kGlobal) return static_cast<unsigned>(end - keys.begin());

        // Repeated reads of a word broadcast. Distinct words in one bank
        // serialize. Interpolate between +1 conflict-free and +64 at 32 ways.
        std::array<unsigned, 32> banks{};
        unsigned ways = 0;
        for (auto it = keys.begin(); it != end; ++it)
            ways = std::max(ways, ++banks[*it & 31]);
        return ways == 1 ? 1u : 2 * ways;
    }

    void submit(LoadPath path, Cycle issue, Cycle collected, unsigned duration) {
        const auto start = earliest(collected);
        while (!starts_.empty() && starts_.front() <= issue) starts_.pop_front();
        // A 32-way LDS burst blocks at N=30. Its measured 92 clocks include
        // the 5+2 measurement envelope and 64 clocks of data service.
        // Conflict-free LDS has no replay startup. Charging the same 21
        // clocks there would block four broadcast streams at N=8, not N=17.
        const auto startup = path == LoadPath::kGlobal ? 4u : duration > 1 ? 21u : 0u;
        // A request which leaves immediately at the collector handoff has
        // no downstream occupancy, even if still waiting in a local port.
        if (start > collected || startup)
            starts_.push_back(std::max(start + startup, starts_.empty() ? 0 : starts_.back()));
        next_ = start + duration;
    }
};

}  // namespace semu::mechanism_detail
