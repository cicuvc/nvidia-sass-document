#pragma once

#include "internal.hpp"

#include <bit>
#include <cpuid.h>
#include <immintrin.h>

namespace semu::fast {

// Only called from the AVX2 entry point. Keep the ISA requirement local
// to this implementation so the same binary runs on baseline x86 hosts.
#define SEMU_AVX __attribute__((target("avx2,fma,f16c")))

struct X86Vectors {
    using Word = std::uint32_t;

    static bool available() {
        unsigned a, b, c, d;
        return __builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma") &&
               __get_cpuid(1, &a, &b, &c, &d) && (c & bit_F16C);
    }

    static SEMU_AVX __m256i load(const Register& r, unsigned i) {
        return _mm256_load_si256(reinterpret_cast<const __m256i*>(r.lane + i));
    }

    static SEMU_AVX void store(Register& r, unsigned i, __m256i v) {
        _mm256_store_si256(reinterpret_cast<__m256i*>(r.lane + i), v);
    }

    static SEMU_AVX __m256i carry_mask(__m256i a, __m256i sum, __m256i in) {
        // a+b+in overflows iff the sum is below a, or equal to a
        // with in set (b=UINT32_MAX). Bias for the unsigned comparison.
        const auto bias = _mm256_set1_epi32(INT32_MIN);
        const auto less = _mm256_cmpgt_epi32(_mm256_xor_si256(a, bias),
                                              _mm256_xor_si256(sum, bias));
        return _mm256_or_si256(less, _mm256_and_si256(in, _mm256_cmpeq_epi32(a, sum)));
    }

    static SEMU_AVX std::array<Word, 2> add_carry(Register& out, const Register& a,
                                                  const Register& b, const Register& c,
                                                  Word p, Word q, bool flags) {
        Word u = 0, v = 0;
        const auto shift = _mm256_setr_epi32(31, 30, 29, 28, 27, 26, 25, 24);
        for (unsigned i = 0; i < 32; i += 8) {
            const auto pp = _mm256_srai_epi32(_mm256_sllv_epi32(_mm256_set1_epi32(p >> i), shift), 31);
            const auto pq = _mm256_srai_epi32(_mm256_sllv_epi32(_mm256_set1_epi32(q >> i), shift), 31);
            const auto x = load(a, i);
            const auto ab = _mm256_sub_epi32(_mm256_add_epi32(x, load(b, i)), pp);
            const auto abc = _mm256_sub_epi32(_mm256_add_epi32(ab, load(c, i)), pq);
            store(out, i, abc);
            if (flags) {
                const auto first = carry_mask(x, ab, pp);
                const auto second = carry_mask(ab, abc, pq);
                const auto one = _mm256_or_si256(first, second);
                const auto two = _mm256_and_si256(first, second);
                u |= static_cast<Word>(_mm256_movemask_ps(_mm256_castsi256_ps(one))) << i;
                v |= static_cast<Word>(_mm256_movemask_ps(_mm256_castsi256_ps(two))) << i;
            }
        }
        return {u, v};
    }

    static SEMU_AVX void fma(Register& out, const Register& a, const Register& b,
                             const Register& c) {
        for (unsigned i = 0; i < 32; i += 8) {
            const auto x = _mm256_castsi256_ps(load(a, i));
            const auto y = _mm256_castsi256_ps(load(b, i));
            const auto z = _mm256_castsi256_ps(load(c, i));
            store(out, i, _mm256_castps_si256(_mm256_fmadd_ps(x, y, z)));
        }
    }

    // VBLENDVPS only observes sign bits. Expand eight predicate bits at a
    // time by shifting the relevant bit of a broadcast mask into bit 31.
    static SEMU_AVX void select(Register& out, const Register& a, const Register& b,
                                Word mask) {
        const auto shift = _mm256_setr_epi32(31, 30, 29, 28, 27, 26, 25, 24);
        for (unsigned i = 0; i < 32; i += 8) {
            const auto signs = _mm256_sllv_epi32(_mm256_set1_epi32(mask >> i), shift);
            const auto chosen = _mm256_blendv_ps(_mm256_castsi256_ps(load(b, i)),
                                                 _mm256_castsi256_ps(load(a, i)),
                                                 _mm256_castsi256_ps(signs));
            store(out, i, _mm256_castps_si256(chosen));
        }
    }

