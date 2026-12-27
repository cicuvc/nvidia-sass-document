#include <algorithm>
#include <atomic>
#include <bit>
#include <cfenv>
#include <cstring>
#include <thread>

#if defined(__SSE2__)
#include <xmmintrin.h>
#endif

#include "../src/interpreter/common/host_workers.hpp"
#include "../src/interpreter/common/ready_warps.hpp"
#include "../src/interpreter/fast/cta_broadcast.hpp"
#include "simd_fixture.hpp"
#include "test_framework.hpp"

namespace {

using namespace semu;
namespace fx = semu_test::simd;

constexpr Word128 ctaid{0x0000000000007919, 0x000fca0000002500};  // S2R R0,SR_CTAID.X
constexpr Word128 lea{0x000000ff00067211, 0x000fca00078e10ff};    // LEA R6,R0,RZ,2
constexpr Word128 stg{0x0000000406007986, 0x000fca000c101904};    // STG.E [R6],R4
constexpr Word128 sts{0x00040004ff007388, 0x000fca0000000800};    // STS [RZ+0x400],R4
constexpr Word128 lds{0x00040000ff037984, 0x000fca0000000800};    // LDS R3,[RZ+0x400]

TEST(full_constant_bank_preserves_driver_slots_and_rejects_ambiguous_inputs) {
    // The first instruction of m2_smoke.cubin reads the ABI stack pointer.
    const Word128 stack{0x0000df00ff017b82, 0x000fe20000000800};
    const auto k = fx::kernel({stack, fx::stop});
    std::vector<std::uint8_t> bank(0x10000);
    constexpr std::uint32_t value = 0x1234abcd;
    std::memcpy(bank.data() + architecture_info(k.architecture).stack_pointer,
                &value, sizeof(value));
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast, ExecutionMode::kMechanism}) {
        RunOptions options;
        options.mode = mode;
        options.memory.constant0 = bank;
        auto result = Interpreter::run_result(k, {}, options);
        CHECK(!result.fault);
        if (!result.fault) CHECK_EQ(result.ctas[0].warps[0].threads[0].gpr[1], value);
        options.memory.constant0 = options.memory.constant0.first(0xffff);
        CHECK(Interpreter::run_result(k, {}, options).fault.has_value());
        std::vector<std::uint8_t> extra;
        options.memory.constant0 = bank;
        options.memory.params = &extra;
        CHECK(Interpreter::run_result(k, {}, options).fault.has_value());
    }
}

TEST(mechanism_rejects_zero_clock_rate) {
    RunOptions opts;
    opts.mode = ExecutionMode::kMechanism;
    opts.mechanism.clock_khz = 0;
    CHECK(Interpreter::run_result(fx::kernel({fx::stop}), {}, opts).fault.has_value());
}

std::vector<Word128> single_writer() {
    // Each CTA loads one float using its own index. Only thread 37
    // (warp 1, lane 5) survives the comparison and writes the result.
    return {ctaid, lea,
            {0x0000000406027981, 0x000ea2000c1e1900}, // LDG.E R2, desc[UR4][R6.64]
            {0x0000000000047919, 0x000e240000002100}, // S2R R4, SR_TID.X
            {0x000000250400780c, 0x001fe20003f05070}, // ISETP.NE.U32 P0, R4, 37
            {0x0000000202057221, 0x004fd80000000000}, // FADD R5, R2, R2
            {0x000000000000094d, 0x000fea0003800000}, // @P0 EXIT
            {0x0000000506007986, 0x000fe2000c101904}, // STG.E desc[UR4][R6.64], R5
            fx::stop};
}

TEST(borrowed_global_subspan_has_independent_bounds_and_replays_once) {
    if (std::endian::native != std::endian::little) return;
    LaunchEnv env;
    env.block[0] = 64;
    const auto k = fx::kernel(single_writer());
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast, ExecutionMode::kMechanism}) {
        RunOptions opts;
        opts.mode = mode;
        std::vector<std::uint8_t> bytes{0xaa, 0, 0, 0x80, 0x3f, 0xbb};
        auto view = std::span{bytes}.subspan(1, 4);
        opts.memory.global_view = view;
        CHECK(opts.memory.enabled());
        std::vector<CtaState> final_state;
        CHECK(Interpreter::step_consistent(k, env, opts, &final_state));
        // A second execution on the same buffer would produce 4.0.
        CHECK(bytes == (std::vector<std::uint8_t>{0xaa, 0, 0, 0, 0x40, 0xbb}));
        opts.memory.global = &bytes;
        CHECK(Interpreter::run_result(k, env, opts).fault.has_value());
        opts.memory.global = nullptr;
        for (std::size_t length : {0, 3}) {
            opts.memory.global_view = view.first(length);
            CHECK(Interpreter::run_result(k, env, opts).fault.has_value());
        }
        CHECK_EQ(bytes.front(), 0xaa);
        CHECK_EQ(bytes.back(), 0xbb);
    }
}

TEST(launch_and_debug_steps_isolate_host_floating_point_state) {
    if (std::endian::native != std::endian::little) return;
    const auto k = fx::kernel(single_writer());
    LaunchEnv env;
    env.grid[0] = 4;
    env.block[0] = 64;
    const std::uint32_t input[]{1, 0x80000002, 0x7f7fffff, 0xff7fffff};
    const std::uint32_t doubled[]{2, 0x80000004, 0x7f800000, 0xff800000};
    std::vector<std::uint8_t> bytes(sizeof(input));
    std::fenv_t caller{};
    CHECK_EQ(std::fegetenv(&caller), 0);
    CHECK_EQ(std::fesetenv(FE_DFL_ENV), 0);
    CHECK_EQ(std::fesetround(FE_DOWNWARD), 0);
    CHECK_EQ(std::feraiseexcept(FE_DIVBYZERO), 0);
#if defined(__SSE2__)
    const auto mxcsr = _mm_getcsr() | _MM_FLUSH_ZERO_ON;
    _mm_setcsr(mxcsr);
#endif
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast, ExecutionMode::kMechanism}) {
        RunOptions opts;
        opts.mode = mode;
        opts.worker_count = 3;
        opts.memory.global = &bytes;
        std::memcpy(bytes.data(), input, sizeof(input));
        std::vector<CtaState> final;
        CHECK(Interpreter::step_consistent(k, env, opts, &final));
        CHECK_EQ(std::memcmp(bytes.data(), doubled, sizeof(doubled)), 0);
        CHECK_EQ(std::fegetround(), FE_DOWNWARD);
        CHECK_EQ(std::fetestexcept(FE_ALL_EXCEPT), FE_DIVBYZERO);
#if defined(__SSE2__)
        CHECK_EQ(_mm_getcsr(), mxcsr);
#endif
    }
    CHECK_EQ(std::fesetenv(&caller), 0);
}

