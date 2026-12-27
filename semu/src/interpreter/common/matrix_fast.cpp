#include "matrix_fast.hpp"

#include <bit>
#include <cmath>

#include <semu/fp/fp.hpp>

#include "exceptional.hpp"
#include "packed_float.hpp"

#if !defined(SEMU_PORTABLE_VECTOR_ONLY) && !defined(_MSC_VER) && \
    (defined(__GNUC__) || defined(__clang__)) && \
    (defined(__x86_64__) || defined(__i386__))
#include <cpuid.h>
#include <immintrin.h>
#define SEMU_MATRIX_X86 1
#endif

namespace semu {
namespace {

using tensor::Format;

bool wide_format(Format f) {
    return f == Format::kF16 || f == Format::kBf16 || f == Format::kTf32;
}

// Fold two E8M0 scale bytes into a single power of two. Only normal
// FP32 factors can be encoded by writing the biased exponent directly.
constexpr bool normal_scale(int exponent) {
    return exponent >= -126 && exponent <= 127;
}

constexpr float pow2_normal(int exponent) {
    return std::bit_cast<float>(static_cast<unsigned>(exponent + 127) << 23);
}

// Reduce products congruent modulo 8 first, then sum the eight groups
// in increasing order. Both paths round the products separately.
void scalar_row(const float* a, const float* const* b, unsigned k,
                unsigned n, float* out) {
    for (unsigned j = 0; j < n; ++j) {
        float sums[8]{};
        for (unsigned i = 0; i < k; ++i) sums[i % 8] += a[i] * b[i][j];
        float sum = 0;
        for (float v : sums) sum += v;
        out[j] = sum;
    }
}

#ifdef SEMU_MATRIX_X86
bool has_f16c() {
    static const bool available = [] {
        unsigned a, b, c, d;
        return __get_cpuid(1, &a, &b, &c, &d) && (c & bit_F16C);
    }();
    return available;
}

// Input words carry a half in the low 16 bits. VCVTPH2PS quiets NaNs
// but keeps their payloads. Match the scalar converter's canonical NaN.
__attribute__((target("avx2,f16c")))
void expand_half(const std::uint32_t* input, float* output, unsigned length) {
    const auto canonical = _mm256_castsi256_ps(_mm256_set1_epi32(fp::kCanonicalNan32));
    for (unsigned i = 0; i < length; i += 8) {
        const auto raw = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(input + i));
        const auto bits = _mm256_and_si256(raw, _mm256_set1_epi32(0xffff));
        const auto packed = _mm_packus_epi32(_mm256_castsi256_si128(bits),
                                              _mm256_extracti128_si256(bits, 1));
        const auto values = _mm256_cvtph_ps(packed);
        const auto nan = _mm256_cmp_ps(values, values, _CMP_UNORD_Q);
        _mm256_storeu_ps(output + i, _mm256_blendv_ps(values, canonical, nan));
    }
}

__attribute__((target("avx2")))
inline void grouped_row(const float* a, const float* const* b, unsigned k,
                        unsigned n, float* out) {
    for (unsigned j = 0; j < n; j += 8) {
        auto sum = _mm256_setzero_ps();
        for (unsigned i = 0; i < 8 && i < k; ++i) {
            auto term = _mm256_mul_ps(_mm256_set1_ps(a[i]), _mm256_loadu_ps(b[i] + j));
            for (unsigned p = i + 8; p < k; p += 8) {
                const auto x = _mm256_set1_ps(a[p]);
                const auto y = _mm256_loadu_ps(b[p] + j);
                term = _mm256_add_ps(term, _mm256_mul_ps(x, y));
            }
            sum = _mm256_add_ps(sum, term);
        }
        _mm256_storeu_ps(out + j, sum);
    }
}

// Expose the usual depths as constants so the compiler can unroll the
// inner product without changing the accumulation order or requiring FMA.
__attribute__((target("avx2")))
void vector_row(const float* a, const float* const* b, unsigned k,
                unsigned n, float* out) {
    if (k == 16) return grouped_row(a, b, 16, n, out);
    if (k == 32) return grouped_row(a, b, 32, n, out);
    grouped_row(a, b, k, n, out);
}
#else
// Expose eight independent columns to the compiler's loop vectorizer.
void vector_row(const float* a, const float* const* b, unsigned k,
                unsigned n, float* out) {
    for (unsigned j = 0; j < n; j += 8) {
        float sums[8][8]{};
        for (unsigned i = 0; i < k; ++i)
            for (unsigned c = 0; c < 8; ++c)
                sums[i % 8][c] += a[i] * b[i][j + c];
        float total[8]{};
        for (const auto& group : sums)
            for (unsigned c = 0; c < 8; ++c) total[c] += group[c];
        for (unsigned c = 0; c < 8; ++c) out[j + c] = total[c];
    }
}
#endif

// Both arrays have the same number of columns. The accumulator cannot
// alias the internal tile. In particular, an instruction with USE_C=0
// must not read stale TMEM words, even for exceptional FP bit patterns.
#ifdef SEMU_MATRIX_X86
__attribute__((target("avx2")))
#endif
void write_sums(std::span<std::uint32_t> output, const float* sums,
                bool accumulate, bool subtract) {
    for (std::size_t j = 0; j < output.size(); ++j) {
        const auto c = accumulate ? std::bit_cast<float>(output[j]) : 0.0f;
        output[j] = std::bit_cast<std::uint32_t>(subtract ? c - sums[j] : c + sums[j]);
    }
}

}  // namespace

