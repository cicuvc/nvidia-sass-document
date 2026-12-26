#pragma once

#include <array>
#include <cstdint>
#include <memory>
#include <optional>
#include <span>

#include <semu/exec/execution.hpp>

namespace semu {
class DecodedInstruction;

namespace fast {

// One vector per GPR, one bit per lane in each predicate. Operands have
// already passed type, width, modifier and side-effect checks in lower().
enum class Code : std::uint8_t {
    kMov, kAdd3, kMad, kAbs, kLut, kSelect,
    kFSelect, kFAdd, kFMul, kFma,
};

enum class Kind : std::uint8_t { kGpr, kUniform, kLiteral };
enum class Mod : std::uint8_t { kNone, kIntNeg, kNeg, kAbs, kNegAbs };

inline constexpr std::uint8_t kZero = 255;  // RZ
inline constexpr std::uint8_t kTrue = 7;    // PT
inline constexpr std::uint8_t kInvert = 8;  // !P0.. !PT

struct Source {
    std::uint32_t value = kZero;
    Kind kind = Kind::kGpr;
    Mod mod = Mod::kNone;

    bool operator==(const Source&) const = default;
};

struct Op {
    std::array<Source, 3> src{};
    Code code = Code::kMov;
    std::uint8_t dst = kZero;
    std::uint8_t guard = kTrue;
    std::uint8_t aux = 0;  // LUT or select predicate
    bool sat = false;
    bool ignored_modifier = false;

    bool arithmetic() const {
        return code == Code::kFAdd || code == Code::kFMul || code == Code::kFma;
    }
    bool select() const { return code == Code::kSelect || code == Code::kFSelect; }
    bool operator==(const Op&) const = default;
};

std::optional<Op> lower(const DecodedInstruction&, FastFpFallback);

struct alignas(64) Register {
    std::uint32_t lane[32];
};
static_assert(sizeof(Register) == 128);

struct Tile {
    Register regs[256];
    std::uint32_t masks[16];  // predicate masks intersected with active lanes
};

using VectorKernel = void (*)(std::span<const Op>, Tile&, const std::uint32_t* ur,
                              bool check_fp, FastExecutionStats&);
VectorKernel vector_kernel();

// Machine code and its storage have the same lifetime, even across eviction
// from the process cache. The three pointers are to non-overlapping arrays.
struct Compiled {
    // Zero requests replay in the checked SIMD kernel. In that case the
    // compiled code has made no stores, even to the temporary tile.
    using Entry = std::uint32_t (*)(Register*, const std::uint32_t*, const std::uint32_t*);
    Entry entry;
    std::shared_ptr<void> storage;
};

std::shared_ptr<const Compiled> compile(std::span<const Op>, bool check_fp);

}  // namespace fast
}  // namespace semu