TEST(cta_broadcast_preserves_issue_counts_and_exceptional_lanes) {
    if (std::endian::native != std::endian::little) return;
    LaunchEnv env;
    env.grid[0] = 13;
    env.block[0] = 96;
    const std::uint32_t source[] = {
        0x3f800000, 0x40000000, 0x40400000, 0xc0700000, 0x7f800000, 0x80000001, 0x7fa50000,
        0x80000000, 0x00000001, 0, 0x7f7fffff, 0x00800000, 0xff800000};
    std::vector<std::uint8_t> before(sizeof(source));
    std::memcpy(before.data(), source, before.size());
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel(single_writer(), arch);
        auto expected = before;
        auto opts = fx::options(FastBackend::kScalar);
        opts.worker_count = 1;
        opts.fast_fp_fallback = FastFpFallback::kExceptional;
        opts.memory.global = &expected;
        const auto ref = Interpreter::run_result(k, env, opts);
        CHECK(!ref.fault);
        CHECK_EQ(ref.dynamic_instructions, 13u * (7 * 3 + 2));
        CHECK_EQ(ref.fast_stats.fast_fp_ops + ref.fast_stats.precise_fallback_ops, 13u * 96);
        CHECK(ref.fast_stats.precise_fallback_ops != 0);
        for (const auto backend : {FastBackend::kSimd, FastBackend::kLlvm}) {
            opts.fast_backend = backend;
            opts.retain_cta_state = false;
            const auto batch = fast::CtaBroadcast::lower(k, env, opts);
            CHECK(batch && batch->issues() == 23);
            for (int workers : {1, 4}) {
                auto actual = before;
                if (workers == 1) {
                    opts.memory.global_view.reset();
                    opts.memory.global = &actual;
                } else {
                    opts.memory.global = nullptr;
                    opts.memory.global_view = actual;
                }
                opts.worker_count = workers;
                const auto result = Interpreter::run_result(k, env, opts);
                CHECK(!result.fault && result.ctas.empty() && actual == expected);
                CHECK_EQ(result.dynamic_instructions, ref.dynamic_instructions);
                CHECK_EQ(result.fast_stats.fast_fp_ops, ref.fast_stats.fast_fp_ops);
                CHECK_EQ(result.fast_stats.precise_fallback_ops, ref.fast_stats.precise_fallback_ops);
                CHECK_EQ(result.fast_stats.coalesced_instructions, 13u * 4);
                CHECK_EQ(result.fast_stats.simd_instructions + result.fast_stats.jit_instructions,
                         13u * 3 * 5);
            }
        }
    }
}

TEST(cta_broadcast_requires_one_writer_and_uniform_data) {
    if (std::endian::native != std::endian::little) return;
    LaunchEnv env;
    env.block[0] = 64;
    auto opts = fx::options(FastBackend::kSimd);
    std::vector<std::uint8_t> global(64);
    opts.memory.global = &global;
    auto accepted = [&](const auto& words) {
        const auto k = fx::kernel(words);
        return fast::CtaBroadcast::lower(k, env, opts).has_value();
    };
    auto words = single_writer();
    CHECK(!accepted(words)); // snapshots must include all 64 lanes
    opts.retain_cta_state = false;
    CHECK(accepted(words));
    env.block[0] = 63;
    CHECK(!accepted(words));
    env.block[0] = 64;
    auto reject = [&](unsigned i, Word128 change) {
        auto other = words;
        other[i] = change;
        CHECK(!accepted(other));
    };
    reject(3, {0x0000000000047919, 0x000e240000000000}); // lane id repeats in each warp
    reject(4, {0x000000800400780c, 0x001fe20003f05070}); // zero survivors
    reject(4, {0x000000250400780c, 0x001fe20003f01070}); // multiple survivors
    reject(5, {0x0000000402057221, 0x004fd80000000000}); // FADD observes TID.X
    reject(5, {0x00000000040572ca, 0x000fca00000e0000}); // R2UR PT,UR5,R4 consumes TID.X
    reject(5, {0x00000000040773c4, 0x000fca000000c200}); // REDUX.SUM.S32 UR7,R4
    reject(5, fx::pred_fma);
    reject(5, stg); // earlier side effect
    reject(5, sts);
    reject(5, {0x000000040205738a, 0x000fca00001e0100}); // ATOM.E.ADD
    reject(6, {0x000000000000194d, 0x000fea0003800000}); // wrong predicate
    reject(7, {0x0000000506000986, 0x000fe2000c101904}); // predicated store
    reject(8, fx::one); // nonterminal store
}

TEST(cta_broadcast_preserves_fabric_callbacks_and_observer_counts) {
    struct Peer final : IMemoryFabric {
        unsigned reads = 0, writes = 0;
        std::optional<FabricAddress> route(FabricEndpoint, std::uint64_t address,
                                           std::uint64_t) const override {
            return FabricAddress{{1, 0}, address};
        }
        Status transact(const FabricRequest& request, MemValue& result) override {
            if (request.kind == AccessKind::kLoad) {
                result[0] = 0x3f800000;
                ++reads;
            } else {
                CHECK(request.kind == AccessKind::kStore && request.value[0] == 0x40000000);
                ++writes;
            }
            return Status::success();
        }
        Status fence(FabricEndpoint, AccessScope) override { return Status::success(); }
    } peer;
    const auto k = fx::kernel(single_writer());
    LaunchEnv env;
    env.block[0] = 64;
    auto opts = fx::options(FastBackend::kSimd);
    opts.worker_count = 1;
    opts.retain_cta_state = false;
    std::vector<std::uint8_t> bytes(4);
    opts.memory.global = &bytes;
    opts.memory.fabric = &peer;
    CHECK(!fast::CtaBroadcast::lower(k, env, opts));
    const auto routed = Interpreter::run_result(k, env, opts);
    CHECK(!routed.fault && bytes == std::vector<std::uint8_t>(4));
    CHECK_EQ(peer.reads, 64u);
    CHECK_EQ(peer.writes, 1u);
    CHECK_EQ(routed.fast_stats.coalesced_instructions, 0u);

    opts.memory.fabric = nullptr;
    opts.collect_hotspots = true;
    for (bool trace : {false, true}) {
        opts.report_trace = trace;
        const auto profile = Interpreter::run_result(k, env, opts);
        CHECK(!profile.fault && profile.ctas.empty());
        CHECK_EQ(profile.dynamic_instructions, 16u);
        CHECK_EQ(profile.trace.size(), trace ? 16u : 0u);
        CHECK_EQ(profile.pc_hotspots.size(), 9u);
        for (auto [pc, count] : profile.pc_hotspots)
            CHECK_EQ(count, pc < 112 ? 2u : 1u);
    }
}

