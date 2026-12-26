#pragma once

#include <semu/interpreter/interpreter.hpp>

namespace semu {

Status execute_packed(WarpState& ws, std::uint32_t mask, const DecodedInstruction& inst,
                      MemoryService& memory, ExecutionMode mode, std::optional<Fault>* fault);

}  // namespace semu
