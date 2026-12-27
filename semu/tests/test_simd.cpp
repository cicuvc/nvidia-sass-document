#include <bit>
#include <cmath>
#include <cstring>
#include <random>

#include "../src/interpreter/fast/internal.hpp"
#include "simd_polling.hpp"
#include "simd_test.hpp"

namespace {

using namespace semu;
namespace fx = semu_test::simd;
using fx::backends;
using fx::check_issues;

TEST(masked_aliases_tails_and_workers) {
    const auto k = fx::kernel({
        fx::tid, fx::lt13,
        fx::one, fx::half, fx::two, fx::from_tid,
        fx::pred_fma, fx::pred_add,
        {0x0000000302017220, 0x000fca0000400000}, // FMUL R1, R2, R3
        {0x0000000301047221, 0x000fca0000000000}, // FADD R4, R1, R3
        {0x0000000201037208, 0x000fca0004000000}, // FSEL R3, R1, R2, !P0
        fx::mad, fx::stop});
    for (unsigned threads : {1u, 13u, 17u, 31u, 32u, 33u, 63u, 64u}) {
        LaunchEnv env;
        env.grid[0] = 3;
        env.block[0] = threads;
        const auto scalar = Interpreter::run_result(k, env, fx::options(FastBackend::kScalar));
        CHECK(!scalar.fault);
        for (auto backend : backends) {
            auto opts = fx::options(backend);
            opts.worker_count = 2;
            const auto actual = Interpreter::run_result(k, env, opts);
            CHECK(!actual.fault);
            CHECK(fx::same_state(scalar, actual));
            const auto warps = 3 * ((threads + 31) / 32);
            check_issues(actual.fast_stats, backend, 11 * warps, warps);
            if (actual.fault || actual.ctas.empty()) continue;
            for (unsigned i = 0; i < threads; ++i) {
                const auto& t = actual.ctas[0].warps[i / 32].threads[i % 32];
                CHECK_EQ(t.gpr[1], std::bit_cast<unsigned>(i < 13 ? 1.25f : 1.0f));
                CHECK_EQ(t.gpr[3], std::bit_cast<unsigned>(i < 13 ? 0.5f : 1.0f));
                const auto r4 = std::bit_cast<unsigned>(i < 13 ? 3.75f : 3.0f);
                CHECK_EQ(t.gpr[4], i * r4 + t.gpr[3]);
            }
        }
    }
}

TEST(divergence_limit_and_partial_write) {
    const auto k = fx::kernel({
        {0x0000000400057c02, 0x000fca0008000f00}, // MOV R5, UR4
        fx::pred_add, fx::pred_fma,
        {0x000000000004f202, 0x000fca0000000f00}, // @!PT MOV R4, R0
        fx::stop});
    for (auto backend : backends) {
        const auto program = fast::Program::build(k, fx::options(backend));
        CHECK(program != nullptr);
        if (!program) continue;
        WarpState warp;
        FastExecutionStats stats;
        constexpr unsigned mask = 0xd003fca5u;
        warp.ur[4] = 0x81230123u;
        for (unsigned i = 0; i < 32; ++i) {
            auto& lane = warp.threads[i];
            lane.pred[0] = i % 3 == 0;
            lane.gpr[1] = 0x3f800000;
            lane.gpr[2] = 0x40000000;
            lane.gpr[3] = 0x3f000000;
            lane.gpr[4] = 0xffffffffu;
            if (!(mask & (1u << i))) lane.pc = 16; // divergent sibling
        }
        CHECK_EQ(program->execute(warp, 0, mask, 100, stats), 0u);
        for (auto& lane : warp.threads) lane.active = lane.pc == 0;
        CHECK_EQ(program->execute(warp, 0, mask, 3, stats), 0u);
        CHECK_EQ(program->execute(warp, 1, mask, 100, stats), 0u);
        CHECK_EQ(program->execute(warp, 64, mask, 100, stats), 0u);
        CHECK_EQ(program->execute(warp, 0, mask, 4, stats), 4u);
        check_issues(stats, backend, 4u);
        for (unsigned i = 0; i < 32; ++i) {
            const auto& lane = warp.threads[i];
            const bool live = mask & (1u << i);
            CHECK_EQ(lane.pc, live ? 64u : 16u);
            CHECK_EQ(lane.gpr[5], live ? warp.ur[4] : 0u);
            CHECK_EQ(lane.gpr[3], live && lane.pred[0] ? 0x40200000u : 0x3f000000u);
            CHECK_EQ(lane.gpr[4], live && !lane.pred[0] ? 0u : 0xffffffffu);
        }
    }
}

TEST(skip_only_wholly_disabled_exit_and_branch_guards) {
    const auto k = fx::kernel({
        {0x000000000000094d, 0x000fca0003800000}, // @P0 EXIT
        {0x0000000000049947, 0x000fca0003800000}, // @!P1 BRA +16
        fx::add, fx::stop});
    const auto plan = fast::Program::build(k, fx::options(FastBackend::kSimd));
    CHECK(plan != nullptr);
    if (!plan) return;
    WarpState w;
    FastExecutionStats stats;
    constexpr unsigned mask = 0x000000ffu;
    for (unsigned i = 0; i < 32; ++i) {
        auto& t = w.threads[i];
        t.active = i < 8;
        t.pred[0] = !t.active;
        t.pred[1] = t.active;
    }
    w.threads[7].pred[0] = true;
    CHECK_EQ(plan->execute(w, 0, mask, 3, stats), 0u);
    w.threads[7].pred[0] = false;
    CHECK_EQ(plan->execute(w, 0, mask, 1, stats), 1u);
    w.threads[7].pred[1] = false;
    CHECK_EQ(plan->execute(w, 16, mask, 2, stats), 0u);
    w.threads[7].pred[1] = true;
    CHECK_EQ(plan->execute(w, 16, mask, 2, stats), 2u);
    CHECK_EQ(stats.simd_instructions, 1u);
    for (unsigned i = 0; i < 32; ++i) {
        CHECK_EQ(w.threads[i].pc, i < 8 ? 48u : 0u);
        CHECK_EQ(w.threads[i].gpr[4], i < 8 ? 1u : 0u);
        CHECK(!w.threads[i].exited);
    }
}

TEST(register_loops_keep_predicates_and_divergent_pcs) {
    // @P0 FFMA, IADD3 R4 += 1, ISETP.LT P0,R4,3, @P0 BRA -64.
    // P0 written by the compare is consumed again on the next iteration.
    const auto k = fx::kernel({fx::pred_fma, fx::add,
        {0x000000030400780c, 0x000fca0003f01270},
        {0xfffffffc00f00947, 0x000fca000383ffff}, fx::stop});
    for (auto backend : backends) {
        const auto plan = fast::Program::build(k, fx::options(backend));
        CHECK(plan != nullptr);
        if (!plan) continue;
        WarpState w;
        FastExecutionStats stats;
        for (auto& t : w.threads) {
            t.gpr[1] = 0x3f800000;
            t.gpr[2] = 0x3f800000;
        }
        CHECK_EQ(plan->execute(w, 0, ~0u, 3, stats), 0u);
        CHECK_EQ(plan->execute(w, 0, ~0u, 11, stats), 8u);
        CHECK_EQ(w.threads[0].gpr[3], 0x3f800000u);
        CHECK_EQ(w.threads[0].pc, 0u);
        CHECK(w.threads[0].pred[0]);
        CHECK_EQ(plan->execute(w, 0, ~0u, 100, stats), 4u);
        CHECK_EQ(w.threads[31].gpr[3], 0x40000000u);
        CHECK_EQ(w.threads[31].pc, 64u);
        CHECK(!w.threads[31].pred[0]);
        CHECK_EQ(stats.fast_fp_ops, 64u);
        check_issues(stats, backend, 9);

        // Split immediately when a strict subset has finished the loop.
        WarpState split;
        split.threads[31].gpr[4] = 2;
        CHECK_EQ(plan->execute(split, 0, ~0u, 100, stats), 4u);
        CHECK_EQ(split.threads[31].pc, 64u);
        CHECK_EQ(split.threads[0].pc, 0u);
        CHECK(!split.threads[31].pred[0] && split.threads[0].pred[0]);
        CHECK_EQ(plan->execute(split, 0, 0x7fffffffu, 100, stats), 0u);
    }
}

TEST(snapshot_checks_warpgroup_tmem_and_retained_matrices) {
    InterpreterResult a, b;
    auto& x = a.ctas.emplace_back();
    auto& y = b.ctas.emplace_back();
    CHECK(fx::same_state(a, b));
    x.matrix = std::make_shared<MatrixState>();
    CHECK(!fx::same_state(a, b));
    y.matrix = std::make_shared<MatrixState>();
    x.matrix->groups[2].pending[1] = 1;
    CHECK(!fx::same_state(a, b));
    y.matrix->groups = x.matrix->groups;
    CHECK(fx::same_state(a, b));
    x.matrix->memory().words.back() = 42;
    CHECK(!fx::same_state(a, b));
    y.matrix->memory().words.back() = 41;
    CHECK(!fx::same_state(a, b));
    y.matrix->memory().words.back() = 42;
    x.matrix->collectors[5].resize(2, 3);
    CHECK(!fx::same_state(a, b));
    y.matrix->collectors[5].resize(2, 3);
    CHECK(fx::same_state(a, b));
    y.matrix->collectors[5](1, 2) = 1;
    CHECK(!fx::same_state(a, b));
}

TEST(allow_polling_requires_matching_trywait_backedges) {
    // SYNCS.PHASECHK.TRYWAIT P0, [R6], R8; @!P0 BRA -32
    constexpr Word128 poll{0x00000008060075a7, 0x004e6200080011ff};
    constexpr Word128 jump{0xfffffffc00f88947, 0x000fea000383ffff};
    using Counts = std::map<std::uint64_t, std::uint64_t>;
    const Counts reference{{0, 3}, {16, 3}, {32, 3}};
    const Counts observed{{0, 30}, {16, 30}, {32, 3}};
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({poll, jump, fx::stop}, arch);
        auto diff = fx::polling_differences(k, reference, observed);
        CHECK(diff && diff->size() == 1);
        if (diff && !diff->empty()) {
            CHECK_EQ(diff->front().pc, 0u);
            CHECK_EQ(diff->front().scalar_visits, 3u);
            CHECK_EQ(diff->front().visits, 30u);
        }
        for (auto wrong : {Counts{{0, 30}, {16, 29}, {32, 3}}, // unequal visits
                           Counts{{0, 30}, {16, 30}, {32, 4}}, // extra EXIT
                           Counts{{0, 30}, {16, 30}}, // skipped PC
                           Counts{{0, 30}, {16, 30}, {48, 3}}}) // changed target
            CHECK(!fx::polling_differences(k, reference, wrong));
        for (auto other : {Word128{jump.lo ^ 0x1000, jump.hi}, // @!P1
                           Word128{jump.lo ^ 0x8000, jump.hi}, // @P0
                           Word128{jump.lo ^ 0x40000, jump.hi}, // different offset
                           fx::pred_add}) {
            const auto invalid = fx::kernel({poll, other, fx::stop}, arch);
            CHECK(!fx::polling_differences(invalid, reference, observed));
        }
        const auto once = fx::kernel({{poll.lo, poll.hi ^ 0x100}, jump, fx::stop}, arch);
        CHECK(!fx::polling_differences(once, reference, observed));
    }
}