TEST(cta_broadcast_retries_failed_loads_stores_and_partial_budgets) {
    if (std::endian::native != std::endian::little) return;
    const auto k = fx::kernel(single_writer());
    LaunchEnv env;
    env.block[0] = 64;
    env.grid[0] = 32;
    auto opts = fx::options(FastBackend::kSimd);
    opts.worker_count = 1;
    opts.retain_cta_state = false;
    auto bytes = std::vector<std::uint8_t>(32 * 4);
    opts.memory.global = &bytes;
    for (unsigned budget : {0u, 1u, 16u * 5, 16u * 5 + 14, 16u * 5 + 15, 16u * 32}) {
        // All complete CTAs and a final STG are visible. At 14 issues
        // the selected thread is still waiting to execute its store.
        opts.instruction_limit = budget;
        for (unsigned i = 0; i < 32; ++i) bytes[4 * i] = 1;
        const auto result = Interpreter::run_result(k, env, opts);
        CHECK_EQ(result.dynamic_instructions, budget);
        CHECK_EQ(result.limit_reached, budget != 16u * 32);
        const auto writes = budget / 16 + (budget % 16 == 15);
        for (unsigned i = 0; i < 32; ++i) CHECK_EQ(+bytes[i * 4], i < writes ? 2 : 1);
    }
    opts.instruction_limit = 50000;
    bytes.resize(28);
    const auto load = Interpreter::run_result(k, env, opts);
    CHECK(load.fault && load.fault->cta() == 7 && load.fault->pc() == 32 &&
          load.fault->warp() == 0);
    CHECK_EQ(load.fast_stats.coalesced_instructions, 7u * 3);
    auto other = single_writer();
    other[7].lo |= 0x100000000000; // STG at R6 + 16
    bytes.assign(4, 0x33);
    const auto bad_store = fx::kernel(other);
    const auto store = Interpreter::run_result(bad_store, env, opts);
    CHECK(store.fault && store.fault->cta() == 0 && store.fault->pc() == 112 &&
          store.fault->warp() == 1 && store.fault->active_mask() == 32);
    CHECK_EQ(store.fast_stats.coalesced_instructions, 2u);
    CHECK(bytes == std::vector<std::uint8_t>(4, 0x33));

    // Retry the declined CTA directly. No preferred path, issue count
    // or register state may survive the speculative work on warp 1.
    const auto plan = fast::Program::build(bad_store, opts);
    const auto batch = fast::CtaBroadcast::lower(bad_store, env, opts);
    CHECK(plan && batch);
    if (!plan || !batch) return;
    MemoryService memory({});
    CHECK(memory.setup_global(bytes.size()).ok());
    memory.set_global_backing(&bytes);
    CtaState cta;
    cta.warps.resize(2);
    auto& selected = cta.warps[1];
    selected.warp_id = 1;
    FastExecutionStats stats;
    CHECK(!batch->execute(cta, *plan, env, memory, stats));
    CHECK_EQ(stats.coalesced_instructions, 0u);
    CHECK_EQ(selected.issue_mask, 0u);
    CHECK_EQ(selected.preferred_lanes, 0u);
    CHECK_EQ(selected.threads[5].pc, 0u);
    CHECK_EQ(selected.threads[5].gpr[5], 0u);
}

TEST(cta_broadcast_clears_all_four_load_words_on_success_and_decline) {
    if (std::endian::native != std::endian::little) return;
    auto words = single_writer();
    words[2] = {0x0000000006f87381, 0x000fca00001e0d00}; // LDG.E.128 R248,[R6]
    words[5] = {0x000000fbfb057221, 0x000fca0000000000}; // FADD R5,R251,R251
    words[7] = {0x0000100506007386, 0x000fca0000100900}; // STG.E [R6+16],R5
    auto k = fx::kernel(words);
    k.meta.regcount = 8;
    LaunchEnv env;
    env.block[0] = 64;
    for (auto backend : {FastBackend::kSimd, FastBackend::kLlvm}) {
        auto opts = fx::options(backend);
        opts.retain_cta_state = false;
        std::vector<std::uint8_t> bytes;
        opts.memory.global = &bytes;
        const auto plan = fast::Program::build(k, opts);
        const auto batch = fast::CtaBroadcast::lower(k, env, opts);
        CHECK(plan && batch);
        if (!plan || !batch) return;
        CtaState cta;
        cta.warps.resize(2);
        auto& selected = cta.warps[1];
        selected.warp_id = 1;
        selected.active_lanes = ~0u;
        for (bool fits : {false, true, false}) {
            bytes.assign(fits ? 20 : 16, 0x35);
            const std::uint32_t one = 0x3f800000;
            std::memcpy(bytes.data() + 12, &one, 4);
            auto expected = bytes;
            const std::uint32_t two = 0x40000000;
            if (fits) std::memcpy(expected.data() + 16, &two, 4);
            MemoryService memory({});
            CHECK(memory.setup_global(bytes.size()).ok());
            memory.set_global_backing(&bytes);
            FastExecutionStats stats;
            CHECK_EQ(batch->execute(cta, *plan, env, memory, stats), fits);
            CHECK(bytes == expected);
            CHECK_EQ(stats.coalesced_instructions, fits ? 3u : 0u);
            CHECK_EQ(selected.issue_mask | selected.preferred_lanes, 0u);
            for (const auto& t : selected.threads) {
                CHECK(t.pc == 0 && t.active && !t.exited && t.pred == ThreadState{}.pred);
                CHECK(t.gpr == ThreadState{}.gpr);
            }
        }
    }
}

