#include <semu/interpreter/fast.hpp>

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstring>
#include <random>

#include <semu/fp/fp.hpp>

#include "../src/interpreter/fast/internal.hpp"
#include "../src/interpreter/fast/shared.hpp"
#include "simd_fixture.hpp"
#include "simd_polling.hpp"
#include "test_framework.hpp"

namespace {

using namespace semu;
namespace fx = semu_test::simd;
constexpr FastBackend backends[] = {FastBackend::kSimd, FastBackend::kLlvm};

void check_issues(const FastExecutionStats& stats, FastBackend backend,
                  std::uint64_t expected, std::uint64_t always_simd = 0) {
    const bool jit = backend == FastBackend::kLlvm && fast::llvm_available();
    CHECK_EQ(stats.jit_instructions, jit ? expected : 0);
    CHECK_EQ(stats.simd_instructions, always_simd + (jit ? 0 : expected));
}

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

TEST(shared_stride_widths_and_aliases_preflight_the_entire_warp) {
    if (std::endian::native != std::endian::little) return;
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned sz = 0; sz < 7; ++sz) {
            // STS.sz.X16 [R0+UR6+0x20],R4 and LDS.sz.X16 R0,[R0+UR6+0x20].
            const auto k = fx::kernel({
                {0x0000200400007988, 0x000fca000800c006ULL | (sz << 9)},
                {0x0000200600007984, 0x000fca000800c000ULL | (sz << 9)}}, arch);
            const auto store = fast::SharedOp::lower(*k.predecoded[0].inst);
            const auto load = fast::SharedOp::lower(*k.predecoded[1].inst);
            CHECK(store && load);
            if (!store || !load) continue;
            const auto width = mem_width_info(sz);
            for (auto mask : {~0u, 0x8a000021u}) {
                WarpState w;
                w.ur[6] = 16;
                for (unsigned i = 0; i < 32; ++i) {
                    auto& r = w.threads[i].gpr;
                    r[0] = i;
                    for (unsigned j = 0; j < 4; ++j) r[4 + j] = 0x12348080u + i + j * 256;
                }
                std::vector<std::uint8_t> shared(48 + 32 * 16, 0xa5);
                auto expected = shared;
                w.shared_top = 48 + 31 * 16; // last active lane is out of bounds
                CHECK(!store->execute(w, mask, shared));
                CHECK(shared == expected);
                CHECK(!load->execute(w, mask, shared));
                CHECK_EQ(w.threads[0].gpr[0], 0u);
                w.shared_top = UINT32_MAX;
                for (unsigned i = 0; i < 32; ++i) {
                    if ((mask >> i) & 1)
                        std::memcpy(expected.data() + 48 + 16 * i,
                                    w.threads[i].gpr.data() + 4, width.bytes);
                }
                CHECK(store->execute(w, mask, shared));
                CHECK(shared == expected);
                CHECK(load->execute(w, mask, shared));
                for (unsigned i = 0; i < 32; ++i) {
                    const auto& r = w.threads[i].gpr;
                    if (!((mask >> i) & 1)) {
                        CHECK_EQ(r[0], i);
                        continue;
                    }
                    MemValue v{};
                    CHECK(MemoryService::lds(expected, 48 + 16 * i, 0, width, v).ok());
                    for (unsigned j = 0; j < 4; ++j) CHECK_EQ(r[j], v[j]);
                }
            }
        }
    }
}

TEST(shared_zero_stores_ignore_the_register_backing_and_check_bounds) {
    if (std::endian::native != std::endian::little) return;
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned sz = 0; sz < 7; ++sz) {
            const auto k = fx::kernel({{0x000000ff00007388, 0x000fca0000000000ULL | (sz << 9)}}, arch);
            const auto op = fast::SharedOp::lower(*k.predecoded[0].inst);
            CHECK(op && op->write);
            if (!op) continue;
            WarpState w;
            constexpr auto mask = 0x80000009u;
            for (unsigned i = 0; i < 32; ++i) {
                w.threads[i].gpr[0] = 16 * i;
                w.threads[i].gpr[255] = 0xffffffffu;
            }
            std::array<std::uint8_t, 512> data;
            data.fill(0xa5);
            auto expected = data;
            w.shared_top = 496;
            CHECK(!op->execute(w, mask, data));
            CHECK(data == expected);
            w.shared_top = 512;
            for (auto lane : {0, 3, 31})
                std::fill_n(expected.data() + 16 * lane, mem_width_info(sz).bytes, 0);
            CHECK(op->execute(w, mask, data));
            CHECK(data == expected);
        }
    }
}

TEST(shared_broadcast_collisions_and_precise_failure_after_prior_stores) {
    constexpr Word128 shrink{0x00000080000079c9, 0x000fe20008000000}; // USETSHMSZ 128
    constexpr Word128 tail{0x0000740200007388, 0x000fca0000004800}; // STS.X4 [R0+116],R2
    constexpr Word128 load{0x00000000ff037984, 0x000fca0000000800}; // LDS R3,[RZ]
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned scenario : {0u, 1u, 2u}) {
            const bool fault = scenario == 2;
            const Word128 store{scenario ? 0x00000000ff000388ULL : 0x00000000ff007388ULL,
                                0x000fca0000000800}; // [@P0] STS [RZ],R0
            const auto k = fault ? fx::kernel({fx::tid, fx::half, shrink, tail, fx::stop}, arch)
                                 : fx::kernel({fx::tid, fx::lt13, store, load, fx::stop}, arch);
            LaunchEnv env;
            env.block[0] = fault ? 32 : 64;
            auto opts = fx::options(FastBackend::kScalar);
            opts.memory.shared_size = 1024;
            opts.collect_hotspots = true;
            const auto expected = Interpreter::run_result(k, env, opts);
            CHECK_EQ(static_cast<bool>(expected.fault), fault);
            if (expected.ctas.empty()) continue;
            if (fault) {
                if (!expected.fault) continue;
                CHECK_EQ(expected.fault->pc().value_or(0), 48u);
                for (unsigned i = 0; i < 4; ++i)
                    CHECK_EQ(expected.ctas[0].shared[119 + i * 4], i < 3 ? 0x3f : 0);
            } else {
                CHECK_EQ(expected.ctas[0].shared[0], scenario ? 12 : 63);
            }
            for (auto backend : backends) {
                opts.fast_backend = backend;
                const auto actual = Interpreter::run_result(k, env, opts);
                CHECK(fx::same_state(expected, actual));
                CHECK(actual.pc_hotspots == expected.pc_hotspots);
                CHECK(!actual.ctas.empty() && actual.ctas[0].shared == expected.ctas[0].shared);
                CHECK_EQ(static_cast<bool>(actual.fault), fault);
                if (fault && actual.fault) {
                    CHECK(actual.fault->pc() == expected.fault->pc());
                    CHECK(actual.fault->kind() == expected.fault->kind());
                }
            }
        }
    }
}

TEST(shared_declines_misalignment_and_dsmem_without_writing_a_prefix) {
    if (std::endian::native != std::endian::little) return;
    const auto k = fx::kernel({
        {0xfffff80200007388, 0x000fca0000004800}, // STS.X4 [R0-8],R2
        {0x0000000200007388, 0x000fca0000000800}  // STS [R0],R2
    });
    const auto scaled = fast::SharedOp::lower(*k.predecoded[0].inst);
    const auto plain = fast::SharedOp::lower(*k.predecoded[1].inst);
    CHECK(scaled && plain);
    if (!scaled || !plain) return;
    WarpState w;
    w.threads[0].gpr[0] = 4;
    w.threads[0].gpr[2] = 42;
    std::array<std::uint8_t, 16> bytes{};
    for (auto offset : {5u, 1u << 24}) {
        w.threads[1].gpr[0] = offset;
        CHECK(!plain->execute(w, 3, bytes));
        CHECK_EQ(bytes[4], 0);
    }
    w.threads[1].gpr[0] = 1; // effective address -4
    CHECK(!scaled->execute(w, 3, bytes));
    CHECK_EQ(bytes[8], 0);
    CHECK(scaled->execute(w, 1, bytes)); // inactive lane cannot fail the operation
    CHECK_EQ(bytes[8], 42);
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

TEST(uniform_address_ops_preserve_pairs_literals_and_hidden_carries) {
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        // Hopper's URZ encoding is 63. The operand reader normalizes it
        // before lowering the uniform instructions.
        const auto zero = arch == Architecture::kSm90 ? 63u : 255u;
        std::vector<Word128> words{
            {0xffffffff00067882, 0x000fca0000000000}, // UMOV UR6, -1
            {0xeeddbbcc00057882, 0x000fca0000000000}, // UMOV UR5, 0xeeddbbcc
            {0x00000042000c7882, 0x000fca0000000000}, // UMOV UR12, 0x42
            {0x00000055000d7882, 0x000fca0000000000}, // UMOV UR13, 0x55
            {0xffffffff060878a5, 0x000fca000f8e000c}, // UIMAD.WIDE.U32 UR8,UR6,-1,UR12
            {0xffffffff060e78a5, 0x000fca000f8e020c}, // UIMAD.WIDE UR14,UR6,-1,UR12
            {0x00000005060472a4, 0x000fca000f8e0200ULL | zero}, // UIMAD UR4,UR6,UR5,URZ
            {0x0000000405047291, 0x000fca000f8ec000ULL | zero}, // ULEA UR4,UR5,UR4,24
            {0x0000000804107899, 0x000fca0008011405}, // USHF.R.S32.HI UR16,UR4,8,UR5
            {0x0000000804117899, 0x000fca0008011605}, // USHF.R.U32.HI UR17,UR4,8,UR5
            {0x0000000805127899, 0x000fca0008000604}, // USHF.L.U32 UR18,UR5,8,UR4
            {0xffffffff080a7890, 0x000fca000fffe000ULL | zero}, // UIADD3 UR10,UR8,-1,URZ
        };
        if (arch == Architecture::kSm120) {
            words.push_back({0xffffffff080a7897, 0x000fca000fffe00c}); // UIADD3.64 UR10,UR8,-1,UR12
            words.push_back({0x0000000a080a7297, 0x000fca000fffe00c}); // UIADD3.64 UR10,UR8,UR10,UR12
        }
        words.push_back(fx::stop);
        const auto k = fx::kernel(words, arch);
        const auto ref = Interpreter::run_result(k, {}, fx::options(FastBackend::kScalar));
        CHECK(!ref.fault);
        if (ref.fault || ref.ctas.empty()) continue;
        const auto& expected = ref.ctas[0].warps[0].ur;
        CHECK_EQ(expected[4], 0xdd224434u);
        CHECK_EQ(expected[8], 0x43u);
        CHECK_EQ(expected[9], 0x53u);
        CHECK_EQ(expected[14], 0x43u);
        CHECK_EQ(expected[15], 0x55u);
        CHECK_EQ(expected[16], 0xffeeddbbu);
        CHECK_EQ(expected[17], 0x00eeddbbu);
        CHECK_EQ(expected[18], 0xddbbcc00u);
        for (auto backend : backends) {
            const auto opts = fx::options(backend);
            const auto plan = fast::Program::build(k, opts);
            CHECK(plan != nullptr);
            if (!plan) continue;
            WarpState w;
            FastExecutionStats stats;
            CHECK_EQ(plan->execute(w, 0, ~0u, words.size(), stats), words.size() - 1);
            CHECK(w.ur == expected);
            CHECK_EQ(stats.simd_instructions + stats.jit_instructions, 0u);
            const auto actual = Interpreter::run_result(k, {}, opts);
            CHECK(!actual.fault && fx::same_state(ref, actual));
        }
    }
    const auto unsupported = fx::kernel({
        {0x0000000500040882, 0x000fca0000000000}, // @UP0 UMOV UR4,5
        {0xffffffff080a7890, 0x000fca000ff1e0ff}, // UIADD3 UR10,UP0,UPT,UR8,-1,URZ
        {0x0000000804050291, 0x000fca000f8410ff}, // @UP0 ULEA UR5,UP2,UR4,UR8,2
        {0x0000000804057291, 0x000fca000f8011ff}, // ULEA UR5,UP0,-UR4,UR8,2
        {0x0000000908067291, 0x000fca000d051406}, // ULEA.HI.X with carry out
        {0x0000000504057291, 0x000fca00098e14ff}, // ULEA.X with carry in
        {0xffffffff060878a6, 0x000fca000f8e020c}, // UIMAD.HI UR8,UR6,-1,UR12
    });
    CHECK(!fast::Program::build(unsupported, fx::options(FastBackend::kSimd)));
}