TEST(parallel_hotspots_expand_guarded_spans_and_merge_partial_warps) {
    const auto k = fx::kernel({
        fx::tid, fx::one,
        {0x000000000000094d, 0x000fca0003800000}, // @P0 EXIT disabled
        {0x0000000000007918, 0x000fca0000000000}, // NOP
        fx::half, fx::fma, fx::stop});
    LaunchEnv env;
    env.block[0] = 33;
    env.grid[0] = 7;
    auto opts = fx::options(FastBackend::kScalar);
    opts.collect_hotspots = true;
    opts.worker_count = 3;
    const auto scalar = Interpreter::run_result(k, env, opts);
    CHECK(!scalar.fault);
    CHECK_EQ(scalar.pc_hotspots.size(), k.predecoded.size());
    for (const auto& entry : scalar.pc_hotspots) CHECK_EQ(entry.second, 14u);
    for (auto backend : backends) {
        opts.fast_backend = backend;
        const auto result = Interpreter::run_result(k, env, opts);
        CHECK(!result.fault && fx::same_state(scalar, result));
        CHECK(scalar.pc_hotspots == result.pc_hotspots);
        CHECK_EQ(result.fast_stats.simd_instructions + result.fast_stats.jit_instructions,
                 14u * 4u);
    }
}

