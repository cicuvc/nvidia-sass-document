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

}  // namespace

int main() { return semu_test::run_all("semu-memory-isa"); }