TEST(cta_broadcast_reorders_only_disjoint_in_bounds_complete_tiles) {
    if (std::endian::native != std::endian::little) return;
    constexpr unsigned workers = 3, height = 128, blocks = workers + 2 * workers * height + 17;
    constexpr unsigned issues = blocks * (2 * 7 + 2);
    LaunchEnv env;
    env.grid[0] = blocks;
    env.block[0] = 64;
    auto opts = fx::options(FastBackend::kSimd);
    opts.worker_count = workers;
    opts.retain_cta_state = false;
    opts.instruction_limit = issues;
    std::vector<std::uint8_t> bytes(blocks * 4);
    opts.memory.global = &bytes;
    MemoryService memory({});
    CHECK(memory.setup_global(bytes.size()).ok());
    memory.set_global_backing(&bytes);
    auto check = [&](const auto& words, bool spread) {
        const auto k = fx::kernel(words);
        const auto plan = fast::CtaBroadcast::lower(k, env, opts, &memory);
        CHECK(plan.has_value());
        if (!plan) return;
        std::vector<bool> seen(blocks);
        for (unsigned ticket = 0; ticket < blocks; ++ticket) {
            auto id = plan->grid_id(ticket);
            CHECK(id < blocks && !seen.at(id));
            seen.at(id) = true;
            if (!spread || ticket < workers || ticket >= blocks - 17) CHECK_EQ(ticket, id);
        }
        if (spread) CHECK_EQ(plan->grid_id(workers + 1), workers + height);
    };
    check(single_writer(), true);
    bytes.pop_back();
    check(single_writer(), false);
    bytes.push_back(0);
    --opts.instruction_limit;
    check(single_writer(), false);
    ++opts.instruction_limit;
    env.grid[1] = 2;
    check(single_writer(), false);
    env.grid[1] = 1;
    auto reject = [&](unsigned i, Word128 replacement) {
        auto words = single_writer();
        words[i] = replacement;
        check(words, false);
    };
    reject(1, {0x000000ff00067202, 0x000fca0000000f00}); // MOV R6,RZ, all CTAs collide
    reject(1, {0x000000ff00067211, 0x000fca00078e08ff}); // byte stride 2, width 4
    reject(1, {0x000000ff00067211, 0x000fca00078ef8ff}); // address wraps
    reject(5, {0x0000000500067202, 0x000fca0000000f00}); // MOV R6,R5 after LDG
    reject(5, {0x0000000500077202, 0x000fca0000000f00}); // MOV R7,R5 after LDG
    opts.instruction_limit = UINT64_MAX;
    auto descriptor = single_writer();
    descriptor.insert(descriptor.begin(), {0x0000001000047882, 0x000fca0000000000}); // UMOV UR4,16
    check(descriptor, false);

    // A genuine load fault preserves the prefix, including its original
    // CTA IDs. In particular, no later range may hide the first bad CTA.
    const auto k = fx::kernel(single_writer());
    bytes.resize(27 * 4);
    for (unsigned i = 0; i < 27; ++i) bytes[i * 4] = 1;
    const auto failed = Interpreter::run_result(k, env, opts);
    CHECK(failed.fault && failed.fault->cta() == 27 && failed.fault->pc() == 32);
    for (unsigned i = 0; i < 27; ++i) CHECK_EQ(+bytes[i * 4], 2);
    bytes.resize(blocks * 4);
    for (auto backend : {FastBackend::kSimd, FastBackend::kLlvm}) {
        opts.fast_backend = backend;
        for (auto budget : {issues - 1, issues, issues + 1}) {
            opts.instruction_limit = budget;
            for (unsigned i = 0; i < blocks; ++i) bytes[i * 4] = 1;
            const auto result = Interpreter::run_result(k, env, opts);
            CHECK_EQ(result.dynamic_instructions, std::min(issues, budget));
            CHECK_EQ(result.limit_reached, budget < issues);
            CHECK_EQ(result.fault.has_value(), budget < issues);
            if (budget < issues) continue;
            for (unsigned i = 0; i < blocks; ++i) CHECK_EQ(+bytes[i * 4], 2);
        }
    }
}

TEST(cta_broadcast_shares_exact_budget_across_workers) {
    if (std::endian::native != std::endian::little) return;
    // The cost of a full CTA does not divide the 4096-instruction grant.
    // A final short grant must still permit individual warp instructions.
    constexpr unsigned blocks = 37, issues = blocks * (32 * 7 + 2);
    const auto k = fx::kernel(single_writer());
    LaunchEnv env;
    env.block[0] = 1024;
    env.grid[0] = blocks;
    for (auto backend : {FastBackend::kSimd, FastBackend::kLlvm}) {
        auto opts = fx::options(backend);
        opts.worker_count = 4;
        opts.retain_cta_state = false;
        for (unsigned budget : {issues - 1, issues, issues + 1}) {
            std::vector<std::uint8_t> bytes(blocks * 4);
            for (unsigned i = 0; i < blocks; ++i) bytes[i * 4 + 2] = 0x80;
            opts.memory.global = &bytes;
            opts.instruction_limit = budget;
            const auto result = Interpreter::run_result(k, env, opts);
            CHECK_EQ(result.dynamic_instructions, std::min(issues, budget));
            CHECK_EQ(result.limit_reached, budget < issues);
            CHECK_EQ(result.fault.has_value(), budget < issues);
            if (budget < issues) continue;
            CHECK_EQ(result.fast_stats.coalesced_instructions, blocks * 33);
            CHECK_EQ(result.fast_stats.fast_fp_ops, blocks * 1024);
            for (unsigned i = 0; i < blocks; ++i) {
                CHECK_EQ(+bytes[i * 4 + 2], 0);
                CHECK_EQ(+bytes[i * 4 + 3], 1);
            }
        }
    }
}

TEST(default_shared_window_matches_launch_abi) {
    for (const auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const Word128 top = arch == Architecture::kSm90 ?
            Word128{0x00004f00ff027b82, 0x000fca0000000800} :  // c[0][0x13c]
            Word128{0x00008700ff027b82, 0x000fca0000000800};   // c[0][0x21c]
        auto k = fx::kernel({
            {0x0000000000017919, 0x000fca0000003200}, // S2R R1,SR_SMEMSZ
            top, fx::add, sts, lds, fx::stop}, arch);
        for (unsigned size : {4u, 127u, 128u, 513u}) {
            k.meta.static_shared = size;
            const auto result = Interpreter::run_result(k, {}, RunOptions{});
            CHECK(!result.fault);
            if (result.fault || result.ctas.empty()) continue;
            const auto& cta = result.ctas.front();
            const auto& r = cta.warps[0].threads[0].gpr;
            const auto expected = 0x400 + ((size + 127u) & ~127u);
            CHECK_EQ(cta.shared.size(), expected);
            CHECK_EQ(r[1], expected);
            CHECK_EQ(r[2], expected);
            CHECK_EQ(r[3], 1u);
        }
        RunOptions opts;
        opts.memory.shared_size = 0x400;
        const auto result = Interpreter::run_result(k, {}, opts);
        CHECK(result.fault.has_value());
    }
}

