#pragma once

// The encoding DSL and FORMAT are immutable. Bind names, literals and reverse
// tables once, leaving bit extraction and checks on the per-word path.

#include <array>
#include <cstdint>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

#include <isa_data.hpp>

#include "expr.hpp"

namespace semu::decoder {

// Zero is the absent value. Slots 1..nfields hold unscaled physical fields.
// Logical slots follow them, shared by legality checks, operands and flags.
using ValueId = std::uint32_t;

struct Assignment {
    ValueId dest;
    std::int64_t value;
};

struct ReverseTable {
    struct Row {
        std::uint64_t encoded;
        std::vector<Assignment> assignments;
    };
    std::string name;
    std::vector<Row> rows;
    std::string error;
};

struct FieldAction {
    enum class Kind { kIgnore, kLiteral, kCopy, kWordOffset, kIdentical, kTable };
    Kind kind = Kind::kIgnore;
    ValueId dest = 0;
    std::int64_t literal = 0;
    const isa::EnumDef* discriminator = nullptr;
    std::string_view name;
    std::uint32_t index = 0;  // IDENTICAL target list or reverse table
};

struct SlotBinding {
    enum class Kind { kPlain, kSigned, kUniform, kBound, kBindless };
    Kind kind = Kind::kPlain;
    ValueId source = 0;
    ValueId fallback = 0;
    bool table_default = false;  // nonnumeric reverse row argument reads as 0
    ValueId bank = 0;
    ValueId offset = 0;
    std::array<ValueId, 4> flags{};  // negate, absolute, not, invert
    const isa::Field* field = nullptr;  // width and scale of immediates
};

struct DecodePlan {
    std::vector<FieldAction> fields;
    std::vector<std::vector<ValueId>> identical;
    std::vector<ReverseTable> tables;
    std::vector<ValueId> conditions;
    std::unordered_map<std::string_view, SlotBinding> slots;
    ValueId dst_wr_sb = 0, src_rel_sb = 0, req_bit_set = 0, opex = 0;
    ValueId uniform_guard = 0;
    ValueId size = 0;

    const SlotBinding& slot(std::string_view name) const {
        static const SlotBinding absent{};
        auto it = slots.find(name);
        return it == slots.end() ? absent : it->second;
    }
};

// Variants have disjoint indices even when two targets share an opcode.
const DecodePlan& plan_for(const IsaData& data, const isa::Variant& variant);

}  // namespace semu::decoder
