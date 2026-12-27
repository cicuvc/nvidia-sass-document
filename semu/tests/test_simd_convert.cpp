#include <bit>
#include <random>

#include <semu/fp/fp.hpp>

#include "../src/interpreter/common/packed.hpp"
#include "../src/interpreter/common/packed_float.hpp"
#include "simd_test.hpp"

namespace {

using namespace semu;
namespace fx = semu_test::simd;
using fx::backends;
using fx::check_issues;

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

TEST(pack_fp8_saturates_once_at_every_rounding_boundary) {
    using packed::Format;
    const auto before = semu_test::fail_count();
    std::vector<unsigned> inputs{
        0, 0x80000000u, 1, 0x807fffffu, 0x00800000u, 0x7f7fffffu, 0xff7fffffu,
        0x7f800000u, 0xff800000u, 0x7fc00000u, 0xff800001u,
    };
    // Adjacent values and their halfway point are all exactly representable
    // in FP32. Check the tie and its immediate FP32 neighbors on both sides.
    for (auto fmt : {Format::E4M3, Format::E5M2}) {
        for (unsigned n = 0; n < packed::layout(fmt).max_finite(); ++n) {
            const auto mid = (packed::unpack(fmt, n) + packed::unpack(fmt, n + 1)) / 2;
            const auto bits = std::bit_cast<unsigned>(static_cast<float>(mid));
            for (auto raw : {bits - 1, bits, bits + 1}) {
                inputs.push_back(raw);
                inputs.push_back(raw | 0x80000000u);
            }
        }
    }
    std::mt19937 random(0x736d3930);
    while (inputs.size() < 16384) inputs.push_back(random());
    auto pack = [](Format fmt, unsigned x) {
        return packed::pack(fmt, std::bit_cast<float>(x), true, false);
    };
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            {0x000000050408723e, 0x000fca0004807006}, // E4M3.H0 R8,R4,R5,R6
            {0x000000040509723e, 0x000fca0004806106}, // E5M2.H1 R9,R5,R4,R6
            {0x000000040506023e, 0x000fca0004807106}, // @P0 E4M3.H1 R6,R5,R4,R6
            {0x000000050405823e, 0x000fca00048060ff}, // @!P0 E5M2.H0 R5,R4,R5,RZ
        }, arch);
        for (auto backend : backends) {
            const auto plan = fast::Program::build(k, fx::options(backend));
            CHECK(plan);
            if (!plan) return;
            FastExecutionStats stats;
            WarpState w;
            for (unsigned base = 0; base < inputs.size(); base += 32) {
                for (unsigned i = 0; i < 32; ++i) {
                    auto& t = w.threads[i];
                    t.gpr[4] = inputs[base + i];
                    t.gpr[5] = inputs[base + (i ^ 31)];
                    t.gpr[6] = 0x87654321u;
                    t.pred[0] = i & 1;
                }
                CHECK_EQ(plan->execute(w, 0, ~0u, 4, stats), 4u);
                for (unsigned i = 0; i < 32; ++i) {
                    const auto& r = w.threads[i].gpr;
                    const auto a = inputs[base + i], b = inputs[base + (i ^ 31)];
                    const auto x = pack(Format::E4M3, a), y = pack(Format::E4M3, b);
                    const auto u = pack(Format::E5M2, a), v = pack(Format::E5M2, b);
                    CHECK_EQ(r[8], 0x43210000u | (x << 8) | y);
                    CHECK_EQ(r[9], 0x87650000u | (v << 8) | u);
                    CHECK_EQ(r[6], i & 1 ? 0x87650000u | (y << 8) | x : 0x87654321u);
                    CHECK_EQ(r[5], i & 1 ? b : (u << 8) | v);
                    if (semu_test::fail_count() != before) return;
                }
            }
            check_issues(stats, backend, inputs.size() / 8);
            CHECK_EQ(stats.fast_fp_ops + stats.precise_fallback_ops, 0u);
        }
        const auto slow = fx::kernel({
            {0x000000050408723e, 0x000fca0004805006}, // unsaturated E4M3
            {0x000000050408723e, 0x000fca0004807806}, // RELU E4M3
        }, arch);
        CHECK(!fast::Program::build(slow, fx::options(FastBackend::kSimd)));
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

