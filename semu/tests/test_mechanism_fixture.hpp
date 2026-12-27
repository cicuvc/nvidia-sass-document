#pragma once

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

namespace mechanism_test {

using namespace semu;
inline constexpr auto sm90 = Architecture::kSm90;
inline constexpr auto sm100 = Architecture::kSm100;
inline constexpr auto sm120 = Architecture::kSm120;

// assembler.assemble_flat(op + ";[wr:7:{}:2:0]"). wr=0 for variable
// producers, wr=7 for the other words. Schedules can be varied below.
inline constexpr Word128 tid{0x0000000000027919, 0x000e240000002100}; // S2R R2, SR_TID.X
inline constexpr Word128 ctaid{0x0000000000027919, 0x000e240000002500}; // S2R R2, SR_CTAID.X
inline constexpr Word128 ldc{0x0000e000ff027b82, 0x000e240000000a00}; // LDC.64 {R2,R3}, c[0x0][0x380]
inline constexpr Word128 ldcu{0x00006b00ff0477ac, 0x000e240008000a00}; // LDCU.64 {UR4,UR5}, c[0x0][0x358]
inline constexpr Word128 mov{0x0000000200047202, 0x000fe40000000f00}; // MOV R4, R2
inline constexpr Word128 high{0x0000000300047202, 0x000fe40000000f00}; // MOV R4, R3
inline constexpr Word128 uniform{0x0000000500047c02, 0x000fe40008000f00}; // MOV R4, UR5
inline constexpr Word128 nine{0x0000000900027802, 0x000fe40000000f00}; // MOV R2, 9
inline constexpr Word128 guarded{0x0000000200040202, 0x000fe40000000f00}; // @P0 MOV R4, R2
inline constexpr Word128 guarded_nine{0x0000000900040802, 0x000fe40000000f00}; // @P0 MOV R4, 9
inline constexpr Word128 branch{0x0000000000040947, 0x000fe40003800000}; // @P0 BRA 16
inline constexpr Word128 compare{0x000000ff0200720c, 0x000fe40003f02270}; // ISETP.EQ.AND P0, PT, R2, RZ, PT
inline constexpr Word128 p2r{0x00000001ff047803, 0x000fe40000000000}; // P2R R4, PR, RZ, 0x1
inline constexpr Word128 p2r_other{0x00000002ff047803, 0x000fe40000000000}; // P2R R4, PR, RZ, 0x2
inline constexpr Word128 p2r_masked{0x00000005ff047203, 0x000fe40000000000}; // P2R R4, PR, RZ, R5
inline constexpr Word128 mufu{0x0000000600027308, 0x000e240000001000}; // MUFU.RCP R2,R6
inline constexpr Word128 mufu4{0x0000000600047308, 0x000e240000001000}; // MUFU.RCP R4,R6
inline constexpr Word128 iadd3{0x0000000806027210, 0x000fe40007ffe0ff}; // IADD3 R2, R6, R8, RZ
inline constexpr Word128 iadd3_r{0x0000000802047210, 0x000fe40007ffe0ff}; // IADD3 R4, R2, R8, RZ
inline constexpr Word128 iadd{0x0000000806027235, 0x000fe400078e0000}; // IADD R2, R6, R8
inline constexpr Word128 iadd_r{0x0000000802047235, 0x000fe400078e0000}; // IADD R4, R2, R8
inline constexpr Word128 fadd{0x0000000806027221, 0x000fe40000000000}; // FADD R2,R6,R8
inline constexpr Word128 fadd_r{0x0000000802047221, 0x000fe40000000000}; // FADD R4,R2,R8
inline constexpr Word128 halfadd{0x0000000806027230, 0x000fe40000000000}; // HADD2 R2, R6, R8
inline constexpr Word128 halfadd_r{0x0000000802047230, 0x000fe40000000000}; // HADD2 R4, R2, R8
inline constexpr Word128 dadd{0x0000000006027229, 0x000fe40000000008}; // DADD {R2,R3},{R6,R7},{R8,R9}
inline constexpr Word128 dadd_r{0x0000000002047229, 0x000fe40000000008}; // DADD {R4,R5},{R2,R3},{R8,R9}
inline constexpr Word128 wide{0x0000000806027225, 0x000fe400078e00ff}; // IMAD.WIDE.U32 {R2,R3}, R6, R8, RZ
inline constexpr Word128 imad{0x0000000806027224, 0x000fe400078e02ff}; // IMAD R2, R6, R8, RZ
inline constexpr Word128 imad_r{0x0000000802047224, 0x000fe400078e02ff}; // IMAD R4, R2, R8, RZ
inline constexpr Word128 ffma{0x0000000806027223, 0x000fe400000000ff}; // FFMA R2, R6, R8, RZ
inline constexpr Word128 ffma_r{0x0000000802047223, 0x000fe400000000ff}; // FFMA R4, R2, R8, RZ
inline constexpr Word128 ffma_hi{0x0000000803047223, 0x000fe400000000ff}; // FFMA R4, R3, R8, RZ
inline constexpr Word128 ldg{0x0000000406027981, 0x000e24000c1e1900}; // LDG.E R2,desc[{UR4,UR5}][{R6,R7}]
inline constexpr Word128 stg{0x0000000206007986, 0x000fe4000c101904}; // STG.E desc[{UR4,UR5}][{R6,R7}], R2
inline constexpr Word128 lds{0x00000000ff047984, 0x000e240000000800}; // LDS R4,[RZ]
inline constexpr Word128 copy{0x0000000006ff7fae, 0x000fe4000b9a00ff}; // LDGSTS.E [RZ],[{R6,R7}]
inline constexpr Word128 commit{0x00000000000079af, 0x000e240000000000}; // LDGDEPBAR
inline constexpr Word128 wait0{0x000080000000791a, 0x000fe40000000000}; // DEPBAR.LE SB0, 0
inline constexpr Word128 wait1{0x000080400000791a, 0x000fe40000000000}; // DEPBAR.LE SB0, 1
inline constexpr Word128 mixed{0x000080420000791a, 0x000fe40000000000}; // DEPBAR.LE SB0, 1, {1}
inline constexpr Word128 wait_ur{0x0000800400007d1a, 0x000fe40008000000}; // DEPBAR.LE SB0, UR4
inline constexpr Word128 wait_direct{0x000000010000791a, 0x000fe40000000000}; // DEPBAR {0}
inline constexpr Word128 wait_all{0x0000003f0000791a, 0x000fe40000000000}; // DEPBAR.ALL
inline constexpr Word128 wg_fence{0x00000000000079c5, 0x000fe40000000000}; // WARPGROUP.ARRIVE
inline constexpr Word128 wg_wait{0x00008000000079c5, 0x000fe40000010000}; // WARPGROUP.DEPBAR.LE gsb0,0
inline constexpr Word128 wg_keep{0x00008000000079c5, 0x000fe40000010100}; // WARPGROUP.DEPBAR.LE gsb0,1
inline constexpr Word128 gmma{0x00000000040479f0, 0x000fe4000c0008ff}; // HGMMA.64x8x16.F32 R4,gdesc[UR4],RZ,!UPT,gsb0
inline constexpr Word128 gmma16{0x00200000041879f0, 0x000fe4000c0008ff}; // HGMMA.64x16x16.F32 R24,gdesc[UR4],RZ,!UPT,gsb0
inline constexpr Word128 hmma{0x000000141004723c, 0x000fe400000418ff}; // HMMA.16816.F32.BF16 R4,R16,R20,RZ
inline constexpr Word128 hmma_indexed{0x0000001410047e79, 0x000fe40008041800}; // HMMA R[UR4],R16,R20,R[UR4],UPT
inline constexpr Word128 hmma_acc{0x000000141004723c, 0x000fe40000041804}; // HMMA.16816.F32.BF16 R4,R16,R20,R4
inline constexpr Word128 read7{0x0000000700027202, 0x000fe40000000f00}; // MOV R2,R7
inline constexpr Word128 read31{0x0000001f00027202, 0x000fe40000000f00}; // MOV R2,R31
inline constexpr Word128 ldtm2{0x00000004000279ee, 0x000e2400080c0000}; // LDTM.x2 {R2,R3}, tmem[UR4]
inline constexpr Word128 ldtm1{0x00000004000279ee, 0x000e240008040000}; // LDTM R2, tmem[UR4]
inline constexpr Word128 ldtm16{0x00000004001079ee, 0x000e240008240000}; // LDTM.x16 R16, tmem[UR4]
inline constexpr Word128 umma_a{0x00ff0a06040079ea, 0x000fca000b800008}; // UTCHMMA.1CTA tmem[UR4],...,idesc[UR11]
inline constexpr Word128 nop{0x0000000000007918, 0x000fe40000000000}; // NOP
inline constexpr Word128 stop{0x000000000000794d, 0x000fe40003800000}; // EXIT

inline Word128 schedule(Word128 w, unsigned stall = 2, unsigned wr = 7, unsigned rd = 7,
                        unsigned req = 0, bool yield = false) {
    w.hi &= ~(0x1ffffULL << 41);
    w.hi |= (std::uint64_t{stall} << 41) | (std::uint64_t{!yield} << 45) |
            (std::uint64_t{wr} << 46) | (std::uint64_t{rd} << 49) |
            (std::uint64_t{req} << 52);
    return w;
}

inline auto decode(Architecture target, Word128 word) {
    const auto decoded = Decoder::instance(target).decode(word);
    if (!decoded.is_unique())
        throw std::runtime_error("mechanism fixture decode error for word " +
                                 std::to_string(word.lo));
    return decoded.instruction().clone();
}

inline MechanismOptions trace(HazardPolicy policy = HazardPolicy::kReport) {
    MechanismOptions config;
    config.capture_issues = true;
    config.policy = policy;
    return config;
}

// Drive scheduling and hazard checks independently of the arithmetic handlers.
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

inline InterpreterResult run(std::vector<Word128> words, MechanismOptions config,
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

inline void check_edge(Architecture arch, Word128 producer, Word128 consumer, unsigned gap) {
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

}  // namespace mechanism_test
