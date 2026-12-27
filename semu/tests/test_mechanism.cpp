// Hermetic mechanism tests. Real assembler words, including the control
// field, go through the same target-specific decoder as loaded cubins.
#include <semu/interpreter/interpreter.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <numeric>
#include <stdexcept>
#include <utility>

#include "test_framework.hpp"

namespace {

using namespace semu;
constexpr auto sm90 = Architecture::kSm90;
constexpr auto sm100 = Architecture::kSm100;
constexpr auto sm120 = Architecture::kSm120;

// assembler.assemble_flat(op + ";[wr:7:{}:2:0]"). wr=0 for variable
// producers, wr=7 for the other words. Schedules can be varied below.
constexpr Word128 tid{0x0000000000027919, 0x000e240000002100}; // S2R R2, SR_TID.X
constexpr Word128 ctaid{0x0000000000027919, 0x000e240000002500}; // S2R R2, SR_CTAID.X
constexpr Word128 ldc{0x0000e000ff027b82, 0x000e240000000a00}; // LDC.64 {R2,R3}, c[0x0][0x380]
constexpr Word128 ldcu{0x00006b00ff0477ac, 0x000e240008000a00}; // LDCU.64 {UR4,UR5}, c[0x0][0x358]
constexpr Word128 mov{0x0000000200047202, 0x000fe40000000f00}; // MOV R4, R2
constexpr Word128 high{0x0000000300047202, 0x000fe40000000f00}; // MOV R4, R3
constexpr Word128 uniform{0x0000000500047c02, 0x000fe40008000f00}; // MOV R4, UR5
constexpr Word128 nine{0x0000000900027802, 0x000fe40000000f00}; // MOV R2, 9
constexpr Word128 guarded{0x0000000200040202, 0x000fe40000000f00}; // @P0 MOV R4, R2
constexpr Word128 guarded_nine{0x0000000900040802, 0x000fe40000000f00}; // @P0 MOV R4, 9
constexpr Word128 branch{0x0000000000040947, 0x000fe40003800000}; // @P0 BRA 16
constexpr Word128 compare{0x000000ff0200720c, 0x000fe40003f02270}; // ISETP.EQ.AND P0, PT, R2, RZ, PT
constexpr Word128 p2r{0x00000001ff047803, 0x000fe40000000000}; // P2R R4, PR, RZ, 0x1
constexpr Word128 p2r_other{0x00000002ff047803, 0x000fe40000000000}; // P2R R4, PR, RZ, 0x2
constexpr Word128 p2r_masked{0x00000005ff047203, 0x000fe40000000000}; // P2R R4, PR, RZ, R5
constexpr Word128 mufu{0x0000000600027308, 0x000e240000001000}; // MUFU.RCP R2,R6
constexpr Word128 mufu4{0x0000000600047308, 0x000e240000001000}; // MUFU.RCP R4,R6
constexpr Word128 iadd3{0x0000000806027210, 0x000fe40007ffe0ff}; // IADD3 R2, R6, R8, RZ
constexpr Word128 iadd3_r{0x0000000802047210, 0x000fe40007ffe0ff}; // IADD3 R4, R2, R8, RZ
constexpr Word128 iadd{0x0000000806027235, 0x000fe400078e0000}; // IADD R2, R6, R8
constexpr Word128 iadd_r{0x0000000802047235, 0x000fe400078e0000}; // IADD R4, R2, R8
constexpr Word128 fadd{0x0000000806027221, 0x000fe40000000000}; // FADD R2,R6,R8
constexpr Word128 fadd_r{0x0000000802047221, 0x000fe40000000000}; // FADD R4,R2,R8
constexpr Word128 halfadd{0x0000000806027230, 0x000fe40000000000}; // HADD2 R2, R6, R8
constexpr Word128 halfadd_r{0x0000000802047230, 0x000fe40000000000}; // HADD2 R4, R2, R8
constexpr Word128 dadd{0x0000000006027229, 0x000fe40000000008}; // DADD {R2,R3},{R6,R7},{R8,R9}
constexpr Word128 dadd_r{0x0000000002047229, 0x000fe40000000008}; // DADD {R4,R5},{R2,R3},{R8,R9}
constexpr Word128 wide{0x0000000806027225, 0x000fe400078e00ff}; // IMAD.WIDE.U32 {R2,R3}, R6, R8, RZ
constexpr Word128 imad{0x0000000806027224, 0x000fe400078e02ff}; // IMAD R2, R6, R8, RZ
constexpr Word128 imad_r{0x0000000802047224, 0x000fe400078e02ff}; // IMAD R4, R2, R8, RZ
constexpr Word128 ffma{0x0000000806027223, 0x000fe400000000ff}; // FFMA R2, R6, R8, RZ
constexpr Word128 ffma_r{0x0000000802047223, 0x000fe400000000ff}; // FFMA R4, R2, R8, RZ
constexpr Word128 ffma_hi{0x0000000803047223, 0x000fe400000000ff}; // FFMA R4, R3, R8, RZ
constexpr Word128 ldg{0x0000000406027981, 0x000e24000c1e1900}; // LDG.E R2,desc[{UR4,UR5}][{R6,R7}]
constexpr Word128 stg{0x0000000206007986, 0x000fe4000c101904}; // STG.E desc[{UR4,UR5}][{R6,R7}], R2
constexpr Word128 lds{0x00000000ff047984, 0x000e240000000800}; // LDS R4,[RZ]
constexpr Word128 copy{0x0000000006ff7fae, 0x000fe4000b9a00ff}; // LDGSTS.E [RZ],[{R6,R7}]
constexpr Word128 commit{0x00000000000079af, 0x000e240000000000}; // LDGDEPBAR
constexpr Word128 wait0{0x000080000000791a, 0x000fe40000000000}; // DEPBAR.LE SB0, 0
constexpr Word128 wait1{0x000080400000791a, 0x000fe40000000000}; // DEPBAR.LE SB0, 1
constexpr Word128 mixed{0x000080420000791a, 0x000fe40000000000}; // DEPBAR.LE SB0, 1, {1}
constexpr Word128 wait_ur{0x0000800400007d1a, 0x000fe40008000000}; // DEPBAR.LE SB0, UR4
constexpr Word128 wait_direct{0x000000010000791a, 0x000fe40000000000}; // DEPBAR {0}
constexpr Word128 wait_all{0x0000003f0000791a, 0x000fe40000000000}; // DEPBAR.ALL
constexpr Word128 wg_fence{0x00000000000079c5, 0x000fe40000000000}; // WARPGROUP.ARRIVE
constexpr Word128 wg_wait{0x00008000000079c5, 0x000fe40000010000}; // WARPGROUP.DEPBAR.LE gsb0,0
constexpr Word128 wg_keep{0x00008000000079c5, 0x000fe40000010100}; // WARPGROUP.DEPBAR.LE gsb0,1
constexpr Word128 gmma{0x00000000040479f0, 0x000fe4000c0008ff}; // HGMMA.64x8x16.F32 R4,gdesc[UR4],RZ,!UPT,gsb0
constexpr Word128 gmma16{0x00200000041879f0, 0x000fe4000c0008ff}; // HGMMA.64x16x16.F32 R24,gdesc[UR4],RZ,!UPT,gsb0
constexpr Word128 hmma{0x000000141004723c, 0x000fe400000418ff}; // HMMA.16816.F32.BF16 R4,R16,R20,RZ
constexpr Word128 hmma_indexed{0x0000001410047e79, 0x000fe40008041800}; // HMMA R[UR4],R16,R20,R[UR4],UPT
constexpr Word128 hmma_acc{0x000000141004723c, 0x000fe40000041804}; // HMMA.16816.F32.BF16 R4,R16,R20,R4
constexpr Word128 read7{0x0000000700027202, 0x000fe40000000f00}; // MOV R2,R7
constexpr Word128 read31{0x0000001f00027202, 0x000fe40000000f00}; // MOV R2,R31
constexpr Word128 ldtm2{0x00000004000279ee, 0x000e2400080c0000}; // LDTM.x2 {R2,R3}, tmem[UR4]
constexpr Word128 ldtm1{0x00000004000279ee, 0x000e240008040000}; // LDTM R2, tmem[UR4]
constexpr Word128 ldtm16{0x00000004001079ee, 0x000e240008240000}; // LDTM.x16 R16, tmem[UR4]
constexpr Word128 umma_a{0x00ff0a06040079ea, 0x000fca000b800008}; // UTCHMMA.1CTA tmem[UR4],...,idesc[UR11]
constexpr Word128 nop{0x0000000000007918, 0x000fe40000000000}; // NOP
constexpr Word128 stop{0x000000000000794d, 0x000fe40003800000}; // EXIT

Word128 schedule(Word128 w, unsigned stall = 2, unsigned wr = 7, unsigned rd = 7,
                 unsigned req = 0, bool yield = false) {
    w.hi &= ~(0x1ffffULL << 41);
    w.hi |= (std::uint64_t{stall} << 41) | (std::uint64_t{!yield} << 45) |
            (std::uint64_t{wr} << 46) | (std::uint64_t{rd} << 49) |
            (std::uint64_t{req} << 52);
    return w;
}

auto decode(Architecture target, Word128 word) {
    const auto decoded = Decoder::instance(target).decode(word);
    if (!decoded.is_unique())
        throw std::runtime_error("mechanism fixture decode error for word " +
                                 std::to_string(word.lo));
    return decoded.instruction().clone();
}

MechanismOptions trace(HazardPolicy policy = HazardPolicy::kReport) {
    MechanismOptions config;
    config.capture_issues = true;
    config.policy = policy;
    return config;
}

// Drive scheduling and hazard checks independently of the arithmetic handlers.
// The parent test suite also checks the integrated interpreter below.
struct Fixture {
    Architecture arch;
    Mechanism model;
    WarpState warp;
    std::uint64_t pc = 0;

