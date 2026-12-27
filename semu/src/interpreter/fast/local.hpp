#pragma once

#include <cstdint>
#include <optional>

namespace semu {
class DecodedInstruction;
struct WarpState;

namespace fast {

// Private lane windows only. SETLMEMBASE uses the shared memory backend
// for its interleaved global stripes and must stay in the regular handler.
struct LocalOp {
    std::int32_t displacement;
    std::uint8_t address, uniform, data, width, guard;
    bool write, sign_extend;

    static std::optional<LocalOp> lower(const DecodedInstruction&);
    bool execute(WarpState&, std::uint32_t active) const;
};

}  // namespace fast
}  // namespace semu
