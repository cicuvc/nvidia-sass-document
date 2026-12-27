#include "warp_fixture.hpp"

#include <algorithm>
#include <numeric>

namespace {
using namespace semu;
using namespace semu_test;
using Bytes = std::vector<std::uint8_t>;

RunOptions memory(Bytes& input) {
    RunOptions options;
    options.memory.global = &input;
    options.memory.shared_size = 2048;
    return options;
}

TEST(memory_fault_reports_the_failing_lane_and_effective_address) {
    constexpr Word128 load{0x2047980, 0xfca0000100900}; // LD.E R4, [R2.64]
    for (auto arch : targets) {
        Bytes input(64);
        for (const auto address : {64u, 2u}) {
            WarpFixture f(arch, {load, exit_word}, {{1, 1, 1}, {3, 1, 1}}, memory(input));
            f.w.threads[1].gpr[2] = address;
            StepGroupFrame event;
            CHECK(f.engine.step_group(&event, nullptr, nullptr));
            CHECK(event.fault);
            const auto& fault = event.fault.value();
            CHECK(fault.kind() == (address == 64 ? FaultKind::kIllegalMemoryAccess
                                                 : FaultKind::kAlignmentFault));
            CHECK(fault.active_mask() == 7);
            CHECK(fault.message().find(address == 64 ? "lane 1, 4 bytes at 0x40" :
                                                       "lane 1, 4 bytes at 0x2") != std::string::npos);
        }
    }
}

TEST(global_256_signed_displacement_and_compact_masks) {
    // LDG.E.256 R12,R8,[R2.64+0x1000] and STG.E.256 [R4.64-0x40],R8,R12.
    // The 17-bit field holds +128 and -2. A partial mask selects compact
    // registers independently in the two halves of the same 32-byte line.
    // A single-thread GB202 probe with mask 0xa5 returned words 0,2,5,7
    // in R8,R9,R12,R13 and left all other destination words untouched.
    for (auto arch : {Architecture::kSm100, Architecture::kSm120}) {
        for (unsigned mask : {0xffu, 0xa5u}) {
            const bool full = mask == 0xff;
            Word128 ld{full ? 0xfe0080040208797eull : 0x4a0080040208797eull, 0xfca000812190c};
            Word128 st{full ? 0xfffffe08040c797full : 0x2ffffe08040c797full,
                       full ? 0xfca000f121804ull : 0xfca000d121804ull};
            Bytes input(0x1080, 0xcc);
            std::iota(input.begin() + 0x1000, input.end(), 1);
            auto expected = input;
            WarpFixture f(arch, {ld, st, exit_word}, {{1, 1, 1}, {4, 1, 1}}, memory(input));
            for (unsigned lane = 0; lane < 4; ++lane) {
                auto& r = f.w.threads[lane].gpr;
                r[2] = lane * 32;
                r[4] = lane * 32 + 0x40;
                for (unsigned offset = 0; offset < 32; ++offset) {
                    const auto i = lane * 32 + offset;
                    if (mask & (1u << (offset / 4))) expected[i] = input[i + 0x1000];
                }
            }
            f.step();
            const auto& regs = f.w.threads[0].gpr;
            CHECK_EQ(regs[8], 0x04030201u);
            CHECK_EQ(regs[9], full ? 0x08070605u : 0x0c0b0a09u);
            CHECK_EQ(regs[12], full ? 0x14131211u : 0x18171615u);
            CHECK_EQ(regs[13], full ? 0x18171615u : 0x201f1e1du);
            f.step();
            CHECK(input == expected);
        }
    }
}

TEST(global_256_masked_backing_and_watchpoints) {
    constexpr Word128 get{0x473c0, 0xfca0000000000}; // GETLMEMBASE R4
    constexpr Word128 st{0x2ffffe08040c797full, 0xfca000d121804}; // [R4-64], mask 0xa5
    constexpr Word128 ld{0xfe0000040208797eull, 0xfca000812190c}; // [R2], mask 0xff
    for (auto arch : {Architecture::kSm100, Architecture::kSm120}) {
        Bytes input(256, 0x5a);
        WarpFixture f(arch, {get, st, ld, exit_word}, {}, memory(input));
        f.step();
        auto& r = f.w.threads[0].gpr;
        r[2] = r[4];
        r[3] = r[5];
        r[4] += 64;
        for (unsigned i = 0; i < 8; ++i) r[8 + i] = 100 + i;
        StepGroupFrame event;
        CHECK(f.engine.step_group(&event, nullptr, nullptr));
        CHECK(!event.fault);
        const auto base = (std::uint64_t(r[3]) << 32) | r[2];
        constexpr std::array offsets{0u, 8u, 20u, 28u};
        CHECK_EQ(event.accesses.size(), offsets.size());
        for (unsigned i = 0; i < event.accesses.size() && i < offsets.size(); ++i) {
            const auto& access = event.accesses[i];
            CHECK(access.write);
            CHECK_EQ(access.width, 4u);
            CHECK_EQ(access.address, base + offsets[i]);
        }
        f.step();
        constexpr std::array expected{100u, 0u, 101u, 0u, 0u, 104u, 0u, 105u};
        for (unsigned i = 0; i < 8; ++i) CHECK_EQ(r[8 + i], expected[i]);
        CHECK(input == Bytes(256, 0x5a));
    }
}

TEST(global_256_only_overlapping_words_race) {
    constexpr Word128 cta{0x67919, 0xfca0000002500};       // S2R R6, SR_CTAID.X
    constexpr Word128 first{0x600780c, 0xfca0003f02270};   // ISETP.EQ P0, R6, 0
    constexpr Word128 a{0x28000008040c097f, 0xfca000d121804}; // @P0 STG.256, 0xa5
    constexpr Word128 b{0xd0000008040c897f, 0xfca000a121804}; // @!P0 STG.256, 0x5a
    constexpr Word128 c{0xc8000008040c897f, 0xfca000c121804}; // @!P0 STG.256, 0x99
    for (auto arch : {Architecture::kSm100, Architecture::kSm120}) {
        for (bool overlap : {false, true}) {
            auto kernel = program(arch, {cta, first, a, overlap ? c : b, exit_word});
            Bytes input(32, 0x5a);
            auto options = memory(input);
            options.model.race = RaceMode::kReport;
            auto result = Interpreter::run_result(kernel, {{2, 1, 1}, {1, 1, 1}}, options);
            CHECK(!result.fault);
            CHECK_EQ(result.race_reports.size(), overlap ? 2u : 0u);
            for (const auto& race : result.race_reports) {
                CHECK(race.overlap_begin == 0 || race.overlap_begin == 28);
                CHECK_EQ(race.overlap_end, race.overlap_begin + 4);
            }
        }
    }
}

TEST(empty_global_image_rejects_loads_even_at_zero) {
    constexpr Word128 load{0x2047980, 0xfca0000100900}; // LD.E R4, [R2.64]
    for (auto arch : targets) {
        const auto k = program(arch, {load, exit_word});
        Bytes empty;
        auto opts = memory(empty);
        for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast, ExecutionMode::kMechanism}) {
            opts.mode = mode;
            auto result = Interpreter::run_result(k, {}, opts);
            CHECK(result.fault && result.fault->kind() == FaultKind::kIllegalMemoryAccess);
        }
        // Register-only probes deliberately omit the global image.
        CHECK(!Interpreter::run_result(k, {}, RunOptions{}).fault);
    }
}