TEST(instruction_credit_keeps_long_blocks_vectorized_until_a_real_limit) {
    // Four concurrent 128-word blocks, followed by four EXITs. The next
    // CTA starts at a different offset within each 4096-issue grant.
    std::vector<Word128> words(128, fx::add);
    words.push_back(fx::stop);
    const auto k = fx::kernel(words);
    LaunchEnv env;
    env.grid[0] = 43;
    env.block[0] = 128;
    constexpr unsigned warps = 43 * 4, total = warps * 129;
    for (auto backend : {FastBackend::kSimd, FastBackend::kLlvm}) {
        auto opts = fx::options(backend);
        opts.worker_count = 4;
        for (unsigned limit : {total - 1, total, total + 1, total * 4}) {
            opts.instruction_limit = limit;
            const auto r = Interpreter::run_result(k, env, opts);
            CHECK_EQ(r.dynamic_instructions, std::min(total, limit));
            CHECK_EQ(r.limit_reached, limit < total);
            CHECK_EQ(r.fault.has_value(), limit < total);
            if (limit < total) continue;
            if (limit == total * 4)
                CHECK_EQ(r.fast_stats.simd_instructions + r.fast_stats.jit_instructions,
                         warps * 128u);
            for (const auto& cta : r.ctas)
                for (const auto& warp : cta.warps)
                    for (const auto& t : warp.threads) CHECK_EQ(t.gpr[4], 128u);
        }
    }
}

TEST(instruction_credit_spends_short_tails_without_waiting_for_other_grants) {
    launch::InstructionBudget budget(4);
    using Credit = launch::InstructionBudget::Credit;
    Credit first(&budget, 0);
    CHECK_EQ(first.available(), 2u);
    {
        Credit second(&budget, 0);
        CHECK_EQ(second.available(), 1u);
        Credit last(&budget, 0);
        CHECK_EQ(last.available(), 1u);
        CHECK_EQ(first.available(128), 2u);
        CHECK_EQ(second.available(128), 1u);
        second.commit(1);
    } // Last returns one unused issue.
    first.commit(2);
    CHECK_EQ(first.available(128), 1u);
    first.commit(1);
    CHECK_EQ(first.available(), 0u);
}

TEST(parallel_instruction_limit) {
    const auto k = fx::kernel({fx::one, fx::half, fx::two, fx::fma, fx::stop});
    LaunchEnv env;
    env.grid[0] = 19;
    env.block[0] = 65;
    constexpr unsigned issues = 19 * 3 * 5;
    for (auto mode : {ExecutionMode::kFast, ExecutionMode::kPrecise}) {
        auto opts = fx::options(FastBackend::kSimd);
        opts.mode = mode;
        opts.worker_count = 4;
        for (unsigned limit : {0u, 1u, 9u, 33u, issues - 1, issues, issues + 1}) {
            opts.instruction_limit = limit;
            const auto result = Interpreter::run_result(k, env, opts);
            CHECK_EQ(result.dynamic_instructions, std::min(issues, limit));
            CHECK_EQ(result.limit_reached, limit < issues);
            CHECK_EQ(result.fault.has_value(), limit < issues);
            if (result.fault) CHECK(result.fault->kind() == FaultKind::kInstructionLimit);
        }
    }
}

TEST(warp_construction_preserves_ids_and_member_defaults) {
    auto k = fx::kernel({fx::stop});
    k.meta.regcount = 17;
    LaunchEnv env;
    env.grid[0] = 3;
    env.grid[1] = 2;
    env.block[0] = 35;
    auto opts = fx::options(FastBackend::kSimd);
    opts.worker_count = 2;
    const auto result = Interpreter::run_result(k, env, opts);
    CHECK(!result.fault);
    CHECK_EQ(result.dynamic_instructions, 12u);
    CHECK_EQ(result.ctas.size(), 6u);
    for (unsigned i = 0; i < result.ctas.size(); ++i) {
        const auto& cta = result.ctas[i];
        CHECK_EQ(cta.warps.size(), 2u);
        for (unsigned w = 0; w < cta.warps.size(); ++w) {
            const auto& ws = cta.warps[w];
            CHECK_EQ(ws.warp_id, static_cast<int>(w));
            CHECK_EQ(ws.cta_id, static_cast<int>(i));
            CHECK_EQ(ws.local_cta_id, static_cast<int>(i / 2));
            CHECK_EQ(ws.register_limit, 24u);
            CHECK_EQ(ws.shared_top, UINT32_MAX);
            CHECK(ws.sync_stack.empty());
            CHECK(!ws.local_backing);
            CHECK(std::all_of(ws.ur.begin(), ws.ur.end(), [](auto v) { return v == 0; }));
            CHECK(std::none_of(ws.upred.begin(), ws.upred.end(), [](bool v) { return v; }));
            for (const auto& t : ws.threads) {
                CHECK(t.exited && !t.active && !t.fault);
                CHECK(std::all_of(t.gpr.begin(), t.gpr.end(), [](auto v) { return v == 0; }));
                CHECK(std::none_of(t.pred.begin(), t.pred.end(), [](bool v) { return v; }));
            }
        }
    }
}

TEST(summary_reuses_storage_not_registers_or_shared_bytes) {
    // All CTAs must see R4 and shared[0x400] initially zero. Also verify
    // the original grid id, including CTAs dynamically claimed later.
    auto k = fx::kernel({ctaid, lea, lds, fx::add, sts,
        {0x0000000304047210, 0x000fca0007ffe0ff}, // IADD3 R4,R4,R3,RZ
        stg, fx::stop});
    k.meta.static_shared = 4;
    LaunchEnv env;
    env.grid[0] = 257;
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast}) {
        for (auto workers : {1, 2, 5}) {
            auto opts = fx::options(FastBackend::kSimd);
            opts.mode = mode;
            opts.worker_count = workers;
            opts.retain_cta_state = false;
            std::vector<std::uint8_t> bytes(257 * 4, 0xfe);
            opts.memory.global = &bytes;
            const auto result = Interpreter::run_result(k, env, opts);
            CHECK(!result.fault);
            CHECK(result.ctas.empty());
            CHECK_EQ(result.dynamic_instructions, 257u * 8);
            for (unsigned i = 0; i < 257; ++i) {
                unsigned value;
                std::memcpy(&value, bytes.data() + i * 4, 4);
                CHECK_EQ(value, 1u);
                if (value != 1) break;
            }
        }
    }
}

