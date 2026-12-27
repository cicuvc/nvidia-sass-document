#include "async_fixture.hpp"
#include "test_framework.hpp"

namespace {

using namespace semu;
using namespace semu::async_fixture;

constexpr Word128 one_lane{0x000000051400780c, 0x000fca0003f02270}; // ISETP.EQ.AND P0, PT, R20, 5, PT
constexpr Word128 cas{0x00000008060e73b2, 0x001e0a0008000200}; // SYNCS.CAS.64 {UR14,UR15}, [UR6], {UR8,UR9}, {UR10,UR11}
constexpr Word128 uload{0x00000000061079b2, 0x001e0a0008000000}; // SYNCS.LD.64 {UR16,UR17}, [UR6]
constexpr Word128 arrive{0x000000ffff0079a7, 0x001e0a0008100006}; // SYNCS.ARRIVE.TRANS64.A1T0 {R0,R1}, [RZ+UR6], RZ
constexpr Word128 tmask{0x00000002ff0079a7, 0x001e0a0008500206}; // SYNCS.ARRIVE.TRANS64.TMASK.ART0 {R0,R1}, [RZ+UR6], R2
constexpr Word128 elected{0x00000002ff0009a7, 0x001e0a0008500206}; // @P0 SYNCS.ARRIVE.TRANS64.TMASK.ART0 {R0,R1}, [RZ+UR6], R2
constexpr Word128 drop{0x00000002ff0079a7, 0x001e0a0008500a06}; // SYNCS.ARRIVE.TRANS64.TMASK.OPTOUT.ART0 {R0,R1}, [RZ+UR6], R2
constexpr Word128 expect{0x00000002ffff79a7, 0x001e0a0008300406}; // SYNCS.ARRIVE.TRANS64.RED.A0TR {RZ,RZ}, [RZ+UR6], R2
constexpr Word128 complete{0x00000002ffff79a7, 0x001e0a0008400406}; // SYNCS.ARRIVE.TRANS64.RED.A0TX {RZ,RZ}, [RZ+UR6], R2
constexpr Word128 one_tx{0x000000ffffff79a7, 0x001e0a0008200406}; // SYNCS.ARRIVE.TRANS64.RED.A0T1 {RZ,RZ}, [RZ+UR6], RZ
constexpr Word128 phase{0x000000ffff0075a7, 0x001e0a0008001106}; // SYNCS.PHASECHK.TRANS64.TRYWAIT P0, [RZ+UR6], RZ
constexpr Word128 phase90{0x000000ffff0075a7, 0x001e0a0008000146}; // SM90 encoding
constexpr Word128 live{0x00000000ff0475b1, 0x001e0a0008000206}; // SYNCS.LD.64 {R4,R5}, [RZ+UR6]
constexpr Word128 watch{0x00000000ff0475b1, 0x001e0a0008000606}; // SYNCS.LD.64.WATCH {R4,R5}, [RZ+UR6]
constexpr Word128 wb{0x00000000ff0079b1, 0x001e0a0008000106}; // SYNCS.CCTL.WB [RZ+UR6]
constexpr Word128 iv{0x00000000ff0079b1, 0x001e0a0008000006}; // SYNCS.CCTL.IV [RZ+UR6]
constexpr Word128 wball{0x00000000000079b1, 0x001e0a0000000100}; // SYNCS.CCTL.WBALL
constexpr Word128 ivall{0x00000000000079b1, 0x001e0a0000000000}; // SYNCS.CCTL.IVALL
constexpr Word128 flush{0x00000000000073a7, 0x001e0a0000002000}; // SYNCS.FLUSH
constexpr Word128 arvcnt{0x00000000ff0079b0, 0x000fca0008001a06}; // ARRIVES.LDGSTSBAR.64.ARVCNT [RZ+UR6]
constexpr Word128 arvcnt90{0x00000000ff0079b0, 0x000fe40008000a46}; // SM90 encoding
constexpr Word128 transcnt{0x00000000ff0079b0, 0x000fca0008002a06}; // ARRIVES.LDGSTSBAR.64.TRANSCNT [RZ+UR6]
constexpr Word128 lds{0x00000000ff087984, 0x000fca0000000a00}; // LDS.64 {R8,R9}, [RZ]
constexpr Word128 sts{0x00004008ff007388, 0x000fca0000000a00}; // STS.64 [RZ+64], {R8,R9}
constexpr Word128 lds_ur{0x00000006ff0a7984, 0x000fca0008000a00}; // LDS.64 {R10,R11}, [RZ+UR6]
constexpr Word128 sts_ur{0x00000008ff007988, 0x000fca0008000a06}; // STS.64 [RZ+UR6], {R8,R9}
constexpr Word128 arrive0{0x000000ffff0009a7, 0x000fca0008100006}; // @P0 SYNCS.ARRIVE.TRANS64.A1T0 {R0,R1}, [RZ+UR6], RZ
constexpr Word128 copy_in{0x0000000a080073ba, 0x0003d8000800020c}; // UBLKCP.S.G [UR10], [UR8], UR12
constexpr Word128 copy_out{0x000000080a0073ba, 0x0003d8000800040c}; // UBLKCP.G.S [UR8], [UR10], UR12
constexpr Word128 reduce{0x000000080a0073bb, 0x0003d8000800040c}; // UBLKRED.G.S.ADD.U32 [UR8], [UR10], UR12
constexpr Word128 float_add{0x000000080a0073bb, 0x0003d800080a040c}; // UBLKRED.G.S.ADD.F32.RN [UR8], [UR10], UR12
constexpr Word128 prefetch{0x00000000080073bc, 0x0003d8000800000c}; // UBLKPF.L2 [UR8], UR12
constexpr Word128 store_tile{0x00000008100073b5, 0x0003d80008008000}; // UTMASTG.2D [UR8], [UR16]
constexpr Word128 reduce_tile{0x00000008100073b6, 0x0003d80008008000}; // UTMAREDG.2D.ADD [UR8], [UR16]
constexpr Word128 commit{0x00000000000079b7, 0x0005ca0000000000}; // UTMACMDFLUSH
constexpr Word128 wait2{0x0000a0000000791a, 0x000fca0000000000}; // DEPBAR.LE SB2, 0
constexpr Word128 cp_async{0x0000000006ff7fae, 0x000fe4000b9a00ff}; // LDGSTS.E [RZ],[{R6,R7}]
constexpr Word128 cp_async90{0x0000000006ff7fae, 0x000fe4000b92087f}; // SM90, Ra=R6
constexpr Word128 preexit{0x000000000000782d, 0x000ff00000000000};
constexpr Word128 acqbulk{0x000000000000782e, 0x000fcc0000000000};
constexpr Word128 acqinit{0x0000000000007877, 0x000fe20000000000}; // ACQSHMINIT
constexpr Word128 shrink{0x00000080000079c9, 0x000fe20008000000}; // USETSHMSZ 0x80
constexpr Word128 from_ur5{0x00000005000073c9, 0x000fe20008000000}; // USETSHMSZ UR5
constexpr Word128 commit_size{0x00000000000079c9, 0x000fe20008000100}; // USETSHMSZ.FLUSH
constexpr Word128 clear{0x000008ff050073cb, 0x000fe20008040004}; // UMEMSETS.64 [UR5+8], URZ, UR4

TEST(launch_dependency_does_not_exit_or_wait_for_local_bulk) {
    for (auto arch : {sm90, sm100, sm120}) {
        const auto disabled = run({acqbulk}, arch);
        CHECK(!ok(disabled).dependents_released);
        auto result = run({preexit, preexit, acqbulk, r(9, 37)}, arch, 35, nullptr, true);
        const auto& cta = ok(result);
        CHECK(cta.dependents_released);
        CHECK_EQ(cta.warps[1].threads[2].gpr[9], 37u);
    }
}

TEST(shared_window_is_monotone_per_warp) {
    constexpr Word128 skip{0x0000000000048947, 0x000fca0003800000}; // @!P0 BRA +16
    for (auto arch : {sm90, sm100, sm120}) {
        // Just the first lane executes the immediate form. The flush
        // commits independently in both warps after reconvergence.
        auto result = run({tid, lane0, skip, shrink, commit_size}, arch, 64);
        const auto& warps = ok(result).warps;
        CHECK_EQ(warps[0].shared_limit(1024), 128u);
        CHECK_EQ(warps[1].shared_limit(1024), 1024u);
        CHECK_EQ(warps[0].shared_committed_top, 128u);
        CHECK_EQ(warps[1].shared_committed_top, 1024u);
        ok(run({u(5, 128), shrink, from_ur5, u(6, 120), lds_ur}, arch));
        ok(run({u(5, 0), shrink, from_ur5}, arch));
        for (auto next : {64u, 129u, 256u}) {
            auto bad = run({shrink, u(5, next), from_ur5}, arch);
            CHECK(bad.fault && bad.fault->kind() == FaultKind::kInvalidInstruction);
        }
        auto bad = run({u(6, 128), shrink, lds_ur}, arch);
        CHECK(bad.fault && bad.fault->kind() == FaultKind::kIllegalMemoryAccess);
        bad = run({u(6, 128), shrink, uload}, arch);
        CHECK(bad.fault && bad.fault->kind() == FaultKind::kIllegalMemoryAccess);
    }
}

TEST(bulk_zero_fill_counts_doublewords) {
    for (auto arch : {sm100, sm120}) {
        for (bool timed : {false, true}) {
            // Fill four consecutive slots, then clear just the middle pair.
            Program p{r(8, 0xabadcafe), r(9, 0x76543210), sts, u(6, 72), sts_ur,
                      u(6, 80), sts_ur, u(6, 88), sts_ur, u(4, 2), u(5, 64),
                      clear, u(6, 80), lds_ur, acqinit};
            auto result = run(p, arch, 1, nullptr, timed, RaceMode::kReport);
            const auto& c = ok(result);
            CHECK_EQ(word(c.shared, 64), 0x76543210abadcafeull);
            CHECK_EQ(word(c.shared, 72), 0u);
            CHECK_EQ(word(c.shared, 80), 0u);
            CHECK_EQ(word(c.shared, 88), 0x76543210abadcafeull);
            CHECK_EQ(c.warps[0].threads[0].gpr[10], 0u);
            CHECK(result.race_reports.empty());
        }
        auto bad = run({u(4, 1), u(5, 3), clear}, arch);
        CHECK(bad.fault && bad.fault->kind() == FaultKind::kAlignmentFault);
        bad = run({u(4, 8), u(5, 64), shrink, clear}, arch);
        CHECK(bad.fault && bad.fault->kind() == FaultKind::kIllegalMemoryAccess);
        bad = run({u(4, 0x20000000), u(5, 0), clear}, arch);
        CHECK(bad.fault && bad.fault->kind() == FaultKind::kIllegalMemoryAccess);
    }
}

TEST(uniform_exchange_compare_and_load) {
    for (auto arch : {sm90, sm100, sm120}) {
        for (bool success : {false, true}) {
            Program p{u(6, 8), u(8, 0x11111111), u(9, 0x22222222), exchange,
                      u(8, success ? 0x11111111 : 0), u(10, 0x33333333),
                      u(11, 0x44444444), cas, uload, wb};
            auto result = run(p, arch, 32);
            const auto& cta = ok(result);
            const auto& regs = cta.warps[0].ur;
            CHECK_EQ(regs[12], 0u);
            CHECK_EQ(regs[13], 0u);
            CHECK_EQ(regs[14], 0x11111111u);
            CHECK_EQ(regs[15], 0x22222222u);
            CHECK_EQ(regs[16], success ? 0x33333333u : 0x11111111u);
            CHECK_EQ(regs[17], success ? 0x44444444u : 0x22222222u);
            CHECK_EQ(word(cta.shared, 8), success ? 0x4444444433333333ull : 0x2222222211111111ull);
        }
    }
}

TEST(shared_uniform_address) {
    for (auto arch : {sm90, sm100, sm120}) {
        auto result = run({u(6, 72), r(8, 0xaabbccdd), r(9, 0x11223344), sts_ur, lds_ur}, arch);
        const auto& cta = ok(result);
        CHECK_EQ(word(cta.shared, 72), 0x11223344aabbccddull);
        CHECK_EQ(word(cta.shared, 0), 0ull);
        const auto& r = cta.warps[0].threads[0].gpr;
        CHECK_EQ(r[10], 0xaabbccddu);
        CHECK_EQ(r[11], 0x11223344u);
    }
}

TEST(phasecheck_establishes_happens_before_only_on_success) {
    // Lane zero of warp zero is the sole producer. Both warps read the
    // data after polling the barrier once, whether the poll succeeded or not.
    for (auto arch : {sm90, sm100, sm120}) {
        for (auto count : {1u, 2u}) {
            auto p = init(count);
            append(p, {tid, lane0, r(8, 0x55), r(9, 0), store0, arrive0,
                       arch == sm90 ? phase90 : phase, load64});
            auto result = run(p, arch, 64, nullptr, false, RaceMode::kReport);
            const auto& cta = ok(result);
            CHECK_EQ(cta.warps[1].threads[1].gpr[8], 0x55u);
            CHECK_EQ(result.race_reports.size(), count == 1 ? 0u : 32u);
        }
    }
}

TEST(histogram_zero_initialization_is_an_unordered_write) {
    // Triton histogram maps every warp's lane i to the same bin i. All
    // stores write zero. A later BAR.SYNC cannot order them retroactively.
    constexpr Word128 lane{0x0000000000057919, 0x000e0a0000000000}; // S2R R5, SR_LANEID
    constexpr Word128 thread{0x0000000000057919, 0x000e0a0000002100}; // S2R R5, SR_TID.X
    constexpr Word128 scale{0x0000000405057824, 0x001fca00078e00ff}; // IMAD.SHL.U32 R5,R5,4,RZ
    constexpr Word128 zero{0x000000ff05007388, 0x0001e80000000800}; // STS [R5],RZ
    constexpr Word128 barrier{0x0000000000007b1d, 0x000fec0000000000}; // BAR.SYNC 0
    for (auto arch : {sm90, sm100, sm120}) {
        for (auto source : {thread, lane}) {
            auto result = run({source, scale, zero, barrier}, arch, 128, nullptr,
                              true, RaceMode::kReport, 2);
            ok(result);
            CHECK_EQ(result.race_reports.size(), source.hi == thread.hi ? 0u : 2u * 3 * 32);
            for (const auto& r : result.race_reports) {
                CHECK(r.first.is_write && r.second.is_write);
                CHECK_EQ(r.first.cta, r.second.cta);
                CHECK(r.first.warp != r.second.warp);
                CHECK_EQ(r.first.lane, r.second.lane);
            }
        }
    }
}

TEST(live_state_and_cache_control) {
    // Real-device words in tests/asm_construct/test_syncs_variants.py.
    for (const auto op : {live, watch}) {
        auto p = init(3);
        append(p, {one_tx, op, flush, lds});
        auto result = run(p);
        const auto& cta = ok(result);
        const auto& regs = cta.warps[0].threads[0].gpr;
        CHECK_EQ(regs[4], 0xfffffffau);
        CHECK_EQ(regs[5], 0x7fffebffu);
        CHECK_EQ(regs[8], 0u);
        CHECK_EQ(regs[9], 0u);
        CHECK_EQ(word(cta.shared, 0), 0ull);
        append(p, {wb, lds, arrive, iv});
        result = run(p);
        const auto& c = ok(result);
        CHECK_EQ(c.warps[0].threads[0].gpr[9], 0x7fffebffu);
        CHECK_EQ(word(c.shared, 0), 0x7ffff3fffffffffaull);
        CHECK(c.mbarriers.empty());
    }
    for (const auto op : {wball, ivall}) {
        auto p = init(3);
        append(p, {u(6, 16), exchange, arrive, op});
        auto result = run(p);
        const auto& cta = ok(result);
        CHECK_EQ(word(cta.shared, 0), 0x7fffe800001ffffaull);
        CHECK_EQ(word(cta.shared, 16), 0x7ffff000001ffffaull);
        CHECK_EQ(cta.mbarriers.size(), op.hi == wball.hi ? 2u : 0u);
    }
}

TEST(arrival_counts_and_tokens) {
    for (auto op : {tmask, drop}) {
        auto p = init(4);
        append(p, {r(2, 2), op, iv});
        auto result = run(p);
        const auto& cta = ok(result);
        const auto& gpr = cta.warps[0].threads[0].gpr;
        CHECK_EQ(gpr[0], 1u);
        CHECK_EQ(gpr[1], 0x7fffe000u);
        CHECK_EQ(word(cta.shared, 0), op.hi == tmask.hi ?
                                       0x7ffff000001ffff8ull : 0x7ffff000001ffffcull);
    }
    auto p = init(2);
    append(p, {tid, one_lane, r(2, 1), elected});
    auto result = run(p, sm120, 32);
    const auto& cta = ok(result);
    CHECK_EQ(cta.warps[0].threads[0].gpr[0], 0u);
    CHECK_EQ(cta.warps[0].threads[5].gpr[0], 1u << 5);
    CHECK_EQ(cta.mbarriers.at(0).pending, 1u);

    for (auto arch : {sm90, sm100, sm120}) {
        auto all = init(7);
        append(all, {arrive, arch == sm90 ? phase90 : phase});
        auto state = run(all, arch, 7);
        const auto& c = ok(state);
        CHECK_EQ(c.mbarriers.at(0).phase, 1u);
        CHECK_EQ(c.mbarriers.at(0).pending, 7u);
        for (unsigned lane = 0; lane < 7; ++lane) CHECK(c.warps[0].threads[lane].pred[0]);
    }
}

TEST(arrival_modes_and_failures) {
    auto p = init(1);
    append(p, {r(2, 128), expect, arrive, phase});
    auto pending = run(p);
    CHECK(!ok(pending).warps[0].threads[0].pred[0]);
    append(p, {complete, phase});
    auto done = run(p);
    CHECK(ok(done).warps[0].threads[0].pred[0]);

    auto a = init(5);
    append(a, {one_tx, transcnt, arvcnt, phase});
    auto result = run(a, sm100, 5);
    CHECK(ok(result).warps[0].threads[4].pred[0]);
    auto corrupt = init(1);
    append(corrupt, {r(2, 64), expect, r(2, 0xffffffc0u), complete, phase});
    auto fault = run(corrupt).fault;
    CHECK(fault && fault->pc() == 8 * 16);
    fault = run({u(6, 4), arrive}).fault;
    CHECK(fault && fault->kind() == FaultKind::kAlignmentFault);
    fault = run({u(6, 1024), arrive}).fault;
    CHECK(fault && fault->kind() == FaultKind::kIllegalMemoryAccess);
}

TEST(early_completion_survives_writeback_and_reloads) {
    for (auto target : {sm100, sm120}) {
        auto seq = init(1);
        append(seq, {r(2, 64), complete, live, phase});
        const auto credited = run(seq, target);
        const auto& t = ok(credited).warps[0].threads[0];
        CHECK_EQ((std::uint64_t{t.gpr[5]} << 32) | t.gpr[4], 0x7ffff800081ffffeULL);
        CHECK(!t.pred[0]);
        append(seq, {iv, expect_arrive, phase});
        const auto result = run(seq, target);
        const auto& cta = ok(result);
        CHECK(cta.warps[0].threads[0].pred[0]);
        CHECK_EQ(cta.mbarriers.at(0).pending_tx, 0);
    }
}

TEST(bulk_load_store_and_masks) {
    for (auto arch : {sm90, sm100, sm120}) {
        Bytes data(128, 0xff);
        for (unsigned i = 0; i < 32; ++i) data[i] = static_cast<std::uint8_t>(i);
        auto p = init(1);  // mbarrier offset zero must still be signaled
        append(p, {r(2, 32), expect_arrive, u(8, 0), u(9, 0), u(10, 64), u(11, 0),
                   u(12, 2), prefetch, copy_in, u(8, 32), copy_out, commit});
        auto result = run(p, arch, 1, &data);
        const auto& c = ok(result);
        CHECK_EQ(c.mbarriers.at(0).phase, 1u);
        CHECK_EQ(c.sb_group_count[2], 1u);
        CHECK_EQ(c.sb_group_count[0], 0u);
        for (unsigned i = 0; i < 32; ++i) CHECK_EQ(data[32 + i], i);

        p.push_back(wait2);
        auto waited = run(p, arch, 1, &data);
        CHECK_EQ(ok(waited).sb_group_count[2], 0u);
        if (arch == sm90) continue;
        append(p, {u(8, 64), u(12, 0x13570002), with(copy_out, 1ull << 20)});
        auto masked = run(p, arch, 1, &data);
        CHECK(!masked.fault);
        for (unsigned i = 0; i < 32; ++i)
            CHECK_EQ(data[64 + i], (0x1357u & (1u << (i % 16))) ? i : 0xffu);
    }
    Bytes data(32);
    auto invalid = run({u(8, 0), u(10, 64), u(12, 0x30001), multicast}, sm120, 1, &data);
    CHECK(invalid.fault && invalid.fault->kind() == FaultKind::kUnsupportedInstruction);
    auto no_barrier = run({u(8, 0), u(10, 64), u(12, 1), copy_in}, sm120, 1, &data);
    CHECK(no_barrier.fault && no_barrier.fault->kind() == FaultKind::kIllegalState);
}

bool shared_hazard(const InterpreterResult& result, HazardKind kind, unsigned offset) {
    const auto& hazards = result.mechanism.hazards;
    return std::any_of(hazards.begin(), hazards.end(), [&](const auto& h) {
        return h.kind == kind && h.file == RegisterFile::kShared && h.index == offset;
    });
}

Program work_request(unsigned response = 64) {
    auto p = init(1);
    append(p, {r(2, 16), expect_arrive, u(4, response), u(5, 0), workid});
    return p;
}

TEST(work_request_completes_sixteen_bytes) {
    for (auto arch : {sm100, sm120}) {
        auto p = work_request();
        append(p, {phase, load64});
        auto ready = run(p, arch, 1, nullptr, false, RaceMode::kReport);
        CHECK_EQ(word(ok(ready).shared, 64), 2u);
        CHECK_EQ(word(ok(ready).shared, 72), 0u);
        CHECK(ok(ready).warps[0].threads[0].pred[0]);
        CHECK(ready.race_reports.empty());

        auto early = run(p, arch, 1, nullptr, true, RaceMode::kReport);
        CHECK_EQ(ok(early).warps[0].threads[0].gpr[8], 0u);
        CHECK(!ok(early).warps[0].threads[0].pred[0]);
        CHECK(shared_hazard(early, HazardKind::kRaw, 64));
        CHECK(!early.race_reports.empty());
        p = work_request();
        append(p, {nop15, nop15, nop15, phase, load64});
        ready = run(p, arch, 1, nullptr, true, RaceMode::kReport);
        CHECK_EQ(ok(ready).warps[0].threads[0].gpr[8], 2u);
        CHECK(ready.race_reports.empty());

        auto bad = run(work_request(72), arch);
        CHECK(bad.fault && bad.fault->kind() == FaultKind::kAlignmentFault);
        bad = run({u(4, 64), u(5, 0), workid}, arch);
        CHECK(bad.fault && bad.fault->kind() == FaultKind::kIllegalState);
    }
}

TEST(sync_sleep_wakes_on_phase_completion) {
    constexpr Word128 sleep{0x000010000000895d, 0x001fea0003800000}; // @!P0 NANOSLEEP 4096
    const auto sync_sleep = with(sleep, 1ull << 20); // NANOSLEEP.SYNCS
    for (auto arch : {sm90, sm100, sm120}) {
        const auto first = arch == sm90 ? phase90 : phase;
        auto once = first;
        once.hi &= ~(1ull << 8);
        for (unsigned scenario = 0; scenario < 4; ++scenario) {
            auto p = init(1);
            const auto expected = scenario == 3 ? 32u : 16u;
            append(p, {r(2, expected), expect_arrive, u(8, 0), u(9, 0),
                       u(10, 64), u(11, 0), u(12, 1)});
            const auto issue = p.size();
            append(p, {copy_in, scenario == 1 ? once : first,
                       scenario == 2 ? sleep : sync_sleep, once});
            Bytes data(16, 0x55);
            auto result = run(p, arch, 1, &data, true);
            const auto& cta = ok(result);
            const auto& trace = result.mechanism.issues;
            const auto deadline = trace.at(issue + 2).cycle + 4096;
            const auto completion = trace.at(issue).completion;
            CHECK(completion < deadline);
            CHECK_EQ(trace.at(issue + 3).cycle, scenario == 0 ? completion : deadline);
            CHECK_EQ(cta.warps[0].threads[0].pred[0], scenario != 3);
            // Predicting a wakeup must leave exactly one live notification.
            CHECK_EQ(cta.mbarriers.at(0).pending_tx, expected - 16);
            CHECK(!cta.mbarriers.at(0).corrupted);
        }
    }
}

TEST(work_request_steals_unissued_ctas_once) {
    constexpr Word128 ctaid{0x0000000000047919, 0x000fca0000002500}; // S2R R4, SR_CTAID.X
    constexpr Word128 address{0x0000001004067825, 0x000fca00078e00ff}; // IMAD.WIDE.U32 R6, R4, 16, RZ
    constexpr Word128 response{0x00004000ff087984, 0x000fca0000000c00}; // LDS.128 R8, [RZ+64]
    constexpr Word128 output{0x0000000806007386, 0x000fca0000100d00}; // STG.E.128 [R6.64], R8
    auto p = work_request();
    append(p, {phase, ctaid, address, response, output});
    for (auto arch : {sm100, sm120}) {
        auto k = kernel(p, arch);
        for (auto workers : {1, 4}) {
            constexpr unsigned count = 127;
            LaunchEnv env;
            env.block = {1, 1, 1};
            env.grid = {count, 1, 1};
            RunOptions opts;
            opts.retain_cta_state = false;
            opts.worker_count = workers;
            opts.mode = workers == 1 ? ExecutionMode::kPrecise : ExecutionMode::kFast;
            Bytes data(count * 16, 0xff);
            opts.memory.global = &data;
            auto r = Interpreter::run_result(k, env, opts);
            CHECK(!r.fault);
            CHECK(r.ctas.empty());
            std::array<unsigned, count> owners{};
            unsigned canceled = 0;
            for (unsigned i = 0; i < count; ++i) {
                const auto id = word(data, i * 16);
                const auto flag = word(data, i * 16 + 8);
                if (id == UINT64_MAX) continue;
                ++owners[i];
                if (flag == 1 && id < count) {
                    ++owners[id];
                    ++canceled;
                } else {
                    CHECK_EQ(flag, 0u);
                    CHECK_EQ(id, 2u);
                }
            }
            CHECK(canceled > 0);
            for (auto n : owners) CHECK_EQ(n, 1u);
        }
        for (unsigned axis = 0; axis < 3; ++axis) {
            LaunchEnv env;
            env.block = env.grid = {1, 1, 1};
            env.grid[axis] = 2;
            RunOptions opts;
            opts.retain_cta_state = false;
            Bytes data(16, 0xff);
            opts.memory.global = &data;
            auto r = Interpreter::run_result(k, env, opts);
            CHECK(!r.fault);
            CHECK_EQ(word(data, 0), 1ull << (axis == 0 ? 0 : axis == 1 ? 32 : 48));
            CHECK_EQ(word(data, 8), 1u);
        }
    }
}

TEST(asynchronous_phase_publication) {
    // The first LDS precedes the transfer. The second one sees the bytes
    // only after the barrier has flipped. The first poll cannot release it.
    for (auto arch : {sm90, sm100, sm120}) {
        const auto poll = arch == sm90 ? phase90 : phase;
        for (bool bulk : {false, true}) {
            auto p = init(1, bulk ? 0 : 64);
            if (bulk)
                append(p, {r(2, 16), expect_arrive, u(8, 0), u(9, 0), u(10, 64), u(11, 0),
                           u(12, 1), copy_in});
            else
                append(p, {r(6, 0), r(7, 0), arch == sm90 ? cp_async90 : cp_async,
                           arch == sm90 ? arvcnt90 : arvcnt});
            Bytes data(32, 0x4f);
            const auto read = bulk ? load64 : lds;
            // griddepcontrol.wait orders predecessor grids only. A local
            // copy can remain outstanding across this instruction.
            append(p, {acqbulk, poll, read});
            auto early = run(p, arch, 1, &data, true);
            const auto& lane = ok(early).warps[0].threads[0];
            CHECK_EQ(lane.gpr[8], 0u);
            CHECK(!lane.pred[0]);
            CHECK(shared_hazard(early, HazardKind::kRaw, bulk ? 64u : 0u));

            p.insert(p.end(), 24, nop15);
            append(p, {poll, read});
            auto ready = run(p, arch, 1, &data, true);
            const auto& final = ok(ready).warps[0].threads[0];
            CHECK_EQ(final.gpr[8], 0x4f4f4f4fu);
            CHECK(final.pred[0]);
            CHECK_EQ(ready.mechanism.hazard_count, early.mechanism.hazard_count);
        }
    }
}

TEST(bulk_source_held_until_group_wait) {
    for (auto arch : {sm90, sm100, sm120}) {
        Bytes data(16, 0);
        Program p{r(8, 0x1234), r(9, 0), sts, u(8, 0), u(9, 0), u(10, 64),
                  u(12, 1), copy_out, commit, sts};
        auto unsafe = run(p, arch, 1, &data, true);
        CHECK(!unsafe.fault);
        CHECK(shared_hazard(unsafe, HazardKind::kWar, 64));
        p.insert(p.end() - 1, wait2);
        auto safe = run(p, arch, 1, &data, true);
        CHECK(!safe.fault);
        CHECK(!shared_hazard(safe, HazardKind::kWar, 64));
        CHECK(safe.mechanism.scoreboard_wait_cycles > 250u);
        CHECK_EQ(word(data, 0), 0x1234ull);
    }
}

TEST(bulk_race_ranges_preserve_mask_holes_and_wait_boundaries) {
    for (auto arch : {sm100, sm120}) {
        for (unsigned blocks : {1u, 2u}) {
            // The byte mask reads [64,66), [67,69), [70,72) before
            // an overlapping STS.64. Exercise live and buffered detection.
            Bytes data(16, 0);
            Program p{u(8, 0), u(9, 0), u(10, 64), u(12, 0x00db0001),
                      with(copy_out, 1ull << 20), commit, sts};
            for (bool waited : {false, true}) {
                if (waited) p.insert(p.end() - 1, wait2);
                auto result = run(p, arch, 1, &data, false, RaceMode::kReport, blocks);
                CHECK(!result.fault);
                std::array<unsigned, 2> observed{};
                for (const auto& conflict : result.race_reports) {
                    if (conflict.first.space != AddressSpace::kShared) continue;
                    CHECK(conflict.first.mnemonic == "UBLKCP");
                    CHECK(conflict.second.mnemonic == "STS");
                    CHECK_EQ(conflict.first.cta, conflict.second.cta);
                    CHECK_EQ(conflict.overlap_end - conflict.overlap_begin, 2u);
                    const auto offset = conflict.overlap_begin - 64;
                    CHECK(offset == 0 || offset == 3 || offset == 6);
                    if (offset <= 6) observed.at(conflict.first.cta) |= 3u << offset;
                }
                for (unsigned i = 0; i < blocks; ++i)
                    CHECK_EQ(observed[i], waited ? 0u : 0xdbu);
            }
        }
    }
}

TEST(inflight_barrier_reuse) {
    Bytes data(16, 0);
    auto p = init(1);
    append(p, {r(2, 16), expect_arrive, u(8, 0), u(9, 0), u(10, 64), u(11, 0),
               u(12, 1), copy_in, iv});
    auto result = run(p, sm120, 1, &data, true);
    CHECK(ok(result).mbarriers.empty());
    CHECK(shared_hazard(result, HazardKind::kWaw, 0));
}

TEST(bulk_reductions) {
    // All eight u32 operators, including INC/DEC with source as cap.
    constexpr std::array<unsigned, 8> expected{0x50,0x20,0x30,0x21,0x1f,0x20,0x30,0x10};
    for (unsigned code = 0; code < expected.size(); ++code) {
        Bytes data(32);
        put(data, 0, 0x20);
        Program p{u(6, 64), r(8, 0x30), r(9, 0), sts, u(8, 0), u(9, 0), u(10, 64),
                  u(12, 1), with(reduce, std::uint64_t{code} << 23)};
        auto result = run(p, sm120, 1, &data);
        CHECK(!result.fault);
        CHECK_EQ(word(data, 0, 4), expected[code]);
    }
    Bytes data(32);
    put(data, 0, 0x3f800000);
    Program p{u(6, 64), r(8, 0x40000000), r(9, 0), sts, u(8, 0), u(9, 0), u(10, 64),
              u(12, 1), float_add};
    auto result = run(p, sm100, 1, &data);
    CHECK(!result.fault);
    CHECK_EQ(word(data, 0, 4), 0x40400000u);
}

TEST(tma_tiled_and_boundary) {
    for (auto arch : {sm90, sm100, sm120}) {
        auto global = map2d(8, 2, 4, 2);
        auto p = init(1);
        append(p, {r(2, 32), expect_arrive, u(8, 128), u(9, 0), u(10, 6), u(11, 0),
                   u(16, 0), u(17, 0), load_tile, u(9, 0), u(10, 0), store_tile, reduce_tile});
        auto result = run(p, arch, 1, &global);
        const auto& c = ok(result);
        CHECK_EQ(c.mbarriers.at(0).phase, 1u);
        for (unsigned i = 0; i < 8; ++i) {
            const auto value = i % 4 < 2 ? 7 + (i / 4) * 8 + (i % 4) : 0u;
            CHECK_EQ(word(c.shared, 128 + i * 4, 4), value);
            CHECK_EQ(word(global, 128 + ((i / 4) * 8 + (i % 4)) * 4, 4), value * 2);
        }
    }
}

TEST(tma_noncontiguous_rows) {
    auto global = map2d(4, 5, 4, 1);
    auto p = init(1);
    append(p, {r(2, 64), expect_arrive, u(8, 128), u(9, 0), u(10, 0), u(11, 2), u(12, 0),
               u(13, 4), u(14, 3), u(16, 0), u(17, 0), with(load_tile, 4ull << 18),
               u(9, 0), u(10, 1), u(11, 2), u(12, 3), u(13, 4), with(store_tile, 2ull << 18)});
    auto result = run(p, sm100, 1, &global);
    const auto& c = ok(result);
    for (unsigned i = 0; i < 4; ++i) {
        const unsigned origin = std::array{2u,0u,4u,3u}[i];
        CHECK_EQ(word(c.shared, 128 + i * 16, 4), 1 + 4 * origin);
        CHECK_EQ(word(global, 128 + (i + 1) * 16, 4), 1 + 4 * origin);
    }
}

TEST(tensor_map_overflows_and_swizzle) {
    auto data = map2d(32, 8, 32, 8);
    put(data, 8, (2u << 7) | (1u << 4) | (3u << 13));
    put(data, 28, 1);
    put(data, 32, 0xffffffffu);
    auto parsed = parse_tensor_map(data.data());
    CHECK(parsed.ok());
    auto map = parsed.value();
    CHECK_EQ(map.strides[0], (1ull << 36) + 128);
    CHECK_EQ(map.global_dims[0], 1ull << 32);
    constexpr std::array<std::uint32_t, 2> coords{0,0};
    auto result = expand_tma_tile(map, coords, 128, 2048);
    CHECK(result.ok());
    CHECK_EQ(result.value().shared[0], 16u);
    CHECK_EQ(result.value().shared[32], 160u);
    CHECK_EQ(result.value().global[32], (1ull << 36) + 256);
    map.base_addr = ~0ull - 8;
    CHECK(expand_tma_tile(map, coords, 0, 2048).failed());
    put(data, 8, (2u << 7) | (1u << 4) | (3u << 13) | (1u << 19));
    auto extended = parse_tensor_map(data.data());
    CHECK_EQ(extended.value().swizzle, 4u);
    auto rows = expand_tma_tile(extended.value(), coords, 128, 2048);
    CHECK(rows.ok());
    CHECK_EQ(rows.value().shared[0], 32u);
    CHECK_EQ(rows.value().shared[32], 192u);
    auto flipped = extended.value();
    flipped.swizzle = 5;
    rows = expand_tma_tile(flipped, coords, 128, 2048);
    CHECK(rows.ok());
    CHECK_EQ(rows.value().shared[0], 40u);
    CHECK_EQ(rows.value().shared[32], 192u);
}

TEST(tma_packed_padding_and_coordinate_validation) {
    auto data = map2d(32, 2, 128, 2);
    put(data, 32, 255);
    put(data, 64, 0);  // driver leaves transferSize empty for these types
    for (unsigned code : {12u, 13u}) {
        put(data, 8, (code << 7) | (1u << 4));
        auto map = parse_tensor_map(data.data()).value();
        map.strides[0] = 192;
        const unsigned bytes = code == 12 ? 64 : 96;
        // First row OOB, then a valid row starting halfway into the tensor.
        std::array<std::uint32_t, 2> coords{128, 0xffffffffu};
        auto result = expand_tma_tile(map, coords, 0, 256);
        CHECK(result.ok());
        const auto& tile = result.value();
        CHECK_EQ(tile.total_global_bytes, bytes);
        CHECK_EQ(tile.global.size() * tile.element_bytes, 2 * bytes);
        const auto row = bytes / tile.element_bytes;
        CHECK(tile.out_of_bounds[row - 1]);
        CHECK(!tile.out_of_bounds[row]);
        CHECK_EQ(tile.global[row], map.base_addr + bytes);
        CHECK_EQ(tile.shared[row], 128u);
        CHECK_EQ(tile.shared[row + bytes / 32], 144u);
        CHECK(expand_tma_tile(map, coords, 0, 255).failed());
        coords[0] = 16;
        CHECK(expand_tma_tile(map, coords, 0, 256).failed());
        coords[0] = 0;
        map.strides[0] = 176;
        CHECK(expand_tma_tile(map, coords, 0, 256).failed());
        map.strides[0] = 192;
        map.box_dims[0] = 64;
        CHECK(expand_tma_tile(map, coords, 0, 256).failed());
    }
}

TEST(tma_invalid_packed_direction_or_target_fails_before_writing) {
    auto data = map2d(32, 1, 128, 1);
    put(data, 8, (12u << 7) | (1u << 4));
    put(data, 32, 127);
    const auto saved = data;
    Program p{u(8, 128), u(9, 0), u(10, 0), u(16, 0), u(17, 0), store_tile};
    for (auto arch : {sm90, sm100, sm120}) {
        CHECK(run(p, arch, 1, &data).fault.has_value());
        CHECK(data == saved);
    }
}

TEST(im2col_load_and_no_offsets_store) {
    // ptxas 13.1.115 emitted the same operands for all three targets.
    constexpr Word128 load{0x00000008040073b4, 0x0011d80008050006}; // UTMALDG.3D.IM2COL [UR8],[UR4],UR6
    constexpr Word128 store{0x00000004080073b5, 0x0001e40008050000}; // UTMASTG.3D.IM2COL [UR4],[UR8]
    for (auto arch : {sm90, sm100, sm120}) {
        auto data = map2d(4, 3, 4, 1);
        put(data, 8, (2u << 7) | (2u << 4) | 1); // U32, C=4 W=3 N=1
        put(data, 16, 3);  // 48B per image
        put(data, 56, 0xffffffffu); // filter bases -1,0,1
        put(data, 60, 3); // four pixels
        put(data, 64, 64);
        auto p = init(1);
        append(p, {r(2, 64), expect_arrive, u(4, 0), u(5, 0), u(6, 1),
                   u(8, 128), u(9, 0), u(10, 0), u(11, ~0u), u(12, 0), load,
                   u(4, 128), u(5, 0), u(6, ~0u), u(7, 0), u(8, 0), u(9, 0), store});
        auto result = run(p, arch, 1, &data);
        const auto& c = ok(result);
        CHECK_EQ(c.mbarriers.at(0).phase, 1u);
        // Load skips the left halo via offset 1. Pixel four crosses N.
        for (unsigned i = 0; i < 16; ++i)
            CHECK_EQ(word(c.shared, 128 + 4 * i, 4), i < 12 ? i + 1 : 0u);
        // With no offsets the first pixel goes to the left halo and is dropped.
        for (unsigned i = 0; i < 12; ++i)
            CHECK_EQ(word(data, 128 + 4 * i, 4), i < 8 ? i + 5 : i + 1);
    }
}

TEST(im2col_spatial_carries_and_signed_corners) {
    auto data = map2d(4, 3, 4, 1);
    put(data, 8, (2u << 7) | (3u << 4) | 1);  // C=4 W=3 H=2 N=1
    put(data, 16, 3);
    put(data, 20, 6);
    put(data, 40, 1);
    put(data, 52, (3u << 24) | (1u << 3));  // cpp=4, W step=2
    put(data, 56, 0x00ffffff); // W,H lower -1,-1 and upper -1,0
    put(data, 60, 4);          // five pixels regardless of traversal step
    auto parsed = parse_tensor_map(data.data());
    CHECK(parsed.ok());
    const std::array coords{0u, ~0u, ~0u, 0u};
    auto tile = expand_im2col_tile(parsed.value(), coords, 0, 80, 0x0101);
    CHECK(tile.ok());
    CHECK_EQ(tile.value().global.size(), 20u);
    CHECK_EQ(tile.value().total_global_bytes, 64u);
    for (unsigned i = 0; i < 4; ++i)
        CHECK_EQ(tile.value().global.at(4 * i), 128 + 32 * (i % 2) + 48 * (i / 2));
    CHECK(tile.value().out_of_bounds.at(16));
    CHECK(expand_im2col_tile(parsed.value(), coords, 0, 79, 0).failed());
    CHECK(expand_tma_tile(parsed.value(), coords, 0, 80).failed());
    put(data, 8, (2u << 7) | (4u << 4) | 1);
    put(data, 56, 0x401f3e10u);
    auto five = parse_tensor_map(data.data());
    CHECK(five.ok());
    CHECK_EQ(five.value().pixel_lower[0], -16);
    CHECK_EQ(five.value().pixel_lower[1], -16);
    CHECK_EQ(five.value().pixel_lower[2], 15);
    CHECK_EQ(five.value().pixel_upper[0], -1);
    CHECK_EQ(five.value().pixel_upper[2], -16);
}

// A device with an aligned descriptor followed by four separately mapped
// words. No local global window is installed in these launches.
struct TilePeer final : IMemoryFabric {
    static constexpr auto base = 1ull << 32;
    Bytes data = map2d(4, 1, 4, 1);
    std::vector<FabricRequest> requests;