// Byte-encoded FP inputs use the same formats as F2FP. Widen each
// possible byte once. The table also tracks subnormal *source* encodings,
// which become normal FP32 values and cannot be detected after widening.
struct FastMatrix::Lookup {
    std::array<float, 256> values;
    std::array<bool, 256> exceptional;

    explicit Lookup(packed::Format fmt, unsigned shift = 0) {
        const auto layout = packed::layout(fmt);
        for (unsigned i = 0; i < values.size(); ++i) {
            const unsigned bits = i >> shift;
            values[i] = static_cast<float>(packed::unpack(fmt, bits));
            const auto mag = bits & (layout.sign() - 1);
            exceptional[i] = mag > layout.max_finite() ||
                             (mag && mag < (1u << layout.fraction));
        }
    }
};

const FastMatrix::Lookup* FastMatrix::byte_lookup(Format f) {
    using F = packed::Format;
    static const Lookup e4m3(F::E4M3), e5m2(F::E5M2), e3m4(F::E3M4);
    static const Lookup e2m3(F::E2M3), e3m2(F::E3M2), e2m1(F::E2M1, 2);
    static const Lookup nibble(F::E2M1);
    switch (f) {
        case Format::kFp8E4M3: return &e4m3;
        case Format::kFp8E5M2: return &e5m2;
        case Format::kFp8E3M4: return &e3m4;
        case Format::kFp8E2M3: return &e2m3;
        case Format::kFp8E3M2: return &e3m2;
        case Format::kFp8E2M1: return &e2m1;
        case Format::kMxfp4E2M1: return &nibble;
        default: return nullptr;
    }
}

// Used only when no input can request exceptional fallback. Do not pay
// the per-element checked conversion cost during dense tile expansion.
void FastMatrix::widen(const std::uint32_t* input, float* output, unsigned length,
                       Format format, const Lookup* bytes) const {
    if (bytes) {
        for (unsigned i = 0; i < length; ++i) output[i] = bytes->values[input[i] & 255u];
    } else if (format == Format::kF16) {
#ifdef SEMU_MATRIX_X86
        if (simd_ && length % 8 == 0 && has_f16c()) {
            expand_half(input, output, length);
            return;
        }
#endif
        for (unsigned i = 0; i < length; ++i)
            output[i] = std::bit_cast<float>(fp::f16_to_f32(input[i]));
    } else {
        for (unsigned i = 0; i < length; ++i) {
            const auto bits = format == Format::kBf16 ? input[i] << 16 : input[i] & 0xffffe000u;
            output[i] = std::bit_cast<float>(bits);
        }
    }
}