TEST(nvcc_uniform_counter_loops) {
    // Inner loops emitted by nvcc in bench_simd.py --loop. Hopper
    // compares the counter against R0, Blackwell tests UR4 against URZ.
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const bool hopper = arch == Architecture::kSm90;
        const std::vector<Word128> words = hopper ? std::vector<Word128>{
            {0x0000000300007802, 0x000fca0000000f00}, // MOV R0,3
            fx::half,
            {0x0000000104047890, 0x000fe2000fffe03f}, // UIADD3 UR4,UR4,1,URZ
            {0xbf80000007077823, 0x020fca0000000002}, // FFMA R7,R7,-1,R2
            {0x0000000400007c0c, 0x000fda000bf03270}, // ISETP.LE P0,R0,UR4
            {0xfffffffc00f08947, 0x001fea000383ffff}, // @!P0 BRA -64
            fx::stop,
        } : std::vector<Word128>{
            {0xfffffffd00047882, 0x000fca0000000000}, // UMOV UR4,-3
            fx::half,
            {0x0000000104047890, 0x000fe2000fffe0ff}, // UIADD3 UR4,UR4,1,URZ
            {0x8000000902097221, 0x020fc60000000000}, // FADD R9,R2,-R9
            {0x000000ff0400728c, 0x000fd2000bf05270}, // UISETP.NE UP0,UR4,URZ
            {0xfffffffd00f07547, 0x001fea000b83ffff}, // BRA.U UP0,-64
            fx::stop,
        };
        const auto k = fx::kernel(words, arch);
        LaunchEnv env;
        env.block[0] = 17;
        const auto scalar = Interpreter::run_result(k, env, fx::options(FastBackend::kScalar));
        CHECK(!scalar.fault);
        for (auto backend : backends) {
            auto opts = fx::options(backend);
            const auto plan = fast::Program::build(k, opts);
            CHECK(plan != nullptr);
            if (!plan) continue;
            WarpState w;
            FastExecutionStats stats;
            for (auto& t : w.threads) t.gpr[0] = 3;
            if (!hopper) w.ur[4] = 0xfffffffdu;
            CHECK_EQ(plan->execute(w, 32, ~0u, 100, stats), 12u);
            CHECK_EQ(w.threads[0].pc, 96u);
            CHECK_EQ(w.ur[4], hopper ? 3u : 0u);
            check_issues(stats, backend, hopper ? 6 : 3);
            const auto result = Interpreter::run_result(k, env, opts);
            CHECK(!result.fault);
            CHECK(fx::same_state(scalar, result));
            CHECK_EQ(result.dynamic_instructions, 15u);
            CHECK(result.pc_hotspots.empty());
            opts.collect_hotspots = true;
            const auto profile = Interpreter::run_result(k, env, opts);
            CHECK(!profile.fault && fx::same_state(result, profile));
            CHECK_EQ(profile.fast_stats.simd_instructions, result.fast_stats.simd_instructions);
            CHECK_EQ(profile.fast_stats.jit_instructions, result.fast_stats.jit_instructions);
            CHECK_EQ(profile.pc_hotspots.size(), words.size());
            for (auto [pc, count] : profile.pc_hotspots)
                CHECK_EQ(count, pc >= 32 && pc < 96 ? 3u : 1u);
            // The scheduler can hit the limit in the middle of an iteration.
            for (unsigned budget : {3u, 6u, 8u, 12u, 13u}) {
                opts.instruction_limit = budget;
                auto ref_opts = opts;
                ref_opts.fast_backend = FastBackend::kScalar;
                const auto expected = Interpreter::run_result(k, env, ref_opts);
                const auto actual = Interpreter::run_result(k, env, opts);
                CHECK(actual.limit_reached);
                CHECK(fx::same_state(expected, actual));
                CHECK(expected.pc_hotspots == actual.pc_hotspots);
            }
        }
    }
}

TEST(uniform_dsmem_rank_uses_actual_cluster_topology) {
    const auto k = fx::kernel({{0x00000000000579c3, 0x000ee20000008800}, fx::stop});
    LaunchEnv env;
    env.grid[0] = 4;
    const auto opts = fx::options(FastBackend::kSimd);
    const auto plan = fast::Program::build(k, opts);
    CHECK(plan != nullptr);
    if (!plan) return;
    for (unsigned count : {1u, 2u}) {
        env.cluster[0] = count;
        WarpState w;
        CtaState cta;
        w.ur[5] = 42;
        FastExecutionStats stats;
        const auto issued = plan->execute(w, 0, ~0u, 1, stats, nullptr, &env, &cta);
        CHECK_EQ(issued, count == 1 ? 1u : 0u);
        CHECK_EQ(w.ur[5], count == 1 ? 0u : 42u);
        const auto result = Interpreter::run_result(k, env, opts);
        CHECK(!result.fault);
        CHECK_EQ(result.ctas.size(), 4u);
        for (const auto& state : result.ctas)
            CHECK_EQ(state.warps[0].ur[5], state.cta_id % count);
    }
}

TEST(uniform_issues_preserve_scheduling_turns_around_mbarriers) {
    const auto k = fx::kernel({fx::one,
        {0x00000042000c7882, 0x000fca0000000000}, // UMOV UR12, 0x42
        {0x00000000000579c3, 0x000ee20000008800}, // S2UR UR5,SR_CgaCtaId
        fx::half, fx::stop});
    const auto plan = fast::Program::build(k, fx::options(FastBackend::kSimd));
    CHECK(plan != nullptr);
    if (!plan) return;
    LaunchEnv env;
    CtaState cta;
    FastExecutionStats stats;
    WarpState regular;
    CHECK_EQ(plan->execute(regular, 0, ~0u, 4, stats, nullptr, &env, &cta), 4u);
    cta.mbarriers[0].initialized = true;
    WarpState interleaved;
    for (unsigned i = 0; i < 4; ++i) {
        CHECK_EQ(plan->execute(interleaved, i * 16, ~0u, 4, stats, nullptr, &env, &cta), 1u);
        CHECK_EQ(interleaved.threads[0].pc, (i + 1) * 16);
    }
    CHECK(regular.ur == interleaved.ur);
    CHECK(regular.threads[0].gpr == interleaved.threads[0].gpr);
}

TEST(polling_comparison_requires_identical_terminal_state) {
    const auto k = fx::kernel({fx::stop});
    auto ref = Interpreter::run_result(k, {}, fx::options(FastBackend::kScalar));
    auto& cta = ref.ctas.at(0);
    cta.mbarriers[8].initialized = true;
    cta.barriers[0].arrived.emplace_back();
    cta.open_group(1).copies.emplace_back();

    auto attempt = ref;
    ++attempt.dynamic_instructions;
    CHECK(fx::same_architectural_state(ref, attempt));
    CHECK(!fx::same_state(ref, attempt));
    auto& other = attempt.ctas.at(0);
    auto changed = [&](auto& field) {
        const auto original = field;
        field = !original;
        CHECK(!fx::same_architectural_state(ref, attempt));
        field = original;
        CHECK(fx::same_architectural_state(ref, attempt));
    };
    changed(other.shared.at(0));
    changed(other.mbarriers[8].pending_tx);
    changed(other.mbarriers[8].corrupted);
    changed(other.barriers[0].arrived[0].blocking);
    changed(other.barriers[0].accumulator);
    changed(other.open_group(1).copies[0].lane);
    changed(other.warps[0].done);
    changed(other.warps[0].cluster_barrier.waiting);
    changed(other.warps[0].threads[0].exited);
    changed(attempt.limit_reached);
}

TEST(uniform_loop_inputs_and_batch_bound) {
    const auto k = fx::kernel({
        {0x0000000104047890, 0x000fca000fffe0ff}, // UIADD3 UR4,UR4,1,URZ
        {0x0000000400057c02, 0x000fca0008000f00}, // MOV R5,UR4
        {0x000000030400788c, 0x000fca000bf02270}, // UISETP.EQ UP0,UR4,3
        {0xfffffffd08f07547, 0x000fca000b83ffff}, // BRA.U !UP0,-64
        fx::stop});
    for (auto backend : backends) {
        const auto plan = fast::Program::build(k, fx::options(backend));
        CHECK(plan != nullptr);
        if (!plan) continue;
        WarpState w;
        FastExecutionStats stats;
        w.ur[4] = 0xffffffc0u;
        CHECK_EQ(plan->execute(w, 0, ~0u, 500, stats), 256u);
        CHECK_EQ(w.ur[4], 0u);
        CHECK(!w.upred[0]);
        CHECK_EQ(w.threads[0].pc, 0u);
        CHECK_EQ(plan->execute(w, 0, ~0u, 500, stats), 12u);
        CHECK_EQ(w.ur[4], 3u);
        CHECK(w.upred[0]);
        CHECK_EQ(w.threads[0].gpr[5], 3u);
        CHECK_EQ(w.threads[31].pc, 64u);
    }
}