TEST(summary_resets_written_registers_predicates_and_partial_warps) {
    // Read a high GPR, P0 and UR10 before giving them nonzero values.
    // The next CTA on this worker must observe all three as zero. Each
    // case puts the high GPR at the end of a different kind of write.
    struct Probe {
        unsigned reg;
        Word128 poison;
    };
    constexpr Probe probes[]{
        {214, {0x00000100d6d60810, 0x000fca0007ffe0ff}}, // @P0 IADD3 R214,R214,0x100,RZ
        {243, {0x1234567806f27825, 0x000fca00078e02ff}}, // IMAD.WIDE R242,R6,0x12345678,RZ
        {243, {0x0000e000fff27b82, 0x000fca0000000a00}}, // LDC.64 R242,c[0][0x380]
        {251, {0x000000040cf87981, 0x000fca000c1e1d00}}, // LDG.E.128 R248,[R12]
    };
    LaunchEnv env;
    env.block[0] = 37;
    env.grid[0] = 43;
    constexpr unsigned threads = 37 * 43;
    constexpr unsigned output = 0x8000;
    std::vector<std::uint8_t> params(8, 0xab);
    for (const auto& [reg, poison] : probes) {
        auto k = fx::kernel({
            fx::tid,
            {0x0000000000097202, 0x000fca0000000f00}, // MOV R9,R0
            ctaid,
            {0x0000002500097824, 0x000fca00078e0209}, // IMAD R9,R0,37,R9
            {0x000000ff09067211, 0x000fca00078e10ff}, // LEA R6,R9,RZ,2
            {0x000000ff090c7211, 0x000fca00078e20ff}, // LEA R12,R9,RZ,4
            {0x0000000a00047c02, 0x000fca0008000f00}, // MOV R4,UR10
            {0x0000004004040810, 0x000fca0007ffe0ff}, // @P0 IADD3 R4,R4,0x40,RZ
            {0x04047210 | (std::uint64_t{reg} << 32), 0x000fca0007ffe0ff},
            fx::lt13,                                  // P0 = CTAID.X < 13
            {0x0000010004040810, 0x000fca0007ffe0ff}, // @P0 IADD3 R4,R4,0x100,RZ
            {0x00007000ff0a77ac, 0x000fca0008000800}, // LDCU UR10,c[0][0x380]
            poison,
            {0x0080000406007986, 0x000fca000c101904}, // STG.E [R6+0x8000],R4
            fx::stop});
        k.meta.regcount = 16;  // Deliberately understated. Do not trust it.
        for (auto backend : {FastBackend::kScalar, FastBackend::kSimd, FastBackend::kLlvm}) {
            for (unsigned workers : {1u, 3u}) {
                auto opts = fx::options(backend);
                opts.worker_count = workers;
                opts.retain_cta_state = false;
                std::vector<std::uint8_t> bytes(output + threads * 4, 0x7e);
                opts.memory.params = &params;
                opts.memory.global = &bytes;
                const auto result = Interpreter::run_result(k, env, opts);
                CHECK(!result.fault);
                CHECK(result.ctas.empty());
                CHECK_EQ(result.dynamic_instructions, k.predecoded.size() * 2 * 43);
                for (unsigned i = 0; i < threads; ++i) {
                    unsigned value;
                    std::memcpy(&value, bytes.data() + output + i * 4, 4);
                    const auto expected = i / 37 < 13 ? 256u : 0u;
                    CHECK_EQ(value, expected);
                    if (value != expected) break;
                }
            }
        }
    }
}

TEST(summary_resets_lane_local_bytes_and_high_load_destinations) {
    // Read both the private window and a high LDL destination before
    // defining either. CTA 13 drops the write predicate used by CTA 12.
    // Use a partial second warp to exercise lazy lane allocation as well.
    const auto k = fx::kernel({
        fx::tid,
        {0x0000000000097202, 0x000fca0000000f00}, // MOV R9,R0
        ctaid,
        {0x0000002500097824, 0x000fca00078e0209}, // IMAD R9,R0,37,R9
        {0x000000ff09067211, 0x000fca00078e10ff}, // LEA R6,R9,RZ,2
        {0x00002000ff0a7983, 0x000fca0000100800}, // LDL R10,[RZ+32]
        {0x000000f00a047210, 0x000fca0007ffe0ff}, // IADD3 R4,R10,R240,RZ
        fx::lt13,
        {0x0000010004040810, 0x000fca0007ffe0ff}, // @P0 IADD3 R4,R4,256,RZ
        {0x00002004ff000387, 0x000fca0000100800}, // @P0 STL [RZ+32],R4
        {0x00002000fff07983, 0x000fca0000100800}, // LDL R240,[RZ+32]
        stg, fx::stop});
    LaunchEnv env;
    env.block[0] = 37;
    env.grid[0] = 43;
    for (auto backend : {FastBackend::kScalar, FastBackend::kSimd, FastBackend::kLlvm}) {
        for (unsigned workers : {1u, 3u}) {
            auto opts = fx::options(backend);
            opts.worker_count = workers;
            opts.retain_cta_state = false;
            std::vector<std::uint8_t> bytes(43 * 37 * 4, 0x7e);
            opts.memory.global = &bytes;
            const auto result = Interpreter::run_result(k, env, opts);
            CHECK(!result.fault);
            CHECK(result.ctas.empty());
            CHECK_EQ(result.dynamic_instructions, k.predecoded.size() * 2 * 43);
            for (unsigned i = 0; i < 43 * 37; ++i) {
                unsigned value;
                std::memcpy(&value, bytes.data() + i * 4, 4);
                const auto expected = i / 37 < 13 ? 256u : 0u;
                CHECK_EQ(value, expected);
                if (value != expected) break;
            }
        }
    }
}