TEST(grid_constant_alias_is_bounded_and_read_only) {
    for (auto arch : targets) {
        Kernel k;
        k.architecture = arch;
        k.meta.cbank_param_size = 32;
        Bytes params(20, 0x5c);
        MemoryService mem(k, LaunchConstants{}, params);
        const unsigned slot = arch == Architecture::kSm90 ? 0x198 : 0x348;
        std::uint64_t address[2]{};
        CHECK(mem.read_constant(slot, address, 16).ok());
        CHECK(address[1] == address[0] + 32);
        const auto padding = arch == Architecture::kSm90 ? 48 : 0;
        CHECK((address[0] + padding) % 64 == 0);
        CHECK(mem.global_mapped(address[0], 32));
        CHECK(mem.host_mapped(address[0], 32));
        CHECK(!mem.global_writable(address[0], 32));
        CHECK(!mem.host_mapped(address[0] + 1, 32));
        std::uint32_t word = 0;
        CHECK(mem.read_host(address[0], &word, 4).ok() && word == 0x5c5c5c5cu);
        CHECK(mem.write_host(address[0], &word, 4).failed());
        CHECK(!mem.global_mapped(address[0] - 1, 1));
        CHECK(!mem.global_mapped(address[0] + 1, 32));
        MemValue value{};
        CHECK(mem.load_global(address[0] + 16, {16}, value, {}).ok());
        CHECK((value == MemValue{0x5c5c5c5c, 0, 0, 0}));
        CHECK(mem.load_global(address[1], {4}, value, {}).failed());
        CHECK(mem.store_global(address[0], {4}, {12}, {}).failed());
        CHECK(mem.atom_global(address[0], 4, AtomicOp::kAdd, {1}, value).failed());
        CHECK(mem.total_global_reads() == 1 && mem.total_global_writes() == 0);
        CHECK(mem.load_global(address[0], {4}, value, {}).ok());
        CHECK(value[0] == 0x5c5c5c5c);
    }
}

