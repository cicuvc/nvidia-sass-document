#include "warp_fixture.hpp"

#include <semu/core/capability.hpp>

#include <array>
#include <cstdint>
#include <future>
#include <string_view>
#include <vector>

namespace {
using namespace semu;
using namespace semu_test;

TEST(integer_roles_are_shared_but_decoded_values_are_per_instruction) {
    // Start multiple users of each decoder before any other execution. Release
    // each kernel and switch target every round. The R, UR and immediate forms
    // name B differently, and all three add back into their own C operand.
    auto run = [](unsigned id) {
        LaunchEnv env;
        env.block = {13 + id, 1, 1};
        for (unsigned iteration = 0; iteration < 12; ++iteration) {
            const auto arch = targets[(iteration + id) % targets.size()];
            WarpFixture f(arch, {
                {0x00000008090c7c10, 0x000fca000fffe00c}, // IADD3 R12,R9,UR8,R12
                {0x00000003090d7810, 0x000fca0007ffe00d}, // IADD3 R13,R9,3,R13
                {0x00000008090e7210, 0x000fca0007ffe00e}, // IADD3 R14,R9,R8,R14
                {0x0000000409027825, 0x000fca00078e0202}, // IMAD.WIDE R2,R9,4,R2
                {0x0000000409047825, 0x000fca00078e0004}, // IMAD.WIDE.U32 R4,R9,4,R4
                {0x0000000a090a7211, 0x000fca00078018ff}, // LEA R10,P0,R9,R10,3
                {0x0000000b090b7211, 0x000fca00078228ff}, // LEA R11,P1,R9,R11,5
                {0x000000000900780c, 0x000fca0003f41270}, // ISETP.LT.AND P2,PT,R9,0,PT
                {0x000000000900780c, 0x000fca0003f84870}, // ISETP.GT.U32.XOR P4,PT,R9,0,PT
                exit_word,
            }, env);
            const auto seed = id * 19 + iteration + 7;
            f.w.ur[8] = seed;
            for (unsigned i = 0; i < env.block[0]; ++i) {
                auto& r = f.w.threads[i].gpr;
                r[2] = r[4] = r[10] = r[11] = r[12] = r[13] = r[14] = seed * 2;
                r[8] = i + 7;
                r[9] = i - 5;
            }
            f.step(9);
            for (unsigned i = 0; i < env.block[0]; ++i) {
                const auto& t = f.w.threads[i];
                const auto& r = t.gpr;
                const auto x = i - 5;
                const auto base = seed * 2;
                const auto signed_sum = 4 * (static_cast<int>(i) - 5) + static_cast<int>(base);
                const auto pair = [&](unsigned p) {
                    return r[p] | (std::uint64_t{r[p + 1]} << 32);
                };
                if (r[12] != x + seed + base || r[13] != x + 3 + base ||
                    r[14] != x + i + 7 + base || r[10] != (x << 3) + base ||
                    r[11] != (x << 5) + base || t.pred[2] != (i < 5) || t.pred[4] != (i == 5) ||
                    pair(2) != static_cast<std::uint64_t>(signed_sum) ||
                    pair(4) != std::uint64_t{x} * 4 + base)
                    return false;
            }
        }
        return true;
    };
    std::array<std::future<bool>, 6> results;
    for (unsigned i = 0; i < results.size(); ++i)
        results[i] = std::async(std::launch::async, run, i);
    for (auto& result : results) CHECK(result.get());
}

TEST(mov_uniform_indexed_gpr_source_and_destinations) {
    // tests/asm_construct/test_mov_indexed_rf.py on GB202. The same
    // raw encodings decode on all three targets. Make the immediate
    // form predicated and vary register contents across the warp.
    constexpr Word128 read{0x400327c78, 0xfca0008000f00};           // MOV R50, R[UR4]
    constexpr Word128 write{0x1000057478, 0xfca0008000f00};         // MOV R[UR5], R16
    constexpr Word128 imm{0x7654321000040878, 0xfca0008000f00};    // @P0 MOV R[UR4], imm
    LaunchEnv env;
    env.block = {32, 1, 1};
    for (auto arch : targets) {
        for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast, ExecutionMode::kMechanism}) {
            RunOptions opts;
            opts.mode = mode;
            WarpFixture f(arch, {read, write, imm, read, exit_word}, env, opts);
            f.w.ur[4] = 40;
            f.w.ur[5] = 44;
            for (unsigned i = 0; i < 32; ++i) {
                auto& t = f.w.threads[i];
                t.gpr[16] = 0x12345678u + i;
                t.gpr[40] = 0x89abcdefu - i;
                t.pred[0] = (i & 1) != 0;
            }
            f.step(3);
            CHECK_EQ(f.w.ur[4], 40u);
            CHECK_EQ(f.w.ur[5], 44u);
            for (unsigned i = 0; i < 32; ++i) {
                const auto& r = f.w.threads[i].gpr;
                CHECK_EQ(r[50], 0x89abcdefu - i);
                CHECK_EQ(r[44], 0x12345678u + i);
                CHECK_EQ(r[40], i & 1 ? 0x76543210u : 0x89abcdefu - i);
            }
            f.w.ur[4] = 44;
            f.step();
            for (unsigned i = 0; i < 32; ++i)
                CHECK_EQ(f.w.threads[i].gpr[50], 0x12345678u + i);
        }
    }
}

