#pragma once

#include <cstddef>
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
    std::uint8_t matrices = 0;  // 1/2/4 complete 8x8 matrices for LDSM/STSM.16
    bool transpose = false;

    static std::optional<SharedOp> lower(const DecodedInstruction&);
    bool execute(WarpState&, std::uint32_t active, std::span<std::uint8_t>) const;

private:
    bool transfer_matrix(WarpState&, std::span<std::uint8_t>, std::size_t bound) const;
};

}  // namespace fast
}  // namespace semu
