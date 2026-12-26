#pragma once

#include <array>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <string_view>

namespace semu {

// Architecture belongs to the image. No process-wide target state is needed
// when kernels for different devices run on the same host.
enum class Architecture : std::uint16_t { kSm90 = 90, kSm100 = 100, kSm120 = 120 };

struct ArchitectureInfo {
    Architecture arch;
    std::string_view name;
    std::uint32_t param_base;
    std::uint32_t default_cdesc;
    std::uint32_t block_dim;
    std::uint32_t grid_dim;
    std::uint32_t stack_pointer;
    // Two consecutive 64-bit slots hold the parameter base and limit.
    constexpr std::uint32_t param_pointer_slot() const {
        return arch == Architecture::kSm90 ? 0x198u : 0x348u;
    }
};

// CUDA's launch constant region differs between Hopper and Blackwell.
// Keep this table in sync with assembler/arch.py.
inline constexpr std::array<ArchitectureInfo, 3> kArchitectures{{
    {Architecture::kSm90, "sm90", 0x210, 0x208, 0x000, 0x00c, 0x028},
    {Architecture::kSm100, "sm100", 0x380, 0x358, 0x360, 0x370, 0x37c},
    {Architecture::kSm120, "sm120", 0x380, 0x358, 0x360, 0x370, 0x37c},
}};

constexpr const ArchitectureInfo& architecture_info(Architecture arch) {
    for (const auto& info : kArchitectures)
        if (info.arch == arch) return info;
    throw std::invalid_argument("unsupported GPU architecture");
}

constexpr std::optional<Architecture> parse_architecture(std::string_view name) {
    if (name.starts_with("sm")) {
        name.remove_prefix(2);
        if (name.starts_with('_')) name.remove_prefix(1);
    }
    if (name.ends_with('a')) name.remove_suffix(1);
    for (const auto& info : kArchitectures)
        if (info.name.substr(2) == name) return info.arch;
    return std::nullopt;
}

}  // namespace semu