TEST(repeated_alu_stops_before_a_partial_block_and_replays_late_overflow) {
    const Word128 twice{0x0000000200000220, 0x000fca0000400000};  // @P0 FMUL R0,R0,R2
    for (auto backend : backends) {
        auto opts = fx::options(backend);
        opts.fast_fp_fallback = FastFpFallback::kExceptional;
        const auto k = fx::kernel(std::vector<Word128>(64, twice));
        auto plan = fast::Program::build(k, opts);
        CHECK(plan != nullptr);
        if (!plan) continue;
        for (bool overflow : {false, true}) {
            WarpState w;
            FastExecutionStats stats;
            for (unsigned i = 0; i < 32; ++i) {
                auto& t = w.threads[i];
                t.pred[0] = !(i & 1);
                t.gpr[0] = (i & 1) ? 0xff812345u : overflow && i == 30 ? 0x7e800000u : 0x3f800000u;
                t.gpr[2] = 0x40000000u;
            }
            CHECK_EQ(plan->execute(w, 0, ~0u, 63, stats), 0u);
            CHECK_EQ(plan->execute(w, 0, ~0u, 64, stats), 64u);
            check_issues(stats, overflow ? FastBackend::kSimd : backend, 64);
            // Lane 30 starts at 2^126. Iteration 2 overflows and every
            // subsequent operation observes infinity. Earlier iterations
            // must not be committed twice on checked replay.
            CHECK_EQ(stats.precise_fallback_ops, overflow ? 63u : 0u);
            CHECK_EQ(stats.fast_fp_ops, overflow ? 961u : 1024u);
            for (unsigned i = 0; i < 32; ++i) {
                CHECK_EQ(w.threads[i].pc, 64u * 16);
                CHECK_EQ(w.threads[i].gpr[0],
                         (i & 1) ? 0xff812345u : overflow && i == 30 ? 0x7f800000u : 0x5f800000u);
            }
        }
    }
}

TEST(rolled_uniform_loop_preserves_rmw_masks_with_a_short_final_batch) {
    const auto k = fx::kernel({
        {0x0000000104047890, 0x000fca000fffe0ff}, // UIADD3 UR4,UR4,1,URZ
        fx::pred_fma, fx::pred_add,
        {0x000000ff0400728c, 0x000fd2000bf05270}, // UISETP.NE UP0,UR4,URZ
        {0xfffffffd00ec7547, 0x000fca000b83ffff}, // BRA.U UP0,-80
        fx::stop});
    for (auto backend : backends) {
        auto plan = fast::Program::build(k, fx::options(backend));
        CHECK(plan != nullptr);
        if (!plan) continue;
        WarpState w;
        FastExecutionStats stats;
        w.ur[4] = 0u - 67;
        for (unsigned i = 0; i < 32; ++i) {
            auto& t = w.threads[i];
            t.pred[0] = i & 1;
            t.gpr[1] = t.gpr[2] = 0x3f800000;
            t.gpr[4] = 100;
        }
        CHECK_EQ(plan->execute(w, 0, ~0u, 512, stats), 320u);
        CHECK_EQ(w.ur[4], 0u - 3);
        CHECK_EQ(w.threads[0].pc, 0u);
        CHECK_EQ(plan->execute(w, 0, ~0u, 12, stats), 10u);
        CHECK_EQ(w.ur[4], 0u - 1);
        CHECK_EQ(plan->execute(w, 0, ~0u, 5, stats), 5u);
        CHECK_EQ(w.ur[4], 0u);
        CHECK(!w.upred[0]);
        check_issues(stats, backend, 134);
        CHECK_EQ(stats.fast_fp_ops, 67u * 16);
        for (unsigned i = 0; i < 32; ++i) {
            const auto& t = w.threads[i];
            CHECK_EQ(t.pc, 80u);
            CHECK_EQ(t.gpr[3], (i & 1) ? std::bit_cast<unsigned>(67.f) : 0u);
            CHECK_EQ(t.gpr[4], (i & 1) ? 100u : 167u);
        }
    }
}

TEST(unrolled_loop_control_respects_data_dependencies) {
    constexpr Word128 increment{0x0000000104047890, 0x000fca000fffe0ff};
    constexpr Word128 uniform_ne{0x000000030400788c, 0x000fca000bf05270};
    constexpr Word128 uniform_bra{0xfffffffd00ec7547, 0x000fca000b83ffff};
    constexpr Word128 read_counter{0x0000000400057c02, 0x000fca0008000f00};
    constexpr Word128 lane_lt{0x000000030400780c, 0x000fca0003f01270};
    constexpr Word128 lane_bra{0xfffffffc00ec0947, 0x000fca000383ffff};
    for (auto backend : backends) {
        auto run = [&](std::vector<Word128> loop, bool folded) {
            const auto k = fx::kernel(loop);
            const auto plan = fast::Program::build(k, fx::options(backend));
            WarpState warp;
            FastExecutionStats stats;
            for (auto& t : warp.threads) t.gpr[1] = t.gpr[2] = 0x3f800000;
            const auto issued = plan ? plan->execute(warp, 0, ~0u, 20, stats) : 0u;
            if (folded) {
                CHECK_EQ(issued, 15u);
                CHECK_EQ(warp.threads[0].gpr[3], std::bit_cast<unsigned>(6.f));
            } else {
                CHECK(issued < 5u);
            }
            loop.push_back(fx::stop);
            const auto full = fx::kernel(loop);
            auto reference = Interpreter::run_result(full, {}, fx::options(FastBackend::kScalar));
            auto result = Interpreter::run_result(full, {}, fx::options(backend));
            CHECK(!reference.fault && !result.fault);
            CHECK(fx::same_state(reference, result));
        };
        run({fx::fma, increment, uniform_ne, fx::fma, uniform_bra}, true);
        run({fx::fma, fx::add, lane_lt, fx::fma, lane_bra}, true);
        run({read_counter, increment, uniform_ne, fx::fma, uniform_bra}, false);
        run({fx::fma, fx::add, lane_lt, fx::pred_fma, lane_bra}, false);
        run({fx::fma, fx::add, lane_lt, fx::add, lane_bra}, false);
    }
}