TEST(cooperative_grid_uses_a_private_zeroed_launch_counter) {
    for (auto arch : targets) {
        Kernel kernel;
        kernel.architecture = arch;
        LaunchConstants launch;
        MemoryService normal(kernel, launch, {});
        launch.cooperative_grid = true;
        MemoryService first(kernel, launch, {});
        MemoryService second(kernel, launch, {});
        const unsigned slot = arch == Architecture::kSm90 ? 0x044 : 0x254;
        std::uint32_t words[2]{};
        CHECK(first.read_constant(slot, words, sizeof(words)).ok());
        const auto addr = std::uint64_t{words[0]} << 32 | words[1];
        CHECK(addr == kGridBarrierWindow);
        CHECK(normal.read_constant(slot, words, sizeof(words)).ok());
        CHECK(words[0] == 0 && words[1] == 0);
        CHECK(!normal.global_mapped(addr, 8));
        CHECK(first.global_writable(addr, 8) && first.host_mapped(addr, 8));
        CHECK(!first.global_writable(addr + 1, 8) && !first.host_mapped(addr, 9));
        MemValue value{};
        CHECK(first.atom_global(addr + 4, 4, AtomicOp::kAdd, {0x80000000}, value).ok());
        CHECK(value[0] == 0);
        CHECK(first.read_host(addr, words, sizeof(words)).ok());
        CHECK(words[0] == 0 && words[1] == 0x80000000u);
        CHECK(second.load_global(addr + 4, {4}, value, {}).ok());
        CHECK(value[0] == 0);
    }
}

TEST(generic_each_lane_selects_a_window) {
    constexpr Word128 st{0x2007385, 0xfca0000100904};    // ST.E [R2.64], R4
    constexpr Word128 ld{0x2047980, 0xfca0000100900};    // LD.E R4, [R2.64]
    constexpr Word128 add{0x40205738a, 0xfca00001e0100}; // ATOM.E.ADD PT, R5, [R2.64], R4
    constexpr Word128 query{0x20573aa, 0xfca0000000500}; // QSPC.E.S P0, R5, [R2.64]
    constexpr Word128 zero{0x2047980, 0xfca0000100906};  // LD.E R4, [R2.64], P1
    constexpr std::uint64_t addresses[]{128, kSharedWindow + 1024, kLocalWindow + kStackPointer};
    constexpr unsigned flags[]{1, 10, 4};
    LaunchEnv env;
    env.block = {3, 1, 1};
    for (auto arch : targets) {
        Bytes input(512);
        auto opts = memory(input);
        opts.model.l1tex = L1TexMode::kTraceOnly;
        WarpFixture f(arch, {query, st, add, ld, zero, exit_word}, env, opts);
        for (unsigned i = 0; i < 3; ++i) {
            auto& r = f.w.threads[i].gpr;
            r[2] = static_cast<unsigned>(addresses[i]);
            r[3] = addresses[i] >> 32;
            r[4] = i + 17;
        }
        f.step();
        for (unsigned i = 0; i < 3; ++i) {
            CHECK(f.w.threads[i].gpr[5] == flags[i]);
            CHECK(f.w.threads[i].pred[0] == (i == 1));
        }
        f.step(3);
        CHECK(input[128] == 34);
        CHECK(f.engine.ctas().at(0).shared[1024] == 36);
        for (unsigned i = 0; i < 3; ++i) {
            auto& t = f.w.threads[i];
            CHECK(t.gpr[4] == 2 * (17 + i));
            CHECK(t.gpr[5] == i + 17);
            t.gpr[2] = t.gpr[3] = 0xffffffff;
            t.pred[1] = false;
        }
        f.step();
        for (unsigned i = 0; i < 3; ++i) CHECK(f.w.threads[i].gpr[4] == 0);
    }
}