TEST(summary_shared_loads_and_named_barriers_do_not_escape_their_cta) {
    // Poison R247, shared[0x40c] and the RED.POPC result in CTAs 0..12.
    // CTA 13 skips all three writes. All lanes, including a partial second
    // warp, must observe fresh GPRs and shared bytes before the first BAR.
    auto k = fx::kernel({
        fx::tid,
        {0x0000000000097202, 0x000fca0000000f00}, // MOV R9,R0
        ctaid,
        {0x0000002500097824, 0x000fca00078e0209}, // IMAD R9,R0,37,R9
        {0x000000ff09067211, 0x000fca00078e10ff}, // LEA R6,R9,RZ,2
        {0x000000f700047202, 0x000fca0000000f00}, // MOV R4,R247
        {0x00040000fff47984, 0x000fca0000000c00}, // LDS.128 R244,[RZ+0x400]
        {0x00000004f7047210, 0x000fca0007ffe0ff}, // IADD3 R4,R247,R4,RZ
        stg,
        {0x0000000000007b1d, 0x000fea0000000000}, // BAR.SYNC 0
        fx::lt13,
        {0x00000000000b7919, 0x000fca0000002100}, // S2R R11,SR_TID.X
        {0x000000000b00780c, 0x000fca0000722270}, // ISETP.EQ.AND P1,PT,R11,0,P0
        {0x0000000100040802, 0x000fca0000000f00}, // @P0 MOV R4,1
        {0x00040c04ff001388, 0x000fca0000000800}, // @P1 STS [RZ+0x40c],R4
        {0x0000000000000b1d, 0x000fca0000004000}, // @P0 BAR.RED.POPC 0,P0
        {0x00040000fff40984, 0x000fca0000000c00}, // @P0 LDS.128 R244,[RZ+0x400]
        {0x000000000000094d, 0x000fea0003800000}, // @P0 EXIT
        {0x000000000008731c, 0x000fca0000084000}, // B2R.RESULT R8,P4
        {0x0100000806007386, 0x000fca0000100900}, // STG.E [R6+0x10000],R8
        fx::stop});
    k.meta.static_shared = 16;
    k.meta.regcount = 16;  // Understates the four-register LDS destination.
    LaunchEnv env;
    env.block[0] = 37;
    env.grid[0] = 14;
    constexpr unsigned stride = 0x10000, output_bytes = 14 * 37 * 4;
    std::vector<std::uint8_t> expected(stride + output_bytes, 0x7e);
    std::fill_n(expected.begin(), output_bytes, 0);
    for (std::size_t i = expected.size() - 37 * 4; i < expected.size(); i += 4) {
        expected[i] = 37;  // The final CTA reads its BAR.SYNC result.
        std::fill_n(expected.begin() + i + 1, 3, 0);
    }
    for (auto backend : {FastBackend::kScalar, FastBackend::kSimd, FastBackend::kLlvm}) {
        for (unsigned workers : {1u, 3u}) {
            auto opts = fx::options(backend);
            opts.worker_count = workers;
            opts.retain_cta_state = backend == FastBackend::kScalar;
            std::vector<std::uint8_t> bytes(expected.size(), 0x7e);
            opts.memory.global = &bytes;
            const auto result = Interpreter::run_result(k, env, opts);
            CHECK(!result.fault && bytes == expected);
            CHECK_EQ(result.dynamic_instructions, 2u * (13 * 18 + 21));
            if (opts.retain_cta_state && !result.fault) {
                const auto& cta = result.ctas.at(12);
                CHECK_EQ(+cta.shared.at(0x40c), 1);
                for (const auto& w : cta.warps) {
                    CHECK_EQ(w.barrier_result, 37u);
                    CHECK_EQ(w.threads[0].gpr[247], 1u);
                }
            }
        }
    }
}

TEST(summary_fallback_after_an_alu_block_must_rebuild_the_slot) {
    // B2R follows an ALU block but lies outside its planned write set.
    // Each of the first 13 CTAs writes 1 to R246 after sampling that GPR.
    const auto k = fx::kernel({
        ctaid, lea,
        {0x000000f600047202, 0x000fca0000000f00}, // MOV R4,R246
        stg, fx::lt13,
        {0x0000000000000b1d, 0x000fca0000004000}, // @P0 BAR.RED.POPC 0,P0
        fx::add,
        {0x0000000000f6031c, 0x000fca0000084000}, // @P0 B2R.RESULT R246,P4
        fx::stop});
    LaunchEnv env;
    env.grid[0] = 14;
    for (auto backend : {FastBackend::kScalar, FastBackend::kSimd, FastBackend::kLlvm}) {
        auto opts = fx::options(backend);
        opts.worker_count = 1;
        opts.retain_cta_state = backend == FastBackend::kScalar;
        std::vector<std::uint8_t> bytes(14 * 4, 0x7e);
        opts.memory.global = &bytes;
        const auto result = Interpreter::run_result(k, env, opts);
        CHECK(!result.fault && bytes == std::vector<std::uint8_t>(14 * 4));
        CHECK_EQ(result.dynamic_instructions, 14u * 9);
        if (opts.retain_cta_state && !result.fault)
            CHECK_EQ(result.ctas.at(12).warps[0].threads[0].gpr[246], 1u);
    }
}

TEST(summary_reconvergence_cannot_leak_rpc_to_later_ctas) {
    // CTAs 0..12 reach BSYNC, writing RPC, then exit. CTA 13 reads
    // its initial RPC before the worker has written it on this path.
    const auto k = fx::kernel({
        ctaid, lea, fx::lt13,
        {0x0000002000000945, 0x000fca0003800200}, // @P0 BSSY.RECONVERGENT B0,+32
        {0x0000000000000941, 0x000fca0003800200}, // @P0 BSYNC.RECONVERGENT B0
        {0x000000000000094d, 0x000fca0003800000}, // @P0 EXIT
        {0x0000000000047353, 0x000fca0000000000}, // RPCMOV.32 R4,Rpc.LO
        stg, fx::stop});
    LaunchEnv env;
    env.grid[0] = 14;
    env.code_base = 0x12000;
    for (auto backend : {FastBackend::kScalar, FastBackend::kSimd, FastBackend::kLlvm}) {
        auto opts = fx::options(backend);
        opts.worker_count = 1;
        opts.retain_cta_state = false;
        std::vector<std::uint8_t> bytes(14 * 4, 0xab);
        opts.memory.global = &bytes;
        const auto result = Interpreter::run_result(k, env, opts);
        CHECK(!result.fault);
        CHECK_EQ(result.dynamic_instructions, 13u * 6 + 9);
        for (unsigned i = 0; i < bytes.size(); ++i)
            CHECK_EQ(static_cast<unsigned>(bytes[i]), i < 13 * 4 ? 0xabu : 0u);
    }
}

TEST(summary_large_grid_stops_at_launch_limit) {
    const auto k = fx::kernel({fx::one, fx::half, fx::fma, fx::stop});
    LaunchEnv env;
    env.grid[0] = 65536;
    env.block[0] = 33;
    auto opts = fx::options(FastBackend::kSimd);
    opts.retain_cta_state = false;
    opts.worker_count = 4;
    for (unsigned limit : {0u, 14u, 35001u}) {
        opts.instruction_limit = limit;
        const auto result = Interpreter::run_result(k, env, opts);
        CHECK(result.limit_reached);
        CHECK(result.fault.has_value());
        CHECK(result.ctas.empty());
        CHECK_EQ(result.dynamic_instructions, limit);
    }
}

