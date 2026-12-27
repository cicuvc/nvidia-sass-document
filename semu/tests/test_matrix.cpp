// CPU-only tensor instruction tests. The fixture steps decoded SASS with
// distinct values in each lane so a lane-local implementation cannot pass.
#include <semu/interpreter/interpreter.hpp>
#include <semu/fp/fp.hpp>
#include <semu/tensor/matrix.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <initializer_list>
#include <span>
#include <stdexcept>

#include "../src/interpreter/common/matrix_fast.hpp"
#include "test_framework.hpp"

namespace {
using namespace semu;
using enum Architecture;

// assembler.assemble_flat with control words [7:7:{}:5:1]. MMA vectors
// deliberately overwrite the A fragment in R8, B starts at R12, C at R16.
constexpr Word128 hmma{0x0000000c0808723cULL, 0x000fca0000001810ULL};
constexpr Word128 bf16{0x0000000c0808723cULL, 0x000fca0000041810ULL};
constexpr Word128 tf32{0x0000000c0808723cULL, 0x000fca0000081010ULL};
constexpr Word128 f16_out{0x0000000c0808723cULL, 0x000fca0000000810ULL};
constexpr Word128 qmma{0x0000000c0808727aULL, 0x000fca0000006c10ULL};  // E5M2 x E4M3
constexpr Word128 imma{0x0000000c08087237ULL, 0x000fca0000445c10ULL};
constexpr Word128 dmma{0x0000000c0808723fULL, 0x000fca0000000010ULL};
constexpr Word128 bmma{0x0000000c0808723dULL, 0x000fca0000014410ULL};
constexpr Word128 ldsm{0x000000000208783bULL, 0x000fca0000000200ULL};
constexpr Word128 ldsmt{0x000000000208783bULL, 0x000fca0000004200ULL};
constexpr Word128 stsm{0x0000000802007844ULL, 0x000fca0000000200ULL};
constexpr Word128 stsmt{0x0000000802007844ULL, 0x000fca0000004200ULL};
constexpr Word128 movm{0x000000000808723aULL, 0x000fca0000000000ULL};
constexpr Word128 arrive{0x00000000000079c5ULL, 0x000fca0000000000ULL};
constexpr Word128 wait0{0x00008000000079c5ULL, 0x000fca0000010000ULL};
constexpr Word128 hgmma_ss{0x00000000040879f0ULL, 0x000fca0008700808ULL};
constexpr Word128 hgmma_rs{0x000000040c087df0ULL, 0x000fca000c000808ULL};
constexpr Word128 hgmma_sr{0x0000000c040875f0ULL, 0x000fca0008700808ULL};
constexpr Word128 igmma{0x00000000040879f1ULL, 0x000fca0008741008ULL};
constexpr Word128 qgmma{0x00000000040879f3ULL, 0x000fca0008700808ULL};
constexpr Word128 bgmma{0x00000000040879f2ULL, 0x000fca0008714008ULL};

Kernel kernel(Architecture arch, std::initializer_list<Word128> words) {
    Kernel k;
    k.architecture = arch;
    k.symbol_name = "matrix";
    for (const auto& word : words) {
        const auto result = Decoder::instance(arch).decode(word);
        if (!result.is_unique()) throw std::runtime_error("matrix fixture decode failed");
        auto& w = k.predecoded.emplace_back();
        w.lo = word.lo;
        w.hi = word.hi;
        w.inst = result.instruction().clone();
        w.pc = w.inst->pc = k.text_size;
        w.unique = true;
        k.text_size += 16;
    }
    return k;
}

struct Fixture {
    Kernel program;
    LaunchEnv env;
    RunOptions options;
    Interpreter interpreter;
    CtaState& cta;
    WarpState& warp;

    Fixture(Architecture arch, std::initializer_list<Word128> words,
            unsigned lanes = 32, ExecutionMode mode = ExecutionMode::kPrecise,
            unsigned cluster = 1, FastBackend backend = FastBackend::kSimd,
            FastFpFallback fallback = FastFpFallback::kExceptional)
        : program(kernel(arch, words)),
          env{{cluster, 1, 1}, {lanes, 1, 1}, {cluster, 1, 1}}, options{},
          interpreter(program, env, 1024, [&] {
              options.mode = mode;
              options.fast_backend = backend;
              options.fast_fp_fallback = fallback;
              options.memory.shared_size = 32768;
              return options;
          }()),
          cta(interpreter.ctas()[0]), warp(cta.warps[0]) {}

    StepGroupFrame step(bool success = true) {
        StepGroupFrame frame;
        CHECK(interpreter.step_group(&frame, nullptr, nullptr));
        CHECK(frame.fault.has_value() != success);
        return frame;
    }
};

constexpr auto architectures = std::array{kSm90, kSm100, kSm120};

TEST(ldsm_stsm_scatter_and_transpose) {
    for (const auto arch : architectures) {
        for (const bool transpose : {false, true}) {
            Fixture f(arch, {transpose ? stsmt : stsm, transpose ? ldsm : ldsmt, movm});
            for (unsigned t = 0; t < 32; ++t) {
                auto& r = f.warp.threads[t].gpr;
                r[2] = 16 * ((7 * t + 3) % 32);
                for (unsigned g = 0; g < 4; ++g) {
                    const unsigned x = 64 * g + 2 * t;
                    r[8 + g] = x | ((x + 1) << 16);
                }
            }
            CHECK_EQ(f.step().accesses.size(), 32u);
            const auto read = f.step();
            CHECK_EQ(read.accesses.size(), 32u);
            for (unsigned t = 0; t < 32; ++t) {
                const auto& r = f.warp.threads[t].gpr;
                for (unsigned g = 0; g < 4; ++g) {
                    const unsigned x = 64 * g + (t % 4) * 16 + t / 4;
                    CHECK_EQ(r[8 + g], x | ((x + 8) << 16));
                }
            }
            f.step();
            for (unsigned t = 0; t < 32; ++t)
                CHECK_EQ(f.warp.threads[t].gpr[8], 2 * t | ((2 * t + 1) << 16));
        }
    }
}

TEST(ldsm_stsm_cluster_local_rank) {
    // Triton tensor descriptor load/store, block [128], cluster [2].
    // The address at CTA rank 1 still contains bit 24 at LDSM/STSM.
    for (const auto arch : architectures) {
        Fixture f(arch, {stsm, ldsmt}, 32, ExecutionMode::kPrecise, 2);
        auto& group = f.interpreter.ctas();
        CHECK_EQ(group.size(), 2u);
        for (unsigned rank = 0; rank < 2; ++rank) {
            auto& w = group[rank].warps[0];
            for (unsigned lane = 0; lane < 32; ++lane) {
                auto& r = w.threads[lane].gpr;
                r[2] = (rank << 24) | (0x400 + 16 * lane);
                for (unsigned g = 0; g < 4; ++g) {
                    const unsigned x = 256 * rank + 64 * g + 2 * lane;
                    r[8 + g] = x | ((x + 1) << 16);
                }
            }
        }
        for (unsigned i = 0; i < 4; ++i) CHECK_EQ(f.step().accesses.size(), 32u);
        for (unsigned rank = 0; rank < 2; ++rank) {
            const auto& w = group[rank].warps[0];
            for (unsigned lane = 0; lane < 32; ++lane) {
                for (unsigned g = 0; g < 4; ++g) {
                    const unsigned x = 256 * rank + 64 * g + (lane % 4) * 16 + lane / 4;
                    CHECK_EQ(w.threads[lane].gpr[8 + g], x | ((x + 8) << 16));
                }
            }
        }
    }

    // Rank 1 is a valid peer of rank 0, but shared::cta cannot address it.
    Fixture remote(kSm90, {stsm}, 32, ExecutionMode::kPrecise, 2);
    remote.warp.threads[0].gpr[8] = 0x12345678;
    remote.warp.threads[31].gpr[2] = 1u << 24;
    const auto failed = remote.step(false);
    CHECK(failed.fault && failed.fault->kind() == FaultKind::kIllegalMemoryAccess);
    CHECK(failed.accesses.empty());
    for (const auto& cta : remote.interpreter.ctas()) CHECK_EQ(cta.shared[0], 0u);
}

TEST(shared_fault_is_atomic) {
    Fixture f(kSm90, {stsm});
    f.warp.threads[0].gpr[8] = 0x12345678;
    f.warp.threads[31].gpr[2] = 1;
    const auto frame = f.step(false);
    CHECK(frame.fault && frame.fault->kind() == FaultKind::kAlignmentFault);
    CHECK(frame.accesses.empty());
    CHECK_EQ(f.cta.shared[0], 0u);
}

TEST(shared_matrix_bytes_and_padded_subbytes) {
    constexpr Word128 st8{0x0000000802007844ULL, 0x000fca0000008800ULL};
    constexpr Word128 ld8{0x000000000208783bULL, 0x000fca0000013800ULL};
    constexpr Word128 ld6{0x000000000208783bULL, 0x000fca000000b000ULL};
    constexpr Word128 ld4{0x000000000208783bULL, 0x000fca000000a800ULL};
    constexpr Word128 lds4{0x000000000208783bULL, 0x000fca0000009000ULL};
    Fixture f(kSm120, {st8, ld8, ld6, ld4, lds4});
    for (unsigned t = 0; t < 32; ++t) {
        auto& r = f.warp.threads[t].gpr;
        r[2] = t * 16;
        for (unsigned i = 0; i < 4; ++i)
            r[8] |= (16 * (2 * (t % 4) + i % 2) + t / 4 + i / 2 * 8) << (8 * i);
    }
    f.step();
    for (unsigned i = 0; i < 128; ++i) {
        CHECK_EQ(f.cta.shared[i], i);
        f.cta.shared[i + 128] = static_cast<std::uint8_t>(i + 128);
    }
    f.step();
    for (unsigned t = 0; t < 32; ++t) {
        const auto& r = f.warp.threads[t].gpr;
        const auto base = t % 4 * 64 + t / 4;
        CHECK_EQ(r[8], 0x30201000u + base * 0x01010101u);
        CHECK_EQ(r[9], 0x38281808u + base * 0x01010101u);
    }
    // U6 fields straddle bytes. The U4x16P64TO8 read places each nibble
    // in bits 3:0, per the GB202 probe. Integer S4 sign-extends.
    for (unsigned kind = 0; kind < 3; ++kind) {
        const unsigned bits = kind == 0 ? 6 : 4;
        const unsigned width = kind == 2 ? 8 : 16;
        std::fill(f.cta.shared.begin(), f.cta.shared.end(), 0);
        for (unsigned row = 0; row < 8; ++row) {
            f.warp.threads[row].gpr[2] = row * width;
            for (unsigned i = 0; i < 16; ++i) {
                const auto v = (7 * i + row) & ((1u << bits) - 1);
                for (unsigned j = 0; j < bits; ++j) {
                    const auto pos = i * bits + j;
                    f.cta.shared[row * width + pos / 8] |= ((v >> j) & 1) << (pos % 8);
                }
            }
        }
        f.step();
        for (unsigned t = 0; t < 32; ++t) {
            const auto word = f.warp.threads[t].gpr[8];
            for (unsigned i = 0; i < 4; ++i) {
                auto v = (7 * (4 * (t % 4) + i) + t / 4) & ((1u << bits) - 1);
                if (kind == 2 && v >= 8) v |= 0xf0;
                CHECK_EQ((word >> (8 * i)) & 255, v);
            }
        }
    }
}

TEST(hmma_gathers_all_lanes_before_writeback) {
    for (auto arch : architectures) {
        for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast}) {
            Fixture f(arch, {hmma}, 32, mode);
            // A[row,k] = row + k, B[k,col] = k == col. Verify both the
            // bottom half of the tile and both accumulator columns.
            for (unsigned t = 0; t < 32; ++t) {
                auto& r = f.warp.threads[t].gpr;
                for (unsigned i = 0; i < 8; ++i) {
                    const auto row = t / 4 + (i / 2 % 2) * 8;
                    const auto k = t % 4 * 2 + i % 2 + (i / 4) * 8;
                    const auto v = fp::f32_to_f16(std::bit_cast<std::uint32_t>(float(row + k)),
                                                 fp::Rnd::kRn, false);
                    r[8 + i / 2] |= std::uint32_t{v} << (16 * (i % 2));
                }
                if (t / 8 == t % 4) r[12] = 0x3c00u << (16 * (t / 4 % 2));
                for (unsigned j = 0; j < 4; ++j)
                    r[16 + j] = std::bit_cast<std::uint32_t>(float(j));
            }
            f.step();
            for (unsigned t = 0; t < 32; ++t) {
                for (unsigned j = 0; j < 4; ++j) {
                    const auto row = t / 4 + j / 2 * 8;
                    const auto col = t % 4 * 2 + j % 2;
                    const auto result = std::bit_cast<float>(f.warp.threads[t].gpr[8 + j]);
                    CHECK_EQ(result, float(row + col + j));
                }
            }
        }
    }
}

