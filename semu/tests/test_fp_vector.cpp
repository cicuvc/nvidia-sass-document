#include <array>
#include <bit>
#include <cfenv>
#include <cmath>
#include <limits>
#include <random>
#include <stdexcept>

#include "../src/interpreter/common/fp_vector.hpp"
#include "test_framework.hpp"

namespace {
using namespace semu;
using fp::IntFormat;
using fp::Rnd;
using U32 = std::uint32_t;
using U64 = std::uint64_t;
constexpr auto sm90 = Architecture::kSm90;
constexpr auto sm100 = Architecture::kSm100;
constexpr auto sm120 = Architecture::kSm120;
constexpr U32 one = 0x3f800000, two = 0x40000000, minus_two = 0xc0000000;
constexpr U32 nan32 = 0xffc12345;

struct Probe {
    WarpState w;
    MemoryService memory{std::vector<std::uint8_t>{}};
    RunOptions options{};
    FastExecutionStats stats{};

    // Words from assemble_flat(...;[7:7:{}:5:1]) unless otherwise stated.
    // Execute in a sparse warp, including lane 31 and excluding lane 0.
    void run(Word128 word, Architecture arch = sm120, U32 mask = 0x80000002u) {
        auto result = Decoder::instance(arch).decode(word);
        if (!result.is_unique()) throw std::runtime_error("ambiguous scalar FP fixture");
        const auto& inst = result.instruction();
        CHECK(interpreter_handles(inst));
        std::optional<Fault> fault;
        const auto status = execute_fp_vector(w, mask, inst, memory, options, stats, &fault);
        CHECK(status.ok());
        CHECK(!fault);
    }
};

TEST(sm120_scalar_readbacks) {
    // One column per input pair from probe_fp_vector.py --measure.
    constexpr U32 samples[][2]{
        {0x7f800001, 0xbf800000},
        {0xffffffff, 0x7fc00000},
        {0xc0200000, 0xc0200000},
        {0x80000000, 0x00000000},
        {0x00000000, 0x80000000},
        {0x7f800000, 0x7f800000},
        {0xff800000, 0x7fc00000},
    };
    auto check = [&](Word128 word, const std::array<U32, 7>& results, int p0 = -1) {
        Probe p;
        auto& lane = p.w.threads[1];
        for (unsigned i = 0; i < std::size(samples); ++i) {
            lane.gpr[8] = samples[i][0];
            lane.gpr[9] = samples[i][1];
            p.run(word);
            CHECK_EQ(lane.gpr[11], results[i]);
            if (p0 >= 0) CHECK_EQ(lane.pred[0], bool((p0 >> i) & 1));
        }
    };
    // F2I.S8.F32.TRUNC R11, R8
    check({0x00000008000b7305, 0x000fca000020c100},
          {0x00000080, 0x00000080, 0xfffffffe, 0x00000000,
           0x00000000, 0x0000007f, 0xffffff80});
    // F2I.U8.F32.TRUNC R11, R8
    check({0x00000008000b7305, 0x000fca000020c000},
          {0x00000080, 0x00000080, 0x00000000, 0x00000000,
           0x00000000, 0x000000ff, 0x00000000});
    // F2I.S16.F32.TRUNC R11, R8
    check({0x00000008000b7305, 0x000fca000020c900},
          {0x00008000, 0x00008000, 0xfffffffe, 0x00000000,
           0x00000000, 0x00007fff, 0xffff8000});
    // F2I.U16.F32.TRUNC R11, R8
    check({0x00000008000b7305, 0x000fca000020c800},
          {0x00008000, 0x00008000, 0x00000000, 0x00000000,
           0x00000000, 0x0000ffff, 0x00000000});
    // F2I.S32.F32.TRUNC R11, R8
    check({0x00000008000b7305, 0x000fca000020d100},
          {0x80000000, 0x80000000, 0xfffffffe, 0x00000000,
           0x00000000, 0x7fffffff, 0x80000000});
    // F2I.U32.F32.TRUNC R11, R8
    check({0x00000008000b7305, 0x000fca000020d000},
          {0x80000000, 0x80000000, 0x00000000, 0x00000000,
           0x00000000, 0xffffffff, 0x00000000});
    // F2F.F16.F32 R11, R8
    check({0x00000008000b7304, 0x000fca0000200800},
          {0x00007fff, 0x00007fff, 0x0000c100, 0x00008000,
           0x00000000, 0x00007c00, 0x0000fc00});
    // F2F.BF16.F32 R11, R8
    check({0x00000008000b7304, 0x000fca0000202000},
          {0x00007fff, 0x00007fff, 0x0000c020, 0x00008000,
           0x00000000, 0x00007f80, 0x0000ff80});
    // F2F.BF16.F16.H1 R11, R8
    check({0x10000008000b7304, 0x000fca0000102000},
          {0x00007fff, 0x00007fff, 0x0000c004, 0x00008000,
           0x00000000, 0x00007fff, 0x00007fff});
    // F2F.F16.BF16.H1 R11, R8
    check({0x10000008000b7304, 0x000fca0000400800},
          {0x00007c00, 0x00007fff, 0x0000c100, 0x00008000,
           0x00000000, 0x00007c00, 0x0000fc00});
    // FRND R11, R8
    check({0x00000008000b7307, 0x000fca0000201000},
          {0x7fffffff, 0x7fffffff, 0xc0000000, 0x80000000,
           0x00000000, 0x7f800000, 0xff800000});
    // FMNMX.IS_A R11, P0, R8, R9, PT
    check({0x00000009080b7209, 0x000fca0003800002},
          {0xbf800000, 0x7fffffff, 0xc0200000, 0x80000000,
           0x80000000, 0x7f800000, 0xff800000}, 0x6e);
    // FMNMX.IS_A R11, P0, R8, R9, !PT
    check({0x00000009080b7209, 0x000fca0007800002},
          {0xbf800000, 0x7fffffff, 0xc0200000, 0x00000000,
           0x00000000, 0x7f800000, 0xff800000}, 0x76);
    // FMNMX.NAN.IS_A R11, P0, R8, R9, PT
    check({0x00000009080b7209, 0x000fca0003820002},
          {0x7fffffff, 0x7fffffff, 0xc0200000, 0x80000000,
           0x80000000, 0x7f800000, 0x7fffffff}, 0x2f);
    // FMNMX.XORSIGN.IS_A R11, P0, R8, R9, PT
    check({0x00000009080b7209, 0x000fca0003840002},
          {0xbf800000, 0x7fffffff, 0x40200000, 0x80000000,
           0x80000000, 0x7f800000, 0xff800000}, 0x6a);
}

TEST(mx_fp8_hsel_conversion) {
    // Triton _matrix_scaled (16x16x128, SM90 and SM100), at PC 0x550
    // and 0x5a0. Each result goes into the low half of a fresh register.
    for (auto arch : {sm90, sm100, sm120}) {
        for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kMechanism,
                          ExecutionMode::kFast}) {
            Probe p;
            p.options.mode = mode;
            auto& r = p.w.threads[1].gpr;
            r[4] = 0xc0003c00;
            p.run({0x00000004002e7304, 0x000fe20000102000}, arch);
            p.run({0x1000000400037304, 0x000e220000102000}, arch);
            CHECK_EQ(r[46], 0x3f80u);
            CHECK_EQ(r[3], 0xc000u);
            CHECK_EQ(p.w.threads[0].gpr[3], 0u);
            r[4] = 0x3fc00000;
            p.run({0x1000000400037304, 0x000fca0000400800}, arch); // F16.BF16.H1
            CHECK_EQ(r[3], 0x3e00u);
            p.run({0x1000000400027310, 0x000fca0000401800}, arch); // F64.BF16.H1
            CHECK_EQ(r[3], 0x3ff80000u);
            CHECK_EQ(r[2], 0u);
            r[4] = 0x40003c00;
            p.run({0xd000000400037304, 0x000fca0000101000}, arch); // F32.F16 -|R4|.H1
            CHECK_EQ(r[3], minus_two);
        }
    }
}

