#include <semu/interpreter/fast.hpp>

#include <algorithm>
#include <bit>
#include <cstring>
#include <random>

#include "simd_fixture.hpp"
#include "test_framework.hpp"

namespace {

using namespace semu;
namespace fx = semu_test::simd;
constexpr FastBackend backends[] = {FastBackend::kSimd, FastBackend::kLlvm};

void check_issues(const FastExecutionStats& stats, FastBackend backend,
                  std::uint64_t expected) {
    const bool jit = backend == FastBackend::kLlvm && fast::llvm_available();
    CHECK_EQ(stats.jit_instructions, jit ? expected : 0);
    CHECK_EQ(stats.simd_instructions, jit ? 0 : expected);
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
            check_issues(actual.fast_stats, backend, 30 * ((threads + 31) / 32));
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
            check_issues(stats, exceptional ? FastBackend::kSimd : backend,
                         relaxed ? 11u : 10u);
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
            check_issues(result.fast_stats, backend, 8);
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
    decline(0xfffffdf0u);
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

TEST(coalesced_fallback_preserves_scalar_partial_stores_and_fault_pc) {
    const auto k = fx::kernel({
        fx::tid,
        {0x000000ff00067211, 0x000fca00078e10ff}, // LEA R6,R0,RZ,2
        {0x0000000006007986, 0x000fca000c101904}, // STG.E [R6],R0
        fx::stop});
    LaunchEnv env;
    env.block[0] = 53;
    for (unsigned words : {40u, 53u}) {
        std::vector<std::uint8_t> expected(words * 4, 0xaa);
        auto actual = expected;
        auto opts = fx::options(FastBackend::kScalar);
        opts.memory.global = &expected;
        const auto a = Interpreter::run_result(k, env, opts);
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
        CHECK(fx::same_state(a, b));
        if (std::endian::native == std::endian::little)
            CHECK_EQ(b.fast_stats.coalesced_instructions, words < 53 ? 1u : 2u);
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
    CHECK_EQ(observed.fast_stats.simd_instructions, 0u);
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