TEST(extended_addresses_always_add_the_uniform_pair) {
    // On GB202 UR5 contributes to both forms. Only Ra64 reads R3.
    constexpr Word128 narrow{0x4020579aa, 0xfca0008000100}; // QSPC.E.G P0, R5, [R2+UR4]
    constexpr Word128 wide{0x4020579aa, 0xfca000c000100};   // QSPC.E.G P0, R5, [R2.64+UR4]
    Bytes input;
    for (auto arch : targets) {
        WarpFixture f(arch, {narrow, wide, wide, exit_word}, {}, memory(input));
        auto& t = f.w.threads[0];
        f.w.ur[5] = 1;
        t.gpr[2] = 1024;
        t.gpr[3] = 1;
        f.step();
        CHECK(!t.pred[0] && t.gpr[5] == 10);
        f.step();
        CHECK(t.pred[0] && t.gpr[5] == 1);
        t.gpr[3] = 0;
        f.step();
        CHECK(!t.pred[0] && t.gpr[5] == 10);
    }
}

TEST(local_backing_stripes_and_restoration) {
    constexpr Word128 get{0x473c0, 0xfca0000000000};     // GETLMEMBASE R4
    constexpr Word128 set{0x40073c1, 0xfca0000000000};   // SETLMEMBASE R4
    constexpr Word128 st{0x802007387, 0xfca0000100a00}; // STL.64 [R2], R8
    constexpr Word128 ld{0x20a7983, 0xfca0000100a00};   // LDL.64 R10, [R2]
    constexpr Word128 ldg{0x40c7381, 0xfca00001ee900};  // LDG.E.STRONG.GPU R12, [R4.64]
    LaunchEnv env;
    env.block = {2, 1, 1};
    for (auto arch : targets) {
        Bytes data(512);
        WarpFixture f(arch, {get, st, ldg, set, st, ld, get, set, ld, exit_word}, env, memory(data));
        f.step();
        const auto low = f.w.threads[0].gpr[4], high = f.w.threads[0].gpr[5];
        for (unsigned i = 0; i < 2; ++i) {
            auto& r = f.w.threads[i].gpr;
            CHECK(r[4] == low && r[5] == high);
            r[2] = kStackPointer - 0x400;
            r[4] += (1 - i) * 4;  // select the other lane
            r[8] = 10 + i;
            r[9] = 20 + i;
        }
        f.step(2);
        for (unsigned i = 0; i < 2; ++i) {
            auto& r = f.w.threads[i].gpr;
            CHECK(r[12] == 11 - i);
            r[4] = 128;
            r[5] = 0;
            r[8] = 30 + i;
            r[9] = 40 + i;
        }
        f.step(4);
        for (unsigned i = 0; i < 2; ++i) {
            auto& r = f.w.threads[i].gpr;
            CHECK(data[128 + 4 * i] == 30 + i);
            CHECK(data[256 + 4 * i] == 40 + i);
            CHECK(r[10] == 30 + i && r[11] == 40 + i);
            CHECK(r[4] == 128 && r[5] == 0);
            r[4] = low;
            r[5] = high;
        }
        f.step(2);
        for (unsigned i = 0; i < 2; ++i) {
            const auto& r = f.w.threads[i].gpr;
            CHECK(r[10] == 10 + i && r[11] == 20 + i);
        }
    }
}

