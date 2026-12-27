#include <algorithm>
#include <array>
#include <bit>
#include <cstring>

#include "../src/interpreter/fast/local.hpp"
#include "../src/interpreter/fast/shared.hpp"
#include "simd_test.hpp"

namespace {

using namespace semu;
namespace fx = semu_test::simd;
using fx::backends;

TEST(local_preflights_lane_windows_before_allocating_or_writing) {
    if (std::endian::native != std::endian::little) return;
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned sz = 0; sz < 7; ++sz) {
            // STL.sz [R0+UR6+32],R4 and LDL.LU.sz R0,[R0+UR6+32].
            const auto k = fx::kernel({
                {0x0000200400007987, 0x000fca0008100006ULL | (sz << 9)},
                {0x0000200600007983, 0x000fca0008300000ULL | (sz << 9)}}, arch);
            const auto store = fast::LocalOp::lower(*k.predecoded[0].inst);
            const auto load = fast::LocalOp::lower(*k.predecoded[1].inst);
            CHECK(store && load);
            if (!store || !load) continue;
            for (auto mask : {~0u, 0x8a000021u}) {
                WarpState w;
                w.local.resize(128);
                w.ur[6] = 16;
                for (unsigned lane = 0; lane < 32; ++lane) {
                    auto& r = w.threads[lane].gpr;
                    // Both raw offsets and R1-style addresses are legal.
                    r[0] = (lane & 1 ? kWindowBytes - 128 : 0) + 16 * (lane % 5);
                    for (unsigned j = 0; j < 4; ++j) r[4 + j] = 0x12348080u + lane + j * 256;
                }
                const auto before = w.local;
                auto& last = w.threads[31].gpr[0];
                const auto saved = last;
                last = UINT32_MAX;  // adding 48 cannot wrap back to the start
                CHECK(!store->execute(w, mask));
                CHECK(!load->execute(w, mask));
                last = saved;
                w.local_backing = 0; // physical address zero is a real override
                CHECK(!store->execute(w, mask));
                CHECK(!load->execute(w, mask));
                w.local_backing.reset();
                CHECK(w.local == before);
                for (const auto& lane : w.lane_local) CHECK(lane.empty());
                CHECK(store->execute(w, mask));
                CHECK(load->execute(w, mask));
                for (unsigned lane = 0; lane < 32; ++lane) {
                    if (!((mask >> lane) & 1)) {
                        if (lane) CHECK(w.lane_local[lane - 1].empty());
                        continue;
                    }
                    const auto& r = w.threads[lane].gpr;
                    const auto width = mem_width_info(sz);
                    const unsigned offset = 48 + 16 * (lane % 5);
                    const auto& bytes = w.local_for(lane);
                    CHECK_EQ(std::memcmp(bytes.data() + offset, &r[4], width.bytes), 0);
                    MemValue v{};
                    CHECK(MemoryService::lds(bytes, offset, 0, width, v).ok());
                    for (unsigned i = 0; i * 4 < width.bytes; ++i) CHECK_EQ(r[i], v[i]);
                }
            }
        }
    }
}

