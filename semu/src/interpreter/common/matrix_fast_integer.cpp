#include "matrix_fast_integer.hpp"

#include <algorithm>
#include <bit>

#if !defined(SEMU_PORTABLE_VECTOR_ONLY) && !defined(_MSC_VER) && \
    (defined(__GNUC__) || defined(__clang__)) && \
    (defined(__x86_64__) || defined(__i386__))
#include <immintrin.h>
#define SEMU_INT_AVX2 1
#if (defined(__clang__) && __clang_major__ >= 18) || \
    (!defined(__clang__) && __GNUC__ >= 12)
#define SEMU_INT_VNNI 1
#endif
#endif

namespace semu {
namespace {

using U32 = std::uint32_t;
using U16 = std::uint16_t;
using I16 = std::int16_t;
using tensor::detail::byte_value;

// Using two signed 16-bit fields preserves all four S8/U8 combinations
// without saturating intermediate byte products.
U32 pair(const U32* v, bool sign) {
    const auto lo = U16(byte_value(v[0], sign)), hi = U16(byte_value(v[1], sign));
    return lo | (U32{hi} << 16);
}

template<bool Sparse>
void scalar_pairs(const U32* a, const U32* const* b, unsigned words,
                  unsigned n, U32* out) {
    std::fill_n(out, n, 0);
    for (unsigned i = 0; i < words; ++i) {
        const auto x = a[i];
        for (unsigned j = 0; j < n; ++j) {
            const auto y = Sparse ? b[2 * i][j] | (b[2 * i + 1][j] << 16) : b[i][j];
            out[j] += static_cast<U32>(I16(x) * I16(y) + I16(x >> 16) * I16(y >> 16));
        }
    }
}

void scalar_bits(const U32* a, const U32* const* b, unsigned words,
                 unsigned n, U32* out) {
    std::fill_n(out, n, 0);
    for (unsigned i = 0; i < words; ++i)
        for (unsigned j = 0; j < n; ++j)
            out[j] += std::popcount(a[i] & b[i][j]);
}

#ifdef SEMU_INT_AVX2
template<bool Sparse>
__attribute__((target("avx2")))
void vector_pairs(const U32* a, const U32* const* b, unsigned words,
                  unsigned n, U32* out) {
    for (unsigned j = 0; j < n; j += 8) {
        auto sum = _mm256_setzero_si256();
        for (unsigned i = 0; i < words; ++i) {
            const auto x = _mm256_set1_epi32(a[i]);
            const unsigned index = Sparse ? 2 * i : i;
            auto y = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(b[index] + j));
            if constexpr (Sparse) {
                const auto hi = _mm256_loadu_si256(
                    reinterpret_cast<const __m256i*>(b[index + 1] + j));
                y = _mm256_or_si256(y, _mm256_slli_epi32(hi, 16));
            }
            sum = _mm256_add_epi32(sum, _mm256_madd_epi16(x, y));
        }
        _mm256_storeu_si256(reinterpret_cast<__m256i*>(out + j), sum);
    }
}

__attribute__((target("avx2")))
void vector_bits(const U32* a, const U32* const* b, unsigned words,
                 unsigned n, U32* out) {
    // Nibble lookup on both halves of each byte. At most eight words
    // contribute to one output, so each byte counter stays <=64.
    const auto counts = _mm256_broadcastsi128_si256(
        _mm_setr_epi8(0, 1, 1, 2, 1, 2, 2, 3, 1, 2, 2, 3, 2, 3, 3, 4));
    const auto mask = _mm256_set1_epi8(15);
    for (unsigned j = 0; j < n; j += 8) {
        auto sum = _mm256_setzero_si256();
        for (unsigned i = 0; i < words; ++i) {
            const auto y = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(b[i] + j));
            const auto x = _mm256_and_si256(_mm256_set1_epi32(a[i]), y);
            const auto lo = _mm256_shuffle_epi8(counts, _mm256_and_si256(x, mask));
            const auto hi = _mm256_shuffle_epi8(counts,
                _mm256_and_si256(_mm256_srli_epi16(x, 4), mask));
            sum = _mm256_add_epi8(sum, _mm256_add_epi8(lo, hi));
        }
        const auto pairs = _mm256_maddubs_epi16(sum, _mm256_set1_epi8(1));
        const auto totals = _mm256_madd_epi16(pairs, _mm256_set1_epi16(1));
        _mm256_storeu_si256(reinterpret_cast<__m256i*>(out + j), totals);
    }
}
#endif

#ifdef SEMU_INT_VNNI
// VPDPBUSD multiplies unsigned A by signed B. With signed A replace A
// by A+128 and subtract 128*sum(B') per column. With unsigned B replace
// B by B-128 and add 128*sum(A) per row. These two corrections commute.
U32 pack_bytes(const U32* v, bool sign, bool left, std::int32_t& sum) {
    const U32 flip = sign == left ? 128 : 0;
    U32 word = 0;
    for (unsigned i = 0; i < 4; ++i) {
        const U32 value = (v[i] ^ flip) & 255;
        word |= value << (8 * i);
        sum += left ? byte_value(v[i], sign) : byte_value(value, true);
    }
    return word;
}

