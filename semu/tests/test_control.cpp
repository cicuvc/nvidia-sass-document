#include "warp_fixture.hpp"

namespace {
using namespace semu;
using namespace semu_test;

TEST(divergent_uniform_lifetimes_and_handoff) {
    // Both paths use the same UR. Lane zero takes the branch, so a
    // lowest-lane scheduler also fails the explicit handoff case.
    constexpr Word128 tid{0x147919, 0xe2a0000002100};               // S2R R20, SR_TID.X
    constexpr Word128 split{0x1400780c, 0x1fda0003f02270};         // ISETP.EQ P0, R20, 0
    constexpr Word128 branch{0x100947, 0xfca0003800000};           // @P0 BRA +64
    constexpr Word128 a{0x123400047882, 0xfca0000000000};          // UMOV UR4, 0x1234
    constexpr Word128 b{0xabcd00047882, 0xfca0000000000};          // UMOV UR4, 0xabcd
    constexpr Word128 read{0x400057c02, 0xfca0008000f00};          // MOV R5, UR4
    constexpr Word128 nop{0x7918, 0xfca0000000000};
    constexpr Word128 yield{0x7946, 0xfca0003800000};
    constexpr Word128 sleep{0x795d, 0xfca0003800000};
    for (auto arch : targets) {
        for (const auto hint : {nop, yield, sleep}) {
            const auto k = program(arch, {tid, split, branch, a, hint, read, exit_word,
                                          b, nop, read, exit_word});
            for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast,
                              ExecutionMode::kMechanism}) {
                RunOptions options;
                options.mode = mode;
                auto r = Interpreter::run_result(k, {{1, 1, 1}, {35, 1, 1}}, options);
                CHECK(!r.fault);
                const auto& warps = r.ctas.at(0).warps;
                CHECK_EQ(warps[0].threads[0].gpr[5], 0xabcdu);
                for (int lane = 1; lane < 32; ++lane)
                    CHECK_EQ(warps[0].threads[lane].gpr[5], hint.lo == nop.lo ? 0x1234u : 0xabcdu);
                for (int lane = 0; lane < 3; ++lane)
                    CHECK_EQ(warps[1].threads[lane].gpr[5], 0x1234u);
            }
        }
    }
}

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

TEST(call_rel_returns_through_register_without_rpc_stack) {
    // MOV R2, 32 / CALL.REL.NOINC +32 / EXIT / NOP / MOV R0, 42 /
    // RET.REL.NODEC R2, -96. The negative displacement cancels next_pc.
    for (auto arch : targets) {
        WarpFixture f(arch, {mov(2, 32), {0x87944, 0xfca0003c00000}, exit_word,
                      exit_word, mov(0, 42), {0xfffffffc02e87950, 0xfca0003c3ffff}});
        auto& t = f.w.threads[0];
        t.rpc = 123;
        f.step(2);
        CHECK(t.pc == 64 && t.call_depth == 0 && t.rpc == 123);
        f.step(2);
        CHECK(t.gpr[0] == 42 && t.pc == 32 && t.call_depth == 0);
        f.step();
        CHECK(t.exited);
    }
}

TEST(call_abs_and_rpc_see_the_launch_text_address) {
    // The register CALL saves its own PC. The callee reads it back using
    // RPCMOV.LO/HI and returns to site + 16.
    for (auto arch : targets) {
        LaunchEnv env;
        env.code_base = 0x336600000000ULL;
        WarpFixture f(arch, {{0x4734e, 0xfca0000000000},      // LEPC R4
                             {0x40c7343, 0xfca0003800000},    // CALL.ABS R4, 48
                             exit_word,
                             {0x67353, 0xfca0000000000},      // RPCMOV R6, Rpc.LO
                             {0x80077353, 0xfca0000000000},   // RPCMOV R7, Rpc.HI
                             {0x6047950, 0xfca0003a00000}},   // RET.ABS R6, 16
                      env);
        auto& t = f.w.threads[0];
        f.step(2);
        CHECK(t.gpr[4] == 0 && t.gpr[5] == 0x3366 && t.pc == 48);
        CHECK(t.rpc == env.code_base + 16 && t.call_depth == 1);
        f.step(3);
        CHECK(t.gpr[6] == 16 && t.gpr[7] == 0x3366);
        CHECK(t.pc == 32 && t.call_depth == 0);
        CHECK(t.rpc == env.code_base + 80);
    }
}