TEST(torch_cutlass_sparse_tf32) {
    // First hmma_sparse_ words from the three libtorch_cuda.so 2.13.0
    // SparseGemmWithEpilogueVisitor variants. D and C overlap at R4.
    constexpr std::uint64_t high[] = {
        0x244fe20000081a04ULL, 0x250fe20000081a04ULL, 0x004fe20000081a04ULL};
    auto select = [](unsigned row, unsigned pair) {
        return (row ^ (row >> 3) ^ pair ^ (pair >> 2)) & 1;
    };
    for (unsigned a = 0; a < architectures.size(); ++a) {
        const Word128 word{0x0000024c4804723cULL, high[a]};
        for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kMechanism, ExecutionMode::kFast}) {
            Fixture f(architectures[a], {word}, 32, mode);
            for (unsigned lane = 0; lane < 32; ++lane) {
                auto& r = f.warp.threads[lane].gpr;
                const unsigned group = lane / 4, q = lane % 4;
                // A[row,pair] = row + pair + 1. B[2*j:2*j+2,j] = (1,2)
                // isolates the two choices for one pair at each output.
                for (unsigned i = 0; i < 4; ++i) {
                    const unsigned row = group + (i % 2) * 8, pair = q + i / 2 * 4;
                    const unsigned k = q + 4 * i;
                    r[72 + i] = std::bit_cast<std::uint32_t>(float(row + pair + 1));
                    r[76 + i] = std::bit_cast<std::uint32_t>(k / 2 == group ? float(k % 2 + 1) : 0.f);
                    r[4 + i] = std::bit_cast<std::uint32_t>(float(i + 1));
                }
                // With selector 0 the first two lanes hold the four-bit
                // codes for K=0..7 and K=8..15, each covering two rows.
                r[2] = 0;
                if (q < 2) {
                    for (unsigned i = 0; i < 8; ++i) {
                        const auto bit = select(group + i / 4 * 8, q * 4 + i % 4);
                        r[2] |= (bit ? 14u : 4u) << (4 * i);
                    }
                }
            }
            f.step();
            for (unsigned lane = 0; lane < 32; ++lane) {
                for (unsigned i = 0; i < 4; ++i) {
                    const unsigned row = lane / 4 + i / 2 * 8, col = lane % 4 * 2 + i % 2;
                    const auto expected = (row + col + 1) * (1 + select(row, col)) + i + 1;
                    CHECK_EQ(std::bit_cast<float>(f.warp.threads[lane].gpr[4 + i]), float(expected));
                }
            }
        }
    }
}

TEST(hmma_indexed_accumulator_and_sparse_fragments) {
    constexpr Word128 indexed{0x0000000c08067e79ULL, 0x000fca0008001800ULL};
    constexpr Word128 sparse16{0x00000e0c0808723cULL, 0x000fca0000001a10ULL};
    constexpr Word128 sparse32{0x0000140c0808723cULL, 0x000fca0000005a10ULL};
    Fixture f(kSm120, {indexed, sparse16, sparse32});
    f.warp.ur[6] = 24;
    for (auto& t : f.warp.threads) {
        std::fill_n(t.gpr.begin() + 8, 6, 0x3c003c00u);
        std::fill_n(t.gpr.begin() + 24, 4, 0x40000000u);
    }
    f.step();
    for (const auto& t : f.warp.threads)
        for (unsigned j = 24; j < 28; ++j) CHECK_EQ(t.gpr[j], 0x41900000u);
    for (unsigned count : {8u, 16u}) {
        for (unsigned t = 0; t < 32; ++t) {
            auto& r = f.warp.threads[t].gpr;
            std::fill_n(r.begin() + 8, 4, 0x3c003c00u);
            // B has a repeating [1, 1, 2, 2] pattern. Top rows select
            // entries 0,1 and bottom rows select 2,3 of each quartet.
            std::fill_n(r.begin() + 12, 4, t % 2 ? 0x40004000u : 0x3c003c00u);
            r[count == 8 ? 14 : 20] = 0xeeee4444;
        }
        f.step();
        for (const auto& t : f.warp.threads)
            for (unsigned j = 0; j < 4; ++j)
                CHECK_EQ(std::bit_cast<float>(t.gpr[8 + j]), float(count * (1 + j / 2)));
    }
}

TEST(warp_qmma_sm120_measured_specials_and_padding) {
    // One 8-warp GB202 launch. Each warp repeated one byte in all
    // elements of each source, then exported d0 of lane 0. See MATRIX.md.
    constexpr std::uint64_t lo = 0x0000000c0808727aULL;
    constexpr Word128 e5m2{lo, 0x000fca000000ec10ULL};
    constexpr Word128 e3m2{lo, 0x000fca000014ec10ULL};
    constexpr Word128 e2m3{lo, 0x000fca0000282c10ULL};
    constexpr Word128 e2m1{lo, 0x000fca000028ec10ULL};
    constexpr unsigned pos = 0x7f800000, neg = 0xff800000, nan = 0x7fffffff;
    struct Case { unsigned a, b, c, expected; };
    constexpr Case cases[] = {
        {0x7c, 0xbc, 0, neg},   {0xfc, 0xbc, 0, pos},
        {0x7c, 0x00, 0, nan},   {0x7c, 0x3c, neg, nan},
        {0x7c, 0xfc, 0, neg},   {0x7d, 0x3c, 0, nan},
        {0xbc, 0x7c, 0, neg},   {0x7c, 0x3c, 0, pos},
    };
    auto verify = [](Fixture& f, Case c) {
        for (auto& t : f.warp.threads) {
            std::fill_n(t.gpr.begin() + 8, 4, c.a * 0x01010101u);
            std::fill_n(t.gpr.begin() + 12, 2, c.b * 0x01010101u);
            std::fill_n(t.gpr.begin() + 16, 4, c.c);
        }
        f.step();
        CHECK_EQ(f.warp.threads[0].gpr[8], c.expected);
    };
    for (auto c : cases) {
        Fixture f(kSm120, {e5m2});
        verify(f, c);
    }
    for (auto op : {e3m2, e2m3, e2m1}) {
        const unsigned one = op.hi == e3m2.hi ? 12 : 8;
        for (unsigned pad : {0u, 64u, 128u, 192u, 32u, 1u, 2u, 3u}) {
            Fixture f(kSm120, {op});
            const float expected = pad == 32 ? -32.f : 32.f + (pad & 3) * (one == 12 ? 8 : 4);
            verify(f, {one | pad, one, 0, std::bit_cast<unsigned>(expected)});
        }
    }
}

TEST(warp_mxqmma_sm120_signed_scaled_and_truncated) {
    // MXQMMA.SF.16832.F32.S2_6.S2_6.E8.1X, repeated element values.
    // A subset of the GB202 measurements in matrix_sm120_mxqmma.py.
    constexpr Word128 op{0x713012100c18747eULL, 0x000fd00000003e14ULL};
    struct Case { unsigned a, b, sa, sb, c, d; };
    constexpr Case cases[] = {
        {0x80, 0x40, 127, 127, 0, 0xc2800000},
        {0xff, 0x01, 127, 127, 0, 0xbc000000},
        {0x01, 0x7f, 104, 127, 0x3f800000, 0x3f800000},
        {0xff, 0x7f, 104, 127, 0x3f800000, 0x3f7ffffe},
        {0x01, 0x01, 0, 112, 0, 1},
        {0xff, 0x01, 0, 111, 0, 0},
        {0x00, 0x40, 254, 254, 0x3f800000, 0x3f800000},
        {0x40, 0x40, 255, 127, 0, 0x7fffffff},
    };
    for (const auto& v : cases) {
        Fixture f(kSm120, {op});
        for (auto& t : f.warp.threads) {
            std::fill_n(t.gpr.begin() + 12, 4, v.a * 0x01010101u);
            std::fill_n(t.gpr.begin() + 16, 2, v.b * 0x01010101u);
            t.gpr[18] = v.sa * 0x01010101u;
            t.gpr[19] = v.sb * 0x01010101u;
            std::fill_n(t.gpr.begin() + 20, 4, v.c);
        }
        f.step();
        for (const auto& t : f.warp.threads) CHECK_EQ(t.gpr[24], v.d);
    }
}

TEST(warp_hmma_sm120_measured_subnormal_results) {
    // Same vectors as tensor_sm120_probe.py. Each product repeats 16
    // times in BF16 and 8 times in TF32. Both sign cases of a result
    // smaller than the least positive subnormal truncate to positive zero.
    struct Case { unsigned a, b, c, expected; };
    constexpr Case narrow[] = {
        {0x0080, 0x3d00, 0, 0x400000}, {0x0080, 0x3200, 0, 1},
        {0x0080, 0x3180, 0, 0}, {0x8080, 0x3180, 0, 0},
        {0x0001, 0x3f80, 0, 0x100000}, {0, 0, 1, 1},
        {0, 0, 0x7fffff, 0x7fffff}, {0x0080, 0x3d00, 0x80400000, 0},
    };
    constexpr Case wide[] = {
        {0x00800000, 0x3d800000, 0, 0x400000}, {0x00800000, 0x32800000, 0, 1},
        {0x00800000, 0x32000000, 0, 0}, {0x80800000, 0x32000000, 0, 0},
        {0x00002000, 0x3f800000, 0, 0x10000}, {0, 0, 1, 1},
        {0, 0, 0x7fffff, 0x7fffff}, {0x00800000, 0x3d800000, 0x80400000, 0},
    };
    auto verify = [](Word128 op, Case c, unsigned repeat, ExecutionMode mode) {
        Fixture f(kSm120, {op}, 32, mode);
        for (auto& t : f.warp.threads) {
            std::fill_n(t.gpr.begin() + 8, 4, c.a * repeat);
            std::fill_n(t.gpr.begin() + 12, 2, c.b * repeat);
            std::fill_n(t.gpr.begin() + 16, 4, c.c);
        }
        f.step();
        CHECK_EQ(f.warp.threads[0].gpr[8], c.expected);
    };
    for (const auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast}) {
        for (auto c : narrow) verify(bf16, c, 0x10001, mode);
        for (auto c : wide) verify(tf32, c, 1, mode);
    }
}

