#pragma once

#include <bit>
#include <cstdint>
#include <cstring>

#include <semu/interpreter/interpreter.hpp>

#include "internal.hpp"

namespace semu::fast {

inline std::uint32_t guarded_lanes(const WarpState& warp, std::uint32_t active, unsigned guard) {
    const unsigned p = guard & 7;
    const bool invert = guard & kInvert;
    if (p == kTrue) return invert ? 0 : active;
    for (auto bits = active; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        if (warp.threads[lane].pred[p] == invert) active &= ~(1u << lane);
    }
    return active;
}

// LDS/STS and LDL/STL transfer the same register groups. Resolve and
// validate all addresses before calling this helper. Keep scalar lane
// order even when several stores name the same shared bytes.
template<class Op, class Address>
bool transfer_lanes(const Op& op, WarpState& warp, std::uint32_t active, Address address) {
    auto transfer = [&]<unsigned N>() {
        for (auto bits = active; bits; bits &= bits - 1) {
            const auto lane = std::countr_zero(bits);
            auto* bytes = address(lane);
            auto* r = warp.threads[lane].gpr.data() + op.data;
            if (op.write) {
                if (op.data == kZero) std::memset(bytes, 0, N);
                else std::memcpy(bytes, r, N);
            } else if constexpr (N < 4) {
                std::uint32_t value = 0;
                std::memcpy(&value, bytes, N);
                const auto sign = op.sign_extend ? 1u << (N * 8 - 1) : 0;
                *r = (value ^ sign) - sign;
            } else {
                std::memcpy(r, bytes, N);
            }
        }
    };
    switch (op.width) {
        case 1: transfer.template operator()<1>(); break;
        case 2: transfer.template operator()<2>(); break;
        case 4: transfer.template operator()<4>(); break;
        case 8: transfer.template operator()<8>(); break;
        case 16: transfer.template operator()<16>(); break;
        default: return false;
    }
    return true;
}

}  // namespace semu::fast