TEST(mov_indexed_hopper_constant_source) {
    // MOV R[UR5], c[0x0][0x210] uses a word-scaled Sb_offset (0x84).
    constexpr Word128 word{0x840000057a78, 0xfca0008000f00};
    LaunchEnv env;
    env.block = {11, 1, 1};
    RunOptions opts;
    std::vector<std::uint8_t> params{0x78, 0x56, 0x34, 0x12};
    opts.memory.params = &params;
    WarpFixture f(Architecture::kSm90, {word, exit_word}, env, opts);
    f.w.ur[5] = 44;
    f.step();
    CHECK_EQ(f.w.ur[5], 44u);
    for (unsigned i = 0; i < env.block[0]; ++i)
        CHECK_EQ(f.w.threads[i].gpr[44], 0x12345678u);
}

TEST(r2ur_nonconformity_replacement_and_accumulation) {
    // GB202 with all six destination predicates preset to 1 and Ra =
    // laneid returns 0x2a at lane zero, 0x3f in each of the other lanes.
    LaunchEnv env;
    env.block = {32, 1, 1};
    for (auto arch : targets) {
        for (unsigned nc = 0; nc <= (arch == Architecture::kSm90 ? 0u : 2u); ++nc) {
            const auto modifier = std::uint64_t(nc) << 22;
            const Word128 low{0x21072ca, 0xfca0000000000 | modifier};
            const Word128 high{0x31172ca, 0xfca0000100000 | modifier};
            WarpFixture f(arch, {low, high, exit_word}, env);
            for (unsigned i = 0; i < 32; ++i) {
                auto& t = f.w.threads[i];
                t.pred[0] = true;
                t.gpr[2] = 42 + (i & 1);
                t.gpr[3] = 13 + (i & 2);
            }
            f.step();
            CHECK(f.w.ur[16] == 42);
            for (unsigned i = 0; i < 32; ++i)
                CHECK(f.w.threads[i].pred[0] == bool(i & 1));
            f.step();
            CHECK(f.w.ur[17] == 13);
            for (unsigned i = 0; i < 32; ++i)
                CHECK(f.w.threads[i].pred[0] == bool(i & 3));
        }
    }
}

