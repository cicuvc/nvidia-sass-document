#include "test_mechanism_fixture.hpp"

namespace mechanism_test {

TEST(per_lane_sleep_and_subcore_handoff) {
    for (auto target : {sm90, sm100, sm120}) {
        auto opts = trace();
        opts.clock_khz = 1500000;
        Fixture f(target, opts);
        auto inst = decode(target, nop);
        auto& m = f.model;
        m.begin(f.warp, 0, 0, 0, 15, *inst);
        CHECK(!m.issue(f.warp, 15));
        m.sleep_lanes(1, 20);
        m.sleep_lanes(2, 3);
        m.sleep_lanes(4, UINT32_MAX);
        m.finish(f.warp, true);
        CHECK_EQ(m.ready_cycle(f.warp, 0, 0, *inst, 1), 30u);
        CHECK_EQ(m.ready_cycle(f.warp, 0, 0, *inst, 3), 5u);
        CHECK_EQ(m.ready_cycle(f.warp, 0, 0, *inst, 4), 1500000u);
        CHECK_EQ(m.runnable_mask(f.warp, 15, 4), 8u);
        CHECK_EQ(m.runnable_mask(f.warp, 15, 5), 10u);
        CHECK_EQ(m.runnable_mask(f.warp, 15, 30), 11u);
        CHECK(m.yielded(f.warp, 7));
        CHECK(!m.yielded(f.warp, 15));
        WarpState peer;
        peer.warp_id = 1;
        m.begin(peer, 0, 1, 0, 1, *inst);
        CHECK(!m.issue(peer, 1));
        m.finish(peer, true);
        CHECK(m.yielded(f.warp, 7));
        // A YIELD on a sibling path replaces the previous handoff.
        m.begin(f.warp, 0, 0, 16, 8, *inst);
        CHECK(!m.issue(f.warp, 8));
        m.yield_lanes(8);
        m.finish(f.warp, true);
        CHECK(!m.yielded(f.warp, 7));
        CHECK(m.yielded(f.warp, 8));
        peer.warp_id = 4;
        m.begin(peer, 0, 4, 0, 1, *inst);
        CHECK(!m.issue(peer, 1));
        m.finish(peer, true);
        CHECK(!m.yielded(f.warp, 8));
    }
}

TEST(hopper_and_b200_state_read_admission) {
    // Distinct GPRs keep dependencies out of the MACTIVE burst.
    const auto state = [](unsigned i) {
        return Word128{0x000000001a007355ULL + (std::uint64_t{i} << 16),
                       0x000fc20000000000}; // BMOV.32 Ri, MACTIVE W1EG
    };
    for (auto arch : {sm90, sm100}) {
        Fixture single(arch);
        for (unsigned i = 0; i < 20; ++i) {
            single.issue(state(i));
            const auto& event = single.report().issues.back();
            CHECK_EQ(event.cycle, i < 12 ? 2 * i : 26 + 4 * (i - 12));
            CHECK_EQ(event.completion, 24 + 4 * i);
        }
        const auto span = [&](unsigned warps, unsigned count) {
            std::vector<Word128> words;
            for (unsigned i = 0; i < count; ++i) words.push_back(state(i));
            words.push_back(stop);
            const auto result = run(std::move(words), trace(HazardPolicy::kTrap),
                                    warps * 32, {}, arch);
            CHECK(!result.fault);
            return result.mechanism.issues.back().cycle;
        };
        for (unsigned warps : {1u, 2u, 4u, 8u}) {
            // Four clocks per warp, up to one request per SM clock.
            CHECK_EQ(span(warps, 64) - span(warps, 32), 32 * std::max(4u, warps));
        }
    }
    // GB202 has a four-clock per-warp issue floor even in short bursts.
    Fixture gb202;
    gb202.issue(state(0));
    gb202.issue(state(1));
    CHECK_EQ(gb202.report().issues.back().cycle, 4u);
}

TEST(gb202_convergence_and_handoff_timing) {
    // Single-warp W5 streams and four-subcore saturation are distinct
    // measurements in tests/asm_construct/probe_cbu_topology.py.
    constexpr Word128 sync_all{0x0000000000007948, 0x000fca0003800000};
    constexpr Word128 sync_mask{0x0000000018007348, 0x000fca0003800000};
    constexpr Word128 relinquish{0x0000000000007946, 0x000fca0003800000};
    constexpr Word128 sleep{0x000000000000795d, 0x000fca0003800000};
    constexpr Word128 arm{0x0000001000007945, 0x000fca0003800000};  // BSSY B0,+16
    constexpr Word128 join{0x0000000000007941, 0x000fca0003800000}; // BSYNC B0
    constexpr Word128 move{0x000000001a047355, 0x000fca0000000000}; // BMOV R4, MACTIVE
    for (auto [op, clocks] : {std::pair{sync_all, 5u}, {sync_mask, 37u},
                              {relinquish, 53u}, {sleep, 94u}}) {
        Fixture f;
        f.issue(op);
        f.issue(op);
        CHECK_EQ(f.report().issues.at(1).cycle, clocks);
    }
    Fixture convergence;
    convergence.issue(arm);
    convergence.issue(join);
    convergence.issue(nop);
    CHECK_EQ(convergence.report().issues.at(2).cycle, 19u);
    // Interleaved from four distinct subcores. The second YIELD can
    // queue at clock 0 but reaches the shared service four clocks later.
    Mechanism m(sm120, trace());
    WarpState issuer;
    unsigned i = 0;
    for (auto word : {relinquish, relinquish, move, sync_all}) {
        auto inst = decode(sm120, word);
        issuer.warp_id = i;
        m.begin(issuer, 0, i++, 0, ~0u, *inst);
        CHECK(!m.issue(issuer, ~0u));
        m.finish(issuer, true);
    }
    const auto& issues = m.report().issues;
    for (const auto& issue : issues) CHECK_EQ(issue.cycle, 0u);
    CHECK_EQ(issues.at(0).completion, 53u);
    CHECK_EQ(issues.at(1).completion, 57u);
    CHECK_EQ(issues.at(2).completion, 8u + 24u);
    CHECK_EQ(issues.at(3).completion, 5u);
}

TEST(divergent_spin_requires_explicit_handoff) {
    // Two-lane reduction of tests/asm_construct/test_yield.py. Forward
    // starts in the poll loop. Reverse starts in the producer, hands off
    // once to the polling lane and needs that lane to hand control back.
    constexpr Word128 to_store{0x0000000000140947, 0x000fca0003800000}; // @P0 BRA +80
    constexpr Word128 to_poll{0x0000000000100947, 0x000fca0003800000}; // @P0 BRA +64
    constexpr Word128 retry{0xfffffffc00f00947, 0x000fca000383ffff}; // @P0 BRA -64
    constexpr Word128 relinquish{0x0000000000007946, 0x000fca0003800000}; // YIELD
    constexpr Word128 sleep0{0x000000000000795d, 0x000fca0003800000};
    constexpr Word128 sleep32{0x000000200000795d, 0x000fca0003800000};
    const auto check = schedule(compare, 13, 7, 7, 1, true);
    const auto filler = schedule(nop, 5, 7, 7, 0, true); // control-word yield alone
    const auto policy = HazardPolicy::kStale;
    for (auto target : {sm90, sm100, sm120}) {
        for (auto sched : {GroupScheduling::kTarget, GroupScheduling::kRoundRobin,
                           GroupScheduling::kRunToYield}) {
            const bool sticky = sched != GroupScheduling::kRoundRobin;
            for (auto body : {filler, relinquish, sleep0, sleep32}) {
                for (bool reverse : {false, true}) {
                    std::vector<Word128> p{tid, check, reverse ? to_poll : to_store};
                    p.reserve(12);
                    const auto publish = [&] {
                        p.push_back(schedule(nine, 5));
                        p.push_back(stg);
                        p.push_back(stop);
                    };
                    if (reverse) {
                        p.push_back(relinquish);
                        publish();
                    }
                    for (const auto op : {schedule(ldg, 5, 0), body, check, retry, stop})
                        p.push_back(op);
                    if (!reverse) publish();
                    std::vector<std::uint8_t> global(4);
                    MemoryConfig memory;
                    memory.global = &global;
                    auto opts = trace(policy);
                    opts.group_schedule = sched;
                    auto result = run(p, opts, 2, memory, target, 80);
                    const bool blocked = sticky && body.lo == filler.lo;
                    CHECK_EQ(result.limit_reached, blocked);
                    CHECK_EQ(result.fault.has_value(), blocked);
                    CHECK_EQ(global[0], blocked ? 0u : 9u);
                    CHECK_EQ(result.mechanism.hazard_count, 0u);
                    if (!blocked) {
                        const auto& lanes = result.ctas.at(0).warps.at(0).threads;
                        CHECK_EQ(lanes[reverse ? 0 : 1].gpr[2], 9u);
                    }
                }
            }
        }
    }
}

TEST(b200_uniform_loop_redirect) {
    constexpr Word128 inc{0x0000000102027810, 0x000fca0007ffe0ff}; // IADD3 R2,R2,1,RZ
    constexpr Word128 again{0x000000020200780c, 0x000fda0003f05270}; // ISETP.NE R2,2
    constexpr Word128 back{0xfffffffc00f40947, 0x000fea000383ffff}; // @P0 BRA -48
    for (auto target : {sm90, sm100, sm120}) {
        for (auto gap : {5u, 12u}) {
            auto result = run({inc, again, schedule(back, gap, 7, 7, 0, gap == 12), stop},
                              trace(), 32, {}, target);
            CHECK(!result.fault);
            CHECK_EQ(result.mechanism.hazard_count, 0u);
            const auto& issues = result.mechanism.issues;
            CHECK_EQ(issues.size(), 7u);
            if (issues.size() != 7) continue;
            const auto expected = target == sm100 ? std::max(10u, gap) : gap;
            CHECK_EQ(issues[3].cycle - issues[2].cycle, expected);
            CHECK_EQ(issues[6].cycle - issues[5].cycle, gap);
        }
    }
}

TEST(adjacent_wait_visibility) {
    for (auto producer : {tid, ldc, ldg}) {
        for (const auto end_group : {false, true}) {
            for (const auto stall : {1u, 2u}) {
                Fixture f;
                f.issue(schedule(producer, stall, 0, 7, 0, end_group));
                f.issue(schedule(mov, 2, 7, 7, 1));
                const bool missed = stall == 1 && !end_group;
                CHECK_EQ(f.report().missed_waits, unsigned(missed));
                CHECK_EQ(f.report().hazard_count, unsigned(missed));
                CHECK_EQ(f.report().scoreboard_wait_cycles > 0, !missed);
            }
        }
        Fixture full;
        full.issue(schedule(producer, 1, 0));
        full.issue(wait0, 0);
        full.issue(mov);
        CHECK_EQ(full.report().hazard_count, 0u);
        CHECK_EQ(full.report().issues.at(1).cycle, full.report().issues.at(0).completion);
    }
}

TEST(counted_waits) {
    // Two claims on SB0. The younger MUFU returns first. LE 1 releases
    // exactly that return, not the earlier LDG.
    Fixture f;
    f.issue(ldg);
    f.issue(mufu4);
    f.issue(wait1);
    f.issue(mov);
    f.issue(wait_direct);
    f.issue(mov);
    CHECK_EQ(f.report().hazard_count, 1u);
    CHECK_EQ(f.report().hazards.at(0).pc, 48u);
    CHECK_EQ(f.report().issues.at(2).cycle, f.report().issues.at(1).completion);
    CHECK_EQ(f.report().issues.at(4).cycle, f.report().issues.at(0).completion);

    Fixture b;
    b.issue(ldg);
    b.issue(schedule(mufu4, 2, 1));
    b.issue(mixed);
    CHECK_EQ(b.report().issues.at(2).cycle, b.report().issues.at(1).completion);
    b.issue(wait_all);
    CHECK_EQ(b.report().issues.at(3).cycle, b.report().issues.at(0).completion);

    for (auto value : {0u, 1u, 64u}) {
        Fixture c;
        c.warp.ur[4] = value;
        c.issue(tid);
        c.issue(wait_ur);
        CHECK_EQ(c.report().scoreboard_wait_cycles != 0, (value & 63u) == 0);
    }
}

TEST(dynamic_threshold_resolves_all_waits_first) {
    // The threshold on SB0 is produced on SB3. A numerical iteration over
    // the boards must not sample UR4 before satisfying the req bit for SB3.
    for (unsigned value : {0u, 1u}) {
        Fixture f(sm120, trace(HazardPolicy::kStale));
        f.warp.ur[4] = 1u - value;
        f.issue(ctaid);
        auto producer = decode(sm120, schedule(ldcu, 2, 3));
        f.model.begin(f.warp, 0, 0, 16, ~0u, *producer);
        CHECK(!f.model.issue(f.warp, ~0u));
        f.warp.ur[4] = value;
        f.model.finish(f.warp, true);
        f.pc = 32;
        CHECK_EQ(f.warp.ur[4], 1u - value);
        f.issue(schedule(wait_ur, 2, 7, 7, 8));
        CHECK_EQ(f.report().issues.at(2).cycle, f.report().issues.at(value).completion);
        CHECK_EQ(f.report().hazard_count, 0u);
        CHECK_EQ(f.warp.ur[4], value);
    }
}

struct LongMemory final : IMechanismTiming {
    MechanismTiming timing(Architecture, const DecodedInstruction& inst,
                           MechanismTiming t) const override {
        if (inst.mnemonic == isa::Mnemonic::kSTG) t.read_latency = 23;
        if (inst.mnemonic == isa::Mnemonic::kLDG)
            t.result_latency = inst.pc == 0 ? 1000 : 50;
        return t;
    }
};

TEST(read_release_and_write_order) {
    auto opts = trace();
    opts.timing = std::make_shared<LongMemory>();
    for (auto waited : {false, true}) {
        Fixture war(sm120, opts);
        war.issue(schedule(stg, 2, 7, 1), 3);
        war.issue(schedule(nine, 2, 7, 7, waited ? 2 : 0), 5);
        CHECK_EQ(war.report().hazard_count, unsigned(!waited));
        if (waited) CHECK_EQ(war.report().issues.at(1).cycle, 23u);
        else {
            const auto& h = war.report().hazards.at(0);
            CHECK(h.kind == HazardKind::kWar);
            CHECK_EQ(h.scoreboard, 1);
            CHECK_EQ(h.mask, 1u);
        }
        Fixture waw(sm120, opts);
        waw.issue(ldg);
        waw.issue(schedule(ldg, 2, 0, 7, waited ? 1 : 0));
        waw.issue(wait0);
        CHECK_EQ(waw.report().hazard_count, unsigned(!waited));
        CHECK_EQ(waw.report().issues.at(2).cycle, waited ? 1050u : 1000u);
        if (!waited) CHECK(waw.report().hazards.at(0).kind == HazardKind::kWaw);
    }
    Fixture rd;
    rd.issue(tid);
    rd.issue(schedule(stg, 2, 7, 0));
    CHECK_EQ(rd.report().hazard_count, 1u);  // rd claims, it never waits
}

TEST(interpreter_policies) {
    for (auto arch : {sm90, sm100, sm120}) {
        for (auto policy : {HazardPolicy::kReport, HazardPolicy::kTrap, HazardPolicy::kStale}) {
            const auto result = run({tid, mov, stop}, trace(policy), 5, {}, arch);
            CHECK_EQ(result.mechanism.hazard_count, 1u);
            const auto& h = result.mechanism.hazards.at(0);
            CHECK_EQ(h.mask, 31u);
            CHECK_EQ(h.source_pc, 0u);
            CHECK_EQ(h.pc, 16u);
            CHECK(h.describe().find("RAW R2") != std::string::npos);
            CHECK(result.mechanism.to_json().find("\"kind\":\"RAW\"") != std::string::npos);
            if (policy == HazardPolicy::kTrap) {
                CHECK(result.fault && result.fault->kind() == FaultKind::kIllegalState);
                CHECK(result.fault && result.fault->pc() == 16u);
                CHECK_EQ(result.mechanism.issued, 1u);
            } else {
                CHECK(!result.fault);
                CHECK_EQ(result.mechanism.issued, 3u);
                const auto& t = result.ctas.at(0).warps.at(0).threads[4];
                CHECK_EQ(t.gpr[2], 4u);
                CHECK_EQ(t.gpr[4], policy == HazardPolicy::kStale ? 0u : 4u);
            }
        }
    }
}

TEST(forwarding_and_writeback) {
    auto opts = trace(HazardPolicy::kStale);
    const auto forward = run({schedule(nine, 4), mov, stop}, opts);
    CHECK(!forward.fault);
    CHECK_EQ(forward.mechanism.hazard_count, 0u);
    CHECK_EQ(forward.ctas.at(0).warps.at(0).threads[0].gpr[4], 9u);

    const auto late = run({ctaid, nine, stop}, opts);
    CHECK(!late.fault);
    CHECK_EQ(late.mechanism.hazard_count, 1u);
    CHECK(late.mechanism.hazards.at(0).kind == HazardKind::kWaw);
    CHECK_EQ(late.ctas.at(0).warps.at(0).threads[0].gpr[2], 0u);

    const auto ordered = run({ctaid, schedule(nine, 2, 7, 7, 1), stop}, opts);
    CHECK(!ordered.fault);
    CHECK_EQ(ordered.mechanism.hazard_count, 0u);
    CHECK_EQ(ordered.ctas.at(0).warps.at(0).threads[0].gpr[2], 9u);
}

TEST(async_shared_visibility) {
    std::vector<std::uint8_t> global{9, 0, 0, 0};
    MemoryConfig memory;
    memory.global = &global;
    memory.shared_size = 16;
    for (auto waited : {false, true}) {
        auto opts = trace(HazardPolicy::kStale);
        const auto result = run({copy, commit, waited ? wait0 : wait1, lds, stop}, opts, 1, memory);
        CHECK(!result.fault);
        CHECK_EQ(result.mechanism.hazard_count, unsigned(!waited));
        CHECK_EQ(result.ctas.at(0).warps.at(0).threads[0].gpr[4], waited ? 9u : 0u);
        CHECK_EQ(result.ctas.at(0).shared.at(0), 9u);
        if (!waited) CHECK(result.mechanism.hazards.at(0).file == RegisterFile::kShared);
    }
}

TEST(missed_req_does_not_publish_a_pending_group) {
    std::vector<std::uint8_t> global{9, 0, 0, 0};
    MemoryConfig memory;
    memory.global = &global;
    memory.shared_size = 16;
    for (unsigned variant = 0; variant < 4; ++variant) {
        // An older empty commit on SB0 delays the missed req, but expires
        // long before the copy. The newer commit must remain pending.
        const auto marker = schedule(commit, variant == 1 ? 2 : 1, 0, 7, 0, variant == 2);
        const auto wait = variant == 3 ? wait0 : schedule(nop, 2, 7, 7, 1);
        const auto result = run({commit, copy, marker, wait, lds, stop},
                                trace(HazardPolicy::kStale), 1, memory);
        const bool missed = variant == 0;
        CHECK(!result.fault);
        CHECK_EQ(result.mechanism.missed_waits, unsigned(missed));
        CHECK_EQ(result.mechanism.hazard_count, unsigned(missed));
        CHECK_EQ(result.race_reports.size(), unsigned(missed));
        CHECK_EQ(result.ctas.at(0).async_groups.size(), unsigned(missed));
        CHECK_EQ(result.ctas.at(0).warps.at(0).threads[0].gpr[4], missed ? 0u : 9u);
    }
}

TEST(missed_req_reports_only_unretired_claims) {
    for (auto instruction : {ldg, commit}) {
        Fixture f;
        f.issue(schedule(instruction, 1, 0));
        const auto wait = decode(sm120, schedule(nop, 2, 7, 7, 1));
        f.model.begin(f.warp, 0, 0, 16, ~0u, *wait);
        CHECK_EQ(f.model.missed_requests(), 1u);
        CHECK_EQ(f.model.missed_group_board(), instruction.lo == commit.lo ? 0 : -1);
        CHECK(!f.model.issue(f.warp, ~0u));
        f.model.finish(f.warp, true);
    }
    // The SB1 wait covers the missed SB0 marker at actual issue time.
    Fixture f;
    f.issue(schedule(ldg, 2, 1));
    f.issue(schedule(commit, 1, 0));
    const auto wait = decode(sm120, schedule(nop, 2, 7, 7, 3));
    f.model.begin(f.warp, 0, 0, 32, ~0u, *wait);
    CHECK_EQ(f.model.missed_requests(), 0u);
    CHECK_EQ(f.model.missed_group_board(), -1);
    CHECK(!f.model.issue(f.warp, ~0u));
    f.model.finish(f.warp, true);
    CHECK_EQ(f.report().missed_waits, 1u);
}

TEST(gb202_local_base_propagation) {
    constexpr Word128 offset{0x00fff9c000027802, 0x000fca0000000f00}; // MOV R2, LMEMHIOFF
    constexpr Word128 address{0x03fff9c000027802, 0x000fca0000000f00}; // MOV R2, generic local
    constexpr Word128 base{0x0000008000047802, 0x000fca0000000f00};  // MOV R4, 128
    constexpr Word128 set{0x40073c1, 0xfca0000000000};               // SETLMEMBASE R4
    constexpr Word128 ld{0x20a7983, 0xe240000100a00};                // LDL.64 R10, [R2]
    constexpr Word128 generic{0x2047980, 0xfca0000100900};           // LD.E R4, [R2.64]
    constexpr Word128 st{0x802007387, 0xfca0000100a00};              // STL.64 [R2], R8
    std::vector<std::uint8_t> bytes(512);
    bytes[128] = 17;
    bytes[132] = 19;
    bytes[256] = 43;
    bytes[260] = 47;
    MemoryConfig memory;
    memory.global = &bytes;
    for (auto target : {sm90, sm100, sm120})
        for (auto policy : {HazardPolicy::kReport, HazardPolicy::kStale, HazardPolicy::kTrap}) {
            const auto result = run({offset, base, set, ld, stop}, trace(policy), 2, memory, target);
            const bool window = target == sm120;
            CHECK_EQ(result.mechanism.hazard_count, unsigned(window));
            CHECK_EQ(result.fault.has_value(), window && policy == HazardPolicy::kTrap);
            if (window) {
                const auto& h = result.mechanism.hazards.at(0);
                CHECK(h.kind == HazardKind::kRaw && h.file == RegisterFile::kLocalBase);
                CHECK_EQ(h.source_pc, 32u);
                CHECK_EQ(h.pc, 48u);
                CHECK_EQ(h.mask, result.fault ? 1u : 3u);
            }
            if (result.fault) continue;
            const auto& w = result.ctas.at(0).warps.at(0);
            const bool split = window && policy == HazardPolicy::kStale;
            CHECK_EQ(w.threads[0].gpr[10], 17u);
            CHECK_EQ(w.threads[1].gpr[10], split ? 0u : 19u);
            CHECK_EQ(w.threads[1].gpr[11], split ? 0u : 47u);
            CHECK_EQ(w.local_backing.value(), 128u);
        }

    auto config = trace(HazardPolicy::kStale);
    for (auto count : {4, 7}) {
        std::vector<Word128> words{address, base, set};
        words.insert(words.end(), count, schedule(nop, 15, 7, 7, 0, true));
        words.insert(words.end(), {generic, stop});
        const auto result = run(words, config, 2, memory);
        CHECK(!result.fault);
        CHECK_EQ(result.mechanism.hazard_count, unsigned(count == 4));
        CHECK_EQ(result.ctas.at(0).warps[0].threads[1].gpr[4], count == 4 ? 0u : 19u);
    }
    struct ShortWindow final : IMechanismTiming {
        MechanismTiming timing(Architecture, const DecodedInstruction& op,
                               MechanismTiming t) const override {
            if (op.mnemonic == isa::Mnemonic::kSETLMEMBASE) t.result_latency = 5;
            return t;
        }
    };
    config.timing = std::make_shared<ShortWindow>();
    const auto settled = run({offset, base, set, ld, stop}, config, 2, memory);
    CHECK(!settled.fault);
    CHECK_EQ(settled.mechanism.hazard_count, 0u);
    CHECK_EQ(settled.ctas.at(0).warps[0].threads[1].gpr[10], 19u);
    const auto split = run({offset, base, set, st, stop}, trace(HazardPolicy::kStale), 2, memory);
    CHECK(!split.fault);
    CHECK_EQ(split.mechanism.hazard_count, 1u);
    CHECK_EQ(bytes[128], 0u);
    CHECK_EQ(bytes[132], 19u);
    CHECK_EQ(bytes[256], 0u);
    CHECK_EQ(bytes[260], 47u);
}

TEST(issue_order_and_report_caps) {
    const auto waited = schedule(mov, 2, 7, 7, 1);
    const auto result = run({tid, waited, stop}, trace(HazardPolicy::kStale), 160);
    CHECK(!result.fault);
    CHECK_EQ(result.mechanism.hazard_count, 0u);
    CHECK_EQ(result.mechanism.issued, 15u);
    const auto& events = result.mechanism.issues;
    for (unsigned i = 0; i < 4; ++i) {
        CHECK_EQ(events.at(i).cycle, 0u);
        CHECK_EQ(events.at(i).subcore, i);
    }
    CHECK_EQ(events.at(4).subcore, 0u);
    CHECK_EQ(events.at(4).cycle, 1u);
    CHECK_EQ(result.ctas.at(0).warps.at(4).threads[31].gpr[4], 159u);
    auto opts = trace(HazardPolicy::kTrap);
    opts.max_hazards = 0;
    opts.max_issues = 0;
    const auto capped = run({tid, mov, stop}, opts);
    CHECK(capped.fault && capped.fault->kind() == FaultKind::kIllegalState);
    CHECK_EQ(capped.mechanism.hazard_count, 1u);
    CHECK(capped.mechanism.hazards.empty());
    CHECK_EQ(capped.mechanism.issued, 1u);
    CHECK(capped.mechanism.issues.empty());
}

TEST(invalid_pc_after_ready_candidate) {
    // Warp 0 runs off the end of the text. Warp 1 is next in round-robin
    // order and ready on another subcore in the same cycle. The invalid
    // PC must be reported before any more instructions execute.
    for (auto arch : {sm90, sm100, sm120}) {
        const auto result = run({nop}, trace(), 64, {}, arch);
        CHECK(result.fault && result.fault->kind() == FaultKind::kInvalidInstruction);
        CHECK(result.fault && result.fault->pc() == 16u);
        CHECK_EQ(result.mechanism.issued, 1u);
    }
}

}  // namespace mechanism_test

int main() { return semu_test::run_all("mechanism"); }