TEST(uniform_lea_truncates_before_carry_and_forwards_inverted_up) {
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto zero = arch == Architecture::kSm90 ? 63u : 255u;
        for (const auto shift : {0u, 2u, 31u}) {
            const auto s = std::uint64_t{shift} << 11;
            const auto k = fx::kernel({
                {0x0000000504057291, 0x000fca000f840000 | s | zero}, // ULEA UR5,UP2,UR4,UR5,s
                {0x0000000904047291, 0x000fca00090f0600 | s | zero}, // ULEA.HI.X.SX32 UR4,UR4,UR9,s,UP2
                {0x0000000908067291, 0x000fca000d0f0406 | s},        // ULEA.HI.X UR6,UR8,UR9,UR6,s,!UP2
            }, arch);
            const auto plan = fast::Program::build(k, fx::options(FastBackend::kSimd));
            CHECK(plan != nullptr);
            if (!plan) continue;
            for (const auto index : {0u, 1u, 17u, 0x7fffffffu, 0x80000000u, 0xffffffffu}) {
                WarpState w;
                w.ur[4] = index;
                w.ur[5] = 0xfffffff0u;
                w.ur[6] = 0xaba98765u;
                w.ur[8] = index;
                w.ur[9] = 0x12345678u;
                const auto base = (std::uint64_t{w.ur[9]} << 32) | w.ur[5];
                const auto sign = static_cast<std::int32_t>(index);
                const auto address = base + (static_cast<std::uint64_t>(sign) << shift);
                const auto wide = (std::uint64_t{w.ur[6]} << 32) | index;
                const bool carry = (index << shift) > ~w.ur[5];
                const auto high = static_cast<unsigned>((wide << shift) >> 32) + w.ur[9] + !carry;
                w.upred[2] = !carry;
                FastExecutionStats stats;
                CHECK_EQ(plan->execute(w, 0, ~0u, 3, stats), 3u);
                CHECK_EQ(w.upred[2], carry);
                CHECK_EQ(w.ur[5], static_cast<unsigned>(address));
                CHECK_EQ(w.ur[4], address >> 32);
                CHECK_EQ(w.ur[6], high);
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
    cta.barriers[0].participants.emplace_back();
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
    changed(other.barriers[0].participants[0].complete);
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

TEST(lop3_reduction_predicates_and_dual_output_fallback) {
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            {0x0000000306ff7812, 0x000fca000780c0ff}, // P0 = (R6 & 3) != 0
            {0x0000001f06ff7812, 0x000fca000782f807}, // P1 = (R6 | (R7 & 31)) != 0
            {0x0000001f06ff7812, 0x000fca000401f807}, // repeat with .PAND P0,...,!P0
            {0x0000001f06087812, 0x000fca000400f807}, // both P0 and R8
            fx::stop}, arch);
        for (auto backend : backends) {
            const auto plan = fast::Program::build(k, fx::options(backend));
            CHECK(plan != nullptr);
            if (!plan) continue;
            WarpState w;
            FastExecutionStats stats;
            for (unsigned lane = 0; lane < 32; ++lane) {
                auto& r = w.threads[lane].gpr;
                r[6] = lane & 1 ? 0x80000000u : lane & 6;
                r[7] = (lane & 8) | 0x100;
            }
            CHECK_EQ(plan->execute(w, 0, ~0u, 4, stats), 3u);
            check_issues(stats, backend, 3);
            for (const auto& t : w.threads) {
                const bool nonzero = t.gpr[6] | (t.gpr[7] & 31);
                CHECK_EQ(t.pred[1], nonzero);
                CHECK_EQ(t.pred[0], nonzero && !(t.gpr[6] & 3));
                CHECK_EQ(t.pc, 48u);
                CHECK_EQ(t.gpr[8], 0u);
            }
        }
    }
}

TEST(isetp_boolean_operations_read_the_previous_predicate) {
    // Mix signed and unsigned comparisons, with P0 as both input and
    // destination. Both comparisons encounter the sign boundary.
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            {0x000000070600720c, 0x000fca0004701070}, // ISETP.LT.U32.AND P0,PT,R6,R7,!P0
            {0x0000000100080802, 0x000fca0000000f00}, // @P0 MOV R8, 1
            {0x000000070600720c, 0x000fca0004706670}, // ISETP.GE.OR P0,PT,R6,R7,!P0
            {0x0000000100090802, 0x000fca0000000f00}, // @P0 MOV R9, 1
            {0x000000070600720c, 0x000fca0000705a70}, // ISETP.NE.XOR P0,PT,R6,R7,P0
            fx::stop}, arch);
        for (auto backend : backends) {
            const auto plan = fast::Program::build(k, fx::options(backend));
            CHECK(plan != nullptr);
            if (!plan) continue;
            WarpState w;
            FastExecutionStats stats;
            for (unsigned lane = 0; lane < 32; ++lane) {
                auto& t = w.threads[lane];
                t.gpr[6] = lane & 1 ? 0x80000000u : lane;
                t.gpr[7] = lane & 2 ? UINT32_MAX : 12u;
                t.pred[0] = lane & 4;
            }
            CHECK_EQ(plan->execute(w, 0, ~0u, 4, stats), 0u);
            CHECK_EQ(plan->execute(w, 0, ~0u, 5, stats), 5u);
            for (unsigned lane = 0; lane < 32; ++lane) {
                const auto& t = w.threads[lane];
                const auto a = t.gpr[6], b = t.gpr[7];
                const bool first = a < b && !(lane & 4);
                const bool second = static_cast<std::int32_t>(a) >= static_cast<std::int32_t>(b) ||
                                    !first;
                CHECK_EQ(t.gpr[8], static_cast<unsigned>(first));
                CHECK_EQ(t.gpr[9], static_cast<unsigned>(second));
                CHECK_EQ(t.pred[0], (a != b) != second);
            }
            check_issues(stats, backend, 5);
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

TEST(lea_low_carry_feeds_high_words_and_fp_guards) {
    constexpr unsigned offsets[]{0, 1, 3, 4, 0x7fffffffu, 0x80000000u, 0xfffffffeu, ~0u};
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned shift : {0u, 1u, 2u, 31u}) {
            const auto s = std::uint64_t{shift} << 11;
            const auto k = fx::kernel({
                {0x0000000200027211, 0x000fca00078000ff | s}, // LEA R2,P0,R0,R2,s
                {0x0000000500037c11, 0x000fca00080f06ff | s}, // LEA.HI.X.SX32 R3,R0,UR5,s,P0
                {0x0000000700017c11, 0x000fca000c0f0401 | s}, // LEA.HI.X R1,R0,UR7,R1,s,!P0
                {0x0000000600ff7211, 0x000fca00078400ff | s}, // LEA RZ,P2,R0,R6,s
                {0x000000ff00007211, 0x000fca00010f0401 | s}, // LEA.HI.X R0,R0,RZ,R1,s,P2
                {0x0000000504040221, 0x000fca0000000000},     // @P0 FADD R4,R4,R5
            }, arch);
            for (auto backend : backends) {
                const auto plan = fast::Program::build(k, fx::options(backend));
                CHECK(plan != nullptr);
                if (!plan) continue;
                for (const auto mask : {~0u, 0x800001adu, 1u}) {
                    WarpState w;
                    w.ur[5] = 0xabcdef01u;
                    w.ur[7] = 0xfffffffeu;
                    for (unsigned i = 0; i < 32; ++i) {
                        auto& t = w.threads[i];
                        t.active = (mask >> i) & 1;
                        t.pred[0] = i % 2;
                        t.pred[2] = i % 3 == 0;
                        t.gpr[0] = offsets[i % 8];
                        t.gpr[1] = 0x12345678u * (i + 1);
                        t.gpr[2] = 0xfffffff0u + (i & 15);
                        t.gpr[3] = 42;
                        t.gpr[4] = t.gpr[5] = 0x3f800000;
                        t.gpr[6] = i % 2 ? 0 : ~0u;
                    }
                    const auto old = w;
                    FastExecutionStats stats;
                    CHECK_EQ(plan->execute(w, 0, mask, 6, stats), 6u);
                    check_issues(stats, backend, 6u);
                    unsigned additions = 0;
                    for (unsigned i = 0; i < 32; ++i) {
                        const auto& t = w.threads[i];
                        const auto& input = old.threads[i];
                        const auto& r = input.gpr;
                        if (!input.active) {
                            CHECK(t.pred == input.pred && t.gpr == r);
                            continue;
                        }
                        const auto index = static_cast<std::int32_t>(r[0]);
                        const auto base = (std::uint64_t{w.ur[5]} << 32) | r[2];
                        const auto address = base + (static_cast<std::uint64_t>(index) << shift);
                        const auto lo = r[0] << shift;
                        const auto carry = lo > ~r[2];
                        const auto carry2 = lo > ~r[6];
                        auto high = [&](unsigned upper) {
                            const auto bits = (std::uint64_t{upper} << 32) | r[0];
                            return static_cast<unsigned>((bits << shift) >> 32);
                        };
                        const auto r1 = high(r[1]) + w.ur[7] + !carry;
                        CHECK_EQ(t.pred[0], carry);
                        CHECK_EQ(t.pred[2], carry2);
                        CHECK_EQ(t.gpr[2], static_cast<unsigned>(address));
                        CHECK_EQ(t.gpr[3], address >> 32);
                        CHECK_EQ(t.gpr[1], r1);
                        CHECK_EQ(t.gpr[0], high(r1) + carry2);
                        CHECK_EQ(t.gpr[4], carry ? 0x40000000u : 0x3f800000u);
                        additions += carry;
                    }
                    CHECK_EQ(stats.fast_fp_ops, additions);
                }
            }
        }
    }
}