TEST(immediate_uniform_and_hopper_bank) {
    Probe p;
    auto& r = p.w.threads[1].gpr;
    p.run({0x3fc0000000087904, 0x000fca0000200800}); // F2F.F16.F32 1.5
    CHECK_EQ(r[8], 0x3e00u);
    p.run({0x3fc0000000087905, 0x000fca000020d100}); // F2I.TRUNC 1.5
    CHECK_EQ(r[8], 1u);
    p.w.ur[2] = 0x40000000;
    p.run({0x1000000200087d04, 0x000fca0008101000}); // F2F.F32.F16 UR2.H1
    CHECK_EQ(r[8], two);
    p.w.ur[2] = 0x3fc00000;
    p.run({0x0000000200087d05, 0x000fca0008209100}); // F2I.CEIL UR2
    CHECK_EQ(r[8], 2u);
    const auto single = 0x3fc00000u;
    CHECK(p.memory.write_constant(0x380, &single, 4).ok());
    p.run({0x0000e00000087b04, 0x000fca0000200800}, sm90); // F2F.F16.F32 c[0][0x380]
    CHECK_EQ(r[8], 0x3e00u);
    p.run({0x0000e00000087b05, 0x000fca000020d100}, sm90); // F2I.TRUNC c[0][0x380]
    CHECK_EQ(r[8], 1u);
    r[1] = one;
    p.run({0x0000e00001007a0b, 0x000fca0003a21000}, sm90); // FSETP.LT.AND
    CHECK(p.w.threads[1].pred[1] && !p.w.threads[1].pred[2]);
    const U32 pair[]{0x00000001u, 0xbff00000u};
    CHECK(p.memory.write_constant(0x380, pair, 8).ok());
    p.run({0x0000e00000087b10, 0x000fca0000301000}, sm90); // F2F.F32.F64
    CHECK_EQ(r[8], 0xbf800000u);
    r[2] = one;
    p.run({0x0000000200087304, 0x000fca0000202800}, sm90); // F2F.E6M9.F32
    CHECK_EQ(r[8], 0x3e00u);
    r[2] = r[8] << 16;
    p.run({0x1000000200087304, 0x000fca0000501000}, sm90); // F2F.F32.E6M9.H1
    CHECK_EQ(r[8], one);
}

