#include "warp_fixture.hpp"
#include <bit>
#include <cmath>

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

TEST(sfu_normal_values_match_device_tolerance) {
    // Finite values sampled from GB202. Allow for libm vs MUFU table
    // approximation. Keep the checks independent of the host oracle.
    const U32 expected[] = {0x3f4f1bbc, 0x3f167916, 0x3f892fdf, 0xc0549a77,
                            0x41200000, 0x404a62c2, 0, 0, 0x3ea1e89b, 0x3dcc1ee8};
    for (unsigned op : {0,1,2,3,4,5,8,9}) {
        WarpFixture f(Architecture::kSm120, {mufu(op)});
        auto& r = f.w.threads[0].gpr;
        r[2] = 0x3dcccccd;
        f.step();
        const auto want = std::bit_cast<float>(expected[op]);
        CHECK(std::abs(std::bit_cast<float>(r[4]) - want) <= 1e-5f * std::abs(want));
    }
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