TEST(unpack_all_fp8_pairs_and_convert_all_half_bfloat_patterns) {
    const auto before = semu_test::fail_count();
    using packed::Format;
    auto reference = [](Format format) {
        std::array<unsigned, 256> table{};
        for (unsigned i = 0; i < table.size(); ++i)
            table[i] = packed::pack(Format::F16, packed::unpack(format, i), false, false);
        return table;
    };
    const auto e4 = reference(Format::E4M3), e5 = reference(Format::E5M2);
    auto pair = [](const auto& table, unsigned bits) {
        return table[bits & 255] | (table[bits >> 8] << 16);
    };
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            {0x00000008ff0d723e, 0x000fca00020006ff}, // F2FP.F16.E4M3.UNPACK_B R13,R8
            {0x00000008ff0e723e, 0x000fca00030006ff}, // F2FP.F16.E4M3.UNPACK_B R14,R8.H1
            {0x00000008ff0f723e, 0x000fca00020004ff}, // F2FP.F16.E5M2.UNPACK_B R15,R8
            {0x00000008ff10723e, 0x000fca00030004ff}, // F2FP.F16.E5M2.UNPACK_B R16,R8.H1
            {0x0000000800097304, 0x000fca0000102000}, // F2F.BF16.F16 R9,R8
            {0x10000008000a7304, 0x000fca0000102000}, // F2F.BF16.F16 R10,R8.H1
            {0x00000008000b7304, 0x000fca0000400800}, // F2F.F16.BF16 R11,R8
            {0x1000000800087304, 0x000fca0000400800}, // F2F.F16.BF16 R8,R8.H1
        }, arch);
        for (auto backend : backends) {
            auto opts = fx::options(backend);
            opts.fast_fp_fallback = FastFpFallback::kExceptional;
            const auto plan = fast::Program::build(k, opts);
            CHECK(plan != nullptr);
            if (!plan) continue;
            WarpState warp;
            FastExecutionStats stats;
            for (unsigned base = 0; base < 65536; base += 32) {
                for (unsigned i = 0; i < 32; ++i) {
                    const auto h = base + i;
                    warp.threads[i].gpr[8] = h | ((h ^ 0xffffu) << 16);
                }
                CHECK_EQ(plan->execute(warp, 0, ~0u, 8, stats), 8u);
                for (unsigned i = 0; i < 32; ++i) {
                    const auto lo = base + i, hi = lo ^ 0xffffu;
                    const auto& r = warp.threads[i].gpr;
                    CHECK_EQ(r[13], pair(e4, lo));
                    CHECK_EQ(r[14], pair(e4, hi));
                    CHECK_EQ(r[15], pair(e5, lo));
                    CHECK_EQ(r[16], pair(e5, hi));
                    CHECK_EQ(r[9], fp::f2f(lo, 3, 0, fp::Rnd::kRn, false, false));
                    CHECK_EQ(r[10], fp::f2f(hi, 3, 0, fp::Rnd::kRn, false, false));
                    CHECK_EQ(r[11], fp::f2f(lo, 0, 3, fp::Rnd::kRn, false, false));
                    CHECK_EQ(r[8], fp::f2f(hi, 0, 3, fp::Rnd::kRn, false, false));
                    if (semu_test::fail_count() != before) return;
                }
            }
            CHECK_EQ(stats.fast_fp_ops, 0u);
            CHECK_EQ(stats.precise_fallback_ops, 65536u * 4);
            CHECK_EQ(stats.simd_instructions + stats.jit_instructions, 2048u * 8);
        }
        const auto relu = fx::kernel({{0x00000008ff0f723e, 0x000fca0002000eff}}, arch);
        CHECK(!fast::Program::build(relu, fx::options(FastBackend::kSimd)));
    }
}

