#include "test_mechanism_fixture.hpp"

namespace mechanism_test {

// CUDA 13.1 tex3D<float4>, tex2DGrad<float2> and surf*<uint4> words.
// The two texture destinations in these samples are R4:R5 and R6:R7.
struct ImageWords {
    Architecture arch;
    Word128 tex, txd, load, store;
    unsigned tex_coord, gradients, surface_coord, store_data;
};
constexpr ImageWords images[] = {
    {sm90, {0x4000041410047f60, 0x002f6200099e0f06}, {0x2000040410047f6c, 0x008f6600081e03ff},
           {0xa800040014047f99, 0x004f6200081ead00}, {0x6000040802007f9d, 0x000fe2000810ad00},
           16, 4, 20, 8},
    {sm100, {0x48ff041410047f60, 0x008f6200089e0f06}, {0x20ff040410047f6c, 0x010f6600081e03ff},
            {0xa8ff040014047f99, 0x008f6200081ead00}, {0x60ff040802007f9d, 0x0003e4000810ad00},
            16, 4, 20, 8},
    {sm120, {0x40ff04ff04047f60, 0x008f6200081e0f06}, {0x20ff040c08087f6c, 0x010f6600081e03ff},
            {0xa8ff040018087f99, 0x008f6200081ead00}, {0x60ff040410007f9d, 0x0003e4000810ad00},
            4, 12, 24, 4},
};

Word128 image_read(unsigned source) {
    // MOV R60, Rsource, avoiding any aliases with the image instructions.
    return {(std::uint64_t{source} << 32) | 0x003c7202, mov.hi};
}

TEST(image_operand_footprints) {
    for (const auto& sample : images) {
        auto check_source = [&](Word128 op, unsigned last) {
            for (auto source : {last, last + 1}) {
                Fixture f(sample.arch);
                Word128 init = ctaid;
                init.lo = (init.lo & ~0xff0000ull) | (std::uint64_t{source} << 16);
                f.issue(init);
                f.issue(op);
                CHECK_EQ(f.report().hazard_count, unsigned(source == last));
                for (auto& h : f.report().hazards) {
                    CHECK(h.kind == HazardKind::kRaw);
                    CHECK_EQ(h.index, last);
                }
            }
        };
        check_source(sample.tex, sample.tex_coord + 2);
        check_source(sample.txd, sample.gradients + 3);
        check_source(sample.load, sample.surface_coord + 2);
        check_source(sample.store, sample.store_data + 3);
        for (auto reg : {4u, 5u, 6u, 7u, 8u}) {
            Fixture f(sample.arch);
            f.issue(sample.tex);
            f.issue(image_read(reg));
            CHECK_EQ(f.report().hazard_count, unsigned(reg <= 7));
            if (reg <= 7) CHECK_EQ(f.report().hazards.at(0).scoreboard, 5);
        }
    }
}

TEST(image_partial_wait_and_source_release) {
    constexpr Word128 txq{0x0000060009097f6f, 0x000f6200080001ff}; // TXQ RZ,R9,R9, ...,UR6
    constexpr Word128 one{0x0000d0400000791a, 0x000fc80000000000}; // DEPBAR.LE SB5,1
    struct Timing final : IMechanismTiming {
        MechanismTiming timing(Architecture, const DecodedInstruction& op,
                               MechanismTiming t) const override {
            if (op.mnemonic == isa::Mnemonic::kSUST) t.read_latency = 28;
            if (op.mnemonic == isa::Mnemonic::kTXQ) t.result_latency = 10;
            return t;
        }
    };
    for (const auto& sample : images) {
        auto config = trace();
        config.timing = std::make_shared<Timing>();
        // A later claimed return covers an earlier unclaimed fetch
        // even when the later operation has a shorter service time.
        Fixture ordered(sample.arch, config);
        ordered.issue(schedule(sample.tex));
        ordered.issue(schedule(txq, 2, 5));
        ordered.issue(schedule(image_read(7), 2, 7, 7, 1u << 5));
        CHECK_EQ(ordered.report().hazard_count, 0u);
        CHECK_EQ(ordered.report().issues.back().cycle, ordered.report().issues[0].completion);
        for (bool wait : {false, true}) {
            Fixture store(sample.arch, config);
            store.issue(schedule(sample.store, 2, 7, 1));
            auto overwrite = nine;
            overwrite.lo = (nine.lo & ~0xff0000ull) | (std::uint64_t{sample.store_data + 3} << 16);
            store.issue(schedule(overwrite, 2, 7, 7, wait ? 2 : 0));
            CHECK_EQ(store.report().hazard_count, unsigned(!wait));
            if (!wait) CHECK(store.report().hazards.at(0).kind == HazardKind::kWar);

            constexpr Word128 write7{0x0000000900077802, 0x000fe40000000f00};
            Fixture result(sample.arch);
            result.issue(schedule(sample.tex, 2, 5));
            result.issue(schedule(write7, 2, 7, 7, wait ? 32 : 0));
            CHECK_EQ(result.report().hazard_count, unsigned(!wait));
            if (!wait) CHECK(result.report().hazards.at(0).kind == HazardKind::kWaw);

            Fixture partial(sample.arch);
            partial.issue(schedule(sample.tex, 1, 5));
            partial.issue(txq);
            partial.issue(schedule(one, 1));
            partial.issue(image_read(wait ? 7 : 9));
            CHECK_EQ(partial.report().hazard_count, unsigned(!wait));
            if (!wait) CHECK_EQ(partial.report().hazards.at(0).index, 9u);
        }
    }
}

TEST(image_descriptor_and_channel_selection) {
    constexpr Word128 pair{0x20ff04ff04047f60, 0x008f6200081e05ff}; // TEX RZ,R4,...,0x5
    constexpr Word128 tld{0x00ff04ff021c7f66, 0x00016200081e0f1e}; // TLD.LZ R30,R28,R2,UR4
    for (auto op : {pair, tld}) {
        Fixture f(sm120);
        f.issue(ldcu);
        f.issue(op);
        CHECK_EQ(f.report().hazard_count, op.lo == pair.lo ? 2u : 1u);
        for (const auto& h : f.report().hazards) CHECK(h.file == RegisterFile::kUniform);
    }
    for (auto reg : {4u, 5u, 6u}) {
        Fixture f(sm120);
        f.issue(pair);
        f.issue(image_read(reg));
        CHECK_EQ(f.report().hazard_count, unsigned(reg <= 5));
    }
    for (const auto& sample : images) {
        auto three = sample.tex;
        three.hi &= ~(8ull << 8); // wmsk = 0x7
        auto packed = sample.tex;
        packed.hi |= 1ull << 15; // 16-bit results
        auto split = sample.tex;
        split.hi = (split.hi & ~255ull) | 24; // Rd2 = R24
        for (auto reg : {4u, 5u, 6u, 7u, 24u, 25u}) {
            auto reads_result = [&](Word128 op) {
                Fixture f(sample.arch);
                f.issue(op);
                f.issue(image_read(reg));
                return f.report().hazard_count;
            };
            CHECK_EQ(reads_result(three), unsigned(reg <= 6));
            CHECK_EQ(reads_result(packed), unsigned(reg == 4 || reg == 6));
            CHECK_EQ(reads_result(split), unsigned(reg <= 5 || reg >= 24));
        }
    }
    constexpr Word128 r2ur{0x00000000020472ca, 0x000fe400000e0000}; // R2UR UR4,R2
    for (const auto& sample : images) check_edge(sample.arch, r2ur, sample.tex, 13);
    constexpr Word128 uldc{0x0000820000047ab9, 0x000fc60000000a00};
    check_edge(sm90, uldc, stg, 2);
    check_edge(sm90, uldc, images[0].load, 2);
    check_edge(sm90, uldc, images[0].tex, 3);
    constexpr Word128 max3{0x4000000504007276, 0x004fc80007800606}; // FMNMX3 R0,|R4|,|R5|,|R6|
    constexpr Word128 rcp{0x0000000000037308, 0x000e240000001000}; // MUFU.RCP R3,R0
    check_edge(sm100, max3, rcp, 4);
}

TEST(image_queue_and_uniform_sampling) {
    // Saturate the queue. The handle can be reused before the last
    // coordinate has left the GPR collector.
    constexpr Word128 uldc{0x0000820000047ab9, 0x000fc60000000a00}; // ULDC.64 UR4
    constexpr Word128 write22{0x0000000900167802, 0x000fe40000000f00};
    for (auto op : {uldc, write22, schedule(write22, 2, 7, 7, 2)}) {
        Fixture f(sm90);
        for (int i = 0; i != 4; ++i)
            f.issue(schedule(images[0].load, 1, 5, 1, 0, i == 3));
        f.issue(op);
        const auto& last = f.report().issues[3];
        CHECK(last.read_release > last.cycle + 6);
        CHECK_EQ(f.report().hazard_count > 0, op.lo == write22.lo && op.hi == write22.hi);
        for (const auto& hazard : f.report().hazards) {
            CHECK(hazard.kind == HazardKind::kWar);
            CHECK_EQ(hazard.index, 22u);
        }
    }
}

TEST(sm100_load_return_window) {
    constexpr Word128 ldl{0x0004d80001957983, 0x000f620000100800}; // LDL R149,[R1+0x4d8]
    for (auto op : {ldg, ldl}) {
        for (auto claim : {5u, 7u}) {
            Fixture f(sm100);
            for (unsigned i = 0; i < 64; ++i) f.issue(schedule(op, 4, claim));
            const auto& issues = f.report().issues;
            CHECK_EQ(issues.at(62).cycle, 248u);
            CHECK_EQ(issues.back().cycle, issues.front().completion);
            CHECK_EQ(issues.back().pipe_wait, 98u);
            CHECK_EQ(issues.back().scoreboard_wait, 0u);
            CHECK_EQ(f.report().hazard_count, 0u);
        }
    }

    struct Window final : IMechanismTiming {
        unsigned credits = 2;
        MechanismTiming timing(Architecture, const DecodedInstruction& op,
                               MechanismTiming t) const override {
            if (t.return_credits) {
                t.return_credits = credits;
                t.result_latency = op.mnemonic == isa::Mnemonic::kLDG ? 350u : 40u;
            }
            return t;
        }
    };
    auto opts = trace();
    auto window = std::make_shared<Window>();
    opts.timing = window;
    {
        Fixture f(sm100, opts);
        f.issue(schedule(ldg, 4, 0));
        f.issue(schedule(ldl, 4, 2));
        // Later, faster returns release the same warp's window first.
        WarpState other;
        other.warp_id = 1;
        CHECK(f.model.ready_cycle(other, 0, 0, *decode(sm100, ldg)) < 44u);
        f.issue(schedule(ldg, 4, 5));
        CHECK_EQ(f.report().issues.back().cycle, 44u);
        CHECK_EQ(f.report().issues.back().pipe_wait, 36u);
        f.issue(nop);
        CHECK_EQ(f.report().issues.back().cycle, 48u);
        CHECK_EQ(f.report().hazard_count, 0u);
    }
    window->credits = 0;
    Fixture unlimited(sm100, opts);
    for (unsigned i = 0; i < 64; ++i) unlimited.issue(schedule(ldg, 4, 5));
    CHECK_EQ(unlimited.report().issues.back().cycle, 252u);
    CHECK_EQ(unlimited.report().hazard_count, 1u);
    CHECK(unlimited.report().hazards.at(0).kind == HazardKind::kScoreboardOverflow);
}

TEST(scalar_load_service_uses_resolved_addresses) {
    constexpr Word128 shared{0x0000000006047984, 0x000e240000000800}; // LDS R4,[R6]
    const auto wait = schedule(nop, 2, 7, 7, 1);
    std::vector<std::uint8_t> global(4096);
    MemoryConfig memory;
    memory.global = &global;
    memory.shared_size = 4096;
    for (auto target : {sm90, sm100, sm120}) {
        for (bool local : {false, true}) {
            for (unsigned stride : {0u, 4u, 128u}) {
                // S2R R2,SR_TID.X then IMAD.U32 R6,R2,stride,RZ.
                Word128 address{0x0000000002067824 | (std::uint64_t{stride} << 32),
                                0x000fc800078e00ff};
                const auto result = run({tid, schedule(address, 6, 7, 7, 1),
                                         local ? shared : ldg, wait, stop},
                                        trace(HazardPolicy::kTrap), 32, memory, target);
                CHECK(!result.fault);
                CHECK_EQ(result.mechanism.hazard_count, 0u);
                const auto& request = result.mechanism.issues.at(2);
                const bool scattered = stride == 128;
                const auto elapsed = local ? (scattered ? 95u : 32u)
                                           : (scattered ? 381u : 350u);
                CHECK_EQ(request.completion - request.cycle, elapsed);
                CHECK_EQ(result.mechanism.issues.at(3).cycle, request.completion);
            }
        }
    }
}

TEST(common_downstream_shfl_and_lds_credits) {
    constexpr Word128 shuffle{0x0c201f00ff507f89, 0x000fc200000e0000};
    constexpr Word128 shared{0x0000000006047984, 0x000e240000000800};
    std::array<LaneByteRange, 32> addresses;
    for (unsigned lane = 0; lane < 32; ++lane) addresses[lane] = {128 * lane, 4, true};
    for (auto target : {sm90, sm120}) {
        const unsigned first_blocked = target == sm90 ? 31 : 18;
        for (unsigned mix : {0u, 4u, 8u}) {
            Fixture f(target);
            const auto request = decode(target, schedule(shared, 1, 7, 7, 0, true));
            auto load = [&] {
                f.model.begin(f.warp, 0, 0, f.pc, ~0u, *request);
                CHECK(!f.model.issue(f.warp, ~0u));
                f.model.observe_load(addresses);
                f.model.finish(f.warp, true);
                f.pc += 16;
            };
            load();
            for (unsigned i = 0; i < mix; ++i) f.issue(shuffle);
            for (unsigned n = mix + 1; n < first_blocked; ++n) load();
            // Inserting M zero-source SHFLs after the first long LDS
            // advances the first blocked LDS by exactly M requests.
            const auto& slots = f.report().issues;
            CHECK_EQ(slots.at(first_blocked - 2).cycle, 2 * (first_blocked - 2));
            CHECK(slots.back().cycle > 2 * (first_blocked - 1));
            CHECK_EQ(slots.back().scoreboard_wait, 0u);
            CHECK_EQ(f.report().hazard_count, 0u);
        }
    }
}

TEST(common_downstream_contention_and_stream_service) {
    constexpr Word128 shared{0x0000000006047984, 0x000e240000000800};
    std::array<LaneByteRange, 32> addresses;
    for (unsigned lane = 0; lane < 32; ++lane) addresses[lane] = {128 * lane, 4, true};
    for (auto target : {sm90, sm120}) {
        Fixture f(target);
        const auto op = decode(target, schedule(shared, 1, 7, 7, 0, true));
        auto load = [&](WarpState& warp, unsigned subcore) {
            f.model.begin(warp, 0, subcore, f.pc, ~0u, *op);
            CHECK(!f.model.issue(warp, ~0u));
            f.model.observe_load(addresses);
            f.model.finish(warp, true);
            f.pc += 16;
        };
        WarpState peer;
        peer.warp_id = 1;
        load(f.warp, 0);
        load(peer, 1);
        load(f.warp, 0);
        const auto& issues = f.report().issues;
        CHECK_EQ(issues.front().completion, 95u);
        CHECK(issues.at(1).completion < 100u);   // second stream overlaps
        CHECK_EQ(issues.at(2).completion, 159u); // same stream serializes

        // Both leading requests have already begun service. Fill the
        // remaining backlog before testing the other subcore.
        const unsigned count = target == sm90 ? 30 : 18;
        for (unsigned i = 3; i < count; ++i) load(f.warp, 0);
        const auto global = decode(target, ldg);
        const auto same_sm = f.model.ready_cycle(peer, 0, 1, *global);
        WarpState remote;
        remote.cta_id = 1;
        const auto other_sm = f.model.ready_cycle(remote, 1, 0, *global);
        CHECK(same_sm > other_sm);
        CHECK_EQ(f.report().hazard_count, 0u);
    }
}

TEST(gb202_vector_load_groups_and_merge) {
    constexpr Word128 lds64{0x00000000ff287984, 0x000fc20000000a00};
    constexpr Word128 lds128{0x00000000ff287984, 0x000fc20000000c00};
    auto elapsed = [&](unsigned width, auto offset) {
        Fixture f;
        const auto op = decode(sm120, width == 8 ? lds64 : lds128);
        std::array<LaneByteRange, 32> lanes;
        for (unsigned lane = 0; lane < lanes.size(); ++lane)
            lanes[lane] = {width * offset(lane), width, true};
        f.model.begin(f.warp, 0, 0, 0, ~0u, *op);
        CHECK(!f.model.issue(f.warp, ~0u));
        CHECK(f.model.needs_load_addresses());
        f.model.observe_load(lanes);
        f.model.finish(f.warp, true);
        return f.report().issues.front().completion;
    };
    CHECK_EQ(elapsed(16, [](unsigned) { return 0u; }), 35u); // broadcast, two passes
    CHECK_EQ(elapsed(16, [](unsigned l) { return l; }), 39u); // four quarter-warps
    CHECK_EQ(elapsed(16, [](unsigned l) { return 2 * l; }), 47u); // two per quarter

    // Identical bank histograms, but only adjacent and XOR-2 sharing
    // patterns allow the crossbar to merge two half-warps.
    CHECK_EQ(elapsed(8, [](unsigned l) { return l / 2; }), 32u);
    CHECK_EQ(elapsed(8, [](unsigned l) { return 2 * (l / 4) + (l & 1); }), 32u);
    CHECK_EQ(elapsed(8, [](unsigned l) { return 2 * (l / 4) + ((l ^ (l >> 1)) & 1); }), 35u);
}

TEST(sm100_load_masks_and_timing_overrides) {
    struct Timing final : IMechanismTiming {
        unsigned latency = 32;
        unsigned interval = 1;
        MechanismTiming timing(Architecture, const DecodedInstruction& op,
                               MechanismTiming t) const override {
            if (op.mnemonic == isa::Mnemonic::kLDS) {
                t.result_latency = latency;
                t.issue_interval = interval;
            }
            return t;
        }
    };
    auto timing = std::make_shared<Timing>();
    auto opts = trace();
    opts.timing = timing;
    auto test = [&](unsigned mask, unsigned elapsed) {
        Fixture f(sm100, opts);
        const auto op = decode(sm100, lds);
        f.model.begin(f.warp, 0, 0, 0, ~0u, *op);
        CHECK(!f.model.issue(f.warp, mask));
        CHECK_EQ(f.model.needs_load_addresses(), bool(mask && timing->interval == 1));
        const LaneByteRange lanes[]{{0, 4, true}, {128, 4, true}, {0, 4, true},
                                    {256, 4, false}, {4, 4, true}};
        f.model.observe_load(lanes);
        CHECK(!f.model.needs_load_addresses());
        f.model.finish(f.warp, true);
        CHECK_EQ(f.report().issues.front().completion, elapsed);
    };
    test(0, 32);
    test(0b11101, 32); // broadcast, independent bank and absent address
    test(0b11111, 35); // exactly two different words in bank 0
    timing->latency = 42;
    test(0b11111, 42);
    timing->interval = 3;
    test(0b11111, 42);
}

TEST(sm100_scalar_load_queue_is_per_sm) {
    std::array<LaneByteRange, 32> ranges;
    for (unsigned lane = 0; lane < 32; ++lane) ranges[lane] = {128 * lane, 4, true};
    constexpr Word128 shared{0x0000000006047984, 0x000e240000000800};
    for (bool local : {false, true}) {
        Fixture f(sm100);
        const auto load = decode(sm100, schedule(local ? shared : ldg, 1, 7, 7, 0, true));
        auto request = [&](WarpState& w, unsigned sm, unsigned subcore) {
            auto& m = f.model;
            const auto ready = m.ready_cycle(w, sm, subcore, *load);
            m.begin(w, sm, subcore, f.pc, ~0u, *load);
            CHECK_EQ(m.current_cycle(), ready);
            CHECK(!m.issue(w, ~0u));
            CHECK(m.needs_load_addresses());
            m.observe_load(ranges);
            m.finish(w, true);
            f.pc += 16;
        };
        const unsigned burst = local ? 29 : 34;
        for (unsigned i = 0; i < burst; ++i) request(f.warp, 0, 0);
        const auto& slots = f.report().issues;
        CHECK_EQ(slots.back().cycle, local ? 56u : 103u);

        // A different SM has independent service. Another subcore on
        // the same SM still competes for the post-collector queue.
        WarpState other;
        other.warp_id = 1;
        const auto delayed = f.model.ready_cycle(other, 0, 1, *load);
        CHECK_EQ(delayed, local ? 85u : 132u);
        const auto alternate = decode(sm100, local ? ldg : shared);
        CHECK(f.model.ready_cycle(other, 0, 1, *alternate) < delayed);
        WarpState remote;
        remote.warp_id = 2;
        request(remote, 1, 0);
        CHECK(slots.back().cycle < delayed);
        request(other, 0, 1);
        CHECK_EQ(slots.back().cycle, delayed);
        CHECK_EQ(slots.back().scoreboard_wait, 0u);
        request(f.warp, 0, 0);
        CHECK_EQ(slots.back().cycle, delayed + (local ? 64u : 32u));
        CHECK_EQ(f.report().hazard_count, 0u);
    }
}

TEST(sm100_mio_subcore_admission) {
    Fixture f(sm100);
    const auto burst = [](Word128 op) { return schedule(op, 1, 7, 7, 0, true); };
    for (unsigned cycle : {0, 2, 12, 20}) {
        f.issue(burst(mufu));
        CHECK_EQ(f.report().issues.back().cycle, cycle);
    }
    Fixture paired(sm100);
    const auto read = decode(sm100, burst(lds));
    paired.issue(burst(lds));
    WarpState peer;
    peer.warp_id = 4;
    CHECK_EQ(paired.model.ready_cycle(peer, 0, 4, *read), 1u);
    CHECK_EQ(paired.model.ready_cycle(paired.warp, 0, 0, *read), 2u);

    // The local two-operand address collector saturates even when all
    // global transactions hit a single line and use no scoreboard.
    Fixture global(sm100);
    for (unsigned i = 0; i < 17; ++i) global.issue(burst(ldg));
    const auto& series = global.report().issues;
    CHECK_EQ(series.at(14).cycle, 28u);
    CHECK_EQ(series.at(15).cycle, 31u);
    CHECK_EQ(series.at(16).cycle, 35u);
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

TEST(resource_credits_and_preview) {
    Fixture f;
    f.issue(mufu, 0);
    f.issue(mufu, 0);
    auto instruction = decode(sm120, mufu);
    WarpState other;
    other.warp_id = 1;
    CHECK_EQ(f.model.ready_cycle(other, 0, 0, *instruction), 9u);
    CHECK_EQ(f.model.ready_cycle(other, 0, 1, *instruction), 2u);
    CHECK_EQ(f.model.ready_cycle(other, 1, 0, *instruction), 2u);
    CHECK_EQ(f.model.ready_cycle(f.warp, 0, 0, *instruction), 9u);
    f.issue(mufu, 0);
    f.issue(mufu, 0);
    CHECK_EQ(f.report().issues.at(2).cycle, 9u);
    CHECK_EQ(f.report().issues.at(3).cycle, 17u);
    CHECK_EQ(f.report().pipe_wait_cycles, 11u);
    CHECK_EQ(f.report().hazard_count, 0u);

    // Probe control on GB202. Any number of older RZ-source requests
    // can delay MUFU issue, but cannot delay its operand read afterwards.
    for (unsigned older = 0; older <= 6; ++older) {
        Fixture read;
        for (unsigned i = 0; i < older; ++i)
            read.issue({0x000000ff00047308, 0x000fe40000001000}); // MUFU.RCP R4,RZ
        read.issue(mufu);                                           // MUFU.RCP R2,R6
        read.issue({0x0000000900067802, 0x000fe40000000f00});         // MOV R6,9
        CHECK_EQ(read.report().hazard_count, 0u);
        const auto& request = read.report().issues.at(older);
        CHECK_EQ(request.read_release, request.cycle + 2);
    }

    Fixture groups;
    groups.issue(copy);
    for (unsigned i = 0; i < 55; ++i) groups.issue(commit, 0);
    CHECK(groups.report().issues.at(54).cycle < groups.report().issues.at(0).completion);
    CHECK_EQ(groups.report().issues.at(55).cycle, groups.report().issues.at(0).completion);
}

}  // namespace mechanism_test
