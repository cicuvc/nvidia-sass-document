#pragma once

#include <semu/interpreter/interpreter.hpp>

namespace semu {

Status execute_predicate(WarpState& warp, std::uint32_t mask,
                         const DecodedInstruction& inst, MemoryService& memory);

}  // namespace semu
