#pragma once

#include "operands.hpp"

namespace semu {
Status execute_sfu(WarpState&, std::uint32_t, const DecodedInstruction&, MemoryService&);
}
