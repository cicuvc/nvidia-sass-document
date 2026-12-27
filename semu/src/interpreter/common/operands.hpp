#pragma once

#include <initializer_list>
#include <string_view>
#include <semu/decoder/shape_in.hpp>
#include <semu/interpreter/interpreter.hpp>

namespace semu {

// Resolve register vs uniform vs immediate vs constant once per issue.
// There is no cast from a base instruction to a guessed derived shape.
// Values point into the immutable typed decoder IR for this kernel.
class Operands {
public:
    using Value = const shape::OperandValue*;
    using Kind = shape::OperandKind;

    Operands(const DecodedInstruction& inst, WarpState& w, MemoryService& memory)
        : inst_(inst), w_(w), memory_(memory) {}

    // Resolve Hopper's optional ALU constant source before writing any lane.
    // For instructions sourcing a pair from the CBU pass 8.
    Status resolve(unsigned constant_bytes = 4);
    Value find(std::initializer_list<const char*> roles) const;
    Value at(unsigned pos) const;
    // A pinned modifier (e.g. WIDEONLY) can have no encoded field.
    // Its FORMAT type disambiguates it from the default integer code.
    std::string_view modifier_type(std::string_view name) const;
    bool has(std::string_view modifier) const { return !modifier_type(modifier).empty(); }
    static bool negate(Value v) { return v && (v->flags & 1); }
    static bool invert(Value v) { return v && (v->flags & 8); }
    std::int64_t value(const char* name, std::int64_t fallback = 0) const;
    static std::int64_t literal(Value v, std::int64_t fallback = 0) {
        return v ? shape::operand_value_as_i64(*v) : fallback;
    }
    static Kind kind(Value v) {
        return v ? static_cast<Kind>(v->kind) : Kind::kSpecial;
    }
    static bool uniform(Value v) {
        return kind(v) == Kind::kUniformRegister || kind(v) == Kind::kUniformPredicate;
    }
    std::uint32_t u32(Value v, unsigned lane) const {
        switch (kind(v)) {
            case Kind::kRegister: {
                const unsigned r = v->v.reg_idx;
                return r < 255 ? w_.threads[lane].gpr[r] : 0;
            }
            case Kind::kUniformRegister: {
                const unsigned r = v->v.ureg_idx;
                return r < kNumUrs ? w_.ur[r] : 0;
            }
            case Kind::kConstant:
            case Kind::kBindlessConstant:
                return constant_[0];
            default: return static_cast<std::uint32_t>(literal(v));
        }
    }
    std::uint64_t u64(Value v, unsigned lane) const {
        std::uint64_t high = 0;
        switch (kind(v)) {
            case Kind::kRegister: {
                const unsigned r = v->v.reg_idx;
                if (r < 254) high = w_.threads[lane].gpr[r + 1];
                break;
            }
            case Kind::kUniformRegister: {
                const unsigned r = v->v.ureg_idx;
                if (r < kNumUrs - 1) high = w_.ur[r + 1];
                break;
            }
            case Kind::kConstant:
            case Kind::kBindlessConstant:
                high = constant_[1];
                break;
            default: return static_cast<std::uint64_t>(literal(v));
        }
        return u32(v, lane) | (high << 32);
    }
    std::uint32_t f32(Value v, unsigned lane) const {
        auto bits = u32(v, lane);
        if (v && (v->flags & 2)) bits &= 0x7fffffffu;
        if (v && (v->flags & 1)) bits ^= 0x80000000u;
        return bits;
    }
    std::uint64_t f64(Value v, unsigned lane) const {
        auto bits = u64(v, lane);
        // SASS FP64 literals encode the high word. Preserve the raw
        // 32-bit field in the descriptor for round-trip disassembly.
        if (kind(v) == Kind::kFImm64) bits <<= 32;
        if (v && (v->flags & 2)) bits &= 0x7fffffffffffffffull;
        if (v && (v->flags & 1)) bits ^= 0x8000000000000000ull;
        return bits;
    }
    bool pred(Value v, unsigned lane, bool fallback = true) const {
        const auto k = kind(v);
        if (k != Kind::kPredicate && k != Kind::kUniformPredicate) return fallback;
        const unsigned p = v->v.pred_idx;
        const bool val = p == 7 || (p < 7 && (k == Kind::kPredicate ?
                                       w_.threads[lane].pred[p] : w_.upred[p]));
        return val != ((v->flags & 4) != 0);
    }
    void write(Value v, unsigned lane, std::uint32_t bits, unsigned offset = 0) {
        if (kind(v) == Kind::kRegister) {
            const unsigned r = v->v.reg_idx;
            if (r < 255 && offset < 255 - r)
                w_.threads[lane].gpr[r + offset] = bits;
        } else if (kind(v) == Kind::kUniformRegister) {
            const unsigned r = v->v.ureg_idx;
            if (r < kNumUrs && offset < kNumUrs - r)
                w_.ur[r + offset] = bits;
        }
    }
    void write_pair(Value v, unsigned lane, std::uint64_t bits) {
        write(v, lane, static_cast<std::uint32_t>(bits));
        write(v, lane, static_cast<std::uint32_t>(bits >> 32), 1);
    }
    void write_pred(Value v, unsigned lane, bool p) {
        if (kind(v) == Kind::kPredicate && v->v.pred_idx < 7)
            w_.threads[lane].pred[v->v.pred_idx] = p;
        else if (kind(v) == Kind::kUniformPredicate && v->v.pred_idx < 7)
            w_.upred[v->v.pred_idx] = p;
    }

private:
    const DecodedInstruction& inst_;
    WarpState& w_;
    MemoryService& memory_;
    MemValue constant_{};
};

}  // namespace semu
