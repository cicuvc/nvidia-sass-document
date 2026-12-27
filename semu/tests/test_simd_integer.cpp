#include <array>
#include <bit>
#include <random>

#include "simd_test.hpp"
#include "warp_fixture.hpp"

namespace {

using namespace semu;
namespace fx = semu_test::simd;
using fx::backends;
using fx::check_issues;

TEST(carry_inputs_outputs_subtraction_and_aliases_match_precise) {
    constexpr std::array values{0u, 1u, 0x7fffffffu, 0x80000000u, 0xfffffffeu, 0xffffffffu};
    LaunchEnv env;
    env.block[0] = 32;
    for (auto arch : semu_test::targets) {
        auto check = [&](std::initializer_list<Word128> words) {
            const auto k = semu_test::program(arch, words);
            const auto native = fast::Program::build(k, fx::options(FastBackend::kSimd));
            const auto jit = fast::Program::build(k, fx::options(FastBackend::kLlvm));
            CHECK(native && jit);
            if (!native || !jit) return;
            for (const auto a : values) {
                for (const auto b : values) {
                    semu_test::WarpFixture ref(arch, words, env);
                    ref.w.ur[3] = b;
                    ref.w.ur[4] = a;
                    for (unsigned i = 0; i < 32; ++i) {
                        auto& lane = ref.w.threads[i];
                        lane.gpr[2] = a;
                        lane.gpr[3] = b;
                        lane.gpr[4] = values[(i / 4) % values.size()];
                        lane.gpr[10] = 0x76543210u;
                        lane.pred[0] = i & 1;
                        lane.pred[1] = i & 2;
                    }
                    const auto before = ref.w;
                    ref.step(words.size());
                    for (auto backend : backends) {
                        const auto& plan = backend == FastBackend::kSimd ? native : jit;
                        for (auto mask : {~0u, 0x5006f06au}) {
                            auto w = before;
                            for (unsigned i = 0; i < 32; ++i) w.threads[i].active = (mask >> i) & 1;
                            FastExecutionStats stats;
                            CHECK_EQ(plan->execute(w, 0, mask, words.size(), stats), words.size());
                            check_issues(stats, backend, words.size());
                            for (unsigned lane = 0; lane < 32; ++lane) {
                                const auto& expected = (mask >> lane) & 1 ?
                                    ref.w.threads[lane] : before.threads[lane];
                                CHECK(w.threads[lane].gpr == expected.gpr);
                                CHECK(w.threads[lane].pred == expected.pred);
                                CHECK_EQ(w.threads[lane].pc, expected.pc);
                            }
                        }
                    }
                }
            }
        };
        check({{0x00000003020a7210, 0x000fca000791e004}}); // R2+R3+R4, Pu=P0 Pv=P1
        check({{0x80000003020a7210, 0x000fca000791e804}}); // R2-R3-R4, including -0
        check({{0x00000003020a7210, 0x000fca00079fe104}}); // -R2+R3+R4, Pu=PT
        check({{0x00000003020a7210, 0x000fca0000102404}}); // P0,P1 both input and output
        check({{0x8000000302ff7210, 0x000fca0000102404}}); // RZ destination, ~R3
        check({{0x8000000302027210, 0x000fca0000022404}}); // alias R2, swapped predicates
        check({{0x00000003020a7c10, 0x000fca000c112d04}}); // ~R2+UR3+~R4+!P0+!P1
        check({{0xffffffff020a7810, 0x000fca000390e404}}); // R2+0xffffffff+R4+PT+PT
        check({{0x8000000302037210, 0x000fca000791e804},   // IADD3 R3,P0,P1,R2,-R3,-R4
               {0x8000000302057210, 0x000fca0004022404},   // IADD3.X R5,P1,P0,R2,~R3,R4,!P0,P1
               {0x0000000305061c10, 0x000fca00087f2504}}); // @P1 IADD3.X R6,~R5,UR3,R4,P0,!P1
        check({{0x00000003020a7224, 0x000fca00000e0604}}); // IMAD.X R10,R2,R3,R4,P0
        check({{0x00000001020a7824, 0x000fca00000e0e04}}); // IMAD.X R10,R2,1,~R4,P0
        check({{0x00000003020a7c24, 0x000fca000c0e0604}}); // IMAD.X R10,R2,UR3,R4,!P0
        check({{0x80000004020a7e24, 0x000fca000b8e0603}}); // IMAD.X R10,R2,R3,~UR4,PT
        check({{0xffffffff020a7424, 0x000fca00078e0603}}); // IMAD.X R10,R2,R3,-1,!PT
        check({{0x8000000302037210, 0x000fca000791e804},   // IADD3 R3,P0,P1,R2,-R3,-R4
               {0x000000ffff057224, 0x000fca00000e0e04},   // IMAD.X R5,RZ,RZ,~R4,P0
               {0x0000000302021224, 0x000fca00040e0e04}}); // @P1 IMAD.X R2,R2,R3,~R4,!P0
        if (arch == Architecture::kSm120) {
            check({{0x80000003020a7235, 0x000fca0007800000}}); // IADD R10,P0,R2,-R3
            check({{0x80000003020a7235, 0x000fca0004000400}}); // IADD.X R10,P0,R2,~R3,!P0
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

TEST(uniform_bit_ops_and_lane_inputs_use_the_issuing_mask) {
    for (auto arch : semu_test::targets) {
        const auto zero = arch == Architecture::kSm90 ? 63u : 255u;
        const std::initializer_list<Word128> words{
            {0x00000000040572ca, 0x000fca00000e0000}, // R2UR PT,UR5,R4
            {0x00000000040773c4, 0x000fca000000c200}, // REDUX.SUM.S32 UR7,R4
            {0x00000000060873c4, 0x000fca000000c000}, // REDUX.SUM.U32 UR8,R6
            {0x0000000e0504789a, 0x000fca0008000000}, // USGXT.U32 UR4,UR5,14
            {0x0000000c0409729a, 0x000fca0008000200}, // USGXT.S32 UR9,UR4,UR12
            {0x0000000c0406729a, 0x000fca0008000a00}, // USGXT.W.S32 UR6,UR4,UR12
            {0x0000000c040a729a, 0x000fca0008000000}, // USGXT.U32 UR10,UR4,UR12
            {0x0000000c040b729a, 0x000fca0008000800}, // USGXT.W.U32 UR11,UR4,UR12
            {0x0000000706067292, 0x000fca00090e5705}, // ULOP3.LUT UR6,UR6,UR7,UR5,0x57,UP2
            {0x0000ffff0a0a7892, 0x000fca000f8ec000ULL | zero}, // ULOP3.LUT UR10,UR10,0xffff,URZ,0xc0,!UPT
        };
        LaunchEnv env;
        env.block[0] = 32;
        const auto kernel = semu_test::program(arch, words);
        for (auto backend : backends) {
            const auto plan = fast::Program::build(kernel, fx::options(backend));
            CHECK(plan != nullptr);
            if (!plan) continue;
            for (auto mask : {~0u, 0x4005ff20u, 0x80000000u}) {
                for (auto width : {0u, 1u, 8u, 31u, 32u, 33u, 0xffffffffu}) {
                    semu_test::WarpFixture ref(arch, words, env);
                    ref.w.ur[12] = width;
                    ref.w.upred[2] = width & 1;
                    std::uint32_t sum4 = 0, sum6 = 0;
                    for (unsigned i = 0; i < 32; ++i) {
                        auto& lane = ref.w.threads[i];
                        lane.active = (mask >> i) & 1;
                        lane.gpr[4] = 0x80003fedu - i;
                        lane.gpr[6] = 0xfffffffeu - i;
                        if (lane.active) {
                            sum4 += lane.gpr[4];
                            sum6 += lane.gpr[6];
                        }
                    }
                    auto w = ref.w;
                    ref.step(words.size());
                    FastExecutionStats stats;
                    CHECK_EQ(plan->execute(w, 0, mask, words.size(), stats), words.size());
                    CHECK_EQ(w.ur[5], 0x80003fedu - std::countr_zero(mask));
                    CHECK_EQ(w.ur[7], sum4);
                    CHECK_EQ(w.ur[8], sum6);
                    CHECK(w.ur == ref.w.ur && w.upred == ref.w.upred);
                    CHECK_EQ(stats.simd_instructions + stats.jit_instructions, 0u);
                    for (unsigned i = 0; i < 32; ++i) {
                        CHECK(w.threads[i].gpr == ref.w.threads[i].gpr);
                        CHECK(w.threads[i].pred == ref.w.threads[i].pred);
                        CHECK_EQ(w.threads[i].pc, ref.w.threads[i].pc);
                    }
                }
            }
        }
    }
    const auto unsupported = fx::kernel({
        {0x00000000040522ca, 0x000fca00000e0000}, // @P2 R2UR PT,UR5,R4
        {0x00000000000572ca, 0x000fca0000020000}, // R2UR P1,UR5,R0
        {0x00000000050703c4, 0x000fca000000c200}, // @P0 REDUX.SUM.S32 UR7,R5
        {0x00000000050773c4, 0x000fca0000008000}, // REDUX.XOR UR7,R5
        {0x0000000e0405189a, 0x000fca0008000000}, // @UP1 USGXT.U32 UR5,UR4,14
        {0x000000ff04057292, 0x000fca000c003505}, // ULOP3.LUT UP0,UR5,UR4,URZ,UR5,0x35,!UP0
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

TEST(lop3_reduction_predicates_and_dual_outputs) {
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            {0x0000000306ff7812, 0x000fca000780c0ff}, // P0 = (R6 & 3) != 0
            {0x0000001f06ff7812, 0x000fca000782f807}, // P1 = (R6 | (R7 & 31)) != 0
            {0x0000001f06ff7812, 0x000fca000401f807}, // repeat with .PAND P0,...,!P0
            {0x0000001f06087812, 0x000fca000401f807}, // both P0 and R8, .PAND !P0
            {0x0000001f06082812, 0x000fca000400f807}, // guarded dual output falls back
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
            CHECK_EQ(plan->execute(w, 0, ~0u, 5, stats), 4u);
            check_issues(stats, backend, 4);
            for (const auto& t : w.threads) {
                const auto value = t.gpr[6] | (t.gpr[7] & 31);
                CHECK_EQ(t.pred[1], value != 0);
                CHECK_EQ(t.pred[0], (t.gpr[6] & 3) != 0);
                CHECK_EQ(t.pc, 64u);
                CHECK_EQ(t.gpr[8], value);
            }
        }
    }
}

TEST(lop3_dual_outputs_alias_source_registers_and_predicates) {
    for (auto arch : semu_test::targets) {
        const auto k = fx::kernel({
            {0x0000000306067812, 0x000fca000401c0ff}, // P0=(R6 & 3) && !P0, R6 &= 3
            {0x0000000706077212, 0x000fca000002ca08}, // R7 = R6 ? R7 : R8 per bit, P1 = R7 || P0
            {0x0000000700091202, 0x000fca0000000f00}, // @P1 MOV R9, R7
            fx::fma,
        }, arch);
        for (auto backend : backends) {
            auto opts = fx::options(backend);
            opts.fast_fp_fallback = FastFpFallback::kExceptional;
            const auto plan = fast::Program::build(k, opts);
            CHECK(plan != nullptr);
            if (!plan) continue;
            for (auto mask : {~0u, 0x8555500au}) {
                WarpState w;
                for (unsigned i = 0; i < 32; ++i) {
                    auto& t = w.threads[i];
                    t.active = (mask >> i) & 1;
                    // The last slice requests replay only for the full warp.
                    // Earlier predicate or GPR writes must not leak into it.
                    t.gpr[1] = i == 29 ? 0x7f800000u : 0x3f800000u;
                    t.gpr[2] = t.gpr[3] = 0x3f800000u;
                    t.gpr[6] = 0x80 | i;
                    t.gpr[7] = (i & 4) ? ~0u : 0;
                    t.gpr[8] = (i & 8) ? 0x80000000u : 0;
                    t.gpr[9] = 42;
                    t.pred[0] = i & 16;
                }
                FastExecutionStats stats;
                CHECK_EQ(plan->execute(w, 0, mask, 4, stats), 4u);
                const bool replay = (mask >> 29) & 1;
                check_issues(stats, replay ? FastBackend::kSimd : backend, 4);
                CHECK_EQ(stats.precise_fallback_ops, replay ? 1u : 0u);
                for (unsigned i = 0; i < 32; ++i) {
                    const auto& t = w.threads[i];
                    const auto a = i & 3;
                    const bool p0 = a && !(i & 16);
                    const auto b = (i & 4) ? ~0u : 0;
                    const auto result = (a & b) | t.gpr[8];
                    const bool p1 = result || p0;
                    CHECK_EQ(t.active, bool((mask >> i) & 1));
                    CHECK_EQ(t.pc, t.active ? 64u : 0u);
                    CHECK_EQ(t.pred[0], t.active ? p0 : (i & 16) != 0);
                    CHECK_EQ(t.gpr[3], !t.active ? 0x3f800000u :
                                       i == 29 ? 0x7f800000u : 0x40000000u);
                    CHECK_EQ(t.pred[1], t.active && p1);
                    CHECK_EQ(t.gpr[6], t.active ? a : (0x80 | i));
                    CHECK_EQ(t.gpr[7], t.active ? result : b);
                    CHECK_EQ(t.gpr[9], t.active && p1 ? result : 42u);
                }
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

TEST(word_minmax_and_high_lea_without_carry) {
    for (auto arch : semu_test::targets) {
        std::vector<Word128> words{
            fx::tid, fx::lt13,
            {0x8000000000047802, 0x000fca0000000f00}, // MOV R4,INT_MIN
            {0x0000000100067848, 0x000fca0007fe0000}, // VIMNMX.U32 R6,R0,1,!PT
            {0x0000000004077248, 0x000fca00007e0100}, // VIMNMX.S32 R7,R4,R0,P0
            {0x0000000004087248, 0x000fca00047e0100}, // VIMNMX.S32 R8,R4,R0,!P0
            {0x0000000004097211, 0x000fca00078f08ff}, // LEA.HI R9,R4,R0,RZ,1
            {0x00000000040a7211, 0x000fca00078f0aff}, // LEA.HI.SX32 R10,R4,R0,1
            {0x0000000004098211, 0x000fca00078ff804}, // @!P0 LEA.HI R9,R4,R0,R4,31
        };
        if (arch == Architecture::kSm90)
            words.push_back({0x0000000400057217, 0x000fca0003800200}); // IMNMX R5,R0,R4,PT
        words.push_back(fx::stop);
        const auto k = fx::kernel(words, arch);
        LaunchEnv env;
        env.block[0] = 29;
        const auto ref = Interpreter::run_result(k, env);
        CHECK(!ref.fault);
        for (auto backend : backends) {
            const auto result = Interpreter::run_result(k, env, fx::options(backend));
            CHECK(!result.fault && fx::same_state(ref, result));
            check_issues(result.fast_stats, backend, words.size() - 2, 1);
            for (unsigned i = 0; i < 29; ++i) {
                const auto& r = result.ctas[0].warps[0].threads[i].gpr;
                if (arch == Architecture::kSm90) CHECK_EQ(r[5], 0x80000000u);
                CHECK_EQ(r[6], std::max(i, 1u));
                CHECK_EQ(r[7], i < 13 ? 0x80000000u : i);
                CHECK_EQ(r[8], i < 13 ? i : 0x80000000u);
                CHECK_EQ(r[9], i + (i < 13 ? 1u : 0x40000000u));
                CHECK_EQ(r[10], i - 1);
            }
        }
        const auto packed = fx::kernel({
            {0x0000000004087248, 0x000fca00047e0200}, // VIMNMX.U16x2 R8,R4,R0,!P0
        }, arch);
        CHECK(!fast::Program::build(packed, fx::options(FastBackend::kSimd)));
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

TEST(uniform_lut_all_tables_use_the_printed_source_order) {
    // Both test_ulop3.py and test_lop3.py index the table with A in
    // bit 2, B in bit 1 and C in bit 0. The three repeated input bytes
    // below enumerate that index, so every output byte must equal imm8.
    for (auto arch : semu_test::targets) {
        for (unsigned base = 0; base < 256; base += 32) {
            std::vector<Word128> words{
                {0xf0f0f0f000047882, 0x000fca0000000000}, // UMOV UR4,0xf0f0f0f0
                {0xcccccccc00057882, 0x000fca0000000000}, // UMOV UR5,0xcccccccc
                {0xaaaaaaaa00067882, 0x000fca0000000000}, // UMOV UR6,0xaaaaaaaa
            };
            for (unsigned i = 0; i < 32; ++i) {
                // ULOP3.LUT UR(8+i),UR4,UR5,UR6,base+i,!UPT
                words.push_back({0x0000000504007292ULL | ((8u + i) << 16),
                                 0x000fca000f8e0006ULL | ((base + i) << 8)});
            }
            words.push_back(fx::stop);
            const auto k = fx::kernel(words, arch);
            for (auto backend : {FastBackend::kScalar, FastBackend::kSimd, FastBackend::kLlvm}) {
                const auto result = Interpreter::run_result(k, {}, fx::options(backend));
                CHECK(!result.fault);
                const auto& ur = result.ctas.at(0).warps.at(0).ur;
                for (unsigned i = 0; i < 32; ++i)
                    CHECK_EQ(ur[8 + i], 0x01010101u * (base + i));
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
    // Predicate outputs, segments and special PRMT modes stay on the general path.
    const auto unsupported = fx::kernel({
        {0x0ce01f0002017f89, 0x000fca0000000000}, // SHFL.BFLY P0,R1,R2,7,31
        {0x0d000f0003037f89, 0x000fca00000e0000}, // SHFL.BFLY PT,R3,R3,8,15
        {0x0000000100087816, 0x000fca0000000102}, // PRMT.F4E R8,R0,1,R2
    });
    CHECK(!fast::Program::build(unsupported, fx::options(FastBackend::kSimd)));
}

TEST(dynamic_permute_covers_all_controls_and_sign_replication) {
    const auto before = semu_test::fail_count();
    auto reference = [](unsigned x, unsigned select, unsigned y) {
        const auto bits = std::uint64_t{x} | (std::uint64_t{y} << 32);
        unsigned word = 0;
        for (unsigned j = 0; j < 4; ++j, select >>= 4) {
            const auto data = (bits >> (8 * (select & 7))) & 255u;
            const auto byte = select & 8 ? (data >= 128 ? 255u : 0u) : data;
            word |= byte << (8 * j);
        }
        return word;
    };
    for (auto arch : {Architecture::kSm90, Architecture::kSm100, Architecture::kSm120}) {
        const auto k = fx::kernel({
            {0x0000000100067216, 0x000fca0000000002}, // PRMT R6,R0,R1,R2
            {0xc080400000077416, 0x000fca0000000001}, // PRMT R7,R0,R1,0xc0804000
            {0x0000000300087c16, 0x000fca0008000002}, // PRMT R8,R0,UR3,R2
            {0x0000000400090e16, 0x000fca0008000001}, // @P0 PRMT R9,R0,R1,UR4
            {0x00009011000a7816, 0x000fca0000000002}, // PRMT R10,R0,0x9011,R2
            {0x0000000100007216, 0x000fca0000000002}, // PRMT R0,R0,R1,R2
        }, arch);
        for (auto backend : backends) {
            const auto plan = fast::Program::build(k, fx::options(backend));
            CHECK(plan != nullptr);
            if (!plan) continue;
            FastExecutionStats stats;
            WarpState w;
            std::mt19937 random(0x41323bde);
            for (unsigned base = 0; base < 65536; base += 32) {
                w.ur[3] = random();
                w.ur[4] = random();
                std::array<unsigned, 32> source;
                for (unsigned lane = 0; lane < 32; ++lane) {
                    auto& t = w.threads[lane];
                    t.pred[0] = random() & 1;
                    source[lane] = t.gpr[0] = random();
                    // High bits must never leak into any selector byte.
                    t.gpr[1] = (base + lane) | (random() & 0xffff0000u);
                    t.gpr[2] = random();
                    t.gpr[9] = 0x12345678;
                }
                CHECK_EQ(plan->execute(w, 0, ~0u, 6, stats), 6u);
                for (unsigned i = 0; i < 32; ++i) {
                    const auto& t = w.threads[i];
                    const auto& r = t.gpr;
                    CHECK_EQ(r[6], reference(source[i], r[1], r[2]));
                    CHECK_EQ(r[7], reference(source[i], r[1], 0xc0804000u));
                    CHECK_EQ(r[8], reference(source[i], w.ur[3], r[2]));
                    CHECK_EQ(r[9], t.pred[0] ? reference(source[i], r[1], w.ur[4]) : 0x12345678u);
                    CHECK_EQ(r[10], reference(source[i], 0x9011, r[2]));
                    CHECK_EQ(r[0], r[6]);
                    if (semu_test::fail_count() != before) return;
                }
            }
            check_issues(stats, backend, 6u * 2048);
        }
    }
    const auto constant = fx::kernel({{0x0000000000087a16, 0x000fca0000000002}},
                                     Architecture::kSm90);
    CHECK(!fast::Program::build(constant, fx::options(FastBackend::kSimd)));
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

}  // namespace
