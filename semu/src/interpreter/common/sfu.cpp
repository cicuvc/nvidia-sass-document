// Special functions used by CUDA math intrinsics. Normal finite results use
// host libm, not NVIDIA table coefficients. See tests/test_sfu.cpp for
// device-measured edge cases and the precision boundary of this model.
#include "sfu.hpp"

#include <bit>
#include <cmath>
#include <numbers>

namespace semu {
namespace {

using U32 = std::uint32_t;
enum class SfuOp : unsigned {
    Cos, Sin, Exp2, Log2, Reciprocal, Rsqrt, Reciprocal64H, Rsqrt64H, Sqrt, Tanh
};

bool unsafe_division(U32 a, U32 b) {
    // The hardware compares biased exponents. A GB202 sweep with six
    // mantissa pairs per boundary confirms both inclusive thresholds.
    const int ea = (a >> 23) & 255;
    const int eb = (b >> 23) & 255;
    return ea < 25 || ea == 255 || eb < 2 || eb > 251 ||
           ea - eb <= -125 || ea - eb >= 127;
}

U32 seed64(SfuOp op, U32 high) {
    const auto bits = fp::flush_f64(std::uint64_t{high} << 32);
    const double x = std::bit_cast<double>(bits);
    const double y = 1.0 / (op == SfuOp::Rsqrt64H ? std::sqrt(x) : x);
    if (std::isnan(y)) return 0x7fffffffu;
    return static_cast<U32>(fp::flush_f64(std::bit_cast<std::uint64_t>(y)) >> 32);
}

float trig(SfuOp op, float x) {
    // The angle is in turns. Reduce before converting to radians so
    // integer turns (even for a large exponent) have exactly zero sine.
    const double turns = std::fmod(std::fabs(static_cast<double>(x)), 1.0);
    if (op == SfuOp::Cos) {
        if (turns == 0.25) return -0.0f;
        if (turns == 0.75) return 0.0f;
        return static_cast<float>(std::cos(turns * (2 * std::numbers::pi)));
    }
    if (turns == 0 || turns == 0.5)
        return std::signbit(x) != (turns == 0.5) ? -0.0f : 0.0f;
    const double y = std::sin(turns * (2 * std::numbers::pi));
    return static_cast<float>(std::signbit(x) ? -y : y);
}

U32 evaluate(SfuOp op, U32 bits) {
    if (op == SfuOp::Reciprocal64H || op == SfuOp::Rsqrt64H)
        return seed64(op, bits);
    if (op == SfuOp::Tanh && (bits & 0x7f800000u) == 0) return bits;
    const float x = std::bit_cast<float>(fp::flush_f32(bits));
    float y = 0;
    switch (op) {
        case SfuOp::Cos: case SfuOp::Sin: y = trig(op, x); break;
        case SfuOp::Exp2: y = std::exp2(x); break;
        case SfuOp::Log2: y = std::log2(x); break;
        case SfuOp::Reciprocal: y = 1.0f / x; break;
        case SfuOp::Rsqrt: y = static_cast<float>(1.0 / std::sqrt(double(x))); break;
        case SfuOp::Sqrt: y = std::sqrt(x); break;
        case SfuOp::Tanh: y = std::tanh(x); break;
        default: return fp::kCanonicalNan32;
    }
    return std::isnan(y) ? fp::kCanonicalNan32 : fp::flush_f32(std::bit_cast<U32>(y));
}

}  // namespace

Status execute_sfu(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                   MemoryService& memory) {
    Operands ops(inst, w, memory);
    if (auto st = ops.resolve(); !st.ok()) return st;
    const auto src = ops.find({"Rb", "URb", "Sb"});
    if (inst.mnemonic == isa::Mnemonic::kFCHK) {
        auto a = ops.find({"Ra"});
        auto p = ops.find({"Pu"});
        for (auto bits = mask; bits; bits &= bits - 1) {
            const unsigned lane = std::countr_zero(bits);
            ops.write_pred(p, lane, unsafe_division(ops.u32(a, lane), ops.u32(src, lane)));
        }
        return Status::success();
    }
    const auto dst = ops.find({"Rd"});
    const auto op = static_cast<SfuOp>(ops.value("mufuop"));
    const auto format = ops.value("fmt");
    const auto shift = ops.value("extract") ? 16 : 0;
    if (op > SfuOp::Tanh || (format && (op == SfuOp::Reciprocal64H || op == SfuOp::Rsqrt64H)))
        return Status::failure(Error::invalid_argument("reserved MUFU operation"));
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        U32 arg = ops.f32(src, lane);
        if (format) {
            const auto half = (ops.u32(src, lane) >> shift) & 0xffffu;
            arg = format == 1 ? fp::f16_to_f32(half) : half << 16;
            if (src && (src->flags & 2)) arg &= 0x7fffffffu;
            if (Operands::negate(src)) arg ^= 0x80000000u;
        }
        U32 result = evaluate(op, arg);
        if (format) {
            if (result == fp::kCanonicalNan32) result = 0x7fffu;
            else if (format == 1) result = fp::f32_to_f16(result, fp::Rnd::kRn, false);
            else result = fp::f32_to_bf16(result, fp::Rnd::kRn, false);
        }
        ops.write(dst, lane, result);
    }
    return Status::success();
}

}  // namespace semu
