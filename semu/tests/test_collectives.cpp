#include "warp_fixture.hpp"

namespace {
using namespace semu;
using namespace semu_test;

constexpr LaunchEnv full_warp{{1, 1, 1}, {32, 1, 1}};

TEST(shuffle_immediates_and_source_aliasing) {
    const Word128 idx{0x781f0008087f89, 0xfca0000000000};
    const Word128 up{0x438000008087f89, 0xfca0000000000};
    const Word128 down{0x8581f0008087f89, 0xfca0000000000};
    const Word128 bfly{0xc201f0008087f89, 0xfca0000000000};
    for (auto arch : targets) {
        WarpFixture f(arch, {idx, up, down, bfly}, full_warp);
        for (auto instruction : {idx, up, down, bfly}) {
            for (unsigned i = 0; i < 32; ++i) f.w.threads[i].gpr[8] = i;
            f.step();
            for (unsigned i = 0; i < 32; ++i) {
                const auto& t = f.w.threads[i];
                const unsigned group = i & ~7u;
                if (instruction.lo == idx.lo) {
                    CHECK(t.gpr[8] == group + 3 && t.pred[0]);
                } else if (instruction.lo == up.lo) {
                    CHECK(t.gpr[8] == (i == group ? i : i - 1));
                    CHECK(t.pred[0] == (i > group));
                } else if (instruction.lo == down.lo) {
                    CHECK(t.gpr[8] == (i >= group + 6 ? i : i + 2));
                    CHECK(t.pred[0] == (i < group + 6));
                } else {
                    CHECK(t.gpr[8] == (i ^ 1u) && t.pred[0]);
                }
            }
        }
    }
}

TEST(shuffle_registers_and_clamp) {
    for (auto arch : targets) {
        // SHFL.IDX P1, R6, R8, R10, R7
        WarpFixture f(arch, {{0xa08067389, 0xfca0000020007}}, full_warp);
        for (unsigned i = 0; i < 32; ++i) {
            auto& r = f.w.threads[i].gpr;
            r[8] = i + 100;
            r[7] = 0x1c01;
            r[10] = i % 2 ? 3 : 1;
        }
        f.step();
        for (unsigned i = 0; i < 32; ++i) {
            CHECK(f.w.threads[i].gpr[6] == 100 + (i % 2 ? i : (i & ~3u) + 1));
            CHECK(f.w.threads[i].pred[1] == (i % 2 == 0));
        }
    }
}

TEST(match_in_place_and_partial_warp) {
    const Word128 any{0x80873a1, 0xfca00000e8000};
    const Word128 all{0x80873a1, 0xfca0000000000};
    const Word128 wide{0x80873a1, 0xfca00000e8200};
    for (auto arch : targets) {
        WarpFixture f(arch, {any, all, all, wide}, {{1, 1, 1}, {7, 1, 1}});
        for (int i = 0; i < 7; ++i) f.w.threads[i].gpr[8] = i % 2;
        f.step();
        for (int i = 0; i < 7; ++i)
            CHECK(f.w.threads[i].gpr[8] == (i % 2 ? 0x2au : 0x55u));
        f.step();
        for (int i = 0; i < 7; ++i)
            CHECK(!f.w.threads[i].pred[0] && f.w.threads[i].gpr[8] == 0);
        f.step();
        for (int i = 0; i < 7; ++i) {
            CHECK(f.w.threads[i].pred[0] && f.w.threads[i].gpr[8] == 0x7f);
            f.w.threads[i].gpr[9] = i % 2;
        }
        f.step();
        for (int i = 0; i < 7; ++i)
            CHECK(f.w.threads[i].gpr[8] == (i % 2 ? 0x2au : 0x55u));
    }
}

TEST(elect_mask_and_inversion) {
    const Word128 direct{0x504782f, 0xfca0008000000};
    const Word128 inverse{0x504782f, 0xfca0008000100};
    const Word128 pred{0x4782f, 0xfca0004800000};
    for (auto arch : targets) {
        WarpFixture f(arch, {direct, inverse, pred}, full_warp);
        f.w.ur[5] = 0xffff0000u;
        for (unsigned i = 0; i < 32; ++i) f.w.threads[i].pred[1] = (i % 2 == 0);
        for (auto winner : {16u, 0u, 1u}) {
            f.step();
            CHECK(f.w.ur[4] == winner);
            for (unsigned i = 0; i < 32; ++i)
                CHECK(f.w.threads[i].pred[0] == (i == winner));
        }
    }
}

TEST(redux_signed_and_unsigned) {
    for (auto arch : targets) {
        WarpFixture f(arch, {{0x80473c4, 0xfca0000014200}, {0x80473c4, 0xfca0000010200},
                             {0x80473c4, 0xfca0000014000}, {0x80473c4, 0xfca000000c000}},
                      {{1, 1, 1}, {2, 1, 1}});
        f.w.threads[0].gpr[8] = 0xfffffffdu;
        f.w.threads[1].gpr[8] = 7;
        for (auto expected : {7u, 0xfffffffdu, 0xfffffffdu, 4u}) {
            f.step();
            CHECK(f.w.ur[4] == expected);
        }
    }
}

TEST(sm100_credux_nan_signed_zero_and_absolute) {
    const Word128 max_abs{0x80472cc, 0xfca0000004400};
    const Word128 max_nan{0x80472cc, 0xfca0000002400};
    const Word128 min{0x80472cc, 0xfca0000008400};
    WarpFixture f(Architecture::kSm100, {max_abs, max_nan, min, min}, full_warp);
    f.w.threads[0].gpr[8] = 0xc0c00000;  // -6
    f.w.threads[8].gpr[8] = 0x7fc00010;
    f.w.threads[31].gpr[8] = 0x40800000;  // 4
    for (auto expected : {0x40c00000u, 0x7fffffffu, 0xc0c00000u}) {
        f.step();
        CHECK(f.w.ur[4] == expected);
    }
    f.w.threads[0].gpr[8] = 0x80000000;
    f.step();
    CHECK(f.w.ur[4] == 0x80000000);
}

}  // namespace

int main() { return semu_test::run_all("semu-collectives"); }
