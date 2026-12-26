#include "packed_float.hpp"

#include <algorithm>

namespace semu::packed {
namespace {

// All narrow merges prepend the selected low bits of C to the new pair.
// H1 keeps the old upper half in place. The .24 and .28 forms shift C.
U32 merge_pair(U32 a, U32 b, U32 c, unsigned width, bool h1) {
    const U32 pair = (a << width) | b;
    if (width == 16) return pair;
    if (width == 8 && h1) return pair | (c & 0xffff0000u);
    return pair | (c << (2 * width));
}

std::int32_t clamp_int(std::int32_t x, unsigned width, bool sign, int sat) {
    if (sat == 0) return x;
    const int limit = 1 << (width - unsigned(sign));
    return std::clamp(x, sign && sat != 2 ? -limit : 0, limit - 1);
}

U32 byte_from_float(U32 bits, bool sign, bool trunc, bool relu, bool ntz) {
    const float x = std::bit_cast<float>(bits);
    if (std::isnan(x)) return ntz || relu ? 0u : 0x80u;
    // Clamp before conversion so infinities and finite overflow never reach
    // the host's float-to-integer cast. ROUND is nearest with even ties.
    const auto clamped = std::clamp(x, sign && !relu ? -128.f : 0.f, sign ? 127.f : 255.f);
    int out = static_cast<int>(clamped);
    if (!trunc) {
        const float frac = std::abs(clamped - static_cast<float>(out));
        if (frac > 0.5f || (frac == 0.5f && (out & 1))) out += clamped < 0 ? -1 : 1;
    }
    return U32(out) & 0xffu;
}

U32 nibbles_to_half(U32 byte, bool sign) {
    const auto convert = [&](U32 x) {
        const int v = int(x & 15u);
        const float f = static_cast<float>(sign && v >= 8 ? v - 16 : v);
        return U32(fp::f32_to_f16(std::bit_cast<U32>(f), fp::Rnd::kRn, false));
    };
    return (convert(byte >> 4) << 16) | convert(byte);
}

}  // namespace

void convert_integer(Operands& ops, U32 mask, M op) {
    const Sources s(ops);
    const unsigned dst = ops.value("dstfmt"), src = ops.value("srcfmt");
    const auto rnd = static_cast<fp::Rnd>(ops.value("rnd"));
    const bool ntz = ops.value("ntz"), relu = ops.value("relu");
    const bool h1 = ops.value("extract", ops.value("extract_limited")) == 1;
    const unsigned byte = ops.value("selB");
    const int sat = ops.value("satrelu");
    const bool sign = dst & 1;
    constexpr unsigned widths[] = {8, 16, 2, 4};
    const auto width = widths[(dst >> 1) & 3];
    const U32 low_mask = (1u << width) - 1;
    for_lanes(mask, s.d, [&](unsigned lane) {
        const U32 a = ops.u32(s.a, lane), b = ops.u32(s.b, lane), c = ops.u32(s.c, lane);
        U32 out;
        if (op == M::kI2I || op == M::kUI2I) {
            // SATONLY is implicit, including when the spelling omits .SAT.
            out = U32(clamp_int(std::bit_cast<std::int32_t>(b), width, sign, 1));
        } else if (op == M::kI2FP || op == M::kUI2FP) {
            if (src < 2) {  // SM100 F16x2.{U4x2,S4x2}
                out = nibbles_to_half(b >> (8 * byte), src == 1);
            } else {
                out = U32(fp::i2f(b, 1, src, rnd, false));
            }
        } else if (op == M::kF2IP || op == M::kUF2IP) {
            auto convert = [&](U32 bits) {
                return byte_from_float(bits, sign, rnd == fp::Rnd::kRz, relu, ntz);
            };
            out = merge_pair(convert(a), convert(b), c, 8, h1);
        } else {
            auto convert = [&](U32 bits) {
                return U32(clamp_int(std::bit_cast<std::int32_t>(bits), width, sign, sat)) & low_mask;
            };
            out = merge_pair(convert(a), convert(b), c, width, h1);
        }
        ops.write(s.d, lane, out);
    });
}

namespace {

enum class Merge { PackAB, MergeC, UnpackB, PackB, UnpackBMergeC, PackABMergeC };

Format destination(unsigned field, Architecture arch, bool uniform) {
    using enum Format;
    if (uniform) {
        // SM100 has only the combined F16.F32 variant. SM120 UDP uses
        // different codes, including BF16=0 and F16=1.
        if (arch == Architecture::kSm100) return F16;
        constexpr Format formats[] = {BF16, F16, Invalid, TF32, E5M2, E4M3};
        return field < std::size(formats) ? formats[field] : Invalid;
    }
    if (arch == Architecture::kSm90) {
        constexpr Format formats[] = {F16, BF16, E6M9, TF32, E5M2, E4M3};
        return field < std::size(formats) ? formats[field] : Invalid;
    }
    constexpr Format formats[] = {F16, BF16, E0M3, E2M1, Invalid, TF32, E2M3, E3M2,
                                  E5M2, E4M3, E3M4, S2_6, E8};
    return field < std::size(formats) ? formats[field] : Invalid;
}

Format unpack_source(unsigned field, bool uniform) {
    using enum Format;
    if (uniform) return field == 0 ? E5M2 : field == 1 ? E4M3 : Invalid;
    constexpr Format formats[] = {Invalid, Invalid, E5M2, E4M3, E0M3, E2M1, E2M3, E3M2,
                                  E3M4, Invalid, S2_6, E8};
    return field < std::size(formats) ? formats[field] : Invalid;
}

// A and B use the high and low halves of C as random bits for an RS
// conversion to half or bfloat. For four FP8/FP4 values ptxas emits two
// instructions. C retains the unused random bytes for the second issue.
Rounding rounding(int mode, Format fmt, U32 c, unsigned index) {
    if (mode != 4) return {mode};
    if (fmt == Format::F16 || fmt == Format::BF16)
        return {mode, c >> (index * 16), fmt == Format::F16 ? 13u : 16u};
    return {mode, c >> (index ? 24 : nibble(fmt) ? 8 : 16), 8};
}

struct FloatConversion {
    Merge merge;
    Format dest, source;
    bool sat, relu;
    int rnd;
    unsigned extract, scale_selector;