TEST(local_common_stack_checks_the_final_lane_and_the_signed_offset) {
    if (std::endian::native != std::endian::little) return;
    const auto k = fx::kernel({
        {0xffff800001007387, 0x000fca0000100a00}, // STL.64 [R1-128],R0
        {0xffff800001067983, 0x000fca0000300a00}}); // LDL.LU.64 R6,[R1-128]
    const auto plan = fast::Program::build(k, fx::options(FastBackend::kSimd));
    CHECK(plan);
    if (!plan) return;
    WarpState w;
    w.local.resize(256);
    FastExecutionStats stats;
    constexpr auto sp = kWindowBytes - 128;
    for (unsigned i = 0; i < 32; ++i) {
        auto& r = w.threads[i].gpr;
        r[0] = i + 1;
        r[1] = sp;
    }
    CHECK_EQ(plan->execute(w, 0, ~0u, 1, stats), 1u);
    // A valid first transfer allocates all the private windows. A
    // different window size or final address must prevent early commit.
    auto& last = w.lane_local.back();
    last.resize(128);
    CHECK_EQ(plan->execute(w, 16, ~0u, 1, stats), 0u);
    last.resize(256);
    w.threads[31].gpr[1] = sp + 1;
    CHECK_EQ(plan->execute(w, 16, ~0u, 1, stats), 0u);
    for (auto addr : {64u, sp + 4, sp + 256}) {
        for (auto& t : w.threads) t.gpr[1] = addr;
        CHECK_EQ(plan->execute(w, 16, ~0u, 1, stats), 0u);
    }
    for (auto& t : w.threads) {
        CHECK_EQ(t.pc, 16u);
        CHECK_EQ(t.gpr[6], 0u);
        t.gpr[1] = sp;
    }
    LaunchEnv cluster;
    cluster.cluster[0] = 2;
    CHECK_EQ(plan->execute(w, 16, ~0u, 1, stats, nullptr, &cluster), 0u);
    last[8] = 0x71;
    w.threads[31].gpr[1] += 8;
    CHECK_EQ(plan->execute(w, 16, ~0u, 1, stats), 1u);
    for (unsigned i = 0; i < 32; ++i)
        CHECK_EQ(w.threads[i].gpr[6], i == 31 ? 0x71u : i + 1);
}

TEST(local_signed_frames_masks_and_late_faults_match_scalar) {
    constexpr Word128 stack{0x00fffc0000017802, 0x000fca0000000f00}; // R1 = 0xfffc00
    constexpr Word128 st{0xffff800001007387, 0x000fca0000100a00};  // STL.64 [R1-128],R0
    constexpr Word128 ld{0xffff800001067983, 0x000fca0000300a00};  // LDL.LU.64 R6,[R1-128]
    constexpr Word128 zero{0x000020ffff007387, 0x000fca0000100c00}; // STL.128 [RZ+32],RZ
    constexpr Word128 pred{0x00002000ff078983, 0x000fca0000100800}; // @!P0 LDL R7,[RZ+32]
    constexpr Word128 scale{0x000000ff00027211, 0x000fca00078e10ff}; // R2 = TID * 4
    constexpr Word128 copy{0x0000000000027202, 0x000fca0000000f00}; // R2 = TID
    constexpr Word128 store{0x0000000102007387, 0x000fca0000100800}; // STL [R2],R1
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned scenario = 0; scenario < 3; ++scenario) {
            const auto k = scenario == 0
                ? fx::kernel({fx::tid, stack, st, ld, fx::lt13, zero, pred, fx::stop}, arch)
                : fx::kernel({fx::tid, stack, scenario == 1 ? scale : copy, store, fx::stop}, arch);
            auto opts = fx::options(FastBackend::kScalar);
            opts.collect_hotspots = true;
            opts.memory.local_size = scenario ? 68 : 4096;
            LaunchEnv env;
            env.block[0] = scenario ? 32 : 37;
            const auto expected = Interpreter::run_result(k, env, opts);
            CHECK_EQ(expected.fault.has_value(), scenario != 0);
            if (expected.fault) {
                CHECK_EQ(expected.fault->pc().value_or(0), 48u);
                CHECK_EQ(expected.ctas[0].warps[0].local[1], 0xfcu);
            } else {
                const auto& w = expected.ctas[0].warps[0];
                CHECK_EQ(w.threads[0].gpr[7], 0xfffc00u);
                CHECK_EQ(w.threads[13].gpr[7], 0u);
                CHECK_EQ(w.threads[31].gpr[6], 31u);
            }
            for (auto backend : backends) {
                opts.fast_backend = backend;
                const auto actual = Interpreter::run_result(k, env, opts);
                CHECK(fx::same_state(expected, actual));
                CHECK(actual.pc_hotspots == expected.pc_hotspots);
            }
        }
    }
}