TEST(uniform_memory_one_operation_per_warp) {
    // USTGR.E.64.STRONG.GPU [UR2+16], UR4
    // UREDGR.E.ADD.STRONG.SYS [UR2+4], UR4
    // UREDGR.E.ADD.U64.STRONG.SYS [UR2], UR4
    Bytes data(64);
    LaunchEnv env;
    env.block = {32, 1, 1};
    WarpFixture f(Architecture::kSm100,
                  {{0x100402007377, 0xfca000808ea00}, {0x40402007378, 0xfca0008094000},
                   {0x402007378, 0xfca0008094400}, exit_word}, env, memory(data));
    f.w.ur[2] = 16;
    f.w.ur[4] = 7;
    f.w.ur[5] = 3;
    f.step(3);
    CHECK(data[32] == 7 && data[36] == 3);
    CHECK(data[16] == 7 && data[20] == 10);
}

TEST(cp_async_ignores_descriptor_and_zero_fills_false_source) {
    // ptxas cp.async.cg.shared.global [sm], [%p], 16, %ignore
    // LDGSTS.E.BYPASS.128 [R5], desc[UR4][R2.64], P0
    // Hopper decodes SZ_32_64_128=6, Blackwell decodes SIZE2=2.
    for (auto arch : targets) {
        const Word128 copy{0x2057fae, arch == Architecture::kSm90 ?
                          0x4fe80008101c44ULL : 0x8fe80008181804ULL};
        Bytes input(16);
        std::iota(input.begin(), input.end(), 1);
        LaunchEnv env;
        env.block = {3, 1, 1};
        WarpFixture f(arch, {copy, exit_word}, env, memory(input));
        auto& cta = f.engine.ctas().at(0);
        f.w.ur[4] = 0x11223344;
        f.w.ur[5] = 0x55667788;
        for (unsigned lane = 0; lane < 3; ++lane) {
            auto& t = f.w.threads[lane];
            t.gpr[5] = 16 * lane;
            t.pred[0] = lane != 1;
            // An invalid pointer must never be dereferenced on a false lane.
            t.gpr[2] = t.pred[0] ? 0u : 0xffffffffu;
        }
        std::fill_n(cta.shared.begin(), 49, 0xcc);
        f.step();
        CHECK(std::equal(input.begin(), input.end(), cta.shared.begin()));
        CHECK(std::equal(input.begin(), input.end(), cta.shared.begin() + 32));
        CHECK(std::all_of(cta.shared.begin() + 16, cta.shared.begin() + 32,
                          [](auto v) { return v == 0; }));
        CHECK(cta.shared[48] == 0xcc);
        CHECK(cta.async_open.committed_bytes == 48);
        CHECK(cta.async_open.copies.size() == 3);
    }
}

TEST(cp_async_uniform_shared_base) {
    // LDGSTS.E.64 [R5+UR4], [R6.64]
    const Word128 copy{0x6057dae, 0x5ca000b9a0404};
    Bytes data(8, 0x5a);
    WarpFixture f(Architecture::kSm120, {copy, exit_word}, {}, memory(data));
    f.w.ur[4] = 128;
    f.w.threads[0].gpr[5] = 16;
    f.step();
    const auto& shared = f.engine.ctas().at(0).shared;
    CHECK(shared[16] == 0);
    CHECK(shared[143] == 0);
    CHECK(std::equal(data.begin(), data.end(), shared.begin() + 144));
    CHECK(shared[152] == 0);
}


TEST(shared_popc_inc_contributes_one_per_active_lane_and_address) {
    // NVRTC 12.4 shared_bins: ATOMS.POPC.INC.32 RZ, [R4+UR4].
    constexpr Word128 inc{0x04ff7f8c, 0x0003e2000d800004};
    // CPU-only variation with @P0 and a live destination R6. Retain the
    // interpreter's lane order for contending updates. Actual GPU order can vary.
    constexpr Word128 predicated{0x04060f8c, inc.hi};
    for (auto arch : targets) {
        Bytes input(32);
        WarpFixture f(arch, {inc, predicated, exit_word}, {{1, 1, 1}, {6, 1, 1}}, memory(input));
        auto& shared = f.engine.ctas().at(0).shared;
        f.w.ur[4] = 128;
        std::fill_n(shared.begin() + 128, 4, 0xff);
        for (unsigned i = 0; i < 6; ++i) {
            auto& t = f.w.threads[i];
            t.gpr[4] = 4 * (i % 2);
            t.gpr[6] = 42;
            t.pred[0] = i != 0 && i != 3;
        }
        f.step();
        CHECK(shared[128] == 2 && shared[132] == 3);
        f.step();
        constexpr unsigned old[]{42, 3, 2, 42, 3, 4};
        for (unsigned i = 0; i < 6; ++i) CHECK(f.w.threads[i].gpr[6] == old[i]);
        CHECK(shared[128] == 4 && shared[132] == 5);
        CHECK(shared[129] == 0 && shared[131] == 0 && shared[136] == 0);
    }
}