TEST(uniform_indirect_and_gpr_jumps_are_absolute) {
    // tests/asm_construct/test_jmx.py. JMX/U adds the signed byte
    // displacement to the pair, with no contribution from the issuing PC.
    for (auto arch : targets) {
        const Word128 nop{0x7918, 0xfca0000000000};
        WarpFixture f(arch, {nop, {0x473ce, 0xfca0008000000}, {0x4107959, 0xfca000b800000},
                              exit_word, exit_word, {0x4734e, 0xfca0000000000},
                              {0x414794c, 0xfca0003800000}, exit_word,
                              exit_word, exit_word, exit_word});
        f.step(3);
        CHECK(f.w.threads[0].pc == 80 && f.w.ur[4] == 16);
        f.step(2);
        CHECK(f.w.threads[0].pc == 160);
        WarpFixture rel(arch, {{0x4047958, 0xfca000b800000}, exit_word, exit_word, exit_word});
        rel.w.ur[4] = 16;
        rel.step();
        CHECK(rel.w.threads[0].pc == 48);
    }
}

TEST(guard_reduction_and_requested_lane_mask) {
    for (auto arch : targets) {
        LaunchEnv env;
        env.block = {8, 1, 1};
        for (bool any : {false, true}) {
            Word128 branch{0x101040547, any ? 0xfca000b900000ULL : 0xfca000b800000ULL};
            WarpFixture f(arch, {branch, exit_word, exit_word}, env);
            f.w.upred[1] = true;
            f.w.threads[3].pred[0] = true;
            f.step();
            for (int i = 0; i < 8; ++i)
                CHECK(f.w.threads[i].pc == (any ? 32u : 16u));
        }
        for (bool div : {false, true}) {
            Word128 branch{div ? 0x204047947ULL : 0x304047947ULL, 0xfca000b800000};
            for (unsigned requested : {0xffu, 0x1ffu}) {
                WarpFixture f(arch, {branch, exit_word, exit_word}, env);
                f.w.ur[4] = requested;
                f.step();
                CHECK(f.w.threads[4].pc == (div == (requested == 0x1ff) ? 32u : 16u));
            }
        }
        WarpFixture f(arch, {{0x794d, 0xfca0004000000}, exit_word}, env); // EXIT !P0
        f.w.threads[3].pred[0] = true;
        f.step();
        CHECK(f.w.threads[2].exited && !f.w.threads[3].exited);
    }
}

TEST(writable_cta_coordinates_keep_scheduler_identity) {
    const Word128 set_all{0x1400731f, 0xfca000000c000};
    const Word128 set_x{0x1400731f, 0xfca0000000000};
    const Word128 x{0x47919, 0xe0a0000002500};
    const Word128 y{0x57919, 0xe0a0000002600};
    const Word128 z{0x67919, 0xe0a0000002700};
    for (auto arch : targets) {
        WarpFixture f(arch, {set_all, x, y, z, set_x, x, y, z});
        auto& r = f.w.threads[0].gpr;
        r[20] = 0x55;
        r[21] = 0x02030004;
        f.step(4);
        CHECK(r[4] == 0x55 && r[5] == 4 && r[6] == 0x203);
        r[20] = 1234;
        f.step(4);
        CHECK(r[4] == 1234 && r[5] == 4 && r[6] == 0x203);
        CHECK(f.w.cta_id == 0 && f.engine.ctas()[0].cta_id == 0);
    }
}

TEST(scheduling_hints_write_only_participating_rpc) {
    const Word128 sleep{0x640000795d, 0xfca0000000000};  // P0, 100
    const Word128 yield{0x7946, 0xfca0000000000};
    for (auto arch : targets) {
        LaunchEnv env{{1, 1, 1}, {2, 1, 1}};
        env.code_base = 0x8000000000;
        WarpFixture f(arch, {sleep, yield}, env);
        auto& a = f.w.threads[0];
        auto& b = f.w.threads[1];
        a.pred[0] = true;
        f.step();
        CHECK(a.rpc == env.code_base + 16 && b.rpc == 0);
        b.pred[0] = true;
        f.step();
        CHECK(a.rpc == env.code_base + 32 && b.rpc == a.rpc);

        RunOptions options;
        options.mode = ExecutionMode::kMechanism;
        auto k = program(arch, {{0x640000795d, 0xfca0003800000}, exit_word});
        const auto run = Interpreter::run_result(k, env, options);
        CHECK(!run.fault);
        CHECK(run.mechanism.cycles >= 100);
    }
}