    TilePeer() { put(data, 4, 1); }  // descriptor points at base + 128

    std::optional<FabricAddress> route(FabricEndpoint, std::uint64_t address,
                                       std::uint64_t size) const override {
        if (address < base || address - base > data.size() ||
            size > data.size() - (address - base) ||
            (address >= base + 128 && size > 4))
            return std::nullopt;
        return FabricAddress{{11, 7}, address - base};
    }
    Status transact(const FabricRequest& request, MemValue& out) override {
        requests.push_back(request);
        const auto addr = request.destination.address;
        if (request.kind == AccessKind::kAtomic)
            return MemoryService::atomic_shared(data, addr, request.bytes, request.atomic,
                                                request.value, out);
        if (request.kind == AccessKind::kLoad)
            return MemoryService::lds(data, addr, 0, {request.bytes}, out);
        return MemoryService::sts(data, addr, 0, {request.bytes}, request.value);
    }
    Status fence(FabricEndpoint, AccessScope) override { return Status::success(); }
};

TEST(tensor_descriptor_and_reduction_over_fabric) {
    TilePeer peer;
    auto load = init(1);
    append(load, {r(2, 16), expect_arrive, u(8, 64), u(9, 0), u(10, 0), u(11, 0),
                  u(16, 0), u(17, 1), load_tile});
    auto result = run(load, sm90, 1, nullptr, false, RaceMode::kOff, 1, 1, &peer);
    const auto& c = ok(result);
    CHECK_EQ(peer.requests.size(), 12u);
    CHECK_EQ(word(c.shared, 64, 4), 1u);
    CHECK_EQ(word(c.shared, 76, 4), 4u);
    CHECK_EQ(c.mbarriers.at(0).phase, 1u);

    put(peer.data, 128, 0x3f800000);
    peer.requests.clear();
    Program p{r(8, 0x40000000), r(9, 0), sts, u(8, 128), u(9, 1),
              u(10, 64), u(12, 1), float_add};
    result = run(p, sm120, 1, nullptr, false, RaceMode::kOff, 1, 1, &peer);
    ok(result);
    CHECK_EQ(peer.requests.size(), 4u);
    for (const auto& request : peer.requests) {
        CHECK(request.kind == AccessKind::kAtomic);
        CHECK(request.atomic.format == AtomicFormat::kF32);
        CHECK(request.atomic.op == AtomicOp::kAdd);
    }
    CHECK_EQ(word(peer.data, 128, 4), 0x40400000u);
    // The last word is no longer routable. Fail before the first atomic.
    peer.data.resize(140);
    peer.requests.clear();
    CHECK(run(p, sm120, 1, nullptr, false, RaceMode::kOff, 1, 1, &peer).fault.has_value());
    CHECK(peer.requests.empty());
}

}  // namespace

int main() { return semu_test::run_all("async"); }
