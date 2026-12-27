// L0 unit tests: mbarrier logical model (Phase 9).
#include <semu/tensor/mbarrier.hpp>

#include <cstdio>

#include "test_framework.hpp"

using namespace semu;

TEST(mbarrier_init_arrive_phase_flip) {
    // init(2) via the canonical init word ((0x100000-2)<<11)<<32 | (0x100000-2)<<1
    const std::uint64_t word =
        ((0x100000ULL - 2) << 11) << 32 | (0x100000ULL - 2) << 1;
    MbarrierState s = MbarrierState::from_init_word(word);
    CHECK(s.initialized);
    CHECK(s.expected == 2);
    CHECK(s.pending == 2);
    CHECK(s.pending_tx == 0);
    CHECK(s.phase == 0);
    // phasechk(0) before any arrival: phase 0 NOT complete -> false.
    auto p0 = mbarrier_phasechk(s, 0);
    CHECK(p0.ok);
    CHECK(!p0.predicate);
    // 1 arrival: pending 1, still phase 0.
    auto a1 = mbarrier_arrive(&s, 1, 0, false);
    CHECK(a1.ok);
    CHECK(!a1.completion.completed);
    CHECK(mbarrier_phasechk(s, 0).predicate == false);
    // 2nd arrival: phase completes, parity flips.
    auto a2 = mbarrier_arrive(&s, 1, 0, false);
    CHECK(a2.ok);
    CHECK(a2.completion.completed);
    CHECK(a2.completion.new_phase == 1);
    CHECK(s.phase == 1);
    CHECK(s.pending == 2);  // reloaded
    CHECK(mbarrier_phasechk(s, 0).predicate == true);   // phase 0 completed
    CHECK(mbarrier_phasechk(s, 1).predicate == false);  // phase 1 not completed
    // 2 more arrivals -> phase 1 completes.
    mbarrier_arrive(&s, 1, 0, false);
    auto a4 = mbarrier_arrive(&s, 1, 0, false);
    CHECK(a4.completion.completed);
    CHECK(s.phase == 0);
    CHECK(mbarrier_phasechk(s, 1).predicate == true);
    CHECK(mbarrier_phasechk(s, 0).predicate == false);
}

TEST(mbarrier_expect_tx_blocks_completion) {
    const std::uint64_t word =
        ((0x100000ULL - 1) << 11) << 32 | (0x100000ULL - 1) << 1;
    MbarrierState s = MbarrierState::from_init_word(word);
    // expect_tx(128) (A0TR adds).
    auto e = mbarrier_arrive(&s, 0, 128, /*tx_is_complete=*/false);
    CHECK(e.ok);
    CHECK(s.pending_tx == 128);
    // Real sm_120 backing word after CCTL.IV: tx[21] stores -outstanding_tx.
    CHECK(((s.encode() >> 21) & 0x1FFFFF) == 0x1FFF80);
    // arrive: pending 0 but tx 128 -> NOT complete.
    auto a = mbarrier_arrive(&s, 1, 0, false);
    CHECK(a.ok);
    CHECK(!a.completion.completed);
    CHECK(mbarrier_phasechk(s, 0).predicate == false);
    // complete_tx(128) drains -> phase completes.
    auto c = mbarrier_arrive(&s, 0, 128, /*tx_is_complete=*/true);
    CHECK(c.ok);
    CHECK(s.pending_tx == 0);
    CHECK(c.completion.completed);
    CHECK(mbarrier_phasechk(s, 0).predicate == true);
}

TEST(mbarrier_completion_before_expectation) {
    // One active lane on RTX 5090. A0TX(64) before A1TR(64) leaves
    // physical tx=+64 and logical tx=-64. The wait succeeds only after A1TR.
    auto s = MbarrierState::from_init_word(0x7ffff800001ffffeULL);
    auto early = mbarrier_notify(&s, 0, 64);
    CHECK(early.ok && !early.completion.completed && !s.corrupted);
    CHECK_EQ(s.pending_tx, -64);
    CHECK_EQ(s.encode(), 0x7ffff800081ffffeULL);
    s = MbarrierState::from_storage_word(s.encode());
    CHECK_EQ(s.pending_tx, -64);
    CHECK(!mbarrier_phasechk(s, 0).predicate);
    CHECK(mbarrier_arrive(&s, 1, 64, false).completion.completed);
    CHECK(mbarrier_phasechk(s, 0).predicate);
    CHECK_EQ(s.pending_tx, 0);
    CHECK_EQ(s.pending, 1u);

    // Opposite extremes of the signed PTX v0 transaction range.
    for (bool complete : {false, true}) {
        constexpr int bound = 0xfffff;
        CHECK(mbarrier_arrive(&s, 0, bound, complete).ok);
        CHECK_EQ(s.pending_tx, complete ? -bound : bound);
        const auto restored = MbarrierState::from_storage_word(s.encode());
        CHECK_EQ(restored.pending_tx, s.pending_tx);
        auto invalid = s;
        auto extra = mbarrier_arrive(&invalid, 0, 1, complete);
        CHECK(complete ? invalid.corrupted : extra.fault);
        CHECK(mbarrier_arrive(&s, 1, bound, !complete).completion.completed);
    }
}