TEST(exceptional_inputs_results_and_modifiers) {
    const auto k = fx::kernel({
        fx::tid, fx::lt13, fx::one, fx::half, fx::two,
        {0x7fc0000100030802, 0x000fca0000000f00}, // @P0 MOV R3, NaN
        fx::fma, // fallback for lanes 0..12 only
        {0x7f7fffff00027802, 0x000fca0000000f00}, // MOV R2, FLT_MAX
        fx::two,
        {0x0000000302017220, 0x000fca0000400000}, // FMUL R1,R2,R3 overflows
        fx::one, fx::half,
        {0x0000000201037223, 0x000fca0000004003}, // FFMA.RM R3, R1, R2, R3
        fx::stop});
    LaunchEnv env;
    env.block[0] = 32;
    for (auto policy : {FastFpFallback::kNone, FastFpFallback::kStrictModifiers,
                        FastFpFallback::kExceptional}) {
        auto opts = fx::options(FastBackend::kScalar);
        opts.fast_fp_fallback = policy;
        const auto expected = Interpreter::run_result(k, env, opts);
        CHECK(!expected.fault);
        for (auto backend : backends) {
            opts.fast_backend = backend;
            auto actual = Interpreter::run_result(k, env, opts);
            CHECK(!actual.fault);
            CHECK(fx::same_state(expected, actual));
            const auto& stats = actual.fast_stats;
            const bool exceptional = policy == FastFpFallback::kExceptional;
            const bool relaxed = policy == FastFpFallback::kNone;
            CHECK_EQ(stats.precise_fallback_ops, relaxed ? 0u : (exceptional ? 77u : 32u));
            CHECK_EQ(stats.fast_fp_ops + stats.precise_fallback_ops, 96u);
            CHECK_EQ(stats.ignored_modifier_ops, relaxed ? 32u : 0u);
            // ISETP and the guard that consumes it are in the same block.
            // A speculative failure replays all its ops from the old masks.
            check_issues(stats, exceptional ? FastBackend::kSimd : backend,
                         relaxed ? 12u : 11u, 1u);
        }
    }
}

TEST(exceptional_guard_aliases_replay_only_once) {
    // P0 ^= (R6 != R7), @P0 MOV R3, NaN, FMA, @P0 FMA. If a failed
    // speculative attempt writes P0 before replay, the second XOR hides
    // the NaNs and flips both the FP counters and the surviving flags.
    const auto k = fx::kernel({{0x000000070600720c, 0x000fca0000705a70},
                               {0x7fc0000100030802, 0x000fca0000000f00},
                               fx::fma, fx::pred_fma});
    for (auto backend : backends) {
        auto opts = fx::options(backend);
        opts.fast_fp_fallback = FastFpFallback::kExceptional;
        auto plan = fast::Program::build(k, opts);
        CHECK(plan != nullptr);
        if (!plan) continue;
        WarpState warp;
        for (unsigned lane = 0; lane < 32; ++lane) {
            auto& t = warp.threads[lane];
            t.pred[0] = lane & 1;
            t.gpr[1] = t.gpr[2] = 0x3f800000;
            t.gpr[6] = lane & 2;
        }
        FastExecutionStats stats;
        CHECK_EQ(plan->execute(warp, 0, ~0u, 4, stats), 4u);
        CHECK_EQ(stats.fast_fp_ops, 16u);
        CHECK_EQ(stats.precise_fallback_ops, 32u);
        CHECK_EQ(stats.simd_instructions, 4u);
        for (unsigned lane = 0; lane < 32; ++lane) {
            const auto& t = warp.threads[lane];
            const bool enabled = (lane & 3) == 1 || (lane & 3) == 2;
            CHECK_EQ(t.pred[0], enabled);
            CHECK_EQ(std::isnan(std::bit_cast<float>(t.gpr[3])), enabled);
        }
    }
}

TEST(float_modifiers_and_constant_sources) {
    const auto k = fx::kernel({
        fx::one, fx::half, fx::two,
        {0x0000000301047221, 0x000fca0000000100}, // FADD R4,-R1,R3
        {0x4000000201037223, 0x000fca0000002103}, // FFMA.SAT R3,-R1,|R2|,R3
        {0x4000000001047421, 0x000fca0000000000}, // FADD R4,R1,2.0
        fx::stop});
    for (auto backend : backends) {
        auto r = Interpreter::run_result(k, {}, fx::options(backend));
        CHECK(!r.fault);
        check_issues(r.fast_stats, backend, 6);
        if (r.fault || r.ctas.empty()) continue;
        const auto& lane = r.ctas[0].warps[0].threads[0];
        CHECK_EQ(lane.gpr[3], 0x3f800000u);
        CHECK_EQ(lane.gpr[4], 0x40400000u);
    }
}

TEST(cross_architecture_integer_and_float) {
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            fx::tid, fx::lt13, fx::one, fx::half, fx::two, fx::fma,
            {0x0000000201047211, 0x000fca00078e18ff},  // LEA R4, R1, R2, 3
            {0x0000000201057207, 0x000fca0004000000},  // SEL R5, R1, R2, !P0
            fx::mad, fx::pred_add, fx::stop}, arch);
        LaunchEnv env;
        env.block[0] = 29;
        auto opts = fx::options(FastBackend::kScalar);
        opts.fast_fp_fallback = FastFpFallback::kExceptional;
        const auto scalar = Interpreter::run_result(k, env, opts);
        CHECK(!scalar.fault);
        for (auto backend : backends) {
            opts.fast_backend = backend;
            const auto result = Interpreter::run_result(k, env, opts);
            CHECK(!result.fault);
            CHECK(fx::same_state(scalar, result));
            check_issues(result.fast_stats, backend, 9, 1);
            if (result.fault || result.ctas.empty()) continue;
            for (unsigned i = 0; i < 29; ++i) {
                const auto& r = result.ctas[0].warps[0].threads[i].gpr;
                CHECK_EQ(r[3], 0x40200000u);
                CHECK_EQ(r[4], i * ((0x3f800000u << 3) + 0x3f000000u) + r[3] + (i >= 13));
                CHECK_EQ(r[5], i < 13 ? 0x3f000000u : 0x3f800000u);
            }
        }
    }
}