TEST(trap_selectors_and_events) {
    for (auto arch : targets) {
        const Word128 pm{0x800007801, 0xfca0003800000};
        const Word128 nano{0x800000795a, 0xfca0003800000};
        const Word128 interrupt{0x40000795c, 0xfca0000400000};
        const Word128 masked{0x140000795c, 0xfca0000300000};
        const Word128 trap{0x40000795c, 0xfca0000300000};
        WarpFixture f(arch, {pm, nano, interrupt, masked, trap});
        f.step(4);
        CHECK(f.w.pm_events == 8);
        StepGroupFrame frame;
        f.engine.step_group(&frame, nullptr, nullptr);
        CHECK(frame.fault && frame.fault->kind() == FaultKind::kIllegalState);
        CHECK(frame.fault && frame.fault->pc() == 64 && frame.fault->active_mask() == 1);
    }
}

TEST(bmov_participants_and_spill_restore) {
    const Word128 arm{0x5000007945, 0xfca0003800000};
    const Word128 spill{0x87355, 0xfca0000100000};
    const Word128 restore{0x800007356, 0xfca0000000000};
    const Word128 move{0x37f55, 0xfca0000100000};
    const Word128 read3{0x3077355, 0xfca0000000000};
    const Word128 sync3{0x37941, 0xfca0003800000};
    for (auto arch : targets) {
        WarpFixture f(arch, {arm, spill, restore, move, read3, sync3, read3, exit_word},
                      {{1, 1, 1}, {17, 1, 1}});
        f.step(2);
        CHECK(f.w.sync_stack.empty());
        CHECK(f.w.threads[1].gpr[8] == 0x1ffff);
        f.step(3);
        CHECK(f.w.sync_stack.size() == 1);
        CHECK(f.w.threads[16].gpr[7] == 0x1ffff);
        f.step(2);
        CHECK(f.w.sync_stack.empty());
        CHECK(f.w.threads[16].gpr[7] == 0);
    }
}

TEST(bmov_masks_before_and_after_exit) {
    const Word128 active{0x1a087355, 0xfca0000000000};
    const Word128 exited{0x18097355, 0xfca0000000000};
    const Word128 atexit{0x1b0a7355, 0xfca0000000000};
    const Word128 exit_if{0x94d, 0xfea0003800000};
    for (auto arch : targets) {
        WarpFixture f(arch, {active, exit_if, active, exited, atexit}, {{1, 1, 1}, {32, 1, 1}});
        for (unsigned i = 0; i < 16; ++i) f.w.threads[i].pred[0] = true;
        f.step(5);
        CHECK(f.w.threads[0].gpr[8] == 0xffffffffu);
        const auto& r = f.w.threads[31].gpr;
        CHECK(r[8] == 0xffff0000u);
        CHECK(r[9] == 0xffffu);
        CHECK(r[10] == 0xffffffffu);
    }
}

TEST(cbu_privileged_writes_and_scheduler_controls) {
    const Word128 enable{0xc1000007951, 0xfca0000000000};
    const Word128 disable{0xc1000007951, 0xfca0000100000};
    const Word128 save{0x81c007356, 0xfca0000000000};  // BMOV OPT_STACK, R8
    const Word128 read{0x1c077355, 0xfca0000000000};
    const Word128 set_trap_pc{0x415007356, 0xfca0000000000};
    const Word128 rtt{0x794f, 0xfc00000000000};
    for (auto arch : targets) {
        for (auto privileged : {rtt, set_trap_pc}) {
            WarpFixture f(arch, {enable, save, read, disable, privileged});
            f.w.threads[0].gpr[8] = 0x5020;
            f.step(4);
            CHECK(f.w.threads[0].gpr[7] == 0x5020);
            StepGroupFrame frame;
            f.engine.step_group(&frame, nullptr, nullptr);
            CHECK(frame.fault && frame.fault->kind() == FaultKind::kInvalidInstruction);
        }
    }
}
}  // namespace

int main() { return semu_test::run_all("semu-control"); }
