#pragma once

#include <cstdint>
#include <optional>

namespace semu {
struct CtaState;
class DecodedInstruction;
struct LaunchEnv;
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

// S2R / S2UR coordinates are read at execution time. SETCTAID may change them
// without changing the scheduler's CTA index.
struct IndexOp {
    std::uint8_t sr, destination;
    bool uniform;

    static std::optional<IndexOp> lower(const DecodedInstruction&);
    void execute(WarpState&, std::uint32_t mask, const LaunchEnv&, const CtaState&) const;
};

}  // namespace fast
}  // namespace semu
