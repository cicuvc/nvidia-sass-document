#pragma once

#include <semu/memory/memory.hpp>

#include <algorithm>
#include <iterator>

namespace semu::mem {

// Non-owning lookup for the allocator and its runtime adapters. Allocate
// can relocate the table. A launch freezes metadata until all workers join.
template<class Table>
auto find_containing(Table& allocations, std::uint64_t va)
    -> decltype(&allocations.front()) {
    const auto it = std::upper_bound(allocations.begin(), allocations.end(), va,
        [](std::uint64_t address, const Allocation& a) { return address < a.base.va; });
    if (it == allocations.begin()) return nullptr;
    auto& a = *std::prev(it);
    return a.alive && va - a.base.va < a.size ? &a : nullptr;
}

inline StatusOr<AllocationId> live_id(const MemoryAllocator& allocator, DevicePtr base) {
    auto* a = find_containing(allocator.allocations(), base.va);
    if (!a || a->base != base)
        return StatusOr<AllocationId>::failure(Error::not_found(
            "no live allocation at base 0x" + std::to_string(base.va)));
    return StatusOr<AllocationId>::success(a->id);
}

}  // namespace semu::mem