TEST(shared_arrive_does_not_alias_the_implicit_increment) {
    // This neighboring 64-bit opcode also has no Rb. Leave the shared
    // word intact until the ARRIVE state transition is modeled.
    constexpr Word128 arrive{0xff007f8c, 0x000fe2000d000400};
    for (auto arch : targets) {
        Bytes input(32);
        WarpFixture f(arch, {arrive, exit_word}, {{1, 1, 1}, {1, 1, 1}}, memory(input));
        f.w.ur[0] = 128;
        StepGroupFrame frame;
        CHECK(f.engine.step_group(&frame, nullptr, nullptr));
        CHECK(frame.fault && frame.fault->kind() == FaultKind::kUnsupportedInstruction);
        CHECK(f.engine.ctas().at(0).shared[128] == 0);
    }
}

TEST(generic_popc_inc_selects_the_address_window) {
    // CPU-only ATOM.E.POPC.INC.32 P0, R6, [R4.64+UR4]. Address size
    // moves from bit 70 on Hopper to bit 63 on Blackwell.
    for (auto arch : targets) {
        const auto inc = arch == Architecture::kSm90
            ? Word128{0x04067f8a, 0x000fe2000d900144}
            : Word128{0x8000000004067f8a, 0x000fe2000d900104};
        Bytes input(256);
        WarpFixture f(arch, {inc, exit_word}, {{1, 1, 1}, {2, 1, 1}}, memory(input));
        input[128] = 7;
        f.w.ur[4] = 128;
        f.w.threads[1].gpr[4] = static_cast<unsigned>(kSharedWindow);
        f.w.threads[1].gpr[5] = kSharedWindow >> 32;
        f.step();
        CHECK(input[128] == 8 && f.w.threads[0].gpr[6] == 7);
        CHECK(f.engine.ctas().at(0).shared[128] == 1 && f.w.threads[1].gpr[6] == 0);
        CHECK(f.w.threads[0].pred[0] && f.w.threads[1].pred[0]);
    }
}

TEST(half_and_bfloat_atomic_fields_round_independently) {
    // probe_redg_reds.py: 16-bit min skips a qNaN. Signed-zero ties
    // and a 2-byte reduction cannot alter the adjacent half.
    Bytes bytes(16);
    MemValue before{0x49004900, 0x00008000, 0x40004000, 0x3c003c00};
    MemValue input{0x7e004000, 0x80000000, 0x42003c00, 0x38004200};
    MemValue old{}, result{};
    CHECK(MemoryService::sts(bytes, 0, 0, {16}, before).ok());
    CHECK(MemoryService::atomic_shared(bytes, 0, 16, {AtomicOp::kMin, AtomicFormat::kF16},
                                       input, old).ok());
    CHECK(old == before);
    CHECK(MemoryService::lds(bytes, 0, 0, {16}, result).ok());
    CHECK(result[0] == 0x49004000 && result[1] == 0x80008000);
    CHECK(result[2] == 0x40003c00 && result[3] == 0x38003c00);
    CHECK(MemoryService::atomic_shared(bytes, 2, 2, {AtomicOp::kAdd, AtomicFormat::kF16},
                                       {0x4000}, old).ok());
    CHECK(old[0] == 0x4900);
    CHECK(MemoryService::lds(bytes, 0, 0, {4}, result).ok());
    CHECK(result[0] == 0x4a004000);
    CHECK(MemoryService::sts(bytes, 8, 0, {4}, {0x3f804000}).ok());
    CHECK(MemoryService::atomic_shared(bytes, 8, 4, {AtomicOp::kAdd, AtomicFormat::kBF16},
                                       {0x3f803f80}, old).ok());
    CHECK(MemoryService::lds(bytes, 8, 0, {4}, result).ok());
    CHECK(result[0] == 0x40004040);
}