TEST(half_accumulator_rounds_fixed_point_sum_once) {
    // GB202 matrix_sm120_half.py, warp 0. C+half an ULP is an even
    // tie. Another positive 2^-25 relative to C breaks the tie, but an
    // intermediate truncation to FP32 would erase that term.
    using enum tensor::Format;
    struct Case {
        tensor::Format fmt;
        unsigned k, a0, b0, a1, b1, c;
    };
    constexpr Case cases[] = {
        {kF16, 8, 0x3c00, 0x1000, 0x0c00, 0x0800, 0x3c00},
        {kF16, 16, 0x3c00, 0x1000, 0x0c00, 0x0800, 0x3c00},
        {kFp8E4M3, 32, 0x38, 0x18, 1, 1, 0x5800},
        {kFp8E5M2, 32, 0x3c, 0x10, 0x0c, 0x08, 0x3c00},
    };
    tensor::Product p;
    p.half_output = true;
    for (const auto& v : cases) {
        p.a = p.b = v.fmt;
        p.count = v.k;
        p.bits = v.fmt == kF16 ? 16 : 8;
        tensor::Vector a{v.a0, v.a1}, b{v.b0};
        CHECK_EQ(p.dot(a, b, v.c), v.c);
        CHECK_EQ(p.dot(a, b, v.c + 1), v.c + 2);
        b[1] = v.b1;
        CHECK_EQ(p.dot(a, b, v.c), v.c + 1);
        RunOptions opts;
        opts.mode = ExecutionMode::kFast;
        opts.fast_fp_fallback = FastFpFallback::kExceptional;
        FastExecutionStats stats;
        FastMatrix batch(p, opts, stats);
        batch.prepare(8, p.count, [&](unsigned, unsigned k) { return b[k]; });
        batch.row(a);
        std::uint32_t rounded = 0;
        CHECK(!batch.result(0, v.c, rounded));
        CHECK_EQ(stats.precise_fallback_ops, 1u);
        p.negate_a = true;
        CHECK_EQ(p.dot(a, b, v.c | 0x8000u), (v.c | 0x8000u) + 1);
        p.negate_a = false;
    }
    // Warps 1–3. A negative tie rounding to zero loses its sign.
    p.a = p.b = kF16;
    p.count = p.bits = 16;
    CHECK_EQ(p.dot({0x8001}, {0x3800}, 0), 0u);
    CHECK_EQ(p.dot({0x8001}, {0x3c00}, 0), 0x8001u);
    CHECK_EQ(p.dot({0x7bff}, {0x3c00}, 0x4800), 0x7bffu);
    CHECK_EQ(p.dot({0x7bff}, {0x3c00}, 0x4c00), 0x7c00u);
    CHECK_EQ(p.dot({0x7c00}, {0}, 0), 0x7fffu);
}

TEST(fast_matrix_exceptional_inputs_and_accumulators) {
    // Most of the 16x8 matrix has ordinary values. One row and one
    // column intersect at infinity times zero, a second row carries NaN.
    for (auto backend : {FastBackend::kScalar, FastBackend::kSimd, FastBackend::kLlvm}) {
        Fixture f(kSm120, {hmma}, 32, ExecutionMode::kFast, 1, backend);
        for (auto& t : f.warp.threads) {
            std::fill_n(t.gpr.begin() + 8, 4, 0x3c003c00u);
            std::fill_n(t.gpr.begin() + 12, 2, 0x40004000u);
        }
        f.warp.threads[0].gpr[8] = 0x3c007c00;
        f.warp.threads[4].gpr[8] = 0x3c007e00;
        f.warp.threads[0].gpr[12] = 0x40000000;
        f.warp.threads[8].gpr[16] = 0xff800000;
        f.step();
        for (unsigned lane = 0; lane < 32; ++lane) {
            for (unsigned j = 0; j < 4; ++j) {
                const auto row = tensor::row(lane, j);
                const auto col = tensor::column(lane, j);
                auto value = std::bit_cast<unsigned>(col ? 32.f : 30.f);
                if (!row) value = col ? 0x7f800000 : 0x7fffffff;
                if (row == 1) value = 0x7fffffff;
                if (row == 2 && col == 0) value = 0xff800000;
                CHECK_EQ(f.warp.threads[lane].gpr[8 + j], value);
            }
        }
    }
}

TEST(fast_matrix_all_byte_encodings) {
    // Put each raw byte in one column and multiply by a row of 32 ones.
    // These sums are exact binary32 values, even for the subnormal codes.
    // The checked policy falls back on specials and subnormals in the
    // source format. Count all padding aliases as distinct byte inputs.
    struct Case { tensor::Format fmt; unsigned exceptional; };
    using enum tensor::Format;
    constexpr Case cases[] = {
        {kFp8E4M3, 16}, {kFp8E5M2, 14}, {kFp8E3M4, 32},
        {kFp8E2M3, 56}, {kFp8E3M2, 24}, {kFp8E2M1, 32}};
    for (const auto c : cases) {
        tensor::Product p;
        p.a = kFp8E4M3;
        p.b = c.fmt;
        p.bits = 8;
        p.count = 32;
        tensor::Vector a{};
        a.fill(0x38);
        for (auto backend : {FastBackend::kScalar, FastBackend::kSimd}) {
            for (auto policy : {FastFpFallback::kNone, FastFpFallback::kExceptional}) {
                RunOptions options;
                options.mode = ExecutionMode::kFast;
                options.fast_backend = backend;
                options.fast_fp_fallback = policy;
                FastExecutionStats stats;
                FastMatrix matrix(p, options, stats);
                matrix.prepare(256, p.count, [](unsigned col, unsigned) { return col; });
                matrix.row(a);
                for (unsigned col = 0; col < 256; ++col) {
                    std::uint32_t value = 0;
                    if (!matrix.result(col, 0, value)) continue;
                    tensor::Vector b{};
                    b.fill(col);
                    const auto ref = p.dot(a, b, 0);
                    if (ref == 0x7fffffffu) {
                        CHECK(policy == FastFpFallback::kNone);
                        CHECK((value & 0x7fffffffu) > 0x7f800000u);
                    } else {
                        CHECK_EQ(value, ref);
                    }
                }
                const auto expected = policy == FastFpFallback::kNone ? 0 : c.exceptional;
                CHECK_EQ(stats.precise_fallback_ops, expected);
                CHECK_EQ(stats.fast_fp_ops, 256 - expected);
            }
        }
    }
}

TEST(fast_matrix_counts_and_grouping) {
    constexpr Word128 stop{0x794dULL, 0xfea0003800000ULL};
    LaunchEnv env;
    env.block[0] = 32;
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast}) {
        RunOptions opts;
        opts.mode = mode;
        opts.fast_backend = FastBackend::kScalar;
        for (const auto& program : {kernel(kSm90, {hmma, stop}), kernel(kSm120, {qmma, stop})}) {
            const auto result = Interpreter::run_result(program, env, opts);
            CHECK(!result.fault);
            CHECK_EQ(result.approximate, mode == ExecutionMode::kFast);
            CHECK_EQ(result.fast_stats.fast_fp_ops, mode == ExecutionMode::kFast ? 128u : 0u);
            CHECK_EQ(result.fast_stats.simd_instructions, 0u);
        }
    }

    // Mixed signs and exponents exercise K reductions with cancellation.
    // The scalar and SIMD fast backends must use the same grouping.
    for (const auto op : {hmma, bf16, tf32, f16_out}) {
        Fixture scalar(kSm90, {op}, 32, ExecutionMode::kFast, 1, FastBackend::kScalar);
        Fixture vector(kSm90, {op}, 32, ExecutionMode::kFast, 1, FastBackend::kSimd);
        unsigned seed = 472;
        for (unsigned lane = 0; lane < 32; ++lane) {
            for (unsigned j = 8; j < 20; ++j) {
                seed = seed * 1664525u + 1013904223u;
                const bool single = op.hi == tf32.hi || (j >= 16 && op.hi != f16_out.hi);
                const auto value = single ? (seed & 0x83ffffffu) | 0x3c000000u :
                    op.hi == bf16.hi ? (seed & 0x83ff83ffu) | 0x3c003c00u :
                                         (seed & 0x9fff9fffu) | 0x20002000u;
                scalar.warp.threads[lane].gpr[j] = value;
                vector.warp.threads[lane].gpr[j] = value;
            }
        }
        scalar.step();
        vector.step();
        for (unsigned lane = 0; lane < 32; ++lane)
            for (unsigned j = 8; j < 12; ++j)
                CHECK_EQ(vector.warp.threads[lane].gpr[j], scalar.warp.threads[lane].gpr[j]);
    }
}

void compare_dense_hmma(ExecutionMode mode, tensor::Format format,
                        FastFpFallback policy = FastFpFallback::kExceptional) {
    const bool half = format == tensor::Format::kF16;
    const bool native = mode == ExecutionMode::kFast && policy == FastFpFallback::kNone;
    unsigned seed = 1249;
    auto next = [&] {
        seed = seed * 1664525u + 1013904223u;
        return seed;
    };
    // In precise mode the last 256 tiles visit every 16-bit source
    // pattern in A. This includes the two non-finite exponent ranges.
    const unsigned tiles = mode == ExecutionMode::kPrecise ? 256 : 0;
    for (unsigned sample = 0; sample < 36 + tiles; ++sample) {
        // Rotate D through A, B, C. One third of the cases disable C.
        const auto rd = 8 + sample % 3 * 4;
        const auto rc = sample % 9 >= 6 ? 255u : 16u;
        auto word = half ? hmma : bf16;
        word.lo = (word.lo & ~0xff0000ull) | (rd << 16);
        word.hi = (word.hi & ~255ull) | rc;
        const auto arch = architectures[sample / 3 % 3];
        Fixture scalar(arch, {word}, 32, mode, 1, FastBackend::kScalar, policy);
        Fixture vector(arch, {word}, 32, mode, 1, FastBackend::kSimd, policy);
        for (unsigned lane = 0; lane < 32; ++lane) {
            auto& r = scalar.warp.threads[lane].gpr;
            for (unsigned j = 8; j < 20; ++j) {
                // Alternate moderate normal values and a wide dynamic
                // range. No 16-bit half can contain Inf or NaN here.
                const auto finite = half ? 0xfbfffbffu : 0xff7fff7fu;
                r[j] = sample % 4 ? next() & finite : (next() & 0x83ff83ffu) | 0x3c003c00u;
            }
            if (sample >= 36) {
                for (unsigned i = 0; i < 4; ++i) {
                    const unsigned lo = (sample - 36) * 256 + lane * 8 + 2 * i;
                    r[8 + i] = lo | ((lo + 1) << 16);
                }
                std::fill_n(r.begin() + 16, 4, 0u);
            } else if (sample == 0) {
                // One unsafe A row, one unsafe B column, one isolated
                // subnormal C. Their union covers 8 + 16 - 1 + 1 outputs.
                std::fill_n(r.begin() + 8, 6, half ? 0x3c003c00u : 0x3f803f80u);
                std::fill_n(r.begin() + 16, 4, 0x3f800000u);
                if (lane == 0) r[8] = half ? 0x3c0003ffu : 0x3f801fffu;
                if (lane == 12) r[12] = half ? 0x00013c00u : 0x5e003f80u;
                if (lane == 5) r[16] = 1;
            } else if (sample <= 2) {
                // Maximum aligned numerators, same exponent for every
                // term. Adding C pushes the magnitude above INT32_MAX.
                const bool neg = sample == 2;
                const auto a = half ? 0x37ff37ffu : 0x1fff1fffu;
                std::fill_n(r.begin() + 8, 4, a | (neg ? 0x80008000u : 0u));
                std::fill_n(r.begin() + 12, 2, half ? 0x47ff47ffu : 0x5fff5fffu);
                std::fill_n(r.begin() + 16, 4, neg ? 0xbfffffffu : 0x3fffffffu);
            } else if (sample == 3) {
                // Minimum subnormal FP16 inputs or a subnormal binary32 result from BF16.
                std::fill_n(r.begin() + 8, 4, half ? 0x00010001u : 0x00800080u);
                std::fill_n(r.begin() + 12, 2, half ? 0x00010001u : 0x3c803c80u);
                std::fill_n(r.begin() + 16, 4, 0u);
            } else if (sample == 4 && lane == 0) {
                r[8] = half ? 0x7c007e00u : 0x7f807fc0u;
            } else if (sample == 5 && lane == 9) {
                r[17] = 0xff800000u;
            }
            vector.warp.threads[lane].gpr = r;
        }
        auto probe = scalar.warp;
        FastExecutionStats stats{};
        const bool specialized =
            dense_hmma(probe, 8, 12, rc, rd, format, false, vector.options, stats);
        if (!native && (sample == 4 || sample == 5)) CHECK(!specialized);
        if (native && half && (sample == 0 || sample == 3 || sample == 4)) CHECK(!specialized);
        if (specialized && mode == ExecutionMode::kFast) {
            CHECK_EQ(stats.fast_fp_ops + stats.precise_fallback_ops, 128u);
            if (native) CHECK_EQ(stats.precise_fallback_ops, 0u);
            else if (sample == 0) CHECK_EQ(stats.precise_fallback_ops, 24u);
            else if (sample <= 3) CHECK_EQ(stats.precise_fallback_ops, half && sample != 3 ? 0u : 128u);
        } else {
            CHECK_EQ(stats.fast_fp_ops + stats.precise_fallback_ops, 0u);
            CHECK_EQ(stats.simd_instructions, 0u);
            CHECK(!stats.any_fast_fp);
        }
        if (!specialized) {
            for (unsigned lane = 0; lane < 32; ++lane)
                CHECK(probe.threads[lane].gpr == scalar.warp.threads[lane].gpr);
        }
        scalar.step();
        vector.step();
        for (unsigned lane = 0; lane < 32; ++lane) {
            const auto& expected = scalar.warp.threads[lane].gpr;
            CHECK(vector.warp.threads[lane].gpr == expected);
            if (specialized) CHECK(probe.threads[lane].gpr == expected);
            if (mode != ExecutionMode::kFast && (sample == 1 || sample == 2)) {
                // 16 * (2 - 2^-fraction)^2 + (2 - 2^-23), truncated to FP32.
                const unsigned bits = half ? 0x4283e001u : 0x4283007fu;
                CHECK_EQ(expected[rd], bits | (sample == 2 ? 0x80000000u : 0u));
            }
        }
    }
}