TEST(shared_matrix_aliases_rows_and_obeys_the_warp_window) {
    if (std::endian::native != std::endian::little) return;
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned num = 0; num <= 2; ++num) {
            for (bool transpose : {false, true}) {
                const auto count = 1u << num;
                const auto mode = (num << 8) | (transpose ? 0x4000u : 0u);
                // LDSM.16.M[T]88 R8,[R8+UR6+32], then STSM [R2+UR6+32],R8.
                const auto k = fx::kernel({
                    {0x000020060808783b, 0x000fca0008000000ULL | mode},
                    {0x0000200802007844, 0x000fca0008000006ULL | mode}}, arch);
                const auto load = fast::SharedOp::lower(*k.predecoded[0].inst);
                const auto store = fast::SharedOp::lower(*k.predecoded[1].inst);
                CHECK(load && store);
                if (!load || !store) continue;
                WarpState w;
                w.ur[6] = 16;
                std::array<std::uint8_t, 512> bytes{};
                auto row = [count](unsigned lane) { return (13 * lane + 7) % (8 * count); };
                for (unsigned lane = 0; lane < 32; ++lane) {
                    auto& r = w.threads[lane].gpr;
                    // Modulo-2^32 base plus bias. Unused rows are invalid.
                    r[2] = r[8] = lane < 8 * count ? 16 * row(lane) - 48 : 0x70000001;
                    r[9] = r[10] = r[11] = 0xdeadbeef;
                }
                for (unsigned i = 0; i < 64 * count; ++i) {
                    bytes[2 * i] = static_cast<std::uint8_t>(i);
                    bytes[2 * i + 1] = 0x8a;
                }
                const auto before = bytes;
                const auto head = w.threads[0].gpr;
                w.shared_top = 128 * count - 1;
                CHECK(!store->execute(w, ~0u, bytes));
                CHECK(!load->execute(w, ~0u, bytes));
                w.shared_top += 1;
                CHECK(!load->execute(w, 0x7fffffffu, bytes));
                CHECK(!store->execute(w, 0xfffffffeu, bytes));
                auto& last = w.threads[8 * count - 1].gpr;
                const auto saved = last[8];
                for (unsigned bad : {1u, 1u << 24}) {
                    last[2] = last[8] = bad;
                    CHECK(!load->execute(w, ~0u, bytes));
                    CHECK(!store->execute(w, ~0u, bytes));
                }
                last[2] = last[8] = saved;
                CHECK(before == bytes);
                CHECK(head == w.threads[0].gpr);
                CHECK(load->execute(w, ~0u, bytes));
                for (unsigned lane = 0; lane < 32; ++lane) {
                    auto& r = w.threads[lane].gpr;
                    for (unsigned g = 0; g < count; ++g) {
                        auto element = [&](unsigned i) {
                            const auto x = lane / 4, y = lane % 4 * 2 + i;
                            return 0x8a00 + 8 * row(8 * g + (transpose ? y : x)) + (transpose ? x : y);
                        };
                        CHECK_EQ(r[8 + g], element(0) | (element(1) << 16));
                    }
                    for (unsigned g = count; g < 4; ++g) CHECK_EQ(r[8 + g], 0xdeadbeefu);
                }
                bytes.fill(0);
                CHECK(store->execute(w, ~0u, bytes));
                CHECK(before == bytes);
            }
        }
    }
}

TEST(shared_matrix_preserves_store_order_partial_warp_and_fault_pc) {
    constexpr Word128 aligned{0x0000000400027819, 0x000fca00000006ff}; // R2 = R0 << 4
    constexpr Word128 unaligned{0x0000000000027202, 0x000fca0000000f00}; // R2 = R0
    constexpr Word128 store{0x0000000002007844, 0x000fca0000000200}; // STSM.16.M88.4 [R2],R0
    constexpr Word128 alias{0x00000000ff007844, 0x000fca0000004200}; // STSM.16.MT88.4 [RZ],R0
    constexpr Word128 load{0x000000000208783b, 0x000fca0000004200}; // LDSM.16.MT88.4 R8,[R2]
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned scenario = 0; scenario < 4; ++scenario) {
            const auto k = fx::kernel({fx::tid, fx::one, fx::two, scenario == 2 ? unaligned : aligned,
                                       scenario == 1 ? alias : store, load, fx::stop}, arch);
            LaunchEnv env;
            env.block[0] = scenario == 3 ? 31 : 32;
            auto opts = fx::options(FastBackend::kScalar);
            opts.memory.shared_size = 512;
            opts.collect_hotspots = true;
            const auto expected = Interpreter::run_result(k, env, opts);
            CHECK_EQ(expected.fault.has_value(), scenario >= 2);
            if (expected.fault) CHECK_EQ(expected.fault->pc().value_or(0), 64u);
            for (auto backend : backends) {
                opts.fast_backend = backend;
                const auto actual = Interpreter::run_result(k, env, opts);
                CHECK(fx::same_state(expected, actual));
                CHECK(actual.pc_hotspots == expected.pc_hotspots);
            }
        }
    }
}

