#pragma once

// Interpreter-level tests with assembler.assemble_flat words. These run
// without a CUDA installation and do not claim GPU differential coverage.
#include <semu/interpreter/interpreter.hpp>

#include <algorithm>
#include <array>
#include <stdexcept>

namespace semu::async_fixture {

constexpr auto sm90 = Architecture::kSm90;
constexpr auto sm100 = Architecture::kSm100;
constexpr auto sm120 = Architecture::kSm120;
using Bytes = std::vector<std::uint8_t>;
using Program = std::vector<Word128>;

inline constexpr Word128 tid{0x0000000000147919, 0x000fca0000002100}; // S2R R20, SR_TID.X
inline constexpr Word128 exchange{0x00000008060c75b2, 0x001e0a0008000100}; // SYNCS.EXCH.64 {UR12,UR13}, [UR6], {UR8,UR9}
inline constexpr Word128 expect_arrive{0x00000002ff0079a7, 0x001e0a0008000006}; // SYNCS.ARRIVE.TRANS64 {R0,R1}, [RZ+UR6], R2
inline constexpr Word128 lane0{0x000000001400780c, 0x000fca0003f02270}; // ISETP.EQ.AND P0, PT, R20, 0, PT
inline constexpr Word128 store0{0x00004008ff000388, 0x000fca0000000a00}; // @P0 STS.64 [RZ+64], {R8,R9}
inline constexpr Word128 load64{0x00004000ff087984, 0x000fca0000000a00}; // LDS.64 {R8,R9}, [RZ+64]
inline constexpr Word128 multicast{0x0000000a080073ba, 0x0003d80008000a0c}; // UBLKCP.S.G.MULTICAST [UR10], [UR8], UR12
inline constexpr Word128 load_tile{0x00000008100075b4, 0x0003d80008008000}; // UTMALDG.2D [UR8], [UR16]
inline constexpr Word128 workid{0x00000000040073ca, 0x000fd80008000000}; // UGETNEXTWORKID.SELFCAST [UR4],[UR5]
inline constexpr Word128 nop15{0x0000000000007918, 0x000fde0000000000}; // NOP, stall 15
inline constexpr Word128 exit_word{0x000000000000794d, 0x000fca0003800000}; // EXIT

inline Word128 u(std::uint64_t reg, std::uint32_t value) {
    return {0x7882 | reg << 16 | std::uint64_t{value} << 32, 0x000fca0000000000};
}

inline Word128 r(std::uint64_t reg, std::uint32_t value) {
    return {0x7802 | reg << 16 | std::uint64_t{value} << 32, 0x000fca0000000f00};
}

inline Word128 with(Word128 word, std::uint64_t bits) {
    word.hi |= bits;
    return word;
}

inline Program init(unsigned count, unsigned address = 0) {
    const auto n = 0x100000u - count;
    return {u(6, address), u(8, n << 1), u(9, n << 11), exchange};
}

inline void append(Program& p, std::initializer_list<Word128> words) {
    p.insert(p.end(), words.begin(), words.end());
}

inline Kernel kernel(Program p, Architecture arch) {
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
    return k;
}

inline InterpreterResult run(Program p, Architecture arch = sm120, unsigned lanes = 1,
                             Bytes* global = nullptr, bool mechanism = false,
                             RaceMode race = RaceMode::kOff, unsigned grid = 1,
                             unsigned cluster = 1, IMemoryFabric* fabric = nullptr) {
    auto k = kernel(std::move(p), arch);
    LaunchEnv env;
    env.block = {lanes, 1, 1};
    env.grid = {grid, 1, 1};
    env.cluster = {cluster, 1, 1};
    RunOptions opts;
    opts.memory.fabric = fabric;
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

inline const CtaState& ok(const InterpreterResult& result) {
    if (result.fault) throw std::runtime_error(result.fault->to_report());
    return result.ctas.at(0);
}

inline std::uint64_t word(const Bytes& bytes, unsigned off, unsigned width = 8) {
    std::uint64_t value = 0;
    for (unsigned i = 0; i < width; ++i) value |= std::uint64_t{bytes.at(off + i)} << (i * 8);
    return value;
}

inline void put(Bytes& bytes, unsigned off, std::uint32_t bits) {
    for (unsigned b = 0; b < 4; ++b)
        bytes.at(off + b) = static_cast<std::uint8_t>(bits >> (8 * b));
}

inline Bytes map2d(unsigned columns, unsigned rows, unsigned box_x, unsigned box_y) {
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

}  // namespace semu::async_fixture
