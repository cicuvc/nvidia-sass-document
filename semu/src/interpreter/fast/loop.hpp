#pragma once

#include "internal.hpp"

#include <vector>

namespace semu {
struct Kernel;
struct WarpState;

namespace fast {

struct Target {
    bool split = false;
    std::uint32_t backedge = 0;  // index of a direct BRA to this earlier PC
};

std::vector<Target> branch_targets(const Kernel&);

// A direct backedge around a pure vector block. Its instruction count
// includes the branch and the optional uniform counter/compare, which are
// executed once per warp outside the lane-wise arithmetic.
struct Loop {
    std::uint32_t span = 0;
    std::uint32_t increment = 0;
    std::uint8_t counter = kZero;
    std::uint8_t predicate = 0;
    bool inverted = false;
    bool uniform = false;
    bool independent_counter = false;
    std::uint8_t lhs = 0;
    Source rhs{};
    std::uint8_t compare = 0;

    static std::optional<Loop> lower(const Kernel&, std::size_t start,
                                     std::size_t end, FastFpFallback,
                                     std::vector<Op>& body);

    // Return the subset taking the branch. Also refresh loop-carried
    // predicates for guarded arithmetic in the next iteration.
    std::uint32_t branch(WarpState&, Tile&, std::uint32_t active) const;
};

}  // namespace fast
}  // namespace semu