TEST(dense_hmma_precise_and_mechanism_match_scalar) {
    for (auto format : {tensor::Format::kF16, tensor::Format::kBf16}) {
        compare_dense_hmma(ExecutionMode::kPrecise, format);
        compare_dense_hmma(ExecutionMode::kMechanism, format);
    }
}

TEST(dense_hmma_checked_per_element_fallback) {
    compare_dense_hmma(ExecutionMode::kFast, tensor::Format::kBf16);
    compare_dense_hmma(ExecutionMode::kFast, tensor::Format::kF16);
}

TEST(dense_hmma_native_half_conversion) {
    compare_dense_hmma(ExecutionMode::kFast, tensor::Format::kF16, FastFpFallback::kNone);
}

TEST(fp4_scale_alignment_and_cancellation) {
    tensor::Product p;
    p.bits = 4;
    p.a = p.b = tensor::Format::kMxfp4E2M1;
    p.block = 16;
    p.count = 64;
    p.scaling = tensor::Scaling::kUE4M3;
    tensor::Vector a{}, b{};
    a.fill(2);
    b.fill(2);
    // Four groups of 16 ones times 1, 1.25, 0.5, and 2.
    CHECK_EQ(std::bit_cast<float>(p.dot(a, b, 0, 0x40303a38, 0x38383838)), 76.f);
    CHECK_EQ(p.dot(a, b, 0, 0x7f000000, 0x38383838), 0x7fffffffu);
    // 2^20 + 2^-14 - 2^20 + 0. Rounding each group to FP32 before
    // summation would erase the contribution from the second group.
    std::fill_n(a.begin() + 32, 16, 10);
    constexpr unsigned scales = 0x00780178;
    CHECK_EQ(std::bit_cast<float>(p.dot(a, b, 0, scales, scales)), 0x1p-14f);
    p.negate_b = true;
    CHECK_EQ(std::bit_cast<float>(p.dot(a, b, 0, scales, scales)), -0x1p-14f);
}

TEST(fast_matrix_dense_wide_formats) {
    // Check dense A and B separately. Multiplying a lone nonzero by one
    // leaves every finite nonzero bit pattern unchanged. The other K terms
    // and the accumulator are positive zero. A NaN may lose its payload.
    using enum tensor::Format;
    for (const auto fmt : {kF16, kBf16, kTf32}) {
        tensor::Product p;
        p.a = p.b = fmt;
        p.bits = fmt == kTf32 ? 32 : 16;
        p.count = fmt == kTf32 ? 8 : 16;
        RunOptions opts;
        opts.mode = ExecutionMode::kFast;
        opts.fast_backend = FastBackend::kSimd;
        opts.fast_fp_fallback = FastFpFallback::kNone;
        FastExecutionStats stats;
        FastMatrix batch(p, opts, stats);
        const unsigned one = fmt == kTf32 ? 0x3f800000u : fmt == kF16 ? 0x3c00u : 0x3f80u;
        const auto raw = [&](unsigned code) {
            return fmt == kTf32 ? code << 16 | 0x5a5au : code | 0xaaaa0000u;
        };
        const auto check = [&](unsigned column, unsigned code) {
            std::uint32_t got = 0;
            CHECK(batch.result(column, 0, got));
            const auto expected = fmt == kF16 ? fp::f16_to_f32(code) :
                                  fmt == kBf16 ? code << 16 : raw(code) & 0xffffe000u;
            const auto mag = expected & 0x7fffffffu;
            if (mag > 0x7f800000u)
                CHECK((got & 0x7fffffffu) > 0x7f800000u);
            else
                CHECK_EQ(got, mag ? expected : 0u);
        };
        for (unsigned base = 0; base < 65536; base += 256) {
            batch.prepare(256, p.count, [&](unsigned col, unsigned k) {
                return k ? 0u : raw(base + col);
            });
            batch.row({one});
            for (unsigned j = 0; j < 256; ++j) check(j, base + j);
        }
        batch.prepare(8, p.count, [&](unsigned, unsigned k) { return k ? 0u : one; });
        for (unsigned code = 0; code < 65536; ++code) {
            batch.row({raw(code)});
            check(0, code);
        }
        CHECK_EQ(stats.fast_fp_ops, 131072u);
        CHECK_EQ(stats.precise_fallback_ops, 0u);
    }
}

TEST(fast_matrix_reduction_order_with_column_windows) {
    // K16 and K32 have dedicated vector loops. Mixed signs and exponents
    // expose a change of accumulation order. A shifted, noncontiguous
    // selection of B rows also checks the sparse and WS partition paths.
    for (unsigned depth : {16u, 32u}) {
        tensor::Product p;
        if (depth == 32) {
            p.count = 32;
            p.bits = 8;
            p.a = p.b = tensor::Format::kFp8E5M2;
        }
        auto encode = [depth](unsigned seed) {
            const unsigned x = seed * 2654435761u;
            return depth == 16 ? (x & 0xbbffu) | 0x0400u : (x & 0xbbu) | 0x04u;
        };
        auto b = [&](unsigned col, unsigned k) { return encode(67 * col + k + 11); };
        tensor::Vector a{};
        std::array<unsigned, 32> indices;
        for (unsigned k = 0; k < depth; ++k) {
            a[k] = encode(k + 3);
            indices[k] = (7 * k + 3) % (2 * depth);
        }
        for (unsigned width : {8u, 16u, 24u, 96u, 128u, 256u}) {
            const unsigned first = width == 256 ? 0 : 3;
            for (bool sparse : {false, true}) {
                RunOptions opts;
                opts.mode = ExecutionMode::kFast;
                opts.fast_fp_fallback = sparse ? FastFpFallback::kExceptional
                                               : FastFpFallback::kNone;
                opts.fast_backend = FastBackend::kScalar;
                FastExecutionStats baseline{}, actual{};
                FastMatrix scalar(p, opts, baseline);
                opts.fast_backend = FastBackend::kSimd;
                FastMatrix vector(p, opts, actual);
                for (auto* batch : {&scalar, &vector}) {
                    batch->prepare(first + width, sparse ? 2 * depth : depth, b);
                    batch->row(a, sparse ? indices.data() : nullptr, first, width);
                }
                for (unsigned col = first; col < first + width; ++col) {
                    std::uint32_t want = 0, got = 0;
                    CHECK(scalar.result(col, 0x3f800001u, want));
                    CHECK(vector.result(col, 0x3f800001u, got));
                    CHECK_EQ(got, want);
                }
                CHECK_EQ(actual.fast_fp_ops, width);
            }
        }
    }
}

TEST(fast_matrix_contiguous_tmem_writeback) {
    // One WS partition starts at B column 16 and writes 32 consecutive
    // TMEM words. Guard both ends and vary the accumulator and source sign.
    tensor::Vector a{};
    a.fill(0x3c00u);
    for (auto backend : {FastBackend::kScalar, FastBackend::kSimd}) {
        for (auto policy : {FastFpFallback::kNone, FastFpFallback::kExceptional}) {
            for (unsigned flags = 0; flags < 4; ++flags) {
                const bool accumulate = (flags & 1) != 0;
                tensor::Product p;
                p.negate_b = flags & 2;
                RunOptions opts;
                opts.mode = ExecutionMode::kFast;
                opts.fast_backend = backend;
                opts.fast_fp_fallback = policy;
                FastExecutionStats stats;
                FastMatrix batch(p, opts, stats);
                batch.prepare(64, 16, [](unsigned col, unsigned) {
                    return 0x3800u + 16 * col;
                });
                batch.row(a, nullptr, 16, 32);
                std::array<std::uint32_t, 34> words{};
                words.fill(accumulate ? 0x3fc00000u : 0x7fc00001u);
                auto dst = std::span(words).subspan(1, 32);
                const auto original = words;
                CHECK(!batch.store_row(dst.first(31), accumulate));
                CHECK(words == original);
                const auto stored = batch.store_row(dst, accumulate);
                CHECK_EQ(stats.fast_fp_ops, stored ? 32u : 0u);
                CHECK_EQ(stats.precise_fallback_ops, 0u);
                if (!stored) CHECK(words == original);
                for (unsigned j = 0; j < dst.size(); ++j) {
                    unsigned d = 0;
                    CHECK(batch.result(16 + j, accumulate ? original[j + 1] : 0u, d));
                    if (stored) CHECK_EQ(dst[j], d);
                }
                CHECK_EQ(stored, stats.simd_instructions != 0 &&
                                 policy == FastFpFallback::kNone);
                CHECK_EQ(words.front(), original.front());
                CHECK_EQ(words.back(), original.back());
            }
        }
    }
}

TEST(fast_matrix_register_fragment_writeback) {
    // C may overlap D, so source registers stay live until every row has
    // been computed. Use distinct values per lane and per register.
    tensor::Vector a{};
    a.fill(0x3c00u);
    for (unsigned n : {8u, 24u, 256u}) {
        for (bool accumulate : {false, true}) {
            tensor::Product p;
            RunOptions opts;
            opts.mode = ExecutionMode::kFast;
            opts.fast_backend = FastBackend::kSimd;
            opts.fast_fp_fallback = FastFpFallback::kNone;
            FastExecutionStats stats;
            FastMatrix batch(p, opts, stats);
            batch.prepare(n, 16, [](unsigned col, unsigned) { return 0x3800u + col; });
            batch.row(a);
            std::uint32_t result[32][128]{};
            unsigned reads = 0;
            const auto source = [&](unsigned lane, unsigned reg) {
                ++reads;
                return std::bit_cast<std::uint32_t>(static_cast<float>(lane * 128 + reg));
            };
            CHECK(!batch.store_fragment(16, n, accumulate, source, result));
            CHECK(!batch.store_fragment(0, n - 1, accumulate, source, result));
            bool stored = false;
            for (unsigned r = 0; r < 16; ++r)
                stored = batch.store_fragment(r, n, accumulate, source, result);
            CHECK_EQ(reads, stored && accumulate ? 16 * n : 0u);
            CHECK_EQ(stats.fast_fp_ops, stored ? 16 * n : 0u);
            CHECK_EQ(stored, stats.simd_instructions != 0);
            // Inverse mapping from the PTX 16x8 fragment layout.
            for (unsigned lane = 0; lane < 32; ++lane) {
                for (unsigned reg = 0; reg < 128; ++reg) {
                    unsigned expected = 0;
                    if (stored && reg < n / 2) {
                        const unsigned col = reg / 4 * 8 + lane % 4 * 2 + reg % 2;
                        CHECK(batch.result(col, accumulate ? source(lane, reg) : 0u, expected));
                    }
                    CHECK_EQ(result[lane][reg], expected);
                }
            }
        }
    }
}