TEST(fast_copy_groups_preserve_waits_open_data_and_instruction_limits) {
    // Each lane copies a word from global offset zero to its own aligned
    // shared row. No explicit DEPBAR. Only the encoded req can drain SB0.
    constexpr Word128 row{0x0000000400057819, 0x000fca00000006ff};   // R5 = R0 << 4
    constexpr Word128 zero{0x0000000000007802, 0x000fca0000000f00};  // R0 = 0
    constexpr Word128 copy{0x0000000000057fae, 0x002e4a000b9200ff};  // LDGSTS.E.32 [R5],[R0]
    constexpr Word128 commit{0x00000000000079af, 0x000e0a0000000000};  // LDGDEPBAR wr=0
    constexpr Word128 load{0x0000000005067984, 0x000fca0000000800};    // LDS R6,[R5]
    constexpr Word128 matrix{0x000000000508783b, 0x000fca0000000200};  // LDSM.16.M88.4
    constexpr Word128 nop{0x7918, 0x000fca0000000000};
    constexpr Word128 pred{0x3f80000000010802, 0x000fca0000000f00};  // @P0 MOV R1,1.0
    auto wait = [](Word128 word, unsigned sb) {
        word.hi |= 1ull << (52 + sb);
        return word;
    };
    auto run = [&](bool seal, Word128 middle, Word128 lds, bool drain, unsigned limit = 11) {
        const auto k = fx::kernel({fx::tid, row, zero, copy, seal ? commit : nop, fx::half,
                                   middle, fx::two, lds, matrix, fx::stop});
        std::vector<std::uint8_t> bytes{0x12, 0x34, 0x56, 0x78};
        auto opts = fx::options(FastBackend::kScalar);
        opts.memory.global = &bytes;
        opts.memory.shared_size = 512;
        opts.collect_hotspots = true;
        opts.instruction_limit = limit;
        LaunchEnv env;
        env.block[0] = 32;
        const auto expected = Interpreter::run_result(k, env, opts);
        CHECK_EQ(expected.limit_reached, limit < 11);
        CHECK_EQ(expected.fault.has_value(), limit < 11);
        if (expected.ctas.empty()) return;
        const auto& cta = expected.ctas.front();
        CHECK_EQ(cta.sb_group_count[0], seal && !drain ? 1u : 0u);
        CHECK_EQ(cta.async_open.committed_bytes, seal ? 0u : 128u);
        if (limit == 11) {
            CHECK_EQ(cta.warps[0].threads[7].gpr[6], 0x78563412u);
            CHECK_EQ(cta.warps[0].threads[0].gpr[11], 0x78563412u);
        }
        for (auto backend : backends) {
            opts.fast_backend = backend;
            const auto got = Interpreter::run_result(k, env, opts);
            CHECK(fx::same_state(expected, got));
            CHECK(expected.pc_hotspots == got.pc_hotspots);
            if (seal && !drain && limit == 11) {
                // The three ALU words following the commit run together.
                CHECK(got.fast_stats.simd_instructions + got.fast_stats.jit_instructions >= 6);
            }
        }
    };
    run(false, fx::one, load, false);
    run(true, fx::one, load, false);
    run(true, wait(fx::one, 1), load, false);
    run(true, wait(nop, 0), load, true);
    run(true, wait(pred, 0), load, true);
    run(true, fx::one, wait(load, 0), true);
    run(true, wait(pred, 0), load, false, 6);
    run(true, wait(pred, 0), load, true, 7);
}