    explicit Fixture(Architecture target = sm120, MechanismOptions opts = trace())
        : arch(target), model(target, opts) {}

    void issue(Word128 word, std::uint32_t mask = 0xffffffffu) {
        auto inst = decode(arch, word);
        inst->pc = pc;
        const auto time = model.ready_cycle(warp, 0, 0, *inst);
        model.begin(warp, 0, 0, pc, 0xffffffffu, *inst);
        CHECK_EQ(model.current_cycle(), time);
        if (auto fault = model.issue(warp, mask)) throw std::runtime_error(fault->to_report());
        model.finish(warp, true);
        pc += 16;
    }
    const auto& report() const { return model.report(); }
};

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

InterpreterResult run(std::vector<Word128> words, MechanismOptions config,
                      unsigned lanes = 1, MemoryConfig memory = {},
                      Architecture target = sm120, unsigned limit = 1000000) {
    Kernel k;
    k.architecture = target;
    k.symbol_name = "mechanism";
    for (const auto& word : words) {
        auto& slot = k.predecoded.emplace_back();
        slot.pc = (k.predecoded.size() - 1) * 16;
        slot.lo = word.lo;
        slot.hi = word.hi;
        slot.unique = true;
        slot.inst = decode(target, word);
        slot.inst->pc = slot.pc;
    }
    k.text_size = 16 * k.predecoded.size();
    RunOptions opts;
    opts.mode = ExecutionMode::kMechanism;
    opts.memory = memory;
    opts.mechanism = config;
    opts.instruction_limit = limit;
    LaunchEnv env;
    env.block = {lanes, 1, 1};
    return Interpreter::run_result(k, env, opts);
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
                    const auto publish = [&] {
                        p.insert(p.end(), {schedule(nine, 5), stg, stop});
                    };
                    if (reverse) {
                        p.push_back(relinquish);
                        publish();
                    }
                    p.insert(p.end(), {schedule(ldg, 5, 0), body, check, retry, stop});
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

void check_edge(Architecture arch, Word128 producer, Word128 consumer, unsigned gap) {
    for (const auto distance : {gap - 1, gap}) {
        Fixture f(arch);
        const auto first = distance > 15 ? 13u : distance;
        f.issue(schedule(producer, first, 7, 7, 0, first >= 12));
        if (distance > first) f.issue(schedule(nop, distance - first, 7, 7, 0, true));
        f.issue(consumer);
        CHECK_EQ(f.report().issues.back().cycle, distance);
        CHECK_EQ(f.report().hazard_count != 0, distance < gap);
        for (const auto& h : f.report().hazards) {
            CHECK(h.kind == HazardKind::kRaw);
            CHECK_EQ(h.ready, gap);
        }
    }
}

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

TEST(warp_sync_members_feed_match) {
    // ptxas uses MATCH to partition a warp by bar.warp.sync masks.
    for (auto arch : {sm90, sm100, sm120})
        check_edge(arch, {0xffff000006067807, 0x000fe40004000000}, // SEL R6,R6,0xffff0000,!P0
                         {0x00000000060973a1, 0x000e7000000e8000}, 4); // MATCH.ANY R9,R6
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

TEST(integer_mma_helper_returns) {
    constexpr Word128 upper{0x00000000ff0b7424, 0x000fc800078e00ff}; // IMAD.MOV.U32 R11,0
    constexpr Word128 ret{0xfffffff80ae47950, 0x000fea0003c3ffff}; // RET.REL.NODEC R10
    for (auto arch : {sm90, sm100}) check_edge(arch, upper, ret, 4);
    constexpr Word128 lower{0x000000ffff027224, 0x000fc800078e0000}; // IMAD.MOV.U32 R2,R0
    constexpr Word128 ret2{0xfffffff802947950, 0x000fea0003c3ffff};
    check_edge(sm100, lower, ret2, 4);
    constexpr Word128 upper21{0x0000000000157802, 0x000fe20000000f00}; // MOV R21,0
    constexpr Word128 lower20{0x0000000000147802, 0x000fe20000000f00};
    constexpr Word128 ret20{0xfffffff814387950, 0x000fec0003c3ffff};
    check_edge(sm120, upper21, ret20, 4);
    check_edge(sm120, lower20, ret20, 5);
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
    check_edge(sm90, field_lo, copy_lo, 3);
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
    for (auto arch : {sm90, sm100, sm120}) {
        check_edge(arch, vote, add, 5);
        check_edge(arch, vote, store, 5);
        check_edge(arch, vote, branch_u, 2);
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
        Fixture f(arch);
        f.issue(schedule(alloc, 1));
        f.issue(store);
        CHECK_EQ(f.report().hazard_count, 0u);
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

}  // namespace

int main() { return semu_test::run_all("mechanism"); }