TEST(fast_integer_matrix_pairs_vnni_and_popcount) {
    // N=8 exercises packed int16 pairs. Larger dense matrices also
    // exercise the signed/unsigned correction on AVX-VNNI processors.
    // Sparse rows must gather B from row-dependent K coordinates.
    using enum tensor::Arithmetic;
    unsigned seed = 784291;
    const auto random = [&]() { return seed = seed * 1664525u + 1013904223u; };
    for (auto backend : {FastBackend::kScalar, FastBackend::kSimd}) {
        for (auto arithmetic : {kInteger, kSignedFixed, kBinary}) {
            for (unsigned shape = 0; shape < 32; ++shape) {
                tensor::Product p;
                p.arithmetic = arithmetic;
                p.bits = arithmetic == kBinary ? 32 : 8;
                p.count = arithmetic == kBinary ? 8 : 32;
                p.signed_a = arithmetic == kSignedFixed || (shape & 1);
                p.signed_b = arithmetic == kSignedFixed || (shape & 2);
                p.saturate = arithmetic == kInteger && (shape & 4);
                if (arithmetic == kSignedFixed) p.scaling = tensor::Scaling::kE8M0;
                const bool sparse = arithmetic == kInteger && (shape & 8);
                const unsigned depth = p.count * (1 + unsigned(sparse));
                const unsigned n = shape & 16 ? 64 : 8;
                std::array<tensor::Vector, 64> b{};
                for (unsigned j = 0; j < n; ++j)
                    for (unsigned k = 0; k < depth; ++k)
                        b[j][k] = j == 0 ? 0xffffffffu : random();
                RunOptions opts;
                opts.mode = ExecutionMode::kFast;
                opts.fast_backend = backend;
                FastExecutionStats stats;
                FastMatrix batch(p, opts, stats);
                batch.prepare(n, depth, [&](unsigned col, unsigned k) { return b[col][k]; });
                for (unsigned row = 0; row < 8; ++row) {
                    tensor::Vector a{};
                    std::array<unsigned, 32> indices{};
                    for (unsigned k = 0; k < p.count; ++k) {
                        a[k] = row == 0 ? 0xffffffffu : random();
                        indices[k] = sparse ? 2 * k + (random() >> 31) : k;
                    }
                    const auto first = n > 8 && row % 2 ? 16u : 0u;
                    batch.row(a, indices.data(), first, n - first);
                    const bool accumulate = row & 2;
                    const auto c = arithmetic == kSignedFixed ? 0x3f800000u :
                        row % 2 ? 0x80000001u : 0x7fffffffu;
                    std::array<std::uint32_t, 64> dst;
                    dst.fill(c);
                    const bool stored = batch.store_row(
                        std::span(dst).subspan(first, n - first), accumulate);
                    CHECK_EQ(stored, stats.simd_instructions != 0 &&
                                     arithmetic != kSignedFixed && !(accumulate && p.saturate));
                    for (unsigned col = first; col < n; ++col) {
                        tensor::Vector selected{};
                        for (unsigned k = 0; k < p.count; ++k) selected[k] = b[col][indices[k]];
                        CHECK_EQ(dst[col], stored ? p.dot(a, selected, accumulate ? c : 0u) : c);
                        const unsigned sa = col ? 121u : 255u;
                        std::uint32_t result = 0;
                        CHECK(batch.result(col, c, result, sa, 130));
                        CHECK_EQ(result, p.dot(a, selected, c, sa, 130));
                    }
                }
                CHECK(!stats.any_fast_fp);
                CHECK_EQ(stats.fast_fp_ops, 0u);
                CHECK(stats.simd_instructions <= 1);
                if (backend == FastBackend::kScalar) CHECK_EQ(stats.simd_instructions, 0u);
            }
        }
    }
}

TEST(fast_scaled_matrix_row_writeback) {
    using enum tensor::Scaling;
    struct Shape { unsigned bits, block; tensor::Scaling scale; };
    constexpr Shape shapes[] = {
        {8, 32, kE8M0}, {4, 32, kE8M0}, {4, 16, kE8M0}, {4, 16, kUE4M3},
    };
    for (auto shape : shapes) {
        tensor::Product p;
        p.a = p.b = shape.bits == 4 ? tensor::Format::kMxfp4E2M1 : tensor::Format::kFp8E4M3;
        p.bits = shape.bits;
        p.count = 256 / p.bits;
        p.block = shape.block;
        p.scaling = shape.scale;
        p.negate_a = true;
        tensor::Vector a{};
        a.fill(p.bits == 4 ? 2 : 0x38);
        RunOptions opts;
        opts.mode = ExecutionMode::kFast;
        opts.fast_backend = FastBackend::kSimd;
        opts.fast_fp_fallback = FastFpFallback::kNone;
        FastExecutionStats stats;
        FastMatrix batch(p, opts, stats);
        batch.prepare(64, p.count, [&](unsigned j, unsigned k) {
            if (j == 16 || j == 17)
                return k == 0 ? (p.bits == 4 ? 1u : 0x30u) : 0u;
            return (p.bits == 4 ? 2 : 0x38) + ((k / p.block + j) & 3u);
        });
        batch.row(a, nullptr, 16, 32);

        std::array<std::uint32_t, 32> sb{}, dst;
        dst.fill(0x3fc00000u);
        const auto initial = dst;
        const bool e8 = p.scaling == kE8M0;
        const auto sa = e8 ? 0x7f7f7f7fu : 0x40383a30u;
        for (unsigned i = 0; i < sb.size(); ++i)
            sb[i] = (e8 ? 0x7c807980u : 0x3c803840u) + i;
        CHECK(!batch.store_row(dst, true, sa, std::span(sb).first(31)));
        if (e8) {
            // A single invalid byte in the final block of the final
            // column must leave the entire row unchanged for fallback.
            const unsigned shift = 8 * (p.count / p.block - 1);
            for (unsigned x : {0u, 254u, 255u}) {
                auto bad = sb;
                bad.back() = (bad.back() & ~(255u << shift)) | (x << shift);
                const auto left = x == 254 ? 0x80808080u : x == 255 ? 0x78787878u : sa;
                CHECK(!batch.store_row(dst, true, left, bad));
            }
            CHECK(!batch.store_row(dst, true, 255, sb));
            auto overflow = sb;
            overflow.back() = 0x7f7f7ffeu;
            CHECK(!batch.store_row(dst, true, sa, overflow));
            sb[0] = 0x7f7f7f01u;  // minimum normal scale exponent, -126
            sb[1] = 0x7f7f7ffeu;  // maximum normal scale exponent, +127
        } else {
            sb[0] = 0x0038ff38;  // NaN in a middle block
            CHECK(!batch.store_row(dst, true, sa, sb));
            sb[0] = 0x0038b838;  // zero and padding in UE4M3
            sb[1] = 0x01010101;  // smallest nonzero UE4M3
        }
        CHECK(dst == initial);
        CHECK_EQ(stats.fast_fp_ops, 0u);
        const auto stored = batch.store_row(dst, true, sa, sb);
        CHECK_EQ(stats.fast_fp_ops, stored ? dst.size() : 0u);
        for (unsigned i = 0; i < dst.size(); ++i) {
            unsigned expected = 0;
            CHECK(batch.result(16 + i, initial[i], expected, sa, sb[i]));
            CHECK_EQ(dst[i], stored ? expected : initial[i]);
        }
        CHECK_EQ(stored, stats.simd_instructions != 0);
    }
}

TEST(fast_scaled_matrix_groups_and_exceptions) {
    using enum tensor::Format;
    using enum tensor::Scaling;
    struct Case {
        unsigned bits, block;
        tensor::Scaling scale;
        unsigned sa, sb;
        bool fallback;
    };
    // A and B extremes cancel before scaling in both 1X and 2X.
    // NaNs, subnormal UE4M3 scales and unsafe combined exponents must
    // stay on the fixed-point path under the exceptional policy.
    constexpr Case cases[] = {
        {8, 32, kE8M0, 254, 0, false},
        {8, 32, kE8M0, 255, 127, true},
        {8, 32, kE8M0, 1, 3, true},
        {8, 32, kE8M0, 200, 190, true},
        {4, 32, kE8M0, 0xfe00, 0x00fe, false},
        {4, 16, kE8M0, 0x7f7e7d80u, 0x7e7f8080u, false},
        {4, 16, kE8M0, 0xff7e7d80u, 0x7e7f8080u, true},
        {4, 16, kUE4M3, 0x40303a38u, 0x38383838u, false},
        {4, 16, kUE4M3, 0x40b03a38u, 0x38003838u, false},
        {4, 16, kUE4M3, 0x40303a38u, 0x38013838u, true},
        {4, 16, kUE4M3, 0x40303a38u, 0x387f3838u, true},
    };
    for (auto backend : {FastBackend::kScalar, FastBackend::kSimd}) {
        for (const auto& c : cases) {
            tensor::Product p;
            p.a = p.b = c.bits == 4 ? kMxfp4E2M1 : kFp8E4M3;
            p.bits = c.bits;
            p.block = c.block;
            p.count = 256 / c.bits;
            p.scaling = c.scale;
            p.negate_a = true;
            tensor::Vector a{}, b{};
            a.fill(c.bits == 4 ? 2 : 0x38);
            b.fill(c.bits == 4 ? 4 : 0x40);
            RunOptions opts;
            opts.mode = ExecutionMode::kFast;
            opts.fast_backend = backend;
            FastExecutionStats stats;
            FastMatrix batch(p, opts, stats);
            batch.prepare(8, p.count, [&](unsigned, unsigned k) { return b[k]; });
            batch.row(a);
            const auto acc = std::bit_cast<unsigned>(0.75f);
            std::uint32_t got;
            const bool fast = batch.result(3, acc, got, c.sa, c.sb);
            CHECK_EQ(fast, !c.fallback);
            if (fast) CHECK_EQ(got, p.dot(a, b, acc, c.sa, c.sb));
            CHECK_EQ(stats.precise_fallback_ops, static_cast<unsigned>(c.fallback));
        }
    }
}

TEST(warp_mma_scale_byte_and_lane_selectors) {
    constexpr Word128 qmma{0x60f00e0c0808747aULL, 0x000fca0000008010ULL};
    constexpr Word128 omma{0x60f00e0c0808747fULL, 0x000fca0000080010ULL};
    // ptxas sm_120a, mma.sp.sync.aligned.m16n8k64, E4M3, block_scale
    // with {byte-id, thread-id} = {1,1} and {2,2}. Re is {R16,R17}.
    constexpr Word128 sparse{0x600010080408747aULL, 0x004fe2000001000cULL};
    for (const auto word : {qmma, sparse}) {
        Fixture f(kSm120, {word});
        f.warp.ur[6] = 0x55;
        const bool sp = word.lo == sparse.lo;
        for (unsigned t = 0; t < 32; ++t) {
            auto& r = f.warp.threads[t].gpr;
            std::fill_n(r.begin() + (sp ? 4 : 8), 4, 0x38383838u);
            std::fill_n(r.begin() + (sp ? 8 : 12), sp ? 4 : 2,
                        sp ? 0x38383838u : 0x3c3c3c3cu);
            if (sp) r[16] = 0x44444444;
            r[sp ? 17 : 14] = (t % 4 == 2 ? 128u : 127u) << 8;
            r[sp ? 0 : 15] = t % 4 == 2 ? 126u << 16 : 0;
        }
        f.step();
        for (const auto& t : f.warp.threads)
            for (unsigned j = 0; j < 4; ++j)
                CHECK_EQ(std::bit_cast<float>(t.gpr[8 + j]), j < 2 ? 32.f : 16.f);
    }
    Fixture f(kSm120, {omma, omma});
    for (auto& t : f.warp.threads) {
        std::fill_n(t.gpr.begin() + 8, 6, 0x22222222u);
        t.gpr[14] = 0x017f7f80;
        t.gpr[15] = 0x7f7f7f7f;
    }
    f.step();
    for (const auto& t : f.warp.threads)
        for (unsigned j = 0; j < 4; ++j)
            CHECK_EQ(std::bit_cast<float>(t.gpr[8 + j]), 96.f);
    f.warp.ur[6] = 1;  // An odd byte cannot start a two-byte pair.
    CHECK(f.step(false).fault->kind() == FaultKind::kIllegalState);
}

TEST(hmma_input_and_accumulator_formats) {
    for (auto arch : architectures) {
        for (const auto word : {bf16, tf32, f16_out}) {
            Fixture f(arch, {word});
            for (auto& lane : f.warp.threads) {
                const auto ones = word.hi == bf16.hi ? 0x3f803f80u :
                                  word.hi == tf32.hi ? 0x3f800000u : 0x3c003c00u;
                std::fill_n(lane.gpr.begin() + 8, 6, ones);
            }
            f.step();
            const auto expected = word.hi == tf32.hi ? 0x41000000u :
                                  word.hi == bf16.hi ? 0x41800000u : 0x4c004c00u;
            for (const auto& lane : f.warp.threads) {
                CHECK_EQ(lane.gpr[8], expected);
                CHECK_EQ(lane.gpr[9], expected);
            }
        }
    }
}

