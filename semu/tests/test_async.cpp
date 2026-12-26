// Interpreter-level tests with assembler.assemble_flat words. These run
// without a CUDA installation and do not claim GPU differential coverage.
#include <semu/interpreter/interpreter.hpp>

#include <algorithm>
#include <array>
#include <stdexcept>

#include "test_framework.hpp"

namespace {

using namespace semu;
constexpr auto sm90 = Architecture::kSm90;
constexpr auto sm100 = Architecture::kSm100;
constexpr auto sm120 = Architecture::kSm120;
using Bytes = std::vector<std::uint8_t>;
using Program = std::vector<Word128>;

constexpr Word128 tid{0x0000000000147919, 0x000fca0000002100}; // S2R R20, SR_TID.X
constexpr Word128 one_lane{0x000000051400780c, 0x000fca0003f02270}; // ISETP.EQ.AND P0, PT, R20, 5, PT
constexpr Word128 exchange{0x00000008060c75b2, 0x001e0a0008000100}; // SYNCS.EXCH.64 {UR12,UR13}, [UR6], {UR8,UR9}
constexpr Word128 cas{0x00000008060e73b2, 0x001e0a0008000200}; // SYNCS.CAS.64 {UR14,UR15}, [UR6], {UR8,UR9}, {UR10,UR11}
constexpr Word128 uload{0x00000000061079b2, 0x001e0a0008000000}; // SYNCS.LD.64 {UR16,UR17}, [UR6]
constexpr Word128 arrive{0x000000ffff0079a7, 0x001e0a0008100006}; // SYNCS.ARRIVE.TRANS64.A1T0 {R0,R1}, [RZ+UR6], RZ
constexpr Word128 expect_arrive{0x00000002ff0079a7, 0x001e0a0008000006}; // SYNCS.ARRIVE.TRANS64 {R0,R1}, [RZ+UR6], R2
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
constexpr Word128 lane0{0x000000001400780c, 0x000fca0003f02270}; // ISETP.EQ.AND P0, PT, R20, 0, PT
constexpr Word128 store0{0x00004008ff000388, 0x000fca0000000a00}; // @P0 STS.64 [RZ+64], {R8,R9}
constexpr Word128 arrive0{0x000000ffff0009a7, 0x000fca0008100006}; // @P0 SYNCS.ARRIVE.TRANS64.A1T0 {R0,R1}, [RZ+UR6], RZ
constexpr Word128 load64{0x00004000ff087984, 0x000fca0000000a00}; // LDS.64 {R8,R9}, [RZ+64]
constexpr Word128 copy_in{0x0000000a080073ba, 0x0003d8000800020c}; // UBLKCP.S.G [UR10], [UR8], UR12
constexpr Word128 copy_out{0x000000080a0073ba, 0x0003d8000800040c}; // UBLKCP.G.S [UR8], [UR10], UR12
constexpr Word128 multicast{0x0000000a080073ba, 0x0003d80008000a0c}; // UBLKCP.S.G.MULTICAST [UR10], [UR8], UR12
constexpr Word128 reduce{0x000000080a0073bb, 0x0003d8000800040c}; // UBLKRED.G.S.ADD.U32 [UR8], [UR10], UR12
constexpr Word128 float_add{0x000000080a0073bb, 0x0003d800080a040c}; // UBLKRED.G.S.ADD.F32.RN [UR8], [UR10], UR12
constexpr Word128 prefetch{0x00000000080073bc, 0x0003d8000800000c}; // UBLKPF.L2 [UR8], UR12
constexpr Word128 load_tile{0x00000008100075b4, 0x0003d80008008000}; // UTMALDG.2D [UR8], [UR16]
constexpr Word128 store_tile{0x00000008100073b5, 0x0003d80008008000}; // UTMASTG.2D [UR8], [UR16]
constexpr Word128 reduce_tile{0x00000008100073b6, 0x0003d80008008000}; // UTMAREDG.2D.ADD [UR8], [UR16]
constexpr Word128 commit{0x00000000000079b7, 0x0005ca0000000000}; // UTMACMDFLUSH
constexpr Word128 wait2{0x0000a0000000791a, 0x000fca0000000000}; // DEPBAR.LE SB2, 0
constexpr Word128 cp_async{0x0000000006ff7fae, 0x000fe4000b9a00ff}; // LDGSTS.E [RZ],[{R6,R7}]
constexpr Word128 cp_async90{0x0000000006ff7fae, 0x000fe4000b92087f}; // SM90, Ra=R6
constexpr Word128 nop15{0x0000000000007918, 0x000fde0000000000}; // NOP, stall 15
constexpr Word128 exit_word{0x000000000000794d, 0x000fca0003800000}; // EXIT

Word128 u(std::uint64_t reg, std::uint32_t value) {
    return {0x7882 | reg << 16 | std::uint64_t{value} << 32, 0x000fca0000000000};
}

Word128 r(std::uint64_t reg, std::uint32_t value) {
    return {0x7802 | reg << 16 | std::uint64_t{value} << 32, 0x000fca0000000f00};
}

Word128 with(Word128 word, std::uint64_t bits) {
    word.hi |= bits;
    return word;
}

Program init(unsigned count, unsigned address = 0) {
    const auto n = 0x100000u - count;
    return {u(6, address), u(8, n << 1), u(9, n << 11), exchange};
}

void append(Program& p, std::initializer_list<Word128> words) {
    p.insert(p.end(), words.begin(), words.end());
}

InterpreterResult run(Program p, Architecture arch = sm120, unsigned lanes = 1,
                      Bytes* global = nullptr, bool mechanism = false,
                      RaceMode race = RaceMode::kOff) {
    p.push_back(exit_word);
    Kernel k;
    k.architecture = arch;
    k.symbol_name = "async_test";
    k.text_size = p.size() * 16;
    for (const auto& word : p) {
        const auto decoded = Decoder::instance(arch).decode(word);
        if (!decoded.is_unique()) throw std::runtime_error("bad async word at " +
            std::to_string(k.predecoded.size()) + " in sm" + std::to_string(unsigned(arch)));
        auto& slot = k.predecoded.emplace_back();
        slot.pc = (k.predecoded.size() - 1) * 16;
        slot.lo = word.lo;
        slot.hi = word.hi;
        slot.unique = true;
        slot.inst = decoded.instruction().clone();
        slot.inst->pc = slot.pc;
    }
    LaunchEnv env;
    env.block = {lanes, 1, 1};
    RunOptions opts;
    opts.memory.global = global;
    opts.memory.shared_size = 1024;
    opts.model.race = race;
    if (mechanism) {
        opts.mode = ExecutionMode::kMechanism;
        opts.mechanism.policy = HazardPolicy::kStale;
        opts.mechanism.capture_issues = true;
    }
    return Interpreter::run_result(k, env, opts);
}

const CtaState& ok(const InterpreterResult& result) {
    if (result.fault) throw std::runtime_error(result.fault->to_report());
    return result.ctas.at(0);
}

std::uint64_t word(const Bytes& bytes, unsigned off, unsigned width = 8) {
    std::uint64_t value = 0;
    for (unsigned i = 0; i < width; ++i) value |= std::uint64_t{bytes.at(off + i)} << (i * 8);
    return value;
}

void put(Bytes& bytes, unsigned off, std::uint32_t bits) {
    for (unsigned b = 0; b < 4; ++b)
        bytes.at(off + b) = static_cast<std::uint8_t>(bits >> (8 * b));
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
    append(corrupt, {r(2, 64), complete, arrive});
    auto fault = run(corrupt).fault;
    CHECK(fault && fault->pc() == 6 * 16);
    fault = run({u(6, 4), arrive}).fault;
    CHECK(fault && fault->kind() == FaultKind::kAlignmentFault);
    fault = run({u(6, 1024), arrive}).fault;
    CHECK(fault && fault->kind() == FaultKind::kIllegalMemoryAccess);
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
            append(p, {poll, read});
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

Bytes map2d(unsigned columns, unsigned rows, unsigned box_x, unsigned box_y) {
    // Driver tensor descriptor at [0,128), source data at 128.
    Bytes data(128 + columns * rows * 4);
    put(data, 0, 128);
    put(data, 8, (2u << 7) | (1u << 4));  // u32, rank two
    put(data, 12, columns / 4);
    put(data, 32, columns - 1);
    put(data, 36, rows - 1);
    put(data, 52, (box_x - 1) << 24);
    put(data, 56, box_y - 1);
    put(data, 64, box_x * box_y * 4);
    for (unsigned i = 0; i < columns * rows; ++i) put(data, 128 + 4 * i, i + 1);
    return data;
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
}

}  // namespace

int main() { return semu_test::run_all("async"); }
