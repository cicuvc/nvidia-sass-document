#include <array>
#include <stdexcept>
#include <vector>

#include "../src/interpreter/common/predicate.hpp"
#include "test_framework.hpp"

namespace {
using namespace semu;
using enum Architecture;
constexpr auto architectures = std::array{kSm90, kSm100, kSm120};

struct Probe {
    WarpState w;
    MemoryService memory{std::vector<std::uint8_t>{}};

    // assembler.assemble_flat with [7:7:{}:5:1], through the native
    // architecture decoder so pinned slots and modifiers are exercised.
    void run(Architecture arch, Word128 word, std::uint32_t mask = 0xffffffffu) {
        const auto decoded = Decoder::instance(arch).decode(word);
        if (!decoded.is_unique()) throw std::runtime_error("ambiguous predicate fixture");
        const auto& inst = decoded.instruction();
        CHECK(interpreter_handles(inst));
        CHECK(execute_predicate(w, mask, inst, memory).ok());
    }
};

TEST(predicate_truth_tables_alias_sources) {
    // PLOP3.LUT P0, P1, !P0, P1, P2, 0x96, 0xe8
    constexpr Word128 lane{0x0000000000e8781cULL, 0x000fca0004103226ULL};
    constexpr Word128 uniform{0x0000000000e8789cULL, 0x000fca0004103226ULL};
    for (auto arch : architectures) {
        Probe p;
        for (unsigned i = 0; i < 32; ++i) {
            auto& pr = p.w.threads[i].pred;
            pr[0] = !(i & 4);
            pr[1] = i & 2;
            pr[2] = i & 1;
        }
        p.run(arch, lane, 0xff000000);
        for (unsigned i = 0; i < 8; ++i) {
            auto& up = p.w.upred;
            up[0] = !(i & 4);
            up[1] = i & 2;
            up[2] = i & 1;
            p.run(arch, uniform, 0);
            CHECK_EQ(up[0], !(i & 4));
            p.run(arch, uniform, 0x80000012);
            const auto& pr = p.w.threads[24 + i].pred;
            CHECK_EQ(up[0], bool(0x96 & (1 << i)));
            CHECK_EQ(up[1], bool(0xe8 & (1 << i)));
            CHECK_EQ(pr[0], up[0]);
            CHECK_EQ(pr[1], up[1]);
            CHECK_EQ(p.w.threads[i].pred[0], !(i & 4));
        }
    }
}

TEST(register_sign_sources) {
    for (auto arch : architectures) {
        Probe p;
        for (unsigned i = 0; i < 8; ++i) {
            auto& t = p.w.threads[i];
            for (unsigned j = 0; j < 3; ++j)
                p.w.ur[4 + 2 * j] = t.gpr[4 + 2 * j] =
                    (i & (4 >> j)) ? 0x80000000 : 0x7fffffff;
            // u = XOR(p,q,r), v = p. Using an asymmetric v tests the
            // order p:q:r and detects swapping the first and last bits.
            p.run(arch, {0x0000000604f0729fULL, 0x000fca0008109608ULL});
            p.run(arch, {0x0000000604f0721fULL, 0x000fca0000109608ULL}, 1u << i);
            CHECK_EQ(p.w.upred[0], bool(0x96 & (1 << i)));
            CHECK_EQ(p.w.upred[1], bool(i & 4));
            CHECK_EQ(t.pred[0], p.w.upred[0]);
            CHECK_EQ(t.pred[1], p.w.upred[1]);
            t.pred[2] = i & 4;
            p.run(arch, {0x0000000600aa7c1eULL, 0x000fca0009109608ULL}, 1u << i);
            CHECK_EQ(t.pred[0], bool(0x96 & (1 << i)));
            CHECK_EQ(t.pred[1], bool(i & 1));
        }
    }
}

TEST(pack_merge_and_masked_restore) {
    for (auto arch : architectures) {
        Probe p;
        p.w.ur[8] = 0x2a;
        auto& t = p.w.threads[31];
        t.gpr[6] = 0x55aa3311;
        p.run(arch, {0x0000007f06007804ULL, 0x000fca0000000000ULL}); // R2P
        p.run(arch, {0x0000000806007c04ULL, 0x000fca0008001000ULL}); // R2P.B1
        p.run(arch, {0x000000ffff047803ULL, 0x000fca0000000000ULL}); // P2R simple
        CHECK_EQ(t.gpr[4], 0x33u);
        p.run(arch, {0x0000013f06047803ULL, 0x000fca0000002000ULL}); // P2R.B2
        CHECK_EQ(t.gpr[4], 0x55b33311u);
        t.gpr[6] = 0xff112233;
        t.gpr[8] = ~0u;
        p.run(arch, {0x0000000806047203ULL, 0x000fca0000003000ULL}); // P2R.B3 Rb
        CHECK_EQ(t.gpr[4], 0x33112233u); // masked PT reads zero
        t.gpr[8] = 0x7f;
        p.run(arch, {0x0000000806047203ULL, 0x000fca0000003000ULL});
        CHECK_EQ(t.gpr[4], 0xb3112233u);
    }
}

TEST(uniform_file_byte_and_mask) {
    for (auto arch : architectures) {
        Probe p;
        p.w.ur[6] = 0x55aa3311;
        p.w.ur[8] = 0x0f;
        p.run(arch, {0x0000007f06007884ULL, 0x000fca0008001000ULL}); // UR2UP byte 1
        p.run(arch, {0x0000000806007c84ULL, 0x000fca0008003000ULL}); // UR2UP byte 3
        p.run(arch, {0x000000ffff047883ULL, 0x000fca0008003000ULL}); // UP2UR byte 3
        CHECK_EQ(p.w.ur[4], 0x35000000u);
        p.w.ur[6] = 0x1000;
        p.run(arch, {0x0000013f06047883ULL, 0x000fca0008002000ULL});
        CHECK_EQ(p.w.ur[4], 0x00351000u);
        p.run(arch, {0x0000000806047c83ULL, 0x000fca0008000000ULL});
        CHECK_EQ(p.w.ur[4], 0x1005u);
    }
}

TEST(hopper_mixed_predicates_and_constant_masks) {
    Probe p;
    auto& t = p.w.threads[1];
    p.w.upred[4] = true;
    p.run(kSm90, {0x0000000000aa781cULL, 0x000fca000110724eULL});
    CHECK(t.pred[0] && t.pred[1]); // Pr = UP4
    const std::uint32_t mask = 0x80000005u;
    CHECK(p.memory.write_constant(0x210, &mask, 4).ok());
    t.gpr[6] = 0x11000400;
    p.run(kSm90, {0x0000840006007a04ULL, 0x000fca0000001000ULL}); // R2P.B1
    CHECK(!t.pred[0] && t.pred[1] && t.pred[2]);
    p.run(kSm90, {0x0000840006047a03ULL, 0x000fca0000002000ULL}); // P2R.B2
    CHECK_EQ(t.gpr[4], 0x11040400u);
    p.run(kSm90, {0x0000840000007a1dULL, 0x000fca0000f09630ULL});
    CHECK(!t.pred[0]); // P1 xor sign(constant) xor P3
}

}  // namespace

int main() { return semu_test::run_all("predicate"); }