    // Signed comparisons suffice after masking the sign bit. The inputs
    // and result are inspected as integers so the denormal mode is inert.
    static SEMU_AVX __m256i exceptional(__m256i bits) {
        const auto x = _mm256_and_si256(bits, _mm256_set1_epi32(0x7fffffff));
        const auto high = _mm256_cmpgt_epi32(x, _mm256_set1_epi32(0x7f7fffff));
        const auto low = _mm256_cmpgt_epi32(_mm256_set1_epi32(0x00800000), x);
        return _mm256_or_si256(high, _mm256_andnot_si256(
            _mm256_cmpeq_epi32(x, _mm256_setzero_si256()), low));
    }

    static SEMU_AVX Word exceptions(const Register& a, const Register& b,
                                    const Register& c, const Register& out, bool fma) {
        Word mask = 0;
        for (unsigned i = 0; i < 32; i += 8) {
            auto bad = _mm256_or_si256(exceptional(load(a, i)), exceptional(load(b, i)));
            if (fma) bad = _mm256_or_si256(bad, exceptional(load(c, i)));
            bad = _mm256_or_si256(bad, exceptional(load(out, i)));
            mask |= static_cast<Word>(_mm256_movemask_ps(_mm256_castsi256_ps(bad))) << i;
        }
        return mask;
    }

    // Carry a dependent FP32 accumulator in a YMM register across a
    // counted sequence. Failure leaves the original tile untouched for
    // lane-wise repair, even when overflow happens in the final pass.
    template<Code op, bool addend = false>
    static SEMU_AVX bool chain(Register& out, const Register& initial,
                               const Register& left, const Register& right,
                               unsigned passes, bool negate, bool check, Word active) {
        const auto sign = _mm256_set1_ps(negate ? -0.0f : 0.0f);
        // The four independent vectors hide the latency of dependent FMA.
        __m256 x[4];
        __m256i bad[4]{};
        for (unsigned i = 0; i < 4; ++i) x[i] = _mm256_castsi256_ps(load(initial, i * 8));
        for (unsigned j = 0; j < passes; ++j) {
            for (unsigned i = 0; i < 4; ++i) {
                const auto a = _mm256_castsi256_ps(load(left, i * 8));
                const auto b = _mm256_castsi256_ps(load(right, i * 8));
                x[i] = _mm256_xor_ps(x[i], sign);
                if constexpr (op == Code::kFAdd) x[i] = _mm256_add_ps(x[i], a);
                else if constexpr (op == Code::kFMul) x[i] = _mm256_mul_ps(x[i], a);
                else if constexpr (addend) x[i] = _mm256_fmadd_ps(a, b, x[i]);
                else x[i] = _mm256_fmadd_ps(x[i], a, b);
                if (check) bad[i] = _mm256_or_si256(bad[i], exceptional(_mm256_castps_si256(x[i])));
            }
        }
        for (unsigned i = 0; i < 4; ++i) {
            if (check && (_mm256_movemask_ps(_mm256_castsi256_ps(bad[i])) & (active >> (8 * i))))
                return false;
            store(out, i * 8, _mm256_castps_si256(x[i]));
        }
        return true;
    }

    static SEMU_AVX void butterfly(Register& out, const Register& a, unsigned distance,
                                   Word active) {
        const auto order = _mm256_xor_si256(_mm256_set1_epi32(distance & 7),
                                            _mm256_setr_epi32(0, 1, 2, 3, 4, 5, 6, 7));
        for (unsigned i = 0; i < 32; i += 8) {
            const auto src = load(a, i ^ (distance & 24));
            store(out, i, _mm256_permutevar8x32_epi32(src, order));
        }
        // Preserve the scalar model's choice of self for an absent peer.
        for (auto bits = ~active; bits; bits &= bits - 1) {
            const auto lane = std::countr_zero(bits) ^ distance;
            out.lane[lane] = a.lane[lane];
        }
    }

    static SEMU_AVX __m256i byte_offsets() {
        return _mm256_setr_epi32(0, 0x04040404, 0x08080808, 0x0c0c0c0c,
                                 0, 0x04040404, 0x08080808, 0x0c0c0c0c);
    }

    static SEMU_AVX void permute(Register& out, const Register& a, const Register& b,
                                 unsigned selector) {
        // VPSHUFB uses bit 7 to zero bytes from the opposite source.
        Word ra = 0, rb = 0;
        for (unsigned j = 0; j < 4; ++j, selector >>= 4) {
            const Word idx = selector & 3;
            ra |= (selector & 4 ? 0x80 : idx) << (8 * j);
            rb |= (selector & 4 ? idx : 0x80) << (8 * j);
        }
        const auto base = byte_offsets();
        const auto left = _mm256_add_epi8(base, _mm256_set1_epi32(ra));
        const auto right = _mm256_add_epi8(base, _mm256_set1_epi32(rb));
        for (unsigned i = 0; i < 32; i += 8) {
            store(out, i, _mm256_or_si256(_mm256_shuffle_epi8(load(a, i), left),
                                          _mm256_shuffle_epi8(load(b, i), right)));
        }
    }

