#include "warp_fixture.hpp"

namespace {
using namespace semu;
using namespace semu_test;

constexpr Word128 sync_all{0x7b1d, 0xfca0000000000};
constexpr Word128 arrive3{0xc1000000007b1d, 0xfca0000002000};
constexpr Word128 sync3{0xc1000000007b1d, 0xfca0000010000};
constexpr Word128 result{0x8731c, 0xfca0000084000};  // B2R.RESULT R8, P4

void step_warp(WarpFixture& f, unsigned warp) {
    const ScheduleFilter selected = [warp](auto, auto w) { return w == warp; };
    StepGroupFrame step;
    if (!f.engine.step_group(&step, nullptr, nullptr, &selected) || step.fault)
        throw std::runtime_error(step.fault ? step.fault->describe() : "blocked");
}

TEST(barrier_reduction_with_tail_and_phase_reuse) {
    // BAR.RED.POPC P0, BAR.RED.AND !P1 and BAR.RED.OR P2.
    constexpr Word128 popc{0x7b1d, 0xfca0000014000};
    constexpr Word128 both{0x7b1d, 0xfca0004804400};
    constexpr Word128 either{0x7b1d, 0xfca0001004800};
    for (auto arch : targets) {
        WarpFixture f(arch, {popc, result, both, result, either, result, both, result, exit_word},
                      {{1, 1, 1}, {35, 1, 1}});
        auto& warps = f.engine.ctas()[0].warps;
        for (unsigned i = 0; i < 35; ++i) {
            auto& p = warps[i / 32].threads[i % 32].pred;
            p[0] = (i & 1) == 0;
            p[2] = i == 34;
        }
        for (unsigned expected : {18u, UINT32_MAX, UINT32_MAX, 0u}) {
            step_warp(f, 0);
            CHECK(warps[0].waiting_barrier == 0);
            step_warp(f, 1);
            CHECK(warps[0].waiting_barrier == -1);
            step_warp(f, 1);
            step_warp(f, 0);
            for (unsigned i = 0; i < 35; ++i) {
                const auto& t = warps[i / 32].threads[i % 32];
                CHECK(t.gpr[8] == expected && t.pred[4] == (expected != 0));
            }
            if (expected == UINT32_MAX) warps[1].threads[1].pred[1] = true;
        }
    }
}

TEST(bar_arrive_does_not_wait_and_count_excludes_other_warps) {
    for (auto arch : targets) {
        WarpFixture f(arch, {arrive3, mov(4, 42), sync3, exit_word},
                      {{1, 1, 1}, {96, 1, 1}});
        auto& cta = f.engine.ctas()[0];
        for (auto& t : cta.warps[1].threads) t.pc = 32;
        step_warp(f, 0);
        CHECK(f.w.waiting_barrier == -1);
        CHECK(cta.barriers.at(3).arrived.size() == 1);
        step_warp(f, 0);
        CHECK(f.w.threads[0].gpr[4] == 42);
        step_warp(f, 1);
        CHECK(cta.warps[1].waiting_barrier == -1);
        CHECK(cta.barriers.at(3).arrived.empty());
        CHECK(cta.warps[2].threads[0].pc == 0);
    }
}

TEST(barrier_register_forms) {
    const Word128 rr{0x80000731d, 0xfca0000000000};
    const Word128 ir{0x14000080000791d, 0xfca0000000000};
    const Word128 ri{0x100080000751d, 0xfca0000000000};
    for (auto arch : targets) {
        WarpFixture f(arch, {rr, ir, ri, exit_word}, {{1, 1, 1}, {64, 1, 1}});
        auto& cta = f.engine.ctas()[0];
        for (const auto reg : {0x00400005u, 64u, 5u}) {
            for (auto& w : cta.warps)
                for (auto& t : w.threads) t.gpr[8] = reg;
            step_warp(f, 0);
            CHECK(f.w.waiting_barrier == 5);
            CHECK(cta.barriers.at(5).expected == 64);
            step_warp(f, 1);
            CHECK(f.w.waiting_barrier == -1);
        }
    }
}

TEST(nonblocking_results_survive_until_the_warp_itself_writes_again) {
    // RTX 5090, 37 threads. Seed both warp results with 13. W0 reaches
    // the first nonblocking operation before W1's five-lane tail.
    constexpr Word128 seed{0x81000000007b1d, 0xfca0000804000};  // BAR.RED.POPC 2,64,P1
    constexpr Word128 prefix{0xc1000000007b1d, 0xfca0004806000};  // BAR.SCAN 3,64,!P1
    for (const bool scan : {false, true}) {
        WarpFixture f(Architecture::kSm120, {seed, scan ? prefix : arrive3, result, exit_word},
                      {{1, 1, 1}, {37, 1, 1}});
        auto& cta = f.engine.ctas().front();
        for (int lane = 0; lane < 13; ++lane) f.w.threads[lane].pred[1] = true;
        step_warp(f, 0);
        step_warp(f, 1);
        step_warp(f, 0);
        CHECK_EQ(cta.barriers.at(3).visible_word(), scan ? 0x90201301u : 0x80202001u);
        CHECK_EQ(f.w.barrier_result, scan ? 0u : 13u);
        CHECK_EQ(cta.warps[1].barrier_result, 13u);
        step_warp(f, 1);
        CHECK_EQ(cta.barriers.at(3).visible_word(), 0u);
        step_warp(f, 0);
        step_warp(f, 1);
        CHECK_EQ(f.w.threads[0].gpr[8], scan ? 0u : 13u);
        CHECK_EQ(cta.warps[1].threads[4].gpr[8], scan ? 19u : 37u);
    }
}

TEST(unaligned_targets_and_compute_r2b_fault_before_state_changes) {
    for (const auto word : {
             Word128{0xc1040000007b1d, 0xfca0000002000},  // BAR.ARV 3,65
             Word128{0xc17c0000007b1d, 0xfca0000000000},  // BAR.SYNC 3,95
             Word128{0xc000080000791d, 0xfca0000000000},  // BAR.SYNC 3,R8
             Word128{0x70000731e, 0xfca0000000000},       // R2B 0,R7
             Word128{0x70000731e, 0xfca0000008000},       // R2B.WARP 0,R7
             Word128{0x70000f31e, 0xfca0000000000}}) {    // @!PT R2B 0,R7
        WarpFixture f(Architecture::kSm120, {word, exit_word}, {{1, 1, 1}, {128, 1, 1}});
        for (auto& lane : f.w.threads) lane.gpr[8] = 127;
        StepGroupFrame frame;
        f.engine.step_group(&frame, nullptr, nullptr);
        CHECK(frame.fault && frame.fault->kind() == FaultKind::kInvalidInstruction);
        CHECK(f.engine.ctas().front().barriers.empty());
        CHECK_EQ(f.w.waiting_barrier, -1);
    }
}

TEST(nonuniform_barrier_registers_cannot_publish_an_arrival) {
    for (auto arch : targets) {
        auto reject = [&](Word128 word, std::uint32_t common, std::uint32_t last) {
            WarpFixture f(arch, {word, exit_word}, {{1, 1, 1}, {64, 1, 1}});
            for (auto& lane : f.w.threads) lane.gpr[8] = common;
            f.w.threads.back().gpr[8] = last;
            StepGroupFrame frame;
            f.engine.step_group(&frame, nullptr, nullptr);
            CHECK(frame.fault && frame.fault->kind() == FaultKind::kIllegalState);
            CHECK(f.engine.ctas().front().barriers.empty());
            CHECK_EQ(f.w.waiting_barrier, -1);
        };
        reject({0x80000731d, 0xfca0000000000}, 0x00400005u, 0x00200005u);  // packed RR
        reject({0x14000080000791d, 0xfca0000000000}, 64, 32);  // immediate id
        reject({0x100080000751d, 0xfca0000000000}, 5, 6);      // immediate count
    }
}

TEST(implicit_barrier_waits_for_last_live_lane) {
    constexpr Word128 exit_if{0x94d, 0xfea0003800000};  // @P0 EXIT
    for (auto arch : targets) {
        WarpFixture f(arch, {exit_if, sync_all, exit_word}, {{1, 1, 1}, {64, 1, 1}});
        auto& peer = f.engine.ctas()[0].warps[1];
        for (unsigned i = 0; i < 31; ++i) peer.threads[i].pred[0] = true;
        step_warp(f, 1);
        step_warp(f, 0);
        step_warp(f, 0);
        CHECK_EQ(f.w.waiting_barrier, 0);
        CHECK(peer.threads.front().exited && !peer.threads.back().exited);
        step_warp(f, 1);
        CHECK_EQ(f.w.waiting_barrier, -1);
        CHECK(f.w.threads.front().active && peer.threads.back().active);
        CHECK(peer.threads.front().exited && !peer.threads.front().active);
    }
}

TEST(exit_satisfies_implicit_barrier_before_or_after_arrival) {
    for (auto arch : targets) {
        for (unsigned first : {0u, 1u}) {
            WarpFixture f(arch, {sync_all, exit_word}, {{1, 1, 1}, {64, 1, 1}});
            for (auto& t : f.engine.ctas()[0].warps[1].threads) t.pc = 16;
            step_warp(f, first);
            step_warp(f, first ^ 1);
            CHECK(f.w.waiting_barrier == -1);
            CHECK(f.w.threads[0].active);
            step_warp(f, 0);
            CHECK(f.w.threads[0].exited);
        }
    }
}

TEST(implicit_bar_sync_divergent_group_sm100) {
    RunOptions options;
    options.mode = ExecutionMode::kMechanism;
    WarpFixture f(Architecture::kSm100, {sync_all, mov(8, 0), exit_word},
                  {{1, 1, 1}, {2, 1, 1}}, options);
    f.w.threads[1].pc = 16;
    StepGroupFrame frame;
    f.engine.step_group(&frame, nullptr, nullptr);
    CHECK(frame.fault && frame.fault->kind() == FaultKind::kIllegalState);
}

TEST(deadlock_counts_arv_and_sync_even_if_the_sender_has_exited) {
    constexpr Word128 tid{0x7919, 0xe0a0000002100};
    constexpr Word128 warp0{0x200000780c, 0xfca0003f01070};
    constexpr Word128 send{0xc1800000000b1d, 0xfca0000002000};  // @P0 BAR.ARV 3,96
    constexpr Word128 wait{0xc1800000008b1d, 0xfca0000010000};  // @!P0 BAR.SYNC.DEFER_BLOCKING 3,96
    const auto k = program(Architecture::kSm120, {tid, warp0, send, wait, mov(3, 1), result, exit_word});
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast, ExecutionMode::kMechanism}) {
        RunOptions options;
        options.mode = mode;
        const auto r = Interpreter::run_result(k, {{1, 1, 1}, {64, 1, 1}}, options);
        CHECK(r.fault && r.fault->kind() == FaultKind::kBarrierDeadlock);
        if (!r.fault) continue;
        CHECK(r.fault->message().find("2/3 arrival events") != std::string::npos);
        CHECK(r.fault->warp() == 1);
        if (!r.ctas.empty()) {
            const auto& waiter = r.ctas.front().warps[1].threads.front();
            CHECK_EQ(waiter.gpr[3], mode == ExecutionMode::kMechanism ? 1u : 0u);
        }
    }
}

