#include "test_mechanism_fixture.hpp"

namespace mechanism_test {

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