FastMatrix::FastMatrix(const tensor::Product& product, const RunOptions& options,
                       FastExecutionStats& stats)
    : product_(product),
      stats_(options.mode == ExecutionMode::kFast ? &stats : nullptr),
      enabled_(stats_ && product.count > 0 && product.count <= kDepth),
      checked_(options.fast_fp_fallback == FastFpFallback::kExceptional),
      simd_(options.fast_backend != FastBackend::kScalar) {
    if (enabled_ && product.arithmetic != tensor::Arithmetic::kFloat) {
        integer_.emplace(product);
    } else if (enabled_ && product.bits == 4) {
        enabled_ = product.count == 64 && (product.block == 16 || product.block == 32) &&
                   (product.scaling == tensor::Scaling::kE8M0 ||
                    (product.scaling == tensor::Scaling::kUE4M3 && product.block == 16));
        if (enabled_) {
            groups_ = product.count / product.block;
            lookup_a_ = lookup_b_ = byte_lookup(Format::kMxfp4E2M1);
        }
    } else if (enabled_ && product.bits == 8) {
        lookup_a_ = byte_lookup(product.a);
        lookup_b_ = byte_lookup(product.b);
        enabled_ = lookup_a_ && lookup_b_ && product.count <= 32 &&
                   product.scaling != tensor::Scaling::kUE4M3;
    } else if (enabled_) {
        enabled_ = product.count <= 16 && product.scaling == tensor::Scaling::kNone &&
                   wide_format(product.a) && wide_format(product.b);
    }
#ifdef SEMU_MATRIX_X86
    simd_ = simd_ && __builtin_cpu_supports("avx2");
#else
    if (integer_) simd_ = false;
#endif
}

bool FastMatrix::convert(std::uint32_t bits, Format format, const Lookup* table,
                         float& value) const {
    if (table) {
        const auto byte = bits & 0xffu;
        if (checked_ && table->exceptional[byte]) {
            value = 0;
            return false;
        }
        value = table->values[byte];
        return true;
    }
    std::uint32_t raw;
    if (format == Format::kF16) {
        if (checked_ && exceptional_f2f(0, bits, 0)) {
            value = 0;
            return false;
        }
        raw = fp::f16_to_f32(bits);
    } else {
        raw = format == Format::kBf16 ? bits << 16 : bits & 0xffffe000u;
        // Exponents -63..60 keep all individual products normal and
        // prevent overflow in a sum of up to 16 products. An exceptional
        // input, intermediate risk, accumulator or result uses FDA.
        const auto mag = raw & 0x7fffffffu;
        if (checked_ && mag && (mag < matrix_detail::kWideMin || mag >= matrix_detail::kWideEnd)) {
            value = 0;
            return false;
        }
    }
    value = std::bit_cast<float>(raw);
    return true;
}

