// Shared and global atomics use the same endian-independent RMW operation.
// See tests/asm_construct/probe_redg_reds.py for packed widths, FTZ and NaNs.
#include "values.hpp"

#include <semu/fp/fp.hpp>

namespace semu {
namespace mem {
namespace {

bool supported(AtomicOperation spec, std::uint64_t bytes) {
    using enum AtomicOp;
    using enum AtomicFormat;
    switch (spec.format) {
        case kInteger:
            if (spec.op >= kCount) return false;
            if (bytes == 16) return spec.op == kExch || spec.op == kCas;
            return bytes == 4 || (spec.op != kInc && spec.op != kDec);
        case kF16: case kBF16:
            return bytes >= 2 && (spec.op == kAdd || spec.op == kMin || spec.op == kMax);
        case kF32: return bytes >= 4 && spec.op == kAdd;
        case kF64: return bytes == 8 && spec.op == kAdd;
    }
    return false;
}

std::uint32_t half_op(AtomicOperation spec, std::uint16_t a, std::uint16_t b) {
    const bool bf = spec.format == AtomicFormat::kBF16;
    const auto x = bf ? std::uint32_t{a} << 16 : fp::f16_to_f32(a);
    const auto y = bf ? std::uint32_t{b} << 16 : fp::f16_to_f32(b);
    constexpr auto rn = fp::Rnd::kRn;
    if (spec.op == AtomicOp::kAdd) {
        const auto sum = fp::fadd(x, y, rn, false, false);
        if ((sum & 0x7fffffffu) > 0x7f800000u) return 0x7fffu;
        return bf ? fp::f32_to_bf16(sum, rn, false) : fp::f32_to_f16(sum, rn, false);
    }
    // min/max ignore a single NaN. A monotonic key orders -0 below +0 and
    // preserves subnormal values even with a non-default host FP environment.
    const bool nan_a = (x & 0x7fffffffu) > 0x7f800000u;
    const bool nan_b = (y & 0x7fffffffu) > 0x7f800000u;
    if (nan_a) return nan_b ? 0x7fffu : b;
    if (nan_b) return a;
    const auto key = [](std::uint32_t raw) {
        return raw & 0x80000000u ? ~raw : raw ^ 0x80000000u;
    };
    return (key(x) < key(y)) == (spec.op == AtomicOp::kMin) ? a : b;
}

std::uint64_t pair(const MemValue& v) {
    return (std::uint64_t{v[1]} << 32) | v[0];
}

MemValue split(std::uint64_t bits) {
    return {static_cast<std::uint32_t>(bits), static_cast<std::uint32_t>(bits >> 32)};
}

}  // namespace

Status validate(AtomicOperation spec, std::uint64_t bytes, const MemValue* compare) {
    if (!valid_width(bytes) || !supported(spec, bytes))
        return Status::failure(Error(ErrorCode::kNotSupported,
                                      "invalid atomic operation or width"));
    if (spec.op == AtomicOp::kCas && !compare)
        return Status::failure(Error::invalid_argument("atomic CAS requires a compare operand"));
    return Status::success();
}

MemValue reduce(AtomicOperation spec, std::uint64_t bytes, const MemValue& previous,
                const MemValue& operand, const MemValue* compare) {
    using enum AtomicOp;
    if (spec.format == AtomicFormat::kF64)
        return split(fp::fadd64(pair(previous), pair(operand), fp::Rnd::kRn, false));
    if (spec.format != AtomicFormat::kInteger) {
        if (bytes == 2) return {half_op(spec, previous[0], operand[0])};
        MemValue result{};
        for (unsigned i = 0; i < bytes / 4; ++i) {
            const auto x = previous[i], y = operand[i];
            if (spec.format == AtomicFormat::kF32)
                result[i] = fp::fadd(x, y, fp::Rnd::kRn, spec.flush, false);
            else
                result[i] = half_op(spec, x, y) | (half_op(spec, x >> 16, y >> 16) << 16);
        }
        return result;
    }
    if (spec.op == kExch) return operand;
    if (bytes == 16) return previous == *compare ? operand : previous;  // CAS.128
    const auto mask = UINT64_MAX >> (64 - 8 * bytes);
    const auto sign = std::uint64_t{1} << (8 * bytes - 1);
    const auto x = pair(previous) & mask;
    const auto y = pair(operand) & mask;
    switch (spec.op) {
        case kAdd: return split(x + y);
        case kMin: return x < y ? previous : operand;
        case kMax: return x > y ? previous : operand;
        case kMinSigned: return (x ^ sign) < (y ^ sign) ? previous : operand;
        case kMaxSigned: return (x ^ sign) > (y ^ sign) ? previous : operand;
        case kAnd: return split(x & y);
        case kOr: return split(x | y);
        case kXor: return split(x ^ y);
        case kInc: return split(x >= y ? 0 : x + 1);
        case kDec: return split(!x || x > y ? y : x - 1);
        case kCas: return x == (pair(*compare) & mask) ? operand : previous;
        default: return previous;  // validate() rejects all other combinations
    }
}

}  // namespace mem

Status MemoryService::atomic_shared(std::vector<std::uint8_t>& shared, std::uint64_t off,
                                    std::uint64_t width, AtomicOperation op,
                                    const MemValue& operands, MemValue& old,
                                    const MemValue* cmp) {
    if (auto st = mem::validate(op, width, cmp); !st.ok()) return st;
    if (off > shared.size() || width > shared.size() - off)
        return Status::failure(Error(ErrorCode::kOob, "shared atomic out of bounds"));
    if (off % width)
        return Status::failure(Error(ErrorCode::kAlignmentViolation, "misaligned shared atomic"));
    auto* location = shared.data() + off;
    const auto previous = mem::load(location, width);
    mem::store(location, mem::reduce(op, width, previous, operands, cmp), width);
    old = previous;
    return Status::success();
}

Status MemoryService::atom_shared(std::vector<std::uint8_t>& shared, std::uint64_t off,
                                  std::uint64_t width, AtomicOp op, const MemValue& operands,
                                  MemValue& old, const MemValue* cmp) {
    return atomic_shared(shared, off, width, {op}, operands, old, cmp);
}

}  // namespace semu