TEST(fsetp_truth_table_unordered_aliases_and_partial_warps) {
    // FSETP.<test>.<op> P0,PT,R6,R7,!P0. Each issue must read the prior
    // predicate before writing the same predicate in the current block.
    constexpr unsigned lhs[]{0xbf800000, 0x3f800000, 0, 0x80000000,
                             0x7f800000, 0xff800000, 0x7f812345, 1};
    constexpr unsigned rhs[]{0x3f800000, 0xbf800000, 0x80000000, 0,
                             0x7f800000, 0, 0, 0};
    constexpr unsigned outcome[]{1, 4, 2, 2, 2, 1, 8, 4};
    std::vector<Word128> words;
    for (unsigned test = 0; test < 16; ++test) {
        words.push_back({0x000000070600720b,
                         0x000fca0004700000ULL | (test << 12) | ((test % 3) << 10)});
        // Save every intermediate predicate without leaving the block.
        words.push_back({0x0000000100000802ULL | ((8 + test) << 16), 0x000fca0000000f00});
    }
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel(words, arch);
        for (auto backend : backends) {
            auto opts = fx::options(backend);
            opts.fast_fp_fallback = FastFpFallback::kExceptional;
            const auto plan = fast::Program::build(k, opts);
            CHECK(plan != nullptr);
            if (!plan) continue;
            WarpState w;
            FastExecutionStats stats;
            for (unsigned i = 0; i < 32; ++i) {
                auto& t = w.threads[i];
                t.active = i < 29;
                t.pred[0] = i & 8;
                t.gpr[6] = lhs[i % 8];
                t.gpr[7] = rhs[i % 8];
            }
            CHECK_EQ(plan->execute(w, 0, (1u << 29) - 1, 31, stats), 0u);
            CHECK_EQ(plan->execute(w, 0, (1u << 29) - 1, 32, stats), 32u);
            for (unsigned i = 0; i < 32; ++i) {
                bool expected = i & 8;
                for (unsigned test = 0; test < 16; ++test) {
                    const bool p = !expected;
                    const bool c = test & outcome[i % 8];
                    if (i < 29) expected = test % 3 == 0 ? c && p : test % 3 == 1 ? c || p : c != p;
                    CHECK_EQ(w.threads[i].gpr[8 + test], static_cast<unsigned>(i < 29 && expected));
                }
                CHECK_EQ(w.threads[i].pred[0], expected);
            }
            check_issues(stats, backend, 32);
            CHECK_EQ(stats.fast_fp_ops, 16u * 29);
            CHECK_EQ(stats.precise_fallback_ops, 0u);
            CHECK(!stats.any_fast_fp);
        }
    }
}

TEST(fsetp_ignored_ftz_and_dual_predicate_fallback) {
    const auto ftz = fx::kernel({{0x000000070600720b, 0x000fca0003f14000}});
    const auto dual = fx::kernel({{0x000000070600720b, 0x000fca0003904000}});
    for (auto backend : backends) {
        auto opts = fx::options(backend);
        CHECK(!fast::Program::build(dual, opts));
        const auto plan = fast::Program::build(ftz, opts);
        CHECK(plan != nullptr);
        if (!plan) continue;
        WarpState w;
        for (auto& t : w.threads) t.gpr[6] = 1;
        FastExecutionStats stats;
        CHECK_EQ(plan->execute(w, 0, ~0u, 1, stats), 1u);
        CHECK(w.threads[0].pred[0]);
        CHECK_EQ(stats.fast_fp_ops, 32u);
        CHECK_EQ(stats.ignored_modifier_ops, 32u);
        for (auto policy : {FastFpFallback::kStrictModifiers, FastFpFallback::kExceptional}) {
            opts.fast_fp_fallback = policy;
            CHECK(!fast::Program::build(ftz, opts));
        }
    }
}

TEST(padded_fp64_pairs_and_uniform_sources) {
    constexpr Word128 nop{0x0000000000007918, 0x000fca0000000000};
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            nop,
            {0x000000040200722b, 0x000fca0000000000}, // DFMA R0,R2,R4,R0
            nop, nop, nop, nop,
            {0x0000000002027229, 0x000fca0000000004}, // DADD R2,R2,R4
            {0x0000000402047228, 0x000fca0000000000}, // DMUL R4,R2,R4
            {0x0000000000001229, 0x000fca0000000002}, // @P1 DADD R0,R0,R2
            {0x0000000402007c2b, 0x000fca0008000000}, // DFMA R0,R2,UR4,R0
            nop, fx::stop}, arch);
        for (auto backend : backends) {
            auto opts = fx::options(backend);
            opts.fast_fp_fallback = FastFpFallback::kExceptional;
            const auto plan = fast::Program::build(k, opts);
            CHECK(plan != nullptr);
            if (!plan) continue;
            for (bool tiny : {false, true}) {
                WarpState w;
                constexpr auto active = (1u << 29) - 1;
                auto put = [](auto& regs, unsigned r, double value) {
                    const auto bits = std::bit_cast<std::uint64_t>(value);
                    regs[r] = static_cast<unsigned>(bits);
                    regs[r + 1] = static_cast<unsigned>(bits >> 32);
                };
                auto get = [](const auto& regs, unsigned r) {
                    return std::bit_cast<double>((std::uint64_t{regs[r + 1]} << 32) | regs[r]);
                };
                put(w.ur, 4, -1.25);
                for (unsigned i = 0; i < 32; ++i) {
                    auto& t = w.threads[i];
                    t.active = i < 29;
                    t.pred[1] = i & 1;
                    put(t.gpr, 0, tiny && i == 7 ? 0x1p-1074 : i + 0.5);
                    put(t.gpr, 2, i + 1.5);
                    put(t.gpr, 4, 3.125);
                }
                FastExecutionStats stats;
                CHECK_EQ(plan->execute(w, 0, active, 10, stats), 0u);
                CHECK_EQ(plan->execute(w, 0, active, 11, stats), 11u);
                check_issues(stats, tiny ? FastBackend::kSimd : backend, 5);
                CHECK_EQ(stats.precise_fallback_ops, tiny ? 1u : 0u);
                CHECK_EQ(stats.fast_fp_ops, 29 * 4 + 14 - unsigned(tiny));
                for (unsigned i = 0; i < 32; ++i) {
                    const auto& t = w.threads[i];
                    double a = tiny && i == 7 ? 0x1p-1074 : i + 0.5;
                    double b = i + 1.5;
                    double c = 3.125;
                    if (i < 29) {
                        a = std::fma(b, c, a);
                        b += c;
                        c *= b;
                        if (i & 1) a += b;
                        a = std::fma(b, -1.25, a);
                    }
                    CHECK_EQ(t.pc, i < 29 ? 11u * 16 : 0u);
                    CHECK_EQ(get(t.gpr, 0), a);
                    CHECK_EQ(get(t.gpr, 2), b);
                    CHECK_EQ(get(t.gpr, 4), c);
                }
            }
        }
    }
}

TEST(nop_padding_counts_toward_pc_and_limits_only) {
    constexpr Word128 nop{0x0000000000007918, 0x000fca0000000000};
    const auto k = fx::kernel(std::vector<Word128>(130, nop));
    for (auto backend : backends) {
        const auto plan = fast::Program::build(k, fx::options(backend));
        CHECK(plan != nullptr);
        if (!plan) continue;
        WarpState w;
        FastExecutionStats stats;
        CHECK_EQ(plan->execute(w, 0, ~0u, 127, stats), 0u);
        CHECK_EQ(plan->execute(w, 0, ~0u, 130, stats), 128u);
        CHECK_EQ(plan->execute(w, 128 * 16, ~0u, 2, stats), 2u);
        check_issues(stats, backend, 0);
        for (const auto& lane : w.threads) CHECK_EQ(lane.pc, 130u * 16);
    }
}

