#pragma once

#include <semu/interpreter/interpreter.hpp>

namespace semu {

Status execute_fp_vector(WarpState& ws, std::uint32_t mask, const DecodedInstruction& inst,
                         MemoryService& memory, const RunOptions& options,
                         FastExecutionStats& stats, std::optional<Fault>* fault);

}  // namespace semu
