#include "test_mechanism_fixture.hpp"

namespace mechanism_test {

TEST(warpgroup_scoreboard) {
    // Dedicated GMMA groups are independent of ordinary DEPBAR waits.
    for (auto barrier : {wg_keep, wait_all, wg_wait}) {
        Fixture f(sm90);
        f.issue(wg_fence);
        f.issue(gmma);
        f.issue(barrier);
        f.issue(read7);
        CHECK_EQ(f.report().issues.at(1).cycle, 6u);
        CHECK_EQ(f.report().hazard_count, barrier.hi == wg_wait.hi ? 0u : 1u);
    }
    Fixture partial(sm90);
    partial.issue(schedule(gmma, 6));
    partial.issue(gmma16);
    partial.issue(wg_keep);
    CHECK_EQ(partial.report().issues.at(2).cycle, partial.report().issues.at(0).completion);
    partial.issue(read31);
    CHECK_EQ(partial.report().hazard_count, 1u);
    CHECK_EQ(partial.report().hazards.at(0).index, 31u);
}

TEST(warpgroup_descriptor_and_accumulator) {
    // A four-register GMMA descriptor includes UR7 even when only UR4
    // appears in the disassembly. Triton issues R2UR -> HGMMA at W13.
    constexpr Word128 ur7{0x00000000080772ca, 0x000fda00000e0000};
    constexpr Word128 tf32{0x04200000041879f0, 0x000fe20008702818};
    check_edge(sm90, ur7, tf32, 13);
    check_edge(sm90, tf32, tf32, 4);
    // MX dot products pass A in registers and forward the same R24
    // accumulator tile to the next HGMMA.64x32x16.BF16.
    constexpr Word128 first{0x4060000440187df0, 0x000fe60008701818};
    constexpr Word128 second{0x406000083c187df0, 0x000fe20008701818};
    check_edge(sm90, first, second, 3);
}

TEST(warpgroup_peer_writeback) {
    // Emulate the four-warp arithmetic handler. The first three warps sleep
    // until the last participant computes all four bands together.
    for (bool wait : {false, true}) {
        CtaState cta;
        cta.warps.resize(4);
        Mechanism model(sm90, trace(HazardPolicy::kStale));
        const auto op = decode(sm90, gmma);
        const auto dep = decode(sm90, wg_wait);
        const auto use = decode(sm90, read7);
        for (unsigned i = 0; i < 4; ++i) {
            auto& w = cta.warps[i];
            w.warp_id = static_cast<int>(i);
            model.begin(w, 0, i, 0, ~0u, *op);
            CHECK(!model.issue(w, ~0u));
            if (i != 3) {
                for (auto& lane : w.threads) lane.active = false;
            } else {
                for (auto& peer : cta.warps)
                    for (auto& lane : peer.threads) {
                        lane.active = true;
                        lane.gpr[7] = 0x100u + peer.warp_id;
                    }
            }
            model.finish(w, true);
        }
        for (unsigned i = 0; i < 4; ++i) {
            auto& w = cta.warps[i];
            CHECK_EQ(w.threads[0].gpr[7], 0u);
            if (wait) {
                model.begin(w, 0, i, 16, ~0u, *dep);
                CHECK(!model.issue(w, ~0u));
                model.finish(w, true);
            }
            model.begin(w, 0, i, 32, ~0u, *use);
            CHECK(!model.issue(w, ~0u));
            CHECK_EQ(w.threads[0].gpr[7], wait ? 0x100u + i : 0u);
            model.finish(w, true);
        }
        CHECK_EQ(model.report().hazard_count, wait ? 0u : 4u);
        model.drain(std::span(&cta, 1));
        for (unsigned i = 0; i < 4; ++i)
            CHECK_EQ(cta.warps[i].threads[31].gpr[7], 0x100u + i);
    }
}

TEST(gluon_warp_dispatch_and_scaled_operands) {
    // Warp specialization indexes a c[2] table of displacements.
    for (auto arch : {sm90, sm100}) {
        check_edge(arch, {0x0000000402047824, 0x000fc800078e00ff},    // IMAD.SHL.U32 R4
                         {0x0080000004027b82, 0x000e240000000800}, 4); // LDC R2,c[2][R4]
        check_edge(arch, {0x0000001fff037819, 0x002fc80000011402},    // SHF.R.S32.HI R3
                         {0xfffffffc02947949, 0x000fea000383ffff}, 4); // BRX R2
    }
    check_edge(sm100, {0x00001400ff40a424, 0x004fc800078e00ff},   // IMAD.MOV R64
                      {0x00148040ffffa9a7, 0x0023e40008000004}, 4); // SYNCS.ARRIVE ...,R64
    check_edge(sm100, {0x0ffffffe12107836, 0x004fe20000000000},   // VIADD R16
                      {0x0000001000117305, 0x0004e4000021f000}, 4); // F2I R17,R16
    check_edge(sm100, {0x00000000051572ca, 0x000fe400004e0000},   // R2UR.FILL UR21,R5
                      {0x0000001500057c02, 0x000fe40009000f00}, 13); // MOV.SPILL R5,UR21
    check_edge(sm100, {0x00000000930d32ca, 0x000fc400008e0000},   // R2UR.BROADCAST UR13
                      {0x0000000d00057c02, 0x002fe40009000f00}, 13);

    // An enqueued UMMA keeps its descriptors live, but VOTEU can
    // replace the captured accumulation predicate before service.
    Fixture f(sm100);
    f.warp.ur[39] = 0x08c00000;
    constexpr Word128 qmma{0x000e261004007dea, 0x0007e20008000315};
    f.issue(qmma);
    f.issue(qmma);
    f.issue({0x0000000000ff7886, 0x000fca0000000100}); // VOTEU.ANY UP0,P0
    CHECK_EQ(f.report().hazard_count, 0u);
    f.issue({0x0000000000047882, 0x000fe20000000000}); // UMOV UR4,0
    CHECK_EQ(f.report().hazard_count, 1u);
    CHECK(f.report().hazards.at(0).kind == HazardKind::kWar);
}

TEST(tmem_load_latches_urb_and_store_collects_rb) {
    // ptxas tcgen05 transfer sweep. The address can be rewritten while
    // the TMEM load is pending. Its destination still needs a wait.
    Fixture f(sm100);
    f.issue({0x00000306000579ee, 0x001e220008040000}); // LDTM R5,tmem[UR6+3]
    f.issue({0x0000ffff06067892, 0x000fc8000f8ec0ff}); // ULOP3 UR6,UR6,...
    CHECK_EQ(f.report().issues.at(0).read_release, 0u);
    CHECK_EQ(f.report().issues.at(1).cycle, 1u);
    CHECK_EQ(f.report().hazard_count, 0u);
    f.issue({0x0000000500027202, 0x000fe40000000f00}); // MOV R2,R5
    CHECK_EQ(f.report().hazard_count, 1u);
    CHECK(f.report().hazards.at(0).kind == HazardKind::kRaw);

    // Rb at width one, then the final register of a 32-register vector.
    constexpr Word128 st{0x00000000000079ed, 0x000fe200080600ff};
    check_edge(sm100, {0x6d00a00002007424, 0x004fc800078e0203}, st, 4); // IMAD
    check_edge(sm100, {0x0000000202007810, 0x004fc80007ffe003}, st, 4); // IADD3
    check_edge(sm100, {0x001f001f04237836, 0x002fc80000000000},      // VIADD R35
                      {0x10000004000079ed, 0x000fe20008200006}, 4);   // STTM.16dp128bit.x16 R4

    Fixture s(sm100);
    constexpr Word128 store{0x00000404000079ed, 0x0025e200081c0004}; // STTM.x8 [UR4+4],R4
    s.issue(schedule(store));
    s.issue(schedule(store));
    s.issue({0x0000002200047c82, 0x000fc40008000000}); // UMOV UR4,UR34
    CHECK_EQ(s.report().hazard_count, 0u);
}

TEST(tensor_group_footprints_and_forwarding) {
    for (auto op : {hmma, hmma_indexed}) {
        Fixture f;
        f.warp.ur[4] = 4;
        f.issue(op);
        f.issue(read7);
        CHECK_EQ(f.report().hazard_count, 1u);
        CHECK_EQ(f.report().hazards.at(0).index, 7u);
    }
    for (auto arch : {sm90, sm100, sm120}) {
        const auto scalar = arch == sm90 ? 24u : arch == sm100 ? 19u : 28u;
        for (bool accumulate : {false, true}) {
            const unsigned gap = scalar + (arch != sm90 && accumulate);
            for (unsigned distance : {gap - 1, gap}) {
                Fixture f(arch);
                f.issue(schedule(hmma, 15, 7, 7, 0, true));
                f.issue(schedule(nop, distance - 15, 7, 7, 0, true));
                f.issue(accumulate ? hmma_acc : read7);
                CHECK_EQ(f.report().issues.at(2).cycle, distance);
                CHECK_EQ(f.report().hazard_count, distance < gap ? (accumulate ? 4u : 1u) : 0u);
            }
        }
    }
    for (unsigned req : {0u, 1u}) {
        Fixture f(sm100);
        f.issue(ldtm2);
        f.issue(schedule(high, 2, 7, 7, req));
        CHECK_EQ(f.report().hazard_count, req ? 0u : 1u);
    }
}

TEST(hopper_short_tensor_forwarding) {
    // Independent PTX chains from mechanism_schedule_probe.py --short.
    struct Pair {
        Word128 first, accumulate;
        unsigned scalar, memory, rc;
    };
    constexpr Pair cases[] = {
        {{0x0000000700087237, 0x0c4ff600000054ff},  // IMMA.8816
         {0x0000000700087237, 0x000ff60000005408}, 13, 12, 14},
        {{0x0000000006087237, 0x004fe200004054ff},  // IMMA.16816
         {0x000000000c087237, 0x000ff60000405408}, 16, 15, 16},
        {{0x00000008060c7237, 0x282ff60000405dff},  // IMMA.SP.16832
         {0x000000080a0c7237, 0x000ff60000405d0c}, 16, 15, 16},
        {{0x000000000608723c, 0x004fe200000010ff},  // HMMA.1688.F32
         {0x000000000c08723c, 0x000ff60000001008}, 16, 15, 16},
    };
    constexpr Word128 scalar{0x0000000805057210, 0x000fe40007ffe00c}; // IADD3 R5,R5,R8,R12
    for (const auto& p : cases) {
        const auto rd = (p.first.lo >> 16) & 255;
        const Word128 store{0x0000000004007986 | (rd << 32), 0x000fe8000c101904};
        check_edge(sm90, p.first, scalar, p.scalar);
        check_edge(sm90, p.first, store, p.memory);
        check_edge(sm90, p.first, p.accumulate, p.rc);
    }
}

TEST(tmem_complementary_half_warps) {
    // SM100 dot_fp16_64 uses the same destination group twice. The second
    // transfer writes only lanes 16..31 and cannot restore stale lanes 0..15.
    constexpr Word128 lower{0x0000000b000479ee, 0x000fe20008a80000};
    constexpr Word128 upper{0x0000200b000479ee, 0x000e360008aa0000};
    CtaState cta;
    auto& w = cta.warps.emplace_back();
    Mechanism m(sm100, trace(HazardPolicy::kStale));
    for (unsigned half : {0u, 1u}) {
        const auto inst = decode(sm100, half ? upper : lower);
        m.begin(w, 0, 0, half * 16, ~0u, *inst);
        CHECK(!m.issue(w, ~0u));
        for (unsigned lane = 16 * half; lane < 16 * half + 16; ++lane)
            for (unsigned reg = 4; reg < 36; ++reg)
                w.threads[lane].gpr[reg] = 100u * reg + lane;
        m.finish(w, true);
    }
    const auto use = decode(sm100, read7);
    m.begin(w, 0, 0, 32, ~0u, *use);
    CHECK(!m.issue(w, ~0u));
    m.finish(w, true);
    CHECK_EQ(m.report().hazards.size(), 2u);
    CHECK_EQ(m.report().hazards.at(0).mask, 0x0000ffffu);
    CHECK_EQ(m.report().hazards.at(1).mask, 0xffff0000u);
    m.drain(std::span(&cta, 1));
    for (unsigned lane = 0; lane < 32; ++lane)
        for (unsigned reg = 4; reg < 36; ++reg)
            CHECK_EQ(w.threads[lane].gpr[reg], 100u * reg + lane);
}

TEST(tensor_copy_early_read_across_policies) {
    constexpr Word128 store{0x00000002ff007388, 0x000fca0000000800}; // STS [RZ],R2
    constexpr Word128 lo{0x0001000000067882, 0x000fca0000000000}; // UMOV UR6,0x10000
    constexpr Word128 hi{0x0000400800077882, 0x000fca0000000000}; // UMOV UR7,0x4008
    constexpr Word128 move{0x00000006040079e7, 0x000fca0008000000}; // UTCCP [UR4],[UR6]
    MemoryConfig memory;
    memory.shared_size = 16384;
    for (auto policy : {HazardPolicy::kReport, HazardPolicy::kStale, HazardPolicy::kTrap}) {
        auto result = run({schedule(nine, 5), store, lo, hi, move, ldtm2, stop},
                          trace(policy), 32, memory, sm100);
        CHECK_EQ(result.mechanism.hazard_count, 1u);
        const auto& hazard = result.mechanism.hazards.at(0);
        CHECK(hazard.kind == HazardKind::kRaw && hazard.file == RegisterFile::kTensorMemory);
        CHECK_EQ(hazard.index, 0u);
        CHECK_EQ(result.fault.has_value(), policy == HazardPolicy::kTrap);
        if (!result.fault)
            CHECK_EQ(result.ctas.at(0).warps[0].threads[0].gpr[2],
                     policy == HazardPolicy::kStale ? 0u : 9u);
    }
}

TEST(tensor_copy_shared_source_overwrite) {
    constexpr Word128 lo{0x0001000000067882, 0x000fca0000000000}; // UMOV UR6,0x10000
    constexpr Word128 hi{0x0000400800077882, 0x000fca0000000000}; // UMOV UR7,0x4008
    constexpr Word128 move{0x00000006040079e7, 0x000fca0008000000}; // UTCCP [UR4],[UR6]
    constexpr Word128 flush{0x00000000000079e9, 0x000e240000000000}; // UTCBAR.FLUSH
    constexpr Word128 store{0x00000002ff007388, 0x000fca0000000800}; // STS [RZ], R2
    MemoryConfig memory;
    memory.shared_size = 16384;
    for (const auto policy : {HazardPolicy::kReport, HazardPolicy::kTrap, HazardPolicy::kStale})
        for (bool wait : {false, true}) {
            const auto result = run({lo, hi, move, wait ? flush : nop, store, stop},
                                    trace(policy), 1, memory, sm100);
            CHECK_EQ(result.fault.has_value(), !wait && policy == HazardPolicy::kTrap);
            CHECK_EQ(result.mechanism.hazard_count, unsigned(!wait));
            if (wait) continue;
            const auto& h = result.mechanism.hazards.at(0);
            CHECK(h.file == RegisterFile::kShared && h.kind == HazardKind::kWar);
            CHECK_EQ(h.source_pc, 32u);
            CHECK_EQ(h.pc, 64u);
            CHECK_EQ(h.index, 0u);
        }
}

TEST(matrix_sources_are_scoped_to_the_physical_owner) {
    constexpr Word128 pair{0x00000006040079e7, 0x000fca0008200000}; // UTCCP.2CTA
    constexpr Word128 flush{0x00000000000079e9, 0x000e240000000000}; // UTCBAR.FLUSH
    CtaState a, b;
    b.cta_id = 1;
    for (auto arch : {sm90, sm100})
        for (bool wait : {false, true}) {
            Fixture f(arch);
            auto& m = f.model;
            auto producer = decode(arch, arch == sm100 ? pair : gmma);
            m.begin(f.warp, 0, 0, 0, ~0u, *producer);
            CHECK(!m.issue(f.warp, ~0u));
            m.stage_matrix_source(a, 96, 0, 0);
            m.stage_matrix_source(a, 64, 1, 0);
            if (arch == sm100) m.stage_matrix_source(b, 80, 2, 0);
            m.stage_matrix_source(a, 112, 3, 0);
            m.finish(f.warp, true);
            f.pc = 16;
            if (wait) f.issue(arch == sm100 ? flush : wg_wait);
            auto writer = decode(arch, nop);
            m.begin(f.warp, 0, 0, f.pc, ~0u, *writer);
            CHECK(!m.issue(f.warp, ~0u));
            CHECK(!m.shared_access(a, 0, 96, 16, false));
            CHECK(!m.shared_access(a, 0, 80, 16, true));
            CHECK(!m.shared_access(b, 0, 96, 16, true));
            CHECK_EQ(f.report().hazard_count, 0u);
            CHECK(!m.shared_access(a, 3, 108, 8, true));
            CHECK(!m.shared_access(b, 4, 95, 1, true));
            CHECK_EQ(f.report().hazard_count, wait ? 0u : arch == sm100 ? 2u : 1u);
            m.finish(f.warp, true);
        }
}

TEST(tensor_input_half_tile_timing) {
    // The AS BF16 experiment found the K8 half sensitive to a writer
    // one cycle later than K0, for all eight columns of each N8 group.
    CtaState cta;
    Fixture f(sm100);
    f.warp.ur[11] = 0x08400490;
    auto& m = f.model;
    auto producer = decode(sm100, schedule(umma_a, 1, 7, 0, 0, true));
    m.begin(f.warp, 0, 0, 0, ~0u, *producer);
    CHECK(!m.issue(f.warp, ~0u));
    m.stage_matrix_source(cta, 0, 0, 8);
    m.stage_matrix_source(cta, 16, 240, 0);
    m.stage_matrix_source(cta, 32, 247, 0);
    m.stage_matrix_source(cta, 48, 240, 8);
    m.stage_matrix_source(cta, 64, 247, 8);
    m.finish(f.warp, true);
    f.pc = 16;
    for (int stall : {15, 15, 15, 12}) f.issue(schedule(nop, stall, 7, 7, 0, true));
    auto writer = decode(sm100, schedule(nop, 1));
    for (unsigned time : {59, 60}) {
        m.begin(f.warp, 0, 0, f.pc, ~0u, *writer);
        CHECK(!m.issue(f.warp, ~0u));
        CHECK_EQ(m.current_cycle(), time);
        for (unsigned start : {0, 16, 32, 48, 64})
            CHECK(!m.shared_access(cta, 0, start, 16, true));
        CHECK_EQ(f.report().hazard_count, 2u);
        for (const auto& h : f.report().hazards) {
            CHECK(h.index == 48 || h.index == 64);
            CHECK_EQ(h.ready, 60u);
        }
        m.finish(f.warp, true);
        f.pc += 16;
    }
}

TEST(queued_matrix_input_and_failed_submission) {
    constexpr Word128 copy{0x00000006040079e7, 0x000fca0008000000};
    constexpr Word128 flush{0x00000000000079e9, 0x000e240000000000};
    struct BusyPort final : IMechanismTiming {
        MechanismTiming timing(Architecture, const DecodedInstruction& op,
                               MechanismTiming t) const override {
            if (op.mnemonic == isa::Mnemonic::kUTCCP) t.issue_interval = 48;
            return t;
        }
    };
    for (bool success : {false, true}) {
        auto opts = trace();
        opts.timing = std::make_shared<BusyPort>();
        Fixture f(sm100, opts);
        CtaState cta;
        f.issue(copy);
        auto& m = f.model;
        f.warp.ur[11] = 0x08400490;
        auto op = decode(sm100, umma_a);
        m.begin(f.warp, 0, 0, 16, ~0u, *op);
        CHECK(!m.issue(f.warp, ~0u));
        m.stage_matrix_source(cta, 64, 0, 8);
        m.finish(f.warp, success);
        auto writer = decode(sm100, nop);
        m.begin(f.warp, 0, 0, 32, ~0u, *writer);
        CHECK(!m.issue(f.warp, ~0u));
        CHECK(!m.shared_access(cta, 0, 64, 4, true));
        CHECK_EQ(f.report().hazard_count, unsigned(success));
        if (success) CHECK_EQ(f.report().hazards.at(0).ready, 48u);
        m.finish(f.warp, true);
        f.pc = 48;
        f.issue(flush);
        if (success) CHECK_EQ(m.current_cycle(), 48u + 225u);
        else CHECK(m.current_cycle() < 48);
    }
}

TEST(tensor_pipelines_and_peer_overlap) {
    using enum TmemAccess;
    constexpr Word128 op{0x00ff0a06040075ea, 0x000fca000b800008}; // UTCHMMA
    const auto inst = decode(sm100, op);
    auto check = [&](TmemAccess a, TmemAccess b, bool hazard, bool peer = false,
                     bool same_shape = true, bool same_owner = true) {
        Mechanism m(sm100, trace(HazardPolicy::kStale));
        CtaState cta;
        std::array<std::uint32_t, 512> words{};
        std::array<std::uint32_t, 2> addresses{1, 2};
        WarpState w;
        m.begin(w, 0, 0, 0, ~0u, *inst);
        CHECK(!m.issue(w, ~0u));
        CHECK(!m.tmem_access(cta, words, addresses, a));
        words[1] = 37;
        m.finish(w, true);
        if (peer) w.warp_id = 1;
        if (!same_owner) cta.cta_id = 1;
        m.begin(w, 0, w.warp_id, 16, ~0u, *inst);
        CHECK(!m.issue(w, ~0u));
        if (!same_shape) addresses[1] = 3;
        CHECK(!m.tmem_access(cta, words, addresses, b));
        CHECK_EQ(m.report().hazard_count != 0, hazard);
        if (hazard && b == kLoad) CHECK_EQ(words[1], 0u);
        m.finish(w, true);
        CHECK_EQ(words[1], 37u);
    };
    check(kStore, kLoad, false);
    check(kLoad, kStore, false);
    check(kStore, kStore, false);
    check(kStore, kLoad, true, true);
    check(kCopy, kInput, false);
    check(kShift, kInput, false);
    check(kInput, kResult, false);
    check(kAccumulator, kResult, false);
    check(kResult, kAccumulator, false);
    check(kResult, kResult, false);
    check(kResult, kResult, true, false, false);
    check(kResult, kAccumulator, true, true);
    check(kResult, kLoad, true);
    check(kResult, kLoad, false, false, true, false);
    check(kStore, kInput, true);
    check(kInput, kStore, true);
}

TEST(tensor_commit_tracks_only_its_cta_group) {
    constexpr Word128 move{0x00000006040079e7, 0x000fca0008000000};
    constexpr Word128 commit_one{0x000000ff040073e9, 0x000fca00080000ff};
    constexpr Word128 commit_pair{0x000000ff040073e9, 0x000fca00082000ff};
    CtaState cta;
    cta.mbarriers[0] = MbarrierState::from_init_word(0x1ffffe);
    std::array<std::uint32_t, 512> words{};
    constexpr std::array<std::uint32_t, 1> address{2};
    Fixture f(sm100);
    auto& m = f.model;
    auto submit = decode(sm100, move);
    m.begin(f.warp, 0, 0, 0, ~0u, *submit);
    CHECK(!m.issue(f.warp, ~0u));
    CHECK(!m.tmem_access(cta, words, address, TmemAccess::kCopy));
    m.finish(f.warp, true);
    for (auto op : {commit_pair, commit_one}) {
        auto marker = decode(sm100, op);
        m.begin(f.warp, 0, 0, 16, ~0u, *marker);
        CHECK(!m.issue(f.warp, ~0u));
        CHECK_EQ(m.defer_mbarrier(cta, 0, 1, 0), op.hi == commit_one.hi);
        m.finish(f.warp, true);
    }
    m.advance_shared(cta);
    CHECK_EQ(cta.mbarriers.at(0).phase, 0u);
    for (int i = 0; i < 3; ++i) f.issue(schedule(nop, 15, 7, 7, 0, true));
    m.advance_shared(cta);
    CHECK_EQ(cta.mbarriers.at(0).phase, 1u);
}

TEST(umma_scale_blocks_match_independent_copy_addresses) {
    // The high 128 scales of a 256-wide B operand occupy columns 4..7.
    // Only that aligned block can use the second copy's bypass.
    auto check = [](unsigned col, TmemAccess kind, bool peer) {
        Fixture f(sm100);
        auto& m = f.model;
        CtaState cta;
        std::vector<std::uint32_t> words(128 * 512), src, dst;
        for (unsigned row = 0; row < 128; ++row) {
            for (unsigned i = 0; i < 4; ++i) src.push_back((row << 16) + col + i);
            for (unsigned i = 0; i < 8; ++i) dst.push_back((row << 16) + i);
        }
        auto copy = decode(sm100, {0x000108220b0079e7, 0x0003e20009100000});
        m.begin(f.warp, 0, 0, 0, ~0u, *copy);
        CHECK(!m.issue(f.warp, ~0u));
        CHECK(!m.tmem_access(cta, words, src, TmemAccess::kCopy));
        m.finish(f.warp, true);
        f.warp.warp_id = peer;
        auto op = decode(sm100, {0x001c220a08007dea, 0x0009e2000f800307});
        m.begin(f.warp, 0, peer, 16, ~0u, *op);
        CHECK(!m.issue(f.warp, ~0u));
        CHECK(!m.tmem_access(cta, words, dst, kind));
        m.finish(f.warp, true);
        return f.report().hazard_count;
    };
    CHECK_EQ(check(0, TmemAccess::kScale, false), 0u);
    CHECK_EQ(check(4, TmemAccess::kScale, false), 0u);
    CHECK_EQ(check(3, TmemAccess::kScale, false), 1u);
    CHECK_EQ(check(4, TmemAccess::kInput, false), 1u);
    CHECK_EQ(check(4, TmemAccess::kScale, true), 1u);
}

TEST(umma_admission_and_collector_service) {
    constexpr Word128 shared{0x00ff0a06040075ea, 0x000fca000b800008};
    for (unsigned n : {8u, 128u}) {
        Fixture f(sm100);
        f.warp.ur[11] = 0x08000490u | (n / 8 << 17);
        for (int i = 0; i < 8; ++i) f.issue(schedule(shared, 7));
        const auto& events = f.report().issues;
        for (unsigned i = 0; i < 6; ++i) CHECK_EQ(events.at(i).cycle, i * 7);
        CHECK_EQ(events.at(6).cycle, 50u);
        const auto interval = (128 + n) / 4;
        CHECK_EQ(events.at(7).cycle, 50 + interval);
        CHECK_EQ(events.at(1).completion - events.at(0).completion, interval);
    }
    // WS discard, rotating the collector but keeping the same address,
    // and continuous B reuse all have different M32N64 service rates.
    auto slope = [&](Word128 op, bool rotate, bool reuse) {
        Fixture f(sm100);
        f.warp.ur[11] = 0x02100490u;
        op.hi |= 1u << 19;  // WS
        if (reuse) op.hi |= 1u << 18;
        for (unsigned i = 0; i < 4; ++i) {
            auto word = op;
            if (rotate) word.hi |= i << 15;
            f.issue(schedule(word));
        }
        const auto& issues = f.report().issues;
        return issues.at(3).completion - issues.at(2).completion;
    };
    CHECK_EQ(slope(shared, false, false), 28u);
    CHECK_EQ(slope(shared, true, false), 24u);
    CHECK_EQ(slope(shared, false, true), 15u);
    CHECK_EQ(slope(umma_a, false, false), 28u);
    CHECK_EQ(slope(umma_a, true, false), 16u);
    CHECK_EQ(slope(umma_a, false, true), 9u);
}

TEST(umma_shared_operand_read_contention) {
    constexpr Word128 shared{0x00ff0a06040075ea, 0x000fca000b800008};
    constexpr Word128 reuse{shared.lo, shared.hi | (1u << 22)}; // .reuse_a
    constexpr Word128 lds128{0x00000000ff287984, 0x000fc20000000c00};
    std::array<LaneByteRange, 32> lines;
    for (unsigned lane = 0; lane < 32; ++lane) lines[lane] = {16 * lane, 16, true};

    // Three independent subcores compete with warp 0's M128N128K16.
    // A from TMEM and an A collector hit each remove 32 of 64 waves.
    auto time = [&](Word128 producer, bool execute, unsigned sm, unsigned streams) {
        Fixture f(sm100);
        f.warp.ur[11] = 0x08200490u;
        f.issue(schedule(producer, 7), execute ? ~0u : 0u);
        std::array<WarpState, 3> peers{};
        auto load = decode(sm100, lds128);
        for (unsigned i = 0; i < 4 * streams; ++i) {
            const auto id = i % streams;
            auto& warp = peers[id];
            warp.warp_id = id + 1;
            f.model.begin(warp, sm, id + 1, 16 * (1 + i / streams), ~0u, *load);
            CHECK(!f.model.issue(warp, ~0u));
            f.model.observe_load(lines);
            f.model.finish(warp, true);
        }
        CHECK_EQ(f.report().hazard_count, 0u);
        if (execute) CHECK_EQ(f.report().issues.front().completion, 161u);
        return f.report().issues.back().completion;
    };
    const auto baseline = time(shared, false, 0, 3);
    const auto full = time(shared, true, 0, 3);
    const auto b_only = time(umma_a, true, 0, 3);
    CHECK(full > b_only);
    CHECK(b_only > baseline);
    CHECK_EQ(time(reuse, true, 0, 3), b_only);
    CHECK_EQ(time(shared, true, 1, 3), baseline); // independent SM
    CHECK_EQ(time(shared, true, 0, 1), time(shared, false, 0, 1));
}

TEST(umma_subcore_credits_share_one_sm_service) {
    Fixture f(sm100);
    auto& model = f.model;
    constexpr auto desc = 0x08400490u;
    f.warp.ur[11] = desc;
    for (int i = 0; i < 6; ++i) f.issue(schedule(umma_a, 7));
    WarpState other, sibling;
    other.warp_id = 1;
    sibling.warp_id = 4;
    other.ur[11] = sibling.ur[11] = desc;
    auto op = decode(sm100, umma_a);
    CHECK_EQ(model.ready_cycle(sibling, 0, 4, *op), 50u);
    CHECK_EQ(model.ready_cycle(other, 0, 1, *op), 35u);
    model.begin(other, 0, 1, 96, ~0u, *op);
    CHECK(!model.issue(other, ~0u));
    model.finish(other, true);
    CHECK_EQ(f.report().issues.at(6).completion, 6 * 128 + 225u);
    CHECK_EQ(model.ready_cycle(sibling, 0, 4, *op), 50u);
}

TEST(umma_timing_overrides_are_independent) {
    struct Service final : IMechanismTiming {
        bool latency = false;
        MechanismTiming timing(Architecture, const DecodedInstruction&,
                               MechanismTiming t) const override {
            if (latency) t.result_latency = 170;
            else t.issue_interval = 36;
            return t;
        }
    };
    for (bool latency : {false, true}) {
        auto custom = std::make_shared<Service>();
        custom->latency = latency;
        auto options = trace();
        options.timing = custom;
        Fixture f(sm100, options);
        f.warp.ur[11] = 0x08400490u;
        f.issue(umma_a);
        f.issue(umma_a);
        const auto& events = f.report().issues;
        CHECK_EQ(events.at(0).completion, latency ? 170u : 225u);
        CHECK_EQ(events.at(1).completion - events.at(0).completion, latency ? 128u : 36u);
    }
}

TEST(umma_commit_retains_intermediate_phase) {
    // Gluon issues two groups of four scaled M128N256 UTCQMMAs, both
    // committed to the same single-arrival barrier. A poll can miss the
    // intermediate phase if the issuer waits too long before polling.
    constexpr Word128 qmma{0x001c220a08007dea, 0x0009e2000f800307};
    constexpr Word128 commit{0x000000ff040073e9, 0x000fca00080000ff};
    Fixture f(sm100);
    f.warp.ur[35] = 0x08c00000u;
    CtaState cta;
    cta.mbarriers[0] = MbarrierState::from_init_word(0x1ffffe);
    std::array<std::uint32_t, 512> words{};
    constexpr std::array<std::uint32_t, 1> address{0};
    auto& m = f.model;
    auto submit = [&](Word128 word, bool marker) {
        auto op = decode(sm100, word);
        m.begin(f.warp, 0, 0, f.pc, ~0u, *op);
        CHECK(!m.issue(f.warp, ~0u));
        if (marker) CHECK(m.defer_mbarrier(cta, 0, 1, 0));
        else CHECK(!m.tmem_access(cta, words, address, TmemAccess::kResult));
        m.finish(f.warp, true);
        f.pc += 16;
    };
    for (int batch = 0; batch < 2; ++batch) {
        for (int i = 0; i < 4; ++i) submit(qmma, false);
        submit(commit, true);
    }
    const auto& events = f.report().issues;
    CHECK_EQ(events.at(3).completion, 3 * 128 + 225u);
    CHECK_EQ(events.at(8).completion, 7 * 128 + 225u);
    auto poll = [&](unsigned until) {
        while (m.current_cycle() < until) f.issue(schedule(nop, 7));
        m.advance_shared(cta);
        return cta.mbarriers.at(0).phase;
    };
    CHECK_EQ(poll(570), 0u);
    CHECK_EQ(poll(620), 1u);
    CHECK_EQ(poll(1100), 1u);
    CHECK_EQ(poll(1130), 0u);
}

TEST(tensor_store_fence_waits_for_its_consumer) {
    constexpr Word128 store{0x00000008000079ed, 0x000fca00080c0004};  // STTM.x2
    constexpr Word128 fence{0x00000000000073c6, 0x000e640000000200};  // FENCE.VIEW.ASYNC.T
    for (bool wait : {false, true}) {
        Fixture f(sm100);
        CtaState cta;
        std::array<std::uint32_t, 512> words{};
        const std::array<std::uint32_t, 2> cells{0, 1};
        auto submit = [&](Word128 word, TmemAccess kind) {
            auto op = decode(sm100, word);
            f.model.begin(f.warp, 0, 0, f.pc, ~0u, *op);
            CHECK(!f.model.issue(f.warp, ~0u));
            CHECK(!f.model.tmem_access(cta, words, cells, kind));
            f.model.finish(f.warp, true);
            f.pc += 16;
        };
        submit(schedule(store), TmemAccess::kStore);
        f.issue(schedule(fence, 2, 1));
        submit(schedule(umma_a, 2, 7, 7, wait ? 2 : 0), TmemAccess::kInput);
        CHECK_EQ(f.report().issues[0].completion, f.report().issues[1].completion);
        CHECK_EQ(f.report().hazard_count, unsigned(!wait));
        CHECK_EQ(f.report().issues[2].cycle, wait ? 32u : 4u);
    }
}

TEST(tensor_partial_visibility_and_contiguous_service) {
    // Reproduce the probes' single AS BF16 M128N256K16 operation and
    // independent observer. Only one representative row is needed here.
    constexpr std::uint32_t base = 16;
    auto probe = [&](unsigned column, Word128 reader, unsigned width, unsigned phase,
                     bool old, unsigned read_time, unsigned desc = 0x08400490u) {
        Fixture f(sm100, trace(HazardPolicy::kStale));
        f.warp.ur[11] = desc;
        f.warp.ur[8] = base;
        CtaState cta;
        std::array<std::uint32_t, 512> words{};
        std::array<std::uint32_t, 256> addresses{};
        std::iota(addresses.begin(), addresses.end(), base);
        auto& m = f.model;
        auto producer = decode(sm100, schedule(umma_a, 1, 7, 0, 0, true));
        m.begin(f.warp, 0, 0, 0, ~0u, *producer);
        CHECK(!m.issue(f.warp, ~0u));
        CHECK(!m.tmem_access(cta, words, addresses, TmemAccess::kResult));
        words.fill(77);
        m.finish(f.warp, true);
        CHECK_EQ(f.report().issues[0].completion, 225u);

        // Phase is measured between the post-MMA and pre-LDTM clock
        // instructions. They issue 2 after MMA and 5 before LDTM here.
        WarpState observer;
        observer.warp_id = 1;
        observer.ur[4] = base + column;
        const auto target = 2 + phase + 5;
        for (unsigned t = 0; t < target;) {
            auto gap = std::min(15u, target - t);
            auto wait = decode(sm100, schedule(nop, gap, 7, 7, 0, gap >= 12));
            m.begin(observer, 0, 1, 16, ~0u, *wait);
            CHECK(!m.issue(observer, ~0u));
            m.finish(observer, true);
            t += gap;
        }
        auto op = decode(sm100, reader);
        m.begin(observer, 0, 1, 32, ~0u, *op);
        CHECK(!m.issue(observer, ~0u));
        const auto cells = std::span(addresses).subspan(column, width);
        CHECK(!m.tmem_access(cta, words, cells, TmemAccess::kLoad));
        for (auto cell : cells) CHECK_EQ(words[cell], old ? 0u : 77u);
        m.finish(observer, true);
        for (auto cell : cells) CHECK_EQ(words[cell], 77u);
        const auto& issued = f.report().issues.back();
        CHECK_EQ(issued.cycle, target);
        CHECK_EQ(issued.completion - issued.cycle + 5 + 8, read_time);
        CHECK_EQ(f.report().hazard_count, unsigned(target < f.report().issues[0].completion));
    };
    probe(0, ldtm1, 1, 17, true, 24);
    probe(0, ldtm1, 1, 18, false, 24);
    probe(0, ldtm1, 1, 21, false, 24);
    probe(240, ldtm1, 1, 50, true, 24);
    probe(25, ldtm1, 1, 30, false, 24);
    probe(26, ldtm1, 1, 30, true, 24);
    probe(25, ldtm2, 2, 30, false, 25);
    probe(26, ldtm2, 2, 30, true, 24);
    probe(25, ldtm16, 16, 30, false, 32);
    probe(26, ldtm16, 16, 30, true, 31);
    probe(240, ldtm16, 16, 223, false, 31);
    probe(0, ldtm1, 1, 18, true, 24, 0x08400010);  // uncalibrated FP16
}

}  // namespace mechanism_test
