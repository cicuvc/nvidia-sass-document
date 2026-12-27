#include "warp_fixture.hpp"
#include <array>
#include <fstream>
#include <string>

namespace {
using namespace semu;
using namespace semu_test;
using U32 = std::uint32_t;

// MUFU.<op> [fmt] R4, R2. The same encoding is present on all three targets.
constexpr Word128 mufu(unsigned op, unsigned fmt = 0) {
    return {0x200047308, 0xfca0000000000 | (std::uint64_t{op} << 10) |
                                              (std::uint64_t{fmt} << 8)};
}

TEST(sfu_sm120_device_edge_values) {
    // One sm120 CTA sampled the same arguments on all ten MUFU functions.
    // The 64H input and output are high words of IEEE binary64 values.
    struct Sample { U32 op, input, output; };
    constexpr Sample samples[]{
        {0,0x3e800000,0x80000000}, {0,0x3f400000,0}, {0,0x3f000000,0xbf800000},
        {1,0x3e800000,0x3f800000}, {1,0x3f000000,0x80000000}, {1,0xbf000000,0},
        {1,0xbf800000,0x80000000}, {1,0x7f800000,0x7fffffff},
        {2,0x41100000,0x44000000}, {2,0xff800000,0}, {2,1,0x3f800000},
        {3,0x3f800000,0}, {3,0x80000001,0xff800000}, {3,0xbf800000,0x7fffffff},
        {4,0x80000001,0xff800000}, {4,0xff800000,0x80000000}, {4,0x7f7fffff,0},
        {5,0x80000000,0xff800000}, {5,0x40800000,0x3f000000}, {5,0xbf800000,0x7fffffff},
        {6,0x40000000,0x3fe00000}, {6,0x40100000,0x3fd00000}, {6,0x7ff00000,0},
        {7,0x40100000,0x3fe00000}, {7,0x40000000,0x3fe6a09e},
        {8,0x80000000,0x80000000}, {8,0x7f800000,0x7f800000}, {8,0x7fc01234,0x7fffffff},
        {9,0x80000001,0x80000001}, {9,0x007fffff,0x007fffff}, {9,0xff800000,0xbf800000},
    };
    for (auto arch : targets) {
        for (const auto& sample : samples) {
            WarpFixture f(arch, {mufu(sample.op)});
            auto& r = f.w.threads[0].gpr;
            r[2] = sample.input;
            f.step();
            CHECK(r[4] == sample.output);
        }
    }
}

TEST(sfu_native_half_and_bfloat16) {
    for (auto arch : targets) {
        WarpFixture f(arch, {mufu(8, 1), mufu(4, 2)});
        auto& r = f.w.threads[0].gpr;
        r[2] = 0xdead4400;  // 4.0h
        f.step();
        CHECK(r[4] == 0x4000);
        r[2] = 0xae2d4080;  // 4.0bf16
        f.step();
        CHECK(r[4] == 0x3e80);
    }
}

TEST(sfu_gb202_bare_instruction_capture) {
    // One 320-thread SM120 CTA, captured with probe_sfu.py --measure.
    // H100 produced the same words. SM100 checks the shared model offline.
    // Exercise both extraction paths, and compare the full destination word.
    std::ifstream in(SEMU_SFU_CAPTURE);
    std::string header;
    std::getline(in, header);
    CHECK(header == "input COS SIN EX2 LG2 RCP RSQ RCP64H RSQ64H SQRT TANH "
                    "COS.F16 SIN.F16 EX2.F16 LG2.F16 RCP.F16 RSQ.F16 SQRT.F16 TANH.F16 "
                    "COS.BF16 SIN.BF16 EX2.BF16 LG2.BF16 RCP.BF16 RSQ.BF16 SQRT.BF16 TANH.BF16");
    in >> std::hex;
    LaunchEnv env;
    env.block = {32, 1, 1};
    std::array<std::array<U32, 27>, 32> batch{};
    constexpr unsigned narrow_ops[]{0, 1, 2, 3, 4, 5, 8, 9};
    for (unsigned warp = 0; warp < 10; ++warp) {
        for (auto& row : batch) {
            for (auto& word : row) in >> word;
        }
        CHECK(in.good());
        for (unsigned col = 0; col < 26; ++col) {
            const unsigned fmt = col < 10 ? 0 : col < 18 ? 1 : 2;
            const unsigned op = fmt ? narrow_ops[(col - 10) % 8] : col;
            auto code = mufu(op, fmt);
            if (fmt == 2) code.lo |= 1ull << 60;  // R8.H1 in the capture
            for (auto arch : targets) {
                WarpFixture f(arch, {code}, env);
                for (unsigned lane = 0; lane < 32; ++lane)
                    f.w.threads[lane].gpr[2] = batch[lane][0];
                f.step();
                for (unsigned lane = 0; lane < 32; ++lane)
                    CHECK_EQ(f.w.threads[lane].gpr[4], batch[lane][col + 1]);
            }
        }
    }
    CHECK((in >> std::ws).eof());
}

TEST(fchk_exponent_boundary_is_inclusive) {
    struct Pair { int a, b; bool slow; };
    constexpr Pair tests[]{
        {-60,66,true}, {-60,65,true}, {-60,64,false}, {126,1,false},
        {126,0,false}, {126,-1,true}, {1,124,false}, {-102,-120,false},
        {-103,-120,true}, {0,-125,false}, {0,-126,true}, {0,125,true},
        {128,0,true}, {0,128,true}, {-127,0,true}, {0,-127,true}
    };
    constexpr U32 mantissas[][2] = {{0,0}, {1,0}, {0,1}, {0x7fffff,0}, {0,0x7fffff}, {12345,4321}};
    for (auto arch : targets) {
        for (const auto& t : tests) {
            WarpFixture f(arch, {{0x302007302, 0xfca0000000000}}, {{1,1,1},{6,1,1}});
            for (unsigned i = 0; i < 6; ++i) {
                auto& r = f.w.threads[i].gpr;
                r[2] = (U32(t.a + 127) << 23) | mantissas[i][0] | ((i & 1) << 31);
                r[3] = (U32(t.b + 127) << 23) | mantissas[i][1] | ((i & 2) << 30);
            }
            f.step();
            for (unsigned i = 0; i < 6; ++i) CHECK(f.w.threads[i].pred[0] == t.slow);
        }
    }
}
}  // namespace

int main() { return semu_test::run_all("semu-sfu"); }