TEST(renamed_fp64_repeats_keep_architectural_pairs_on_late_replay) {
    struct Case {
        Word128 word;
        unsigned dst, a, b;
    };
    // Equal dataflow and different register allocation must be able to
    // share the generated function. Lane 31 is in the last FP64 slice.
    const Case variants[]{
        {{0x000000f8fafc722b, 0x000fca00000000fc}, 252, 250, 248},
        {{0x000000a2042c722b, 0x000fca000000002c}, 44, 4, 162},
    };
    for (auto backend : backends) {
        for (const auto& variant : variants) {
            const auto k = fx::kernel(std::vector<Word128>(8, variant.word));
            auto opts = fx::options(backend);
            opts.fast_fp_fallback = FastFpFallback::kExceptional;
            const auto plan = fast::Program::build(k, opts);
            CHECK(plan != nullptr);
            if (!plan) continue;
            for (bool repair : {false, true}) {
                WarpState w;
                auto initialize = [&](auto& regs, unsigned r, double value) {
                    const auto bits = std::bit_cast<std::uint64_t>(value);
                    regs[r] = static_cast<unsigned>(bits);
                    regs[r + 1] = static_cast<unsigned>(bits >> 32);
                };
                for (unsigned i = 0; i < 32; ++i) {
                    auto& regs = w.threads[i].gpr;
                    initialize(regs, variant.dst, repair && i == 31 ? 0x1p-1074 : 0.5);
                    initialize(regs, variant.a, 1.0 + (i + 1) * 0x1p-48);
                    initialize(regs, variant.b, -2.0);
                    regs[0] = 0xdeadbeefu;
                }
                FastExecutionStats stats;
                CHECK_EQ(plan->execute(w, 0, ~0u, 8, stats), 8u);
                check_issues(stats, repair ? FastBackend::kSimd : backend, 8);
                CHECK_EQ(stats.precise_fallback_ops, unsigned(repair));
                for (unsigned i = 0; i < 32; ++i) {
                    const auto& regs = w.threads[i].gpr;
                    const auto bits = (std::uint64_t{regs[variant.dst + 1]} << 32) | regs[variant.dst];
                    const double start = repair && i == 31 ? 0.0 : 0.5;
                    CHECK_EQ(std::bit_cast<double>(bits), start - 16.0 * (1.0 + (i + 1) * 0x1p-48));
                    CHECK_EQ(regs[0], 0xdeadbeefu);
                }
            }
        }
    }
}

TEST(jit_batches_reuse_identical_blocks_and_survive_eviction) {
    if (!fast::llvm_available()) return;
    // Reuse a block within each compilation batch, then call the first
    // plan after a second one has evicted its initial entries.
    std::vector<Word128> words;
    for (unsigned i = 0; i < 48; ++i) {
        const auto literal = std::uint64_t{i % 4 == 3 ? i - 1 : i};
        words.push_back({(literal << 32) | 0x47802u, 0x000fca0000000f00}); // MOV R4,imm
        words.push_back(fx::add);
        words.push_back(fx::tid);  // splits the two arithmetic blocks
    }
    const auto plan = fast::Program::build(fx::kernel(words), fx::options(FastBackend::kLlvm));
    CHECK(plan != nullptr);
    if (!plan) return;
    for (std::size_t i = 0; i < words.size(); i += 3) words[i].lo += 256ULL << 32;
    CHECK(fast::Program::build(fx::kernel(words), fx::options(FastBackend::kLlvm)) != nullptr);
    WarpState warp;
    FastExecutionStats stats;
    for (unsigned i = 0; i < 48; ++i) {
        CHECK_EQ(plan->execute(warp, 48 * i, ~0u, 2, stats), 2u);
        const unsigned expected = i % 4 == 3 ? i : i + 1;
        CHECK_EQ(warp.threads[0].gpr[4], expected);
        CHECK_EQ(warp.threads[31].gpr[4], expected);
    }
    check_issues(stats, FastBackend::kLlvm, 96);
}

TEST(jit_large_plans_reuse_code_instead_of_evicting_their_own_entries) {
    if (!fast::llvm_available()) return;
    // More distinct keys than the cache, one duplicate at the end, and
    // a counted loop whose body has priority over single-pass blocks.
    constexpr unsigned count = 98;
    std::array<fast::Op, count> ops{};
    const fast::RegisterBinding writes[]{{4, 4}};
    for (unsigned i = 0; i < count; ++i) {
        ops[i].dst = 4;
        ops[i].src[0] = {i, fast::Kind::kLiteral};
    }
    ops.back() = ops.front();
    auto build = [&] {
        std::array<std::shared_ptr<const fast::Compiled>, count> binaries{};
        std::vector<fast::CompileRequest> requests;
        for (unsigned i = 0; i < count; ++i) {
            requests.push_back({{&ops[i], 1}, false, i == count - 2, {}, writes, &binaries[i]});
        }
        fast::compile(requests);
        return binaries;
    };
    const auto first = build();
    const auto second = build();
    CHECK(first.front() != nullptr);
    CHECK(first.back() == first.front());
    CHECK(first[count - 2] != nullptr);
    CHECK(first[count - 3] == nullptr);
    CHECK(first == second);
}

TEST(checked_jit_commits_once_or_replays_without_stores) {
    const auto k = fx::kernel({fx::pred_fma, fx::pred_fma});
    auto opts = fx::options(FastBackend::kLlvm);
    for (bool enabled : {false, true}) {
        opts.fast_fp_fallback = FastFpFallback::kExceptional;
        auto program = fast::Program::build(k, opts);
        CHECK(program != nullptr);
        if (!program) continue;
        WarpState w;
        for (unsigned i = 0; i < 32; ++i) {
            auto& t = w.threads[i];
            t.active = i < 2;
            t.pred[0] = i == 0 || enabled;
            t.gpr[1] = i == 0 ? 0x3f800000u : 0x7fc00123u;
            t.gpr[2] = 0x3f000000;
            t.gpr[3] = 0x40000000;
        }
        FastExecutionStats stats;
        CHECK_EQ(program->execute(w, 0, 3, 2, stats), 2u);
        CHECK_EQ(w.threads[0].gpr[3], 0x40400000u); // 2 + 0.5 + 0.5
        CHECK_EQ(w.threads[1].gpr[3], enabled ? 0x7fffffffu : 0x40000000u);
        CHECK_EQ(w.threads[2].gpr[3], 0x40000000u);
        CHECK_EQ(stats.precise_fallback_ops, enabled ? 2u : 0u);
        CHECK_EQ(stats.fast_fp_ops, 2u);
        check_issues(stats, enabled ? FastBackend::kSimd : FastBackend::kLlvm, 2u);
    }
}