TEST(double_immediates_encode_high_word) {
    for (const auto arch : {sm90, sm100, sm120}) {
        Probe p;
        auto& t = p.w.threads[1];
        auto& r = t.gpr;
        // All four instructions read the same floating literal, +1.5.
        p.run({0x3ff8000000087910, 0x000fca0000301000}, arch); // F2F.F32.F64
        CHECK_EQ(r[8], 0x3fc00000u);
        p.run({0x3ff8000000087911, 0x000fca0000309100}, arch); // F2I.F64.CEIL
        CHECK_EQ(r[8], 2u);
        p.run({0x3ff8000000087913, 0x000fca0000309800}, arch); // FRND.F64.CEIL
        CHECK_EQ(r[8], 0u);
        CHECK_EQ(r[9], 0x40000000u);
        r[2] = 0;
        r[3] = 0x3ff00000;
        p.run({0x3ff800000200742a, 0x000fca0003f24000}, arch); // DSETP.GT.AND
        CHECK(!t.pred[1]);
        // Integer immediates still sign-extend to 64 bits as usual.
        p.run({0xfffffffe00087912, 0x000fca0000301400}, arch); // I2F.S64 -2
        CHECK_EQ(r[8], minus_two);
    }
}

TEST(i2f_formats_and_rounding) {
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast}) {
        Probe p;
        p.options.mode = mode;
        auto& r = p.w.threads[1].gpr;
        r[2] = 0xfffe0001;
        p.run({0x1000000200087306, 0x000fca0000101400}); // I2F.S16.H1
        CHECK_EQ(r[8], minus_two);
        p.run({0x3000000200087306, 0x000fca0000001000}); // I2F.U8.B3
        CHECK_EQ(r[8], std::bit_cast<U32>(255.f));
        r[2] = 0xffffffff;
        r[3] = 0x7fffffff;
        p.run({0x0000000200087312, 0x000fca0000301c00}); // I2F.F64.S64
        CHECK_EQ(r[9], 0x43e00000u);
        CHECK_EQ(r[8], 0u);
        p.run({0x0000000200087312, 0x000fca000030d400}); // I2F.F32.S64.RZ
        CHECK_EQ(r[8], 0x5effffffu);
        // One integer above a midpoint lost by an intermediate double.
        r[2] = 1;
        r[3] = 0x40000040;
        p.run({0x0000000200087312, 0x000fca0000301400}); // I2F.F32.S64
        CHECK_EQ(r[8], 0x5e800001u);
        // One above a BF16 midpoint lost by an intermediate float.
        r[2] = 0x40400001;
        p.run({0x0000000200087306, 0x000fca0000202400});
        CHECK_EQ(r[8], 0x4e81u);
    }
    std::mt19937_64 gen(0xaabd125u);
    for (int i = 0; i < 1000; ++i) {
        const U64 x = gen();
        CHECK_EQ(fp::i2f(x, 1, IntFormat::kU64, Rnd::kRn),
                 std::bit_cast<U32>(static_cast<float>(x)));
        CHECK_EQ(fp::i2f(x, 2, IntFormat::kS64, Rnd::kRn),
                 std::bit_cast<U64>(static_cast<double>(std::bit_cast<std::int64_t>(x))));
    }
    CHECK_EQ(fp::i2f(~U64{0}, 2, IntFormat::kU64, Rnd::kRn), 0x43f0000000000000ULL);
    CHECK_EQ(fp::i2f(~U64{0}, 2, IntFormat::kU64, Rnd::kRz), 0x43efffffffffffffULL);
    CHECK_EQ(fp::i2f(65520, 0, IntFormat::kS32, Rnd::kRz), 0x7bffu);
    CHECK_EQ(fp::i2f(65520, 0, IntFormat::kS32, Rnd::kRn), 0x7c00u);
}