TEST(imma_signed_and_saturated) {
    for (auto arch : architectures) {
        Fixture f(arch, {imma});
        for (auto& lane : f.warp.threads) {
            std::fill_n(lane.gpr.begin() + 8, 4, 0xfefefefeu);
            std::fill_n(lane.gpr.begin() + 12, 2, 0x03030303u);
            lane.gpr[16] = 0x80000042u;
        }
        f.step();
        for (const auto& lane : f.warp.threads) {
            CHECK_EQ(lane.gpr[8], 0x80000000u);
            CHECK_EQ(lane.gpr[9], static_cast<std::uint32_t>(-192));
        }
    }
}

TEST(imma_sparse_metadata_selects_distinct_quad_lanes) {
    constexpr Word128 k32{0x0001140c08087237ULL, 0x000fca0000405d10ULL};
    constexpr Word128 k64{0x0000140c08087237ULL, 0x000fca0000605510ULL};
    for (auto arch : architectures) {
        for (auto op : {k32, k64}) {
            Fixture f(arch, {op});
            // Each B quartet has [1, 2, 4, 8]. The two metadata lane
            // pairs select (0,1)/(2,3) and (0,2)/(1,3), respectively.
            constexpr unsigned meta[] = {0x44444444, 0xeeeeeeee, 0x88888888, 0xdddddddd};
            for (unsigned t = 0; t < 32; ++t) {
                auto& r = f.warp.threads[t].gpr;
                std::fill_n(r.begin() + 8, 4, 0x01010101u);
                std::fill_n(r.begin() + 12, 4, 0x08040201u);
                r[20] = meta[t % 4];
            }
            f.step();
            for (const auto& t : f.warp.threads) {
                for (unsigned j = 0; j < 4; ++j) {
                    const unsigned first = j < 2 ? 3 : 12, second = j < 2 ? 5 : 10;
                    CHECK_EQ(t.gpr[8 + j], 8 * (second + (op.lo == k64.lo ? first : 0)));
                }
            }
        }
    }
}

TEST(dmma_and_bmma) {
    for (auto arch : architectures) {
        Fixture f(arch, {dmma});
        for (unsigned t = 0; t < 32; ++t) {
            auto& r = f.warp.threads[t].gpr;
            r[9] = 0x3ff00000u;   // +1.0
            r[13] = 0xc0000000u;  // -2.0
        }
        f.step();
        for (const auto& lane : f.warp.threads) {
            CHECK_EQ(lane.gpr[8], 0u);
            CHECK_EQ(lane.gpr[9], 0xc0200000u);  // -8.0
        }
    }
    Fixture f(kSm90, {bmma});
    for (auto& lane : f.warp.threads) {
        lane.gpr[8] = 0xaaaaaaaau;
        lane.gpr[12] = 0x66666666u;
    }
    f.step();
    for (const auto& lane : f.warp.threads) CHECK_EQ(lane.gpr[8], 32u);
}

TEST(dmma_source_modifiers_and_directed_rounding) {
    // DMMA.884.RN D, -|A|, |B|, -|C|. Only one nonzero product for
    // the directed cases, independent of the reduction order in silicon.
    constexpr Word128 abs{0x4000000c0808723fULL, 0x000fca0000000f10ULL};
    constexpr Word128 up{0x0000000c0808723fULL, 0x000fca0000008010ULL};
    constexpr Word128 down{0x0000000c0808723fULL, 0x000fca0000004010ULL};
    constexpr Word128 trunc{0x0000000c0808723fULL, 0x000fca000000c010ULL};
    for (auto arch : architectures) {
        for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast}) {
            for (auto op : {abs, up, down, trunc}) {
                Fixture f(arch, {op}, 32, mode);
                const bool modifiers = op.lo == abs.lo;
                const bool positive = op.hi == up.hi;
                for (unsigned t = 0; t < 32; ++t) {
                    auto& r = f.warp.threads[t].gpr;
                    r[9] = modifiers ? 0xbff00000 : t % 4 ? 0 :
                           positive ? 0x3c800000 : 0xbc800000; // +/- 2^-55
                    r[13] = modifiers ? 0xc0000000 : 0x3ff00000;
                    r[17] = modifiers ? 0x40080000 : 0x3ff00000;
                    r[19] = modifiers ? 0xc0080000 : 0x3ff00000;
                }
                f.step();
                const auto expected = modifiers ? std::bit_cast<std::uint64_t>(-11.0) :
                    positive ? 0x3ff0000000000001ULL : 0x3fefffffffffffffULL;
                for (auto& t : f.warp.threads)
                    for (unsigned j : {8u, 10u}) {
                        const auto bits = (std::uint64_t{t.gpr[j + 1]} << 32) | t.gpr[j];
                        CHECK_EQ(bits, expected);
                    }
            }
        }
    }
}

TEST(shared_matrix_canonical_layouts) {
    // PTX §9.7.17.5.1.2.1.3, interleaved K-major and MN-major.
    const tensor::SharedLayout plain(0x0000000800100000ULL);
    CHECK_EQ(plain.address(10, 20, false), 128u + 32 + 256 + 4);
    CHECK_EQ(plain.address(10, 20, true), 256u + 32 + 128 + 4);
    const tensor::SharedLayout sw32(0xc000001000010000ULL);
    CHECK_EQ(sw32.address(3, 2, false), 98u);
    CHECK_EQ(sw32.address(4, 2, false), 146u);
    const tensor::SharedLayout sw128(0x4000004000010040ULL);
    CHECK_EQ(sw128.address(10, 6, false), 1024u + 1024 + 256 + 32 + 6);
    CHECK_EQ(sw128.address(8, 128, true), 1024u + 1024 + 16);

    // SM100 MN-major TF32. Four 512-byte MN tiles precede the next
    // group of four K rows. Within each tile XOR the 32B atom with K.
    const tensor::SharedLayout tf32((1ull << 61) | (128ull << 32) | (32ull << 16));
    CHECK_EQ(tf32.address(3, 48, true), 3u * 128 + 2 * 32 + 16);
    CHECK_EQ(tf32.address(4, 0, true), 2048u);
    CHECK_EQ(tf32.address(5, 128, true), 2048u + 128 + 512 + 32);
}

void init_descriptors(Fixture& f) {
    // A, B interleaved 8x16B tiles. Only warp zero supplies descriptors.
    f.warp.ur[4] = 0x00400000;
    f.warp.ur[5] = 8;
    f.warp.ur[6] = 0x00080100;
    f.warp.ur[7] = 8;
    for (unsigned i = 1; i < 4; ++i)
        std::fill_n(f.cta.warps[i].ur.begin() + 4, 4, 0xffffffffu);
}

TEST(warpgroup_rendezvous_and_fragments) {
    for (const auto word : {hgmma_ss, hgmma_rs, hgmma_sr}) {
        Fixture f(kSm90, {arrive, word, wait0}, 128);
        init_descriptors(f);
        // A and B in shared are ones. Each warp contributes a different
        // register input in the RS and SR forms. RS ignores C via !UPT.
        for (unsigned i = 0; i < 8192; ++i) f.cta.shared[i] = i % 2 ? 0x3c : 0;
        for (unsigned w = 0; w < 4; ++w) {
            const auto scale = fp::f32_to_f16(std::bit_cast<unsigned>(float(w + 1)),
                                               fp::Rnd::kRn, false);
            for (auto& t : f.cta.warps[w].threads) {
                std::fill_n(t.gpr.begin() + 8, 4, 0x3f800000u);
                std::fill_n(t.gpr.begin() + 12, 4, scale * 0x10001u);
            }
        }
        for (unsigned step = 0; step < 7; ++step) f.step();
        for (const auto& w : f.cta.warps) CHECK_EQ(w.threads[0].gpr[8], 0x3f800000u);
        for (unsigned step = 7; step < 12; ++step) f.step();
        for (unsigned w = 0; w < 4; ++w) {
            const auto want = 16 * (word.lo == hgmma_ss.lo ? 1u : w + 1)
                                + (word.lo == hgmma_rs.lo ? 0 : 1);
            for (const auto& t : f.cta.warps[w].threads) {
                CHECK(t.active);
                CHECK_EQ(t.pc, 48u);
                for (unsigned i = 8; i < 12; ++i)
                    CHECK_EQ(std::bit_cast<float>(t.gpr[i]), float(want));
            }
        }
    }
    Fixture incomplete(kSm90, {arrive}, 96);
    auto error = incomplete.step(false).fault;
    CHECK(error && error->kind() == FaultKind::kIllegalState);
}

TEST(warpgroup_sparse_regoffset) {
    // H100 HGMMA.SP.REGOFFSET.64x8x32.F32, metadata in R28.
    constexpr Word128 word{0x08001c00041879f0ull, 0x000fe6000c000effull};
    const auto fill = [](Fixture& f, unsigned start, unsigned bytes, auto halves) {
        for (unsigned i = 0; i < bytes / 2; ++i) {
            const auto h = halves[i % halves.size()];
            f.cta.shared[start + i * 2] = h & 0xff;
            f.cta.shared[start + i * 2 + 1] = h >> 8;
        }
    };
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast}) {
        Fixture f(kSm90, {word}, 128, mode);
        init_descriptors(f);
        // For each pair a=(1,2), b=(1,4,16,64), metadata 0xe selects
        // columns 2 and 3 and contributes 144. Change four fields in
        // lane 0 to select 0x4,0x8,0xc,0x9 giving 9,33,129,36.
        fill(f, 0, 2048, std::array{0x3c00u, 0x4000u});
        fill(f, 4096, 512, std::array{0x3c00u, 0x4400u, 0x4c00u, 0x5400u});
        for (auto& w : f.cta.warps) {
            for (auto& t : w.threads) t.gpr[28] = 0xeeeeeeee;
            w.threads[0].gpr[28] = 0xeeee9c84;
        }
        for (unsigned step = 0; step < 4; ++step) f.step();
        for (const auto& w : f.cta.warps)
            for (unsigned lane = 0; lane < 32; ++lane)
                for (unsigned j = 0; j < 4; ++j) {
                    const float expected = lane >= 4 ? 1152.f : j < 2 ? 1002.f : 933.f;
                    CHECK_EQ(std::bit_cast<float>(w.threads[lane].gpr[24 + j]), expected);
                }
    }

    // The probe only establishes selector 0 for this encoding.
    Fixture bad(kSm90, {{word.lo | (1ull << 48), word.hi}}, 128);
    for (unsigned step = 0; step < 3; ++step) bad.step();
    const auto fault = bad.step(false).fault;
    CHECK(fault && fault->kind() == FaultKind::kUnsupportedInstruction);
}

TEST(warpgroup_integer_fp8_and_binary) {
    for (const auto word : {igmma, qgmma, bgmma}) {
        Fixture f(kSm90, {word}, 128);
        init_descriptors(f);
        const bool integer = word.lo == igmma.lo, fp8 = word.lo == qgmma.lo;
        std::fill_n(f.cta.shared.begin(), 2048, integer ? 0xfe : fp8 ? 0x38 : 0x55);
        std::fill_n(f.cta.shared.begin() + 4096, 256, integer ? 3 : fp8 ? 0x40 : 0x33);
        for (unsigned step = 0; step < 4; ++step) f.step();
        const auto want = integer ? static_cast<unsigned>(-192) : fp8 ? 0x42800000u : 64u;
        for (const auto& w : f.cta.warps)
            for (const auto& t : w.threads)
                for (unsigned i = 8; i < 12; ++i) CHECK_EQ(t.gpr[i], want);
    }
}

