#pragma once

#include <cstdint>
#include <string_view>

namespace semu::array_query {

// CUDA 13.1 and 13.4 ptxas emit an unsigned 32-bit byte offset from
// index * relocated_stride + attribute. Give each table its own 4 GiB
// interval outside the parameter, synchronization and module windows.
// These virtual bases and strides are simulator choices.
struct Table {
    std::string_view symbol;
    unsigned flag;
    std::uint32_t stride;
    std::uint32_t hopper_slot;
    std::uint32_t blackwell_slot;
    std::uint64_t base;
};

inline constexpr Table kTexture{
    ".nv.unified.texrefDescSize", 1, 64, 0xf0, 0x150, 0x700100000000ull};
inline constexpr Table kSurface{
    ".nv.surfrefDescSize", 2, 32, 0x100, 0x160, 0x700200000000ull};

// PTX selects either unified or independent texture mode per module.
// Both use the same image table slot with different attribute offsets.
inline constexpr Table kIndependentTexture{
    ".nv.independent.texrefDescSize", 4, 64, 0xf0, 0x150, kTexture.base};
inline constexpr Table kSampler{
    ".nv.independent.samplerrefDescSize", 8, 32, 0xf8, 0x158, 0x700300000000ull};
inline constexpr const Table* kTables[]{&kTexture, &kSurface, &kIndependentTexture, &kSampler};
inline constexpr unsigned kIndependent = 16;  // EIATTR_TEXMODE_INDEPENDENT, even without txq

constexpr bool owns(std::uint64_t address) {
    return address - kTexture.base < (3ull << 32);
}

}  // namespace semu::array_query