TEST(f2i_widths_nonfinite_ntz_and_directed_rounding) {
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast}) {
        Probe p;
        p.options.mode = mode;
        auto& r = p.w.threads[1].gpr;
        // The high BF16 half holds -2.5. These four expected values also
        // appear in tests/asm_construct/test_tier_a_sm120.py.
        constexpr U32 expected[]{0xfffffffe, 0xfffffffd, 0xfffffffe, 0xfffffffe};
        r[0] = 0xc0200000;
        for (unsigned i = 0; i < 4; ++i) {
            p.run({0x1000000000087305, 0x000fca0000403100ULL | (i << 14)});
            CHECK_EQ(r[8], expected[i]);
        }
        r[0] = nan32;
        p.run({0x0000000000087305, 0x000fca000020f100}); // F2I.TRUNC.NTZ
        CHECK_EQ(r[8], 0u);
        p.run({0x0000000000087305, 0x000fca0000201100}); // F2I
        CHECK_EQ(r[8], 0x80000000u);
        r[2] = 0x00000007;
        r[3] = 0xc3300000; // -(2^52 + 7)
        p.run({0x0000000200087311, 0x000fca000030d900}); // F2I.S64.F64.TRUNC
        CHECK_EQ(r[9], 0xffefffffu);
        CHECK_EQ(r[8], 0xfffffff9u);
        r[1] = 0x7f800000;
        p.run({0x0000000100087311, 0x000fca0000209800}); // F2I.U64.F32.CEIL
        CHECK_EQ(r[8], 0xffffffffu);
        CHECK_EQ(r[9], 0xffffffffu);
    }
    using enum IntFormat;
    CHECK_EQ(fp::to_integer(0x1p64, kU64, Rnd::kRn, false), ~U64{0});
    CHECK_EQ(fp::to_integer(0x1p63, kS64, Rnd::kRn, false), (~U64{0} >> 1));
    CHECK_EQ(fp::to_integer(-0x1p63, kS64, Rnd::kRn, false), U64{1} << 63);
    CHECK_EQ(fp::to_integer(300., kU8, Rnd::kRn, false), 255u);
    CHECK_EQ(fp::to_integer(-1., kU16, Rnd::kRn, false), 0u);
    CHECK_EQ(fp::to_integer(70000., kS16, Rnd::kRn, false), 32767u);
    CHECK_EQ(fp::to_integer(std::numeric_limits<double>::quiet_NaN(), kU64, Rnd::kRz, true), 0u);
}