constexpr Word128 sttm2{0x00000008000079edULL, 0x000fca00080c0004ULL};
constexpr Word128 ldtm2{0x00000004000879eeULL, 0x000fca00080c0000ULL};
constexpr Word128 ldtm8{0x00000004000879eeULL, 0x000fca00081c0000ULL};
constexpr Word128 sttm64{0x00000008000079edULL, 0x000fca00080e0004ULL};
constexpr Word128 sttm128{0x00000008000079edULL, 0x000fca0008000004ULL};
constexpr Word128 sttm256{0x00000008000079edULL, 0x000fca0008020004ULL};
constexpr Word128 sttm_lo{0x00000008000079edULL, 0x000fca0008880004ULL};
constexpr Word128 ldtm_hi{0x00000004000879eeULL, 0x000fca00088a0000ULL};
constexpr Word128 sttm_unpack{0x00000008000079edULL, 0x000fca00080d0004ULL};
constexpr Word128 ldtm_pack{0x00000004000879eeULL, 0x000fca00080d0000ULL};
constexpr Word128 allocate{0x00000006000675e3ULL, 0x000fca0008000800ULL};
constexpr Word128 release{0x00000006000879e3ULL, 0x000fca0008000000ULL};
constexpr Word128 cas{0x00000006000873e3ULL, 0x000fca0008000007ULL};
constexpr Word128 utcbar{0x000000ff040073e9ULL, 0x000fca00080000ffULL};
constexpr Word128 utccp{0x00000006040079e7ULL, 0x000fca0008000000ULL};
constexpr Word128 shift{0x00000000040079e6ULL, 0x000fca0008010000ULL};
constexpr Word128 utchmma{0x00ff0a06040075eaULL, 0x000fca000b800008ULL};
constexpr Word128 utchmma_masked{0x000c0a06040075eaULL, 0x000fca000b800008ULL};
constexpr Word128 utchmma_tmem{0x00ff0a06040079eaULL, 0x000fca000b800008ULL};
constexpr Word128 utchmma_ws{0x00ff0a06040075eaULL, 0x000fca000b880008ULL};
constexpr Word128 utcimma{0x00ff0a06040075eaULL, 0x000fca000f800108ULL};
constexpr Word128 utcqmma{0x00ff0a06040075eaULL, 0x000fca000b800308ULL};

TEST(tmem_transfer_permutations) {
    for (const auto word : {sttm2, sttm64, sttm128, sttm256}) {
        Fixture f(kSm100, {word, ldtm8});
        // Warp-private row field bits 6:5 alias, bit 4 selects a half.
        const unsigned row_base = word.hi == sttm2.hi ? 0 : 16;
        f.warp.ur[4] = ((64 + row_base) << 16) + 20;
        for (unsigned t = 0; t < 32; ++t)
            for (unsigned j = 0; j < 4; ++j)
                f.warp.threads[t].gpr[8 + j] = t * 10 + j + 1;
        f.step();
        f.warp.ur[4] = 20;
        f.step();
        for (unsigned t = 0; t < 32; ++t) {
            const auto& r = f.warp.threads[t].gpr;
            const unsigned q = t % 8, h = t % 16 / 8;
            for (unsigned col = 0; col < 8; ++col) {
                unsigned expected = 0;
                if (word.hi == sttm2.hi) {
                    if (col < 2) expected = t * 10 + col + 1;
                } else if (t >= 16) {
                    if (word.hi == sttm64.hi && col < 4)
                        expected = (4 * q + h + 2 * (col % 2)) * 10 + col / 2 + 1;
                    if (word.hi == sttm128.hi && col < 4)
                        expected = (4 * q + col) * 10 + h + 1;
                    if (word.hi == sttm256.hi)
                        expected = (4 * q + col / 2) * 10 + 2 * h + col % 2 + 1;
                }
                CHECK_EQ(r[8 + col], expected);
            }
        }
    }
}

TEST(tmem_half_and_packed_transfers) {
    Fixture f(kSm100, {sttm_lo, ldtm_hi, sttm_unpack, ldtm8, ldtm_pack});
    for (unsigned t = 0; t < 32; ++t) {
        f.warp.threads[t].gpr[8] = 0xabc00000u | t;
        f.warp.threads[t].gpr[9] = 0xdef00000u | (t + 100);
    }
    f.step();
    f.step();
    f.step();
    f.step();
    for (unsigned t = 0; t < 32; ++t) {
        auto& r = f.warp.threads[t].gpr;
        CHECK_EQ(r[8], t % 16);
        CHECK_EQ(r[9], 0xabc0u);
        CHECK_EQ(r[10], t % 16 + 100);
        CHECK_EQ(r[11], 0xdef0u);
    }
    f.step();
    for (unsigned t = 0; t < 32; ++t)
        CHECK_EQ(f.warp.threads[t].gpr[8], 0xabc00000u | (t % 16));
    Fixture bad(kSm100, {ldtm2});
    bad.warp.ur[4] = 16u << 16;
    CHECK(bad.step(false).fault->kind() == FaultKind::kAlignmentFault);
    Fixture over(kSm100, {sttm2});
    over.warp.ur[4] = 511;
    CHECK(over.step(false).fault->kind() == FaultKind::kIllegalMemoryAccess);
}

TEST(tmem_exclusive_request_and_retry) {
    // CUDA 13.4 tcgen05.alloc.exclusive issues FIND_AND_SET without
    // ALIGN. The register contains units of 32 columns, not a bitmask.
    constexpr Word128 request{0x00000004000475e3ULL, 0x000e640008000000ULL};
    Fixture f(kSm100, {request, request, request, request, release});
    auto& u = f.warp.ur;
    unsigned base = 0;
    for (unsigned units : {3u, 3u, 1u, 3u}) {
        u[4] = units;
        f.step();
        CHECK(f.warp.upred[0]);
        CHECK_EQ(u[4], base);
        base += units;  // final run starts on unit 7
    }
    u[6] = 0;
    f.step();
    CHECK_EQ(u[8], 0x3ffu);

    // The observed 13.4 lowering of nCols=96 actually issues a 16-unit
    // request. A second allocation fails and the SASS retry loop spins.
    Fixture full(kSm100, {request, request});
    full.warp.ur[4] = 16;
    full.step();
    CHECK(full.warp.upred[0] && full.warp.ur[4] == 0);
    full.warp.ur[4] = 16;
    full.step();
    CHECK(!full.warp.upred[0]);

    constexpr Word128 pair{0x00000005000575e3ULL, 0x000e240008200000ULL};
    Fixture g(kSm100, {pair}, 32, ExecutionMode::kPrecise, 2);
    for (auto& cta : g.interpreter.ctas()) cta.warps[0].ur[5] = 3;
    // Both ranks issue a reservation. Avoid assuming which rank ran first.
    g.step();
    g.step();
    const auto& a = g.interpreter.ctas()[0].warps[0];
    const auto& b = g.interpreter.ctas()[1].warps[0];
    CHECK(a.upred[0] && b.upred[0]);
    CHECK_EQ(std::min(a.ur[5], b.ur[5]), 0u);
    CHECK_EQ(std::max(a.ur[5], b.ur[5]), 3u);
}

TEST(tmem_without_allocation_checks_physical_columns) {
    constexpr Word128 store511{0x0001ff00000079edULL, 0x0001e200080400ffULL};
    constexpr Word128 load{0x00000004000879eeULL, 0x000fca0008040000ULL};
    Fixture f(kSm100, {load, store511, load});
    f.warp.ur[4] = 511;
    for (unsigned i = 0; i < 32; ++i) f.warp.threads[i].gpr[0] = i + 1;
    f.step();
    for (const auto& thread : f.warp.threads) CHECK_EQ(thread.gpr[8], 0u);
    f.step();
    f.step();
    for (unsigned i = 0; i < 32; ++i) CHECK_EQ(f.warp.threads[i].gpr[8], i + 1);
    for (unsigned col : {512u, 0xffffu}) {
        Fixture bad(kSm100, {load});
        bad.warp.ur[4] = col;
        CHECK(bad.step(false).fault->kind() == FaultKind::kIllegalMemoryAccess);
    }
}

TEST(tmem_allocator_retry_and_release) {
    Fixture f(kSm100, {allocate, allocate, allocate, release, allocate, cas, allocate});
    auto& u = f.warp.ur;
    auto& p = f.warp.upred[0];
    u[6] = 8;
    f.step();
    CHECK(p && u[6] == 0);
    u[6] = 8;
    f.step();
    CHECK(p && u[6] == 8);
    u[6] = 1;
    f.step();
    CHECK(!p);
    u[6] = ~0x0f00u;
    f.step();
    CHECK_EQ(u[8], 0xffffu);
    u[6] = 4;
    f.step();
    CHECK(p && u[6] == 8);
    u[6] = 0xffff;
    u[7] = 0;
    f.step();
    CHECK(p && u[8] == 0xffff);
    u[6] = 16;
    f.step();
    CHECK(p && u[6] == 0);
}

TEST(tmem_allocator_two_cta_atomic_reservation) {
    // Issue the 2CTA request only from rank zero, as in ptxas's
    // tcgen05.alloc.cta_group::2 sequence. Both following single-CTA
    // reservations must see columns 0..127 as occupied.
    constexpr Word128 paired{0x00000004000805e3ULL, 0x000fca0008220800ULL};
    constexpr Word128 local{0x00000006000a75e3ULL, 0x000fca0008020800ULL};
    Fixture f(kSm100, {paired, local}, 32, ExecutionMode::kPrecise, 2);
    f.warp.upred[0] = true;
    f.warp.ur[4] = 4;
    for (auto& cta : f.interpreter.ctas()) cta.warps[0].ur[6] = 2;
    for (unsigned i = 0; i < 4; ++i) f.step();
    CHECK_EQ(f.warp.ur[8], 0u);
    for (const auto& cta : f.interpreter.ctas()) {
        const auto& w = cta.warps[0];
        CHECK(w.upred[1]);
        CHECK_EQ(w.ur[10], 4u);
    }

    // Differing peer bitmaps require searching for a shared gap.
    constexpr Word128 set{0x00000004000879e3ULL, 0x000fca0008a00000ULL};
    constexpr Word128 reserve{0x00000004000875e3ULL, 0x000fca0008220800ULL};
    Fixture g(kSm100, {set, reserve}, 32, ExecutionMode::kPrecise, 2);
    for (auto& cta : g.interpreter.ctas()) {
        auto& u = cta.warps[0].ur;
        u[4] = 1;
        u[5] = 2;
        u[9] = 0xffffffff;
    }
    for (unsigned i = 0; i < 4; ++i) g.step();
    const auto& a = g.interpreter.ctas()[0].warps[0].ur;
    const auto& b = g.interpreter.ctas()[1].warps[0].ur;
    CHECK_EQ(std::min(a[8], b[8]), 2u);
    CHECK_EQ(std::max(a[8], b[8]), 3u);
    CHECK_EQ(std::min(a[9], b[9]), 0u);
    CHECK_EQ(std::max(a[9], b[9]), 2u);
}

TEST(tmem_copy_shift_and_mbarrier) {
    // B200 runtime probe tcgen05_cp_shift_runtime.cu, LBO=16 and SBO=128.
    Fixture f(kSm100, {utccp, shift, utcbar, ldtm8});
    f.warp.ur[6] = 1u << 16;
    f.warp.ur[7] = 0x4008;
    for (unsigned i = 0; i < 520; ++i) {
        f.cta.shared[i * 4] = i & 255;
        f.cta.shared[i * 4 + 1] = i >> 8;
        f.cta.shared[i * 4 + 3] = 0xc0;
    }
    f.step();
    f.step();
    f.warp.ur[4] = 4096;
    f.cta.mbarriers[4096] = MbarrierState::from_init_word(0x1ffffe);
    f.step();
    CHECK_EQ(f.cta.mbarriers[4096].phase, 1u);
    f.warp.ur[4] = 0;
    f.step();
    for (unsigned t = 0; t < 32; ++t)
        for (unsigned j = 0; j < 8; ++j)
            CHECK_EQ(f.warp.threads[t].gpr[8 + j],
                     0xc0000000u | (4 * std::min(31u, t + 1) + j));
    Fixture beyond(kSm100, {utcbar});
    beyond.warp.ur[4] = 32768;
    CHECK(beyond.step(false).fault->kind() == FaultKind::kIllegalMemoryAccess);
}

