#pragma once

#include <cstdint>
#include <optional>
#include <span>

namespace semu {
class DecodedInstruction;
struct WarpState;

namespace fast {

// Local shared memory only. Resolve the entire warp before committing
// any bytes so a fault can replay in lane order in the regular handler.
struct SharedOp {
    std::int32_t displacement;
    std::uint8_t address, uniform, data, width, scale, guard;
    bool write, sign_extend;

    static std::optional<SharedOp> lower(const DecodedInstruction&);
    bool execute(WarpState&, std::uint32_t active, std::span<std::uint8_t>) const;
};

}  // namespace fast
}  // namespace semu
