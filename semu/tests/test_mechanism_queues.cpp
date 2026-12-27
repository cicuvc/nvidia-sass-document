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

TEST(hopper_static_texture_references) {
    // CUDA 13.1/13.4 static PTX references, unified and independent
    // sampler modes. TEX.LL uses HFMA2.MMA's result as the LOD in Rb.
    constexpr Word128 level{0xc2000000ff007435, 0x000fe200000001ff};
    constexpr Word128 tex4{0x2000040002087f60, 0x000f6200099e0f0a};
    constexpr Word128 tex6{0x2000060002047f60, 0x00016200099e0f06};
    constexpr Word128 txq6{0x0000060006067f6f, 0x000fe200080001ff};
    constexpr Word128 change6{0x0000000000067882, 0x000fe20000000000};
    check_edge(sm90, level, tex4, 7);
    for (auto sample : {txq6, tex6}) {
        Fixture f(sm90);
        f.issue(tex4);
        f.issue(sample);
        f.issue(change6);
        CHECK_EQ(f.report().hazard_count, 0u);
        CHECK_EQ(f.report().issues.at(2).cycle, 2u);
        CHECK(f.report().issues.at(1).read_release > 2u);
    }
    // Reusing the sampled uniform handle says nothing about R0's
    // lifetime. Its data still has to be collected from the GPR file.
    Fixture overwrite(sm90);
    overwrite.issue(tex4);
    overwrite.issue(tex6);
    overwrite.issue({0x0000000900007802, 0x000fe40000000f00}); // MOV R0,9
    CHECK_EQ(overwrite.report().hazard_count, 1u);
    for (const auto& hazard : overwrite.report().hazards) {
        CHECK(hazard.kind == HazardKind::kWar);
        CHECK_EQ(hazard.index, 0u);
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

                auto config = trace(HazardPolicy::kTrap);
                config.ldg_delays = {{1, 0, 100}, {0, 1, 200}, {0, 0, 17}};
                const auto delayed = run({tid, schedule(address, 6, 7, 7, 1),
                                          local ? shared : ldg, wait, stop},
                                         config, 32, memory, target);
                CHECK(!delayed.fault);
                const auto& load = delayed.mechanism.issues.at(2);
                CHECK_EQ(load.cycle, request.cycle);
                CHECK_EQ(load.read_release, request.read_release);
                CHECK_EQ(load.completion, request.completion + (local ? 0u : 17u));
                CHECK_EQ(delayed.mechanism.issues.at(3).cycle, load.completion);
            }
        }
    }
}

TEST(ordered_shuffle_wait_covers_shared_load_only) {
    // Triton scan2d emits an unclaimed LDS.128 before a claimed SHFL.UP
    // and then waits only on the shuffle to use the loaded registers.
    // Leave two clocks before the req to avoid a missed W1 claim.
    constexpr Word128 vector{0x00000000ff1c7984, 0x000fe20000000c00}; // LDS.128 R28,[RZ]
    constexpr Word128 shuffle{0x042000002e2e7989, 0x000e2400000e00ff}; // SHFL.UP PT,R46,R46,1,RZ
    constexpr Word128 select{0x0000001c21097207, 0x000fe40003000000}; // SEL R9,R33,R28,P6
    for (auto arch : {sm90, sm100, sm120}) {
        for (auto req : {0u, 1u}) {
            Fixture f(arch);
            // Supply all four LDS groups, including broadcast routing.
            std::array<LaneByteRange, 32> lanes;
            lanes.fill({0, 16, true});
            const auto shared = decode(arch, vector);
            f.model.begin(f.warp, 0, 0, 0, ~0u, *shared);
            CHECK(!f.model.issue(f.warp, ~0u));
            f.model.observe_load(lanes);
            f.model.finish(f.warp, true);
            f.pc = 16;
            f.issue(shuffle);
            f.issue(schedule(select, 2, 7, 7, req));
            const auto& slots = f.report().issues;
            CHECK_EQ(slots.at(1).completion, slots.at(0).completion);
            CHECK_EQ(f.report().hazard_count, req ? 0u : 1u);
            if (req) CHECK_EQ(slots.back().cycle, slots.at(0).completion);
        }
        Fixture independent(arch);
        independent.issue(schedule(ldg, 1));
        independent.issue(shuffle);
        independent.issue(schedule(mov, 2, 7, 7, 1));
        CHECK_EQ(independent.report().hazard_count, 1u);
        CHECK(independent.report().hazards.at(0).kind == HazardKind::kRaw);
    }
}

