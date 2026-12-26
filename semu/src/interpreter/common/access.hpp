#pragma once

#include "operands.hpp"

namespace semu {

// SEM/SCO have the same meaning for the scalar global and cp.async paths.
// Descriptor operands name a pair of uniform registers on all three targets.
inline GlobalAccess global_access(const Operands& ops) {
    GlobalAccess access;
    const auto scope = ops.value("sco");
    const auto order = ops.value("sem", 1);
    if (scope >= 0 && scope <= 5) access.scope = static_cast<AccessScope>(scope);
    if (order >= 0 && order <= 3) access.order = static_cast<AccessOrder>(order);
    if (ops.modifier_type("sco") == "SYSONLY") access.scope = AccessScope::kSystem;
    if (ops.modifier_type("sem") == "STRONGONLY") access.order = AccessOrder::kStrong;
    if (ops.find({"memoryDescriptor"}))
        access.descriptor.va = ops.u64(ops.find({"Ra_URd", "Ra_URc", "Ra_URb"}), 0);
    return access;
}

}  // namespace semu
