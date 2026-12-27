#include "test_mechanism_fixture.hpp"

namespace mechanism_test {

// RF-clean, no-yield W1 streams from probe_scalar_admission_depth.py,
// probe_sm90_packed_clamp.py and probe_sm100_scalar_admission_modal.py.
namespace {
constexpr Word128 alu{0x000000ffffff7210, 0x000fe20007ffe0ff}; // IADD3
constexpr Word128 transport{0x000000ff00ff7202, 0x000fe20000000f00}; // MOV
constexpr Word128 multiply{0x000000ffffff7224, 0x000fe200078e02ff}; // IMAD
constexpr Word128 packed16{0x000000ffffff7231, 0x000fe200000000ff}; // HFMA2
constexpr Word128 packed32{0x3f80000018ff7449, 0x000fe20001240019}; // FFMA2 RZ,R24,R25,1
constexpr Word128 scalar{0x000000ffffff7223, 0x000fe200000000ff}; // FFMA
constexpr Word128 mma16{0x000000ffffff7235, 0x000fe200000000ff}; // SM90 HFMA2.MMA
constexpr Word128 fp64{0x00000000ffff7229, 0x000fe200000000ff}; // DADD

void peer_issue(Fixture& f, WarpState& peer, unsigned linear, Word128 word, unsigned mask = ~0u) {
    const auto op = decode(f.arch, word);
    const auto preview = f.model.ready_cycle(peer, 0, linear, *op);
    f.model.begin(peer, 0, linear, 0, ~0u, *op);
    CHECK_EQ(f.model.current_cycle(), preview);
    CHECK(!f.model.issue(peer, mask));
    f.model.finish(peer, true);
}
}  // namespace

TEST(fixed_service_domains) {
    // At one admission per clock and two clocks of service, the initial
    // twelve credits allow issuance through t=22. The next grant is t=24.
    auto check = [](Architecture arch, Word128 a, Word128 b, bool shared) {
        Fixture f(arch);
        for (unsigned i = 0; i < 48; ++i) {
            f.issue(i % 2 ? b : a);
            const auto expected = shared && i > 22 ? 2 * i - 22 : i;
            CHECK_EQ(f.model.current_cycle(), expected);
        }
        CHECK_EQ(f.report().hazard_count, 0u);
    };
    for (auto arch : {sm90, sm100}) {
        check(arch, alu, transport, true);
        check(arch, alu, multiply, false);
        check(arch, transport, multiply, false);
        check(arch, multiply, packed16, true);
        check(arch, multiply, fp64, false);
        check(arch, multiply, scalar, false);
        check(arch, packed16, fp64, false);
    }
    check(sm90, mma16, fp64, true);
    check(sm90, mma16, packed16, false);
    check(sm100, multiply, packed32, true);
    check(sm120, alu, transport, false);
}

TEST(hopper_hfma2_mma_exposes_the_fp64_path) {
    constexpr Word128 write{0x0000000806027235, 0x000fe200000000ff}; // HFMA2.MMA R2,R6,R8,RZ
    constexpr Word128 read{0x0000000802047235, 0x000fe200000000ff}; // HFMA2.MMA R4,R2,R8,RZ
    check_edge(sm90, write, halfadd_r, 8);
    check_edge(sm90, write, iadd3_r, 8);
    check_edge(sm90, write, ffma_r, 8);
    check_edge(sm90, halfadd, read, 6);
    check_edge(sm90, dadd, read, 8);

    // test_scan2d[roll-bfloat16] uses R9 as word one, not as the base.
    constexpr Word128 bf16{0x000000ff05097235, 0x000fe200003000ff};
    constexpr Word128 store{0x0000000814007988, 0x000fe80008000c04}; // STS.128 [R20+UR4],R8
    constexpr Word128 base{0x0000001009007988, 0x000fe80008000c04};  // STS.128 [R9+UR4],R16
    check_edge(sm90, bf16, store, 7);
    check_edge(sm90, bf16, base, 8);
    // memory_order.py fences, constant materialization then global store.
    check_edge(sm90, {0x00000001ff057435, 0x001fce00000001ff},
                     {0x0000040502007986, 0x000fe2000c10f904}, 7);
    // nvcc_arrays.py emits the same constant preparation for SULD/TEX
    // and the X and Y coordinates of a surface reduction.
    check_edge(sm90, {0x00000000ff167435, 0x000fe200000001ff},
                     {0x7000060016107f99, 0x000f6200081ea900}, 7); // SULD [R22]
    check_edge(sm90, {0x3ea00000ff027435, 0x000fe200000001ff},
                     {0x2000040402047f60, 0x000f6200099e0f06}, 7); // TEX.LL R2,R4
    constexpr Word128 surface{0x7000040608007f9f, 0x000fe20008914e00}; // SURED [R8],R6
    check_edge(sm90, {0x00000001ff097435, 0x004fe200000001ff}, surface, 6);
    check_edge(sm90, {0x00000001ff067435, 0x004fe200000001ff}, surface, 8);
}

TEST(coupled_clock_samples_integer_service) {
    constexpr Word128 clock_word{0x0000000000147805, 0x000fe20000015000}; // CS2R SR_CLOCKLO
    for (auto arch : {sm90, sm100, sm120}) {
        for (auto op : {alu, multiply}) {
            Fixture f(arch);
            for (unsigned i = 0; i < 8; ++i) f.issue(op);
            f.issue(clock_word);
            // CS2R is itself an integer service client. It need not drain
            // the ordinary IMAD queue. GB202 still estimates issue time.
            CHECK_EQ(f.model.current_cycle(), arch != sm120 && op.lo == alu.lo ? 16u : 8u);
            CHECK_EQ(f.report().hazard_count, 0u);
        }
    }
}

TEST(packed_issue_floor_and_scalar_handoff) {
    auto check = [](Architecture arch, Word128 packed) {
        for (auto mask : {0u, ~0u}) {
            Fixture f(arch);
            for (unsigned i = 0; i < 16; ++i) {
                f.issue(packed, mask);
                CHECK_EQ(f.model.current_cycle(), 2u * i);
            }
            f.issue(scalar);
            CHECK_EQ(f.model.current_cycle(), 33u);
            f.issue(scalar);
            CHECK_EQ(f.model.current_cycle(), 34u);
            f.issue(packed);
            CHECK_EQ(f.model.current_cycle(), 35u);
            f.issue(alu);
            CHECK_EQ(f.model.current_cycle(), 36u);
            f.issue(packed);
            CHECK_EQ(f.model.current_cycle(), 37u);
            f.issue(scalar);
            CHECK_EQ(f.model.current_cycle(), 40u);
            CHECK_EQ(f.report().hazard_count, 0u);
        }
    };
    check(sm90, packed16);
    check(sm100, packed16);
    check(sm100, packed32);
}

TEST(packed_service_is_subcore_local) {
    for (auto arch : {sm90, sm100}) {
        for (auto mask : {0u, ~0u}) {
            Fixture f(arch);
            WarpState peer;
            peer.warp_id = 4;
            const auto other = arch == sm90 ? packed16 : packed32;
            for (unsigned i = 0; i < 32; ++i) {
                if (i % 2) peer_issue(f, peer, 4, other, mask);
                else f.issue(packed16, mask);
                CHECK_EQ(f.model.current_cycle(), i > 22 ? 2 * i - 22 : i);
            }
            WarpState third;
            third.warp_id = 8;
            const auto operation = decode(arch, scalar);
            CHECK_EQ(f.model.ready_cycle(third, 0, 8, *operation), 65u);
            CHECK_EQ(f.model.ready_cycle(third, 0, 1, *operation), 40u);
            CHECK_EQ(f.model.ready_cycle(third, 1, 0, *operation), 40u);
            f.issue(alu);
            CHECK_EQ(f.model.current_cycle(), 41u);
            CHECK_EQ(f.report().hazard_count, 0u);
        }
    }
}

TEST(b200_dense_warp_priority_expires_on_a_stall) {
    // Warps 0 and 4 share a scheduler. Different subcores can issue at
    // the same timestamps regardless of the local tie break.
    auto stream = [](Architecture arch, GroupScheduling strategy, std::vector<Word128> words) {
        words.push_back(stop);
        auto options = trace();
        options.group_schedule = strategy;
        const auto result = run(std::move(words), options, 160, {}, arch);
        CHECK(!result.fault);
        CHECK_EQ(result.mechanism.hazard_count, 0u);
        std::vector<MechanismIssue> local;
        unsigned initial = 0;
        for (const auto& event : result.mechanism.issues) {
            if (event.cycle == 0) ++initial;
            if (event.subcore == 0) local.push_back(event);
        }
        CHECK_EQ(initial, 4u);
        return local;
    };
    constexpr auto target = GroupScheduling::kTarget;
    const auto dense = schedule(nop, 1);
    for (auto arch : {sm90, sm100, sm120}) {
        for (auto policy : {target, GroupScheduling::kRoundRobin, GroupScheduling::kRunToYield}) {
            const auto local = stream(arch, policy, std::vector<Word128>(96, dense));
            const bool held = arch == sm100 && policy == target;
            CHECK_EQ(local.at(0).warp, 0u);
            CHECK_EQ(local.at(1).warp, held ? 0u : 4u);
            if (held) {
                CHECK_EQ(local.at(95).warp, 0u);
                CHECK_EQ(local.at(95).cycle, 95u);
                CHECK_EQ(local.at(97).warp, 4u);
            }
        }
    }
    const auto relinquish = schedule({0x0000000000007946, 0x000fca0003800000}, 1);
    for (auto first : {schedule(nop, 1, 7, 7, 0, true), schedule(nop, 3), packed16, relinquish}) {
        const auto local = stream(sm100, target, {first, scalar, dense});
        CHECK_EQ(local.at(0).warp, 0u);
        CHECK_EQ(local.at(1).warp, 4u);
    }
}

TEST(b200_reuse_does_not_survive_a_warp_switch) {
    // FFMA RZ,R24.reuse,R25,R26. Without a hit, two even operands.
    constexpr Word128 consumer{0x0000001918ff7223, 0x040fe2000000001a};
    for (unsigned linear : {1u, 4u}) {
        Fixture f(sm100);
        WarpState peer;
        peer.warp_id = linear;
        f.issue(consumer);
        f.issue(consumer);
        CHECK_EQ(f.model.current_cycle(), 2u);
        peer_issue(f, peer, linear, scalar);
        f.issue(consumer);
        const auto issued = f.model.current_cycle();
        f.issue(consumer);
        CHECK_EQ(f.model.current_cycle() - issued, linear == 4 ? 2u : 1u);
        CHECK_EQ(f.report().hazard_count, 0u);
    }
}

// tests/asm_construct/{probe_udp_urf,probe_urf_cross_pipe}.py
constexpr Word128 one_row{0x0000000908287292, 0x000fe2000f8e960a}; // ULOP3 UR40,UR8,UR9,UR10
constexpr Word128 three_rows{0x0000000c08287292, 0x000fe2000f8e9610}; // ULOP3 UR40,UR8,UR12,UR16

TEST(gb202_uniform_row_broadcast_and_width) {
    struct Case { Word128 word; unsigned rows; };
    constexpr Case samples[]{
        {one_row, 1},
        {{0x0000000a08287292, 0x000fe2000f8e960c}, 2}, // ULOP3 UR40,UR8,UR10,UR12
        {three_rows, 3},
        {{0x0000004948287292, 0x000fe2000f8e964a}, 1}, // UR72,UR73,UR74
        {{0x0000004b4a287292, 0x000fe2000f8e964c}, 2}, // UR74,UR75,UR76
        {{0x0000004a4a287292, 0x000fe2000f8e964a}, 1}, // UR74 three times
        {{0x00000009082872a5, 0x000fe2000f8e020a}, 1}, // UIMAD.WIDE UR40,UR8,UR9,{UR10,UR11}
        {{0x0000000d082872a5, 0x000fe2000f8e0212}, 3}, // UIMAD.WIDE UR40,UR8,UR13,{UR18,UR19}
    };
    for (const auto& [op, rows] : samples) {
        Fixture f;
        for (unsigned i = 0; i < 16; ++i) {
            f.issue(op);
            CHECK_EQ(f.report().issues.back().cycle, i * rows);
        }
        CHECK_EQ(f.report().hazard_count, 0u);
        CHECK_EQ(f.report().pipe_wait_cycles, 15u * (rows - 1));
    }
    // The assumption about row addressing is local to GB202.
    for (auto target : {sm90, sm100}) {
        Fixture f(target);
        f.issue(three_rows);
        f.issue(three_rows);
        CHECK_EQ(f.report().issues.back().cycle, 1u);
    }
}

TEST(gb202_uniform_read_service_shared_between_pipes) {
    struct Pair { Word128 gpr, uniform, predicated; };
    constexpr Pair contender[]{
        {{0x0000001918287210, 0x000fc20007ffe0ff}, {0x0000001418287c10, 0x000fc2000fffe0ff},
         {0x0000001418286c10, 0x000fc2000fffe0ff}}, // IADD3
        {{0x0000001918287223, 0x000fc2000000001a}, {0x0000001418287c23, 0x000fc2000800001a},
         {0x0000001418286c23, 0x000fc2000800001a}}, // FFMA
        {{0x0000001800287305, 0x000fc2000020d100}, {0x0000001400287d05, 0x000fc2000820d100},
         {0x0000001400286d05, 0x000fc2000820d100}}, // F2I
        {{0x0000000018287984, 0x000fc20000000800}, {0x00000014ff287984, 0x000fc20008000800},
         {0x00000014ff286984, 0x000fc20008000800}}, // LDS
        {{0x0000000012287381, 0x002fc200001ee900}, {0x0000001412287981, 0x002fc2000c1e1900},
         {0x0000001412286981, 0x002fc2000c1e1900}}, // LDG descriptor pair
    };
    for (const auto& pair : contender) {
        for (unsigned rows : {1u, 3u}) {
            const auto sensor = schedule(rows == 1 ? one_row : three_rows, 1, 7, 7, 0, true);
            for (const auto& word : {pair.gpr, pair.uniform, pair.predicated}) {
                Fixture f;
                auto& m = f.model;
                f.issue(sensor);
                WarpState peer;
                peer.warp_id = 4;
                const auto op = decode(sm120, word);
                const bool use_ur = word.lo != pair.gpr.lo;
                const bool active = word.lo != pair.predicated.lo;
                CHECK_EQ(m.ready_cycle(peer, 1, 4, *op), 0u);
                CHECK_EQ(m.ready_cycle(peer, 0, 1, *op), 0u);
                CHECK_EQ(m.ready_cycle(peer, 0, 4, *op), use_ur ? rows : 1u);
                m.begin(peer, 0, 4, 0, ~0u, *op);
                CHECK(!m.issue(peer, active ? ~0u : 0u));
                m.finish(peer, true);
                f.issue(sensor);
                CHECK_EQ(f.report().issues.back().cycle, rows == 1 ? 2u : use_ur ? 4u : 3u);
                CHECK_EQ(f.report().hazard_count, 0u);
            }
        }
    }
    Fixture solo;
    const auto op = schedule(one_row, 1, 7, 7, 0, true);
    solo.issue(op);
    solo.issue(op);
    CHECK_EQ(solo.report().issues.back().cycle, 2u);
}

TEST(gb202_uniform_row_service_during_a_gpr_grant) {
    constexpr Word128 direct{0x0000000012287381, 0x002fc200001ee900}; // LDG [R18:R19]
    constexpr Word128 descriptor{0x0000001412287981, 0x002fc2000c1e1900}; // + desc[UR20]
    struct Case { Word128 contender; unsigned stall, next; };
    for (const auto& c : {Case{direct, 1, 6}, Case{descriptor, 1, 7}, Case{direct, 4, 7}}) {
        Fixture f;
        WarpState peer;
        peer.warp_id = 4;
        auto run_peer = [&](Word128 word, unsigned clock) {
            const auto decoded = decode(sm120, word);
            f.model.begin(peer, 0, 4, 0, ~0u, *decoded);
            CHECK_EQ(f.model.current_cycle(), clock);
            CHECK(!f.model.issue(peer, ~0u));
            f.model.finish(peer, true);
        };
        f.issue(schedule(three_rows, c.stall, 7, 7, 0, true));
        run_peer(schedule(iadd3, 2, 7, 7, 0, true), 1);
        run_peer(c.contender, 3);
        // At t=3, only a ready UDP and a GPR-only competitor can
        // overlap. No variant allows the UDP itself to issue early.
        f.issue(schedule(three_rows, 1, 7, 7, 0, true));
        CHECK_EQ(f.report().issues.back().cycle, 4u);
        f.issue(schedule(three_rows, 1, 7, 7, 0, true));
        CHECK_EQ(f.report().issues.back().cycle, c.next);
        CHECK_EQ(f.report().hazard_count, 0u);
    }
}

}  // namespace mechanism_test