TEST(float_atomic_ftz_and_double_precision) {
    Bytes bytes(16);
    MemValue old{};
    const AtomicOperation add{AtomicOp::kAdd, AtomicFormat::kF32};
    CHECK(MemoryService::atomic_shared(bytes, 0, 4, add, {1}, old).ok());
    CHECK(bytes[0] == 1);
    CHECK(MemoryService::atomic_shared(bytes, 0, 4,
        {AtomicOp::kAdd, AtomicFormat::kF32, true}, {1}, old).ok());
    CHECK(old[0] == 1 && bytes[0] == 0);
    CHECK(MemoryService::sts(bytes, 0, 0, {8}, {0, 0x3ff00000}).ok());
    CHECK(MemoryService::atomic_shared(bytes, 0, 8, {AtomicOp::kAdd, AtomicFormat::kF64},
                                       {0, 0x3cb00000}, old).ok());  // 1 + 2^-52
    CHECK(old[0] == 0 && old[1] == 0x3ff00000);
    CHECK(MemoryService::lds(bytes, 0, 0, {8}, old).ok());
    CHECK(old[0] == 1 && old[1] == 0x3ff00000);
    const auto snapshot = bytes;
    CHECK(MemoryService::atomic_shared(bytes, 0, 4, {AtomicOp::kMin, AtomicFormat::kF32},
                                       {0}, old).failed());
    CHECK(MemoryService::atom_shared(bytes, 0, 16, AtomicOp::kCas, {9}, old).failed());
    CHECK(bytes == snapshot);
}

TEST(sass_compare_exchange_128_all_words) {
    const Word128 cas{0x8021073a9, 0xfca00001ee90c};   // ATOMG.E.CAS.128 R16,[R2],R8,R12
    const Word128 exch{0x8021073a8, 0xfca00041ee900};  // ATOMG.E.EXCH.128 R16,[R2],R8
    Bytes bytes(16);
    CHECK(MemoryService::sts(bytes, 0, 0, {16}, {1, 2, 3, 4}).ok());
    WarpFixture f(Architecture::kSm120, {cas, cas, exch, exit_word}, {}, memory(bytes));
    auto& r = f.w.threads[0].gpr;
    for (unsigned i = 0; i < 4; ++i) {
        r[8 + i] = i + 1;
        r[12 + i] = 42 + i;
    }
    r[11] = 0;
    f.step();
    CHECK(r[16] == 1 && r[19] == 4 && bytes[12] == 4);
    r[11] = 4;
    f.step();
    CHECK(r[16] == 1 && r[19] == 4 && bytes[12] == 45);
    f.step();
    CHECK(r[16] == 42 && r[19] == 45 && bytes[12] == 4);
}

TEST(sass_redg_packed_eight_and_f32) {
    const Word128 half{0x8020079a6, 0xfca000010e500}; // REDG.E.ADD.F16x8.RN [R2], R8
    const Word128 single{0x7020079a6, 0xfca000010f900}; // REDG.E.ADD.F32.RN [R2], R7
    Bytes bytes(32);
    WarpFixture f(Architecture::kSm120, {half, single, exit_word},
                  {{1,1,1}, {32,1,1}}, memory(bytes));
    for (auto& lane : f.w.threads) {
        for (unsigned i = 8; i < 12; ++i) lane.gpr[i] = 0x3c003c00;
        lane.gpr[7] = 0x3fc00000;  // 1.5
    }
    f.step();
    for (auto& lane : f.w.threads) lane.gpr[2] = 16;
    f.step();
    MemValue result{};
    CHECK(MemoryService::lds(bytes, 0, 0, {16}, result).ok());
    for (auto word : result) CHECK(word == 0x50005000); // 32 in every half
    CHECK(MemoryService::lds(bytes, 16, 0, {4}, result).ok());
    CHECK(result[0] == 0x42400000); // 48
}

}  // namespace

int main() { return semu_test::run_all("semu-memory-isa"); }