// GB202 (also checked with the cumsum and div/rem Triton operators).
// A single carry asserts Pu even if it is the last of three addends
// that overflows. The two predicate bits encode the *count* in unary.
TEST(three_input_carry_and_negated_zero) {
    constexpr Word128 sum{0x3020a7210, 0xfca000791e004};           // IADD3 R10,P0,P1,R2,R3,R4
    constexpr Word128 extended{0x3020a7210, 0xfca0001106404};      // IADD3.X ...,P2,P3
    constexpr Word128 subtract{0x80000003020a7210, 0xfca000791e804}; // IADD3 R10,P0,P1,R2,-R3,-R4
    constexpr std::array inputs{0u, 1u, 0x7fffffffu, 0x80000000u, 0xfffffffeu, 0xffffffffu};
    LaunchEnv env;
    env.block = {32, 1, 1};
    for (auto arch : targets) {
        for (auto a : inputs) {
            for (auto b : inputs) {
                WarpFixture f(arch, {sum, extended, subtract, exit_word}, env);
                for (unsigned i = 0; i < 32; ++i) {
                    auto& t = f.w.threads[i];
                    t.gpr[2] = a;
                    t.gpr[3] = b;
                    t.gpr[4] = inputs[(i / 4) % inputs.size()];
                    t.pred[2] = (i & 1) != 0;
                    t.pred[3] = (i & 2) != 0;
                }
                for (unsigned op = 0; op < 3; ++op) {
                    f.step();
                    for (unsigned i = 0; i < 32; ++i) {
                        auto& t = f.w.threads[i];
                        const auto c = t.gpr[4];
                        std::uint64_t expected = std::uint64_t{a} + b + c;
                        if (op == 1) expected += t.pred[2] + t.pred[3];
                        if (op == 2) expected = (2ull << 32) + a - b - c;
                        CHECK_EQ(t.gpr[10], static_cast<std::uint32_t>(expected));
                        CHECK_EQ(t.pred[0], (expected >> 32) >= 1);
                        CHECK_EQ(t.pred[1], (expected >> 32) >= 2);
                    }
                }
            }
        }
    }
}

TEST(carry_from_subtracting_zero) {
    constexpr Word128 hi{0xffff0a7227, 0xfca0007800802};   // IMAD.HI.U32 R10,P0,RZ,RZ,-R2.64
    constexpr Word128 wide{0xffff0a7225, 0xfca0007800802}; // IMAD.WIDE.U32 R10,P0,RZ,RZ,-R2.64
    constexpr Word128 lea{0xff020a7211, 0xfca00078001ff};  // LEA R10,P0,-R2,RZ,0
    constexpr Word128 sub{0x80000002ff0a7235, 0xfca0007800000}; // IADD R10,P0,RZ,-R2
    constexpr Word128 sub64{0xff020a7235, 0xfca0007800300};     // IADD.64 R10,P0,-R2,RZ
    for (auto arch : targets) {
        auto check = [&](Word128 op) {
            LaunchEnv env;
            env.block = {2, 1, 1};
            WarpFixture f(arch, {op, exit_word}, env);
            f.w.threads[1].gpr[2] = 1;
            f.w.threads[1].pred[0] = true;
            f.step();
            CHECK_EQ(f.w.threads[0].gpr[10], 0u);
            CHECK(f.w.threads[0].pred[0]);
            CHECK_EQ(f.w.threads[1].gpr[10], 0xffffffffu);
            CHECK(!f.w.threads[1].pred[0]);
        };
        for (auto op : {hi, wide, lea}) check(op);
        // The standalone two-input opcode has a different meaning on SM90.
        // Triton lowers the subtraction to IADD3 on SM90 and SM100.
        if (arch == Architecture::kSm120) {
            check(sub);
            check(sub64);
        }
    }
}

TEST(sm90_register_permute_aliases_predicates_and_zero_register) {
    LaunchEnv env;
    env.block = {5, 1, 1};
    WarpFixture f(Architecture::kSm90, {
        {0x4300000908090241, 0x000fda000000480a}, // @P0 GATHER.4.U4.1G R9,R8,R9,R10,1,1,1
        {0x00000009080a8218, 0x000fda000404a40a}, // @!P0 SCATTER.PAIR.U8.U8.SP R10,R8,R9,R10,0,5
        {0x240000ff08087241, 0x000fda00000008ff}, // GATHER.8.U4.1G R8,R8,RZ,RZ,0,2,0
        exit_word,
    }, env);
    for (unsigned i = 0; i < 5; ++i) {
        auto& t = f.w.threads[i];
        t.pred[0] = i == 0 || i == 4;
        t.gpr[8] = 0x76543210;
        t.gpr[9] = i == 3 ? 0xff08ee0a : 0xff00ee02;
        t.gpr[10] = 0xabcd1232;
    }
    f.step(3);
    constexpr std::uint32_t expected_b[] = {
        0xff007602, 0xff00ee02, 0xff00ee02, 0xff08ee0a, 0xff007602,
    };
    for (unsigned i = 0; i < 5; ++i) {
        const auto& r = f.w.threads[i].gpr;
        CHECK_EQ(r[8], 0x10100000u);
        CHECK_EQ(r[9], expected_b[i]);
        CHECK_EQ(r[10], i == 2 || i == 3 ? 0xabcd1054u : 0xabcd1232u);
    }
}