TEST(frnd_all_formats_and_fenv_restore) {
    Probe p;
    auto& r = p.w.threads[1].gpr;
    const fp::RoundingGuard guard(Rnd::kRp);
    r[2] = 0xbf000000;
    p.run({0x0000000200087307, 0x000fca0000201000}); // FRND -0.5 -> -0
    CHECK_EQ(r[8], 0x80000000u);
    r[2] = 0x40200000;
    p.run({0x0000000200087307, 0x000fca0000201000});
    CHECK_EQ(r[8], two);
    r[2] = 0x41000000;
    p.run({0x1000000200087307, 0x000fca0000108800}); // FRND.F16.CEIL 2.5 -> 3
    CHECK_EQ(r[8], 0x4200u);
    r[2] = 0xc0200000;
    p.run({0x1000000200087307, 0x000fca0000406000}); // FRND.BF16.FLOOR -2.5 -> -3
    CHECK_EQ(r[8], 0xc040u);
    r[2] = 0xffffffff;
    r[3] = 0x3fffffff;
    p.run({0x0000000200087313, 0x000fca000030d800}); // FRND.F64.TRUNC just below 2
    CHECK_EQ(r[8], 0u);
    CHECK_EQ(r[9], 0x3ff00000u);
    r[2] = 0x56781234;
    r[3] = 0xfff01234;
    p.run({0x0000000200087313, 0x000fca000030d800}); // FRND.F64.TRUNC sNaN
    CHECK_EQ(r[8], 0x56781234u);
    CHECK_EQ(r[9], 0xfff81234u);
    CHECK_EQ(std::fegetround(), FE_UPWARD);
}

TEST(fsetp_truth_table_bop_and_modifiers) {
    Probe p;
    auto& t = p.w.threads[1];
    for (unsigned test = 0; test < 16; ++test) {
        for (unsigned bop = 0; bop < 3; ++bop) {
            for (unsigned cmp = 0; cmp < 4; ++cmp) {
                constexpr U32 b[]{two, one, minus_two, nan32};
                t.gpr[1] = one;
                t.gpr[2] = b[cmp];
                for (bool input : {false, true}) {
                    t.pred[0] = input;
                    p.run({0x000000020100720b,
                           0x000fca0000220000ULL | (test << 12) | (bop << 10)});
                    const bool result = (test >> cmp) & 1;
                    const auto combine = [&](bool v) {
                        return bop == 0 ? v && input : bop == 1 ? v || input : v != input;
                    };
                    CHECK_EQ(t.pred[1], combine(result));
                    CHECK_EQ(t.pred[2], combine(!result));
                    CHECK_EQ(t.pred[0], input);
                }
            }
        }
    }
    t.gpr[1] = minus_two;
    t.gpr[2] = 0xbf800000;
    t.pred[0] = false;
    p.run({0x400000020100720b, 0x000fca0004224100}); // GT.AND -R1,|R2|,!P0
    CHECK(t.pred[1] && !t.pred[2]);
    p.run({0x000000020108720a, 0x000fca0000001800}); // FSET.BF.LT.XOR R1,R2,P0
    CHECK_EQ(t.gpr[8], one);
    t.pred[0] = true;
    p.run({0x000000020108720a, 0x000fca0000001800});
    CHECK_EQ(t.gpr[8], 0u);
}

