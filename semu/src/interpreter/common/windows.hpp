#pragma once

#include "checked.hpp"
#include "operands.hpp"

#include <algorithm>
#include <bit>
#include <optional>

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

// GB202 while varying EIATTR_FRAME_SIZE and EIATTR_MIN_STACK_SIZE:
// the stack pointer stays fixed, but SR_LMEMHIOFF moves down in 16 B units
// once the requested frame exceeds 1 KiB. MAX_STACK_SIZE can be a sentinel.
// See tests/local_frames.py. The simulator has no context-wide stack limit.
struct LocalFrame {
    std::uint32_t lower;
    std::uint32_t bytes() const { return kWindowBytes - lower; }
    static std::uint32_t required(const KernelMetadata& meta) {
        return std::max({0x400u, meta.frame_size, meta.min_stack_size});
    }
    explicit LocalFrame(const KernelMetadata& meta)
        : lower((kStackPointer - std::min(kStackPointer, required(meta))) & ~15u) {}
};

inline std::uint32_t query(std::uint64_t address, const WarpState& w, LocalFrame frame,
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
            return 4u | (address - kLocalWindow < frame.lower ? invalid : 0u);
        default: return 1u;
    }
}

// Each 32-bit local word forms a 128-byte stripe in the warp's backing
// allocation. Byte and halfword offsets select a byte *within* the word.
// See tests/asm_construct/probe_lmem_transform.py on H20 and GB202.
inline Status local_transfer(MemoryService& memory, std::uint64_t backing, LocalFrame frame, unsigned lane,
                             std::uint64_t local, MemWidthInfo width, bool load,
                             MemValue& data, GlobalAccess access) {
    if (local < frame.lower || local >= kWindowBytes || width.bytes > kWindowBytes - local)
        return Status::failure(Error(ErrorCode::kBadAddress, "local frame address out of range"));
    if (local % width.bytes)
        return Status::failure(Error(ErrorCode::kAlignmentViolation, "misaligned local address"));
    const auto first = (local - frame.lower) & ~std::uint64_t{3};
    const auto offset = first * kLanesPerWarp + 4 * lane + (local & 3);
    const auto step = std::min<std::uint64_t>(4, width.bytes);
    const auto last = offset + (width.bytes - step) * kLanesPerWarp + step - 1;
    if (backing > UINT64_MAX - last)
        return Status::failure(Error(ErrorCode::kBadAddress, "local backing address overflow"));
    // Check every destination stripe before writing the first one.
    if (!load && width.bytes > 4) {
        for (unsigned i = 0; i * 4 < width.bytes; ++i)
            if (!memory.global_mapped(backing + offset + i * 4 * kLanesPerWarp, step))
                return Status::failure(Error(ErrorCode::kBadAddress, "unmapped local stripe"));
    }
    for (unsigned i = 0; i * 4 < width.bytes; ++i) {
        const auto physical = backing + offset + i * 4 * kLanesPerWarp;
        MemValue part{data[i]};
        const MemWidthInfo chunk{step, width.sign_extend};
        auto status = load ? memory.load_global(physical, chunk, part, access) :
                             memory.store_global(physical, chunk, part, access);
        if (!status.ok()) return status;
        if (load) data[i] = part[0];
    }
    return Status::success();
}

// Outgoing device-call arguments may live on the issuer's regular
// lane-local stack or in a striped SETLMEMBASE allocation. On success,
// address is the debugger offset, matching LDL on the selected backing.
inline Status read_local_argument(MemoryService& memory, WarpState& w, LocalFrame frame,
                                  const std::optional<std::uint64_t>& backing, unsigned lane,
                                  std::uint64_t& address, MemWidthInfo width, MemValue& out) {
    if (!width.bytes || address < frame.lower || address >= kWindowBytes ||
        width.bytes > kWindowBytes - address)
        return Status::failure(Error(ErrorCode::kBadAddress, "call argument outside local frame"));
    if (address % width.bytes)
        return Status::failure(Error(ErrorCode::kAlignmentViolation, "misaligned local argument"));
    if (backing)
        return local_transfer(memory, *backing, frame, lane, address, width, true, out, {});
    auto& local = w.local_for(lane);
    if (local.size() < kWindowBytes) {
        const auto start = kWindowBytes - local.size();
        if (address < start)
            return Status::failure(Error(ErrorCode::kBadAddress, "call frame not allocated"));
        address -= start;
    }
    return MemoryService::lds(local, address, 0, width, out);
}

// Map accesses through a GETLMEMBASE address back into the simulator's
// private lane windows, including a vector spanning successive lanes.
inline Status backing_transfer(WarpState& w, LocalFrame frame, std::uint64_t physical, MemWidthInfo width,
                               bool load, MemValue& data) {
    if (physical % width.bytes)
        return Status::failure(Error(ErrorCode::kAlignmentViolation, "misaligned local backing"));
    const auto limit = std::min<std::uint64_t>(frame.bytes(), w.local.size()) * kLanesPerWarp;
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