void FastMatrix::row(const tensor::Vector& a, const unsigned* indices, unsigned first,
                     unsigned width) {
    end_ = 0;
    if (!enabled_ || first >= columns_) return;
    if (!width) width = columns_ - first;
    if (width > columns_ - first) return;
    vectorized_ = simd_ && width % 8 == 0;
    if (integer_) {
        if (!integer_->row(a, indices, first, width, vectorized_)) return;
        count_vector_issue();
        first_ = first;
        end_ = first + width;
        return;
    }
    float av[kDepth];
    const float* rows[kDepth];
    // A dense row needs neither per-element validity checks nor
    // sparse column selection when exceptional fallback is disabled.
    if (!indices && !checked_ && product_.count <= depth_) {
        widen(a.data(), av, product_.count, product_.a, lookup_a_);
        for (unsigned i = 0; i < product_.count; ++i)
            rows[i] = tile_.data() + i * columns_ + first;
    } else {
        for (unsigned i = 0; i < product_.count; ++i) {
            const unsigned k = indices ? indices[i] : i;
            if (k >= depth_ || !convert(a[i], product_.a, lookup_a_, av[i])) return;
            rows[i] = tile_.data() + k * columns_ + first;
        }
    }
    const unsigned block = product_.count / groups_;
    for (unsigned group = 0; group < groups_; ++group) {
        const auto offset = group * block;
        auto* out = sums(group) + first;
        if (vectorized_) vector_row(av + offset, rows + offset, block, width, out);
        else scalar_row(av + offset, rows + offset, block, width, out);
    }
    first_ = first;
    end_ = first + width;
}

// Scale the group dot product, never the input elements. A very large
// factor on A can be canceled by the inverse factor on B. Combining E8M0
// exponents first preserves that cancellation even at the format limits.
bool FastMatrix::scaled_sum(unsigned column, std::uint32_t sa, std::uint32_t sb,
                            float& sum) {
    sum = 0;
    if (product_.scaling == tensor::Scaling::kE8M0) {
        for (unsigned g = 0; g < groups_; ++g) {
            const auto a = sa >> (8 * g) & 255u, b = sb >> (8 * g) & 255u;
            if (a == 255 || b == 255) {
                if (checked_) return false;
                sum = std::bit_cast<float>(0x7fffffffu);
                return true;
            }
            const int e = static_cast<int>(a + b) - 254;
            // The quantum of a nonzero byte product is at least 2^-32.
            // Its 32-term sum is less than 2^37 in magnitude.
            if (checked_ && (e < -94 || e > 90)) return false;
            const auto v = sums(g)[column];
            sum += normal_scale(e) ? v * pow2_normal(e) : std::ldexp(v, e);
        }
    } else {
        const Lookup& scales = *byte_lookup(Format::kFp8E4M3);
        for (unsigned g = 0; g < groups_; ++g) {
            const auto a = sa >> (8 * g) & 127u, b = sb >> (8 * g) & 127u;
            if (checked_ && (scales.exceptional[a] || scales.exceptional[b])) return false;
            sum += sums(g)[column] * (scales.values[a] * scales.values[b]);
        }
    }
    return true;
}

void FastMatrix::count_vector_issue() {
    if (vectorized_ && !counted_) {
        ++stats_->simd_instructions;
        counted_ = true;
    }
}

bool FastMatrix::store_row(std::span<std::uint32_t> output, bool accumulate,
                           std::uint32_t scale_a, std::span<const std::uint32_t> scale_b) {
    return can_store(output.size(), accumulate) && write_row(output, accumulate, scale_a, scale_b);
}