TEST(viadd_word_wrap_and_address_fallback) {
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            {0xfffffff7070b7836, 0x000fca0000000000}, // VIADD R11,R7,0xfffffff7
            {0x8000000807077236, 0x000fca0000000000}, // VIADD R7,R7,-R8
            {0x0000000807080236, 0x000fca0000000000}, // @P0 VIADD R8,R7,R8
        }, arch);
        for (auto backend : backends) {
            const auto plan = fast::Program::build(k, fx::options(backend));
            CHECK(plan != nullptr);
            if (!plan) continue;
            WarpState w;
            for (unsigned i = 0; i < 32; ++i) {
                auto& t = w.threads[i];
                t.gpr[7] = i;
                t.gpr[8] = 0x40000003u * i;
                t.pred[0] = i % 2;
            }
            FastExecutionStats stats;
            CHECK_EQ(plan->execute(w, 0, ~0u, 3, stats), 3u);
            check_issues(stats, backend, 3u);
            for (unsigned i = 0; i < 32; ++i) {
                const auto& t = w.threads[i];
                CHECK_EQ(t.gpr[11], i - 9);
                CHECK_EQ(t.gpr[7], i - 0x40000003u * i);
                CHECK_EQ(t.gpr[8], i % 2 ? i : 0x40000003u * i);
            }
        }
        const auto declined = fx::kernel({
            {0x0000000807077236, 0x000fca0000000200}, // VIADD.16x2
            {0x0000000400020c11, 0x000fca000f8010ff}, // @P0 LEA R2,P0,R0,UR4,2
            {0x0000000400027c11, 0x000fca000f8011ff}, // LEA R2,P0,-R0,UR4,2
            {0x0000000500037c11, 0x000fca00080116ff}, // LEA.HI.X.SX32 with carry out
            {0x0000000400027c11, 0x000fca00080e14ff}, // LEA.X
        }, arch);
        CHECK(!fast::Program::build(declined, fx::options(FastBackend::kSimd)));
    }
    const auto saturated = fx::kernel({{0x0000000807077236, 0x000fca0000010400}});
    CHECK(!fast::Program::build(saturated, fx::options(FastBackend::kSimd)));
    const auto bound = fx::kernel({{0x0000000000027a11, 0x000fca00078010ff}},
                                  Architecture::kSm90);
    CHECK(!fast::Program::build(bound, fx::options(FastBackend::kSimd)));
    const auto signed_add = fx::kernel({
        {0x0000000807077236, 0x000fca0000000500}, // VIADD.S32 R7,-R7,R8
    });
    for (auto backend : backends) {
        const auto plan = fast::Program::build(signed_add, fx::options(backend));
        CHECK(plan != nullptr);
        if (!plan) continue;
        WarpState w;
        w.threads[0].gpr[7] = 0x80000000;
        w.threads[0].gpr[8] = 1;
        FastExecutionStats stats;
        CHECK_EQ(plan->execute(w, 0, ~0u, 1, stats), 1u);
        CHECK_EQ(w.threads[0].gpr[7], 0x80000001u);
        check_issues(stats, backend, 1u);
    }
}

TEST(wide_address_arithmetic_and_predicate_commit) {
    const auto k = fx::kernel({
        {0x0000000109020225, 0x000fca00078e0202}, // @P0 IMAD.WIDE R2,R9,R1,R2
        {0x0000000609048e25, 0x000fca000f8e0001}, // @!P0 IMAD.WIDE.U32 R4,R9,R1,UR6
        {0x0000000109067227, 0x000fca00078e0002}, // IMAD.HI.U32 R6,R9,R1,R2
        {0x0000000109077227, 0x000fca00078e0204}, // IMAD.HI R7,R9,R1,R4
        {0x0000000409087825, 0x000fca00078e02ff}, // IMAD.WIDE R8,R9,4,RZ
        {0xffffffff08087835, 0x000fca00078e0200}, // IADD.64 R8,R8,-1
        {0x0000000602027c35, 0x000fca000f8e0200}, // IADD.64 R2,R2,UR6
        {0x0000000609007c0c, 0x000fca000bf06270}, // ISETP.GE.AND P0,PT,R9,UR6,PT
    });
    auto pair = [](const auto& r, unsigned i) {
        return (std::uint64_t{r[i + 1]} << 32) | r[i];
    };
    std::mt19937 gen(0x5ef44219u);
    for (auto backend : backends) {
        const auto plan = fast::Program::build(k, fx::options(backend));
        CHECK(plan != nullptr);
        if (!plan) continue;
        for (unsigned iter = 0; iter < 20; ++iter) {
            WarpState warp;
            FastExecutionStats stats;
            const unsigned mask = gen() | 1u;
            warp.ur[6] = 0xffffffff;
            warp.ur[7] = iter ? gen() : 0xffffffff;
            for (unsigned i = 0; i < 32; ++i) {
                auto& lane = warp.threads[i];
                lane.active = mask & (1u << i);
                lane.pred[0] = i % 2;
                for (unsigned j = 1; j < 10; ++j) lane.gpr[j] = gen();
                if (i == 0) lane.gpr[9] = 0x80000000;
            }
            const auto before = warp;
            CHECK_EQ(plan->execute(warp, 0, mask, 8, stats), 8u);
            check_issues(stats, backend, 8u);
            for (unsigned i = 0; i < 32; ++i) {
                const auto& in = before.threads[i];
                const auto& out = warp.threads[i];
                const auto& r = in.gpr;
                if (!in.active) {
                    CHECK(out.gpr == r && out.pred == in.pred && out.pc == 0);
                    continue;
                }
                using S = std::int32_t;
                const auto x = std::int64_t{static_cast<S>(r[9])};
                const auto sign = static_cast<std::uint64_t>(x * static_cast<S>(r[1]));
                const auto uns = std::uint64_t{r[9]} * r[1];
                const auto u = pair(warp.ur, 6);
                const auto a = pair(r, 2) + (in.pred[0] ? sign : 0);
                const auto b = in.pred[0] ? pair(r, 4) : uns + u;
                const auto z = static_cast<std::uint64_t>(x * 4 - 1);
                CHECK_EQ(pair(out.gpr, 2), a + u);
                CHECK_EQ(pair(out.gpr, 4), b);
                CHECK_EQ(out.gpr[6], (uns + a) >> 32);
                CHECK_EQ(out.gpr[7], (sign + b) >> 32);
                CHECK_EQ(pair(out.gpr, 8), z);
                CHECK_EQ(out.pred[0], static_cast<S>(z >> 32) >= -1);
            }
        }
    }
}

TEST(triton_integer_address_chain_across_architectures) {
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto clear = arch == Architecture::kSm90
            ? Word128{0x00000000ff007435, 0x000fca00000001ff}  // HFMA2.MMA
            : Word128{0x00000000ff007431, 0x000fca00000001ff}; // HFMA2
        const auto k = fx::kernel({
            fx::tid,
            {0x0000000000097202, 0x000fca0000000f00}, // MOV R9,R0
            clear,
            {0x0000000d0900780c, 0x000fca0003f06070}, // ISETP.GE.U32.AND P0,PT,R9,13,PT
            {0x0000000409027825, 0x000fca00078e02ff}, // IMAD.WIDE R2,R9,4,RZ
            fx::pred_add, fx::stop}, arch);
        LaunchEnv env;
        env.block[0] = 21;
        const auto expected = Interpreter::run_result(k, env, fx::options(FastBackend::kScalar));
        CHECK(!expected.fault);
        for (auto backend : backends) {
            const auto actual = Interpreter::run_result(k, env, fx::options(backend));
            CHECK(!actual.fault);
            CHECK(fx::same_state(expected, actual));
            check_issues(actual.fast_stats, backend, 5, 1);
        }
    }
}