__attribute__((target("avx2,avxvnni")))
void vector_bytes(const U32* a, const U32* b, const U32* bias, std::int32_t adjust,
                  unsigned words, unsigned stride, unsigned n, U32* out) {
    for (unsigned j = 0; j < n; j += 8) {
        const auto c = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(bias + j));
        auto sum = _mm256_add_epi32(c, _mm256_set1_epi32(adjust));
        for (unsigned i = 0; i < words; ++i) {
            const auto x = _mm256_set1_epi32(a[i]);
            const auto y = _mm256_loadu_si256(
                reinterpret_cast<const __m256i*>(b + i * stride + j));
            sum = _mm256_dpbusd_avx_epi32(sum, x, y);
        }
        _mm256_storeu_si256(reinterpret_cast<__m256i*>(out + j), sum);
    }
}
#endif

}  // namespace

bool FastIntegerMatrix::prepare(unsigned columns, unsigned depth, bool simd) {
    const auto k = product_.count;
    if (!k || !columns || depth > tensor::Vector{}.size() || (depth != k && depth != 2 * k))
        return false;
    columns_ = columns;
    depth_ = depth;
    if (product_.arithmetic == tensor::Arithmetic::kBinary) {
        if (k > 8) return false;
        packing_ = Packing::kBinary;
        words_ = k;
    } else {
        if (product_.bits != 8 || k % 2) return false;
        packing_ = depth == k ? Packing::kPairs : Packing::kSparse;
        words_ = k / 2;
#ifdef SEMU_INT_VNNI
        // At N=8 the extra byte packing and corrections outweigh VNNI.
        if (simd && columns >= 32 && depth == k && k % 4 == 0 &&
            __builtin_cpu_supports("avxvnni")) {
            packing_ = Packing::kBytes;
            words_ = k / 4;
        }
#else
        (void)simd;
#endif
    }
    const auto rows = packing_ == Packing::kSparse || packing_ == Packing::kBinary
        ? depth : words_;
    output_ = rows * columns;
    data_.resize(output_ + columns * (1 + unsigned(packing_ == Packing::kBytes)));
    return true;
}

void FastIntegerMatrix::column(unsigned col, const tensor::Vector& b) {
    const auto sign = product_.signed_b;
    auto* dst = data_.data() + col;
    if (packing_ == Packing::kBinary) {
        for (unsigned i = 0; i < depth_; ++i) dst[i * columns_] = b[i];
    } else if (packing_ == Packing::kSparse) {
        for (unsigned i = 0; i < depth_; ++i) dst[i * columns_] = U16(byte_value(b[i], sign));
#ifdef SEMU_INT_VNNI
    } else if (packing_ == Packing::kBytes) {
        std::int32_t total = 0;
        for (unsigned i = 0; i < words_; ++i)
            dst[i * columns_] = pack_bytes(b.data() + 4 * i, sign, false, total);
        dst[(words_ + 1) * columns_] = product_.signed_a ? U32(-128 * total) : 0;
#endif
    } else {
        for (unsigned i = 0; i < words_; ++i)
            dst[i * columns_] = pair(b.data() + 2 * i, sign);
    }
}

bool FastIntegerMatrix::row(const tensor::Vector& a, const unsigned* indices,
                            unsigned first, unsigned width, bool simd) {
    const bool binary = packing_ == Packing::kBinary;
    const bool sparse = packing_ == Packing::kSparse;
    const auto sign = product_.signed_a;
    const auto rows = sparse || binary ? depth_ : words_;
    auto* out = data_.data() + output_ + first;
    tensor::Vector x;
#ifdef SEMU_INT_VNNI
    if (packing_ == Packing::kBytes) {
        if (!simd) return false;
        std::int32_t total = 0;
        for (unsigned i = 0; i < words_; ++i)
            x[i] = pack_bytes(a.data() + 4 * i, sign, true, total);
        vector_bytes(x.data(), data_.data() + first, out + columns_,
                     product_.signed_b ? 0 : 128 * total, words_, columns_, width, out);
        return true;
    }
#endif
    const U32* y[tensor::Vector{}.size()];
    const auto count = sparse ? 2 * words_ : words_;
    for (unsigned i = 0; i < count; ++i) {
        const auto k = (sparse || binary) && indices ? indices[i] : i;
        if (k >= rows) return false;
        y[i] = data_.data() + k * columns_ + first;
    }
    const auto* lhs = a.data();
    if (!binary) {
        for (unsigned i = 0; i < words_; ++i) x[i] = pair(a.data() + 2 * i, sign);
        lhs = x.data();
    }
    auto compute = binary ? scalar_bits : sparse ? scalar_pairs<true> : scalar_pairs<false>;
#ifdef SEMU_INT_AVX2
    if (simd) compute = binary ? vector_bits : sparse ? vector_pairs<true> : vector_pairs<false>;
#else
    (void)simd;
#endif
    compute(lhs, y, words_, width, out);
    return true;
}

}  // namespace semu
