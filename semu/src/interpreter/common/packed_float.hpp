#pragma once

#include "packed_internal.hpp"

#include <algorithm>
#include <cmath>
#include <limits>

namespace semu::packed {

// F2FP and SM100's Q*4 use the same element formats but different selector
// numbers. Translate those selectors once at decode/issue, then operate on
// explicit formats. TF32 here is compact (19 bits) before register alignment.
enum class Format {
    Invalid, F16, BF16, TF32, E6M9, E5M2, E4M3, E3M4, E3M2, E2M3, E2M1,
    E0M3, E8, S2_6
};

enum class Special { Ieee, NanOnly, Finite };

struct Layout {
    unsigned exponent, fraction;
    Special special;

    constexpr U32 sign() const { return 1u << (exponent + fraction); }
    constexpr U32 max_finite() const {
        if (special == Special::Ieee) return sign() - (1u << fraction) - 1;
        return sign() - (special == Special::NanOnly ? 2 : 1);
    }
    constexpr int bias() const { return int((1u << exponent) >> 1) - 1; }
};

constexpr Layout layout(Format fmt) {
    using enum Format;
    switch (fmt) {
        case F16:  return {5, 10, Special::Ieee};
        case BF16: return {8, 7, Special::Ieee};
        case TF32: return {8, 10, Special::Ieee};
        case E6M9: return {6, 9, Special::Ieee};
        case E5M2: return {5, 2, Special::Ieee};
        case E4M3: return {4, 3, Special::NanOnly};
        case E3M4: return {3, 4, Special::NanOnly};
        case E3M2: return {3, 2, Special::Finite};
        case E2M3: return {2, 3, Special::Finite};
        case E2M1: return {2, 1, Special::Finite};
        case E0M3: return {0, 3, Special::Finite};
        default:   return {0, 0, Special::Finite};  // E8 and S2_6 use dedicated paths.
    }
}

constexpr bool nibble(Format fmt) { return fmt == Format::E0M3 || fmt == Format::E2M1; }

inline double scale(U32 exponent) {
    return exponent == 255 ? std::numeric_limits<double>::quiet_NaN()
                           : std::ldexp(1.0, int(exponent) - 127);
}

inline double unpack(Format fmt, U32 raw) {
    if (fmt == Format::E8) return scale(raw & 0xffu);
    if (fmt == Format::S2_6) return static_cast<std::int8_t>(raw) / 64.0;
    const auto f = layout(fmt);
    const U32 mag = raw & (f.sign() - 1);
    const double sign = raw & f.sign() ? -1.0 : 1.0;
    if (fmt == Format::E0M3) return sign * mag;
    if (mag > f.max_finite()) {
        if (f.special == Special::Ieee && mag == f.max_finite() + 1)
            return sign * std::numeric_limits<double>::infinity();
        return std::numeric_limits<double>::quiet_NaN();
    }
    const int exponent = int(mag >> f.fraction);
    const U32 hidden = 1u << f.fraction;
    const U32 m = (mag & (hidden - 1)) + (exponent ? hidden : 0);
    return sign * std::ldexp(double(m), std::max(exponent, 1) - f.bias() - int(f.fraction));
}

struct Rounding {
    int mode = 0;  // RN=0, RP=2, RZ=3, SM100 RS=4
    U32 random = 0;
    unsigned random_bits = 0;

    // v is nonnegative, finite and already scaled to the destination ULP.
    U32 round(double v) const {
        const auto whole = static_cast<U32>(v);
        const double remainder = v - whole;
        if (mode == 3) return whole;
        if (mode == 2) return whole + (remainder != 0);
        if (mode == 4) {
            const U32 unit = 1u << random_bits;
            const U32 discarded = static_cast<U32>(remainder * unit);
            return whole + (discarded + (random & (unit - 1)) >= unit);
        }
        return whole + (remainder > 0.5 || (remainder == 0.5 && (whole & 1)));
    }
};

inline U32 encode_scale(double value, int mode, bool sat) {
    if (std::isnan(value)) return 255;
    if (std::isinf(value)) return sat ? 254 : 255;
    if (!value) return 0;
    value = std::abs(value);
    const int e = std::ilogb(value);
    const bool up = mode == 2 && value > std::ldexp(1.0, e);
    return U32(std::clamp(e + 127 + int(up), 0, sat ? 254 : 255));
}

// Arithmetic in binary64 keeps every narrow product and every scaled FP8
// value exact before this one rounding. Subnormal codes use a fixed ULP.
// The only ordinary-value cast to U32 is bounded by 2^(fraction+1).
inline U32 pack(Format fmt, double value, bool sat, bool relu, Rounding rnd = {}) {
    if (relu && value <= 0.0) value = 0;
    if (fmt == Format::E8) return encode_scale(value, rnd.mode, sat);
    if (fmt == Format::S2_6) {
        if (std::isnan(value)) return 127;
        const double units = std::clamp(value * 64, sat ? -127.0 : -128.0, 127.0);
        const U32 mag = rnd.round(std::abs(units));
        return (units < 0 ? -mag : mag) & 0xffu;
    }
    const auto f = layout(fmt);
    if (std::isnan(value)) return f.sign() - 1;
    const U32 sign = std::signbit(value) ? f.sign() : 0;
    const double x = std::abs(value);
    if (fmt == Format::E0M3) return sign | rnd.round(std::min(x, 7.0));
    if (x == 0) return sign;
    const auto overflow = [&] {
        if (sat || f.special == Special::Finite || (rnd.mode == 3 && std::isfinite(x)))
            return sign | f.max_finite();
        if (f.special == Special::NanOnly) return f.sign() - 1;
        return sign | (f.max_finite() + 1);
    };
    if (!std::isfinite(x)) return overflow();
    const int exponent = std::ilogb(x);
    const int biased = exponent + f.bias();
    if (biased >= int(1u << f.exponent)) return overflow();
    const int base = std::max(1, biased);
    const double units = std::ldexp(x, int(f.fraction) + f.bias() - base);
    const U32 encoded = (U32(base - 1) << f.fraction) + rnd.round(units);
    return encoded > f.max_finite() ? overflow() : sign | encoded;
}

}  // namespace semu::packed
