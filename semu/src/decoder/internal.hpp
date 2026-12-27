#pragma once

// Internal decoder plumbing shared between decoder.cpp (pipeline) and
// render.cpp (disassembly rendering).  Not a public API.

#include <array>
#include <cstdint>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <vector>

#include <semu/decoder/decoder.hpp>
#include <semu/core/word.hpp>

#include "plan.hpp"

namespace semu {

struct DecodeCtx {
    using Value = std::optional<std::int64_t>;

    DecodeCtx(const decoder::IsaData& target, const isa::Variant& variant, Word128 bits)
        : data(target), plan(decoder::plan_for(target, variant)), word(bits),
          overflow(plan.size > local.size() ? plan.size : 0),
          values(overflow.empty() ? local.data() : overflow.data(), plan.size) {}
    DecodeCtx(const DecodeCtx&) = delete;
    DecodeCtx& operator=(const DecodeCtx&) = delete;

    Value get(const decoder::SlotBinding& slot) const {
        if (values[slot.source]) return values[slot.source];
        if (slot.table_default) return 0;
        return values[slot.fallback];
    }

    std::int64_t read(decoder::ValueId id, std::int64_t dflt = 0) const {
        return values[id].value_or(dflt);
    }

    const decoder::IsaData& data;
    const decoder::DecodePlan& plan;
    Word128 word;
    // All current variants fit on the stack. Keep a fallback for larger
    // encodings and distinguish absent values from explicitly encoded zeros.
    std::array<Value, 64> local{};
    std::vector<Value> overflow;
    std::span<Value> values;
};

// Render a fully-decoded variant into a DecodedInstruction (render.cpp).
std::unique_ptr<DecodedInstruction> render_instruction(const isa::Variant* v,
                                                       Word128 word,
                                                       const DecodeCtx& ctx);

// Render the normalized disassembly text for an already-decoded instruction
// (render.cpp).  Needs the variant + decode context to re-render operands.
// `full` includes the guard predicate + schedule bracket.
std::string render_disasm_text(const isa::Variant* v, const DecodeCtx& ctx,
                               const DecodedInstruction& inst, bool full);


}  // namespace semu
