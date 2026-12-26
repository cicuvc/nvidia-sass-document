#include <stdexcept>
#include <vector>

#include "../src/interpreter/common/integer.hpp"
#include "test_framework.hpp"

namespace {
using namespace semu;

struct Probe {
    WarpState warp;
    MemoryService memory{std::vector<std::uint8_t>{}};

    void run(Word128 word) {
        const auto result = Decoder::instance(Architecture::kSm100).decode(word);
        if (!result.is_unique()) throw std::runtime_error("ambiguous VIADDMNMX fixture");
        const auto& inst = result.instruction();
        CHECK(interpreter_handles(inst));
        CHECK(execute_vector_int(warp, 0x80000002u, inst, memory).ok());
    }
};

TEST(jump_table_index) {
    Probe p;
    // nvcc sm_100a tests/tcgen05_ws_behavior.cu, mode=7.
    // VIADDMNMX.U32 R8, R16, R17, 0x2, PT must select slot 1.
    for (unsigned t = 0; t < 32; ++t) {
        auto& r = p.warp.threads[t].gpr;
        r[16] = t == 31 ? 7u : 5u;
        r[17] = static_cast<unsigned>(-6);
    }
    p.run({0x0000000210087446ULL, 0x000fca0003800011ULL});
    CHECK_EQ(p.warp.threads[31].gpr[8], 1u);
    CHECK_EQ(p.warp.threads[1].gpr[8], 2u);
    CHECK_EQ(p.warp.threads[0].gpr[8], 0u);
}

TEST(wrapped_sum_is_compared_in_element_format) {
    Probe p;
    auto& lo = p.warp.threads[1];
    auto& hi = p.warp.threads[31];
    lo.pred[0] = true;
    hi.pred[0] = false;
    for (auto* lane : {&lo, &hi}) {
        auto& r = lane->gpr;
        r[16] = 0x7fffffff;
        r[17] = 0x00010001;
        r[18] = 0x00100010;
    }
    p.run({0x0000001110087246ULL, 0x000fca0000000212ULL}); // U16x2
    CHECK_EQ(lo.gpr[8], 0x00100000u);
    CHECK_EQ(hi.gpr[8], 0x80000010u);
    p.run({0x0000001110087246ULL, 0x000fca0000000312ULL}); // S16x2
    CHECK_EQ(lo.gpr[8], 0x80000000u);
    CHECK_EQ(hi.gpr[8], 0x00100010u);
    p.run({0x0000001110087246ULL, 0x000fca0007800112ULL}); // S32 max
    CHECK_EQ(hi.gpr[8], 0x00100010u);
    p.warp.ur[6] = 1;
    lo.gpr[16] = 0x80000000;
    hi.gpr[16] = 0;
    hi.gpr[18] = 0xfffffff0;
    p.run({0x8000000610087c46ULL, 0x000fca0008001112ULL}); // S32.RELU -UR6
    CHECK_EQ(lo.gpr[8], 0x00100010u);
    CHECK_EQ(hi.gpr[8], 0u);
}

}  // namespace

int main() { return semu_test::run_all("vector_integer"); }