TEST(functional_runnable_ranks_match_full_step_scan_after_reconvergence_and_exit) {
    // The first 13 lanes split off, rejoin at BSYNC, then exit before
    // their siblings arrive at the second CTA rendezvous.
    const auto k = fx::kernel({
        fx::tid, fx::lt13,
        {0x0000004000007945, 0x000fea0003800000}, // BSSY B0
        {0x0000000000040947, 0x000fea0003800000}, // @P0 BRA +16
        fx::add,
        {0x0000000000007941, 0x000fea0003800000}, // BSYNC B0
        {0x0000000000007b1d, 0x000fea0000000000}, // BAR.SYNC 0
        {0x000000000000094d, 0x000fea0003800000}, // @P0 EXIT
        {0x0000000000007b1d, 0x000fea0000000000}, // BAR.SYNC 0
        fx::add, fx::stop});
    for (auto threads : {13u, 37u, 128u, 1024u}) {
        LaunchEnv env;
        env.grid[0] = threads == 1024 ? 3 : 7;
        env.block[0] = threads;
        RunOptions opts;
        opts.worker_count = 1;
        Interpreter scan(k, env, opts.instruction_limit, opts);
        launch::ReadyWarps index(scan.ctas());
        std::uint64_t cursor = 0, pc = 0;
        std::uint32_t mask = 0;
        int cta = -1, warp = -1;
        const PreExecFilter check = [&](unsigned c, unsigned w, std::uint64_t p, unsigned m,
                                        const auto&) {
            CHECK(index.next(cursor, cta, warp, pc, mask));
            CHECK_EQ(cta, static_cast<int>(c));
            CHECK_EQ(warp, static_cast<int>(w));
            CHECK_EQ(pc, p);
            CHECK_EQ(mask, m);
            return true;
        };
        StepGroupFrame frame;
        while (scan.step_group(&frame, nullptr, nullptr, nullptr, &check)) {
            CHECK(!frame.fault);
            if (frame.fault) return;
        }
        CHECK(!index.next(cursor, cta, warp, pc, mask));
        CHECK(scan.terminal_state() == ExecutionTerminalState::kDone);
        InterpreterResult expected;
        expected.dynamic_instructions = scan.executed();
        expected.ctas = std::move(scan.ctas());
        const auto result = Interpreter::run_result(k, env, opts);
        CHECK(fx::same_state(result, expected));

        // A recycled slot must not inherit the last empty ready set.
        opts.retain_cta_state = false;
        const auto summary = Interpreter::run_result(k, env, opts);
        CHECK(!summary.fault);
        CHECK_EQ(summary.dynamic_instructions, expected.dynamic_instructions);
    }
}

TEST(seeded_l2_and_l1_replay_keep_their_distinct_streams_across_workers) {
    const auto k = fx::kernel(single_writer());
    LaunchEnv env;
    env.grid[0] = 7;
    env.block[0] = 96;
    auto opts = fx::options(FastBackend::kSimd);
    opts.retain_cta_state = false;
    opts.model.l2 = L2Mode::kFunctionalEvents;
    opts.model.l1tex = L1TexMode::kTraceOnly;
    opts.model.simulated_sm_count = 4;
    opts.model.deterministic_seed = 548;
    std::vector<MemoryEvent> reference;
    for (int workers : {1, 2, 4}) {
        std::vector<std::uint8_t> bytes(7 * 4);
        opts.worker_count = workers;
        opts.memory.global = &bytes;
        const auto result = Interpreter::run_result(k, env, opts);
        CHECK(!result.fault);
        if (result.fault) continue;
        unsigned l1 = 0;
        std::vector<MemoryEvent> l2;
        for (const auto& event : result.memory_events) {
            CHECK_EQ(event.event_id, 1 + l1 + l2.size());
            CHECK(event.parent_event_id < event.event_id);
            if (event.kind == MemoryEventKind::kL1TexIssue) {
                CHECK(l2.empty());
                ++l1;
            } else {
                l2.push_back(event);
            }
        }
        CHECK_EQ(l1, 7u * 4);
        CHECK_EQ(l2.size(), 7u * (96 + 1) * 2);
        auto key = [](const auto& e) {
            return std::tie(e.kind, e.event_id, e.request_id, e.cta, e.warp, e.sm,
                            e.subcore, e.pc, e.instruction, e.mnemonic, e.request_kind,
                            e.sector, e.sectors, e.issue_tick, e.tie_reason);
        };
        if (workers == 1) reference = std::move(l2);
        else CHECK(std::ranges::equal(reference, l2, {}, key, key));
    }
}

TEST(summary_observers_keep_all_issues) {
    const auto k = fx::kernel({fx::one, fx::half, fx::fma, fx::stop});
    LaunchEnv env;
    env.grid[0] = 8;
    auto opts = fx::options(FastBackend::kSimd);
    opts.worker_count = 3;
    opts.retain_cta_state = false;
    opts.collect_hotspots = true;
    opts.report_trace = true;
    const auto result = Interpreter::run_result(k, env, opts);
    CHECK(!result.fault);
    CHECK(result.ctas.empty());
    CHECK_EQ(result.trace.size(), 32u);
    CHECK_EQ(result.pc_hotspots.size(), 4u);
    CHECK_EQ(result.dynamic_instructions, 32u);
    for (auto entry : result.pc_hotspots) CHECK_EQ(entry.second, 8u);
}

TEST(fast_alu_waits_for_async_group) {
    // The wait is inside a potential three-operation vector block.
    const Word128 commit{0x00000000000079af, 0x000e0a0000000000};  // LDGDEPBAR wr=0
    const Word128 waited{0x3f80000000017802, 0x001fca0000000f00};  // MOV R1,1.0 req={0}
    for (bool wait : {true, false}) {
        const auto k = fx::kernel({commit, fx::half, wait ? waited : fx::one, fx::two, fx::stop});
        const auto result = Interpreter::run_result(k, {}, fx::options(FastBackend::kSimd));
        CHECK(!result.fault);
        if (result.fault || result.ctas.empty()) continue;
        CHECK_EQ(result.ctas[0].async_groups.size(), wait ? 0u : 1u);
        CHECK_EQ(result.ctas[0].sb_group_count[0], wait ? 0u : 1u);
    }
}

TEST(step_consistency_needs_debug_snapshots) {
    auto opts = fx::options(FastBackend::kSimd);
    opts.retain_cta_state = false;
    std::vector<CtaState> state;
    const auto k = fx::kernel({fx::one, fx::half, fx::fma, fx::stop});
    CHECK(Interpreter::step_consistent(k, {}, opts, &state));
    CHECK_EQ(state.size(), 1u);
}

TEST(concurrent_and_nested_launch_jobs) {
    std::atomic<unsigned> count{0};
    std::vector<std::thread> callers;
    for (unsigned i = 0; i < 3; ++i) {
        callers.emplace_back([&] {
            for (unsigned j = 0; j < 9; ++j) {
                launch::run_workers(4, [&](unsigned) {
                    launch::run_workers(3, [&](unsigned) { ++count; });
                });
            }
        });
    }
    for (auto& thread : callers) thread.join();
    CHECK_EQ(count.load(), 3u * 9 * 4 * 3);
    bool caught = false;
    try {
        launch::run_workers(3, [](unsigned id) {
            if (id == 1) throw std::runtime_error("test worker error");
        });
    } catch (const std::runtime_error&) { caught = true; }
    CHECK(caught);
    launch::run_workers(3, [&](unsigned) { ++count; });
    CHECK_EQ(count.load(), 3u * 9 * 4 * 3 + 3u);
}

}  // namespace

int main() { return semu_test::run_all("launch"); }