TEST(fmnmx_selection_nan_signed_zero_and_fsel) {
    Probe p;
    auto& t = p.w.threads[1];
    constexpr Word128 isa{0x0000000201087209, 0x000fca0000000006}; // .IS_A R8,P1,R1,R2,P0
    t.gpr[1] = 0x80000000;
    t.gpr[2] = 0;
    t.pred[0] = true;
    p.run(isa);
    CHECK_EQ(t.gpr[8], 0x80000000u);
    CHECK(t.pred[1]);
    t.pred[0] = false;
    p.run(isa);
    CHECK_EQ(t.gpr[8], 0u);
    CHECK(!t.pred[1]);
    t.gpr[1] = nan32;
    t.gpr[2] = one;
    p.run(isa);
    CHECK_EQ(t.gpr[8], one);
    CHECK(!t.pred[1]);
    p.run({0x0000000201087209, 0x000fca0000020006}); // .NAN.IS_A
    CHECK_EQ(t.gpr[8], fp::kCanonicalNan32);
    t.gpr[2] = nan32;
    p.run(isa);
    CHECK_EQ(t.gpr[8], fp::kCanonicalNan32);
    t.gpr[1] = one;
    t.gpr[2] = minus_two;
    p.run({0x0000000201087209, 0x000fca0000040006}); // .XORSIGN.IS_A
    CHECK_EQ(t.gpr[8], 0xbf800000u);
    t.gpr[2] = 0x80000001u;
    p.run({0x0000000201087208, 0x000fca0000010000}); // FSEL.FTZ ...,P0
    CHECK_EQ(t.gpr[8], 0x80000000u);
}

TEST(fmnmx_xorsign_uses_raw_signs_and_final_predicate) {
    Probe p;
    auto& t = p.w.threads[1];
    // GB202 FMNMX.XORSIGN.IS_A R8, P1, |R1|, |R2|, P0.
    constexpr Word128 absolute{0x4000000201087209, 0x000fca0000040206};
    t.pred[0] = true;
    t.gpr[1] = 0xbf800000u;
    t.gpr[2] = two;
    p.run(absolute);
    CHECK_EQ(t.gpr[8], 0xbf800000u);
    CHECK(!t.pred[1]);
    t.gpr[2] = minus_two;
    p.run(absolute);
    CHECK_EQ(t.gpr[8], one);
    CHECK(t.pred[1]);
    t.gpr[2] = 0x7fc00000u;
    p.run(absolute);
    CHECK_EQ(t.gpr[8], 0xbf800000u);
    CHECK(!t.pred[1]);
    t.gpr[2] = two;
    p.run({0x0000000201087209, 0x000fca0000040106}); // -R1, R2
    CHECK_EQ(t.gpr[8], 0xbf800000u);
    CHECK(!t.pred[1]);
    // MAX(-1,+1) takes B. The sign override produces the same bits
    // as A, but the selection predicate must remain clear.
    t.pred[0] = false;
    t.gpr[2] = one;
    p.run({0x0000000201087209, 0x000fca0000040006});
    CHECK_EQ(t.gpr[8], 0xbf800000u);
    CHECK(!t.pred[1]);
}