TEST(half_literal_and_special_zero_preserve_masked_destinations) {
    constexpr std::array<unsigned, 5> data{0x00000001, 0x80000000, 0x80014000,
                                            0x7c00fc00, 0x7bfffbff};
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto op = arch == Architecture::kSm90 ? 0xff000435u : 0xff000431u;
        std::vector<Word128> words{fx::tid, fx::lt13};
        for (unsigned i = 0; i < 8; ++i)
            words.push_back({0x3f80000000007802ULL | ((i + 4) << 16), 0x000fca0000000f00});
        words.push_back({0x0000000000060805, 0x000fca000001ff00}); // @P0 CS2R R6,SRZ
        words.push_back({0x0000000000058805, 0x000fca000000ff00}); // @!P0 CS2R.32 R5,SRZ
        for (unsigned i = 0; i < data.size(); ++i) {
            // @P0 HFMA2[.MMA] Rd,-RZ,RZ,high-half,low-half
            words.push_back({(std::uint64_t{data[i]} << 32) | ((i + 8) << 16) | op,
                             0x000fca00000001ff});
        }
        words.push_back(fx::stop);
        const auto k = fx::kernel(words, arch);
        LaunchEnv env;
        env.block[0] = 29;
        const auto ref = Interpreter::run_result(k, env, fx::options(FastBackend::kScalar));
        CHECK(!ref.fault);
        for (auto backend : backends) {
            const auto result = Interpreter::run_result(k, env, fx::options(backend));
            CHECK(!result.fault && fx::same_state(ref, result));
            check_issues(result.fast_stats, backend, words.size() - 2, 1);
            for (unsigned i = 0; i < 29; ++i) {
                const auto& r = result.ctas[0].warps[0].threads[i].gpr;
                CHECK_EQ(r[5], i < 13 ? 0x3f800000u : 0u);
                CHECK_EQ(r[6], i < 13 ? 0u : 0x3f800000u);
                CHECK_EQ(r[7], r[6]);
                for (unsigned n = 0; n < data.size(); ++n)
                    CHECK_EQ(r[8 + n], i < 13 ? data[n] : n < 4 ? 0x3f800000u : 0u);
            }
        }
        const auto slow = fx::kernel({
            {0x7e01000000007000ULL | op, 0x000fca00000001ff}, // NaN needs canonicalization
            {0x0000000000067805, 0x000fca0000015000}, // CS2R R6, SR_CLOCKLO
        }, arch);
        CHECK(!fast::Program::build(slow, fx::options(FastBackend::kSimd)));
    }
}

TEST(predicate_lut_forwards_new_masks_and_reads_before_overwriting) {
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            {0x0000000000e8781c, 0x000fca0004703226}, // P0 = LUT(!P0,P1,P2,96)
            {0x0000000000e8781c, 0x000fca00011e7296}, // P1 = LUT(P2,P3,!P1,e8) via Pv
            {0x000000000000781c, 0x000fca0000753f20}, // P2 = LUT(P0,!P1,P2,f8)
            {0x000000000000781c, 0x000fca0007f60111}, // P3 = LUT(!PT,P0,P1,09)
            fx::pred_add}, arch);
        const auto slow = fx::kernel({
            {0x0000000000e8781c, 0x000fca0004103226}, // two live predicate outputs
            {0x0000000000e8481c, 0x000fca0004703226}, // @P4 PLOP3
        }, arch);
        CHECK(!fast::Program::build(slow, fx::options(FastBackend::kSimd)));
        for (auto backend : backends) {
            const auto plan = fast::Program::build(k, fx::options(backend));
            CHECK(plan != nullptr);
            if (!plan) continue;
            WarpState w;
            constexpr auto mask = 0x8000ffffu;
            for (unsigned i = 0; i < 32; ++i) {
                w.threads[i].active = (mask >> i) & 1;
                for (unsigned j = 0; j < 4; ++j) w.threads[i].pred[j] = (i >> j) & 1;
            }
            auto expected = w;
            for (auto bits = mask; bits; bits &= bits - 1) {
                auto& lane = expected.threads[std::countr_zero(bits)];
                auto& p = lane.pred;
                p[0] = !p[0] ^ p[1] ^ p[2];
                p[1] = (unsigned(p[2]) + p[3] + !p[1]) >= 2;
                p[2] = p[0] || (!p[1] && p[2]);
                p[3] = p[0] == p[1];
                lane.gpr[4] = !p[0];
            }
            FastExecutionStats stats;
            CHECK_EQ(plan->execute(w, 0, mask, 5, stats), 5u);
            check_issues(stats, backend, 5);
            for (unsigned i = 0; i < 32; ++i) {
                CHECK(w.threads[i].pred == expected.threads[i].pred);
                CHECK(w.threads[i].gpr == expected.threads[i].gpr);
            }
        }
    }
}

TEST(widen_all_binary16_patterns_and_pack_round_to_even) {
    const auto before = semu_test::fail_count();
    const auto k = fx::kernel({
        {0x20000006ff097230, 0x000fca0000004100}, // HADD2.F32 R9,-RZ,R6.H0_H0
        {0x30000006ff0a7230, 0x000fca0000004100}, // HADD2.F32 R10,-RZ,R6.H1_H1
        {0x000000090a0b723e, 0x000fca00000000ff}, // F2FP.F16.PACK_AB R11,R10,R9
        {0x00000006070c723e, 0x000fca00000010ff}, // F2FP.BF16.PACK_AB R12,R7,R6
        {0x000000060706723e, 0x000fca00000000ff}, // F2FP.F16.PACK_AB R6,R7,R6
    });
    for (auto backend : backends) {
        const auto plan = fast::Program::build(k, fx::options(backend));
        CHECK(plan != nullptr);
        if (!plan) continue;
        FastExecutionStats stats;
        WarpState warp;
        std::mt19937 gen(0x8f313616u);
        for (unsigned base = 0; base < 65536; base += 32) {
            std::uint32_t packed[32];
            for (unsigned i = 0; i < 32; ++i) {
                auto& r = warp.threads[i].gpr;
                const auto h = base + i;
                packed[i] = r[6] = h | ((h ^ 0xffffu) << 16);
                // Directed midpoints around the minimum subnormal, minimum
                // normal and overflow transitions, plus arbitrary FP32 bits.
                constexpr unsigned edges[]{
                    0, 0x80000000u, 0x32ffffff, 0x33000000, 0x33000001,
                    0x387fdfff, 0x387fe000, 0x38800000, 0x3f801000, 0x3f803000,
                    0x477fefff, 0x477ff000, 0x7f800000, 0xff800000u, 0xffa50000u};
                r[7] = h < std::size(edges) ? edges[h] :
                       (i % 2 ? (h << 16) | 0x8000 : gen());
            }
            CHECK_EQ(plan->execute(warp, 0, ~0u, 5, stats), 5u);
            for (unsigned i = 0; i < 32; ++i) {
                const auto& r = warp.threads[i].gpr;
                const auto a = packed[i];
                auto half = [](unsigned f) -> unsigned {
                    return (f & 0x7fffffffu) > 0x7f800000u ? 0x7fffu :
                           fp::f32_to_f16(f, fp::Rnd::kRn, false);
                };
                auto bf16 = [](unsigned f) -> unsigned {
                    return (f & 0x7fffffffu) > 0x7f800000u ? 0x7fffu :
                           fp::f32_to_bf16(f, fp::Rnd::kRn, false);
                };
                CHECK_EQ(r[9], fp::f16_to_f32(a & 0xffff));
                CHECK_EQ(r[10], fp::f16_to_f32(a >> 16));
                CHECK_EQ(r[11], (half(r[10]) << 16) | half(r[9]));
                CHECK_EQ(r[12], (bf16(r[7]) << 16) | bf16(a));
                CHECK_EQ(r[6], (half(r[7]) << 16) | half(a));
                if (semu_test::fail_count() != before) return;
            }
        }
        // LLVM can decline native half conversions on non-FP16 hosts.
        CHECK_EQ(stats.jit_instructions + stats.simd_instructions, 5u * 2048u);
    }
}

TEST(integer_float_conversions_range_and_replay) {
    constexpr Word128 ops[]{
        {0x0000000000077245, 0x000fca0000201400}, // I2FP.F32.S32 R7,R0
        {0x0000000000087245, 0x000fca0000201000}, // I2FP.F32.U32 R8,R0
        {0x00000000000a7306, 0x000fca0000201400}, // I2F R10,R0
        {0x00000000000b7306, 0x000fca0000201000}, // I2F.U32 R11,R0
        {0x0000000600097305, 0x000fca000020f100}, // F2I.TRUNC.NTZ R9,R6
        {0x00000006000c7305, 0x000fca000020d100}, // F2I.TRUNC R12,R6
        {0x0000000600060305, 0x000fca000020f100}, // @P0 F2I.TRUNC.NTZ R6,R6
    };
    constexpr unsigned edge[]{
        0x7f800000, 0xff800000, 0xffc00000, 0x7fffffff, 0x7f800001,
        0xcf000001, 0xcf000000, 0xceffffff, 0x4effffff, 0x4f000000,
        0xbf800001, 0x40200000, 0x00000001, 0x80000001, 0x80000000, 0};
    const auto k = fx::kernel({std::begin(ops), std::end(ops)});
    for (auto backend : backends) {
        for (auto policy : {FastFpFallback::kNone, FastFpFallback::kExceptional}) {
            auto opts = fx::options(backend);
            opts.fast_fp_fallback = policy;
            const auto plan = fast::Program::build(k, opts);
            CHECK(plan != nullptr);
            if (!plan) continue;
            std::mt19937 gen(0xabc001u);
            for (unsigned round = 0; round < 64; ++round) {
                WarpState warp;
                FastExecutionStats stats;
                unsigned fallback = 0;
                for (unsigned i = 0; i < 32; ++i) {
                    auto& lane = warp.threads[i];
                    lane.pred[0] = i & 1;
                    lane.gpr[0] = gen();
                    const auto bits = lane.gpr[6] = !round ? 0x3fc00000u :
                        round == 1 ? edge[i % std::size(edge)] : gen();
                    const auto value = std::bit_cast<float>(bits);
                    if (!(value >= -0x1p31f && value < 0x1p31f) ||
                        (policy == FastFpFallback::kExceptional && std::fpclassify(value) == FP_SUBNORMAL))
                        fallback += 2 + lane.pred[0];
                }
                const auto before = warp;
                CHECK_EQ(plan->execute(warp, 0, ~0u, 7, stats), 7u);
                CHECK_EQ(stats.fast_fp_ops, 144u - fallback);
                CHECK_EQ(stats.precise_fallback_ops, fallback);
                check_issues(stats, fallback ? FastBackend::kSimd : backend, 7);
                for (unsigned i = 0; i < 32; ++i) {
                    const auto& r = warp.threads[i].gpr;
                    const auto f = before.threads[i].gpr[6];
                    const auto v = std::bit_cast<float>(f);
                    const auto ntz = fp::to_integer(v, fp::IntFormat::kS32, fp::Rnd::kRz, true);
                    CHECK_EQ(r[7], fp::i2f(r[0], 1, fp::IntFormat::kS32, fp::Rnd::kRn));
                    CHECK_EQ(r[8], fp::i2f(r[0], 1, fp::IntFormat::kU32, fp::Rnd::kRn));
                    CHECK_EQ(r[10], r[7]);
                    CHECK_EQ(r[11], r[8]);
                    CHECK_EQ(r[9], ntz);
                    CHECK_EQ(r[12], fp::to_integer(v, fp::IntFormat::kS32, fp::Rnd::kRz, false));
                    CHECK_EQ(r[6], (i & 1) ? ntz : f);
                }
            }
        }
    }
}