TEST(narrow_slices_keep_lane_order_and_replay_from_original_inputs) {
    const auto k = fx::kernel({
        {0x0000000800097304, 0x000fca0000102000}, // F2F.BF16.F16 R9,R8
        {0x10000008000a7304, 0x000fca0000102000}, // F2F.BF16.F16 R10,R8.H1
        {0x0000541009087816, 0x000fca000000000a}, // PRMT R8,R9,0x5410,R10
        {0x0000000504040221, 0x000fca0000000000}, // @P0 FADD R4,R4,R5
    });
    auto opts = fx::options(FastBackend::kLlvm);
    opts.fast_fp_fallback = FastFpFallback::kExceptional;
    const auto plan = fast::Program::build(k, opts);
    CHECK(plan != nullptr);
    if (!plan) return;
    for (const bool replay : {false, true}) {
        WarpState w;
        constexpr unsigned guards = 0x83101925u;
        for (unsigned i = 0; i < 32; ++i) {
            auto& lane = w.threads[i];
            lane.pred[0] = (guards >> i) & 1;
            lane.gpr[4] = 0x3f800000;
            lane.gpr[5] = replay && i == 31 ? 0x7f800000 : 0x3f800000;
            lane.gpr[8] = 0xc0003c00 + 0x00080008 * i;
        }
        FastExecutionStats stats;
        CHECK_EQ(plan->execute(w, 0, ~0u, 4, stats), 4u);
        CHECK_EQ(stats.precise_fallback_ops, 64u + replay);
        CHECK_EQ(stats.fast_fp_ops, static_cast<unsigned>(std::popcount(guards)) - replay);
        CHECK_EQ(stats.simd_instructions + stats.jit_instructions, 4u);
        if (replay) CHECK_EQ(stats.simd_instructions, 4u);
        for (unsigned i = 0; i < 32; ++i) {
            const auto& lane = w.threads[i];
            CHECK_EQ(lane.gpr[8], 0xc0003f80u + 0x00010001u * i);
            CHECK_EQ(lane.gpr[4], replay && i == 31 ? 0x7f800000u :
                                  lane.pred[0] ? 0x40000000u : 0x3f800000u);
        }
    }
}

TEST(long_packed_expansion_uses_simd_when_over_the_jit_budget) {
    std::vector<Word128> words;
    for (unsigned dst = 16; dst < 48; ++dst)
        words.push_back({0x00000008ff00723eULL | (dst << 16), 0x000fca00020006ff});
    const auto k = fx::kernel(words);
    const auto plan = fast::Program::build(k, fx::options(FastBackend::kLlvm));
    CHECK(plan != nullptr);
    if (!plan) return;
    WarpState warp;
    warp.threads[0].gpr[8] = 0xb838;
    FastExecutionStats stats;
    CHECK_EQ(plan->execute(warp, 0, ~0u, 32, stats), 32u);
    CHECK_EQ(stats.simd_instructions, 32u);
    for (unsigned dst = 16; dst < 48; ++dst)
        CHECK_EQ(warp.threads[0].gpr[dst], 0xbc003c00u);
}