TEST(bar_arrive_release_precedes_only_earlier_stores) {
    constexpr Word128 tid{0x7919, 0xe0a0000002100};
    constexpr Word128 warp0{0x200000780c, 0xfca0003f01070};
    constexpr Word128 lane0{0x780c, 0xfca0003f22270};
    constexpr Word128 store{0x1001388, 0xfca0000000800};  // @P1 STS [R1], R0
    constexpr Word128 load{0x1028984, 0xfca0000000800};  // @!P0 LDS R2, [R1]
    constexpr Word128 signal{0xc1000000000b1d, 0xfca0000002000};  // @P0 ARV
    constexpr Word128 wait{0xc1000000008b1d, 0xfca0000000000};   // @!P0 SYNC
    for (auto arch : targets) {
        for (bool late : {false, true}) {
            auto k = program(arch, {tid, warp0, lane0, late ? signal : store,
                                    late ? store : signal, wait, load, exit_word});
            RunOptions options;
            options.model.race = RaceMode::kReport;
            options.memory.shared_size = 32;
            auto out = Interpreter::run_result(k, {{1, 1, 1}, {64, 1, 1}}, options);
            CHECK(!out.fault);
            CHECK(out.race_reports.empty() == !late);
        }
    }
}

}  // namespace

int main() { return semu_test::run_all("semu-barrier"); }