    static SEMU_AVX void dynamic_permute(Register& out, const Register& a,
                                        const Register& selector, const Register& c) {
        const auto offsets = byte_offsets();
        for (unsigned i = 0; i < 32; i += 8) {
            // Expand four low nibbles to one selector per byte. Bits 2
            // and 3 become the sign bits of the two VPBLENDVB masks.
            const auto s = _mm256_and_si256(load(selector, i), _mm256_set1_epi32(0xffff));
            const auto pairs = _mm256_and_si256(_mm256_or_si256(s, _mm256_slli_epi32(s, 8)),
                                                 _mm256_set1_epi32(0x00ff00ff));
            const auto index = _mm256_and_si256(
                _mm256_or_si256(pairs, _mm256_slli_epi32(pairs, 4)), _mm256_set1_epi8(15));
            const auto addr = _mm256_or_si256(offsets, _mm256_and_si256(index, _mm256_set1_epi8(3)));
            const auto x = _mm256_shuffle_epi8(load(a, i), addr);
            const auto y = _mm256_shuffle_epi8(load(c, i), addr);
            const auto bytes = _mm256_blendv_epi8(x, y, _mm256_slli_epi32(index, 5));
            const auto sign = _mm256_cmpgt_epi8(_mm256_setzero_si256(), bytes);
            store(out, i, _mm256_blendv_epi8(bytes, sign, _mm256_slli_epi32(index, 4)));
        }
    }

    static SEMU_AVX void widen(Register& out, const Register& a, bool high) {
        for (unsigned i = 0; i < 32; i += 8) {
            const auto input = load(a, i);
            const auto h = high ? _mm256_srli_epi32(input, 16)
                                : _mm256_and_si256(input, _mm256_set1_epi32(0xffff));
            // VPACKUSDW acts on each 128-bit half. Move lanes 4..7 next to
            // the low four before converting the eight packed FP16 values.
            const auto pairs = _mm256_permute4x64_epi64(_mm256_packus_epi32(h, h), 0xd8);
            const auto x = _mm256_cvtph_ps(_mm256_castsi256_si128(pairs));
            const auto nan = _mm256_cmp_ps(x, x, _CMP_UNORD_Q);
            store(out, i, _mm256_castps_si256(_mm256_blendv_ps(
                x, _mm256_castsi256_ps(_mm256_set1_epi32(0x7fffffff)), nan)));
        }
    }

    static SEMU_AVX __m256i bfloat(__m256i x) {
        const auto parity = _mm256_and_si256(_mm256_srli_epi32(x, 16), _mm256_set1_epi32(1));
        const auto bias = _mm256_add_epi32(_mm256_set1_epi32(0x7fff), parity);
        return _mm256_srli_epi32(_mm256_add_epi32(x, bias), 16);
    }

    static SEMU_AVX __m256i pack16(__m256i x, bool bf16) {
        const auto magnitude = _mm256_and_si256(x, _mm256_set1_epi32(0x7fffffff));
        const auto nan = _mm256_cmpgt_epi32(magnitude, _mm256_set1_epi32(0x7f800000));
        const auto h = bf16 ? bfloat(x) :
            _mm256_cvtepu16_epi32(_mm256_cvtps_ph(_mm256_castsi256_ps(x), _MM_FROUND_TO_NEAREST_INT));
        return _mm256_blendv_epi8(h, _mm256_set1_epi32(0x7fff), nan);
    }

    static SEMU_AVX void pack(Register& out, const Register& a, const Register& b,
                              bool bf16) {
        for (unsigned i = 0; i < 32; i += 8)
            store(out, i, _mm256_or_si256(_mm256_slli_epi32(pack16(load(a, i), bf16), 16),
                                          pack16(load(b, i), bf16)));
    }

    static SEMU_AVX Word narrow_bfloat(Register& out, const Register& a, bool check) {
        Word mask = 0;
        for (unsigned i = 0; i < 32; i += 8) {
            const auto x = load(a, i);
            const auto h = bfloat(x);
            store(out, i, h);
            if (check) {
                const auto bad = _mm256_or_si256(exceptional(x), exceptional(_mm256_slli_epi32(h, 16)));
                mask |= static_cast<Word>(_mm256_movemask_ps(_mm256_castsi256_ps(bad))) << i;
            }
        }
        return mask;
    }
};

#undef SEMU_AVX

}  // namespace semu::fast