TEST(packed_products_use_exact_significands_and_handle_extreme_scales) {
    const auto before = semu_test::fail_count();
    MemoryService memory(std::vector<std::uint8_t>{}, 256, 256);
    constexpr unsigned extreme[]{
        0, 0x8000, 0x0001, 0x007f, 0x0080, 0x807f, 0x3f00, 0x3f80,
        0x3c00, 0x7c00, 0x7f80, 0xff80, 0x7f7f, 0xffff, 0x7fc1, 0x3fff};
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            {0x00000009080a7232, 0x000fca0000000000}, // HMUL2 R10,R8,R9
            {0x00000009080b7232, 0x000fca0000200000}, // HMUL2.BF16_V2 R11,R8,R9
            {0x20000009080c7232, 0x000fca0000200000}, // HMUL2.BF16_V2 R12,R8,R9.H0_H0
            {0x20000004080d0c32, 0x000fca0008000c00}, // @P0 HMUL2 R13,R8.H1_H1,UR4.H0_H0
            {0x47004200080e0832, 0x000fca0000000c00}, // @P0 HMUL2 R14,R8.H1_H1,7,3
            {0x40e0c040080f7832, 0x000fca0000200800}, // HMUL2.BF16_V2 R15,R8.H0_H0,7,-3
            {0x7780778008107832, 0x000fca0000200000}, // HMUL2.BF16_V2 R16,R8,2^112,2^112
            {0x7e00000008117832, 0x000fca0000000000}, // HMUL2 R17,R8,NaN,0
            {0x0000000908087232, 0x000fca0000200c00}, // HMUL2.BF16_V2 R8,R8.H1_H1,R9
        }, arch);
        const auto unsupported = fx::kernel({
            {0x00000009080a7232, 0x000fca0000001000}, // HMUL2.FMZ R10,R8,R9
            {0x00000009080a7232, 0x000fca0000002000}, // HMUL2.SAT R10,R8,R9
            {0x00000009080a7232, 0x000fca0000000100}, // HMUL2 R10,-R8,R9
            {0x47004200080e7832, 0x000fca0000002000}, // HMUL2.SAT R14,R8,7,3
        }, arch);
        CHECK(!fast::Program::build(unsupported, fx::options(FastBackend::kSimd)));
        for (auto backend : backends) {
            const auto plan = fast::Program::build(k, fx::options(backend));
            CHECK(plan != nullptr);
            if (!plan) continue;
            WarpState w, oracle;
            std::mt19937 gen(0xa7bf2400u + static_cast<unsigned>(arch));
            FastExecutionStats stats;
            // Every possible left element, combined with random right
            // operands and an independent scale on the high half.
            for (unsigned base = 0; base < 65536; base += 32) {
                const unsigned guard = gen() | 1u;
                w.ur[4] = oracle.ur[4] = gen();
                for (unsigned i = 0; i < 32; ++i) {
                    const auto h = base + i;
                    auto& r = w.threads[i].gpr;
                    r[8] = h | ((h ^ 0xffffu) << 16);
                    r[9] = (gen() & 0xffffu) | (extreme[i % std::size(extreme)] << 16);
                    r[13] = r[14] = 0xdeadbeef;
                    w.threads[i].pred[0] = (guard >> i) & 1;
                    oracle.threads[i].gpr[8] = r[8];
                    oracle.threads[i].gpr[9] = r[9];
                    oracle.threads[i].gpr[13] = r[13];
                    oracle.threads[i].gpr[14] = r[14];
                }
                for (const auto& word : k.predecoded) {
                    std::optional<Fault> fault;
                    const auto mask = word.inst->guard_pred == 0 ? guard : ~0u;
                    CHECK(execute_packed(oracle, mask, *word.inst, memory,
                                         ExecutionMode::kPrecise, &fault).ok());
                    CHECK(!fault);
                }
                const auto words = k.predecoded.size();
                CHECK_EQ(plan->execute(w, 0, ~0u, words, stats), words);
                for (unsigned i = 0; i < 32; ++i)
                    for (unsigned r : {8u, 10u, 11u, 12u, 13u, 14u, 15u, 16u, 17u})
                        CHECK_EQ(w.threads[i].gpr[r], oracle.threads[i].gpr[r]);
                if (semu_test::fail_count() != before) return;
            }
            CHECK_EQ(stats.simd_instructions + stats.jit_instructions, k.predecoded.size() * 2048);
            CHECK_EQ(stats.fast_fp_ops + stats.precise_fallback_ops, 0u);
        }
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

TEST(late_integer_range_failure_replays_gprs_and_predicates_even_without_fp_checks) {
    // The final lane requires a precise conversion. Any earlier partial
    // writeback would increment R4 twice, toggle P0 twice or convert an
    // already converted value in R6.
    const auto k = fx::kernel({
        fx::add,
        {0x000000070600720c, 0x000fca0000705a70}, // P0 ^= R6 != R7
        {0x0000000600067305, 0x000fca000020f100}, // F2I.TRUNC.NTZ R6,R6
        fx::pred_add});
    for (const auto backend : backends) {
        const auto plan = fast::Program::build(k, fx::options(backend));
        CHECK(plan);
        if (!plan) continue;
        for (auto mask : {~0u, 0x7fffffffu, 0x82010204u}) {
            WarpState w;
            for (unsigned i = 0; i < 32; ++i) {
                auto& t = w.threads[i];
                t.active = (mask >> i) & 1;
                t.pred[0] = i & 1;
                t.gpr[4] = i;
                t.gpr[6] = i == 31 ? 0x7fc00001u : std::bit_cast<unsigned>(i + 1.5f);
            }
            FastExecutionStats stats;
            CHECK_EQ(plan->execute(w, 0, mask, 4, stats), 4u);
            const bool replay = mask >> 31;
            check_issues(stats, replay ? FastBackend::kSimd : backend, 4u);
            CHECK_EQ(stats.precise_fallback_ops, replay ? 1u : 0u);
            for (unsigned i = 0; i < 32; ++i) {
                const auto& t = w.threads[i];
                CHECK_EQ(t.pred[0], bool(i & 1) != t.active);
                CHECK_EQ(t.gpr[4], t.active ? i + 1 + (i & 1) : i);
                if (t.active) CHECK_EQ(t.gpr[6], i == 31 ? 0u : i + 1);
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

}  // namespace