TEST(tmem_copy_refreshes_one_lane_per_partition) {
    // UTCCP.T.S.4dp256bit tmem[UR4+0x1f0000], gdesc[{UR6,UR7}]
    constexpr Word128 copy{0x1f000006040079e7ULL, 0x000fca0008100000ULL};
    Fixture f(kSm100, {copy, ldtm8}, 128);
    for (auto& w : f.cta.warps) {
        w.ur[6] = 128u << 16;
        w.ur[7] = 0x4008;
    }
    for (unsigned i = 0; i < 1024; ++i) {
        f.cta.shared[4 * i] = i & 255;
        f.cta.shared[4 * i + 1] = i >> 8;
        f.cta.shared[4 * i + 3] = 0x50;
    }
    for (unsigned i = 0; i < 8; ++i) f.step();
    for (const auto& w : f.cta.warps) {
        for (unsigned t = 0; t < 32; ++t)
            for (unsigned j = 0; j < 8; ++j) {
                const auto index = 512 * (j / 4) + 4 * w.warp_id + j % 4;
                CHECK_EQ(w.threads[t].gpr[8 + j], t == 31 ? 0x50000000u | index : 0);
            }
    }
    Fixture beyond(kSm100, {copy});
    beyond.warp.ur[4] = 1u << 16;
    CHECK(beyond.step(false).fault->kind() == FaultKind::kIllegalMemoryAccess);
    CHECK(!beyond.cta.matrix);
}

TEST(tmem_shared_limits_and_atomic_two_cta_copy) {
    constexpr Word128 copy{0x00000006040079e7ULL, 0x000fca0008200000ULL};
    Fixture lone(kSm100, {copy});
    CHECK(lone.step(false).fault->kind() == FaultKind::kIllegalState);
    for (auto op : {ldsm, stsm, utcbar}) {
        Fixture f(kSm100, {op});
        f.warp.shared_top = 4;
        CHECK(f.step(false).fault->kind() == FaultKind::kIllegalMemoryAccess);
    }
    for (bool valid : {true, false}) {
        Fixture f(kSm100, {copy, ldtm8}, 32, ExecutionMode::kPrecise, 2);
        auto& group = f.interpreter.ctas();
        CHECK_EQ(group.size(), 2u);
        for (auto& cta : group) {
            auto& w = cta.warps[0];
            w.ur[6] = 128u << 16;
            w.ur[7] = 0x4008;
            std::fill_n(cta.shared.begin(), 4096, 1 + cta.cta_id);
        }
        if (!valid) {
            group[1].warps[0].shared_top = 4095;
            CHECK(f.step(false).fault->kind() == FaultKind::kIllegalMemoryAccess);
            CHECK(!group[0].matrix && !group[1].matrix);
            continue;
        }
        for (unsigned i = 0; i < 4; ++i) f.step();
        for (const auto& cta : group)
            for (const auto& t : cta.warps[0].threads)
                for (unsigned j = 8; j < 16; ++j)
                    CHECK_EQ(t.gpr[j], 0x01010101u * (1 + cta.cta_id));
    }
}

TEST(umma_two_cta_row_and_column_partitions) {
    // UTCHMMA.2CTA, !UPT clears C. Each CTA contributes 128 rows
    // of A and eight columns of B to the 256x16 output matrix.
    constexpr Word128 op{0x00ff0a06040075eaULL, 0x000fca000fa00008ULL};
    constexpr Word128 ld16{0x00000008000879eeULL, 0x000fca0008240000ULL};
    Fixture f(kSm100, {op, ld16}, 32, ExecutionMode::kPrecise, 2);
    auto& group = f.interpreter.ctas();
    for (auto& cta : group) {
        auto& u = cta.warps[0].ur;
        u[4] = 0x00800000;
        u[5] = 0x4008;
        u[6] = 0x00080100;
        u[7] = 0x4008;
        u[8] = 16;
        u[11] = 0x10040010;
        for (unsigned i = 1; i < 4352; i += 2)
            cta.shared[i] = i < 4096 ? (cta.cta_id ? 0x40 : 0x3c)   // 2 or 1
                                     : (cta.cta_id ? 0x44 : 0x42);  // 4 or 3
    }
    for (unsigned i = 0; i < 4; ++i) f.step();
    for (const auto& cta : group)
        for (const auto& t : cta.warps[0].threads)
            for (unsigned j = 0; j < 16; ++j) {
                const auto want = 16.f * (1 + cta.cta_id) * (j < 8 ? 3 : 4);
                CHECK_EQ(std::bit_cast<float>(t.gpr[8 + j]), want);
            }
}

TEST(umma_descriptors_mask_and_arithmetic) {
    for (const auto op : {utchmma, utchmma_masked, utchmma_ws, utcimma, utcqmma}) {
        const bool integer = op.hi == utcimma.hi, fp8 = op.hi == utcqmma.hi;
        const bool ws = op.hi == utchmma_ws.hi, masked = op.lo == utchmma_masked.lo;
        Fixture f(kSm100, {op, op, ldtm8});
        auto& u = f.warp.ur;
        u[4] = 0x00800000;
        u[5] = 0x4008;
        u[6] = 0x00800100;
        u[7] = 0x4008;
        u[8] = 16;
        u[11] = (ws ? 0x02100000u : 0x08020000u) | (integer ? 0x4a0u : 0x10u);
        u[12] = 0xffff0000u;
        for (unsigned i = 0; i < 8192; ++i)
            f.cta.shared[i] = integer ? (i < 4096 ? 0xfe : 3)
                             : fp8 ? (i < 4096 ? 0x38 : 0x40) : i % 2 ? 0x3c : 0;
        f.step();
        f.step();
        u[4] = 16;
        f.step();
        // Integer has !UPT, the two other forms accumulate both issues.
        for (unsigned t = 0; t < 32; ++t) {
            const auto want = masked && t >= 16 ? 0u : integer ? static_cast<unsigned>(-192)
                             : fp8 ? 0x43000000u : 0x42000000u;
            for (unsigned j = 0; j < 8; ++j) CHECK_EQ(f.warp.threads[t].gpr[8 + j], want);
        }
    }
}

TEST(umma_sparse_f16_interleaved_metadata) {
    // STTM stores two metadata columns. Select column one and vary the
    // low and high K halves independently in each 16-row chunk.
    Fixture f(kSm100, {sttm2, utchmma, ldtm8});
    auto& u = f.warp.ur;
    u[4] = 40;
    constexpr std::uint32_t meta[] = {0xeeee4444, 0x44444444, 0x4444eeee, 0xeeeeeeee};
    for (unsigned t = 0; t < 32; ++t) {
        f.warp.threads[t].gpr[8] = 0x44444444;
        f.warp.threads[t].gpr[9] = meta[t / 8];
    }
    f.step();
    u[4] = 0x00800000;
    u[5] = 0x4008;
    u[6] = 0x00800100;
    u[7] = 0x4008;
    u[8] = 16;
    u[10] = 40;
    u[11] = 0x08020015;  // M128 N8 FP16 -> FP32, sparse, selector 1
    for (unsigned i = 1; i < 12288; i += 2)
        f.cta.shared[i] = i < 4096 || i % 8 < 4 ? 0x3c : 0x40;
    f.step();
    u[4] = 16;
    f.step();
    constexpr float expected[] = {16.f, 24.f, 32.f, 24.f};
    for (unsigned t = 0; t < 32; ++t)
        for (unsigned j = 8; j < 16; ++j)
            CHECK_EQ(std::bit_cast<float>(f.warp.threads[t].gpr[j]), expected[t / 8]);

    Fixture invalid(kSm100, {utchmma});
    invalid.warp.ur[8] = 16u << 16;
    invalid.warp.ur[11] = 0x04040014;
    CHECK(invalid.step(false).fault->kind() == FaultKind::kAlignmentFault);
}

TEST(umma_ws_zero_columns_shift_and_phase) {
    // Real sm_100a ptxas output with WS, B_KEEP, BUFFER3, and a
    // zero-column-mask descriptor in UR14:UR15. PTX example 4 uses
    // four distinct initial phases and starts reading B at column 2.
    constexpr Word128 ws_mask{0x000e040c0a0075eaULL, 0x01d1d800080b8008ULL};
    Fixture f(kSm100, {ws_mask, ldtm8}, 128);
    for (auto& w : f.cta.warps) {
        auto& u = w.ur;
        u[5] = 0x02100010;   // M32 N64
        u[8] = 16;
        u[10] = 0x00800000;
        u[11] = 0x4008;
        u[12] = 0x00800100;
        u[13] = 0x4008;
        u[14] = 0x01020100;
        u[15] = 0x02030283;
        w.upred[0] = false;
    }
    for (unsigned i = 1; i < 4096; i += 2) f.cta.shared[i] = 0x3c;
    for (unsigned col = 0; col < 66; ++col) {
        const auto value = fp::f32_to_f16(std::bit_cast<unsigned>(float(col + 1)),
                                           fp::Rnd::kRn, false);
        for (unsigned k = 0; k < 16; ++k) {
            const auto off = 4096 + col * 16 + k / 8 * 2048 + k % 8 * 2;
            f.cta.shared[off] = static_cast<std::uint8_t>(value);
            f.cta.shared[off + 1] = static_cast<std::uint8_t>(value >> 8);
        }
    }
    for (unsigned w = 0; w < 4; ++w) f.step();
    for (auto& w : f.cta.warps) w.ur[4] = 16;
    for (unsigned w = 0; w < 4; ++w) f.step();
    constexpr unsigned zero[] = {0x87, 0xc3, 0x1c, 0x38};
    for (unsigned w = 0; w < 4; ++w) {
        for (const auto& t : f.cta.warps[w].threads) {
            for (unsigned j = 0; j < 8; ++j) {
                const bool skip = zero[w] & (1u << j);
                const float expected = skip ? 0 : 16 * (w * 16 + j + 3);
                CHECK_EQ(std::bit_cast<float>(t.gpr[8 + j]), expected);
            }
        }
    }
}

TEST(umma_collector_erasure_and_cross_mode) {
    constexpr Word128 ws_fill{0x00ff0a06040075eaULL, 0x000fca000f8b8008ULL};
    constexpr Word128 ws_last{0x00ff0a06040075eaULL, 0x000fca000f8d8008ULL};
    constexpr Word128 as_fill{0x00ff0a06040075eaULL, 0x000fca000f900008ULL};
    constexpr Word128 as_last{0x00ff0a06040075eaULL, 0x000fca000fc00008ULL};
    constexpr Word128 fence{0x00000000000073c6ULL, 0x000fca0000000000ULL};
    for (unsigned mode = 0; mode < 3; ++mode) {
        // A WS discard on B0 preserves B3, an AS MMA evicts it. The
        // opposite test confirms the async-view fence drops old A.
        const bool ws = mode != 2;
        Fixture f(kSm100, {ws ? ws_fill : as_fill,
                           ws ? (mode == 0 ? utchmma_ws : utchmma) : fence,
                           fence, ws ? ws_last : as_last, ldtm8});
        auto& u = f.warp.ur;
        u[4] = 0x00800000;
        u[5] = 0x4008;
        u[6] = 0x00800100;
        u[7] = 0x4008;
        u[8] = 16;
        u[11] = 0x08100010;
        for (unsigned i = 1; i < 8192; i += 2) f.cta.shared[i] = 0x3c;
        f.step();
        f.step();
        std::fill_n(f.cta.shared.begin() + (ws ? 4096 : 0), 4096, 0);
        f.step();
        f.step();
        u[4] = 16;
        f.step();
        for (const auto& t : f.warp.threads)
            for (unsigned j = 8; j < 16; ++j)
                CHECK_EQ(std::bit_cast<float>(t.gpr[j]), mode == 0 ? 16.f : 0.f);
    }
}

TEST(umma_tensor_a_and_partial_datapaths) {
    Fixture f(kSm100, {utccp, utchmma_tmem, ldtm8});
    auto& u = f.warp.ur;
    u[6] = 0x00800000;
    u[7] = 0x4008;
    for (unsigned i = 1; i < 8192; i += 2) f.cta.shared[i] = 0x3c;
    f.step();
    u[6] = 0x00800100;
    u[8] = 16;
    u[11] = 0x04040010;  // M64N16, lower half of every partition
    f.step();
    u[4] = 16;
    f.step();
    for (unsigned t = 0; t < 32; ++t)
        for (unsigned j = 0; j < 8; ++j)
            CHECK_EQ(f.warp.threads[t].gpr[8 + j], t < 16 ? 0x41800000u : 0u);
}

}  // namespace

int main() {
    return semu_test::run_all("matrix");
}
