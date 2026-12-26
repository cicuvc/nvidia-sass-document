#include <semu/decoder/decoded_access.hpp>
#include "operands.hpp"


namespace semu {

Operands::Value Operands::find(std::initializer_list<const char*> roles) const {
    for (const auto* name : roles)
        if (auto v = shape::op_lookup(inst_, name)) return v;
    return nullptr;
}

Operands::Value Operands::at(unsigned pos) const {
    if (pos >= inst_.n_ops || inst_.shape_variant >= isa::kNumVariants) return nullptr;
    return shape::operand_field(inst_.shape_variant, &inst_, pos);
}

std::string_view Operands::modifier_type(std::string_view name) const {
    if (inst_.shape_variant >= isa::kNumVariants) return {};
    const auto& variant = isa::kVariants[inst_.shape_variant];
    for (unsigned i = 0; i < variant.nslots; ++i) {
        const auto& slot = variant.slots[i];
        if (slot.modifier && slot.name == name) return slot.type;
    }
    return {};
}

std::int64_t Operands::value(const char* name, std::int64_t fallback) const {
    return static_cast<std::int64_t>(shape::slot_value(inst_, name).value_or(fallback));
}

Status Operands::resolve(unsigned constant_bytes) {
    if (inst_.architecture != Architecture::kSm90) return Status::success();
    // A single ALU issue can source at most one constant from the CBU.
    for (unsigned i = 0; i < inst_.n_ops; ++i) {
        auto v = at(i);
        if (!v || !shape::is_constant(*v)) continue;
        auto off = shape::constant_offset(*v);
        auto bank = shape::constant_bank(*v);
        if (kind(v) == Kind::kBindlessConstant) {
            if (bank >= kNumUrs - 1)
                return Status::failure(Error::invalid_argument("invalid CX descriptor pair"));
            const auto handle = w_.ur[bank] | (std::uint64_t{w_.ur[bank + 1]} << 32);
            return memory_.ldcx(handle, off, {constant_bytes}, constant_);
        }
        return memory_.ldc(bank, off, {constant_bytes}, constant_);
    }
    return Status::success();
}

}  // namespace semu