TEST(native_and_portable_vectors_match_on_sparse_lanes) {
    using fast::Code;
    const auto native = fast::vector_kernel();
    const auto portable = fast::portable_vector_kernel();
    std::mt19937 random(0x10241024u);
    for (unsigned pass = 0; pass < 128; ++pass) {
        fast::Tile first{};
        const auto active = first.masks[fast::kTrue] = random();
        first.masks[0] = random() & active;
        first.masks[fast::kInvert] = ~first.masks[0] & active;
        first.define(1, random());
        for (unsigned r = 0; r < 16; ++r)
            for (auto& v : first.regs[r].lane) v = random();
        auto second = first;
        std::vector<fast::Op> ops;
        for (auto code : {Code::kWidenHalf, Code::kPack16, Code::kBfloat,
                          Code::kUnpackE4M3, Code::kUnpackE5M2,
                          Code::kPackE4M3, Code::kPackE5M2, Code::kMinMax,
                          Code::kHalfToBfloat, Code::kBfloatToHalf,
                          Code::kHalfMul, Code::kBfloatMul,
                          Code::kButterfly, Code::kPermute, Code::kDynamicPermute, Code::kSelect,
                          Code::kFma, Code::kFMul, Code::kFAdd, Code::kAddCarry}) {
            auto& op = ops.emplace_back();
            op.code = code;
            op.dst = 4 + static_cast<unsigned>(ops.size());
            op.guard = pass % 2 ? 0 : fast::kTrue;
            op.bytes = random() & 0x7777;
            op.aux = code == Code::kButterfly ? pass & 31 : (pass >> 1) & 1;
            if (code == Code::kHalfMul || code == Code::kBfloatMul)
                op.aux = (pass & 1 ? 2u : 0u) | (pass & 2 ? 12u : 0u);
            if (code == Code::kSelect || code == Code::kMinMax) op.condition = fast::kInvert;
            if (code == Code::kAddCarry) {
                op.guard = fast::kTrue;
                op.condition = op.pu = 0;
                op.carry_in2 = op.pv = 1;
                if (pass & 1) op.src[1].mod = fast::Mod::kComplement;
            }
            op.sat = op.arithmetic() && (pass & 4);
            for (unsigned j = 0; j < 3; ++j) op.src[j].value = j;
        }
        FastExecutionStats a, b;
        native(ops, first, nullptr, true, a, 1);
        portable(ops, second, nullptr, true, b, 1);
        CHECK_EQ(std::memcmp(first.regs, second.regs, sizeof(first.regs)), 0);
        CHECK_EQ(std::memcmp(first.masks, second.masks, sizeof(first.masks)), 0);
        CHECK_EQ(a.fast_fp_ops, b.fast_fp_ops);
        CHECK_EQ(a.precise_fallback_ops, b.precise_fallback_ops);
    }
}

TEST(accumulators_preserve_sparse_guards_and_each_rmw_source_position) {
    using fast::Code;
    using fast::Mod;
    const auto native = fast::vector_kernel();
    const auto portable = fast::portable_vector_kernel();
    std::mt19937 random(0x32c0ffeeu);
    for (auto code : {Code::kFma, Code::kFMul, Code::kFAdd}) {
        const unsigned inputs = code == Code::kFma ? 3 : 2;
        for (unsigned carried = 0; carried < inputs; ++carried) {
            for (unsigned pass = 0; pass < 16; ++pass) {
                fast::Op op;
                op.code = code;
                op.dst = carried;
                op.guard = (pass & 1) ? fast::kInvert : 0;
                op.ignored_modifier = pass & 2;
                for (unsigned j = 0; j < inputs; ++j)
                    op.src[j].value = j;
                op.src[carried].mod = (pass & 4) ? Mod::kNeg : Mod::kNone;
                op.src[(carried + 1) % inputs].mod = Mod::kNegAbs;
                fast::Tile first{};
                first.masks[fast::kTrue] = random();
                first.masks[0] = random() & first.masks[fast::kTrue];
                first.masks[fast::kInvert] = ~first.masks[0] & first.masks[fast::kTrue];
                for (unsigned j = 0; j < inputs; ++j) {
                    for (unsigned i = 0; i < 32; ++i) {
                        const bool active = (first.masks[op.guard] >> i) & 1;
                        // Normal finite active values. Inactive lanes contain
                        // signaling NaNs and must be preserved bit for bit.
                        first.regs[j].lane[i] = active ? 0x3f000000u | (random() & 0x807fffffu)
                                                       : 0xff810000u + i;
                    }
                }
                auto second = first;
                const bool check = pass & 8;
                const unsigned count = 2 + random() % 62;
                FastExecutionStats a, b;
                native({&op, 1}, first, nullptr, check, a, count);
                portable({&op, 1}, second, nullptr, check, b, count);
                CHECK_EQ(std::memcmp(first.regs, second.regs, sizeof(first.regs)), 0);
                CHECK_EQ(a.fast_fp_ops, b.fast_fp_ops);
                CHECK_EQ(a.precise_fallback_ops, b.precise_fallback_ops);
                CHECK_EQ(a.ignored_modifier_ops, b.ignored_modifier_ops);
                CHECK_EQ(a.any_fast_fp, b.any_fast_fp);
            }
        }
    }
}

TEST(accounting_faults_and_single_issue_fallback) {
    auto k = fx::kernel({fx::one, fx::half, fx::two, fx::fma, fx::stop});
    auto opts = fx::options(FastBackend::kSimd);
    opts.instruction_limit = 3;
    auto limit = Interpreter::run_result(k, {}, opts);
    CHECK(limit.limit_reached && limit.fault);
    if (limit.fault) CHECK(limit.fault->pc() == 48);
    CHECK_EQ(limit.dynamic_instructions, 3u);
    CHECK_EQ(limit.fast_stats.simd_instructions, 0u);

    opts.instruction_limit = 10;
    opts.collect_hotspots = true;
    auto observed = Interpreter::run_result(k, {}, opts);
    CHECK(!observed.fault);
    CHECK_EQ(observed.pc_hotspots.size(), 5u);
    CHECK_EQ(observed.fast_stats.simd_instructions, 4u);
    for (auto [pc, count] : observed.pc_hotspots) {
        CHECK(pc < 80 && pc % 16 == 0);
        CHECK_EQ(count, 1u);
    }
    opts.collect_hotspots = false;
    opts.report_trace = true;
    auto trace = Interpreter::run_result(k, {}, opts);
    CHECK(!trace.fault);
    CHECK_EQ(trace.trace.size(), 5u);
    CHECK_EQ(trace.fast_stats.simd_instructions, 0u);

    opts.report_trace = false;
    k.predecoded[3].unique = false;
    auto invalid = Interpreter::run_result(k, {}, opts);
    CHECK(invalid.fault && invalid.fault->kind() == FaultKind::kInvalidInstruction);
    if (invalid.fault) CHECK(invalid.fault->pc() == 48);
    CHECK_EQ(invalid.dynamic_instructions, 3u);
    CHECK_EQ(invalid.fast_stats.simd_instructions, 3u);

    // Conditional writes to predicates remain on the scalar issue path.
    const auto flags = fx::kernel({
        {0x0000000100040210, 0x000fca0007f1e0ff}, // @P0 IADD3 R4,P0,PT,R0,R1,RZ
        {0x0000000100048210, 0x000fca00001024ff}, // @!P0 IADD3.X ...
        fx::stop});
    CHECK(!fast::Program::build(flags, opts));
    opts.mode = ExecutionMode::kPrecise;
    CHECK(!fast::Program::build(k, opts));
    opts.mode = ExecutionMode::kMechanism;
    CHECK(!fast::Program::build(k, opts));
}

}  // namespace

int main() { return semu_test::run_all("simd"); }
