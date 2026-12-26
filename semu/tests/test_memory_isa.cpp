#include "warp_fixture.hpp"

#include <algorithm>
#include <numeric>

namespace {
using namespace semu;
using namespace semu_test;
using Bytes = std::vector<std::uint8_t>;

RunOptions memory(Bytes& input) {
    RunOptions options;
    options.memory.global = &input;
    options.memory.shared_size = 2048;
    return options;
}

TEST(cp_async_ignores_descriptor_and_zero_fills_false_source) {
    // ptxas cp.async.cg.shared.global [sm], [%p], 16, %ignore
    // LDGSTS.E.BYPASS.128 [R5], desc[UR4][R2.64], P0
    // Hopper decodes SZ_32_64_128=6, Blackwell decodes SIZE2=2.
    for (auto arch : targets) {
        const Word128 copy{0x2057fae, arch == Architecture::kSm90 ?
                          0x4fe80008101c44ULL : 0x8fe80008181804ULL};
        Bytes input(16);
        std::iota(input.begin(), input.end(), 1);
        LaunchEnv env;
        env.block = {3, 1, 1};
        WarpFixture f(arch, {copy, exit_word}, env, memory(input));
        auto& cta = f.engine.ctas().at(0);
        f.w.ur[4] = 0x11223344;
        f.w.ur[5] = 0x55667788;
        for (unsigned lane = 0; lane < 3; ++lane) {
            auto& t = f.w.threads[lane];
            t.gpr[5] = 16 * lane;
            t.pred[0] = lane != 1;
            // An invalid pointer must never be dereferenced on a false lane.
            t.gpr[2] = t.pred[0] ? 0u : 0xffffffffu;
        }
        std::fill_n(cta.shared.begin(), 49, 0xcc);
        f.step();
        CHECK(std::equal(input.begin(), input.end(), cta.shared.begin()));
        CHECK(std::equal(input.begin(), input.end(), cta.shared.begin() + 32));
        CHECK(std::all_of(cta.shared.begin() + 16, cta.shared.begin() + 32,
                          [](auto v) { return v == 0; }));
        CHECK(cta.shared[48] == 0xcc);
        CHECK(cta.async_open.committed_bytes == 48);
        CHECK(cta.async_open.copies.size() == 3);
    }
}

TEST(cp_async_uniform_shared_base) {
    // LDGSTS.E.64 [R5+UR4], [R6.64]
    const Word128 copy{0x6057dae, 0x5ca000b9a0404};
    Bytes data(8, 0x5a);
    WarpFixture f(Architecture::kSm120, {copy, exit_word}, {}, memory(data));
    f.w.ur[4] = 128;
    f.w.threads[0].gpr[5] = 16;
    f.step();
    const auto& shared = f.engine.ctas().at(0).shared;
    CHECK(shared[16] == 0);
    CHECK(shared[143] == 0);
    CHECK(std::equal(data.begin(), data.end(), shared.begin() + 144));
    CHECK(shared[152] == 0);
}


TEST(half_and_bfloat_atomic_fields_round_independently) {
    // probe_redg_reds.py: 16-bit min skips a qNaN. Signed-zero ties
    // and a 2-byte reduction cannot alter the adjacent half.
    Bytes bytes(16);
    MemValue before{0x49004900, 0x00008000, 0x40004000, 0x3c003c00};
    MemValue input{0x7e004000, 0x80000000, 0x42003c00, 0x38004200};
    MemValue old{}, result{};
    CHECK(MemoryService::sts(bytes, 0, 0, {16}, before).ok());
    CHECK(MemoryService::atomic_shared(bytes, 0, 16, {AtomicOp::kMin, AtomicFormat::kF16},
                                       input, old).ok());
    CHECK(old == before);
    CHECK(MemoryService::lds(bytes, 0, 0, {16}, result).ok());
    CHECK(result[0] == 0x49004000 && result[1] == 0x80008000);
    CHECK(result[2] == 0x40003c00 && result[3] == 0x38003c00);
    CHECK(MemoryService::atomic_shared(bytes, 2, 2, {AtomicOp::kAdd, AtomicFormat::kF16},
                                       {0x4000}, old).ok());
    CHECK(old[0] == 0x4900);
    CHECK(MemoryService::lds(bytes, 0, 0, {4}, result).ok());
    CHECK(result[0] == 0x4a004000);
    CHECK(MemoryService::sts(bytes, 8, 0, {4}, {0x3f804000}).ok());
    CHECK(MemoryService::atomic_shared(bytes, 8, 4, {AtomicOp::kAdd, AtomicFormat::kBF16},
                                       {0x3f803f80}, old).ok());
    CHECK(MemoryService::lds(bytes, 8, 0, {4}, result).ok());
    CHECK(result[0] == 0x40004040);
}

TEST(float_atomic_ftz_and_double_precision) {
    Bytes bytes(16);
    MemValue old{};
    const AtomicOperation add{AtomicOp::kAdd, AtomicFormat::kF32};
    CHECK(MemoryService::atomic_shared(bytes, 0, 4, add, {1}, old).ok());
    CHECK(bytes[0] == 1);
    CHECK(MemoryService::atomic_shared(bytes, 0, 4,
        {AtomicOp::kAdd, AtomicFormat::kF32, true}, {1}, old).ok());
    CHECK(old[0] == 1 && bytes[0] == 0);
    CHECK(MemoryService::sts(bytes, 0, 0, {8}, {0, 0x3ff00000}).ok());
    CHECK(MemoryService::atomic_shared(bytes, 0, 8, {AtomicOp::kAdd, AtomicFormat::kF64},
                                       {0, 0x3cb00000}, old).ok());  // 1 + 2^-52
    CHECK(old[0] == 0 && old[1] == 0x3ff00000);
    CHECK(MemoryService::lds(bytes, 0, 0, {8}, old).ok());
    CHECK(old[0] == 1 && old[1] == 0x3ff00000);
    const auto snapshot = bytes;
    CHECK(MemoryService::atomic_shared(bytes, 0, 4, {AtomicOp::kMin, AtomicFormat::kF32},
                                       {0}, old).failed());
    CHECK(MemoryService::atom_shared(bytes, 0, 16, AtomicOp::kCas, {9}, old).failed());
    CHECK(bytes == snapshot);
}

TEST(sass_compare_exchange_128_all_words) {
    const Word128 cas{0x8021073a9, 0xfca00001ee90c};   // ATOMG.E.CAS.128 R16,[R2],R8,R12
    const Word128 exch{0x8021073a8, 0xfca00041ee900};  // ATOMG.E.EXCH.128 R16,[R2],R8
    Bytes bytes(16);
    CHECK(MemoryService::sts(bytes, 0, 0, {16}, {1, 2, 3, 4}).ok());
    WarpFixture f(Architecture::kSm120, {cas, cas, exch, exit_word}, {}, memory(bytes));
    auto& r = f.w.threads[0].gpr;
    for (unsigned i = 0; i < 4; ++i) {
        r[8 + i] = i + 1;
        r[12 + i] = 42 + i;
    }
    r[11] = 0;
    f.step();
    CHECK(r[16] == 1 && r[19] == 4 && bytes[12] == 4);
    r[11] = 4;
    f.step();
    CHECK(r[16] == 1 && r[19] == 4 && bytes[12] == 45);
    f.step();
    CHECK(r[16] == 42 && r[19] == 45 && bytes[12] == 4);
}

TEST(sass_redg_packed_eight_and_f32) {
    const Word128 half{0x8020079a6, 0xfca000010e500}; // REDG.E.ADD.F16x8.RN [R2], R8
    const Word128 single{0x7020079a6, 0xfca000010f900}; // REDG.E.ADD.F32.RN [R2], R7
    Bytes bytes(32);
    WarpFixture f(Architecture::kSm120, {half, single, exit_word},
                  {{1,1,1}, {32,1,1}}, memory(bytes));
    for (auto& lane : f.w.threads) {
        for (unsigned i = 8; i < 12; ++i) lane.gpr[i] = 0x3c003c00;
        lane.gpr[7] = 0x3fc00000;  // 1.5
    }
    f.step();
    for (auto& lane : f.w.threads) lane.gpr[2] = 16;
    f.step();
    MemValue result{};
    CHECK(MemoryService::lds(bytes, 0, 0, {16}, result).ok());
    for (auto word : result) CHECK(word == 0x50005000); // 32 in every half
    CHECK(MemoryService::lds(bytes, 16, 0, {4}, result).ok());
    CHECK(result[0] == 0x42400000); // 48
}

}  // namespace

int main() { return semu_test::run_all("semu-memory-isa"); }
