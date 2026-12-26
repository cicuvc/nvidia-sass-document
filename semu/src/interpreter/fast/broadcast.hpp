#pragma once

#include <cstdint>
#include <optional>

namespace semu {
class DecodedInstruction;
class MemoryService;
struct WarpState;

namespace fast {

// Direct constant-bank loads only. The launch supplies memory and therefore
// the actual value. The shared plan retains no launch parameter data.
struct Broadcast {
    std::uint32_t displacement;
    std::uint8_t bank, destination, size;
    bool uniform;

    static std::optional<Broadcast> lower(const DecodedInstruction&);
    bool execute(WarpState&, std::uint32_t mask, MemoryService&) const;
};

}  // namespace fast
}  // namespace semu
