#pragma once

#include <cstdint>
#include <optional>

namespace semu {
class DecodedInstruction;
class MemoryService;
struct WarpState;

namespace fast {

// One ordinary LDG/STG warp issue. A declined transfer is side-effect free
// so the scalar interpreter can report the first failing lane normally.
struct GlobalOp {
    std::int32_t displacement;
    std::uint8_t address, data, descriptor, width;
    std::uint8_t guard;
    bool write, sign_extend;

    static std::optional<GlobalOp> lower(const DecodedInstruction&);
    bool execute(WarpState&, std::uint32_t active, MemoryService&) const;
};

}  // namespace fast
}  // namespace semu
