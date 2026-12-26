#include "warp_fixture.hpp"

namespace {
using namespace semu;
using namespace semu_test;

TEST(voteu_drives_uniform_branch) {
    const Word128 vote{0x27886, 0xfca0003800100};  // VOTEU.ANY UR2, UP0, PT
    const Word128 branch{0x100047547, 0xfca000b800000};  // BRA.U UP0, +0x10
    for (auto arch : targets) {
        WarpFixture f(arch, {vote, branch, mov(0, 5), exit_word}, {{1, 1, 1}, {17, 1, 1}});
        f.step();
        CHECK(f.w.upred[0]);
        CHECK(f.w.ur[2] == 0x1ffff);
        f.step();
        CHECK(f.w.threads[0].pc == 48);
        WarpFixture skip(arch, {branch, mov(0, 5), exit_word});
        skip.step(2);
        CHECK(skip.w.threads[0].gpr[0] == 5);
    }
}

TEST(special_register_layout) {
    auto sr = [](unsigned dest, std::uint64_t reg) -> Word128 {
        return {0x7919 | (std::uint64_t{dest} << 16), 0xe0a0000000000 | reg << 8};
    };
    // sm120, a single (4,4,2) CTA. Lane 31 has coordinates (3,3,1).
    for (auto arch : targets) {
        WarpFixture f(arch, {sr(0, 32), sr(1, 40), sr(2, 56), sr(3, 57),
                             sr(4, 58), sr(5, 59), sr(6, 60), sr(7, 55),
                             {0x47805, 0xfca000001ff00}}, {{1, 1, 1}, {4, 4, 2}});
        f.step(8);
        auto& lane = f.w.threads[31].gpr;
        CHECK(lane[0] == 0x04030003 && lane[1] == 32);
        CHECK(lane[2] == 0x80000000 && lane[3] == 0x7fffffff);
        CHECK(lane[4] == 0xffffffff && lane[5] == 0 && lane[6] == 0x80000000);
        CHECK(lane[7] == 0xfff9c0);
        CHECK(f.w.threads[6].gpr[4] == 0x7f && f.w.threads[6].gpr[5] == 0xffffff80);
        f.step();
        for (const auto& t : f.w.threads)
            CHECK(t.gpr[4] == 0 && t.gpr[5] == 0);
    }
}

TEST(warp_barrier_waits_for_late_lanes) {
    for (auto arch : targets) {
        WarpFixture f(arch, {mov(3, 42), {0x7948, 0xfca0003800000}, exit_word},
                      {{1, 1, 1}, {2, 1, 1}});
        // Lane 0 is already at WARPSYNC. Keep lane 1 parked until the
        // first arrival has explicitly suspended lane 0.
        f.w.threads[0].pc = 16;
        f.w.threads[1].active = false;
        f.step();
        CHECK(!f.w.threads[0].active);
        f.w.threads[1].active = true;
        f.step(2);
        CHECK(f.w.threads[0].active && f.w.threads[1].active);
        CHECK(f.w.threads[0].pc == 32 && f.w.threads[1].pc == 32);
        CHECK(f.w.sync_stack.empty());
    }
}
}  // namespace

int main() { return semu_test::run_all("semu-control"); }