// Consume one scale byte per block of K in the same order as scaled_sum().
// Keep C intact until every exponent has been checked. If a combined E8M0
// exponent needs ldexp or an E8M0 scale is NaN, result() handles the row.
#ifdef SEMU_MATRIX_X86
__attribute__((target("avx2")))
#endif
bool FastMatrix::write_scaled(std::span<std::uint32_t> output, bool accumulate,
                              std::uint32_t sa, std::span<const std::uint32_t> sb) {
    if (sb.size() != output.size()) return false;
    float scaled[kColumns];
    for (unsigned g = 0; g < groups_; ++g) {
        const auto* v = sums(g) + first_;
        const unsigned a = sa >> (8 * g) & 255u;
        if (product_.scaling == tensor::Scaling::kE8M0) {
            if (a == 255) return false;
            unsigned invalid = 0;
            for (unsigned j = 0; j < sb.size(); ++j) {
                const auto b = sb[j] >> (8 * g) & 255u;
                const int e = static_cast<int>(a + b) - 254;
                const bool ok = b != 255 && normal_scale(e);
                invalid |= !ok;
                scaled[j] = (g ? scaled[j] : 0.0f) + v[j] * pow2_normal(ok ? e : 0);
            }
            if (invalid) return false;
        } else {
            const auto& lookup = byte_lookup(Format::kFp8E4M3)->values;
            const auto left = lookup[a & 127u];
            for (unsigned j = 0; j < sb.size(); ++j) {
                const auto b = sb[j] >> (8 * g) & 127u;
                scaled[j] = (g ? scaled[j] : 0.0f) + v[j] * (left * lookup[b]);
            }
        }
    }
    // Scalar and vector subtraction can choose different NaN signs or
    // payloads, including when two blocks overflow with opposite signs.
    // Reuse the scalar fast epilogue for those rows, with C still intact.
    unsigned nonfinite = 0;
    for (unsigned j = 0; j < sb.size(); ++j) nonfinite |= !std::isfinite(scaled[j]);
    if (nonfinite) return false;
    write_sums(output, scaled, accumulate, product_.negate_a != product_.negate_b);
    return true;
}

bool FastMatrix::write_row(std::span<std::uint32_t> output, bool accumulate,
                           std::uint32_t scale_a, std::span<const std::uint32_t> scale_b) {
    if (integer_) {
        const auto values = integer_->sums().subspan(first_, output.size());
        for (std::size_t j = 0; j < output.size(); ++j)
            output[j] = accumulate ? output[j] + values[j] : values[j];
        return true;
    }
    if (product_.scaling == tensor::Scaling::kNone)
        write_sums(output, sums(0) + first_, accumulate, product_.negate_a != product_.negate_b);
    else if (!write_scaled(output, accumulate, scale_a, scale_b))
        return false;
    count_vector_issue();
    stats_->fast_fp_ops += output.size();
    stats_->any_fast_fp = true;
    return true;
}

bool FastMatrix::result(unsigned column, std::uint32_t acc, std::uint32_t& value,
                        std::uint32_t scale_a, std::uint32_t scale_b) {
    if (!stats_) return false;
    if (integer_) {
        if (column < first_ || column >= end_) return false;
        value = integer_->result(column, acc, scale_a, scale_b);
        return true;
    }
    const bool half = product_.half_output;
    if (column < first_ || column >= end_ || !valid_b_[column] ||
        (checked_ && (half ? exceptional_f2f(0, acc, 0) : exceptional_f32(acc)))) {
        ++stats_->precise_fallback_ops;
        return false;
    }
    const float c = std::bit_cast<float>(half ? fp::f16_to_f32(acc) : acc);
    float sum = sums(0)[column];
    if (product_.scaling != tensor::Scaling::kNone &&
        !scaled_sum(column, scale_a, scale_b, sum)) {
        ++stats_->precise_fallback_ops;
        return false;
    }
    const auto d = std::bit_cast<std::uint32_t>(
        product_.negate_a != product_.negate_b ? c - sum : c + sum);
    const auto packed = half ? fp::f32_to_f16(d, fp::Rnd::kRn, false) : d;
    // Binary32 can round a value just above or below a half-ULP to
    // the exact midpoint. The FDA sum retains those guard bits. Revisit
    // half ties and gradual underflow in the checked policy only.
    const auto mag = d & 0x7fffffffu;
    const bool half_boundary = half && ((mag && mag < 0x38800000u) ||
                                        (mag & 0x1fffu) == 0x1000u);
    if (checked_ && (exceptional_f32(d) || half_boundary ||
                     (half && exceptional_f2f(0, packed, 0)))) {
        ++stats_->precise_fallback_ops;
        return false;
    }
    count_vector_issue();
    ++stats_->fast_fp_ops;
    stats_->any_fast_fp = true;
    value = packed;
    return true;
}

}  // namespace semu