TEST(mbarrier_invalid_completion_corrupts) {
    const std::uint64_t word =
        ((0x100000ULL - 1) << 11) << 32 | (0x100000ULL - 1) << 1;
    MbarrierState s = MbarrierState::from_init_word(word);
    // Match tests/asm_construct/test_mbarrier.py's actual operand. The
    // invalid 32-bit count exceeds the supported completion range.
    CHECK(mbarrier_arrive(&s, 0, 64, false).ok);
    auto r = mbarrier_notify(&s, 0, 0xffffffc0u);
    CHECK(r.ok);
    CHECK(!r.fault);
    CHECK(s.corrupted);
    auto next = mbarrier_arrive(&s, 1, 0, false);
    CHECK(next.fault);      // the next op traps
    CHECK(mbarrier_phasechk(s, 0).fault);
}

TEST(mbarrier_init0_immediately_complete) {
    // init(0): word = (0x100000<<11)<<32 | (0x100000<<1); pending 0.
    const std::uint64_t word =
        (0x100000ULL << 11) << 32 | (0x100000ULL << 1);
    MbarrierState s = MbarrierState::from_init_word(word);
    CHECK(s.pending == 0);
    CHECK(s.expected == 0);
    // Phase 0 is immediately complete -> parity flips to 1.
    CHECK(s.phase == 1);
    CHECK(mbarrier_phasechk(s, 0).predicate == true);   // phase 0 completed
    CHECK(mbarrier_phasechk(s, 1).predicate == false);  // phase 1 not completed
    // A subsequent arrive on the immediately-complete barrier traps.
    auto a = mbarrier_arrive(&s, 1, 0, false);
    CHECK(a.fault);
}

TEST(mbarrier_invalidate_stops_completion) {
    const std::uint64_t word =
        ((0x100000ULL - 1) << 11) << 32 | (0x100000ULL - 1) << 1;
    MbarrierState s = MbarrierState::from_init_word(word);
    mbarrier_invalidate(&s);
    CHECK(s.invalid);
    CHECK(mbarrier_phasechk(s, 0).predicate == false);
    // arrive on an invalidated barrier faults.
    auto a = mbarrier_arrive(&s, 1, 0, false);
    CHECK(a.fault);
}

TEST(mbarrier_uninitialized_faults) {
    MbarrierState s;  // default: not initialized
    CHECK(mbarrier_phasechk(s, 0).fault);
    auto a = mbarrier_arrive(&s, 1, 0, false);
    CHECK(a.fault);
}

TEST(mbarrier_encode_roundtrip) {
    const std::uint64_t word =
        ((0x100000ULL - 3) << 11) << 32 | (0x100000ULL - 3) << 1;
    MbarrierState s = MbarrierState::from_init_word(word);
    // encode() keeps count + phase bits observed-consistent.
    const std::uint64_t enc = s.encode();
    CHECK(((enc >> 1) & 0xFFFFF) == 0x100000ULL - 3);
    CHECK(((enc >> 63) & 1) == 0);
}

TEST(mbarrier_physical_words_sm120) {
    // Exact words observed on an RTX 5090 only after SYNCS.CCTL.IV evicted
    // the live mbarrier-cache entry and LDS.64 read its shared backing.
    MbarrierState s = MbarrierState::from_init_word(0x7fffe800001ffffaULL);
    CHECK(s.expected == 3);
    CHECK(s.pending == 3);
    CHECK(s.encode() == 0x7fffe800001ffffaULL);

    auto e = mbarrier_arrive(&s, 0, 0x12345, false);
    CHECK(e.ok);
    CHECK(s.encode() == 0x7fffebdb977ffffaULL);

    auto a = mbarrier_arrive(&s, 1, 0, false);
    CHECK(a.ok);
    CHECK(s.encode() == 0x7ffff3db977ffffaULL);
}

int main() {
    int failures = semu_test::run_all("semu-mbarrier");
    if (failures == 0)
        std::fprintf(stdout, "[  PASSED  ] all mbarrier tests\n");
    return failures == 0 ? 0 : 1;
}
