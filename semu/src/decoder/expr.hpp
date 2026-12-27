#pragma once

// ISA lookup tables shared by the decoder pipeline and the renderer.
// plan.cpp resolves tables and enum discriminators during variant binding.
// The generated condition and operand-width predicates operate directly
// on words and packed values.

#include <semu/core/architecture.hpp>

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace semu {
namespace isa {
struct EnumDef;
struct TableDef;
}

namespace decoder {

// Precomputed ISA lookup tables built once from the generated data.
struct IsaData {
    Architecture arch;
    const std::uint32_t* opcode_start;
    std::unordered_map<std::string, const isa::EnumDef*> enums;
    std::unordered_map<std::string, const isa::TableDef*> tables;

    // value of `Type@Name` (returns nullopt when unresolvable).
    std::optional<std::int64_t> enum_value(std::string_view type,
                                           std::string_view name) const;
    // name for an enum value (prefers non-INVALID / non-fp8 / non-"no" names),
    // matching the reference disassembler's preference order.
    std::optional<std::string> enum_name(std::string_view type,
                                         std::int64_t value) const;
    std::optional<std::string> enum_first(std::string_view type) const;
    const isa::TableDef* table(std::string_view name) const;
};

// Table row membership + reverse lookup helpers.
// rows: `in` args are comma-joined; returns arg index split.
std::vector<std::string> split_row_args(std::string_view in);

}  // namespace decoder
}  // namespace semu
