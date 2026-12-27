#include <bit>
#include <stdexcept>

#include "../src/interpreter/common/packed.hpp"
#include "test_framework.hpp"

namespace {
using namespace semu;
using U32 = std::uint32_t;
constexpr auto sm90 = Architecture::kSm90;
constexpr auto sm100 = Architecture::kSm100;
constexpr auto sm120 = Architecture::kSm120;
constexpr U32 sentinel = 0xdeadbeef;

// assemble_flat on each target, with [7:7:{}:5:1]. Keep these as raw words
// to exercise the actual decode paths, including Hopper constants.
struct Probe {
    WarpState warp;
    MemoryService memory{std::vector<std::uint8_t>{}, 256, 256};

    U32 run(Word128 word, U32 a, U32 b, U32 c = 0, Architecture arch = sm120,
            bool uniform = false) {
        auto result = Decoder::instance(arch).decode(word);
        if (!result.is_unique()) throw std::runtime_error("ambiguous packed fixture");
        const auto& inst = result.instruction();
        CHECK(interpreter_handles(inst));
        auto& r = warp.threads[2].gpr;
        r[8] = warp.ur[8] = a;
        r[9] = warp.ur[9] = b;
        r[10] = warp.ur[10] = c;
        r[11] = warp.ur[11] = sentinel;
        warp.threads[1].gpr[11] = sentinel;
        std::optional<Fault> fault;
        auto status = execute_packed(warp, 0x80000004u, inst, memory,
                                     ExecutionMode::kPrecise, &fault);
        CHECK(status.ok());
        CHECK(!fault);
        CHECK_EQ(warp.threads[1].gpr[11], sentinel);
        return uniform ? warp.ur[11] : r[11];
    }
};

TEST(hfma2_immediate_roles_and_mma) {
    Probe p;
    constexpr U32 a = 0x45004000, b = 0x47004200, c = 0x44003c00;
    // a=(2,5), b=(3,7), c=(1,4), lane zero in the low bits.
    for (auto arch : {sm90, sm100, sm120}) {
        // HFMA2 R11, R8, R9.H0_H0, 0f44003c00
        CHECK_EQ(p.run({0x44003c00080b7431, 0x000fca0000040009}, a, b, 0, arch), 0x4cc04700u);
        // HFMA2 R11, R8, 0f47004200, R10
        CHECK_EQ(p.run({0x47004200080b7831, 0x000fca000000000a}, a, 0, c, arch), 0x50e04700u);
        // HFMA2 R11, R8, R9.H1_H1, UR10.H0_H0
        CHECK_EQ(p.run({0x2000000a080b7e31, 0x000fca0008060009}, a, b, c, arch), 0x50804b80u);
    }
    // HFMA2.MMA on Hopper has a distinct opcode.
    CHECK_EQ(p.run({0x00000009080b7235, 0x000fca000000000a}, a, b, c, sm90), 0x50e04700u);
    CHECK_EQ(p.run({0x47004200080b7430, 0x000fca0000000000}, a, 0), 0x4a004500u);  // HADD2
    CHECK_EQ(p.run({0x47004200080b7832, 0x000fca0000000000}, a, 0), 0x50604600u);  // HMUL2
}

TEST(hfma2_oob_selects_a_tma_marker_per_multiplicand_and_half) {
    Probe p;
    for (auto arch : {sm90, sm100, sm120}) {
        // HFMA2[.BF16_V2].OOB R11, R8, R9, R10
        for (auto hi : {0xfca000001100aull, 0xfca000021100aull}) {
            Word128 word{0x9080b7231, hi};
            // Either sign and either multiplicand suppress even NaN or
            // nonzero addends. Other NaN payloads propagate as usual.
            CHECK_EQ(p.run(word, 0x3c007ff7, 0xfff73c00, 0x7fff4000, arch), 0u);
            CHECK_EQ(p.run(word, 0xfff77ff6, 0x7fff3c00, 0x80004000, arch), 0x00007fffu);
            CHECK_EQ(p.run(word, 0x3c003c00, 0x40004000, 0xfff77ff7, arch), 0x7fff7fffu);
            CHECK_EQ(p.run(word, 0x7fff7ff7, 0x7ff77fff, 0x80008000, arch), 0u);
        }
        // HFMA2.OOB R11, -R8.H1_H1, R9, R10
        CHECK_EQ(p.run({0x9080b7231, 0xfca0000011d0a}, 0x7ff73c00, 0x7c003c00,
                       0x7fff4000, arch), 0u);
    }
}

TEST(hfma2_rounding_and_special_values) {
    Probe p;
    // SM120 measurements. Product lies exactly halfway between BF16 values.
    // A tiny +/-2^-133 addend decides the low bit even though computing the
    // sum in binary64 and rounding it again loses the addend entirely.
    const Word128 bf16{0x00000009080b7231, 0x000fca000020000a};
    CHECK_EQ(p.run(bf16, 0x3f813f81, 0x3fc03fc0, 0x00018001), 0x3fc23fc1u);
    CHECK_EQ(p.run(bf16, 0x3f833f83, 0x3fc03fc0, 0x00018001), 0x3fc53fc4u);
    const Word128 sat{0x00000009080b7231, 0x000fca000000200a};
    const Word128 relu{0x00000009080b7231, 0x000fca000380800a};
    const Word128 fmz{0x00000009080b7231, 0x000fca000000100a};
    const Word128 ftz{0x00000009080b7231, 0x000fca000001000a};
    CHECK_EQ(p.run(sat, 0x47003a00, 0x3c003c00), 0x3c003a00u);
    CHECK_EQ(p.run(sat, 0x7e008001, 0x3c007c00, 0x00008000), 0u);
    CHECK_EQ(p.run(relu, 0x7e008001, 0x3c007c00, 0x00008000), 0x7fff0000u);
    CHECK_EQ(p.run(ftz, 0x00018001, 0x7c003c00, 0x00008000), 0x7fff8000u);
    CHECK_EQ(p.run(fmz, 0x00018001, 0x7c003c00, 0x00008000), 0u);
    CHECK_EQ(p.run(ftz, 0x80008000, 0x3c003c00, 0x80008000), 0x80008000u);
}

TEST(compare_reduces_before_predicate) {
    Probe p;
    // Pp is a source. H_AND on SM120 forms {lo && hi, !(lo && hi)}
    // and combines each result with Pp. Check all four input patterns.
    auto& pred = p.warp.threads[2].pred;
    for (U32 a : {0x40004000u, 0x45004000u, 0x40004500u, 0x45004500u}) {
        const bool both = a == 0x40004000u;
        constexpr U32 b = 0x42004200;
        p.run({0x0000000908007234, 0x000fca0003901080}, a, b);
        CHECK(pred[0] == both && pred[1] != both);
        p.run({0x0000000908007234, 0x000fca00039010c0}, a, b);
        CHECK(pred[0] != both && pred[1] == both);
        p.run({0x0000000908007234, 0x000fca00039010a0}, a, b);
        CHECK(pred[0] && pred[1]);
    }
    // HSET2.BF16_V2.LT.AND.BF and HMNMX2.NAN
    CHECK_EQ(p.run({0x00000009080b7233, 0x000fca0003801082}, 0x45004000, 0x40004200),
             0x00003f80u);
    CHECK_EQ(p.run({0x00000009080b7240, 0x000fca0007820000}, 0x7e008001, 0x3c007c00),
             0x7fff7c00u);
}

TEST(hmnmx2_xorsign_swizzles_before_selecting_signs) {
    Probe p;
    auto& pred = p.warp.threads[2].pred;
    // HMNMX2.XORSIGN.IS_A R11, P0, P1, |R8|, |R9|, PT.
    constexpr Word128 absolute{0x40000009080b7240, 0x000fca0003840222};
    CHECK_EQ(p.run(absolute, 0xbc003c00, 0x40004000), 0xbc003c00u);
    CHECK(pred[0] && !pred[1]);
    CHECK_EQ(p.run(absolute, 0xbc00bc00, 0xfe007e00), 0x3c00bc00u);
    CHECK(!pred[0] && pred[1]);
    // .NAN keeps a positive canonical NaN.
    CHECK_EQ(p.run({0x40000009080b7240, 0x000fca0003860222}, 0xbc00bc00, 0xfe007e00),
             0x7fff7fffu);
    CHECK(!pred[0] && !pred[1]);
    // R8.H1_H1, R9.H0_H0.
    CHECK_EQ(p.run({0x60000009080b7240, 0x000fca0003840e22}, 0xbc003c00, 0xc0004000),
             0xbc00bc00u);
}

TEST(mixed_precision_fma_and_widen) {
    Probe p;
    // HADD2.F32, FHADD.F16.H1, FHFMA.BF16 and their uniform equivalents.
    CHECK_EQ(p.run({0x30000009ff0b7230, 0x000fca0000004100}, 0, 0x47004200), 0x40e00000u);
    CHECK_EQ(p.run({0x0000000a080b7221, 0x000fca00000a0000}, 0x42004000, 0, 0x3fc00000),
             0x40900000u);
    CHECK_EQ(p.run({0x00000000080b7254, 0x000fca00080a000a}, 0x42004000, 0, 0x3fc00000,
                   sm120, true), 0x40900000u);
    CHECK_EQ(p.run({0x00000009080b7223, 0x000fca000006000a}, 0x40404000, 0x40404000,
                   0x3f800000), 0x40a00000u);
    CHECK_EQ(p.run({0x00000009080b7255, 0x000fca000806000a}, 0x40404000, 0x40404000,
                   0x3f800000, sm120, true), 0x40a00000u);
}

TEST(blackwell_packed_arithmetic) {
    Probe p;
    auto& r = p.warp.threads[2].gpr;
    // SM100 FFMA2. Same inputs as tests/asm_construct/probe_ffma2_sm120.py.
    r[2] = 0x3fc00000; r[3] = 0xc0000000;
    r[4] = 0x40000000; r[5] = 0x40800000;
    r[6] = 0x3f000000; r[7] = 0x3f800000;
    p.run({0x0000000402147249, 0x000fca0000000006}, 0, 0, 0, sm100);
    CHECK_EQ(r[20], 0x40600000u);
    CHECK_EQ(r[21], 0xc0e00000u);
    // Triton scan on SM100. FFMA2 R14, R14.F32x2.HI_LO, RZ.F32, 1.
    // The comparison following the FMA consumes both halves of the pair.
    r[14] = 0x3e800000;
    r[15] = 0xc0000000;
    p.run({0x3f8000000e0e7449, 0x000fe200012000ff}, 0, 0, 0, sm100);
    CHECK_EQ(r[14], 0x3f800000u);
    CHECK_EQ(r[15], 0x3f800000u);
    // Broadcast R4 and swap A while writing back to the same pair.
    p.run({0x000000040202724a, 0x000fca0001020000}, 0, 0, 0, sm100);
    CHECK_EQ(r[2], 0xc0800000u);
    CHECK_EQ(r[3], 0x40400000u);
    CHECK_EQ(p.run({0x00000009080b7247, 0x000fca000380000a}, 0x45004000, 0x47004200,
                   0x44003c00, sm100), 0x44003c00u);
    CHECK_EQ(p.run({0x00000009080b7276, 0x000fca000780000a}, 0x3f800000, 0x40000000,
                   0x3fc00000, sm100), 0x40000000u);
}

TEST(integer_clamping_packing_and_rounding) {
    Probe p;
    constexpr U32 c = 0xaabbccdd;
    for (auto arch : {sm90, sm100, sm120}) {
        CHECK_EQ(p.run({0x00000009000b7238, 0x000fca0000001000}, 0, -200, 0, arch),
                 0xffffff80u);  // I2I.S8.S32.SAT sign-extends
        CHECK_EQ(p.run({0x00000009000b7238, 0x000fca0000000000}, 0, 300, 0, arch), 255u);
        CHECK_EQ(p.run({0x00000009000b7245, 0x000fca000020d400}, 0, 0x7fffffff, 0, arch),
                 0x4effffffu);  // I2FP.F32.S32.RZ
        CHECK_EQ(p.run({0x00000009080b7239, 0x000fca000000760a}, 10, -10, c, arch),
                 0xbbccdd78u);  // I2IP.S4.SAT.24
        CHECK_EQ(p.run({0x00000009080b7243, 0x000fca000000100a}, 0x3fc00000, 0xc0200000, c, arch),
                 0xccdd02feu);  // F2IP.S8, +1.5 and -2.5
    }
    CHECK_EQ(p.run({0x00000009080b7239, 0x000fca000000190a}, -1, 200, c), 0xaabb007fu);
    CHECK_EQ(p.run({0x00000009080b7239, 0x000fca000000470a}, -1, 5, c), 0xabbccdd3u);
    CHECK_EQ(p.run({0x00000009080b7243, 0x000fca000000c10a}, 0x7fc00000, 0x7f800000, c),
             0xaabb80ffu);  // F2IP.U8.F32.TRUNC.H1
    CHECK_EQ(p.run({0x00000009080b7243, 0x000fca000000140a}, 0x7fc00000, 0xff800000, c),
             0xccdd0080u);  // NTZ handles NaN and saturates -Inf
    CHECK_EQ(p.run({0x00000009000b724e, 0x000fca0008003000}, 0, 0x80000000, c, sm120, true),
             0xffff8000u);  // UI2I.S16
    CHECK_EQ(p.run({0x00000009080b724f, 0x000fca000800140a}, -300, 400, c, sm120, true),
             0xccdd807fu);  // UI2IP.S8
    CHECK_EQ(p.run({0x00000009080b7259, 0x000fca000800100a}, 0x3fc00000, 0xc0200000,
                   c, sm120, true), 0xccdd02feu);
    CHECK_EQ(p.run({0x00000009000b725e, 0x000fca0008201000}, 0, 0xffffffff, c, sm120, true),
             0x4f800000u);  // UI2FP.U32
    // SM100 I2FP.F16x2.S4x2.B1: sign-extend the two nibbles independently.
    CHECK_EQ(p.run({0x00000009000b7445, 0x000fca0000010400}, 0, 0x1234e3aa, 0, sm100),
             0xc0004200u);
}

TEST(hopper_constant_and_extended_float) {
    Probe p;
    constexpr U32 b = 0x47004200;
    CHECK(p.memory.write_constant(0x380, &b, sizeof(b)).ok());
    // HFMA2 R11, R8, c[0][0x380], R10. ConstBankAddress2 is in words.
    CHECK_EQ(p.run({0x0000e000080b7a31, 0x000fca000000000a}, 0x45004000, 0, 0x44003c00,
                   sm90), 0x50e04700u);
    // E6M9.PACK_AB vectors from test_f2fp_hopper.py.
    const Word128 e6m9{0x00000009080b723e, 0x000fca00004000ff};
    CHECK_EQ(p.run(e6m9, 0x3f800000, 0x40000000, 0, sm90), 0x3e004000u);
    CHECK_EQ(p.run(e6m9, 0x3f802000, 0x3f803000, 0, sm90), 0x3e003e01u);
}

TEST(pack_unpack_and_uniform_merges) {
    Probe p;
    constexpr U32 a = 0x3f800000, b = 0x40000000, c = 0xaabbccdd;
    for (auto arch : {sm90, sm100, sm120}) {
        // PACK_AB puts Ra high, Rb low. MERGE_C.H1 keeps C's high half.
        CHECK_EQ(p.run({0x00000009080b723e, 0x000fca00000000ff}, a, b, c, arch), 0x3c004000u);
        CHECK_EQ(p.run({0x00000009ff0b723e, 0x000fca000000410a}, a, b, c, arch), 0xaabb4000u);
        CHECK_EQ(p.run({0x00000009080b723e, 0x000fca000480700a}, a, b, c, arch), 0xccdd3840u);
        CHECK_EQ(p.run({0x00000009ff0b723e, 0x000fca00030006ff}, 0, 0x3840ffff, c, arch),
                 0x3c004000u);
        // TF32 RN ties to even at both adjacent midpoints.
        const Word128 tf32{0x00000009ff0b723e, 0x000fca00024050ff};
        CHECK_EQ(p.run(tf32, 0, 0x3f801000, 0, arch), 0x3f800000u);
        CHECK_EQ(p.run(tf32, 0, 0x3f803000, 0, arch), 0x3f804000u);
    }
    CHECK_EQ(p.run({0x00000009080b72ba, 0x000fca00082008ff}, a, b, c, sm100, true), 0x3c004000u);
    CHECK_EQ(p.run({0x00000009080b72ba, 0x000fca00082000ff}, a, b, c, sm120, true), 0x3f804000u);
    CHECK_EQ(p.run({0x00000009ff0b72ba, 0x000fca000820480a}, a, b, c, sm120, true), 0xccdd4000u);
    CHECK_EQ(p.run({0x00000009ff0b72ba, 0x000fca000a21d8ff}, a, 0x3f801fff, c, sm120, true),
             0x3f800000u);
    CHECK_EQ(p.run({0x00000009080b72ba, 0x000fca000c24680a}, 0x7f800000, 0xff800000, c,
                   sm120, true), 0xccdd7efeu);
}

TEST(sm120_narrow_format_measurements) {
    Probe p;
    // BF16.PACK_AB canonicalizes NaN and preserves subnormal values. E4M3
    // subnormals also survive both pack and unpack on an RTX 5090.
    const Word128 bf16{0x00000009080b723e, 0x000fca00000010ff};
    CHECK_EQ(p.run(bf16, 0x7fc00000, 0xffc00000), 0x7fff7fffu);
    CHECK_EQ(p.run(bf16, 0x007fffff, 0x00008001), 0x00800001u);
    constexpr U32 c = 0xaabbcc7f;
    CHECK_EQ(p.run({0x00000009080b723e, 0x000fca000480700a}, 0x3c000000, 0x3b000001, c),
             0xcc7f0401u);
    CHECK_EQ(p.run({0x00000009ff0b723e, 0x000fca00020006ff}, 0, 0x3b000001), 0x00001800u);
    CHECK_EQ(p.run({0x00000009ff0b723e, 0x000fca00020004ff}, 0, 0xc4007f7c), 0x7fff7c00u);
    CHECK_EQ(p.run({0x00000009080b723e, 0x000fca000420700a}, 0x3f800000, 0x40000000, c),
             0xbbcc7f24u);  // E2M1 pair goes into low byte
    CHECK_EQ(p.run({0x00000009ff0b723e, 0x000fca00020403ff}, 0, 0x24aa), 0x3c004000u);
    CHECK_EQ(p.run({0x00000009080b723e, 0x000fca000420600a}, 0x3f800000, 0x40000000, c),
             0xbbcc7f12u);  // E0M3 sign-magnitude integer
    CHECK_EQ(p.run({0x00000009080b723e, 0x000fca000460600a}, 0x7f800000, 0xff800000, c),
             0xcc7f1f3fu);  // E2M3
    CHECK_EQ(p.run({0x00000009080b723e, 0x000fca000460700a}, 0x3f800000, 0x40000000, c),
             0xcc7f0c10u);  // E3M2
    CHECK_EQ(p.run({0x00000009080b723e, 0x000fca0004a0600a}, 0x3f800000, 0x40000000, c),
             0xcc7f3040u);  // E3M4
    CHECK_EQ(p.run({0x00000009080b723e, 0x000fca0004c1600a}, 0x00400000, 0x00400001, c),
             0xcc7f0001u);  // UE8M0 RP crosses 2^-127
    CHECK_EQ(p.run({0x00000009ff0b723e, 0x000fca00030816ff}, 0, 0x00010000), 0x00400080u);
}

TEST(sm120_independent_scales) {
    Probe p;
    constexpr U32 a = 0x3f800000, b = 0x3f803838, c = 0x80817e7d;
    // E4M3 -> BF16. H0 uses scale exponents {-2,-1}, H1 uses {+2,+1},
    // while B3 broadcasts +1.
    CHECK_EQ(p.run({0x00000009000b763e, 0x000fca000200160a}, a, b, c), 0x3f003e80u);
    CHECK_EQ(p.run({0x00000009010b763e, 0x000fca000200160a}, a, b, c), 0x40004080u);
    CHECK_EQ(p.run({0x00000009050b763e, 0x000fca000200160a}, a, b, c), 0x40004000u);
    const Word128 narrow{0x00000009080b723e, 0x000fca0004a0700a};
    const Word128 finite{0x00000009080b723e, 0x000fca0004a0500a};
    CHECK_EQ(p.run(narrow, a, b, c), 0x7e7d2010u);
    CHECK_EQ(p.run(narrow, 0x7f800000, 0xff800000, 0x7f7f7f7f), 0x7f7f7f81u);
    CHECK_EQ(p.run(finite, 0x7f800000, 0xff800000, 0x7f7f7f7f), 0x7f7f7f80u);
    CHECK_EQ(p.run(finite, 0x7c007e00, 0x00010001, 0x3c003c00), 0x3c007f01u);
}

TEST(sm100_quad_and_random_bits) {
    Probe p;
    constexpr U32 one = 0x38383838, two = 0x40404040;
    CHECK_EQ(p.run({0x00000009080b727b, 0x000fca000101200a}, one, two, one, sm100),
             0x44444444u);  // QFMA4.E4M3
    CHECK_EQ(p.run({0x00000009080b727c, 0x000fca0001012000}, one, two, 0, sm100), two);
    CHECK_EQ(p.run({0x00000000080b727d, 0x000fca000000200a}, one, 0, 0x3c3c3c3c, sm100),
             two);  // QADD4.E5M2.E4M3
    // F2FP.RS is deterministic given Rc. A and B consume separate random
    // bits. At the midpoint carry-out occurs exactly for the half-range.
    const Word128 rs16{0x00000009080b723e, 0x000fca000002000a};
    CHECK_EQ(p.run(rs16, 0x3f801000, 0x3f801000, 0x10000fff, sm100), 0x3c013c00u);
    CHECK_EQ(p.run(rs16, 0x3f801000, 0x3f801000, 0x0fff1000, sm100), 0x3c003c01u);
    const Word128 rs8{0x00000009080b723e, 0x000fca000482700a};
    CHECK_EQ(p.run(rs8, 0x3f880000, 0x3f880000, 0x807fabcd, sm100), 0xabcd3938u);
}

TEST(sm120_hardware_readbacks) {
    Probe p;
    struct Input { U32 a, b, c; };
    unsigned count = 0;
    auto check = [&]<std::size_t N>(const Input (&inputs)[N], Word128 word,
                                    bool predicates, const U32 (&expected)[N]) {
        const auto& pred = p.warp.threads[2].pred;
        for (std::size_t i = 0; i != N; ++i) {
            auto [a, b, c] = inputs[i];
            U32 result = p.run(word, a, b, c);
            if (predicates) result = U32(pred[0]) | (U32(pred[1]) << 1);
            if (result != expected[i]) {
                std::fprintf(stderr, "%s a=%08x b=%08x c=%08x\n",
                             Decoder::instance().disassemble(word).c_str(), a, b, c);
                CHECK_EQ(result, expected[i]);
            }
            ++count;
        }
    };
#include "packed_oracle.inc"
    CHECK_EQ(count, 1347u);
}

}  // namespace

int main() { return semu_test::run_all("packed"); }
