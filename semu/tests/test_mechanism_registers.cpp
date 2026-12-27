#include "test_mechanism_fixture.hpp"

namespace mechanism_test {

TEST(scalar_matrix) {
    // Measured boundaries from notes/sm90/arch/h100_fixed_pipeline.md,
    // sm100/arch/b200_fixed_forwarding.md and sm120/scalar_gpr_raw_recheck_zh.md.
    const std::array produce{iadd3, fadd, ffma, imad, halfadd};
    const std::array consume{iadd3_r, fadd_r, ffma_r, imad_r, halfadd_r};
    for (auto arch : {sm90, sm100, sm120}) {
        const bool h = arch == sm90;
        const unsigned matrix[5][5] = {
            {4,5,5,5,5},
            {5,4,4,4,h ? 5u : 4u},
            {5,4,4,4,h ? 5u : 4u},
            {5,4,4,4,h ? 5u : 4u},
            {5,h ? 5u : 4u,h ? 5u : 4u,h ? 5u : 4u,4},
        };
        for (unsigned i = 0; i < produce.size(); ++i)
            for (unsigned j = 0; j < consume.size(); ++j)
                check_edge(arch, produce[i], consume[j], matrix[i][j]);
    }
    check_edge(sm120, iadd, iadd3_r, 5);
    check_edge(sm120, iadd3, iadd_r, 5);
    check_edge(sm120, wide, iadd3_r, 3);
    check_edge(sm120, wide, ffma_hi, 4);
    check_edge(sm90, dadd, ffma_hi, 8);
    check_edge(sm90, fadd, dadd_r, 6);
    check_edge(sm90, dadd, dadd_r, 8);
}

TEST(predicates_and_lanes) {
    check_edge(sm120, compare, branch, 13);
    check_edge(sm120, compare, guarded_nine, 12);
    check_edge(sm120, compare, guarded, 5);
    check_edge(sm120, compare, p2r, 4);

    Fixture p;
    p.issue(compare, 0x1f);
    p.issue(p2r_other);
    CHECK_EQ(p.report().hazard_count, 0u);

    Fixture m;
    m.warp.threads[0].gpr[5] = 1;
    m.warp.threads[1].gpr[5] = 2;
    m.warp.threads[2].gpr[5] = 3;
    m.issue(compare, 7);
    m.issue(p2r_masked, 7);
    CHECK_EQ(m.report().hazard_count, 1u);
    CHECK_EQ(m.report().hazards.at(0).mask, 5u);

    Fixture g;
    g.issue(compare, 3);
    g.issue(guarded, 0);  // all off still reads the guard
    CHECK_EQ(g.report().hazard_count, 1u);
    CHECK_EQ(g.report().hazards.at(0).mask, 3u);

    Fixture r;
    r.issue(ldc, 0x0f);
    r.issue(high, 0xf0);
    r.issue(guarded, 0);
    CHECK_EQ(r.report().hazard_count, 0u);
    r.issue(high, 0x8000000c);
    CHECK_EQ(r.report().hazard_count, 1u);
    CHECK_EQ(r.report().hazards.at(0).mask, 0x0cu);
    CHECK_EQ(r.report().hazards.at(0).index, 3u);
}

TEST(uniform_and_multiword_aliases) {
    // Triton _masked_add (SM90), ULDC.64 UR4, c[0][0x208]. Both UR words
    // supply the LDG descriptor without a write scoreboard on this target.
    constexpr Word128 uldc{0x0000820000047ab9, 0x000fc60000000a00};
    // A shorter W2 descriptor use appears in dense integer dot products.
    check_edge(sm90, uldc, ldg, 2);
    constexpr Word128 uldc6{0x0000820000067ab9, 0x000fe40000000a00};
    constexpr Word128 load128{0x0000000604087981, 0x000ea8000c1e1d00};
    check_edge(sm90, uldc6, load128, 2);
    // Clearing memdesc turns the same UR pair into an address addend.
    for (auto op : {ldg, stg}) {
        op.hi &= ~(1ull << 12);
        check_edge(sm90, uldc, op, 4);
    }
    // nvcc SM90 saxpy uses W4 for ULDC -> ISETP. Triton's host
    // tensor-map reduction feeds the same URb input at W2.
    constexpr Word128 limit{0x00008a0000047ab9, 0x000fc80000000800};
    constexpr Word128 ge{0x0000000409007c0c, 0x000fda000bf06270};
    check_edge(sm90, limit, ge, 2);
    constexpr Word128 dim{0x0000b00000057ab9, 0x000fe40000000800};
    constexpr Word128 neq{0x0000000506007c0c, 0x002fe2000bf05070};
    check_edge(sm90, dim, neq, 2);
    // Triton dot_i8_32 finishes a series of shared loads through UR4,
    // immediately replaces UR4, then consumes it in IADD3 at gap 2.
    constexpr Word128 shared{0x000a0004160e7984, 0x000e620008000a00};
    constexpr Word128 address{0x0000000405027c10, 0x000fc8000f91e002};
    check_edge(sm90, uldc, address, 2);
    constexpr Word128 lea{0x0000000409067c11, 0x000fc8000f8010ff}; // LEA R6,P0,R9,UR4,2
    check_edge(sm90, uldc, lea, 2);
    Fixture sampled(sm90);
    sampled.issue(shared);
    sampled.issue(uldc);
    CHECK_EQ(sampled.report().hazard_count, 0u);
    Fixture a;
    a.issue(ldcu, 1);
    a.issue(uniform, 2);
    CHECK_EQ(a.report().hazard_count, 1u);
    const auto& h = a.report().hazards.at(0);
    CHECK(h.file == RegisterFile::kUniform);
    CHECK_EQ(h.mask, 2u);
    CHECK_EQ(h.index, 5u);

    Fixture b;
    b.issue(ldcu);
    b.issue(ldg);
    CHECK_EQ(b.report().hazard_count, 2u);
    for (const auto& hazard : b.report().hazards)
        CHECK(hazard.index == 4 || hazard.index == 5);

    Fixture c;
    c.issue(ldc, 0);
    c.issue(high);
    CHECK_EQ(c.report().hazard_count, 0u);
    CHECK_EQ(c.report().issues.at(0).mask, 0u);
}

TEST(r2ur_predicate_accumulation) {
    for (auto arch : {sm90, sm100, sm120}) {
        for (unsigned mode = 0; mode <= (arch == sm90 ? 0u : 2u); ++mode) {
            // R2UR[.FILL | .BROADCAST] P0,UR4,R2 overwrites P0.
            Word128 transfer{0x00000000020472ca, 0x000fe40000000000 | (std::uint64_t{mode} << 22)};
            Fixture overwrite(arch);
            overwrite.issue(compare);
            overwrite.issue(transfer);
            CHECK_EQ(overwrite.report().hazard_count, 0u);
            transfer.hi |= 1ull << 20; // .OR consumes old P0.
            check_edge(arch, compare, transfer, 2);
        }
    }
}

TEST(warp_sync_members_feed_match) {
    // ptxas uses MATCH to partition a warp by bar.warp.sync masks.
    for (auto arch : {sm90, sm100, sm120})
        check_edge(arch, {0xffff000006067807, 0x000fe40004000000}, // SEL R6,R6,0xffff0000,!P0
                         {0x00000000060973a1, 0x000e7000000e8000}, 4); // MATCH.ANY R9,R6
}

TEST(indexed_rf_samples_committed_selector_at_issue) {
    // probe_{mov,hmma}_indexed_rf.py insert 0, 1, 2 W1EG NOPs
    // between the producer and indexed use. Three W1EGs expose the new base.
    constexpr Word128 select2{0x0000000200047882, 0x000fc20000000000}; // UMOV UR4,2
    constexpr Word128 select4{0x0000000400047882, 0x000fc20000000000}; // UMOV UR4,4
    constexpr Word128 read{0x0000000400007c78, 0x000fc20008000f00};    // MOV R0,R[UR4]
    constexpr Word128 write{0x0000000200047478, 0x000fc20008000f00};   // MOV R[UR4],R2
    constexpr Word128 data{0x00000004ff007c10, 0x000fc2000fffe0ff};    // IADD3 R0,RZ,UR4,RZ
    for (const auto op : {read, write, hmma_indexed}) {
        for (unsigned padding : {0u, 1u, 2u}) {
            Fixture f;
            f.issue(select4);
            for (unsigned i = 0; i < padding; ++i)
                f.issue(schedule(nop, 1, 7, 7, 0, true));
            f.issue(op);
            CHECK_EQ(f.report().issues.back().cycle, 2 * (padding + 1));
            CHECK_EQ(f.report().hazard_count, padding < 2 ? 1u : 0u);
        }
        Fixture reverse;
        reverse.issue(schedule(op, 1));
        reverse.issue(select4);
        CHECK_EQ(reverse.report().issues.at(1).cycle, 1u);
        CHECK_EQ(reverse.report().hazard_count, 0u);
    }
    const auto opts = trace(HazardPolicy::kStale);
    const auto bypass = run({schedule(select2, 1), data, stop}, opts);
    CHECK(!bypass.fault);
    CHECK_EQ(bypass.mechanism.hazard_count, 0u);
    CHECK_EQ(bypass.ctas.at(0).warps.at(0).threads.at(0).gpr[0], 2u);
    for (unsigned gap : {4u, 5u, 6u}) {
        const auto dst = run({schedule(nine, 6), schedule(select4, gap), write, stop}, opts);
        CHECK(!dst.fault);
        const auto& gpr = dst.ctas.at(0).warps.at(0).threads.at(0).gpr;
        CHECK_EQ(gpr[0], gap < 5 ? 9u : 0u);
        CHECK_EQ(gpr[4], gap < 5 ? 0u : 9u);
    }
}

TEST(gb202_indexed_rf_no_yield_boundary) {
    // RTX 5090, one warp. Replace the producer's W1EG with W4, W5 or W6
    // and remove all padding from the two indexed selector probes.
    constexpr Word128 old{0x0000002800047882, 0x000fca0000000000}; // UMOV UR4,40
    constexpr Word128 update{0x0000002c00047882, 0x000fc20000000000};
    constexpr Word128 read{0x0000000400327c78, 0x000fc20008000f00}; // MOV R50,R[UR4]
    auto mov32i = [](std::uint64_t reg, std::uint64_t value) {
        return Word128{(value << 32) | (reg << 16) | 0x7802, 0x000fca0000000f00};
    };
    for (unsigned gap : {4u, 5u, 6u}) {
        const auto opts = trace(HazardPolicy::kStale);
        const auto select = schedule(update, gap);
        const auto scalar = run({old, mov32i(40, 0x11111111), mov32i(44, 0x22222222),
                                 select, read, stop}, opts, 32);
        CHECK(!scalar.fault);
        CHECK_EQ(scalar.mechanism.hazard_count, gap == 4 ? 1u : 0u);
        for (const auto& t : scalar.ctas.at(0).warps.at(0).threads)
            CHECK_EQ(t.gpr[50], gap == 4 ? 0x11111111u : 0x22222222u);

        std::vector<Word128> words{old};
        for (unsigned r = 16; r <= 21; ++r) words.push_back(mov32i(r, 0x3f803f80));
        for (unsigned n = 0; n < 8; ++n)
            words.push_back(mov32i(40 + n, std::bit_cast<std::uint32_t>(10.f + n + (n >= 4 ? 6 : 0))));
        words.insert(words.end(), {select, hmma_indexed, stop});
        const auto matrix = run(words, opts, 32);
        CHECK(!matrix.fault);
        CHECK_EQ(matrix.mechanism.hazard_count, gap == 4 ? 1u : 0u);
        for (const auto& t : matrix.ctas.at(0).warps.at(0).threads)
            for (unsigned i = 0; i < 4; ++i) {
                CHECK_EQ(std::bit_cast<float>(t.gpr[40 + i]), (gap == 4 ? 26.f : 10.f) + i);
                CHECK_EQ(std::bit_cast<float>(t.gpr[44 + i]), (gap == 4 ? 20.f : 36.f) + i);
            }
    }
}

TEST(integer_mma_helper_returns) {
    constexpr Word128 upper{0x00000000ff0b7424, 0x000fc800078e00ff}; // IMAD.MOV.U32 R11,0
    constexpr Word128 ret{0xfffffff80ae47950, 0x000fea0003c3ffff}; // RET.REL.NODEC R10
    for (auto arch : {sm90, sm100}) check_edge(arch, upper, ret, 4);
    constexpr Word128 lower{0x000000ffff027224, 0x000fc800078e0000}; // IMAD.MOV.U32 R2,R0
    constexpr Word128 ret2{0xfffffff802947950, 0x000fea0003c3ffff};
    for (auto arch : {sm90, sm100}) check_edge(arch, lower, ret2, 4);
    for (auto arch : {sm90, sm100, sm120})
        check_edge(arch, {0x0000000800027202, 0x000fe20000000f00}, ret2, 4); // MOV R2,R8
    constexpr Word128 upper21{0x0000000000157802, 0x000fe20000000f00}; // MOV R21,0
    constexpr Word128 lower20{0x0000000000147802, 0x000fe20000000f00};
    constexpr Word128 ret20{0xfffffff814387950, 0x000fec0003c3ffff};
    check_edge(sm120, upper21, ret20, 4);
    check_edge(sm120, lower20, ret20, 5);
}

TEST(hopper_softmax_and_normalization_operands) {
    // libtorch_cuda: softmax_warp_forward and its masked specialization.
    constexpr Word128 upper{0x00000000ff117435, 0x000fe200000001ff}; // HFMA2.MMA R17,-RZ,RZ,0,0
    constexpr Word128 lower{0x00000000ff107435, 0x000fe200000001ff};
    constexpr Word128 relative{0xffffffe010107950, 0x000fea0003c3ffff}; // RET.REL.NODEC R16
    constexpr Word128 absolute{0x0000000010007950, 0x000fca0003e00000}; // RET.ABS.NODEC R16
    check_edge(sm90, upper, relative, 6);
    check_edge(sm90, lower, relative, 8);
    check_edge(sm90, upper, absolute, 8);
    // vectorized_layer_norm_kernel converts a uniform count at W2.
    check_edge(sm90, {0x0000840000047ab9, 0x000fe20000000800},  // ULDC UR4,c[0][0x210]
                     {0x00000004000a7c45, 0x000fc80008201400}, 2); // I2FP.F32.S32 R10,UR4
}

TEST(uniform_collectors_and_software_state) {
    constexpr Word128 balanced{0x0000000706027210, 0x000fe40007ffe0ff}; // IADD3 R2,R6,R7,RZ
    constexpr Word128 r2ur{0x00000000020472ca, 0x000fe400000e0000}; // R2UR UR4,R2
    constexpr Word128 r2ur_pred{0x00000000020472ca, 0x000fe40000000000}; // R2UR P0,UR4,R2
    constexpr Word128 shift{0x0000001504057899, 0x000fe400080006ff}; // USHF.L.U32 UR5,UR4,0x15,URZ
    constexpr Word128 movu{0x0000000400047c02, 0x000fe40008000f00}; // MOV R4,UR4
    constexpr Word128 redux{0x00000000020473c4, 0x000fe40000000000}; // REDUX UR4,R2
    constexpr Word128 load_tile{0x00000004000c79ee, 0x000e2200081c0000}; // LDTM.x8 R12,tmem[UR4]
    check_edge(sm100, r2ur, load_tile, 13);
    constexpr Word128 convert{0x0000000400007d06, 0x000e700008209400}; // I2F.RP R0,UR4
    check_edge(sm100, r2ur, convert, 13);
    for (auto arch : {sm90, sm100, sm120}) {
        check_edge(arch, balanced, r2ur, 2);  // no same-bank read bubble
        check_edge(arch, fadd, r2ur, 3);
        check_edge(arch, r2ur, shift, 13);
        check_edge(arch, r2ur, movu, arch == sm120 ? 13 : 15);
        check_edge(arch, r2ur_pred, p2r, 4);
        check_edge(arch, iadd3, redux, 4);
    }

    // SM100 software state: a req on the first consumer waits for *both*
    // the returned UR and UP predicate. BRA.U then consumes the latter.
    constexpr Word128 alloc{0x00000006000675e3, 0x000e240008000800};
    constexpr Word128 consume{0x00000006ff027e24, 0x001fe2000f8e00ff};
    constexpr Word128 branch_u{0x0000000100187547, 0x000fec000b800000};
    Fixture f(sm100);
    f.issue(alloc);
    f.issue(consume);
    f.issue(branch_u);
    CHECK_EQ(f.report().hazard_count, 0u);
    CHECK_EQ(f.report().issues.at(1).cycle, f.report().issues.at(0).completion);
}

TEST(dot_epilogue_dependencies) {
    constexpr Word128 elect{0x0000000000ff782f, 0x000fe40003800000}; // ELECT P0,URZ,PT
    constexpr Word128 test{0x00000010ff007c0c, 0x000fe20008702070}; // ISETP.EQ.U32.AND P0,PT,RZ,UR16,P0
    constexpr Word128 lea{0x0000000993937c11, 0x000fc600098f14ff}; // LEA.HI.X R147
    constexpr Word128 scaled{0x0000000499927825, 0x000fe200078e0092}; // IMAD.WIDE R146,R153,4,R146
    constexpr Word128 carry{0x00000011ff277e24, 0x000fe400080e06ff}; // IMAD.X R39,RZ,RZ,UR17,P0
    constexpr Word128 adjust{0x0000000219267825, 0x000fcc00078e0026}; // IMAD.WIDE R38,R25,2,R38
    constexpr Word128 unpack{0x00000008ff06723e, 0x080fe400020006ff}; // F2FP.F16.E4M3.UNPACK_B R6
    constexpr Word128 bf16{0x0000000600117304, 0x000fe20000102000}; // F2F.BF16.F16 R17,R6
    for (auto arch : {sm90, sm100}) {
        for (bool first : {false, true}) {
            for (unsigned distance : {1u, 2u, 6u}) {
                Fixture f(arch);
                f.issue(schedule(first ? elect : compare, distance));
                f.issue(first ? compare : elect);
                CHECK_EQ(f.report().hazard_count, unsigned(distance == 1));
                for (const auto& h : f.report().hazards) {
                    CHECK(h.kind == HazardKind::kWaw);
                    CHECK_EQ(h.ready, 2u);
                }
            }
        }
        check_edge(arch, elect, test, 4);
        check_edge(arch, elect, branch, 13);
        check_edge(arch, lea, scaled, 3);
        check_edge(arch, carry, adjust, 2);
        check_edge(arch, unpack, bf16, 4);
    }
}

TEST(tensor_descriptor_issue) {
    constexpr Word128 desc_lo{0x00000000020472ca, 0x000fe200000e0000}; // R2UR UR4,R2
    constexpr Word128 desc_hi{0x00000000020572ca, 0x000fe200000e0000}; // R2UR UR5,R2
    constexpr Word128 load128{0x00100004060c7981, 0x000ee2000c1e1d00};
    for (auto arch : {sm90, sm100, sm120}) {
        for (auto load : {ldg, load128}) {
            check_edge(arch, desc_lo, load, 15);
            check_edge(arch, desc_hi, load, 13);
        }
    }
    // Triton test_cat_nd: derive tensor-map addresses and elect one
    // issuing lane. A TMA descriptor consumes both UR6 and UR7.
    constexpr Word128 ur8{0x00000000000872ca, 0x000fd600000e0000};
    constexpr Word128 isetp{0x00000008ff007c0c, 0x000fe40008f22070};
    constexpr Word128 ur7{0x00000000050772ca, 0x000fe200000e0000};
    constexpr Word128 tiled{0x00000008060015b4, 0x0005e20008018000};
    for (auto arch : {sm90, sm100, sm120}) {
        check_edge(arch, ur8, isetp, 13);
        check_edge(arch, ur7, tiled, 13);
    }
    constexpr Word128 ur4{0x00000000000472ca, 0x000fe200000e0000};
    constexpr Word128 transfer{0x00000004ff027e24, 0x000fe2000f8e00ff};
    for (auto arch : {sm90, sm100}) check_edge(arch, ur4, transfer, 13);
    constexpr Word128 dims{0x00005680070777ac, 0x000ea20008000800}; // LDCU UR7,c[0][UR7+0x2b4]
    check_edge(sm100, ur7, dims, 14);
}

TEST(texture_and_sampler_pair_sources) {
    // texmode_independent loads UR4 from the texture and UR5 from the
    // sampler. Only GB202 TLD names a 32-bit C argument in the ISA.
    constexpr Word128 high_half{0x00000000020572ca, 0x000fe200000e0000}; // R2UR UR5,R2
    constexpr Word128 next_pair{0x00000000020672ca, 0x000fe200000e0000}; // R2UR UR6,R2
    constexpr Word128 hopper[]{
        {0x2000040604047f60, 0x000f6200099e0f06}, // TEX.LL
        {0x200004ff04047f63, 0x001f6c00081e0f06}, // TLD4.R
        {0x2000040804047f6c, 0x001f6c00081e0f06}, // TXD
        {0x2000040604047f66, 0x001f6c00099e2f06}, // TLD.LL.CL
    };
    constexpr Word128 blackwell[]{
        {0x28ff040604047f60, 0x00216200089e0f06},
        {0x20ff04ff04047f63, 0x00116c00081e0f06},
        {0x20ff040804047f6c, 0x00116c00081e0f06},
        {0x20ff040604047f66, 0x00116c00089e1f06},
    };
    for (auto arch : {sm90, sm100, sm120}) {
        for (unsigned i = 0; i < std::size(hopper); ++i) {
            const auto op = arch == sm90 ? hopper[i] : blackwell[i];
            for (auto writer : {high_half, next_pair}) {
                Fixture f(arch);
                f.issue(writer);
                f.issue(op);
                const bool consumes = writer.lo == high_half.lo && !(arch == sm120 && i == 3);
                CHECK_EQ(f.report().hazard_count, unsigned(consumes));
                if (consumes) CHECK_EQ(f.report().hazards.at(0).index, 5u);
            }
        }
    }
}

TEST(external_call_registers_are_per_lane) {
    constexpr Word128 call{0x0000000000007943, 0x011fea0003c00000}; // CALL.ABS.NOINC
    constexpr Word128 sample{0x0000000000067919, 0x000e240000002500}; // S2R R6, SR_CTAID.X
    for (auto arch : {sm90, sm100, sm120}) {
        const auto invoke = decode(arch, schedule(call, 1));
        for (auto policy : {HazardPolicy::kReport, HazardPolicy::kTrap}) {
            Fixture f(arch, trace(policy));
            f.issue(sample, 3);
            f.model.begin(f.warp, 0, 0, f.pc, 7, *invoke);
            CHECK(!f.model.issue(f.warp, 3));
            CHECK(!f.model.external_gprs(f.warp, 1, 3u << 4, 1u << 5));
            CHECK(!f.model.external_gprs(f.warp, 4, 15u << 4, 1u << 5)); // inactive
            const auto fault = f.model.external_gprs(f.warp, 2, 15u << 4, 1u << 5);
            CHECK_EQ(bool(fault), policy == HazardPolicy::kTrap);
            f.model.finish(f.warp, !fault);
            CHECK_EQ(f.report().hazard_count, 1u);
            const auto& h = f.report().hazards.at(0);
            CHECK_EQ(h.index, 6u);
            CHECK_EQ(h.mask, 2u);
        }
        // Both handlers write R5 on disjoint lanes. The fall-through
        // instruction must see both return values in stale mode.
        Fixture f(arch, trace(HazardPolicy::kStale));
        f.model.begin(f.warp, 0, 0, 0, 3, *invoke);
        CHECK(!f.model.issue(f.warp, 3));
        for (unsigned lane = 0; lane < 2; ++lane) {
            CHECK(!f.model.external_gprs(f.warp, 1u << lane, 3u << 4, 1u << 5));
            f.warp.threads[lane].gpr[5] = 24 + lane;
        }
        f.model.finish(f.warp, true);
        f.issue(nop);
        CHECK_EQ(f.warp.threads[0].gpr[5], 24u);
        CHECK_EQ(f.warp.threads[1].gpr[5], 25u);
    }
}

TEST(multicast_helper_tracks_transfers_per_lane) {
    constexpr Word128 call{0x0000000000007943, 0x011fea0003c00000}; // CALL.ABS.NOINC
    auto invoke = decode(sm120, schedule(call, 1));
    Fixture f(sm120, trace(HazardPolicy::kStale));
    auto& m = f.model;
    std::array<CtaState, 2> ctas;
    for (int i = 0; i < 2; ++i) {
        ctas[i].cta_id = i;
        ctas[i].shared.resize(32);
    }
    m.begin(f.warp, 0, 0, 0, 3, *invoke);
    CHECK(!m.issue(f.warp, 3));
    for (unsigned lane = 0; lane < 2; ++lane) {
        CHECK(!m.external_gprs(f.warp, 1u << lane, 0xffu << 4, 0));
        const std::array payload{0x7au + lane};
        for (auto& target : ctas) {
            auto& bar = target.mbarriers[lane * 8];
            bar = MbarrierState::from_init_word(0x1ffffe);
            bar.pending_tx = 4;
            CHECK(m.stage_bulk_copy(target, 16 + 4 * lane, payload, 4));
            CHECK(m.defer_mbarrier(target, 8 * lane, 1, 4));
        }
    }
    m.finish(f.warp, true);
    CHECK(f.report().issues.front().completion < 350);
    CHECK_EQ(f.report().cycles, 358u);
    // Each lane sent one command. Both CTA destinations observe the
    // payload and notification on the same clock for that command.
    for (unsigned tick = 349; tick <= 358; ++tick) {
        for (unsigned i = 0; i < 64 && m.current_cycle() < tick; ++i) {
            const auto step = m.current_cycle() < 310 ? 15u : 1u;
            f.issue(schedule(nop, step, 7, 7, 0, step == 15));
        }
        CHECK_EQ(m.current_cycle(), tick);
        for (auto& target : ctas) {
            m.advance_shared(target);
            for (unsigned lane = 0; lane < 2; ++lane) {
                const bool ready = tick >= 350 + lane * 8;
                CHECK_EQ(target.shared[16 + 4 * lane], ready ? 0x7au + lane : 0u);
                CHECK_EQ(target.mbarriers.at(lane * 8).phase, unsigned(ready));
            }
        }
    }
}

TEST(gradient_helper_pointer_dependencies) {
    constexpr Word128 pair{0x0000840000047ab9, 0x000fe20000000a00}; // ULDC.64 UR4,c[0][0x210]
    for (unsigned word : {4u, 5u}) {
        auto ur = std::uint64_t{word} << 32;
        check_edge(sm90, pair, {0x00000000ff047e24 | ur, 0x000fe2000f8e00ff}, 2); // IMAD.U32 URc
        check_edge(sm90, pair, {0x0000000000047c02 | ur, 0x000fe20008000f00}, 2); // MOV URb
    }
    for (auto target : {sm90, sm100}) {
        check_edge(target, {0x0000001800007802, 0x000fe20000000f00}, // MOV R0,0x18
                           {0x0100000000067b82, 0x0002e20000000a00}, 4); // LDC.64 R6,c[4][R0]
    }
    check_edge(sm120, {0x00000002000e7202, 0x000fe40000000f00}, // MOV R14,R2
                      {0x00c000000e007b82, 0x000ea20000000800}, 4); // LDC R0,c[3][R14]
}

TEST(mixed_precision_arithmetic_inputs) {
    constexpr Word128 rcp{0x0000000300027308, 0x000e620000001000}; // MUFU.RCP R2,R3
    for (auto arch : {sm90, sm100}) {
        check_edge(arch, {0x20000003ff037230, 0x004fc80000004100}, rcp, 4); // HADD2.F32 R3,-RZ,R3
        check_edge(arch, {0x0000771000007816, 0x000fc800000000ff}, // PRMT R0,R0,0x7710,RZ
                         {0x0000000000047312, 0x000f240000101c00}, 4); // I2F.F64.S16 R4,R0
        check_edge(arch, {0x0000000000007245, 0x004fc80000201400}, // I2FP.F32.S32 R0,R0
                         {0x3f23000000007902, 0x000e620000000000}, 4); // FCHK P0,R0,0.63671875
    }
    check_edge(sm90, {0x0000000300037245, 0x004fc80000201000}, rcp, 4); // I2FP.F32.U32 R3,R3
    check_edge(sm100, {0x0001000003037824, 0x004fc800078e00ff}, rcp, 4); // IMAD.U32 R3,R3,65536,RZ
    constexpr Word128 cast{0x0000000000067310, 0x000e240000201800}; // F2F.F64.F32 R6,R0
    check_edge(sm120, {0xbf23000000007421, 0x000fc80000000000}, cast, 4); // FADD R0,R0,imm
    for (auto arch : {sm90, sm100})
        check_edge(arch, {0x8000000a03000223, 0x001fc80000000000}, cast, 4); // @P0 FFMA R0
    for (auto arch : {sm90, sm100, sm120}) {
        check_edge(arch, {0x3fc907da00007820, 0x000fc80000400000}, cast, 4); // FMUL R0,R0,imm
        check_edge(arch, {0x3f00000002007820, 0x008fc80000400000}, // FMUL R0,R2,0.5
                         {0x0000000000097307, 0x000e24000020d000}, 4); // FRND.TRUNC R9,R0
    }
}

TEST(fp64_reduction_shuffle_and_shared_store) {
    // Upstream Triton test_reduce1d[1-sum-float64-32] and
    // test_reduce[1-sum-float64-shape52-1-False] on Hopper and B200.
    constexpr Word128 add{0x0000000002047229, 0x002fce0000000004}; // DADD R4,R2,R4
    for (auto arch : {sm90, sm100}) {
        check_edge(arch, add, {0x0d001f0004067f89, 0x000fe800000e0000}, 7); // SHFL.BFLY R6,R4
        check_edge(arch, add, {0x0d001f0005077f89, 0x000e6400000e0000}, 8); // SHFL.BFLY R7,R5
        check_edge(arch, add, {0x000000040b008988, 0x000fe20008000a04}, 7); // STS.64 [R11+UR4],R4
        check_edge(arch, add, {0x000000040f000388, 0x0003e20000000a00}, 7); // STS.64 [R15],R4
        check_edge(arch, add, {0x0000000804000388, 0x0003e20000000a00}, 8); // STS.64 [R4],R8
    }
}

TEST(vectorized_double_store_dependencies) {
    // ATen add_d on B200. Rb2 is a second tuple, independent of Rb.
    constexpr Word128 fused{0x000000061a127c2b, 0x000fce0008000012}; // DFMA R18,R26,UR6,R18
    constexpr Word128 split{0xf800800c1c10797f, 0x000fe2000f121804}; // STG.256 [R28],R12,R16
    constexpr Word128 first{0x000000061a0c7c2b, 0x000fce0008000012}; // Rd = R12
    constexpr Word128 address{0x000000061a1c7c2b, 0x000fce0008000012}; // Rd = R28
    check_edge(sm100, fused, split, 7);
    check_edge(sm100, first, split, 8);
    check_edge(sm100, address, split, 8);
    for (auto arch : {sm90, sm100})
        check_edge(arch, first, {0x0000000c18007986, 0x000fe8000c101d04}, 7); // STG.128 [R24],R12

    // The corresponding GB202 add_d claims SB0 on DFMA, then waits on STG.256.
    for (bool wait : {false, true}) {
        Fixture f(sm120);
        f.issue(schedule({0x00000006221a7c2b, 0x000e24000800001a}, 7, 0));
        f.issue(schedule({0xf80080140218797f, 0x001fe2000f121804}, 1, 7, 7, wait ? 1 : 0));
        CHECK_EQ(f.report().hazard_count, wait ? 0u : 2u);
    }
}

TEST(libdevice_double_and_divide_dependencies) {
    for (auto arch : {sm90, sm100}) {
        constexpr Word128 product{0x000000041a067c28, 0x000fe20008000000}; // DMUL R6,R26,UR4
        constexpr Word128 sum{0x3ff00000060e7429, 0x040fe40000000000}; // DADD R14,R6,1
        constexpr Word128 fused{0x000000040208722b, 0x004fce0000000006}; // DFMA R8,R2,R4,R6
        check_edge(arch, fused, {0x0000000800047310, 0x000e240000301000}, 6); // F2F.F32.F64 R4,R8
        check_edge(arch, fused, {0x000000080a007986, 0x000fe2000c101b04}, 7); // STG.64 [R10],R8
        check_edge(arch, fused, {0x0000000a08007986, 0x000fe2000c101b04}, 8); // STG.64 [R8],R10
        check_edge(arch, {0x0000000302057223, 0x000fe20000010003}, // FFMA.FTZ R5,R2,R3,R3
                         {0x0000000500030308, 0x000e240000000800}, 4); // @P0 MUFU.EX2 R3,R5
        check_edge(arch, product, {0x0000000600007311, 0x000e300000301100}, 6); // F2I.F64 R0,R6
        check_edge(arch, sum, {0x0000000f00097308, 0x000ea40000001800}, 6); // MUFU.RCP64H R9,R15
        check_edge(arch, sum, {0x0000000f00097308, 0x000ea40000001000}, 8); // MUFU.RCP R9,R15
        check_edge(arch, {0x0000000306007812, 0x021fe200078ec0ff}, // LOP3.LUT R0,R6,0x3,...
                         {0x0000000000067312, 0x000e220000201800}, 4); // I2F.F64.U32 R6,R0
    }
    check_edge(sm120, {0x00000004000d7c02, 0x000fc40008000f00}, // MOV R13,UR4
                      {0x0000000a0d007302, 0x000e240000000100}, 4); // FCHK P0,-R13,R10
}

TEST(gb202_fp64_uniform_capture_before_redirect_queue) {
    constexpr Word128 other{0x0000000010147229, 0x000fe40000000012}; // DADD R20,R16,R18
    constexpr Word128 set{0xfffffffff1067482, 0x000fde00083fafff}; // UMOV.64 UR6,imm
    struct Source { Word128 op; unsigned gpr; };
    constexpr Source cases[]{
        {{0x0000000606087e2b, 0x001e220008000008}, 6}, // DFMA R8,R6,R8,UR6
        {{0x8000000602067c2b, 0x001e220008000006}, 2}, // DFMA R6,R2,-UR6,R6
        {{0x8000000608027e29, 0x000e220008000200}, 8}, // DADD R2,|R8|,-UR6
        {{0x000000061a067c28, 0x000fe20008000000}, 26}, // DMUL R6,R26,UR6
        {{0x000000060c007e2a, 0x000fe2000bf2e200}, 12}, // DSETP.GEU.AND P1,PT,|R12|,UR6,PT
    };
    for (auto [op, gpr] : cases) {
        for (bool wait : {false, true}) {
            Fixture f;
            f.issue(schedule(other));
            f.issue(schedule(op, 1, 7, 0));
            f.issue(schedule(set));
            CHECK_EQ(f.report().hazard_count, 0u);
            const Word128 overwrite{0x0000000900007802ULL | (gpr << 16), 0x000fe40000000f00};
            f.issue(schedule(overwrite, 2, 7, 7, wait ? 1 : 0));
            CHECK_EQ(f.report().hazard_count, unsigned(!wait));
            for (const auto& h : f.report().hazards) {
                CHECK(h.kind == HazardKind::kWar && h.file == RegisterFile::kGpr);
                CHECK_EQ(h.index, gpr);
                CHECK_EQ(h.ready, f.report().issues.at(1).read_release);
            }
        }
    }
    struct LateRead final : IMechanismTiming {
        MechanismTiming timing(Architecture, const DecodedInstruction& inst,
                               MechanismTiming t) const override {
            if (inst.mnemonic == isa::Mnemonic::kDFMA) t.read_latency = 30;
            return t;
        }
    };
    auto options = trace();
    options.timing = std::make_shared<LateRead>();
    Fixture f(sm120, options);
    f.issue(schedule(cases[0].op));
    f.issue(schedule(set));
    CHECK_EQ(f.report().hazard_count, 2u);
    for (const auto& h : f.report().hazards) {
        CHECK(h.kind == HazardKind::kWar && h.file == RegisterFile::kUniform);
        CHECK_EQ(h.ready, 30u);
    }
}

TEST(surface_reduction_dependencies) {
    check_edge(sm100, {0x0000000000047886, 0x000fe200038e0100}, // VOTEU.ANY UR4,UPT,PT
                      {0x0000000400057d09, 0x000e620008000000}, 2); // POPC R5,UR4
    check_edge(sm100, {0xffffaf5a00047802, 0x000fe20000000f00}, // MOV R4,imm
                      {0x00000000040772cc, 0x000fe20000008000}, 4); // CREDUX.MIN UR7,R4
    check_edge(sm100, {0xffff4f5a00027802, 0x008fe20000000f00}, // MOV R2,imm
                      {0x00000000020972cc, 0x000fca0000000000}, 4); // CREDUX.MAX UR9,R2
}

TEST(cooperative_grid_dependencies) {
    constexpr Word128 field_lo{0x0000120000047ab9, 0x000fe20000000800}; // ULDC UR4,c[0][0x48]
    constexpr Word128 field_hi{0x0000110000057ab9, 0x000fe20000000800}; // ULDC UR5,c[0][0x44]
    constexpr Word128 copy_lo{0x00000004ff027e24, 0x000fe2000f8e00ff}; // IMAD.U32 R2,RZ,RZ,UR4
    constexpr Word128 copy_hi{0x0000000500037c02, 0x000fe20008000f00}; // MOV R3,UR5
    check_edge(sm90, field_lo, copy_lo, 2);
    // CUDA 13.1 and 13.4 istypep use ULDC UR5 followed two clocks
    // later by an IMAD.U32 that moves the static texture address.
    check_edge(sm90, {0x0000890000057ab9, 0x000fe20000000800},
                     {0x00000005ff067e24, 0x000fc4000f8e00ff}, 2);
    // A CUDA vprintf kernel calculates the linear thread index with
    // IMAD R17,R16,UR4,R17 two clocks after ULDC UR4,c[0][0].
    check_edge(sm90, {0x0000000000047ab9, 0x000fe40000000800},
                     {0x0000000410117c24, 0x000fc8000f8e0211}, 2);
    check_edge(sm90, field_hi, copy_hi, 3);
    constexpr Word128 vote{0x00000000000d7886, 0x000fe200038e0100}; // VOTEU.ANY UR13,UPT,PT
    constexpr Word128 flo{0x0000000d00067d00, 0x000e2a00080e0000}; // FLO.U32 R6,UR13
    for (auto arch : {sm90, sm100, sm120}) check_edge(arch, vote, flo, 2);
    constexpr Word128 index{0x00000000030472ca, 0x000fdc00000e0000}; // R2UR UR4,R3
    constexpr Word128 dims{0x00004b00040477ac, 0x000e620008000800}; // LDCU UR4,c[0][UR4+0x258]
    for (auto arch : {sm100, sm120}) check_edge(arch, index, dims, 14);
}

TEST(uniform_predicate_dependencies) {
    constexpr Word128 vote{0x0000000000ff7886, 0x010fd00000000100}; // VOTEU.ANY UP0,P0
    constexpr Word128 set{0x0000007f06007884, 0x000fca0008001000}; // UR2UP UPR,UR6,0x7f
    constexpr Word128 add{0x00000080080c0890, 0x000fe2000fffe0ff}; // @UP0 UIADD3 UR12,...
    constexpr Word128 store{0x0000000c040003b5, 0x0009e20008008000}; // @UP0 UTMASTG.2D
    constexpr Word128 branch_u{0x0000000100187547, 0x000fec000b800000}; // BRA UP0
    constexpr Word128 alloc{0x00000080000079c8, 0x000fe20008000200}; // USETMAXREG UP0,0x80
    constexpr Word128 compare_u{0x000000151400728c, 0x000fca000bf05270}; // UISETP.NE UP0,UR20,UR21
    constexpr Word128 exchange{0x0000000e101205b2, 0x000fca0008000100}; // @UP0 SYNCS.EXCH.64 UR18,[UR16],UR14
    for (auto arch : {sm90, sm100, sm120}) {
        check_edge(arch, vote, add, 5);
        check_edge(arch, vote, store, 5);
        check_edge(arch, vote, branch_u, 2);
        check_edge(arch, compare_u, exchange, arch == sm90 ? 11 : 6);
        check_edge(arch, vote, exchange, 5);
        check_edge(arch, set, exchange, 6);
        check_edge(arch, set, store, 11);
        check_edge(arch, set, branch_u, 9);
        for (const auto& [writer, gap] : {std::pair{vote, 7u}, std::pair{alloc, 8u}}) {
            for (unsigned distance : {gap - 1, gap}) {
                Fixture f(arch);
                f.issue(schedule(set, distance));
                f.issue(writer);
                CHECK_EQ(f.report().hazard_count, unsigned(distance < gap));
                for (const auto& h : f.report().hazards) {
                    CHECK(h.file == RegisterFile::kUniformPredicate);
                    CHECK(h.kind == HazardKind::kWaw);
                    CHECK_EQ(h.index, 0u);
                    CHECK_EQ(h.ready, gap);
                }
            }
        }
        for (unsigned distance : {1u, 7u, 8u}) {
            Fixture write(arch);
            write.issue(schedule(vote, distance));
            write.issue(alloc);
            CHECK_EQ(write.report().hazard_count, unsigned(arch != sm90 && distance < 8));
            for (const auto& h : write.report().hazards) {
                CHECK(h.kind == HazardKind::kWaw);
                CHECK_EQ(h.ready, 8u);
            }
        }
        Fixture f(arch);
        f.issue(schedule(alloc, 1));
        f.issue(store);
        CHECK_EQ(f.report().hazard_count, 0u);
    }
}

TEST(uniform_vote_overwrite) {
    constexpr Word128 vote{0x0000000000ff7886, 0x010fd00000000100}; // VOTEU.ANY UP0,P0
    constexpr Word128 set{0x0000007f06007884, 0x000fca0008001000}; // UR2UP UPR,UR6,0x7f
    constexpr Word128 add{0x00000080080c0890, 0x000fe2000fffe0ff}; // @UP0 UIADD3 UR12,...
    constexpr Word128 exchange{0x0000000e101205b2, 0x000fca0008000100}; // @UP0 SYNCS.EXCH.64
    for (auto arch : {sm90, sm100, sm120}) {
        const Word128 snapshot{arch == sm90 ? 0x000000ff3f127883ULL : 0x000000ffff127883ULL,
                               0x000fe20008000000}; // UP2UR UR18,UPR
        const Word128 init{arch == sm90 ? 0x00020004083f05b2ULL : 0x0002000408ff05b2ULL,
                           0x0082e20008000100}; // @UP0 SYNCS.EXCH.64 URZ,[UR8+0x200],UR4
        for (auto reader : {exchange, snapshot, add, init}) {
            for (auto writer : {vote, set}) {
                for (unsigned distance : {1u, 2u}) {
                    Fixture f(arch);
                    f.issue(schedule(reader, distance));
                    f.issue(writer);
                    const bool hold = reader.lo == exchange.lo || reader.lo == snapshot.lo;
                    const bool conflict = hold && writer.lo == vote.lo && distance == 1;
                    CHECK_EQ(f.report().hazard_count, unsigned(conflict));
                    for (const auto& h : f.report().hazards) {
                        CHECK(h.file == RegisterFile::kUniformPredicate);
                        CHECK(h.kind == HazardKind::kWar);
                        CHECK_EQ(h.index, 0u);
                        CHECK_EQ(h.ready, 2u);
                    }
                }
            }
        }
    }
}

TEST(late_collection_and_wide_multiply) {
    constexpr Word128 abs{0x00000009000b7213, 0x084fe40000000000}; // IABS R11,R9
    constexpr Word128 i2f{0x0000000b000a7306, 0x000e260000209400}; // I2F.RP R10,R11
    constexpr Word128 sum{0x0ffffffe0a067835, 0x001fc800078e0000}; // IADD R6,R10,0xffffffe
    constexpr Word128 f2i{0x0000000600077305, 0x000064000021f000}; // F2I.FTZ.U32.TRUNC.NTZ R7,R6
    constexpr Word128 logic{0x00000003000c7212, 0x000fe400078e600c}; // LOP3.LUT R12,R0,R3,R12,...
    constexpr Word128 popc{0x0000000c00097309, 0x000ea20000000000}; // POPC R9,R12
    constexpr Word128 select{0x000000050c097207, 0x000fc80004000000}; // SEL R9,R12,R5,!P0
    constexpr Word128 wide_i2f{0x0000000800107312, 0x000e300000309000}; // I2F.U64.RP R16,R8
    for (auto arch : {sm90, sm100, sm120}) check_edge(arch, abs, i2f, 4);
    for (auto arch : {sm90, sm100}) check_edge(arch, select, wide_i2f, 4);
    check_edge(sm120, sum, f2i, 4);
    for (auto arch : {sm90, sm100}) {
        check_edge(arch, {0x0ffffffe08067836, 0x001fc80000000000}, f2i, 4); // VIADD R6,R8,imm
        for (const unsigned sign : {0u, 1u})
            check_edge(arch, {0x0000000f0e0c7207, 0x001fc40004800000}, // SEL R12,R14,R15,!P1
                             {0x0000000c00047305, 0x000fe2000010f000ULL | (sign << 8)}, 4); // F2I.F16
    }
    check_edge(sm90, {0x0000000302057220, 0x000fc80000400000}, // FMUL R5,R2,R3
                     {0x0000000500027308, 0x000e240000001000}, 4); // MUFU.RCP R2,R5
    check_edge(sm120, {0x0000000aff007819, 0x000fc80000011600}, // SHF.R.U32.HI R0,RZ,10,R0
                      {0x0000000000087312, 0x000e240000101800}, 4); // I2F.F64.U16 R8,R0
    constexpr Word128 to_float{0x0000000200077312, 0x000e240000309000}; // I2F.U64.RP R7,R2
    check_edge(sm120, {0x00000000ff037431, 0x000fc800000001ff}, to_float, 4); // HFMA2 R3,-RZ,RZ,0
    check_edge(sm120, {0x00000000ff027431, 0x000fc800000001ff}, to_float, 5); // HFMA2 R2,-RZ,RZ,0
    check_edge(sm120, logic, popc, 4);
    constexpr Word128 parity{0x0000001fff027819, 0x000fc800000006ff}; // SHF.L.U32 R2,RZ,31,RZ
    constexpr Word128 try_wait{0x00000002030075a7, 0x000e6400080011ff}; // SYNCS.PHASECHK.TRYWAIT P0,[R3],R2
    constexpr Word128 lea{0x0000000405057211, 0x004fc800078ec0ff}; // LEA R5,R5,R4,0x18
    constexpr Word128 phase{0x00000002050075a7, 0x000ea400080211ff}; // SYNCS.PHASECHK.TRYWAIT P1,[R5],R2
    // CUDA 13.4 two-CTA exclusive allocation forms the cluster
    // address with PRMT. This bypass does not cover the amount.
    constexpr Word128 prmt{0x0000065407057816, 0x000fe20000000008}; // PRMT R5,R7,0x654,R8
    constexpr Word128 arrive{0x0000000c05ff79a7, 0x0001e200080004ff}; // [R5+URZ],R12
    constexpr Word128 amount{0x000000050cff79a7, 0x0001e200080004ff}; // [R12+URZ],R5
    check_edge(sm100, prmt, arrive, 4);
    check_edge(sm100, prmt, amount, 5);
    for (auto arch : {sm90, sm100, sm120}) {
        check_edge(arch, parity, try_wait, 4);
        check_edge(arch, lea, phase, 4);
    }
    constexpr Word128 wide_even{0x0000000706027225, 0x000fe400078e00ff}; // IMAD.WIDE R2,R6,R7,RZ
    constexpr Word128 wide_use{0x0000000702047225, 0x000fe400078e00ff}; // IMAD.WIDE R4,R2,R7,RZ
    constexpr Word128 high_use{0x0000000702047227, 0x000fe400078e00ff}; // IMAD.HI R4,R2,R7,RZ
    constexpr Word128 multiply_hi{0x0000000706027227, 0x000fe400078e00ff}; // IMAD.HI R2,R6,R7,RZ
    constexpr Word128 lea_high{0x0000000521217c11, 0x000fc400080f14ff}; // LEA.HI.X R33,R33,UR5,RZ,2,P0
    constexpr Word128 rc_high{0x0000000425207825, 0x040fe200078e0020}; // IMAD.WIDE R32,R37,4,R32
    for (auto arch : {sm90, sm100, sm120}) check_edge(arch, lea_high, rc_high, 3);
    // cuBLAS short_adjacent.csv.gz has both W2 and W3 paths to exactly
    // the high half of Rc. Verify that the lower half remains distinct.
    constexpr Word128 product{0x0000000520037224, 0x000fe400078e0203}; // IMAD R3,R32,R5,R3
    constexpr Word128 wide_rc2{0x0000000404027c25, 0x000fc8000f8e0002}; // IMAD.WIDE R2,R4,UR4,R2
    constexpr Word128 mov3{0x000000ff00037202, 0x000fc60000000f00}; // MOV R3,RZ
    constexpr Word128 mov2{0x000000ff00027202, 0x000fc60000000f00}; // MOV R2,RZ
    // The same FMA pipe enforces a two-cycle minimum even with W1.
    Fixture product_chain(sm120);
    product_chain.issue(schedule(product, 1));
    product_chain.issue(wide_rc2);
    CHECK_EQ(product_chain.report().issues.back().cycle, 2u);
    CHECK_EQ(product_chain.report().hazard_count, 0u);
    check_edge(sm120, mov3, wide_rc2, 3);
    check_edge(sm120, mov2, wide_rc2, 4);
    constexpr Word128 unpack{0x00000008ff0d723e, 0x001fc600020006ff}; // F2FP.F16.E4M3.UNPACK_B R13,R8
    constexpr Word128 convert{0x0000000d00367304, 0x000fe20000102000}; // F2F.BF16.F16 R54,R13
    for (auto arch : {sm90, sm100, sm120}) check_edge(arch, unpack, convert, 4);
    for (auto arch : {sm90, sm100}) {
        check_edge(arch, wide_even, iadd3_r, 2);
        check_edge(arch, wide_even, ffma_hi, 2);
        check_edge(arch, multiply_hi, iadd3_r, 3);
    }
    for (const auto gap : {3u, 4u, 9u}) {
        Fixture f;
        f.issue(schedule(multiply_hi, gap));
        f.issue(high_use);
        CHECK_EQ(f.report().issues.at(1).cycle, gap < 4 ? gap : 9u);
        CHECK_EQ(f.report().hazard_count, gap < 4 ? 1u : 0u);
    }
    for (auto arch : {sm100, sm120}) {
        Fixture f(arch);
        f.issue(schedule(wide_even, 1));
        f.issue(wide_use);
        CHECK_EQ(f.report().issues.at(1).cycle, 7u);
        CHECK_EQ(f.report().hazard_count, 0u);
    }
    constexpr Word128 address{0x0000000908067210, 0x000fe40007ffe0ff}; // IADD3 R6,R8,R9,RZ
    constexpr Word128 half{0x0000000908067230, 0x000fe40000000000}; // HADD2 R6,R8,R9
    constexpr Word128 sleep{0x000000060000735d, 0x000fe40003800000}; // NANOSLEEP R6
    constexpr Word128 umove{0x0000000100047882, 0x000fe40000000000}; // UMOV UR4,1
    constexpr Word128 uadd{0x0000000706047290, 0x000fe4000fffe0ff}; // UIADD3 UR4,UR6,UR7,URZ
    check_edge(sm120, half, mufu, 2);
    check_edge(sm120, umove, wait_ur, 2);
    check_edge(sm120, uadd, ldg, 4);
    for (auto consumer : {sleep, ldg}) {
        Fixture f;
        f.issue(schedule(address, 1));
        f.issue(consumer);
        CHECK_EQ(f.report().issues.at(1).cycle, 1u);
        CHECK_EQ(f.report().hazard_count, 0u);
    }
}

}  // namespace mechanism_test
