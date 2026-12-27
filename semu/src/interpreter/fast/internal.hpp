#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <optional>
#include <span>

#include <semu/exec/execution.hpp>

namespace semu {
class DecodedInstruction;

namespace fast {

// Prefer enough issue credit to start any complete ALU block.
inline constexpr std::size_t kBlockLimit = 128;

// One vector per GPR, one bit per lane in each predicate. Operands have
// already passed type, width, modifier and side-effect checks in lower().
enum class Code : std::uint8_t {
    kMov, kAdd3, kAddPair, kMad, kMadWide, kMadHigh, kCompare,
    kAbs, kLut, kLutPredicate, kSelect, kShiftLeft, kShiftRight, kShiftSigned,
    kButterfly, kShuffleUp, kShuffleDown, kShuffleIndex, kBallot, kPermute, kDynamicPermute,
    kSignExtend, kPopcount,
    kWidenHalf, kPack16, kBfloat,
    kFSelect, kFCompare, kFAdd, kFMul, kFma,
    kDAdd, kDMul, kDFma,
    kI2F, kI2FP, kTruncate,
    kZeroPair, kPredicateLut, kLeaLow, kLeaHigh, kLeaSignedHigh,
    kUnpackE4M3, kUnpackE5M2, kHalfToBfloat, kBfloatToHalf, kHalfMul, kBfloatMul,
    kAddCarry, kMadCarry, kMinMax, kPackE4M3, kPackE5M2,
};

enum class Kind : std::uint8_t { kGpr, kUniform, kLiteral };
enum class Mod : std::uint8_t { kNone, kIntNeg, kNeg, kAbs, kNegAbs, kComplement };

inline constexpr std::uint8_t kZero = 255;  // RZ
inline constexpr std::uint8_t kTrue = 7;    // PT
inline constexpr std::uint8_t kInvert = 8;  // !P0.. !PT
inline constexpr std::uint8_t kFalse = kTrue | kInvert;
inline constexpr std::uint8_t kResultMask = 16;  // start of the JIT result slots

struct Source {
    std::uint32_t value = kZero;
    Kind kind = Kind::kGpr;
    Mod mod = Mod::kNone;

    // Validated pairs have no modifiers. Signed immediates are extended
    // to 64 bits, the zero register represents a pair of zeros.
    Source high() const {
        if (kind == Kind::kLiteral) return {0u - (value >> 31), kind};
        if (value == kZero) return {};
        return {value + 1, kind};
    }

    bool operator==(const Source&) const = default;
};

struct Op {
    std::array<Source, 3> src{};
    Code code = Code::kMov;
    std::uint8_t dst = kZero;  // GPR or predicate index
    std::uint8_t guard = kTrue;
    std::uint8_t aux = 0;  // LUT, shift, signedness or compare
    std::uint8_t condition = kTrue;  // Pp for selects, predicate writes and carry inputs
    std::uint8_t logical = 0;        // 0 AND, 1 OR, 2 XOR with Pp
    std::uint16_t bytes = 0;  // PRMT immediate selector
    std::array<std::uint8_t, 3> predicate_inputs{};  // PLOP3 including inversion
    bool sat = false;
    bool ignored_modifier = false;
    std::uint8_t pu = kTrue;  // optional Pu with a GPR result
    std::uint8_t pv = kTrue;  // Pv of IADD3
    std::uint8_t carry_in2 = kFalse;  // Pq of IADD3.X

    bool arithmetic() const {
        return code == Code::kFAdd || code == Code::kFMul || code == Code::kFma;
    }
    bool fp64() const {
        return code == Code::kDAdd || code == Code::kDMul || code == Code::kDFma;
    }
    bool predicate_only() const {
        return code == Code::kCompare || code == Code::kFCompare ||
               code == Code::kLutPredicate || code == Code::kPredicateLut;
    }
    unsigned predicate_output() const { return predicate_only() ? dst : pu; }
    unsigned predicate_writes() const {
        const auto p = predicate_output();
        return (p == kTrue ? 0 : 1u << p) | (pv == kTrue ? 0 : 1u << pv);
    }
    bool collective() const {
        return code == Code::kButterfly || code == Code::kShuffleUp ||
               code == Code::kShuffleDown || code == Code::kShuffleIndex || code == Code::kBallot;
    }
    // Packed conversions already have exact semantics and do not affect
    // the scalar FP policy's lane accounting.
    bool native_fp() const {
        return arithmetic() || fp64() || code == Code::kI2F || code == Code::kTruncate ||
               code == Code::kBfloat;
    }
    bool exact_conversion() const {
        return code == Code::kHalfToBfloat || code == Code::kBfloatToHalf;
    }
    unsigned half_index(unsigned src_index, unsigned element) const {
        const unsigned selector = (aux >> (2 * src_index)) & 3u;
        return selector >= 2 ? selector & 1u : element;
    }
    bool counts_fp() const {
        return native_fp() || exact_conversion() || code == Code::kFSelect || code == Code::kFCompare;
    }
    bool writes_pair() const {
        return fp64() || code == Code::kMadWide || code == Code::kAddPair || code == Code::kZeroPair;
    }
    bool reads_pair(unsigned i) const {
        if (fp64()) return true;
        if (code == Code::kAddPair) return i < 2;
        return i == 2 && (code == Code::kMadWide || code == Code::kMadHigh);
    }
    bool operator==(const Op&) const = default;
};

std::optional<Op> lower(const DecodedInstruction&, FastFpFallback);

struct alignas(64) Register {
    std::uint32_t lane[32];
};
static_assert(sizeof(Register) == 128);

struct Tile {
    Register regs[256];
    // P0..PT, their inverses, then JIT outputs P0..P6. All live
    // predicates are subsets of the current PC group's active lanes.
    std::uint32_t masks[kResultMask + kTrue];

    void define(unsigned p, std::uint32_t value) {
        masks[p] = value & masks[kTrue];
        masks[p | kInvert] = ~value & masks[kTrue];
    }
};

using VectorKernel = void (*)(std::span<const Op>, Tile&, const std::uint32_t* ur,
                              bool check_fp, FastExecutionStats&, unsigned passes);
VectorKernel vector_kernel();
VectorKernel portable_vector_kernel();

// Machine code and its storage have the same lifetime, even across eviction
// from the process cache. The three pointers are to non-overlapping arrays.
struct Compiled {
    // Zero requests replay in the checked SIMD kernel. In that case the
    // compiled code has made no stores, even to the temporary tile.
    // passes is in 1..8192, bounded by the issue budget and scheduler.
    using Entry = std::uint32_t (*)(Register*, const std::uint32_t*, std::uint32_t*, unsigned passes);
    Entry entry;
    std::shared_ptr<void> storage;
};

struct RegisterBinding {
    std::uint8_t local;  // vector tile slot
    std::uint8_t gpr;    // architectural register
};

// Requests borrow the final block storage only during plan construction.
struct CompileRequest {
    std::span<const Op> ops;
    bool check_fp;
    bool repeat;
    std::span<const RegisterBinding> inputs;
    std::span<const RegisterBinding> outputs;
    std::shared_ptr<const Compiled>* output;
};

void compile(std::span<const CompileRequest> requests);

}  // namespace fast
}  // namespace semu