TEST(lut_all_tables_against_per_bit_reference) {
    std::mt19937 gen(0x51a7u);
    WarpState initial;
    for (auto& lane : initial.threads)
        for (unsigned i : {0, 4, 6}) lane.gpr[i] = gen();
    for (unsigned base : {0, 128}) {
        std::vector<Word128> words;
        for (unsigned i = 0; i < 128; ++i) {
            // LOP3.LUT R(8+i), R0, R4, R6, base+i, !PT
            words.push_back({0x0000000400007212ULL | ((8u + i) << 16),
                             0x000fca00078e0006ULL | ((base + i) << 8)});
        }
        const auto k = fx::kernel(words);
        for (auto backend : backends) {
            const auto plan = fast::Program::build(k, fx::options(backend));
            CHECK(plan != nullptr);
            if (!plan) continue;
            auto warp = initial;
            FastExecutionStats stats;
            CHECK_EQ(plan->execute(warp, 0, ~0u, 128, stats), 128u);
            check_issues(stats, backend, 128u);
            for (const auto& lane : warp.threads) {
                const auto& r = lane.gpr;
                for (unsigned i = 0; i < 128; ++i) {
                    unsigned expected = 0;
                    for (unsigned j = 0; j < 32; ++j) {
                        unsigned idx = ((r[0] >> j) & 1) * 4 +
                                       ((r[4] >> j) & 1) * 2 + ((r[6] >> j) & 1);
                        expected |= (((base + i) >> idx) & 1) << j;
                    }
                    CHECK_EQ(r[8 + i], expected);
                }
            }
        }
    }
}

TEST(butterfly_shift_and_byte_permute) {
    const std::vector<Word128> words{
        {0x0e001f0000007f89, 0x000fca00000e0000}, // SHFL.BFLY PT,R0,R0,16,31
        {0x0ce01f0002017f89, 0x000fca00000e0000}, // SHFL.BFLY PT,R1,R2,7,31
        {0x0000001fff047819, 0x000fca0000011400}, // SHF.R.S32.HI R4,RZ,31,R0
        {0x00000010ff057819, 0x000fca0000011600}, // SHF.R.U32.HI R5,RZ,16,R0
        {0x0000001002067819, 0x000fca00000006ff}, // SHF.L.U32 R6,R2,16,RZ
        {0x0000625300077816, 0x000fca0000000002}, // PRMT R7,R0,0x6253,R2
        {0x0000763200090816, 0x000fca0000000002}, // @P0 PRMT R9,R0,0x7632,R2
    };
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel(words, arch);
        for (auto backend : backends) {
            auto plan = fast::Program::build(k, fx::options(backend));
            CHECK(plan != nullptr);
            if (!plan) continue;
            for (auto mask : {~0u, 0x80000203u, 0xfffffu}) {
                WarpState w;
                for (unsigned lane = 0; lane < 32; ++lane) {
                    auto& t = w.threads[lane];
                    t.active = (mask >> lane) & 1;
                    t.pred[0] = lane & 1;
                    t.gpr[0] = (lane + 1) * 0x9e3779b9u;
                    t.gpr[2] = (lane + 5) * 0x125ab3u;
                    t.gpr[9] = 0xcafe0123;
                }
                auto before = w;
                FastExecutionStats stats;
                CHECK_EQ(plan->execute(w, 0, mask, 7, stats), 7u);
                check_issues(stats, backend, 7);
                for (unsigned i = 0; i < 32; ++i) {
                    const auto& r = w.threads[i].gpr;
                    if (!(mask & (1u << i))) {
                        CHECK(r == before.threads[i].gpr);
                        continue;
                    }
                    auto peer = [&](unsigned distance) {
                        return (mask >> (i ^ distance)) & 1 ? i ^ distance : i;
                    };
                    const auto x = before.threads[peer(16)].gpr[0];
                    const auto y = before.threads[i].gpr[2];
                    CHECK_EQ(r[0], x);
                    CHECK_EQ(r[1], before.threads[peer(7)].gpr[2]);
                    CHECK_EQ(r[4], 0u - (x >> 31));
                    CHECK_EQ(r[5], x >> 16);
                    CHECK_EQ(r[6], y << 16);
                    CHECK_EQ(r[7], (x >> 24) | (y & 0xff00u) | (x & 0xff0000u) |
                                   ((y & 0xff0000u) << 8));
                    CHECK_EQ(r[9], i & 1 ? (x >> 16) | (y & 0xffff0000u) : 0xcafe0123u);
                }
            }
        }
    }
    // Predicate outputs, segments and sign replication stay on the general path.
    const auto unsupported = fx::kernel({
        {0x0ce01f0002017f89, 0x000fca0000000000}, // SHFL.BFLY P0,R1,R2,7,31
        {0x0d000f0003037f89, 0x000fca00000e0000}, // SHFL.BFLY PT,R3,R3,8,15
        {0x0000901100087816, 0x000fca0000000002}, // PRMT R8,R0,0x9011,R2
    });
    CHECK(!fast::Program::build(unsupported, fx::options(FastBackend::kSimd)));
}

TEST(predicated_shuffles_ballots_and_bit_extraction) {
    const std::vector<Word128> words{
        {0x04e0000000020989, 0x000fca00000e00ff}, // @P0 SHFL.UP PT,R2,R0,7,RZ
        {0x0400000000067f89, 0x000fca00000e0000}, // SHFL.UP PT,R6,R0,0,0
        {0x0c401f0000080f89, 0x000fca00000e0000}, // @P0 SHFL.BFLY PT,R8,R0,2,31
        {0x0a001f0000007f89, 0x000fca00000e0000}, // SHFL.DOWN PT,R0,R0,16,31
        {0x00a01f0000098f89, 0x000fca00000e0000}, // @!P0 SHFL.IDX PT,R9,R0,5,31
        {0x0000000000030806, 0x000fca00050e0100}, // @P0 VOTE.ANY R3,PT,!P2
        {0x0000000000047806, 0x000fca00040e0000}, // VOTE.ALL R4,PT,!P0
        {0x0000000000077806, 0x000fca00000e0200}, // VOTE.EQ R7,PT,P0
        {0x00000003010a781a, 0x000fca0000000000}, // SGXT.U32 R10,R1,3
        {0x00000008010b781a, 0x000fca0000000200}, // SGXT R11,R1,8
        {0x00000001000c7309, 0x000fca0000000000}, // POPC R12,R1
        {0x00000000010d781a, 0x000fca0000000200}, // SGXT R13,R1,0
        {0x00000020010e781a, 0x000fca0000000200}, // SGXT R14,R1,32
        {0x00000025010f781a, 0x000fca0000000a00}, // SGXT.W R15,R1,37
    };
    const auto unsupported = fx::kernel({
        {0x0000000000087806, 0x000fca0001020100}, // VOTE.ANY R8,P1,P2
        {0x0a00000000007989, 0x000fca00000e0001}, // SHFL.DOWN PT,R0,R0,16,R1
        {0x0400000100007389, 0x000fca00000e00ff}, // SHFL.UP PT,R0,R0,R1,RZ
    });
    CHECK(!fast::Program::build(unsupported, fx::options(FastBackend::kSimd)));
    std::mt19937 gen(0xa8da8127u);
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel(words, arch);
        for (auto backend : backends) {
            const auto plan = fast::Program::build(k, fx::options(backend));
            CHECK(plan != nullptr);
            if (!plan) continue;
            for (unsigned iter = 0; iter < 20; ++iter) {
                const unsigned mask = iter < 2 ? ~0u : gen() | 1u;
                const unsigned p = iter == 0 ? mask : iter == 1 ? 0 : mask & gen();
                const unsigned q = gen();
                WarpState w;
                for (unsigned i = 0; i < 32; ++i) {
                    auto& t = w.threads[i];
                    t.active = (mask >> i) & 1;
                    t.pred[0] = (p >> i) & 1;
                    t.pred[2] = (q >> i) & 1;
                    for (unsigned j = 0; j < 16; ++j) t.gpr[j] = gen();
                }
                const auto before = w;
                FastExecutionStats stats;
                CHECK_EQ(plan->execute(w, 0, mask, words.size(), stats), words.size());
                check_issues(stats, backend, words.size());
                auto down = [&](unsigned i) {
                    if (i < 16 && (mask & (1u << (i + 16)))) i += 16;
                    return before.threads[i].gpr[0];
                };
                for (unsigned i = 0; i < 32; ++i) {
                    const auto& r = w.threads[i].gpr;
                    const auto& old = before.threads[i].gpr;
                    if (!((mask >> i) & 1)) {
                        CHECK(r == old);
                        continue;
                    }
                    const bool set = (p >> i) & 1;
                    const auto up = i >= 7 && ((p >> (i - 7)) & 1) ? i - 7 : i;
                    const auto xor2 = ((p >> (i ^ 2)) & 1) ? i ^ 2 : i;
                    CHECK_EQ(r[2], set ? before.threads[up].gpr[0] : old[2]);
                    CHECK_EQ(r[6], old[0]);
                    CHECK_EQ(r[8], set ? before.threads[xor2].gpr[0] : old[8]);
                    CHECK_EQ(r[0], down(i));
                    CHECK_EQ(r[9], set ? old[9] : down((mask & ~p & 32u) ? 5 : i));
                    CHECK_EQ(r[3], set ? p & ~q : old[3]);
                    CHECK_EQ(r[4], mask & ~p);
                    CHECK_EQ(r[7], p);
                    CHECK_EQ(r[10], old[1] & 7);
                    CHECK_EQ(r[11], ((old[1] & 255) ^ 128u) - 128u);
                    CHECK_EQ(r[12], static_cast<unsigned>(std::popcount(old[1])));
                    CHECK_EQ(r[13], 0u);
                    CHECK_EQ(r[14], old[1]);
                    CHECK_EQ(r[15], ((old[1] & 31) ^ 16u) - 16u);
                }
            }
        }
    }
}

