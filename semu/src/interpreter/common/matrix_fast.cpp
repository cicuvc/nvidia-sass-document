#include "matrix_fast.hpp"

#include <bit>

#include <semu/fp/fp.hpp>

#include "exceptional.hpp"

#if (defined(__GNUC__) || defined(__clang__)) && \
    (defined(__x86_64__) || defined(__i386__))
#include <immintrin.h>
#define SEMU_MATRIX_X86 1
#endif

namespace semu {
namespace {

using tensor::Format;

bool supported(Format f) {
    return f == Format::kF16 || f == Format::kBf16 || f == Format::kTf32;
}

// Accumulate k and k+8 together, then sum in increasing k order. Both
// paths use the same grouping and round the products separately.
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
__attribute__((target("avx2")))
void vector_row(const float* a, const float* const* b, unsigned k,
                unsigned n, float* out) {
    for (unsigned j = 0; j < n; j += 8) {
        auto sum = _mm256_setzero_ps();
        for (unsigned i = 0; i < 8 && i < k; ++i) {
            auto term = _mm256_mul_ps(_mm256_set1_ps(a[i]), _mm256_loadu_ps(b[i] + j));
            if (i + 8 < k) {
                const auto x = _mm256_set1_ps(a[i + 8]);
                const auto y = _mm256_loadu_ps(b[i + 8] + j);
                term = _mm256_add_ps(term, _mm256_mul_ps(x, y));
            }
            sum = _mm256_add_ps(sum, term);
        }
        _mm256_storeu_ps(out + j, sum);
    }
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

}  // namespace

FastMatrix::FastMatrix(const tensor::Product& product, const RunOptions& options,
                       FastExecutionStats& stats)
    : product_(product),
      stats_(options.mode == ExecutionMode::kFast &&
             product.arithmetic == tensor::Arithmetic::kFloat ? &stats : nullptr),
      enabled_(stats_ && product.scaling == tensor::Scaling::kNone &&
               supported(product.a) && supported(product.b) &&
               product.count > 0 && product.count <= kDepth),
      checked_(options.fast_fp_fallback == FastFpFallback::kExceptional),
      simd_(options.fast_backend != FastBackend::kScalar) {
#ifdef SEMU_MATRIX_X86
    simd_ = simd_ && __builtin_cpu_supports("avx2");
#endif
}

bool FastMatrix::convert(std::uint32_t bits, Format format, float& value) const {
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
        if (checked_ && mag && (mag < 0x20000000u || mag >= 0x5e000000u)) {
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
    float av[kDepth];
    const float* rows[kDepth];
    for (unsigned i = 0; i < product_.count; ++i) {
        const unsigned k = indices ? indices[i] : i;
        if (k >= depth_ || !convert(a[i], product_.a, av[i])) return;
        rows[i] = b_.data() + k * columns_ + first;
    }
    vectorized_ = simd_ && width % 8 == 0;
    if (vectorized_) {
        vector_row(av, rows, product_.count, width, sums_.data() + first);
    } else {
        scalar_row(av, rows, product_.count, width, sums_.data() + first);
    }
    first_ = first;
    end_ = first + width;
}

bool FastMatrix::result(unsigned column, std::uint32_t acc, std::uint32_t& value) {
    if (!stats_) return false;
    const bool half = product_.half_output;
    if (column < first_ || column >= end_ || !valid_b_[column] ||
        (checked_ && (half ? exceptional_f2f(0, acc, 0) : exceptional_f32(acc)))) {
        ++stats_->precise_fallback_ops;
        return false;
    }
    const float c = std::bit_cast<float>(half ? fp::f16_to_f32(acc) : acc);
    const float sum = sums_[column];
    const auto d = std::bit_cast<std::uint32_t>(
        product_.negate_a != product_.negate_b ? c - sum : c + sum);
    const auto packed = half ? fp::f32_to_f16(d, fp::Rnd::kRn, false) : d;
    const bool lost_half = half && (d & 0x7fffffff) && !(packed & 0x7fff);
    if (checked_ && (exceptional_f32(d) || lost_half ||
                     (half && exceptional_f2f(0, packed, 0)))) {
        ++stats_->precise_fallback_ops;
        return false;
    }
    if (vectorized_ && !counted_) {
        ++stats_->simd_instructions;
        counted_ = true;
    }
    ++stats_->fast_fp_ops;
    stats_->any_fast_fp = true;
    value = packed;
    return true;
}

}  // namespace semu
