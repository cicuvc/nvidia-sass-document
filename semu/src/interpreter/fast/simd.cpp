#include "internal.hpp"

#include <bit>
#include <cmath>

#include <semu/fp/fp.hpp>

namespace semu::fast {
namespace {

using Word = std::uint32_t;

#if (defined(__GNUC__) || defined(__clang__)) && \
    (defined(__x86_64__) || defined(__i386__))
// Compile the same vectorizable loops for the host baseline and AVX2+FMA.
// Inline into the target-specific wrapper so the compiler sees its ISA.
#define SEMU_X86_DISPATCH 1
#define SEMU_INLINE inline __attribute__((always_inline))
#else
#define SEMU_INLINE inline
#endif

SEMU_INLINE const Register& read(const Source& src, const Tile& tile,
                                 const Word* ur, Register& temp) {
    const auto index = src.value;
    if (src.kind == Kind::kGpr && src.mod == Mod::kNone) return tile.regs[index];
    if (src.kind == Kind::kGpr) {
        temp = tile.regs[index];
    } else {
        const Word x = src.kind == Kind::kUniform ? ur[index] : index;
        for (auto& v : temp.lane) v = x;
    }
    switch (src.mod) {
        case Mod::kNone: break;
        case Mod::kIntNeg:
            for (auto& v : temp.lane) v = 0u - v;
            break;
        case Mod::kNeg:
            for (auto& v : temp.lane) v ^= 0x80000000u;
            break;
        case Mod::kAbs:
            for (auto& v : temp.lane) v &= 0x7fffffffu;
            break;
        case Mod::kNegAbs:
            for (auto& v : temp.lane) v |= 0x80000000u;
            break;
    }
    return temp;
}

// Expand the eight truth-table bits into word masks. Selecting the C, then
// B, then A half computes all 32 bit positions of a lane at once.
SEMU_INLINE void lut(Register& out, const Register& a, const Register& b,
                     const Register& c, unsigned table) {
    Word bit[8];
    for (unsigned i = 0; i < 8; ++i) bit[i] = 0u - ((table >> i) & 1);
    for (int i = 0; i < 32; ++i) {
        const Word x = a.lane[i], y = b.lane[i], z = c.lane[i];
        const Word lo0 = (bit[0] & ~z) | (bit[1] & z);
        const Word lo1 = (bit[2] & ~z) | (bit[3] & z);
        const Word hi0 = (bit[4] & ~z) | (bit[5] & z);
        const Word hi1 = (bit[6] & ~z) | (bit[7] & z);
        out.lane[i] = ((lo0 & ~y) | (lo1 & y)) & ~x;
        out.lane[i] |= ((hi0 & ~y) | (hi1 & y)) & x;
    }
}

SEMU_INLINE Word exceptional(Word x) {
    const Word abs = x & 0x7fffffffu;
    return (abs != 0 && abs < 0x00800000u) || abs >= 0x7f800000u;
}

// Tests both inputs and native result; exceptionally recomputed lanes do
// not contribute to fast_fp_ops. The old register file is still intact, so
// Ra/Rb/Rc may alias Rd even on this path.
unsigned repair(const Op& op, Word active, const Register& a, const Register& b,
                const Register& c, Register& out) {
    Word patch = 0;
    for (unsigned i = 0; i < 32; ++i) {
        const Word any = exceptional(a.lane[i]) | exceptional(b.lane[i]) |
                         exceptional(c.lane[i]) | exceptional(out.lane[i]);
        patch |= any << i;
    }
    patch &= active;
    const unsigned count = std::popcount(patch);
    for (; patch; patch &= patch - 1) {
        const auto i = std::countr_zero(patch);
        const Word x = a.lane[i], y = b.lane[i], z = c.lane[i];
        if (op.code == Code::kFAdd)
            out.lane[i] = fp::fadd(x, y, fp::Rnd::kRn, false, op.sat);
        else if (op.code == Code::kFMul)
            out.lane[i] = fp::fmul(x, y, fp::Rnd::kRn, false, op.sat);
        else
            out.lane[i] = fp::ffma(x, y, z, fp::Rnd::kRn, 0, op.sat);
    }
    return count;
}

SEMU_INLINE void run(std::span<const Op> ops, Tile& tile, const Word* ur,
                     bool check_fp, FastExecutionStats& stats) {
    for (const auto& op : ops) {
        const Word active = tile.masks[op.guard];
        if (!active) continue;
        Register inputs[3], out;
        const auto& a = read(op.src[0], tile, ur, inputs[0]);
        const auto& b = read(op.src[1], tile, ur, inputs[1]);
        const auto& c = read(op.src[2], tile, ur, inputs[2]);
        switch (op.code) {
            case Code::kMov:
                out = a;
                break;
            case Code::kAdd3:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = a.lane[i] + b.lane[i] + c.lane[i];
                break;
            case Code::kMad:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = a.lane[i] * b.lane[i] + c.lane[i];
                break;
            case Code::kAbs:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = a.lane[i] >> 31 ? 0u - a.lane[i] : a.lane[i];
                break;
            case Code::kLut:
                lut(out, a, b, c, op.aux);
                break;
            case Code::kSelect:
            case Code::kFSelect: {
                const Word mask = tile.masks[op.aux];
                for (unsigned i = 0; i < 32; ++i)
                    out.lane[i] = ((mask >> i) & 1) ? a.lane[i] : b.lane[i];
                if (op.code == Code::kFSelect)
                    stats.fast_fp_ops += std::popcount(active);
                break;
            }
            case Code::kFAdd:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = std::bit_cast<Word>(
                        std::bit_cast<float>(a.lane[i]) + std::bit_cast<float>(b.lane[i]));
                break;
            case Code::kFMul:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = std::bit_cast<Word>(
                        std::bit_cast<float>(a.lane[i]) * std::bit_cast<float>(b.lane[i]));
                break;
            case Code::kFma:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = std::bit_cast<Word>(std::fma(
                        std::bit_cast<float>(a.lane[i]), std::bit_cast<float>(b.lane[i]),
                        std::bit_cast<float>(c.lane[i])));
                break;
        }
        if (op.arithmetic()) {
            if (op.sat) {
                for (auto& u : out.lane) {
                    const float f = std::bit_cast<float>(u);
                    // Same NaN and signed-zero clamp as fast_sat32().
                    u = f > 0.f ? (f > 1.f ? 0x3f800000u : u) : 0u;
                }
            }
            const unsigned exact = check_fp ? repair(op, active, a, b, c, out) : 0;
            const unsigned native = std::popcount(active) - exact;
            stats.precise_fallback_ops += exact;
            stats.fast_fp_ops += native;
            stats.any_fast_fp |= native != 0;
        }
        if (op.ignored_modifier)
            stats.ignored_modifier_ops += std::popcount(active);

        if (op.dst == kZero) continue;
        auto& dst = tile.regs[op.dst];
        if (op.guard == kTrue || active == ~Word{0}) {
            dst = out;
        } else {
            for (unsigned i = 0; i < 32; ++i)
                if ((active >> i) & 1) dst.lane[i] = out.lane[i];
        }
    }
}

void portable(std::span<const Op> ops, Tile& tile, const Word* ur,
              bool check_fp, FastExecutionStats& stats) {
    run(ops, tile, ur, check_fp, stats);
}

#ifdef SEMU_X86_DISPATCH
__attribute__((target("avx2,fma")))
void avx2(std::span<const Op> ops, Tile& tile, const Word* ur, bool check_fp,
          FastExecutionStats& stats) {
    run(ops, tile, ur, check_fp, stats);
}
#endif

}  // namespace

VectorKernel vector_kernel() {
#ifdef SEMU_X86_DISPATCH
    if (__builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma"))
        return avx2;
#endif
    return portable;
}

}  // namespace semu::fast