TEST(cp_async_warp_gather_preserves_aliases_predicates_and_fault_prefix) {
    constexpr Word128 src{0x0000000400027819, 0x000fca00000006ff};  // R2 = R0 << 4
    constexpr Word128 dst{0x0000000400057819, 0x000fca00000006ff};  // R5 = R0 << 4
    constexpr Word128 alias{0x0000000000057802, 0x000fca0000000f00}; // R5 = 0
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const bool hopper = arch == Architecture::kSm90;
        const Word128 copy{0x02057fae, hopper ? 0x000fca000b901c44ull : 0x000fca000b981804ull};
        const Word128 zero_fill{0x02057fae, hopper ? 0x000fca0008101c44ull : 0x000fca0008181804ull};
        const Word128 guarded{0x02050fae, copy.hi};  // @P0 LDGSTS.E.BYPASS.128
        // R0 = TID.X, P0 = R0 < 13. Suppressed lanes deliberately point
        // outside the source buffer. An active bad lane must still fault.
        auto check = [&](Word128 op, Word128 destination, unsigned sources, unsigned copied,
                         bool combined, bool fault = false) {
            const auto k = fx::kernel({fx::tid, fx::lt13, src, destination, op, fx::stop}, arch);
            std::vector<std::uint8_t> input(sources * 16);
            for (unsigned i = 0; i < input.size(); ++i)
                input[i] = static_cast<std::uint8_t>(1 + i / 16);
            auto opts = fx::options(FastBackend::kScalar);
            opts.memory.global = &input;
            opts.memory.shared_size = 512;
            LaunchEnv env;
            env.block[0] = 32;
            const auto expected = Interpreter::run_result(k, env, opts);
            CHECK_EQ(expected.fault.has_value(), fault);
            if (expected.fault) CHECK_EQ(expected.fault->pc().value_or(0), 64u);
            if (expected.ctas.empty()) return;
            const auto& shared = expected.ctas[0].shared;
            CHECK_EQ(expected.ctas[0].async_open.committed_bytes, copied * 16);
            CHECK_EQ(shared[0], destination.lo == alias.lo ? copied : 1u);
            if (destination.lo == dst.lo) {
                CHECK_EQ(shared[12 * 16 + 15], 13u);
                CHECK_EQ(shared[31 * 16], sources == 32 ? 32u : 0u);
            }
            for (auto backend : backends) {
                opts.fast_backend = backend;
                const auto got = Interpreter::run_result(k, env, opts);
                CHECK(fx::same_state(expected, got));
                CHECK_EQ(got.fast_stats.coalesced_instructions, combined ? 1u : 0u);
            }
        };
        check(copy, dst, 32, 32, true);
        check(copy, alias, 32, 32, true);
        check(zero_fill, dst, 13, 32, false);
        check(guarded, dst, 13, 13, false);
        check(copy, dst, 31, 31, false, true);
    }
}

TEST(private_memory_paths_decline_observation_and_fabric) {
    if (std::endian::native != std::endian::little) return;
    struct Local final : IMemoryFabric {
        std::optional<FabricAddress> route(FabricEndpoint, std::uint64_t,
                                           std::uint64_t) const override { return {}; }
        Status transact(const FabricRequest&, MemValue&) override { return Status::success(); }
        Status fence(FabricEndpoint, AccessScope) override { return Status::success(); }
    } local;
    const auto k = fx::kernel({
        {0x000000000208783b, 0x000fca0000004200}, // LDSM.16.MT88.4 R8,[R2]
        {0x0000000102007387, 0x000fca0000100800}, // STL [R2],R1
        {0x0000000002037983, 0x000fca0000100800}}); // LDL R3,[R2]
    for (auto backend : backends) {
        auto opts = fx::options(backend);
        CHECK(fast::Program::build(k, opts));
        opts.memory.fabric = &local;
        CHECK(!fast::Program::build(k, opts));
        opts = fx::options(backend);
        opts.report_trace = true;
        CHECK(!fast::Program::build(k, opts));
        opts = fx::options(backend);
        opts.model.l1tex = L1TexMode::kTraceOnly;
        CHECK(!fast::Program::build(k, opts));
        opts = fx::options(backend);
        opts.model.l2 = L2Mode::kFunctionalEvents;
        CHECK(!fast::Program::build(k, opts));
        opts = fx::options(backend);
        opts.model.race = RaceMode::kReport;
        CHECK(!fast::Program::build(k, opts));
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

}  // namespace
