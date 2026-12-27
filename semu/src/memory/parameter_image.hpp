#pragma once

#include <semu/cubin/cubin.hpp>
#include <semu/memory/memory.hpp>

#include <algorithm>
#include <array>

namespace semu::mem {

// ptxas lowers %gridid to a 64-bit constant0 load on all three targets.
inline constexpr unsigned grid_id_slot(Architecture arch) {
    return arch == Architecture::kSm90 ? 0x30u : 0x140u;
}

// Some hand-built cubins have KPARAM records and no CBANK_PARAM_SIZE.
// Keep __grid_constant__ bounds identical for both launch frontends.
inline std::uint32_t parameter_bytes(const Kernel& kernel) {
    std::uint64_t end = kernel.meta.cbank_param_size;
    for (const auto& p : kernel.meta.params)
        end = std::max(end, std::uint64_t{p.offset} + p.size);
    const auto layout = constant_layout(kernel.architecture);
    return static_cast<std::uint32_t>(std::min(end, layout.size - layout.param_base));
}

inline std::array<std::uint64_t, 2> parameter_pointers(Architecture arch, std::uint32_t bytes) {
    const auto begin = kGridConstantWindow + architecture_info(arch).param_base;
    return {begin, begin + bytes};
}

}  // namespace semu::mem
