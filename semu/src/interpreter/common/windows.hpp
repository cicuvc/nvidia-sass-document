#pragma once

#include "checked.hpp"
#include "operands.hpp"

#include <algorithm>
#include <bit>

namespace semu::window {

// Generic-address classification and dereference are separate operations.
// QSPC still finds the matching space outside the allocated part of a window.
inline AddressSpace space(std::uint64_t address) {
    if (address >> 32 == kSharedWindow >> 32) return AddressSpace::kShared;
    if (address - kLocalWindow < kWindowBytes) return AddressSpace::kLocal;
    return AddressSpace::kGlobal;
}

inline std::uint64_t local_base(const WarpState& warp, std::uint64_t linear) {
    constexpr std::uint64_t base = 0x100000000000ull;
    return base + linear * kLanesPerWarp * warp.local.size();
}

// The driver starts the local frame near the high end of the 24-bit window.
// The low offset aliases in LDL/STL are retained for legacy debugger clients.
inline constexpr std::uint32_t local_high = kStackPointer - 0x400;

inline std::uint32_t query(std::uint64_t address, const WarpState& w,
                           std::size_t shared_size, unsigned rank, unsigned cluster_size) {
    constexpr unsigned invalid = 0x80000000u;
    switch (space(address)) {
        case AddressSpace::kShared: {
            const unsigned owner = (address >> 24) & 255;
            const auto offset = address & (kWindowBytes - 1);
            const bool bad = owner >= cluster_size || offset >= w.shared_limit(shared_size);
            return 8u | (owner == rank ? 2u : 0u) | (bad ? invalid : 0u);
        }
        case AddressSpace::kLocal:
            return 4u | (address - kLocalWindow < local_high ? invalid : 0u);
        default: return 1u;
    }
}

// Each 32-bit local word forms a 128-byte stripe in the warp's backing
// allocation. Byte and halfword offsets select a byte *within* the word.
// See tests/asm_construct/probe_lmem_transform.py on H20 and GB202.
inline Status local_transfer(MemoryService& memory, WarpState& w, unsigned lane,
                             std::uint64_t local, MemWidthInfo width, bool load,
                             MemValue& data, GlobalAccess access) {
    if (local < local_high || local >= kWindowBytes || width.bytes > kWindowBytes - local)
        return Status::failure(Error(ErrorCode::kBadAddress, "local frame address out of range"));
    if (local % width.bytes)
        return Status::failure(Error(ErrorCode::kAlignmentViolation, "misaligned local address"));
    const auto first = (local - local_high) & ~std::uint64_t{3};
    const auto offset = first * kLanesPerWarp + 4 * lane + (local & 3);
    const auto step = std::min<std::uint64_t>(4, width.bytes);
    const auto last = offset + (width.bytes - step) * kLanesPerWarp + step - 1;
    if (*w.local_backing > UINT64_MAX - last)
        return Status::failure(Error(ErrorCode::kBadAddress, "local backing address overflow"));
    for (unsigned i = 0; i * 4 < width.bytes; ++i) {
        const auto physical = *w.local_backing + offset + i * 4 * kLanesPerWarp;
        MemValue part{data[i]};
        const MemWidthInfo chunk{step, width.sign_extend};
        auto status = load ? memory.load_global(physical, chunk, part, access) :
                             memory.store_global(physical, chunk, part, access);
        if (!status.ok()) return status;
        if (load) data[i] = part[0];
    }
    return Status::success();
}

// Map accesses through a GETLMEMBASE address back into the simulator's
// private lane windows, including a vector spanning successive lanes.
inline Status backing_transfer(WarpState& w, std::uint64_t physical, MemWidthInfo width,
                               bool load, MemValue& data) {
    if (physical % width.bytes)
        return Status::failure(Error(ErrorCode::kAlignmentViolation, "misaligned local backing"));
    const auto high_bytes = kWindowBytes - local_high;
    const auto limit = std::min<std::uint64_t>(high_bytes, w.local.size()) * kLanesPerWarp;
    if (physical > limit || width.bytes > limit - physical)
        return Status::failure(Error(ErrorCode::kBadAddress, "local backing address out of range"));
    const auto start = w.local.size() - limit / kLanesPerWarp;
    for (unsigned i = 0; i * 4 < width.bytes; ++i) {
        const auto byte = physical + i * 4;
        auto& bytes = w.local_for((byte / 4) % kLanesPerWarp);
        const auto offset = start + (byte / (4 * kLanesPerWarp)) * 4 + (byte & 3);
        const MemWidthInfo chunk{std::min<std::uint64_t>(4, width.bytes), width.sign_extend};
        MemValue part{data[i]};
        auto status = load ? MemoryService::lds(bytes, offset, 0, chunk, part) :
                             MemoryService::sts(bytes, offset, 0, chunk, part);
        if (!status.ok()) return status;
        if (load) data[i] = part[0];
    }
    return Status::success();
}

}  // namespace semu::window
