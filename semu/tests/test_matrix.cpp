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
#include <stdexcept>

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
            unsigned lanes = 32, ExecutionMode mode = ExecutionMode::kPrecise)
        : program(kernel(arch, words)),
          env{{1, 1, 1}, {lanes, 1, 1}}, options{},
          interpreter(program, env, 1024, [&] {
              options.mode = mode;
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

TEST(shared_fault_is_atomic) {
    Fixture f(kSm90, {stsm});
    f.warp.threads[0].gpr[8] = 0x12345678;
    f.warp.threads[31].gpr[2] = 1;
    const auto frame = f.step(false);
    CHECK(frame.fault && frame.fault->kind() == FaultKind::kAlignmentFault);
    CHECK(frame.accesses.empty());
    CHECK_EQ(f.cta.shared[0], 0u);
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

}  // namespace

int main() {
    return semu_test::run_all("matrix");
}
