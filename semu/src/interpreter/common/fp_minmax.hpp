#pragma once

#include <semu/fp/fp.hpp>

namespace semu::fp {

struct Selection32 {
    std::uint32_t bits;
    bool first;
};

// Compare by bit order to preserve signed zeros and subnormals even if the
// host has DAZ enabled. A NaN loses to a number unless .NaN was requested.
inline Selection32 select32(std::uint32_t a, std::uint32_t b, bool minimum, bool propagate) {
    const bool an = (a & 0x7fffffffu) > 0x7f800000u;
    const bool bn = (b & 0x7fffffffu) > 0x7f800000u;
    if (an || bn) {
        if (propagate || (an && bn)) return {kCanonicalNan32, an};
        return {an ? b : a, !an};
    }
    const auto order = [](std::uint32_t x) {
        return x & 0x80000000u ? ~x : x ^ 0x80000000u;
    };
    const bool first = minimum ? order(a) <= order(b) : order(a) >= order(b);
    return {first ? a : b, first};
}

}  // namespace semu::fp