TEST(bfloat_narrowing_masks_and_checked_fallback) {
    const auto k = fx::kernel({
        {0x0000000000067304, 0x000fca0000202000}, // F2F.BF16.F32 R6,R0
        {0x0000000000008304, 0x000fca0000202000}, // @!P0 F2F.BF16.F32 R0,R0
    });
    const unsigned edges[]{
        0x7f800001u, 0x7fffffffu, 0x7f800000u, 0x7f7fffffu, 0xff800000u,
        0xffffffffu, 0x00800000u, 0x007fffffu, 0x00000001u, 0x80000000u,
        0x3f808000u, 0x3f808001u, 0x3f818000u, 0xbf818000u};
    for (auto backend : backends) {
        for (bool check : {false, true}) {
            auto opts = fx::options(backend);
            if (check) opts.fast_fp_fallback = FastFpFallback::kExceptional;
            auto plan = fast::Program::build(k, opts);
            CHECK(plan != nullptr);
            if (!plan) continue;
            for (unsigned pass = 0; pass < 2; ++pass) {
                WarpState w;
                unsigned fallback = 0;
                for (unsigned i = 0; i < 32; ++i) {
                    auto& t = w.threads[i];
                    const auto x = pass ? edges[i % std::size(edges)] : 0x3f801234u;
                    t.gpr[0] = x;
                    t.pred[0] = i & 1;
                    const auto h = fp::f32_to_bf16(x, fp::Rnd::kRn, false);
                    auto bad = [](unsigned v) {
                        const auto mag = v & 0x7fffffffu;
                        return mag >= 0x7f800000u || (mag && mag < 0x00800000u);
                    };
                    if (check && (bad(x) || bad(h << 16))) fallback += 2 - (i & 1);
                }
                const auto before = w;
                FastExecutionStats stats;
                CHECK_EQ(plan->execute(w, 0, ~0u, 2, stats), 2u);
                check_issues(stats, fallback ? FastBackend::kSimd : backend, 2);
                CHECK_EQ(stats.precise_fallback_ops, fallback);
                CHECK_EQ(stats.fast_fp_ops, 48u - fallback);
                for (unsigned i = 0; i < 32; ++i) {
                    const auto x = before.threads[i].gpr[0];
                    const auto h = check ? fp::f32_to_bf16(x, fp::Rnd::kRn, false) :
                        (x + 0x7fffu + ((x >> 16) & 1u)) >> 16;
                    CHECK_EQ(w.threads[i].gpr[0], i & 1 ? x : h);
                    CHECK_EQ(w.threads[i].gpr[6], h);
                }
            }
        }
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
        for (unsigned r = 0; r < 16; ++r)
            for (auto& v : first.regs[r].lane) v = random();
        auto second = first;
        std::vector<fast::Op> ops;
        for (auto code : {Code::kWidenHalf, Code::kPack16, Code::kBfloat,
                          Code::kButterfly, Code::kPermute, Code::kSelect,
                          Code::kFma, Code::kFMul, Code::kFAdd}) {
            auto& op = ops.emplace_back();
            op.code = code;
            op.dst = 4 + static_cast<unsigned>(ops.size());
            op.guard = pass % 2 ? 0 : fast::kTrue;
            op.bytes = random() & 0x7777;
            op.aux = code == Code::kButterfly ? pass & 31 : (pass >> 1) & 1;
            if (code == Code::kSelect) op.condition = fast::kInvert;
            op.sat = op.arithmetic() && (pass & 4);
            for (unsigned j = 0; j < 3; ++j) op.src[j].value = j;
        }
        FastExecutionStats a, b;
        native(ops, first, nullptr, true, a, 1);
        portable(ops, second, nullptr, true, b, 1);
        CHECK_EQ(std::memcmp(first.regs, second.regs, sizeof(first.regs)), 0);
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

TEST(coalesced_widths_masks_and_aliasing) {
    if (std::endian::native != std::endian::little) return;
    MemoryService memory({});
    std::vector<std::uint8_t> bytes(1024);
    CHECK(!memory.setup_global(bytes.size()).failed());
    memory.set_global_backing(&bytes);
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        // R8...R11 and Ra={R2,R3} / {R6,R7}. For narrow sizes LDG.S and
        // STG.U see the same bytes but leave the destination zero/sign extended.
        for (unsigned sz = 0; sz <= 6; ++sz) {
            const auto info = mem_width_info(sz);
            const auto k = fx::kernel({
                {0x0000000402087981, 0x000fca000c1e1100ULL | (sz << 9)},
                {0x0000000806007986, 0x000fca000c101104ULL | ((sz < 4 ? sz & ~1u : sz) << 9)},
                {0xfffff00402028981, 0x000fca000c1e1900}, // @!P0 LDG.E R2,[{R2,R3}-16]
                fx::stop}, arch);
            const auto plan = fast::Program::build(k, fx::options(FastBackend::kSimd));
            CHECK(plan != nullptr);
            if (!plan) continue;
            WarpState warp;
            FastExecutionStats stats;
            for (unsigned i = 0; i < 512; ++i) {
                bytes[i] = static_cast<std::uint8_t>(0x80 + i * 17);
                bytes[i + 512] = 0;
            }
            for (unsigned lane = 0; lane < 32; ++lane) {
                auto& t = warp.threads[lane];
                t.gpr[2] = lane * info.bytes;
                t.gpr[6] = t.gpr[2] + 512;
            }
            CHECK_EQ(plan->execute(warp, 0, ~0u, 1, stats, &memory), 1u);
            CHECK_EQ(plan->execute(warp, 16, ~0u, 1, stats, &memory), 1u);
            CHECK(std::equal(bytes.begin(), bytes.begin() + 32 * info.bytes, bytes.begin() + 512));
            auto& r = warp.threads[0].gpr;
            if (sz == 0) CHECK_EQ(r[8], 0x80u);
            if (sz == 1) CHECK_EQ(r[8], 0xffffff80u);
            if (sz == 2) CHECK_EQ(r[8], 0x9180u);
            if (sz == 3) CHECK_EQ(r[8], 0xffff9180u);
            for (unsigned i = 0; i < 32; ++i) {
                auto& t = warp.threads[i];
                t.gpr[2] = i * 4 + 16;
                t.pred[0] = i == 0 || i >= 29;
            }
            CHECK_EQ(plan->execute(warp, 32, ~0u, 1, stats, &memory), 1u);
            CHECK_EQ(stats.coalesced_instructions, 3u);
            for (unsigned i = 0; i < 32; ++i) {
                const auto& t = warp.threads[i];
                std::uint32_t expected;
                std::memcpy(&expected, bytes.data() + 4 * i, 4);
                CHECK_EQ(t.gpr[2], t.pred[0] ? i * 4 + 16 : expected);
                CHECK_EQ(t.pc, 48u);
            }
        }
    }
}

TEST(global_broadcast_reads_one_value_and_preserves_masked_lanes) {
    if (std::endian::native != std::endian::little) return;
    MemoryService memory({});
    std::vector<std::uint8_t> bytes(64, 0xa5);
    CHECK(!memory.setup_global(bytes.size()).failed());
    memory.set_global_backing(&bytes);
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned sz = 0; sz <= 6; ++sz) {
            const auto k = fx::kernel({
                {0x0000000402087981, 0x000fca000c1e1100ULL | (sz << 9)},
                {0x0000000806007986, 0x000fca000c101104ULL | ((sz < 4 ? sz & ~1u : sz) << 9)},
                fx::stop}, arch);
            const auto plan = fast::Program::build(k, fx::options(FastBackend::kSimd));
            CHECK(plan != nullptr);
            if (!plan) continue;
            const std::uint32_t expected[] = {0xa5, 0xffffffa5, 0xa5a5, 0xffffa5a5,
                                               0xa5a5a5a5, 0xa5a5a5a5, 0xa5a5a5a5};
            for (const auto mask : {~0u, 0xa0005140u}) {
                WarpState warp;
                for (auto& t : warp.threads) t.gpr[2] = 16;
                FastExecutionStats stats;
                const auto before = memory.total_global_reads();
                CHECK_EQ(plan->execute(warp, 0, mask, 2, stats, &memory), 1u);
                CHECK_EQ(memory.total_global_reads(), before + 1);
                CHECK_EQ(stats.coalesced_instructions, 1u); // never merge colliding stores
                for (unsigned lane = 0; lane < 32; ++lane) {
                    const auto& t = warp.threads[lane];
                    const bool live = (mask >> lane) & 1;
                    CHECK_EQ(t.pc, live ? 16u : 0u);
                    for (unsigned i = 0; i < 4; ++i)
                        CHECK_EQ(t.gpr[8 + i], live && i * 4 < mem_width_info(sz).bytes ?
                                 expected[sz] : 0u);
                }
            }
            WarpState mismatch;
            FastExecutionStats stats;
            mismatch.threads[31].gpr[2] = 16;
            CHECK_EQ(plan->execute(mismatch, 0, ~0u, 1, stats, &memory), 0u);
            for (auto& t : mismatch.threads) t.gpr[2] = 64;
            CHECK_EQ(plan->execute(mismatch, 0, ~0u, 1, stats, &memory), 0u);
            for (const auto& t : mismatch.threads) CHECK_EQ(t.gpr[8], 0u);
        }
    }
    CHECK(bytes == std::vector<std::uint8_t>(64, 0xa5));
}