TEST(dsetp_ordered_unordered_and_minmax) {
    Probe p;
    auto& t = p.w.threads[1];
    auto run = [&](unsigned test, U64 a, U64 b, bool u, bool v) {
        t.gpr[4] = static_cast<U32>(a);
        t.gpr[5] = static_cast<U32>(a >> 32);
        t.gpr[2] = static_cast<U32>(b);
        t.gpr[3] = static_cast<U32>(b >> 32);
        p.run({0x000000020400722a, 0x000fca0003a20000ULL | (test << 12)});
        CHECK_EQ(t.pred[1], u);
        CHECK_EQ(t.pred[2], v);
    };
    const U64 a = std::bit_cast<U64>(1.0), b = std::bit_cast<U64>(2.0);
    constexpr auto nan = fp::kCanonicalNan64;
    run(0, a, b, true, false);
    run(0, b, a, false, false);
    run(0, nan, nan, false, true);
    run(15, b, a, true, false);
    run(15, nan, a, false, false);
    run(15, a, nan, true, false);
    run(15, nan, nan, false, true);
    run(1, a, a + 1, true, false);
    run(2, 0, 1ull << 63, true, false);
    run(7, a, nan, false, true);
    run(10, a, nan, true, false);
}

TEST(fswzadd_quad_polarities) {
    for (auto arch : {sm90, sm100, sm120}) {
        Probe p;
        for (int i = 0; i < 8; ++i) {
            p.w.threads[i].gpr[0] = std::bit_cast<U32>(static_cast<float>(1 << i));
            p.w.threads[i].gpr[1] = std::bit_cast<U32>(static_cast<float>(16 << i));
        }
        p.run({0x0000009900087822, 0x000fca0000002001}, arch, 255); // .NDV NPPNNPPN
        for (int i = 0; i < 8; ++i)
            CHECK_EQ(std::bit_cast<float>(p.w.threads[i].gpr[8]), (i & 1 ? -15 : 15) * (1 << i));
        p.run({0x000000ff00087822, 0x000fca0000002001}, arch, 255); // .NDV ZPZPZPZP
        for (int i = 0; i < 8; ++i) CHECK_EQ(p.w.threads[i].gpr[8], p.w.threads[i].gpr[1]);
        p.run({0x0000000000087822, 0x000fca0000000001}, arch, 255); // no NDV
        for (int i = 0; i < 8; ++i) CHECK_EQ(p.w.threads[i].gpr[8], 0u);
    }
}

TEST(uniform_fp_operations_are_single_issue) {
    Probe p;
    p.options.mode = ExecutionMode::kFast;
    auto& u = p.w.ur;
    auto& pred = p.w.upred;
    u[1] = two;
    u[2] = one;
    p.run({0x0000000201087252, 0x000fca000b804000}); // UFSET.BF.GT.AND
    CHECK_EQ(u[8], one);
    pred[0] = true;
    p.run({0x0000000201007253, 0x000fca0008224000}); // UFSETP.GT.AND
    CHECK(pred[1] && !pred[2]);
    p.run({0x0000000201087251, 0x000fca0008000000}); // UFSEL
    CHECK_EQ(u[8], two);
    u[6] = one;
    u[7] = two;
    pred[0] = false;
    p.run({0x0000000706087250, 0x000fca000b800002}); // UFMNMX.IS_A
    CHECK_EQ(u[8], one);
    CHECK(pred[0]);
    u[2] = 0x3fc00000;
    p.run({0x000000020002725b, 0x000fca0008200800}); // UF2F.F16.F32 UR2,UR2
    CHECK_EQ(u[2], 0x3e00u);
    u[2] = nan32;
    p.run({0x000000020008725c, 0x000fca000820f100}); // UF2I.TRUNC.NTZ
    CHECK_EQ(u[8], 0u);
    u[2] = 0x7fffffff;
    p.run({0x000000020008725a, 0x000fca000820d400}); // UI2F.S32.RZ
    CHECK_EQ(u[8], 0x4effffffu);
    u[2] = 0x3fc00000;
    p.run({0x000000020008725d, 0x000fca0008205000}); // UFRND.FLOOR
    CHECK_EQ(u[8], one);
    CHECK_EQ(p.stats.fast_fp_ops + p.stats.precise_fallback_ops, 8u);
}

}  // namespace

int main() { return semu_test::run_all("fp_vector"); }