    U32 upconvert(U32 b, U32 c) const {
        const unsigned width = nibble(source) ? 4 : 8;
        const U32 pair = b >> (2 * width * extract);
        U32 result = 0;
        for (unsigned i = 0; i < 2; ++i) {
            double x = unpack(source, pair >> (width * i));
            if (dest == Format::BF16 && source != Format::E8) {
                // H0/H1 select independent UE8M0 scales for each half.
                // B0..B3 broadcast one scale to both halves.
                const unsigned byte = scale_selector < 2 ? scale_selector * 2 + i
                                                          : scale_selector - 2;
                x *= scale((c >> (8 * byte)) & 255u);
            }
            result |= pack(dest, x, sat, relu) << (16 * i);
        }
        return result;
    }

    U32 apply(U32 a, U32 b, U32 c) const {
        if (merge == Merge::UnpackB) return upconvert(b, c);
        if (merge == Merge::PackB) {
            return pack(Format::TF32, std::bit_cast<float>(b), sat, relu, {rnd}) << 13;
        }
        const auto convert = [&](unsigned i) {
            double x = merge == Merge::UnpackBMergeC ? unpack(source, b >> (16 * i))
                                                      : std::bit_cast<float>(i ? a : b);
            if (dest == Format::S2_6) {
                // The high two bytes of C divide A and B respectively.
                // The low two bytes move to the high half of D.
                // SM120 SASS preserves a subnormal before division. In
                // particular (0x00010001 / 2^-127) rounds to code 1.
                x /= scale((c >> (16 + i * 8)) & 255u);
            }
            return pack(dest, x, sat, relu, rounding(rnd, dest, c, i));
        };
        if (merge == Merge::MergeC && rnd != 4)
            return merge_pair(0, convert(0), c, 8, extract == 1);
        const unsigned width = merge == Merge::PackAB ? 16 : nibble(dest) ? 4 : 8;
        return merge_pair(convert(1), convert(0), c, width, extract == 1);
    }
};

}  // namespace

bool convert_float(Operands& ops, U32 mask, const DecodedInstruction& inst) {
    const Sources s(ops);
    const bool uniform = inst.mnemonic == M::kUF2FP;
    const auto merge = static_cast<Merge>(ops.value("merge"));
    const auto dst = destination(ops.value("dstfmt"), inst.architecture, uniform);
    const auto srcfmt = ops.value("srcfmt");
    const auto src = merge == Merge::UnpackB ? unpack_source(srcfmt, uniform)
                                             : srcfmt == 9 ? Format::BF16 : Format::F16;
    const unsigned extract = ops.value("selB", ops.value("extract_B", ops.value("extract")));
    const unsigned scale_selector = ops.value("iswzC");
    if (!s.d || !s.b || dst == Format::Invalid || src == Format::Invalid ||
        merge > Merge::PackABMergeC || scale_selector > 5 ||
        extract > (merge == Merge::UnpackB && nibble(src) ? 3u : 1u))
        return false;
    const FloatConversion conversion{merge, dst, src,
        ops.value(dst == Format::S2_6 ? "satnarrow" : "satfinite") != 0,
        ops.value("relu") != 0, int(ops.value("rndMode")), extract, scale_selector};
    for_lanes(mask, s.d, [&](unsigned lane) {
        const U32 value = conversion.apply(ops.u32(s.a, lane), ops.u32(s.b, lane),
                                           ops.u32(s.c, lane));
        ops.write(s.d, lane, value);
    });
    return true;
}

}  // namespace semu::packed
