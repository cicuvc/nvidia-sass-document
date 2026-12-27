// Dense HMMA.16816.F32 with F16 or BF16 sources. Both exact modes use integer
// FDA for all outputs. Fast mode uses the scalar path's FP32 grouping
// and can route individual outputs to the same exact FDA implementation.
#include "matrix_fast.hpp"

#include <bit>

#include "../../tensor/fda.hpp"

#include <semu/interpreter/interpreter.hpp>

#if !defined(SEMU_PORTABLE_VECTOR_ONLY) && !defined(_MSC_VER) && \
    (defined(__GNUC__) || defined(__clang__)) && (defined(__x86_64__) || defined(__i386__))
#include <immintrin.h>
#define SEMU_HMMA_AVX2 __attribute__((target("avx2")))
#endif

namespace semu {

#ifdef SEMU_HMMA_AVX2
namespace {
constexpr int kFraction = tensor::detail::kFdaFractionBits;
enum class Policy { kExact, kChecked, kNative };

template <unsigned Fraction>
struct Input {
    static_assert(Fraction == 7 || Fraction == 10);
    static constexpr bool half = Fraction == 10;
    static constexpr unsigned mantissa = Fraction;
    static constexpr unsigned hidden = 1u << mantissa;
    static constexpr unsigned exponent = 0x7fffu >> mantissa;
    static constexpr unsigned offset = 127 - (exponent >> 1);
    // At worst all sixteen products align at the same exponent. The
    // partial sum must fit int32, the final absolute value with C uint32.
    static constexpr auto max = 2ull * hidden - 1;
    static constexpr auto bound = 16 * max * max << (kFraction - 2 * mantissa);
    static_assert(bound <= INT32_MAX);
    static_assert(bound + (1ull << (kFraction + 1)) <= UINT32_MAX);
};
using F16 = Input<10>;
using BF16 = Input<7>;

// Each 16x8x16 input fragment consists of four lanes per row
// (column for B). Lane i carries K=2i,2i+1 and K=2i+8,2i+9. The two
// halves of A alternate in four consecutive registers. C and D place a
// pair of columns for each half in the same four-register window.
SEMU_HMMA_AVX2 inline __m256i load_pair(const WarpState& warp, unsigned lane, unsigned reg) {
    const auto* a = warp.threads[lane].gpr.data() + reg;
    const auto* b = warp.threads[lane + 2].gpr.data() + reg;
    return _mm256_set_m128i(_mm_loadu_si128(reinterpret_cast<const __m128i*>(b)),
                            _mm_loadu_si128(reinterpret_cast<const __m128i*>(a)));
}

SEMU_HMMA_AVX2 inline void store_pair(WarpState& warp, unsigned lane, unsigned reg, __m256i v) {
    auto* a = warp.threads[lane].gpr.data() + reg;
    auto* b = warp.threads[lane + 2].gpr.data() + reg;
    _mm_storeu_si128(reinterpret_cast<__m128i*>(a), _mm256_castsi256_si128(v));
    _mm_storeu_si128(reinterpret_cast<__m128i*>(b), _mm256_extracti128_si256(v, 1));
}

// Preserve the checked policy from FastMatrix::convert(). A zero is
// safe, a nonzero product must stay normal and its sum must stay finite.
template <class F>
SEMU_HMMA_AVX2 inline __m256i unsafe(__m256i bits) {
    constexpr int lo = F::half ? 0x0400 : matrix_detail::kWideMin >> 16;
    constexpr int hi = F::half ? 0x7c00 : matrix_detail::kWideEnd >> 16;
    const auto x = _mm256_and_si256(bits, _mm256_set1_epi16(0x7fff));
    const auto small = _mm256_cmpgt_epi16(_mm256_set1_epi16(lo), x);
    const auto large = _mm256_cmpgt_epi16(x, _mm256_set1_epi16(hi - 1));
    return _mm256_andnot_si256(_mm256_cmpeq_epi16(x, _mm256_setzero_si256()),
                               _mm256_or_si256(small, large));
}

SEMU_HMMA_AVX2 inline __m256i exceptional(__m256i bits) {
    const auto x = _mm256_and_si256(bits, _mm256_set1_epi32(0x7fffffff));
    const auto small = _mm256_cmpgt_epi32(_mm256_set1_epi32(0x00800000), x);
    const auto large = _mm256_cmpgt_epi32(x, _mm256_set1_epi32(0x7f7fffff));
    return _mm256_andnot_si256(_mm256_cmpeq_epi32(x, _mm256_setzero_si256()),
                               _mm256_or_si256(small, large));
}

// Widen eight normal or signed-zero FP16 inputs stored in bits 31:16.
// Exceptional inputs go through FDA or scalar half conversion. Keeping
// this in integer AVX2 avoids an additional F16C dispatch requirement.
SEMU_HMMA_AVX2 inline __m256 widen_half(__m256i x) {
    const auto sign = _mm256_and_si256(x, _mm256_set1_epi32(0x80000000u));
    const auto abs = _mm256_xor_si256(x, sign);
    const auto zero = _mm256_cmpeq_epi32(abs, _mm256_setzero_si256());
    const auto biased = _mm256_add_epi32(_mm256_srli_epi32(abs, 3), _mm256_set1_epi32(112 << 23));
    return _mm256_castsi256_ps(_mm256_or_si256(sign, _mm256_andnot_si256(zero, biased)));
}

SEMU_HMMA_AVX2 inline __m256 half_row(const WarpState& w, unsigned lane, unsigned reg) {
    const auto& t = w.threads;
    const auto x = _mm_setr_epi32(t[lane].gpr[reg], t[lane + 1].gpr[reg],
                                  t[lane + 2].gpr[reg], t[lane + 3].gpr[reg]);
    return widen_half(_mm256_slli_epi32(_mm256_cvtepu16_epi32(x), 16));
}

// Keep each pair K=i and K=i+8 together, then add the eight groups
// from left to right, matching scalar_row. No dot-product reassociation.
template <class F>
SEMU_HMMA_AVX2 inline __m256 dot(const WarpState& warp, unsigned lane, unsigned reg, const __m256* b) {
    auto sum = _mm256_setzero_ps();
    if constexpr (F::half) {
        const auto low = half_row(warp, lane, reg);
        const auto high = half_row(warp, lane, reg + 2);
        for (unsigned i = 0; i < 8; ++i) {
            const auto which = _mm256_set1_epi32(i);
            const auto x = _mm256_mul_ps(_mm256_permutevar8x32_ps(low, which), b[i]);
            const auto y = _mm256_mul_ps(_mm256_permutevar8x32_ps(high, which), b[i + 8]);
            sum = _mm256_add_ps(sum, _mm256_add_ps(x, y));
        }
        return sum;
    }
    for (unsigned i = 0; i < 4; ++i) {
        const auto& r = warp.threads[lane + i].gpr;
        const auto low = _mm256_set1_epi32(r[reg]);
        const auto high = _mm256_set1_epi32(r[reg + 2]);
        const auto mask = _mm256_set1_epi32(0xffff0000u);
        const auto a0 = _mm256_castsi256_ps(_mm256_slli_epi32(low, 16));
        const auto a1 = _mm256_castsi256_ps(_mm256_and_si256(low, mask));
        const auto a8 = _mm256_castsi256_ps(_mm256_slli_epi32(high, 16));
        const auto a9 = _mm256_castsi256_ps(_mm256_and_si256(high, mask));
        const auto even = _mm256_add_ps(_mm256_mul_ps(a0, b[i * 2]), _mm256_mul_ps(a8, b[i * 2 + 8]));
        const auto odd =
            _mm256_add_ps(_mm256_mul_ps(a1, b[i * 2 + 1]), _mm256_mul_ps(a9, b[i * 2 + 9]));
        sum = _mm256_add_ps(_mm256_add_ps(sum, even), odd);
    }
    return sum;
}

// Eight columns of B, decomposed only when at least one output uses FDA.
struct AlignedB {
    __m256i exponent[16];
    __m256i significand[16];
};

template <class F>
SEMU_HMMA_AVX2 void split(const __m256* b, AlignedB& parts) {
    const auto one = _mm256_set1_epi32(1);
    for (unsigned k = 0; k < 16; ++k) {
        const auto x = _mm256_castps_si256(b[k]);
        const auto e = _mm256_and_si256(_mm256_srli_epi32(x, F::mantissa + 16),
                                        _mm256_set1_epi32(F::exponent));
        const auto m = _mm256_and_si256(_mm256_srli_epi32(x, 16), _mm256_set1_epi32(F::hidden - 1));
        const auto hidden = _mm256_slli_epi32(_mm256_min_epi32(e, one), F::mantissa);
        parts.exponent[k] = _mm256_add_epi32(_mm256_max_epi32(e, one), _mm256_set1_epi32(F::offset));
        parts.significand[k] = _mm256_or_si256(m, hidden);
    }
}

// FDA finite arithmetic, using the same leading exponent and 25-bit
// RZ alignment as tensor::fda_mixed. Exponents here retain two FP32
// biases, so a zero multiplicand also participates in the maximum.
// Only lanes selected by mask replace the supplied FP32 results.
template <class F>
SEMU_HMMA_AVX2 __m256 aligned_sum(const WarpState& warp, unsigned lane, unsigned reg, const __m256* b,
                                  const AlignedB& parts, __m256 acc, bool subtract, __m256 approximate,
                                  unsigned mask) {
    const auto one = _mm256_set1_epi32(1);
    const auto c = _mm256_castps_si256(acc);
    const auto e = _mm256_and_si256(_mm256_srli_epi32(c, 23), _mm256_set1_epi32(255));
    const auto m = _mm256_and_si256(c, _mm256_set1_epi32(0x7fffff));
    const auto hidden = _mm256_slli_epi32(_mm256_min_epi32(e, one), 23);
    const auto c_num = _mm256_or_si256(m, hidden);
    const auto c_exp = _mm256_add_epi32(_mm256_max_epi32(e, one), _mm256_set1_epi32(127));
    auto top = _mm256_andnot_si256(_mm256_cmpeq_epi32(c_num, _mm256_setzero_si256()), c_exp);
    __m256i products[16], exponents[16];
    for (unsigned k = 0; k < 16; ++k) {
        const auto raw = warp.threads[lane + k / 2 % 4].gpr[reg + k / 8 * 2];
        const unsigned a = (raw >> (16 * (k & 1))) & 0xffff;
        const unsigned ae = a >> F::mantissa & F::exponent;
        const unsigned am = (a & (F::hidden - 1)) + (ae ? F::hidden : 0);
        const auto num = _mm256_set1_epi32(am << (kFraction - 2 * F::mantissa));
        const auto ab = _mm256_mullo_epi32(parts.significand[k], num);
        const auto sign = _mm256_xor_si256(_mm256_castps_si256(b[k]),
                                           _mm256_set1_epi32((a << 16) ^ (unsigned(subtract) << 31)));
        products[k] = _mm256_or_si256(ab, _mm256_and_si256(sign, _mm256_set1_epi32(0x80000000u)));
        exponents[k] = _mm256_add_epi32(parts.exponent[k], _mm256_set1_epi32((ae ? ae : 1) + F::offset));
        top = _mm256_max_epi32(top, exponents[k]);
    }

    // See Input::bound. Add C in 64 bits, after the vector partial sum.
    auto total = _mm256_setzero_si256();
    for (unsigned k = 0; k < 16; ++k) {
        const auto mag = _mm256_and_si256(products[k], _mm256_set1_epi32(0x7fffffff));
        const auto shift = _mm256_sub_epi32(top, exponents[k]);
        const auto term = _mm256_srlv_epi32(mag, shift);
        total = _mm256_add_epi32(total, _mm256_sign_epi32(term, products[k]));
    }
    const auto aligned =
        _mm256_srlv_epi32(_mm256_slli_epi32(c_num, kFraction - 23), _mm256_sub_epi32(top, c_exp));
    alignas(32) int sums[8], input[8], power[8];
    alignas(32) std::uint32_t result[8];
    _mm256_store_si256(reinterpret_cast<__m256i*>(sums), total);
    _mm256_store_si256(reinterpret_cast<__m256i*>(input), _mm256_sign_epi32(aligned, c));
    _mm256_store_si256(reinterpret_cast<__m256i*>(power), top);
    _mm256_store_si256(reinterpret_cast<__m256i*>(result), _mm256_castps_si256(approximate));
    while (mask) {
        const unsigned i = std::countr_zero(mask);
        mask &= mask - 1;
        const auto value = static_cast<std::int64_t>(sums[i]) + input[i];
        const auto mag = static_cast<std::uint32_t>(value < 0 ? -value : value);
        result[i] = tensor::detail::pack_fp32(mag, std::bit_width(mag), value < 0,
                                              power[i] - 2 * 127 - kFraction);
    }
    return _mm256_castsi256_ps(_mm256_load_si256(reinterpret_cast<const __m256i*>(result)));
}

SEMU_HMMA_AVX2 inline unsigned lane_mask(__m256i x) {
    return static_cast<unsigned>(_mm256_movemask_ps(_mm256_castsi256_ps(x)));
}

template <class F, Policy Mode>
SEMU_HMMA_AVX2 inline __m256i unsupported(__m256i x) {
    // Native half subnormals need a full FP16 conversion. For checked
    // execution their affected columns and rows already route to FDA.
    if constexpr (F::half && Mode == Policy::kNative) return unsafe<F>(x);
    const auto field = _mm256_set1_epi16(F::exponent << F::mantissa);
    return _mm256_cmpeq_epi16(_mm256_and_si256(x, field), field);
}

template <class F, Policy Mode>
SEMU_HMMA_AVX2 bool run(WarpState& warp, unsigned ra, unsigned rb, unsigned rc, unsigned rd,
                        bool subtract, FastExecutionStats& stats) {
    constexpr bool exact_only = Mode == Policy::kExact;
    constexpr bool checked = Mode == Policy::kChecked;
    constexpr bool uses_fda = exact_only || checked;
    constexpr bool screen_inputs = uses_fda || F::half;
    // Load B once. For a given K pair, four lanes separate adjacent
    // columns. bad_b tracks both halves of each column until all K pairs
    // have been read.
    auto fallback = _mm256_setzero_si256();
    auto bad_b = _mm256_setzero_si256();
    __m256 b[16];
    for (unsigned i = 0; i < 8; ++i) {
        const auto lane = i % 4;
        const auto reg = rb + i / 4;
        const auto& t = warp.threads;
        const auto x = _mm256_setr_epi32(
            t[lane].gpr[reg], t[lane + 4].gpr[reg], t[lane + 8].gpr[reg], t[lane + 12].gpr[reg],
            t[lane + 16].gpr[reg], t[lane + 20].gpr[reg], t[lane + 24].gpr[reg], t[lane + 28].gpr[reg]);
        if constexpr (checked) bad_b = _mm256_or_si256(bad_b, unsafe<F>(x));
        if constexpr (screen_inputs) fallback = _mm256_or_si256(fallback, unsupported<F, Mode>(x));
        b[2 * i] = _mm256_castsi256_ps(_mm256_slli_epi32(x, 16));
        b[2 * i + 1] = _mm256_castsi256_ps(_mm256_and_si256(x, _mm256_set1_epi32(0xffff0000u)));
    }
    // c[2*i] is row i. c[2*i+1] is row i+8. Keep this order
    // through writeback to avoid another transpose. Even and odd lanes
    // of the two packed A vectors correspond to these same two rows.
    __m256 c[16];
    unsigned bad_rows = 0;
    for (unsigned i = 0; i < 8; ++i) {
        if constexpr (screen_inputs) {
            const auto x = load_pair(warp, 4 * i, ra);
            const auto y = load_pair(warp, 4 * i + 1, ra);
            fallback = _mm256_or_si256(fallback, unsupported<F, Mode>(x));
            fallback = _mm256_or_si256(fallback, unsupported<F, Mode>(y));
            if constexpr (checked) {
                const auto flags = _mm256_or_si256(unsafe<F>(x), unsafe<F>(y));
                const auto ok = _mm256_cmpeq_epi32(flags, _mm256_setzero_si256());
                const unsigned mask = lane_mask(ok) ^ 255;
                bad_rows |= unsigned((mask & 0x55) != 0) << (2 * i);
                bad_rows |= unsigned((mask & 0xaa) != 0) << (2 * i + 1);
            }
        }
        if (rc == 255) {
            c[2 * i] = c[2 * i + 1] = _mm256_setzero_ps();
        } else {
            const auto x = load_pair(warp, 4 * i, rc);
            const auto y = load_pair(warp, 4 * i + 1, rc);
            if constexpr (uses_fda) {
                const auto field = _mm256_set1_epi32(0x7f800000u);
                fallback =
                    _mm256_or_si256(fallback, _mm256_cmpeq_epi32(_mm256_and_si256(x, field), field));
                fallback =
                    _mm256_or_si256(fallback, _mm256_cmpeq_epi32(_mm256_and_si256(y, field), field));
            }
            c[2 * i] = _mm256_castsi256_ps(_mm256_unpacklo_epi64(x, y));
            c[2 * i + 1] = _mm256_castsi256_ps(_mm256_unpackhi_epi64(x, y));
        }
    }
    AlignedB parts;
    unsigned exact = 0;
    __m256 good_b[16];
    const auto* fast_b = b;
    unsigned bad_cols = 0;
    if constexpr (screen_inputs) {
        // No registers or counters have changed, so retrying is safe.
        if (!_mm256_testz_si256(fallback, fallback)) return false;
    }
    if constexpr (!exact_only) {
        // Zero unsafe B columns before the native floating-point dot.
        const auto keep = _mm256_cmpeq_epi32(bad_b, _mm256_setzero_si256());
        bad_cols = lane_mask(keep) ^ 255;
        if (F::half || bad_cols) {
            for (unsigned i = 0; i < 16; ++i) {
                const auto v = _mm256_and_si256(_mm256_castps_si256(b[i]), keep);
                good_b[i] = F::half ? widen_half(v) : _mm256_castsi256_ps(v);
            }
            fast_b = good_b;
        }
    }
    for (unsigned row = 0; row < 16; ++row) {
        const unsigned lane = row / 2 * 4, reg = ra + row % 2;
        unsigned mask = exact_only || ((bad_rows >> row) & 1) ? 255u : bad_cols;
        auto result = _mm256_setzero_ps();
        if constexpr (!exact_only) {
            if (mask != 255) {
                const auto sum = dot<F>(warp, lane, reg, fast_b);
                result = subtract ? _mm256_sub_ps(c[row], sum) : _mm256_add_ps(c[row], sum);
            }
        }
        if constexpr (checked) {
            mask |= lane_mask(exceptional(_mm256_castps_si256(c[row])));
            mask |= lane_mask(exceptional(_mm256_castps_si256(result)));
        }
        if constexpr (uses_fda) {
            if (mask) {
                if (!exact) split<F>(b, parts);
                result = aligned_sum<F>(warp, lane, reg, b, parts, c[row], subtract, result, mask);
                exact += std::popcount(mask);
            }
        }
        c[row] = result;
    }
    // All sources have been consumed. D may overlap any of A/B/C.
    for (unsigned i = 0; i < 8; ++i) {
        const auto x = _mm256_castps_si256(c[2 * i]);
        const auto y = _mm256_castps_si256(c[2 * i + 1]);
        store_pair(warp, 4 * i, rd, _mm256_unpacklo_epi64(x, y));
        store_pair(warp, 4 * i + 1, rd, _mm256_unpackhi_epi64(x, y));
    }
    if constexpr (!exact_only) {
        if (exact < 128) {
            ++stats.simd_instructions;
            stats.fast_fp_ops += 128 - exact;
            stats.any_fast_fp = true;
        }
        stats.precise_fallback_ops += exact;
    }
    return true;
}

template <class F>
bool dispatch(WarpState& warp, unsigned ra, unsigned rb, unsigned rc, unsigned rd, bool subtract,
              const RunOptions& options, FastExecutionStats& stats) {
    if (options.mode != ExecutionMode::kFast)
        return run<F, Policy::kExact>(warp, ra, rb, rc, rd, subtract, stats);
    if (options.fast_fp_fallback == FastFpFallback::kExceptional)
        return run<F, Policy::kChecked>(warp, ra, rb, rc, rd, subtract, stats);
    return run<F, Policy::kNative>(warp, ra, rb, rc, rd, subtract, stats);
}

}  // namespace

bool dense_hmma(WarpState& warp, unsigned ra, unsigned rb, unsigned rc, unsigned rd,
                tensor::Format format, bool subtract, const RunOptions& options,
                FastExecutionStats& stats) {
    if (options.fast_backend == FastBackend::kScalar || ra > 251 || rb > 253 ||
        (rc != 255 && rc > 251) || rd > 251 || !__builtin_cpu_supports("avx2"))
        return false;
    if (format == tensor::Format::kBf16)
        return dispatch<BF16>(warp, ra, rb, rc, rd, subtract, options, stats);
    if (format == tensor::Format::kF16)
        return dispatch<F16>(warp, ra, rb, rc, rd, subtract, options, stats);
    return false;
}

#else

bool dense_hmma(WarpState&, unsigned, unsigned, unsigned, unsigned, tensor::Format, bool,
                const RunOptions&, FastExecutionStats&) {
    return false;
}

#endif

}  // namespace semu