TEST(strided_memory_transfers_preserve_gaps_and_decline_oob) {
    if (std::endian::native != std::endian::little) return;
    MemoryService memory({});
    std::vector<std::uint8_t> bytes(4608);
    CHECK(memory.setup_global(bytes.size()).ok());
    memory.set_global_backing(&bytes);
    constexpr unsigned mask = 0x7ffffffcu;
    for (unsigned sz : {0u, 2u, 4u, 5u, 6u}) {
        const auto width = mem_width_info(sz).bytes;
        const auto k = fx::kernel({
            {0x0000000402087981, 0x000fca000c1e1100ULL | (sz << 9)},
            {0x0000000806007986, 0x000fca000c101104ULL | (sz << 9)}, fx::stop});
        const auto plan = fast::Program::build(k, fx::options(FastBackend::kSimd));
        CHECK(plan != nullptr);
        if (!plan) continue;
        for (unsigned stride : {2u * width, 3u * width, 4u * width, 17u * width}) {
            // Keep the widest stride within both halves of the allocation.
            if (stride > 64) continue;
            WarpState w;
            FastExecutionStats stats;
            for (unsigned i = 0; i < bytes.size(); ++i)
                bytes[i] = static_cast<std::uint8_t>(i * 17 + i / 29);
            auto expected = bytes;
            for (unsigned lane = 0; lane < 32; ++lane) {
                auto& t = w.threads[lane];
                const auto src = t.gpr[2] = 496 + lane * stride;
                const auto dst = t.gpr[6] = 2544 + lane * stride;
                if (mask & (1u << lane))
                    std::memcpy(expected.data() + dst, bytes.data() + src, width);
            }
            CHECK_EQ(plan->execute(w, 0, mask, 1, stats, &memory), 1u);
            CHECK_EQ(plan->execute(w, 16, mask, 1, stats, &memory), 1u);
            CHECK(bytes == expected);
            CHECK_EQ(stats.coalesced_instructions, 2u);
            for (unsigned lane = 0; lane < 32; ++lane)
                w.threads[lane].gpr[6] = bytes.size() - (31 - lane) * stride;
            CHECK_EQ(plan->execute(w, 16, ~0u, 1, stats, &memory), 0u);
            CHECK(bytes == expected);
            CHECK_EQ(stats.coalesced_instructions, 2u);
        }
    }
}

TEST(indexed_global_transfers_preserve_lane_order_and_sparse_masks) {
    if (std::endian::native != std::endian::little) return;
    MemoryService memory({});
    std::vector<std::uint8_t> bytes(4096);
    CHECK(memory.setup_global(bytes.size()).ok());
    memory.set_global_backing(&bytes);
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned sz = 0; sz <= 6; ++sz) {
            const auto info = mem_width_info(sz);
            // A negative displacement, permuted addresses and an LDG
            // destination that overwrites its own address pair.
            const auto k = fx::kernel({
                {0xfffff00408087981, 0x000fca000c1e1100ULL | (sz << 9)},
                {0x0000100806007986, 0x000fca000c101104ULL | ((sz < 4 ? sz & ~1u : sz) << 9)},
                fx::stop}, arch);
            const auto plan = fast::Program::build(k, fx::options(FastBackend::kSimd));
            CHECK(plan != nullptr);
            if (!plan) continue;
            for (auto mask : {~0u, 0x80000003u, 0x41f7ce38u}) {
                WarpState w;
                FastExecutionStats stats;
                for (unsigned i = 0; i < bytes.size(); ++i)
                    bytes[i] = static_cast<std::uint8_t>(i * 7 + i / 13);
                auto expected = bytes;
                for (unsigned i = 0; i < 32; ++i) {
                    auto& t = w.threads[i];
                    const auto src = (i * 53 % 127) * 16;
                    const auto dst = 2048 + (i * 47 % 127) * 16;
                    t.gpr[8] = src + 16;
                    t.gpr[6] = dst - 16;
                    if ((mask >> i) & 1)
                        std::memcpy(expected.data() + dst, bytes.data() + src, info.bytes);
                }
                const auto reads = memory.total_global_reads(), writes = memory.total_global_writes();
                CHECK_EQ(plan->execute(w, 0, mask, 1, stats, &memory), 1u);
                CHECK_EQ(plan->execute(w, 16, mask, 1, stats, &memory), 1u);
                CHECK_EQ(memory.total_global_reads(), reads + 1);
                CHECK_EQ(memory.total_global_writes(), writes + 1);
                CHECK_EQ(stats.coalesced_instructions, 2u);
                CHECK(bytes == expected);
                for (unsigned i = 0; i < 32; ++i) {
                    const auto src = (i * 53 % 127) * 16;
                    auto& t = w.threads[i];
                    if (!((mask >> i) & 1)) {
                        CHECK_EQ(t.gpr[8], src + 16);
                        continue;
                    }
                    MemValue v{};
                    CHECK(MemoryService::lds(bytes, src, 0, info, v).ok());
                    for (unsigned j = 0; j * 4 < info.bytes; ++j)
                        CHECK_EQ(t.gpr[8 + j], v[j]);
                }
            }
        }
    }
}

TEST(indexed_global_transfer_preflights_the_final_lane) {
    MemoryService memory({});
    std::vector<std::uint8_t> bytes(1024, 0x9d);
    CHECK(memory.setup_global(bytes.size()).ok());
    memory.set_global_backing(&bytes);
    const auto before = bytes;
    std::array<std::uint8_t, 12> payload{};
    const auto input = payload;
    for (auto bad : {3ull, 1024ull, ~0ull}) {
        const std::array<std::uint64_t, 3> addresses{512, 4, bad};
        for (bool store : {false, true}) {
            CHECK(!memory.global_indexed_transfer(addresses, payload, 4, store).ok());
            CHECK(payload == input);
            CHECK(bytes == before);
        }
    }
    const std::array<std::uint64_t, 3> valid{512, 4, 8};
    CHECK(!memory.global_indexed_transfer(valid, payload, 8, false).ok());
    CHECK(!memory.global_indexed_transfer(valid, payload, 0, true).ok());
    CHECK_EQ(memory.total_global_reads() + memory.total_global_writes(), 0u);
}

TEST(coalesced_decline_is_side_effect_free) {
    if (std::endian::native != std::endian::little) return;
    MemoryService memory({});
    std::vector<std::uint8_t> bytes(128);
    CHECK(!memory.setup_global(bytes.size()).failed());
    memory.set_global_backing(&bytes);
    const auto k = fx::kernel({
        {0x0000000b06007986, 0x000fca000c101904}, // STG.E [R6],R11
        {0x0000000402007981, 0x000fca000c1ef900}, // LDG.E.STRONG.GPU
        fx::stop});
    auto opts = fx::options(FastBackend::kSimd);
    const auto plan = fast::Program::build(k, opts);
    CHECK(plan != nullptr);
    if (!plan) return;
    WarpState w;
    FastExecutionStats stats;
    for (unsigned i = 0; i < 32; ++i) {
        w.threads[i].gpr[2] = i * 4;
        w.threads[i].gpr[6] = i * 4;
        w.threads[i].gpr[11] = ~i;
    }
    auto decline = [&](unsigned mask) {
        CHECK_EQ(plan->execute(w, 0, mask, 1, stats, &memory), 0u);
    };
    w.threads[31].gpr[6] = 128;
    decline(0xfffffdf0u);
    w.threads[31].gpr[6] = 124;
    w.threads[7].gpr[6] = 0;
    decline(~0u);
    w.threads[7].gpr[6] = 28;
    w.ur[4] = 1;
    decline(~0u);
    w.ur[4] = 0;
    CHECK_EQ(plan->execute(w, 16, ~0u, 1, stats, &memory), 0u);
    for (auto& t : w.threads) ++t.gpr[6];
    decline(~0u);
    for (auto& t : w.threads) t.gpr[6] += 3;
    decline(~0u);
    CHECK_EQ(stats.coalesced_instructions, 0u);
    CHECK(bytes == std::vector<std::uint8_t>(128));
    for (const auto& t : w.threads) CHECK_EQ(t.pc, 0u);
}

TEST(contiguous_grid_parameters_coalesce_reads_but_reject_writes) {
    // The parameter alias accepts a coalesced LDG. STG must still be
    // retried per lane, preserving its precise read-only fault.
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto slot = arch == Architecture::kSm90 ? 0x00006600ff027b82ULL :
                                                       0x0000d200ff027b82ULL;
        auto k = fx::kernel({
            fx::tid,
            {slot,               0x000fca0000000a00}, // LDC.64 R2,c[0][ABI slot]
            {0x0000000400027825, 0x000fca00078e0202}, // IMAD.WIDE R2,R0,4,R2
            {0x0000000402047981, 0x000fca000c1e1900}, // LDG.E R4,[R2]
            {0x0000000402007986, 0x000fca000c101904}, // STG.E [R2],R4
            fx::stop}, arch);
        k.meta.cbank_param_size = 128;
        LaunchEnv env;
        env.block[0] = 32;
        std::vector<std::uint8_t> params(128), bytes(128, 0xab);
        for (unsigned i = 0; i < 32; ++i)
            std::memcpy(params.data() + i * 4, &i, 4);
        for (auto backend : {FastBackend::kScalar, FastBackend::kSimd, FastBackend::kLlvm}) {
            auto opts = fx::options(backend);
            opts.memory.global = &bytes;
            opts.memory.params = &params;
            const auto r = Interpreter::run_result(k, env, opts);
            CHECK(r.fault && r.fault->pc() == 64);
            CHECK(r.fault && r.fault->kind() == FaultKind::kIllegalMemoryAccess);
            const bool accelerated = backend != FastBackend::kScalar &&
                                     std::endian::native == std::endian::little;
            CHECK_EQ(r.fast_stats.coalesced_instructions, accelerated ? 1u : 0u);
            CHECK_EQ(r.dynamic_instructions, 4u);
            CHECK(bytes == std::vector<std::uint8_t>(128, 0xab));
            CHECK_EQ(r.ctas.size(), 1u);
            if (r.ctas.empty()) continue;
            for (unsigned i = 0; i < 32; ++i)
                CHECK_EQ(r.ctas[0].warps[0].threads[i].gpr[4], i);
        }
    }
}

