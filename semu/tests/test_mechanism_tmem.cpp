#include "test_mechanism_fixture.hpp"

namespace mechanism_test {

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

TEST(tmem_transfer_sectors_and_bank_conflicts) {
    // LDTM R32,tmem[UR4] and STTM tmem[UR4],R32 from the B200
    // layout sweep. The first form has a one-column immediate offset.
    struct Form {
        Word128 load;
        Word128 store;
        unsigned aligned;
        bool offset;
    };
    constexpr Form forms[] = {
        {{0x00000104002079ee, 0x000e2200080c0000}, {0x00000120000079ed, 0x000fe200080c0004}, 1, true}, // x2
        {{0x00000004002079ee, 0x000e2200080e0000}, {0x00000020000079ed, 0x000fe200080e0004}, 2, false}, // 16x64 x2
        {{0x00000004002079ee, 0x000e220008100000}, {0x00000020000079ed, 0x000fe20008100004}, 8, false}, // 16x128 x4
        {{0x00000004002079ee, 0x000e220008020000}, {0x00000020000079ed, 0x000fe20008020004}, 8, false}, // 16x256
        {{0x00000004002079ee, 0x000e220008880000}, {0x00000020000079ed, 0x000fe20008880004}, 1, false}, // lower x2
        {{0x00000004002079ee, 0x000e2200088a0000}, {0x00000020000079ed, 0x000fe200088a0004}, 1, false}, // upper x2
    };
    for (const auto& form : forms) {
        for (auto word : {form.load, form.store}) {
            for (bool packed : {false, true}) {
                if (packed) word.hi |= 1ull << 16; // PACK16BIT / EXPAND16BIT
                for (unsigned base = 0; base <= unsigned(form.offset); ++base) {
                    Fixture f(sm100);
                    f.warp.ur[4] = base;
                    f.issue(word);
                    f.issue(ldtm1);
                    const auto beats = form.aligned * (packed ? 2 : 1) + (form.offset && !base);
                    CHECK_EQ(f.report().issues[1].completion, beats + 11);
                    CHECK_EQ(f.report().hazard_count, 0u);
                }
            }
        }
    }
}

TEST(tmem_duplex_service_is_per_subcore) {
    // A sibling STTM occupies four slots of this observer's ordinary
    // path. A different subcore, SM or a masked request leaves it free.
    constexpr Word128 store{0x00000020000079ed, 0x000fe200081c0004}; // STTM.x8
    const auto read = [](Word128 first, unsigned linear, unsigned sm, unsigned mask) {
        Fixture f(sm100);
        f.issue(first, mask);
        WarpState observer;
        observer.warp_id = linear;
        observer.cta_id = sm;
        auto op = decode(sm100, ldtm16);
        f.model.begin(observer, sm, linear, 16, ~0u, *op);
        CHECK(!f.model.issue(observer, ~0u));
        f.model.finish(observer, true);
        CHECK_EQ(f.report().hazard_count, 0u);
        return f.report().issues.back().completion;
    };
    CHECK_EQ(read(store, 4, 0, ~0u), 22u);
    CHECK_EQ(read(store, 1, 0, ~0u), 18u);
    CHECK_EQ(read(store, 4, 1, ~0u), 18u);
    // A masked store or independent UTCCP consumes just the local
    // dispatch slot. Both admit the load one clock later.
    CHECK_EQ(read(store, 4, 0, 0), 19u);
    constexpr Word128 copy_tile{0x00000006040079e7, 0x000fca0008000000};
    CHECK_EQ(read(schedule(copy_tile, 1), 4, 0, ~0u), 19u);
}

TEST(tmem_copy_read_slots_follow_source_traffic) {
    // UTCCP.T.S tmem[UR4],gdesc[{UR6,UR7}] with all six valid modes.
    // Copies of a broadcast tile share one source slot regardless of fan-out.
    struct Form { std::uint64_t encoding; unsigned span; };
    constexpr Form forms[] = {
        {0x000fe20008000000, 64}, // 128dp256bit
        {0x000fe20008100000,  2}, // 4dp256bit
        {0x000fe20008180000, 32}, // 128dp128bit
        {0x000fe20009000000, 16}, // 2x64dp128bit, 02/13
        {0x000fe20009080000, 16}, // 2x64dp128bit, 01/23
        {0x000fe20009100000,  8}, // 4x32dp128bit
    };
    for (const auto& [hi, span] : forms) {
        const Word128 op{0x00000006040079e7, hi};
        const auto decoded = decode(sm100, op);
        Fixture f(sm100);
        f.issue(op);
        f.issue(op);
        auto peer = [&](unsigned sm, unsigned warp, unsigned mask) {
            WarpState w;
            w.cta_id = sm;
            w.warp_id = warp;
            f.model.begin(w, sm, warp, 0, ~0u, *decoded);
            CHECK(!f.model.issue(w, mask));
            f.model.finish(w, true);
        };
        peer(0, 1, 0);
        peer(0, 2, ~0u);
        peer(1, 1, ~0u);
        const auto& events = f.report().issues;
        const auto first = events.at(0).completion;
        CHECK_EQ(events.at(1).completion, first + 2 * span);
        CHECK_EQ(events.at(2).completion, events.at(2).cycle + 1);
        // The peer can fill the unused slot between two reservations
        // by the original producer, even when dispatched last.
        CHECK_EQ(events.at(3).completion, first + span);
        CHECK_EQ(events.at(4).completion - events.at(4).cycle, first);
        CHECK_EQ(f.report().hazard_count, 0u);
    }
}

TEST(sm100_linear_bulk_copy_data_paths) {
    constexpr Word128 gs{0x000000080a0073ba, 0x0003d8000800040c}; // UBLKCP.G.S [UR8],[UR10],UR12
    constexpr Word128 sg{0x0000000a080073ba, 0x0003d8000800020c}; // UBLKCP.S.G [UR10],[UR8],UR12
    constexpr Word128 commit{0x00000000000079b7, 0x0005ca0000000000}; // UTMACMDFLUSH
    constexpr Word128 wait2{0x0000a0000000791a, 0x000fca0000000000}; // DEPBAR.LE SB2,0
    for (bool store : {false, true}) {
        Fixture f(sm100);
        f.warp.ur[12] = 256; // 4 KiB
        for (unsigned i = 0; i < 8; ++i) f.issue(schedule(store ? gs : sg, 1));
        const auto& events = f.report().issues;
        const auto span = store ? 128u : 32u;
        CHECK_EQ(events.at(7).completion - events.at(6).completion, span);
        CHECK(events.at(7).cycle < events.at(6).completion);
        if (store) {
            f.issue(commit);
            f.issue(wait2);
            CHECK_EQ(events.at(8).read_release, events.at(7).completion);
            CHECK_EQ(events.at(9).cycle, events.at(7).completion);
        }
        CHECK_EQ(f.report().hazard_count, 0u);
    }

    auto run = [&](Word128 first, unsigned mask, unsigned sm, unsigned blocks = 1024) {
        Fixture f(sm100);
        f.warp.ur[11] = 0x08200490u; // M128N128K16 BF16
        f.warp.ur[12] = blocks;
        f.issue(schedule(first, 1), mask);
        WarpState peer;
        peer.cta_id = sm;
        peer.warp_id = 1;
        peer.ur[12] = 1024; // 16 KiB
        auto op = decode(sm100, schedule(gs, 1));
        f.model.begin(peer, sm, 1, 0, ~0u, *op);
        CHECK(!f.model.issue(peer, ~0u));
        f.model.finish(peer, true);
        return f.report().issues.back().completion;
    };
    CHECK_EQ(run(gs, ~0u, 0), 1024u);
    CHECK_EQ(run(gs, ~0u, 0, 512), 768u);
    CHECK_EQ(run(gs, ~0u, 1), 512u);
    // Independent data directions still share command dispatch.
    CHECK_EQ(run(gs, 0, 0), run(sg, ~0u, 0));
    CHECK_EQ(run(umma_a, ~0u, 0), 544u); // 32 of 64 read grants go to MMA
    CHECK_EQ(run(umma_a, ~0u, 1), 512u);

    // If a tensor wave arrives after a transfer has been reserved,
    // its lost service extends the queue for the next transfer.
    Fixture f(sm100);
    f.warp.ur[11] = 0x08200490u;
    f.warp.ur[12] = 1024;
    f.issue(schedule(gs, 1));
    f.issue(umma_a);
    f.issue(schedule(gs, 1));
    CHECK_EQ(f.report().issues.at(0).completion, 512u);
    CHECK_EQ(f.report().issues.at(2).completion, 1056u);
}

TEST(tmem_completion_streams_and_credits) {
    const auto vector = [](unsigned index, unsigned sb, unsigned req) {
        auto word = schedule(ldtm16, 1, sb, 7, req);
        word.lo += std::uint64_t{index} << 20; // disjoint R16, R32, ...
        return word;
    };
    // With four balanced scoreboards, four loads take 32 service clocks.
    // Reuse two scoreboards twice and each batch boundary bubbles for two.
    for (unsigned boards : {2u, 4u}) {
        Fixture f(sm100);
        for (unsigned batch = 0; batch < 8; ++batch)
            for (unsigned i = 0; i < 4; ++i)
                f.issue(vector(i, i % boards, i < boards ? 1u << i : 0));
        CHECK_EQ(f.report().issues.back().completion, 10u + 8 * 32 + (boards == 2 ? 14 : 0));
        CHECK_EQ(f.report().hazard_count, 0u);
    }
    Fixture stream(sm100);
    for (unsigned i = 0; i < 7; ++i) stream.issue(vector(i, i % 6, 0));
    CHECK_EQ(stream.report().issues[5].cycle, 5u);
    CHECK_EQ(stream.report().issues[6].cycle, 8u);
    CHECK_EQ(stream.report().hazard_count, 0u);
}

TEST(tmem_transfer_timing_overrides) {
    struct Service final : IMechanismTiming {
        bool latency = false;
        MechanismTiming timing(Architecture, const DecodedInstruction&,
                               MechanismTiming t) const override {
            if (latency) t.result_latency = 53;
            else t.issue_interval = 19;
            return t;
        }
    };
    for (bool latency : {false, true}) {
        auto service = std::make_shared<Service>();
        service->latency = latency;
        auto options = trace();
        options.timing = service;
        Fixture f(sm100, options);
        f.issue(ldtm16);
        f.issue(ldtm2);
        CHECK_EQ(f.report().issues.at(0).completion, latency ? 53u : 18u);
        CHECK_EQ(f.report().issues.at(1).completion, latency ? 61u : 30u);
    }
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
                     bool old, unsigned read_time, unsigned desc = 0x08400490u,
                     bool queued = false) {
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
        const auto until = target - unsigned(queued);
        for (unsigned t = 0; t < until;) {
            auto gap = std::min(15u, until - t);
            auto wait = decode(sm100, schedule(nop, gap, 7, 7, 0, gap >= 12));
            m.begin(observer, 0, 1, 16, ~0u, *wait);
            CHECK(!m.issue(observer, ~0u));
            m.finish(observer, true);
            t += gap;
        }
        if (queued) {
            // A disjoint older transfer occupies eight slots of this
            // observer's chunk starting one clock before the sample.
            auto prior = decode(sm100, schedule(ldtm16, 1, 0));
            m.begin(observer, 0, 1, 16, ~0u, *prior);
            CHECK(!m.issue(observer, ~0u));
            m.finish(observer, true);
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
    probe(0, ldtm1, 1, 17, false, 31, 0x08400490u, true);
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
