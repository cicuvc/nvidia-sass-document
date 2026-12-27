#pragma once

#include <concepts>
#include <cstdint>

namespace semu {

// CTA-only instructions accept a byte offset or a pointer tagged with the
// current cluster rank. Leave foreign ranks and overflow bits intact so the
// normal window bounds check rejects them. DSMEM uses resolve_shared_target.
template <std::unsigned_integral T>
constexpr T cta_shared_offset(T address, std::uint64_t rank) {
    return (address >> 24) == rank ? address & 0x00ffffffu : address;
}

}  // namespace semu