TEST(sm90_metadata_rank_and_sparse_padding_with_aliased_destinations) {
    LaunchEnv env;
    env.block = {6, 1, 1};
    WarpFixture f(Architecture::kSm90, {
        // @P0 GENMETADATA.MAXABS.F16.U8.1G.SORTIDX R8, R8, R9, RZ, 0, 0
        {0x0000000908080242, 0x000fda00000015ff},
        // SPMETADATA.THREAD.U16.U8_H0 R10, R8, R10, 0, 3, 6
        {0xc0000008000a720e, 0x000fda0000006f0a},
        exit_word,
    }, env);
    constexpr std::uint32_t inputs[][2] = {
        {0xc4003c00, 0x4200c000},  // (1, -4, -2, 3) -> (3, 1)
        {0x80000000, 0x80008000},  // signed zeros tie under MAXABS
        {0x7c01ffff, 0x7e00fc01},  // four NaNs, reverse tie order
        {0x101, 0}, {0x202, 0}, {0xffff, 0},  // duplicates, then an empty group
    };
    for (unsigned i = 0; i < 6; ++i) {
        auto& t = f.w.threads[i];
        t.pred[0] = i < 3;
        t.gpr[8] = inputs[i][0];
        t.gpr[9] = inputs[i][1];
        t.gpr[10] = 0x1111abcd;
    }
    f.step(2);
    constexpr std::uint32_t indices[] = {0x103, 0x302, 0x001, 0x101, 0x202, 0xffff};
    constexpr std::uint32_t nibbles[] = {0xd, 0xe, 0x4, 0x4, 0xe, 0xc};
    for (unsigned i = 0; i < 6; ++i) {
        const auto& r = f.w.threads[i].gpr;
        CHECK_EQ(r[8], indices[i]);
        CHECK_EQ(r[10], 0x1011abcdu | (nibbles[i] << 24));
    }
}

TEST(register_permute_support_is_hopper_only) {
    for (auto arch : targets) {
        const auto& manifest = CapabilityManifest::current(arch);
        for (const char* name : {"GATHER", "SCATTER", "GENMETADATA", "SPMETADATA"}) {
            const auto entries = manifest.by_mnemonic(name);
            const bool missing = arch == Architecture::kSm120 ||
                (arch == Architecture::kSm100 && std::string_view(name) == "SPMETADATA");
            CHECK(entries.empty() == missing);
            for (const auto* e : entries)
                CHECK(e->state == (arch == Architecture::kSm90 ? CapabilityState::kFunctional
                                                                : CapabilityState::kDecodeOnly));
        }
    }
    // SM100 shares these opcodes, with different target tables and operand fields.
    for (const auto word : {Word128{0x20000009080c7241, 0x000fda000000080a},
                            Word128{0x00000009080c7242, 0x000fda000000000a},
                            Word128{0x00000009080c7218, 0x000fda000001e20a}}) {
        WarpFixture f(Architecture::kSm100, {word, exit_word});
        CHECK(!interpreter_handles(*f.kernel.predecoded[0].inst));
        StepGroupFrame frame;
        f.engine.step_group(&frame, nullptr, nullptr);
        CHECK(frame.fault && frame.fault->kind() == FaultKind::kUnsupportedInstruction);
    }
}

}  // namespace

int main() { return semu_test::run_all("semu-integer"); }
