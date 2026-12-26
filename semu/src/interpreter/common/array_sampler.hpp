#pragma once

#include <semu/memory/array.hpp>
#include <semu/memory/memory_service.hpp>

namespace semu::array {

struct Request {
    unsigned dimensions = 1;
    std::uint32_t layer = 0;
    std::array<double, 3> coordinates{};
    std::array<int, 3> offset{};
    bool cube = false;
    bool integer = false;
    int gather = -1;
    double lod = 0;
};

// At most two 2x2x2 trilinear footprints. Retain actual addresses so L2,
// races and watchpoints see the same bytes that supplied each result.
struct Result {
    MemValue value{};
    bool resident = true;
    unsigned count = 0;
    std::array<std::uint64_t, 16> addresses{};
};

bool resident(const ArrayLevel& level, std::uint64_t x, unsigned y, std::uint64_t z);
MemValue unpack(const ArrayView& view, const MemValue& raw);
MemValue pack(const ArrayView& view, const MemValue& values);
Status sample(MemoryService& memory, const GlobalAccess& access,
              const ArrayView& view, Request request, Result& out);

}  // namespace semu::array