TEST(coalesced_fallback_preserves_scalar_partial_stores_and_fault_pc) {
    const auto k = fx::kernel({
        fx::tid,
        {0x000000ff00067211, 0x000fca00078e10ff}, // LEA R6,R0,RZ,2
        {0x0000000006007986, 0x000fca000c101904}, // STG.E [R6],R0
        fx::stop});
    LaunchEnv env;
    env.block[0] = 53;
    for (unsigned words : {8u, 40u, 53u}) {
        std::vector<std::uint8_t> expected(words * 4, 0xaa);
        auto actual = expected;
        auto opts = fx::options(FastBackend::kScalar);
        opts.memory.global = &expected;
        auto a = Interpreter::run_result(k, env, opts);
        opts.memory.global = &actual;
        opts.fast_backend = FastBackend::kSimd;
        const auto b = Interpreter::run_result(k, env, opts);
        CHECK(a.fault.has_value() == (words < 53));
        CHECK(a.fault.has_value() == b.fault.has_value());
        if (a.fault && b.fault) {
            CHECK(a.fault->kind() == b.fault->kind());
            CHECK(a.fault->pc() == b.fault->pc());
        }
        CHECK(actual == expected);
        CHECK_EQ(actual.back(), 0u);
        CHECK_EQ(actual[actual.size() - 4], words - 1);
        // With a fault in warp 1, warp 0 can retire its final EXIT between
        // warp 1's successful prefix and scalar store retry. Permit exactly
        // that one issue. All other PCs, registers and masks must match.
        if (words == 40 && b.dynamic_instructions == a.dynamic_instructions + 1) {
            ++a.dynamic_instructions;
            for (auto& t : a.ctas[0].warps[0].threads) {
                CHECK_EQ(t.pc, 48u);
                t.pc += 16;
                t.active = false;
                t.exited = true;
            }
        }
        CHECK(fx::same_state(a, b));
        if (std::endian::native == std::endian::little)
            CHECK_EQ(b.fast_stats.coalesced_instructions, words / 32 + (words == 53));
    }
}

TEST(failed_store_cannot_release_the_next_warp_through_a_barrier) {
    const auto k = fx::kernel({
        fx::tid,
        {0x000000ff00067211, 0x000fca00078e10ff}, // LEA R6,R0,RZ,2
        {0x0000000006007986, 0x000fca000c101904}, // STG.E [R6],R0
        {0x0000000000007b1d, 0x000fca0000000000}, // BAR.SYNC 0
        {0x0000000106007986, 0x000fca000c101904}, // STG.E [R6],R1
        fx::stop});
    LaunchEnv env;
    env.block[0] = 64;
    for (auto backend : backends) {
        auto opts = fx::options(backend);
        std::vector<std::uint8_t> bytes(40 * 4, 0xaa);
        opts.memory.global = &bytes;
        const auto result = Interpreter::run_result(k, env, opts);
        CHECK(result.fault);
        if (!result.fault) continue;
        CHECK_EQ(result.fault->pc().value_or(~0u), 32u);
        CHECK_EQ(result.fault->warp().value_or(~0u), 1u);
        for (unsigned i = 0; i < 40; ++i) {
            std::uint32_t word;
            std::memcpy(&word, bytes.data() + i * 4, 4);
            CHECK_EQ(word, i);
        }
    }
}

TEST(broadcast_direct_constants_and_uniform_registers) {
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto uniform = arch == Architecture::kSm90
            ? Word128{0x0000820000047ab9, 0x000fca0000000a00} // ULDC.64 UR4,c[0][0x208]
            : Word128{0x00006b00ff0477ac, 0x000fca0008000a00}; // LDCU.64 UR4,c[0][0x358]
        const auto k = fx::kernel({
            {0x0000e000ff027b82, 0x000fca0000000a00}, // LDC.64 R2,c[0][0x380]
            uniform,
            {0x0000e00002007b82, 0x000fca0000000800}, // dynamic Ra
            {0x0000e000ff020b82, 0x000fca0000000a00}, // @P0
            fx::stop}, arch);
        auto opts = fx::options(FastBackend::kSimd);
        const auto plan = fast::Program::build(k, opts);
        CHECK(plan != nullptr);
        if (!plan) continue;
        // Reusing a plan with a different launch must see its own constants.
        for (unsigned seed : {0x01020304u, 0xaabbccddu}) {
            MemoryService memory({});
            const unsigned a[]{seed, ~seed}, b[]{seed + 1, seed - 1};
            CHECK(memory.write_constant(0x380, a, sizeof(a)).ok());
            const auto constant = arch == Architecture::kSm90 ? 0x208 : 0x358;
            CHECK(memory.write_constant(constant, b, sizeof(b)).ok());
            FastExecutionStats stats;
            WarpState w;
            constexpr unsigned mask = 0x4567abcd;
            CHECK_EQ(plan->execute(w, 0, mask, 1, stats, &memory), 1u);
            CHECK_EQ(plan->execute(w, 16, mask, 1, stats, &memory), 1u);
            CHECK_EQ(plan->execute(w, 32, mask, 1, stats, &memory), 0u);
            CHECK_EQ(plan->execute(w, 48, mask, 1, stats, &memory), 0u);
            CHECK_EQ(stats.broadcast_instructions, 2u);
            CHECK_EQ(w.ur[4], b[0]);
            CHECK_EQ(w.ur[5], b[1]);
            for (unsigned i = 0; i < 32; ++i) {
                const bool enabled = mask & (1u << i);
                CHECK_EQ(w.threads[i].gpr[2], enabled ? a[0] : 0u);
                CHECK_EQ(w.threads[i].gpr[3], enabled ? a[1] : 0u);
                CHECK_EQ(w.threads[i].pc, enabled ? 32u : 0u);
            }
        }
        opts.model.l2 = L2Mode::kFunctionalEvents;
        CHECK(!fast::Program::build(k, opts));
    }
}

TEST(coordinates_follow_grid_shape_and_runtime_cta_overrides) {
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            fx::tid,
            {0x0000000000017919, 0x000fca0000002200}, // S2R R1,SR_TID.Y
            {0x0000000000027919, 0x000fca0000002300}, // S2R R2,SR_TID.Z
            {0x0000000000037919, 0x000fca0000002500}, // S2R R3,SR_CTAID.X
            {0x0000000000047919, 0x000fca0000002600}, // S2R R4,SR_CTAID.Y
            {0x0000000000057919, 0x000fca0000002700}, // S2R R5,SR_CTAID.Z
            {0x0000000000067919, 0x000fca0000000000}, // S2R R6,SR_LANEID
            {0x00000000000479c3, 0x000e220000002500}, // S2UR UR4,SR_CTAID.X
            {0x00000000000579c3, 0x000e220000002600}, // S2UR UR5,SR_CTAID.Y
            {0x00000000000679c3, 0x000e220000002700}, // S2UR UR6,SR_CTAID.Z
            fx::stop}, arch);
        const auto opts = fx::options(FastBackend::kSimd);
        auto plan = fast::Program::build(k, opts);
        CHECK(plan != nullptr);
        if (!plan) continue;
        for (unsigned width : {7u, 8u, 33u, 64u}) {
            LaunchEnv env;
            env.grid = {4, 3, 2};
            env.block = {width, 3, 4};
            CtaState cta;
            cta.coordinate_override[0] = 17;
            WarpState w;
            w.warp_id = 1;
            w.cta_id = 23;
            w.threads[10].active = false;
            constexpr std::uint32_t mask = ~(1u << 10);
            FastExecutionStats stats;
            CHECK_EQ(plan->execute(w, 0, mask, 7, stats), 0u);
            CHECK_EQ(plan->execute(w, 0, mask, 10, stats, nullptr, &env, &cta), 10u);
            CHECK_EQ(stats.simd_instructions, 7u);
            CHECK_EQ(w.ur[4], 17u);
            CHECK_EQ(w.ur[5], 2u);
            CHECK_EQ(w.ur[6], 1u);
            for (unsigned i = 0; i < 32; ++i) {
                const auto& t = w.threads[i];
                if (i == 10) {
                    CHECK_EQ(t.pc, 0u);
                    CHECK_EQ(t.gpr[3], 0u);
                    continue;
                }
                CHECK_EQ(t.pc, 160u);
                CHECK_EQ(t.gpr[0], (i + 32) % width);
                CHECK_EQ(t.gpr[1], ((i + 32) / width) % 3);
                CHECK_EQ(t.gpr[2], (i + 32) / (3 * width));
                CHECK_EQ(t.gpr[3], 17u);
                CHECK_EQ(t.gpr[4], 2u);
                CHECK_EQ(t.gpr[5], 1u);
                CHECK_EQ(t.gpr[6], i);
            }
        }
    }
}

TEST(memory_alu_sequence_commits_only_the_valid_prefix) {
    const auto k = fx::kernel({
        {0x0000e000ff027b82, 0x000fca0000000a00}, // LDC.64 R2,c[0][0x380]
        fx::one, fx::half, fx::add,
        {0x00006b00ff0477ac, 0x000fca0008000a00}, // LDCU.64 UR4,c[0][0x358]
        {0x0000000b06007986, 0x000fca000c101904}, // STG.E [R6],R11
        fx::stop});
    auto plan = fast::Program::build(k, fx::options(FastBackend::kSimd));
    CHECK(plan != nullptr);
    if (!plan) return;
    MemoryService memory({});
    std::vector<std::uint8_t> bytes(124, 0x5e); // lane 31 would fault
    CHECK(memory.setup_global(bytes.size()).ok());
    memory.set_global_backing(&bytes);
    for (auto remaining : {1u, 2u, 4u, 5u, 6u, 9u}) {
        WarpState w;
        FastExecutionStats stats;
        for (unsigned lane = 0; lane < 32; ++lane) w.threads[lane].gpr[6] = lane * 4;
        const unsigned expected = remaining < 4 ? 1 : std::min(5u, remaining);
        CHECK_EQ(plan->execute(w, 0, ~0u, remaining, stats, &memory), expected);
        CHECK_EQ(stats.broadcast_instructions, expected == 5 ? 2u : 1u);
        CHECK_EQ(stats.simd_instructions, expected >= 4 ? 3u : 0u);
        CHECK_EQ(stats.coalesced_instructions, 0u);
        CHECK(std::all_of(bytes.begin(), bytes.end(), [](auto v) { return v == 0x5e; }));
        for (const auto& t : w.threads) {
            CHECK_EQ(t.pc, expected * 16);
            CHECK_EQ(t.gpr[4], expected >= 4 ? 1u : 0u);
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

    // Predicate-writing adds, carry chains, and control flow remain on the
    // scalar issue path even when adjacent to other ALU words.
    const auto flags = fx::kernel({
        {0x0000000100047210, 0x000fca0007f1e0ff}, // IADD3 R4,P0,PT,R0,R1,RZ
        {0x0000000100047210, 0x000fca00001024ff}, // IADD3.X ...
        fx::stop});
    CHECK(!fast::Program::build(flags, opts));
    opts.mode = ExecutionMode::kPrecise;
    CHECK(!fast::Program::build(k, opts));
    opts.mode = ExecutionMode::kMechanism;
    CHECK(!fast::Program::build(k, opts));
}

}  // namespace

int main() { return semu_test::run_all("simd"); }