TEST(gb202_issued_but_fully_masked_shared_request) {
    // Keep the leading operation live past an ordinary second LDS.
    // A skipped PC has no effect. A fully masked PC still carries both
    // older shared read releases and older returns on its claimed board.
    struct SlowFirst final : IMechanismTiming {
        MechanismTiming timing(Architecture, const DecodedInstruction& inst,
                               MechanismTiming t) const override {
            if (inst.pc == 0) t.read_latency = t.result_latency = 80;
            return t;
        }
    };
    auto opts = trace();
    opts.timing = std::make_shared<SlowFirst>();
    constexpr Word128 load{0x00000000ff027984, 0x000fe20000000800};  // LDS R2,[RZ]
    constexpr Word128 store{0x00000002ff007388, 0x000fe20000000800}; // STS [RZ],R2
    constexpr Word128 masked{0x00000000ff04f984, 0x000e240000000800}; // @!PT LDS R4,[RZ]
    for (bool read : {false, true}) {
        for (bool issued : {false, true}) {
            Fixture f(sm120, opts);
            f.issue(read ? store : load);
            if (issued) f.issue(read ? schedule(masked, 2, 7, 0) : masked, 0);
            else f.issue(nop);
            f.issue(schedule(read ? nine : mov, 2, 7, 7, 1));
            const auto& slots = f.report().issues;
            if (issued) {
                CHECK_EQ(slots.at(1).mask, 0u);
                CHECK_EQ(slots.back().cycle, 80u);
                CHECK_EQ(f.report().hazard_count, 0u);
            } else {
                CHECK(slots.back().cycle < 80u);
                CHECK_EQ(f.report().hazard_count, 1u);
                CHECK(f.report().hazards.at(0).kind == (read ? HazardKind::kWar : HazardKind::kRaw));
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

TEST(shared_vector_service_and_stream_throughput) {
    // Conflict-free LDS.128 uses four 128-byte wavefronts. Like the
    // H800/B200 probes, time a long stream with no dependent consumers.
    constexpr Word128 address{0x0000001002067824, 0x000fc800078e00ff}; // R6 = R2 * 16
    constexpr Word128 load{0x0000000006287984, 0x000fc20000000c00};    // R40:43 = [R6]
    MemoryConfig memory;
    memory.shared_size = 4096;
    auto timed = [&](Architecture arch, unsigned lanes, unsigned rounds) {
        std::vector<Word128> stream{tid, schedule(address, 6, 7, 7, 1)};
        stream.insert(stream.end(), rounds, load);
        stream.push_back(stop);
        const auto result = run(std::move(stream), trace(HazardPolicy::kTrap), lanes, memory, arch);
        CHECK(!result.fault);
        CHECK_EQ(result.mechanism.hazard_count, 0u);
        const auto& issues = result.mechanism.issues;
        if (lanes <= 32) {
            const auto& first = issues.at(2);
            const auto latency = arch == sm100 ? 26u : 32u;
            CHECK_EQ(first.completion - first.cycle, latency + (lanes == 8 ? 0u : 7u));
        }
        return issues.back().cycle;
    };
    for (auto arch : {sm90, sm100, sm120}) {
        timed(arch, 8, 1);  // One quarter warp, one wavefront.
        const auto one = timed(arch, 32, 96) - timed(arch, 32, 64);
        const auto four = timed(arch, 128, 96) - timed(arch, 128, 64);
        CHECK_EQ(one, 32u * 8);
        CHECK_EQ(four, 32u * 16);
    }
}

TEST(staggered_shared_streams_make_progress) {
    // Warp N starts 16*N clocks later. A local backlog on one SMSP
    // must not monopolize all future admissions to the shared queue.
    constexpr Word128 address{0x0000001002067824, 0x000fc800078e00ff}; // R6 = R2 * 16
    constexpr Word128 number{0x00000005ff047819, 0x000fcc0000011402};  // R4 = R2 >> 5
    constexpr Word128 delay{0x0000001004047824, 0x000fd000078e00ff};   // R4 *= 16
    constexpr Word128 sleep{0x000000040000735d, 0x000fc20003800000};   // NANOSLEEP R4
    constexpr Word128 load{0x0000000006287984, 0x000fc20000000c00};    // R40:43 = [R6]
    MemoryConfig memory;
    memory.shared_size = 4096;
    std::vector<Word128> stream{tid, schedule(address, 6, 7, 7, 1), number, delay, sleep};
    const auto start = 16 * stream.size();
    stream.insert(stream.end(), 128, load);
    stream.push_back(stop);
    for (auto arch : {sm90, sm100, sm120}) {
        const auto result = run(stream, trace(HazardPolicy::kTrap), 128, memory, arch);
        CHECK(!result.fault);
        std::array<unsigned, 4> count{};
        for (const auto& e : result.mechanism.issues) {
            if (e.pc >= start && ++count.at(e.warp) == 128) break;
        }
        CHECK(*std::min_element(count.begin(), count.end()) >= 32u);
    }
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

TEST(sm100_shuffle_admission_with_a_saturated_background) {
    // Warp 0 starts 64 clocks late and times a 64-instruction burst.
    // The three other subcores are already draining their own bursts.
    constexpr Word128 number{0x00000005ff047819, 0x000fcc0000011402}; // R4 = R2 >> 5
    constexpr Word128 first{0x000000ff0400720c, 0x000fda0003f02270};  // P0 = R4 == 0
    constexpr Word128 other{0x0000000400248947, 0x000fca0003800000};  // @!P0 BRA +1168
    constexpr Word128 shuffle{0x0c201f0018287f89, 0x000fc200000e0000}; // SHFL.BFLY
    constexpr Word128 off{0x0c201f001828ff89, 0x000fc200000e0000};     // @!PT SHFL
    constexpr Word128 fp64{0x0000000018ff7229, 0x000fc2000000001a};    // DADD RZ
    const auto timed = [&](Word128 foreground, Word128 background) {
        std::vector<Word128> program{tid, schedule(number, 6, 7, 7, 1), first, other};
        program.insert(program.end(), 8, schedule(nop, 8, 7, 7, 0, true));
        const auto start = 16 * program.size();
        program.insert(program.end(), 64, foreground);
        program.push_back(stop);
        program.insert(program.end(), 256, background);
        program.push_back(stop);
        const auto r = run(std::move(program), trace(HazardPolicy::kTrap), 128, {}, sm100);
        CHECK(!r.fault);
        std::uint64_t enter = 0;
        for (const auto& e : r.mechanism.issues) {
            if (e.warp != 0) continue;
            if (e.pc == start) enter = e.cycle;
            if (e.pc == start + 64 * 16) return e.cycle - enter;
        }
        throw std::runtime_error("warp 0 did not finish the burst");
    };
    // B200 test clock pairs include seven extra clocks. The active
    // and masked background controls both give 230..232 versus 135.
    for (auto background : {shuffle, off}) {
        const auto clocks = timed(shuffle, background);
        CHECK(clocks >= 223 && clocks <= 225);
        CHECK_EQ(timed(fp64, background), 128u);
    }
    CHECK_EQ(timed(shuffle, fp64), 128u);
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
