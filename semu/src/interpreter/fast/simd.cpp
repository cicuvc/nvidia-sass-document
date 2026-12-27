#include "internal.hpp"

#include <algorithm>
#include <bit>
#include <cmath>

#include <semu/fp/fp.hpp>

#include "../common/exceptional.hpp"
#include "../common/integer_bits.hpp"

#if !defined(SEMU_PORTABLE_VECTOR_ONLY) && !defined(_MSC_VER) && \
    (defined(__GNUC__) || defined(__clang__)) && \
    (defined(__x86_64__) || defined(__i386__))
#include "simd_x86.hpp"
#define SEMU_X86_DISPATCH 1
#define SEMU_INLINE inline __attribute__((always_inline))
#else
#define SEMU_INLINE inline
#endif

namespace semu::fast {
namespace {

using Word = std::uint32_t;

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
        case Mod::kComplement:
            for (auto& v : temp.lane) v = ~v;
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

SEMU_INLINE void lut(Register& out, const Register& a, const Register& b,
                     const Register& c, unsigned table) {
    // Common LOP3 forms in address arithmetic and BF16 conversions.
    if (table == 0xc0 || table == 0xfc || table == 0x3c) {
        for (unsigned i = 0; i < 32; ++i) {
            const auto x = a.lane[i], y = b.lane[i];
            out.lane[i] = table == 0xc0 ? x & y : table == 0xfc ? x | y : x ^ y;
        }
        return;
    }
    if (table == 0xf8) {
        // Triton combines a group index with the masked lane number to
        // select the writer after a reduction.
        for (unsigned i = 0; i < 32; ++i)
            out.lane[i] = a.lane[i] | (b.lane[i] & c.lane[i]);
        return;
    }
    for (int i = 0; i < 32; ++i)
        out.lane[i] = alu::lut3(a.lane[i], b.lane[i], c.lane[i], table);
}

SEMU_INLINE Word exceptional(Word x) {
    const Word abs = x & 0x7fffffffu;
    return (abs != 0 && abs < 0x00800000u) || abs >= 0x7f800000u;
}

SEMU_INLINE Word combine(const Op& op, const Tile& tile, Word result) {
    const auto p = tile.masks[op.condition];
    return op.logical == 1 ? result | p : op.logical == 2 ? result ^ p : result & p;
}

template<class Vectors>
SEMU_INLINE void commit(Register& dst, const Register& src, Word mask) {
    if (mask == ~Word{0}) dst = src;
    else Vectors::select(dst, src, dst, mask);
}

SEMU_INLINE std::uint64_t pair(Word lo, Word hi) {
    return (std::uint64_t{hi} << 32) | lo;
}

// Unsigned addition preserves both the high-word carry and modulo-2^64
// wrap. Even the signed 32x32 product always fits in a signed 64-bit value.
SEMU_INLINE std::uint64_t product(Word a, Word b, bool sign) {
    return sign ? static_cast<std::uint64_t>(
                      std::int64_t{static_cast<std::int32_t>(a)} * static_cast<std::int32_t>(b))
                : std::uint64_t{a} * b;
}

// Exact half subnormals are integer multiples of 2^-24. All magnitudes
// used here fit the binary32 significand before this power-of-two scaling.
SEMU_INLINE Word widen_half(Word h) {
    const Word magnitude = h & 0x7fffu;
    const Word sign = (h & 0x8000u) << 16;
    if (magnitude > 0x7c00) return fp::kCanonicalNan32;
    if (magnitude == 0x7c00) return sign | 0x7f800000u;
    if (magnitude < 0x400)
        return sign | std::bit_cast<Word>(static_cast<float>(magnitude) * 0x1p-24f);
    return sign | ((magnitude << 13) + 0x38000000u);
}

// Round positive significands by adding half an ulp minus one plus the
// retained parity. FP16 subnormals require a variable right shift. No host
// floating-point conversion or FTZ setting affects these results.
SEMU_INLINE Word pack16(Word bits, bool bf16) {
    const Word magnitude = bits & 0x7fffffffu;
    if (magnitude > 0x7f800000u) return 0x7fffu;
    if (bf16) return (bits + 0x7fffu + ((bits >> 16) & 1)) >> 16;
    const Word sign = (bits >> 16) & 0x8000u;
    if (magnitude >= 0x477ff000u) return sign | 0x7c00u;
    if (magnitude >= 0x38800000u)
        return sign | ((magnitude - 0x38000000u + 0xfffu + ((magnitude >> 13) & 1)) >> 13);
    if (magnitude < 0x33000000u) return sign;
    const Word mantissa = (bits & 0x7fffffu) | 0x800000u;
    const Word shift = 126 - (magnitude >> 23);  // 14..24
    const Word bias = (1u << (shift - 1)) - 1 + ((mantissa >> shift) & 1);
    return sign | ((mantissa + bias) >> shift);
}

// SATFINITE conversion from FP32. Normals need a bias change and
// nearest-even rounding. For smaller inputs, align the 24-bit significand
// to the fixed subnormal ULP. Discarding 25 or more bits always gives zero.
SEMU_INLINE Word pack_fp8(Word bits, bool e4m3) {
    const auto magnitude = bits & 0x7fffffffu;
    const auto first = e4m3 ? 121u : 113u;  // FP32 exponent of the least normal
    const auto drop = e4m3 ? 20u : 21u;
    const auto exponent = magnitude >> 23;
    const bool tiny = exponent < first;
    const auto value = tiny ? (magnitude & 0x7fffffu) | 0x800000u :
                              magnitude - ((first - 1) << 23);
    const auto shift = tiny ? std::min(25u, drop + first - exponent) : drop;
    const auto bias = (1u << (shift - 1)) - 1 + ((value >> shift) & 1);
    const auto code = std::min((value + bias) >> shift, e4m3 ? 126u : 123u);
    return magnitude > 0x7f800000u ? 127u : ((bits >> 24) & 128) | code;
}

// E5M2 shares the half exponent range. E4M3 needs a bias adjustment
// and its seven positive subnormal magnitudes are exact normal halves.
SEMU_INLINE Word unpack_fp8(Word byte, bool e4m3) {
    const Word m = byte & 127;
    const Word sign = (byte & 128) << 8;
    if (!e4m3) return m > 124 ? 0x7fffu : sign | (m << 8);
    if (m == 127) return 0x7fffu;
    const Word half = m >= 8 ? 0x2000 + (m << 7) :
                      m >= 4 ? 0x1c00 + (m << 8) :
                      m >= 2 ? 0x1800 + (m << 9) : m * 0x1800;
    return sign | half;
}

// The significands multiply to at most 65025, exactly representable as
// FP32. Use that conversion to normalize the integer product. Its raw
// exponent needs a correction of 2 * (127 + 7) after adding both biased
// BF16 exponents. No subnormal input or product ever enters the host FPU.
SEMU_INLINE Word bfloat_product(Word a, Word b) {
    const Word ma = a & 0x7fff, mb = b & 0x7fff;
    const Word sign = (a ^ b) & 0x8000;
    if (std::max(ma, mb) >= 0x7f80)
        return std::max(ma, mb) > 0x7f80 || !std::min(ma, mb) ? 0x7fff : sign | 0x7f80;
    const Word ea = ma >> 7, eb = mb >> 7;
    const Word sa = (ma & 127) | (ea ? 128 : 0);
    const Word sb = (mb & 127) | (eb ? 128 : 0);
    const auto bits = std::bit_cast<Word>(static_cast<float>(sa * sb));
    const int e = static_cast<int>((bits >> 23) + std::max(1u, ea) + std::max(1u, eb)) - 268;
    // Discard 16 fractional bits for normals, more for a subnormal.
    // Shifts of 25 or more always round the 24-bit significand to zero.
    const unsigned shift = std::clamp(17 - e, 16, 25);
    const Word sig = (bits & 0x7fffff) | 0x800000;
    const Word bias = (1u << (shift - 1)) - 1 + ((sig >> shift) & 1);
    const Word magnitude = (std::max(e - 1, 0) << 7) + ((sig + bias) >> shift);
    return sign | std::min(magnitude, 0x7f80u);
}

struct PortableVectors {
    static std::array<Word, 2> add_carry(Register& out, const Register& a, const Register& b,
                                         const Register& c, Word p, Word q, bool flags) {
        Word u = 0, v = 0;
        for (unsigned i = 0; i < 32; ++i) {
            const auto sum = std::uint64_t{a.lane[i]} + b.lane[i] + c.lane[i] +
                             ((p >> i) & 1u) + ((q >> i) & 1u);
            out.lane[i] = static_cast<Word>(sum);
            if (flags) {
                u |= static_cast<Word>((sum >> 32) >= 1) << i;
                v |= static_cast<Word>((sum >> 32) >= 2) << i;
            }
        }
        return {u, v};
    }
    static void fma(Register& out, const Register& a, const Register& b, const Register& c) {
        for (int i = 0; i < 32; ++i)
            out.lane[i] = std::bit_cast<Word>(std::fma(
                std::bit_cast<float>(a.lane[i]), std::bit_cast<float>(b.lane[i]),
                std::bit_cast<float>(c.lane[i])));
    }
    static void select(Register& out, const Register& a, const Register& b, Word mask) {
        for (unsigned i = 0; i < 32; ++i)
            out.lane[i] = ((mask >> i) & 1) ? a.lane[i] : b.lane[i];
    }
    static Word exceptions(const Register& a, const Register& b, const Register& c,
                           const Register& out, bool fma) {
        Word bad = 0;
        for (unsigned i = 0; i < 32; ++i) {
            const Word any = exceptional(a.lane[i]) | exceptional(b.lane[i]) |
                             (fma ? exceptional(c.lane[i]) : 0u) | exceptional(out.lane[i]);
            bad |= any << i;
        }
        return bad;
    }
    static void widen(Register& out, const Register& a, bool high) {
        for (unsigned i = 0; i < 32; ++i)
            out.lane[i] = widen_half(a.lane[i] >> (16 * high));
    }
    static void pack(Register& out, const Register& a, const Register& b, bool bf16) {
        for (unsigned i = 0; i < 32; ++i)
            out.lane[i] = (pack16(a.lane[i], bf16) << 16) | pack16(b.lane[i], bf16);
    }
    static Word narrow_bfloat(Register& out, const Register& a, bool check) {
        Word bad = 0;
        for (unsigned i = 0; i < 32; ++i) {
            const Word x = a.lane[i];
            const Word h = (x + 0x7fffu + ((x >> 16) & 1u)) >> 16;
            out.lane[i] = h;
            if (check) bad |= (exceptional(x) | exceptional(h << 16)) << i;
        }
        return bad;
    }
    static void butterfly(Register& out, const Register& a, unsigned distance, Word active) {
        for (unsigned i = 0; i < 32; ++i) {
            const auto peer = i ^ distance;
            out.lane[i] = a.lane[(active >> peer) & 1 ? peer : i];
        }
    }
    static void permute(Register& out, const Register& a, const Register& b, unsigned selector) {
        for (unsigned i = 0; i < 32; ++i) {
            const auto input = pair(a.lane[i], b.lane[i]);
            Word value = 0;
            for (unsigned j = 0; j < 4; ++j) {
                const auto index = (selector >> (4 * j)) & 7;
                value |= static_cast<Word>((input >> (8 * index)) & 255) << (8 * j);
            }
            out.lane[i] = value;
        }
    }
    static void dynamic_permute(Register& out, const Register& a,
                                const Register& selector, const Register& c) {
        for (unsigned i = 0; i < 32; ++i) {
            const auto input = pair(a.lane[i], c.lane[i]);
            Word value = 0;
            for (unsigned j = 0; j < 4; ++j) {
                const auto nibble = selector.lane[i] >> (4 * j);
                Word byte = (input >> (8 * (nibble & 7))) & 255;
                if (nibble & 8) byte = byte & 128 ? 255 : 0;
                value |= byte << (8 * j);
            }
            out.lane[i] = value;
        }
    }
};

// Recompute only exceptional active lanes. Sources have not been changed
// so Ra/Rb/Rc may alias Rd even on this path.
unsigned repair(const Op& op, Word patch, const Register& a, const Register& b,
                const Register& c, Register& out) {
    const unsigned count = std::popcount(patch);
    for (; patch; patch &= patch - 1) {
        const auto i = std::countr_zero(patch);
        const Word x = a.lane[i], y = b.lane[i], z = c.lane[i];
        if (op.code == Code::kBfloat)
            out.lane[i] = fp::f32_to_bf16(x, fp::Rnd::kRn, false);
        else if (op.code == Code::kFAdd)
            out.lane[i] = fp::fadd(x, y, fp::Rnd::kRn, false, op.sat);
        else if (op.code == Code::kFMul)
            out.lane[i] = fp::fmul(x, y, fp::Rnd::kRn, false, op.sat);
        else
            out.lane[i] = fp::ffma(x, y, z, fp::Rnd::kRn, 0, op.sat);
    }
    return count;
}

// Read all six words before committing either half of the destination.
// Separate the straight-line arithmetic from rare lane repair, so the
// compiler can fuse the register unpack, vector FMA and repack loops.
template<Code code>
SEMU_INLINE unsigned double_math(const Op& op, const Tile& tile, const Word* ur,
                                 const Register& a, const Register& b, const Register& c,
                                 Register& out, Register& upper, Word active, bool check) {
    Register high[3];
    const auto& ah = read(op.src[0].high(), tile, ur, high[0]);
    const auto& bh = read(op.src[1].high(), tile, ur, high[1]);
    const auto& ch = read(op.src[2].high(), tile, ur, high[2]);
    for (unsigned i = 0; i < 32; ++i) {
        const auto x = std::bit_cast<double>(pair(a.lane[i], ah.lane[i]));
        const auto y = std::bit_cast<double>(pair(b.lane[i], bh.lane[i]));
        double value;
        if constexpr (code == Code::kDAdd) value = x + y;
        else if constexpr (code == Code::kDMul) value = x * y;
        else value = std::fma(x, y, std::bit_cast<double>(pair(c.lane[i], ch.lane[i])));
        const auto bits = std::bit_cast<std::uint64_t>(value);
        out.lane[i] = static_cast<Word>(bits);
        upper.lane[i] = static_cast<Word>(bits >> 32);
    }
    if (!check) return 0;
    Word patch = 0;
    for (unsigned i = 0; i < 32; ++i) {
        const bool bad = exceptional_f64(pair(a.lane[i], ah.lane[i])) ||
                         exceptional_f64(pair(b.lane[i], bh.lane[i])) ||
                         (code == Code::kDFma && exceptional_f64(pair(c.lane[i], ch.lane[i]))) ||
                         exceptional_f64(pair(out.lane[i], upper.lane[i]));
        patch |= static_cast<Word>(bad) << i;
    }
    patch &= active;
    const unsigned count = std::popcount(patch);
    for (; patch; patch &= patch - 1) {
        const auto i = std::countr_zero(patch);
        const auto x = pair(a.lane[i], ah.lane[i]);
        const auto y = pair(b.lane[i], bh.lane[i]);
        std::uint64_t bits;
        if constexpr (code == Code::kDAdd) bits = fp::fadd64(x, y, fp::Rnd::kRn, false);
        else if constexpr (code == Code::kDMul) bits = fp::fmul64(x, y, fp::Rnd::kRn, false);
        else bits = fp::fma64(x, y, pair(c.lane[i], ch.lane[i]), fp::Rnd::kRn, false);
        out.lane[i] = static_cast<Word>(bits);
        upper.lane[i] = static_cast<Word>(bits >> 32);
    }
    return count;
}

// FP32 -> S32.TRUNC. Replace unrepresentable inputs before any host
// cast. Keep exact lane statistics for saturated, NaN and checked inputs.
SEMU_INLINE unsigned truncate(const Register& in, Register& out, Word active,
                              bool check_fp, bool ntz) {
    Word patch = 0;
    for (unsigned i = 0; i < 32; ++i) {
        const Word bits = in.lane[i];
        const bool unsafe = (bits & 0x7fffffffu) > 0x4f000000u || bits == 0x4f000000u;
        const float value = std::bit_cast<float>(unsafe ? 0u : bits);
        out.lane[i] = static_cast<Word>(static_cast<std::int32_t>(value));
        const bool fallback = unsafe || (check_fp && exceptional(bits));
        patch |= static_cast<Word>(fallback) << i;
    }
    patch &= active;
    const unsigned count = std::popcount(patch);
    for (; patch; patch &= patch - 1) {
        const auto i = std::countr_zero(patch);
        out.lane[i] = static_cast<Word>(fp::to_integer(
            std::bit_cast<float>(in.lane[i]), fp::IntFormat::kS32, fp::Rnd::kRz, ntz));
    }
    return count;
}

template<class Vectors>
SEMU_INLINE void run(std::span<const Op> ops, Tile& tile, const Word* ur,
                     bool check_fp, FastExecutionStats& stats) {
    for (const auto& op : ops) {
        const Word active = tile.masks[op.guard];
        if (!active) continue;
        Register inputs[3], out, upper;
        unsigned exact = 0;
        const auto& a = read(op.src[0], tile, ur, inputs[0]);
        const auto& b = read(op.src[1], tile, ur, inputs[1]);
        const auto& c = read(op.src[2], tile, ur, inputs[2]);
        switch (op.code) {
            case Code::kMov:
                out = a;
                break;
            case Code::kZeroPair:
                out = {};
                upper = {};
                break;
            case Code::kPredicateLut: {
                const auto& p = op.predicate_inputs;
                tile.define(op.dst, alu::lut3(tile.masks[p[0]], tile.masks[p[1]],
                                             tile.masks[p[2]], op.aux));
                continue;
            }
            case Code::kShiftLeft:
                for (int i = 0; i < 32; ++i) out.lane[i] = a.lane[i] << op.aux;
                break;
            case Code::kShiftRight:
                for (int i = 0; i < 32; ++i) out.lane[i] = a.lane[i] >> op.aux;
                break;
            case Code::kShiftSigned:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = static_cast<std::int32_t>(a.lane[i]) >> op.aux;
                break;
            case Code::kSignExtend:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = static_cast<std::int32_t>(a.lane[i] << op.aux) >> op.aux;
                break;
            case Code::kPopcount:
                for (int i = 0; i < 32; ++i) out.lane[i] = std::popcount(a.lane[i]);
                break;
            case Code::kButterfly:
                Vectors::butterfly(out, a, op.aux, active);
                break;
            case Code::kShuffleIndex:
                if (active & (1u << op.aux)) std::fill_n(out.lane, 32, a.lane[op.aux]);
                else out = a;
                break;
            case Code::kShuffleUp:
            case Code::kShuffleDown: {
                // A scan moves a contiguous span. Keep self on clamped
                // edges and when a source is inactive or predicated off.
                const auto d = op.aux;
                const bool up = op.code == Code::kShuffleUp;
                out = a;
                std::copy_n(a.lane + (up ? 0 : d), 32 - d, out.lane + (up ? d : 0));
                auto missing = up ? ~active << d : ~active >> d;
                for (; missing; missing &= missing - 1) {
                    const auto lane = std::countr_zero(missing);
                    out.lane[lane] = a.lane[lane];
                }
                break;
            }
            case Code::kBallot:
                std::fill_n(out.lane, 32, active & tile.masks[op.condition]);
                break;
            case Code::kPermute:
                Vectors::permute(out, a, b, op.bytes);
                break;
            case Code::kDynamicPermute:
                Vectors::dynamic_permute(out, a, b, c);
                break;
            case Code::kAdd3:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = a.lane[i] + b.lane[i] + c.lane[i];
                break;
            case Code::kAddCarry: {
                const auto [u, v] = Vectors::add_carry(
                    out, a, b, c, tile.masks[op.condition], tile.masks[op.carry_in2],
                    op.pu != kTrue || op.pv != kTrue);
                if (op.pu != kTrue) tile.define(op.pu, u);
                if (op.pv != kTrue) tile.define(op.pv, v);
                break;
            }
            case Code::kMad:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = a.lane[i] * b.lane[i] + c.lane[i];
                break;
            case Code::kMadCarry: {
                const auto carry = tile.masks[op.condition];
                for (unsigned i = 0; i < 32; ++i)
                    out.lane[i] = a.lane[i] * b.lane[i] + c.lane[i] + ((carry >> i) & 1u);
                break;
            }
            case Code::kLeaLow: {
                Word carry = 0;
                for (unsigned i = 0; i < 32; ++i) {
                    out.lane[i] = (a.lane[i] << op.aux) + b.lane[i];
                    carry |= static_cast<Word>(out.lane[i] < b.lane[i]) << i;
                }
                tile.define(op.pu, carry);
                break;
            }
            case Code::kLeaHigh:
            case Code::kLeaSignedHigh: {
                const auto carry = tile.masks[op.condition];
                for (unsigned i = 0; i < 32; ++i) {
                    const auto hi = op.code == Code::kLeaSignedHigh ?
                                    0u - (a.lane[i] >> 31) : c.lane[i];
                    const auto part = static_cast<Word>((pair(a.lane[i], hi) << op.aux) >> 32);
                    out.lane[i] = part + b.lane[i] + ((carry >> i) & 1);
                }
                break;
            }
            case Code::kAddPair: {
                Register ta, tb;
                const auto& x = read(op.src[0].high(), tile, ur, ta);
                const auto& y = read(op.src[1].high(), tile, ur, tb);
                for (int i = 0; i < 32; ++i) {
                    const auto sum = pair(a.lane[i], x.lane[i]) + pair(b.lane[i], y.lane[i]);
                    out.lane[i] = static_cast<Word>(sum);
                    upper.lane[i] = static_cast<Word>(sum >> 32);
                }
                break;
            }
            case Code::kMadWide:
            case Code::kMadHigh: {
                Register t;
                const auto& hi = read(op.src[2].high(), tile, ur, t);
                for (int i = 0; i < 32; ++i) {
                    const auto sum = pair(c.lane[i], hi.lane[i]) +
                                     product(a.lane[i], b.lane[i], op.aux);
                    out.lane[i] = static_cast<Word>(sum);
                    upper.lane[i] = static_cast<Word>(sum >> 32);
                }
                if (op.code == Code::kMadHigh) out = upper;
                break;
            }
            case Code::kMinMax: {
                const Word sign = op.aux ? 0x80000000u : 0;
                const auto minimum = tile.masks[op.condition];
                for (unsigned i = 0; i < 32; ++i) {
                    const auto x = a.lane[i], y = b.lane[i];
                    const bool less = (x ^ sign) < (y ^ sign);
                    out.lane[i] = less == ((minimum >> i) & 1u) ? x : y;
                }
                break;
            }
            case Code::kCompare: {
                const Word sign = (op.aux & 8) ? 0x80000000u : 0;
                Word result = 0;
                for (unsigned i = 0; i < 32; ++i) {
                    const Word x = a.lane[i] ^ sign, y = b.lane[i] ^ sign;
                    const Word cmp = x < y ? 1u : x == y ? 2u : 4u;
                    result |= static_cast<Word>((op.aux & cmp) != 0) << i;
                }
                tile.define(op.dst, combine(op, tile, result));
                continue;
            }
            case Code::kFCompare: {
                Word result = 0;
                for (unsigned i = 0; i < 32; ++i) {
                    const auto x = std::bit_cast<float>(a.lane[i]);
                    const auto y = std::bit_cast<float>(b.lane[i]);
                    const Word cmp = x < y ? 1 : x == y ? 2 : x > y ? 4 : 8;
                    result |= static_cast<Word>((op.aux & cmp) != 0) << i;
                }
                tile.define(op.dst, combine(op, tile, result));
                stats.fast_fp_ops += std::popcount(active);
                if (op.ignored_modifier) stats.ignored_modifier_ops += std::popcount(active);
                continue;
            }
            case Code::kI2F:
            case Code::kI2FP:
                for (int i = 0; i < 32; ++i) {
                    const Word v = a.lane[i];
                    const float x = op.aux ? static_cast<float>(std::bit_cast<std::int32_t>(v))
                                           : static_cast<float>(v);
                    out.lane[i] = std::bit_cast<Word>(x);
                }
                break;
            case Code::kTruncate:
                exact = truncate(a, out, active, check_fp, op.aux);
                break;
            case Code::kWidenHalf:
                Vectors::widen(out, a, op.aux);
                break;
            case Code::kHalfMul: {
                // Each FP16 product fits exactly in FP32. Round only in pack.
                Register product[2], x, y;
                for (unsigned j = 0; j < 2; ++j) {
                    Vectors::widen(x, a, op.half_index(0, j));
                    Vectors::widen(y, b, op.half_index(1, j));
                    for (unsigned i = 0; i < 32; ++i)
                        product[j].lane[i] = std::bit_cast<Word>(std::bit_cast<float>(x.lane[i]) *
                                                                std::bit_cast<float>(y.lane[i]));
                }
                Vectors::pack(out, product[1], product[0], false);
                break;
            }
            case Code::kBfloatMul: {
                const auto a0 = 16 * op.half_index(0, 0), a1 = 16 * op.half_index(0, 1);
                const auto b0 = 16 * op.half_index(1, 0), b1 = 16 * op.half_index(1, 1);
                for (unsigned i = 0; i < 32; ++i) {
                    const auto x = a.lane[i], y = b.lane[i];
                    out.lane[i] = bfloat_product(x >> a0, y >> b0) |
                                  (bfloat_product(x >> a1, y >> b1) << 16);
                }
                break;
            }
            case Code::kPackE4M3:
            case Code::kPackE5M2: {
                const bool e4m3 = op.code == Code::kPackE4M3;
                for (unsigned i = 0; i < 32; ++i) {
                    const auto hi = op.aux ? c.lane[i] & 0xffff0000u : c.lane[i] << 16;
                    out.lane[i] = hi | (pack_fp8(a.lane[i], e4m3) << 8) |
                                  pack_fp8(b.lane[i], e4m3);
                }
                break;
            }
            case Code::kUnpackE4M3:
            case Code::kUnpackE5M2: {
                const bool e4m3 = op.code == Code::kUnpackE4M3;
                for (unsigned i = 0; i < 32; ++i) {
                    const Word pair = a.lane[i] >> (op.aux * 16);
                    out.lane[i] = unpack_fp8(pair, e4m3) | (unpack_fp8(pair >> 8, e4m3) << 16);
                }
                break;
            }
            case Code::kHalfToBfloat:
            case Code::kBfloatToHalf: {
                // Both source formats widen exactly to FP32. Pack a zero
                // upper half and round only once, to the target format.
                const bool bf16 = op.code == Code::kHalfToBfloat;
                Register wide;
                if (bf16) Vectors::widen(wide, a, op.aux);
                else {
                    for (unsigned i = 0; i < 32; ++i)
                        wide.lane[i] = (a.lane[i] >> (op.aux * 16)) << 16;
                }
                Vectors::pack(out, Register{}, wide, bf16);
                stats.precise_fallback_ops += std::popcount(active);
                break;
            }
            case Code::kPack16:
                Vectors::pack(out, a, b, op.aux);
                break;
            case Code::kBfloat: {
                const auto patch = Vectors::narrow_bfloat(out, a, check_fp) & active;
                if (patch) exact = repair(op, patch, a, b, c, out);
                break;
            }
            case Code::kAbs:
                for (int i = 0; i < 32; ++i)
                    out.lane[i] = a.lane[i] >> 31 ? 0u - a.lane[i] : a.lane[i];
                break;
            case Code::kLut:
            case Code::kLutPredicate:
                lut(out, a, b, c, op.aux);
                if (op.code == Code::kLutPredicate || op.pu != kTrue) {
                    Word result = 0;
                    for (unsigned i = 0; i < 32; ++i)
                        result |= static_cast<Word>(out.lane[i] != 0) << i;
                    tile.define(op.predicate_output(), combine(op, tile, result));
                    if (op.predicate_only()) continue;
                }
                break;
            case Code::kSelect:
            case Code::kFSelect: {
                Vectors::select(out, a, b, tile.masks[op.condition]);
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
                Vectors::fma(out, a, b, c);
                break;
            case Code::kDAdd:
                exact = double_math<Code::kDAdd>(op, tile, ur, a, b, c, out, upper, active, check_fp);
                break;
            case Code::kDMul:
                exact = double_math<Code::kDMul>(op, tile, ur, a, b, c, out, upper, active, check_fp);
                break;
            case Code::kDFma:
                exact = double_math<Code::kDFma>(op, tile, ur, a, b, c, out, upper, active, check_fp);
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
            if (check_fp) {
                const auto patch = active & Vectors::exceptions(a, b, c, out, op.code == Code::kFma);
                if (patch) exact = repair(op, patch, a, b, c, out);
            }
        }
        if (op.native_fp()) {
            const unsigned native = std::popcount(active) - exact;
            stats.precise_fallback_ops += exact;
            stats.fast_fp_ops += native;
            stats.any_fast_fp |= native != 0;
        }
        if (op.ignored_modifier)
            stats.ignored_modifier_ops += std::popcount(active);

        if (op.dst == kZero) continue;
        const Word mask = op.guard == kTrue ? ~Word{0} : active;
        commit<Vectors>(tile.regs[op.dst], out, mask);
        if (op.writes_pair()) commit<Vectors>(tile.regs[op.dst + 1], upper, mask);
    }
}

void portable(std::span<const Op> ops, Tile& tile, const Word* ur,
              bool check_fp, FastExecutionStats& stats, unsigned passes) {
    for (unsigned i = 0; i < passes; ++i)
        run<PortableVectors>(ops, tile, ur, check_fp, stats);
}

#ifdef SEMU_X86_DISPATCH
// A repeated operation with one input equal to the destination has one
// loop-carried value. The other sources and its guard are invariant.
__attribute__((target("avx2,fma,f16c")))
bool accumulate(const Op& op, Tile& tile, const Word* ur, bool check,
                FastExecutionStats& stats, unsigned passes) {
    if (!op.arithmetic() || op.sat || op.dst == kZero) return false;
    const auto active = tile.masks[op.guard];
    if (!active) return true;
    int carried = -1;
    for (int j = 0; j < 3; ++j) {
        const auto& src = op.src[j];
        if (src.kind != Kind::kGpr || src.value != op.dst) continue;
        if (carried >= 0 || (src.mod != Mod::kNone && src.mod != Mod::kNeg)) return false;
        carried = j;
    }
    if (carried < 0) return false;
    auto& dst = tile.regs[op.dst];
    Register x, y, out;
    const auto& a = read(op.src[carried == 0 ? 1 : 0], tile, ur, x);
    const auto& b = read(op.src[carried == 2 ? 1 : 2], tile, ur, y);
    if (check && (X86Vectors::exceptions(dst, a, b, dst, op.code == Code::kFma) & active))
        return false;
    const auto negate = op.src[carried].mod == Mod::kNeg;
    bool completed;
    if (op.code == Code::kFAdd)
        completed = X86Vectors::chain<Code::kFAdd>(out, dst, a, b, passes, negate, check, active);
    else if (op.code == Code::kFMul)
        completed = X86Vectors::chain<Code::kFMul>(out, dst, a, b, passes, negate, check, active);
    else if (carried == 2)
        completed = X86Vectors::chain<Code::kFma, true>(out, dst, a, b, passes, negate, check, active);
    else
        completed = X86Vectors::chain<Code::kFma>(out, dst, a, b, passes, negate, check, active);
    if (!completed) return false;
    commit<X86Vectors>(dst, out, op.guard == kTrue ? ~Word{0} : active);
    const auto count = std::popcount(active) * passes;
    stats.fast_fp_ops += count;
    stats.any_fast_fp = true;
    if (op.ignored_modifier) stats.ignored_modifier_ops += count;
    return true;
}

__attribute__((target("avx2,fma,f16c"), noinline))
void avx2_pass(std::span<const Op> ops, Tile& tile, const Word* ur, bool check_fp,
               FastExecutionStats& stats) {
    run<X86Vectors>(ops, tile, ur, check_fp, stats);
}

__attribute__((target("avx2,fma,f16c")))
void avx2(std::span<const Op> ops, Tile& tile, const Word* ur, bool check_fp,
          FastExecutionStats& stats, unsigned passes) {
    if (passes > 1 && ops.size() == 1 &&
        accumulate(ops.front(), tile, ur, check_fp, stats, passes)) return;
    for (unsigned i = 0; i < passes; ++i)
        avx2_pass(ops, tile, ur, check_fp, stats);
}
#endif

}  // namespace

VectorKernel portable_vector_kernel() { return portable; }

VectorKernel vector_kernel() {
#ifdef SEMU_X86_DISPATCH
    static const auto selected = X86Vectors::available() ? avx2 : portable;
    return selected;
#else
    return portable_vector_kernel();
#endif
}

}  // namespace semu::fast
