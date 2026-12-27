// Race detector unit tests (Phase 6 Step 2D).
//
// Golden matrix:
//   shared: same-warp lane write/write at one dynamic instruction, read/write,
//           same-warp program order across instructions, cross-warp no
//           barrier, BAR after -> no race, disjoint bytes, same-address
//           atomic, partial active mask, dynamic shared boundary, WAR
//   global: cross-CTA/SM write/write and read/write, atomic release/acquire
//           HB, fence+flag publish, different allocation, overlapping
//           nonaligned range, kernel boundary HB, dedup with reversed
//           observation order
//
// Plus: byte-for-byte deterministic JSON for the same execution.

#include <semu/memory/race_detector.hpp>

#include <algorithm>
#include <array>
#include <cstdio>
#include <random>
#include <string>

#include "test_framework.hpp"
#include "../src/interpreter/common/race_log.hpp"

using semu::RaceDetector;
using semu::RaceAccess;
using semu::AllocationId;
using semu::AddressSpace;

namespace {

RaceAccess mk(std::uint32_t sm, std::uint32_t cta, std::uint32_t warp,
              std::uint32_t lane, std::uint64_t insn, std::uint64_t pc,
              std::uint64_t begin, std::uint64_t end, bool write,
              AddressSpace space, AllocationId aid = AllocationId{1},
              std::uint64_t gen = 0) {
    RaceAccess a;
    a.instruction = insn;
    a.pc = pc;
    a.mnemonic = write ? "ST" : "LD";
    a.space = space;
    a.alloc_id = aid;
    a.generation = gen;
    a.cta = cta;
    a.sm = sm;
    a.warp = warp;
    a.lane = lane;
    a.byte_begin = begin;
    a.byte_end = end;
    a.is_write = write;
    a.order_scope_ok = "supported";
    return a;
}

}  // namespace

TEST(worker_log_preserves_dynamic_fields_and_mixed_sites) {
    // Feed the oracle in CTA order and the two workers in interleaved
    // ownership order. Deliberately give all accesses the same PC.
    RaceDetector direct, replay;
    direct.set_enabled(true);
    replay.set_enabled(true);
    std::array<semu::RaceLog, 2> logs;
    {
        std::array<semu::RaceLog, 2> workers;
        for (unsigned cta = 0; cta < 6; ++cta) {
            auto& worker = workers[1 - (cta % 2)];
            for (unsigned i = 0; i < 256; ++i) {
                const unsigned addr = (i % 32) * 8;
                auto a = mk(cta % 3, cta, (i / 8) % 4, i % 32, 100 * cta + i, 0x20,
                            addr, addr + 4, (i & 32) == 0, AddressSpace::kGlobal,
                            AllocationId{1 + i % 3}, i / 128);
                if (i % 5 == 1) a.space = AddressSpace::kShared;
                if (i % 7 == 2 && a.is_write) {
                    a.is_atomic = true;
                    a.atomic_op = "add";
                    a.mem_order = "relaxed";
                    a.scope = "gpu";
                }
                if (i % 13 == 3) a.order_scope_ok = "race-analysis-unsupported";
                direct.observe_issued(a, i % 6);
                worker.access(a, i % 6, std::nullopt);
            }
        }
        logs = std::move(workers);
    }  // destroying the interpreters must not invalidate interned sites
    semu::replay_race_logs(replay, logs);
    CHECK(direct.reports_to_json() == replay.reports_to_json());
    const auto a = direct.reports(), b = replay.reports();
    CHECK(!a.empty());
    CHECK_EQ(a.size(), b.size());
    for (std::size_t i = 0; i < std::min(a.size(), b.size()); ++i) {
        CHECK_EQ(a[i].first.instruction, b[i].first.instruction);
        CHECK_EQ(a[i].second.instruction, b[i].second.instruction);
    }
}

TEST(vector_clock_snapshots_match_independent_dense_model) {
    constexpr unsigned actors = 17;
    std::array<semu::HbClock, 8> clocks;
    std::array<std::array<std::uint64_t, actors>, 8> expected{};
    auto id = [](unsigned i) { return semu::RaceActor{i / 8, i % 2, i / 2, i / 4, i % 4}; };
    std::mt19937 rng(0x90'100'120);
    for (unsigned step = 0; step < 16384; ++step) {
        auto dst = rng() % clocks.size();
        auto src = rng() % clocks.size();
        auto actor = rng() % actors;
        auto& clock = clocks[dst];
        auto& row = expected[dst];
        auto op = rng() % (step < 8192 ? 8 : 11);
        if (op <= 2) {
            clock.tick(id(actor));
            ++row[actor];
        } else if (op <= 4) {
            if (op == 3) {
                clock.acquire(id(actor), clocks[src]);
                ++row[actor];
            } else {
                clock.merge(clocks[src]);
            }
            for (unsigned i = 0; i < actors; ++i) row[i] = std::max(row[i], expected[src][i]);
        } else if (op <= 6) {
            clock = clocks[src];
            row = expected[src];
        } else if (op == 7) {
            clock = {};
            row = {};
        } else {
            std::vector<semu::HbClock*> group;
            const unsigned mask = rng();
            auto joined = op == 8 ? row : decltype(expected)::value_type{};
            for (unsigned j = 0; j < clocks.size(); ++j) {
                if (!(mask & (1u << j))) continue;
                group.push_back(&clocks[j]);
                for (unsigned i = 0; i < actors; ++i)
                    joined[i] = std::max(joined[i], expected[j][i]);
            }
            if (op == 8) {
                clock.merge_from(group);
                row = joined;
            } else {
                if (op == 9) clock.merge_into(group);
                else semu::HbClock::barrier(group);
                for (unsigned j = 0; j < clocks.size(); ++j) {
                    if (!(mask & (1u << j))) continue;
                    for (unsigned i = 0; i < actors; ++i)
                        expected[j][i] = op == 9 ? std::max(row[i], expected[j][i]) : joined[i];
                }
            }
        }
        // A merge into a copy must leave every earlier snapshot intact.
        for (unsigned j = 0; j < clocks.size(); ++j) {
            bool dominates = true;
            for (unsigned i = 0; i < actors; ++i) {
                CHECK_EQ(clocks[j].epoch(id(i)), expected[j][i]);
                dominates &= row[i] >= expected[j][i];
            }
            CHECK_EQ(clock.dominates(clocks[j]), dominates);
        }
    }
    semu::HbClock stamp;
    stamp.tick(id(1));
    stamp.tick(id(0));
    auto saved = stamp;
    stamp.tick(id(1));
    CHECK(saved.to_string() == "{(0,0,0,0,0):1,(0,1,0,0,1):1}");
    CHECK(stamp.to_string() == "{(0,0,0,0,0):1,(0,1,0,0,1):2}");
}

// Same-warp lane write/write at the SAME dynamic instruction (one warp memory
// instruction whose active lanes are concurrent participants) -> race.
TEST(race_shared_same_warp_write_write) {
    RaceDetector d;
    d.set_enabled(true);
    auto r = d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true,
                          AddressSpace::kShared));
    CHECK(r.empty());
    r = d.observe(mk(0, 0, 0, 1, 1, 0x10, 0, 4, true,
                     AddressSpace::kShared));
    CHECK(r.size() == 1);
    CHECK(r[0].reason.find("concurrent") != std::string::npos ||
          r[0].reason.find("no ") != std::string::npos);
}

// Same-warp lane read/write at one dynamic instruction -> race (concurrent
// participants).
TEST(race_shared_same_warp_read_write) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, false, AddressSpace::kShared));
    auto r = d.observe(mk(0, 0, 0, 1, 1, 0x10, 0, 4, true,
                          AddressSpace::kShared));
    CHECK(r.size() == 1);
}

// Same warp, DIFFERENT dynamic instructions: warp program order establishes
// HB (a later STS overwrites an earlier one deterministically, no race).
TEST(race_shared_same_warp_program_order_no_race) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared));
    auto r = d.observe(mk(0, 0, 0, 1, 2, 0x20, 0, 4, true,
                          AddressSpace::kShared));
    CHECK(r.empty());
}

// Cross-warp shared write/write without a barrier -> race.
TEST(race_shared_cross_warp_no_barrier) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared));
    auto r = d.observe(mk(0, 0, 1, 0, 2, 0x20, 0, 4, true,
                          AddressSpace::kShared));
    CHECK(r.size() == 1);
}

// After a CTA barrier, cross-warp shared write/write has HB -> no race.
TEST(race_shared_barrier_after_no_race) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared));
    d.cta_barrier(0, 0, {0, 1});  // sync warps 0 and 1
    auto r = d.observe(mk(0, 0, 1, 0, 2, 0x20, 0, 4, true,
                          AddressSpace::kShared));
    CHECK(r.empty());  // HB established by the barrier
}

// Disjoint byte ranges at the same shared base -> no race.
TEST(race_shared_disjoint_bytes) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared));
    auto r = d.observe(mk(0, 0, 1, 0, 2, 0x20, 8, 12, true,
                          AddressSpace::kShared));  // bytes 8..12
    CHECK(r.empty());
}

// Same-address atomics are compatible (no race).
TEST(race_shared_same_address_atomic) {
    RaceDetector d;
    d.set_enabled(true);
    auto a1 = mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared);
    a1.is_atomic = true;
    a1.atomic_op = "add";
    d.observe(a1);
    auto a2 = mk(0, 0, 1, 0, 2, 0x20, 0, 4, true, AddressSpace::kShared);
    a2.is_atomic = true;
    a2.atomic_op = "add";
    auto r = d.observe(a2);
    CHECK(r.empty());  // compatible atomics
}

// Global cross-CTA write/write at same address -> race (no sync).
TEST(race_global_cross_cta_write_write) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                 AllocationId{5}, 1));
    auto r = d.observe(mk(1, 1, 0, 0, 2, 0x20, 0, 4, true,
                          AddressSpace::kGlobal, AllocationId{5}, 1));
    CHECK(r.size() == 1);
}

// Global read/write cross-SM at same address -> race.
TEST(race_global_cross_sm_read_write) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, false, AddressSpace::kGlobal,
                 AllocationId{5}, 1));
    auto r = d.observe(mk(1, 1, 0, 0, 2, 0x20, 0, 4, true,
                          AddressSpace::kGlobal, AllocationId{5}, 1));
    CHECK(r.size() == 1);
}

// Fence alone establishes no HB; a fence + matching flag publish does not
// race in this model only if the flag read is ordered by a barrier/atomic.
// Without communication, a bare fence leaves the accesses unordered.
TEST(race_global_fence_alone_no_hb) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                 AllocationId{5}, 1));
    d.fence(0, 0, 0, "gpu");  // bare fence: no HB
    auto r = d.observe(mk(1, 1, 0, 0, 2, 0x20, 0, 4, true,
                          AddressSpace::kGlobal, AllocationId{5}, 1));
    CHECK(r.size() == 1);  // still a race (fence alone insufficient)
}

namespace {
void grid_signal(RaceDetector& d, semu::GridBarrierClock& grid, std::uint32_t cta,
                 bool arrival, std::uint32_t value) {
    constexpr auto counter = semu::kGridBarrierWindow + 4;
    auto a = mk(cta, cta, 0, 0, 0, 0, counter, counter + 4, arrival, AddressSpace::kGlobal);
    a.is_atomic = arrival;
    d.grid_sync(grid, a, {value, 2});
}
}  // namespace

TEST(grid_sync_requires_complete_phase_and_observed_transition) {
    for (bool all_arrived : {false, true}) {
        for (bool new_phase : {false, true}) {
            RaceDetector d;
            d.set_enabled(true);
            semu::GridBarrierClock grid;
            d.observe(mk(0, 0, 1, 4, 1, 0, 0, 4, true, AddressSpace::kGlobal));
            d.cta_barrier(0, 0, {0, 1});
            grid_signal(d, grid, 0, true, 0);
            // Duplicate arrivals cannot substitute for another CTA.
            grid_signal(d, grid, all_arrived ? 1 : 0, true, 0x7fffffffu);
            grid_signal(d, grid, 1, false, new_phase ? 0x80000000u : 0x7fffffffu);
            d.cta_barrier(1, 1, {0, 1});
            d.observe(mk(1, 1, 1, 7, 2, 16, 0, 4, false, AddressSpace::kGlobal));
            CHECK_EQ(d.reports().empty(), all_arrived && new_phase);
        }
    }
}

TEST(grid_sync_keeps_the_previous_phase_visible_to_late_pollers) {
    RaceDetector d;
    d.set_enabled(true);
    semu::GridBarrierClock grid;
    d.observe(mk(0, 0, 0, 0, 1, 0, 0, 4, true, AddressSpace::kGlobal));
    grid_signal(d, grid, 0, true, 0);
    grid_signal(d, grid, 1, true, 0x7fffffffu);
    grid_signal(d, grid, 0, false, 0x80000000u);
    d.observe(mk(0, 0, 0, 0, 2, 16, 4, 8, true, AddressSpace::kGlobal));
    grid_signal(d, grid, 0, true, 0x80000000u);
    grid_signal(d, grid, 1, false, 0xffffffffu);
    d.observe(mk(1, 1, 0, 0, 3, 32, 0, 8, false, AddressSpace::kGlobal));
    const auto reports = d.reports();
    CHECK_EQ(reports.size(), 1u);
    CHECK_EQ(reports.at(0).overlap_begin, 4u);
    grid_signal(d, grid, 1, true, 0xffffffffu);
    grid_signal(d, grid, 1, false, 0);
    d.observe(mk(1, 1, 0, 0, 4, 48, 4, 8, false, AddressSpace::kGlobal));
    const auto completed = d.reports();
    CHECK_EQ(completed.size(), 1u);
    CHECK_EQ(completed.at(0).occurrence, 1u);
}

// Atomic release/acquire: a release store on location X followed (in HB) by
// an acquire load of X orders prior writes; a plain relaxed load after the
// release does not.
TEST(race_global_atomic_release_acquire_no_race) {
    RaceDetector d;
    d.set_enabled(true);
    // Data write by cta0.
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                 AllocationId{5}, 0));
    // Release store to the flag.
    auto rel = mk(0, 0, 0, 0, 2, 0x20, 0x40, 0x44, true,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    rel.is_atomic = true;
    rel.mem_order = "release";
    rel.scope = "gpu";
    d.atomic_rmw(rel);
    // Acquire load of the flag by cta1 (same actor chain via a barrier would
    // be needed for real hardware; the detector merges the release clock).
    auto acq = mk(1, 1, 0, 0, 3, 0x30, 0x40, 0x44, false,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    acq.is_atomic = true;
    acq.mem_order = "acquire";
    acq.scope = "gpu";
    d.atomic_rmw(acq);
    // Data read by cta1 after the acquire -> HB via release/acquire chain.
    auto r = d.observe(mk(1, 1, 0, 0, 4, 0x40, 0, 4, false,
                          AddressSpace::kGlobal, AllocationId{5}, 0));
    CHECK(r.empty());
}

// A relaxed atomic (or a plain load) after a release does NOT acquire the
// release clock -> the data race remains.
TEST(race_global_atomic_relaxed_after_release_race) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                 AllocationId{5}, 0));
    auto rel = mk(0, 0, 0, 0, 2, 0x20, 0x40, 0x44, true,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    rel.is_atomic = true;
    rel.mem_order = "release";
    rel.scope = "gpu";
    d.atomic_rmw(rel);
    // Relaxed read of the flag by cta1: no acquire -> release not merged.
    auto acq = mk(1, 1, 0, 0, 3, 0x30, 0x40, 0x44, false,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    acq.is_atomic = true;
    acq.mem_order = "relaxed";
    acq.scope = "gpu";
    d.atomic_rmw(acq);
    auto r = d.observe(mk(1, 1, 0, 0, 4, 0x40, 0, 4, false,
                          AddressSpace::kGlobal, AllocationId{5}, 0));
    CHECK(r.size() == 1);  // race: relaxed flag read did not acquire
}

// WAR: a write to a byte range a different lane already read races unless
// ordered.
TEST(race_shared_write_after_read_no_order) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 1, 0, 1, 0x10, 0, 4, false, AddressSpace::kShared));
    auto r = d.observe(mk(0, 0, 0, 0, 2, 0x20, 0, 4, true,
                          AddressSpace::kShared));
    CHECK(r.size() == 1);  // WAR across warps, no barrier
}

// WAR after a barrier that orders the two warps -> no race.
TEST(race_shared_write_after_read_after_barrier) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, false, AddressSpace::kShared));
    d.cta_barrier(0, 0, {0, 1});
    auto r = d.observe(mk(0, 0, 1, 0, 2, 0x20, 0, 4, true,
                          AddressSpace::kShared));
    CHECK(r.empty());
}

// Different global allocations -> no race.
TEST(race_global_different_allocation) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                 AllocationId{5}, 1));
    auto r = d.observe(mk(0, 0, 0, 1, 2, 0x20, 0, 4, true,
                          AddressSpace::kGlobal, AllocationId{6}, 1));
    CHECK(r.empty());
}

// Overlapping nonaligned ranges (2..6 vs 4..8) -> race.
TEST(race_global_overlap_nonaligned) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 2, 6, true, AddressSpace::kGlobal,
                 AllocationId{5}, 1));
    auto r = d.observe(mk(1, 1, 0, 0, 2, 0x20, 4, 8, true,
                          AddressSpace::kGlobal, AllocationId{5}, 1));
    CHECK(r.size() == 1);
    CHECK(r[0].overlap_begin == 4 && r[0].overlap_end == 6);
}

// Reversed observation order of the same pair must dedup into ONE report
// (Medium fix: canonical actor order in the key).
TEST(race_dedup_reversed_observation_order) {
    RaceDetector a, b;
    a.set_enabled(true);
    b.set_enabled(true);
    const auto x = mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared);
    const auto y = mk(0, 0, 1, 0, 2, 0x20, 0, 4, true, AddressSpace::kShared);
    a.observe(x);
    a.observe(y);
    b.observe(y);  // reversed order of the same two accesses
    b.observe(x);
    const auto ra = a.reports();
    const auto rb = b.reports();
    CHECK(ra.size() == 1 && rb.size() == 1);
    if (!ra.empty() && !rb.empty()) {
        CHECK(ra[0].key == rb[0].key);
        CHECK(ra[0].occurrence == rb[0].occurrence);
    }
}

// Reclaiming a global allocation bumps its generation: an access to a reused
// VA under a new allocation must not alias the old allocation's shadow.
TEST(race_global_reclaim_generation_isolates) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                 AllocationId{5}, 0));
    d.reclaim_allocation(AllocationId{5});  // gen -> 1, stale shadow dropped
    // A write under the SAME alloc id is now a fresh generation: no race with
    // the pre-reclaim write (its shadow was dropped), so the report set has
    // no stale entry and no new race either (only one live access).
    auto r = d.observe(mk(1, 1, 0, 0, 2, 0x20, 0, 4, true,
                          AddressSpace::kGlobal, AllocationId{5}, 0));
    CHECK(r.empty());
}

// Same execution -> byte-for-byte identical JSON report.
TEST(race_report_deterministic) {
    RaceDetector a, b;
    a.set_enabled(true);
    b.set_enabled(true);
    const auto seq = []() {
        return std::vector<RaceAccess>{
            mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared),
            mk(0, 0, 1, 0, 2, 0x20, 0, 4, true, AddressSpace::kShared),
            mk(0, 0, 0, 1, 3, 0x30, 8, 12, true, AddressSpace::kShared),
        };
    };
    for (const auto& x : seq()) a.observe(x);
    for (const auto& x : seq()) b.observe(x);
    CHECK(a.reports_to_json() == b.reports_to_json());
}

// order_scope_ok is carried in the JSON report.
TEST(race_json_carries_order_scope_ok) {
    RaceDetector d;
    d.set_enabled(true);
    auto x = mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared);
    x.mem_order = "mmio";
    x.scope = "gpu";
    x.order_scope_ok = semu::classify_order_scope("mmio", "gpu");
    d.observe(x);
    auto y = mk(0, 0, 1, 0, 2, 0x20, 0, 4, true, AddressSpace::kShared);
    y.mem_order = "release";
    y.scope = "gpu";
    y.order_scope_ok = semu::classify_order_scope("release", "gpu");
    d.observe(y);
    const std::string j = d.reports_to_json();
    CHECK(j.find("race-analysis-unsupported") != std::string::npos);
    CHECK(j.find("order_scope_ok") != std::string::npos);
}

// classify_order_scope uses scope (weak + any scope; strong with a known
// scope; unknown scope / mmio -> unsupported).
TEST(race_classify_order_scope) {
    CHECK(semu::classify_order_scope("relaxed", "gpu") == "supported");
    CHECK(semu::classify_order_scope("WEAK", "nosco") == "supported");
    CHECK(semu::classify_order_scope("strong", "gpu") == "supported");
    CHECK(semu::classify_order_scope("acq_rel", "cta") == "supported");
    CHECK(semu::classify_order_scope("release", "sys") == "supported");
    CHECK(semu::classify_order_scope("release", "") == "supported");
    CHECK(semu::classify_order_scope("mmio", "gpu") ==
          "race-analysis-unsupported");
    CHECK(semu::classify_order_scope("strong", "bogus") ==
          "race-analysis-unsupported");
    CHECK(semu::classify_order_scope("unknown", "gpu") ==
          "race-analysis-unsupported");
}

// Split semantics: overwriting a prefix must leave the original tail intact.
TEST(race_interval_split_keeps_nonoverlapping_tail) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 8, true, AddressSpace::kShared));
    auto r = d.observe(mk(0, 0, 1, 0, 2, 0x20, 0, 4, true,
                          AddressSpace::kShared));  // overwrites [0,4)
    CHECK(r.size() == 1);  // only [0,4) races
    // The untouched tail [4,8) must still race with a new writer.
    r = d.observe(mk(0, 0, 2, 0, 3, 0x30, 4, 8, true, AddressSpace::kShared));
    CHECK(r.size() == 1);
}

TEST(interval_coverage_matches_byte_by_byte_conflicts) {
    // One independent CTA per event. The oracle stores the last writer
    // and all readers per byte, with no interval splitting or ordering.
    constexpr unsigned count = 256;
    constexpr unsigned bytes = 64;
    std::mt19937 rng(0x5117);
    RaceDetector d;
    d.set_enabled(true);
    std::array<unsigned, bytes> writer{};
    std::array<std::vector<unsigned>, bytes> readers;
    for (unsigned i = 1; i <= count; ++i) {
        const unsigned start = rng() % bytes;
        const unsigned end = std::min(bytes, start + 1 + static_cast<unsigned>(rng() % 12));
        const bool write = (rng() & 1u) != 0;
        std::array<std::uint64_t, count + 1> expected{}, actual{};
        for (unsigned b = start; b < end; ++b) {
            const auto bit = std::uint64_t{1} << b;
            if (writer[b]) expected[writer[b]] |= bit;
            if (write) {
                for (auto r : readers[b]) expected[r] |= bit;
                writer[b] = i;
                readers[b].clear();
            } else {
                readers[b].push_back(i);
            }
        }
        for (const auto& r : d.observe(mk(0, i, 0, 0, i, i * 16, start, end, write,
                                          AddressSpace::kGlobal))) {
            for (auto b = r.overlap_begin; b < r.overlap_end; ++b)
                actual.at(r.first.instruction) |= std::uint64_t{1} << b;
        }
        CHECK(actual == expected);
    }
}

// A READ must preserve the overlapped interval's writer. The
// counterexample: warpA writes X, warpB (HB with A via a barrier) reads X,
// then an unsynchronized warpC writes X.  The third step must surface BOTH
// the WAW (A vs C) and the WAR (B vs C).  The old code dropped A's writer
// when B read, so only B vs C was reported.
TEST(race_read_preserves_writer_for_waw) {
    RaceDetector d;
    d.set_enabled(true);
    // Step 1: warpA (warp 0) writes X [0,4).
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared));
    // Barrier between warp 0 and warp 1 -> A happens-before B.
    d.cta_barrier(0, 0, {0, 1});
    // Step 2: warpB (warp 1) reads X with HB to A -> no RAW.
    auto r = d.observe(mk(0, 0, 1, 0, 2, 0x20, 0, 4, false,
                          AddressSpace::kShared));
    CHECK(r.empty());  // A -> B via barrier: no RAW
    // Step 3: warpC (warp 2) writes X with no HB to anyone.
    r = d.observe(mk(0, 0, 2, 0, 3, 0x30, 0, 4, true, AddressSpace::kShared));
    CHECK(r.size() == 2);  // WAW (A vs C) AND WAR (B vs C)
}

// Blocker (round 3 + round 4): the atomic-writer fast exemption must be scoped
// STRICTLY to the atomic↔atomic writer pair over the same byte range.  It must
// NOT excuse an unsynchronized plain (non-atomic) read after an atomic write.
//
// Round-3 scenario: actor A atomic-writes X → actor B (distinct actor, no HB)
// does a plain read X → actor C atomic-writes X.  Round 3 required the third
// step to report the B/C WAR (the plain read is unordered against C's write);
// the old code bypassed the WAR check against the interval's NON-ATOMIC
// readers, hiding B's plain read.
//
// Round-4 refinement: the exemption must ALSO not hide the A/B RAW on step 2.
// An atomic write does not linearize an unsynchronized plain read — absent a
// happens-before edge, actor B's plain read races against A's atomic write and
// must be reported.  Round 4 therefore changes step 2 from `r.empty()` (the
// over-broad `!access.is_write` exemption) to expecting exactly 1 A/B RAW, so
// an atomic A → plain read B → atomic C chain surfaces BOTH the A/B RAW and
// the B/C WAR.
TEST(race_atomic_write_plain_read_atomic_write_reports_war) {
    RaceDetector d;
    d.set_enabled(true);
    // Step 1: actor A (warp 0) atomic-writes X [0,4).
    auto a = mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared);
    a.is_atomic = true;
    a.atomic_op = "add";
    auto r = d.observe(a);
    CHECK(r.empty());
    // Step 2: actor B (warp 1) does a PLAIN read of X with NO HB to A.  The
    // exemption must NOT cover this plain read: it races against A's atomic
    // write (RAW) and must be reported.
    r = d.observe(mk(0, 0, 1, 0, 2, 0x20, 0, 4, false, AddressSpace::kShared));
    CHECK(r.size() == 1);
    // The A/B RAW report is prior=A (atomic write), current=B (plain read).
    const semu::RaceActor aa{0, 0, 0, 0, 0};
    const semu::RaceActor ba{0, 0, 0, 1, 0};
    CHECK(r[0].first.actor() == aa);
    CHECK(r[0].first.is_atomic);
    CHECK(r[0].second.actor() == ba);
    CHECK(!r[0].second.is_atomic);
    // Step 3: actor C (warp 2) atomic-writes X with NO HB to anyone.  The A/C
    // WAW is exempt (both atomic over the same range) — but the B/C WAR
    // against the plain reader must still surface as a NEW report.
    auto c = mk(0, 0, 2, 0, 3, 0x30, 0, 4, true, AddressSpace::kShared);
    c.is_atomic = true;
    c.atomic_op = "add";
    r = d.observe(c);
    CHECK(r.size() == 1);
    // The new report must involve B (the plain reader) against C.  RaceActor
    // fields are (launch, sm, cta, warp, lane): B = warp 1, C = warp 2.
    const semu::RaceActor ca{0, 0, 0, 2, 0};
    CHECK(r[0].first.actor() == ba);
    CHECK(r[0].second.actor() == ca);
}

// Round-4 guard: when a genuine release/acquire happens-before exists between
// the atomic writer and the plain reader, the directed vector clock eliminates
// the RAW — the plain read must NOT be misreported.  This proves the reported
// step-2 RAW above is due to the missing HB edge, not the nature of the access.
TEST(race_atomic_write_plain_read_with_release_acquire_hb_no_report) {
    RaceDetector d;
    d.set_enabled(true);
    // Step 1: actor A (warp 0) atomic-writes the data X [0,4).
    auto data = mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kShared);
    data.is_atomic = true;
    data.atomic_op = "add";
    auto r = d.observe(data);
    CHECK(r.empty());
    // Step 2: A release.publishs a flag (warp 0) at a disjoint location.
    auto rel = mk(0, 0, 0, 0, 2, 0x20, 0x40, 0x44, true, AddressSpace::kShared);
    rel.is_atomic = true;
    rel.mem_order = "release";
    rel.scope = "gpu";
    rel.atomic_op = "st";
    d.atomic_rmw(rel);
    // Barrier-free release/acquire across warps in the same CTA: the acquire
    // in warp 1 on the flag merges A's clock into B.
    auto acq = mk(0, 0, 1, 0, 3, 0x30, 0x40, 0x44, false, AddressSpace::kShared);
    acq.is_atomic = true;
    acq.mem_order = "acquire";
    acq.scope = "gpu";
    acq.atomic_op = "ld";
    d.atomic_rmw(acq);
    // Step 3: actor B (warp 1) does a PLAIN read of X.  HB via release/acquire
    // in the SAME CTA and shared location (scope gpu covers the whole launch)
    // -> A is visible to B -> no RAW, no misreport.
    r = d.observe(mk(0, 0, 1, 0, 4, 0x34, 0, 4, false, AddressSpace::kShared));
    CHECK(r.empty());
}

// Blocker-2: the HB test is DIRECTED prior -> current.  A reverse edge must
// never suppress a race.  Feed the detector out of order (instruction ids not
// monotonic in observation order — as can happen with cross-CTA replay or
// wrong input): warp 0 lane 0 writes at inst 5, then warp 0 lane 1 writes at
// inst 3.  Only prior(inst5) -> current(inst3) is asked; the same-warp
// program-order test reads prior.instruction < current.instruction and fails,
// so the race is reported.  The old code's `|| happens_before(current, prior)`
// accepted the reverse edge and hid it.
TEST(race_reverse_instruction_order_still_races) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 5, 0x10, 0, 4, true, AddressSpace::kShared));
    auto r = d.observe(mk(0, 0, 0, 1, 3, 0x20, 0, 4, true,
                          AddressSpace::kShared));
    CHECK(r.size() == 1);
}

// High-1: a release.cta is only visible within its own CTA.  A release in
// cta0 and an acquire in cta1 on the same location must NOT synchronize even
// though both are cta-scoped on the same byte range.
TEST(race_scope_cta_release_does_not_cross_cta) {
    RaceDetector d;
    d.set_enabled(true);
    // Data write by cta0.
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                 AllocationId{5}, 0));
    // cta0 releases the flag with .cta scope.
    auto rel = mk(0, 0, 0, 0, 2, 0x20, 0x40, 0x44, true,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    rel.is_atomic = true;
    rel.mem_order = "release";
    rel.scope = "cta";
    d.atomic_rmw(rel);
    // cta1 acquires the flag with .cta scope: DIFFERENT CTA -> the release is
    // not visible -> no clock merge.
    auto acq = mk(1, 1, 0, 0, 3, 0x30, 0x40, 0x44, false,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    acq.is_atomic = true;
    acq.mem_order = "acquire";
    acq.scope = "cta";
    d.atomic_rmw(acq);
    // Data read by cta1 after the acquire: must still race with the cta0
    // write (the cta-scoped release/acquire never synchronized).
    auto r = d.observe(mk(1, 1, 0, 0, 4, 0x40, 0, 4, false,
                          AddressSpace::kGlobal, AllocationId{5}, 0));
    CHECK(r.size() == 1);
}

// High-1: a release.cta IS visible to an acquire.gpu in the SAME CTA (a wider
// acquire scope covers the releasing thread), but the reverse (release.gpu +
// acquire.cta in different CTAs) must not synchronize.
TEST(race_scope_cta_release_visible_to_same_cta_gpu_acquire) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                 AllocationId{5}, 0));
    auto rel = mk(0, 0, 0, 0, 2, 0x20, 0x40, 0x44, true,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    rel.is_atomic = true;
    rel.mem_order = "release";
    rel.scope = "cta";
    d.atomic_rmw(rel);
    // Acquire.gpu in the SAME CTA: the release's cta-scope includes it and the
    // acquire's gpu-scope includes the releaser -> compatible.
    auto acq = mk(0, 0, 1, 0, 3, 0x30, 0x40, 0x44, false,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    acq.is_atomic = true;
    acq.mem_order = "acquire";
    acq.scope = "gpu";
    d.atomic_rmw(acq);
    auto r = d.observe(mk(0, 0, 1, 0, 4, 0x40, 0, 4, false,
                          AddressSpace::kGlobal, AllocationId{5}, 0));
    CHECK(r.empty());
}

// High-1: a release.gpu is NOT visible to an acquire.cta in a DIFFERENT CTA
// (the acquire's cta-scope does not include the releasing thread).
TEST(race_scope_gpu_release_not_visible_to_other_cta_cta_acquire) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                 AllocationId{5}, 0));
    auto rel = mk(0, 0, 0, 0, 2, 0x20, 0x40, 0x44, true,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    rel.is_atomic = true;
    rel.mem_order = "release";
    rel.scope = "gpu";
    d.atomic_rmw(rel);
    auto acq = mk(1, 1, 0, 0, 3, 0x30, 0x40, 0x44, false,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    acq.is_atomic = true;
    acq.mem_order = "acquire";
    acq.scope = "cta";
    d.atomic_rmw(acq);
    auto r = d.observe(mk(1, 1, 0, 0, 4, 0x40, 0, 4, false,
                          AddressSpace::kGlobal, AllocationId{5}, 0));
    CHECK(r.size() == 1);
}

// High-1: an SM-scoped release only synchronizes within its SM.
TEST(race_scope_sm_release_domain) {
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                 AllocationId{5}, 0));
    auto rel = mk(0, 0, 0, 0, 2, 0x20, 0x40, 0x44, true,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    rel.is_atomic = true;
    rel.mem_order = "release";
    rel.scope = "sm";
    d.atomic_rmw(rel);
    // Acquire.sm from a DIFFERENT SM (sm=1): release not visible -> race.
    auto acq = mk(1, 1, 0, 0, 3, 0x30, 0x40, 0x44, false,
                  AddressSpace::kGlobal, AllocationId{5}, 0);
    acq.is_atomic = true;
    acq.mem_order = "acquire";
    acq.scope = "sm";
    d.atomic_rmw(acq);
    auto r = d.observe(mk(1, 1, 0, 0, 4, 0x40, 0, 4, false,
                          AddressSpace::kGlobal, AllocationId{5}, 0));
    CHECK(r.size() == 1);
    // The same release IS visible to an acquire.sm on the SAME SM.
    RaceDetector d2;
    d2.set_enabled(true);
    d2.observe(mk(0, 0, 0, 0, 1, 0x10, 0, 4, true, AddressSpace::kGlobal,
                  AllocationId{5}, 0));
    auto rel2 = mk(0, 0, 0, 0, 2, 0x20, 0x40, 0x44, true,
                   AddressSpace::kGlobal, AllocationId{5}, 0);
    rel2.is_atomic = true;
    rel2.mem_order = "release";
    rel2.scope = "sm";
    d2.atomic_rmw(rel2);
    auto acq2 = mk(0, 1, 0, 0, 3, 0x30, 0x40, 0x44, false,
                   AddressSpace::kGlobal, AllocationId{5}, 0);
    acq2.is_atomic = true;
    acq2.mem_order = "acquire";
    acq2.scope = "sm";
    d2.atomic_rmw(acq2);
    r = d2.observe(mk(0, 1, 0, 0, 4, 0x40, 0, 4, false,
                      AddressSpace::kGlobal, AllocationId{5}, 0));
    CHECK(r.empty());
}

TEST(mbarrier_orders_only_successful_waiters) {
    using Kind = semu::MbarrierSync::Kind;
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 3, 1, 0, 4, 8, true, AddressSpace::kShared));
    d.mbarrier({Kind::kRelease, 0, 16, 0, 0, 0, 1u << 3});
    // The last transaction can be completed by a different warp.
    d.observe(mk(0, 0, 1, 0, 2, 16, 8, 12, true, AddressSpace::kShared));
    d.mbarrier({Kind::kRelease, 0, 16, 0, 0, 1, 1u, true});
    d.mbarrier({Kind::kAcquire, 0, 16, 0, 0, 2, 4u});
    CHECK(d.observe(mk(0, 0, 2, 2, 3, 32, 4, 12, false, AddressSpace::kShared)).empty());
    // Lane 1 did not participate in the successful wait.
    CHECK_EQ(d.observe(mk(0, 0, 2, 1, 3, 32, 4, 12, false, AddressSpace::kShared)).size(), 2u);
}

TEST(mbarrier_phase_publication) {
    using Kind = semu::MbarrierSync::Kind;
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(0, 0, 0, 0, 1, 0, 0, 4, true, AddressSpace::kShared));
    d.mbarrier({Kind::kRelease, 0, 16, 0, 0, 0, 1, true});
    // A new phase starts before a lagging consumer sees the first one.
    d.observe(mk(0, 0, 0, 0, 2, 16, 4, 8, true, AddressSpace::kShared));
    d.mbarrier({Kind::kRelease, 0, 16, 0, 0, 0, 1});
    d.mbarrier({Kind::kAcquire, 0, 16, 0, 0, 1, 1});
    CHECK(d.observe(mk(0, 0, 1, 0, 3, 32, 0, 4, false, AddressSpace::kShared)).empty());
    CHECK_EQ(d.observe(mk(0, 0, 1, 0, 4, 48, 4, 8, false, AddressSpace::kShared)).size(), 1u);
    d.mbarrier({Kind::kComplete, 0, 16});
    d.mbarrier({Kind::kAcquire, 0, 16, 0, 0, 2, 1});
    CHECK(d.observe(mk(0, 0, 2, 0, 5, 64, 4, 8, false, AddressSpace::kShared)).empty());
    d.mbarrier({Kind::kReset, 0, 16});
    d.mbarrier({Kind::kAcquire, 0, 16, 0, 0, 3, 1});
    CHECK_EQ(d.observe(mk(0, 0, 3, 0, 6, 80, 4, 8, false, AddressSpace::kShared)).size(), 1u);
}

TEST(mbarrier_owner_and_offset_are_independent) {
    using Kind = semu::MbarrierSync::Kind;
    RaceDetector d;
    d.set_enabled(true);
    d.observe(mk(2, 7, 0, 7, 1, 0, 0, 8, true, AddressSpace::kGlobal));
    d.mbarrier({Kind::kRelease, 3, 16, 2, 7, 0, 128, true});
    d.mbarrier({Kind::kAcquire, 7, 16, 0, 3, 1, 1});
    d.mbarrier({Kind::kAcquire, 3, 24, 0, 3, 1, 1});
    CHECK_EQ(d.observe(mk(0, 3, 1, 0, 2, 16, 0, 8, false, AddressSpace::kGlobal)).size(), 1u);
    d.mbarrier({Kind::kAcquire, 3, 16, 0, 3, 2, 1});
    CHECK(d.observe(mk(0, 3, 2, 0, 3, 32, 0, 8, false, AddressSpace::kGlobal)).empty());
}

TEST(multicast_shared_memory_uses_remote_domain_and_actual_issuer) {
    using Kind = semu::MbarrierSync::Kind;
    RaceDetector d;
    d.set_enabled(true);
    auto write = mk(2, 7, 0, 7, 1, 0, 0, 8, true, AddressSpace::kShared);
    for (unsigned owner : {0u, 3u}) {
        write.set_shared_owner(owner);
        CHECK_EQ(write.shared_owner(), owner);
        CHECK_EQ(write.actor().cta, 7u);
        CHECK(d.observe(write).empty());
    }
    CHECK(d.observe(mk(2, 7, 1, 0, 2, 16, 0, 8, false, AddressSpace::kShared)).empty());
    d.mbarrier({Kind::kRelease, 3, 16, 2, 7, 0, 128, true});
    d.mbarrier({Kind::kAcquire, 3, 16, 0, 3, 2, 1});
    CHECK(d.observe(mk(0, 3, 2, 0, 3, 32, 0, 8, false, AddressSpace::kShared)).empty());
    CHECK_EQ(d.observe(mk(0, 0, 2, 0, 3, 32, 0, 8, false, AddressSpace::kShared)).size(), 1u);
}

TEST(cluster_proxy_visibility_stays_in_the_published_shared_view) {
    using Kind = semu::MbarrierSync::Kind;
    using enum semu::RaceFence;
    constexpr std::uint32_t cluster = 0xffffffffu;
    for (bool reclaimed : {false, true}) {
        RaceDetector d;
        d.set_enabled(true);
        if (reclaimed) d.reclaim_cta(9);
        d.observe(mk(1, 1, 0, 0, 1, 0, 0, 16, true, AddressSpace::kShared));
        d.observe(mk(1, 1, 0, 0, 2, 16, 0, 4, true, AddressSpace::kGlobal));
        d.issue_fence(1, 1, 0, "cta", 1, kMembar, 0);
        d.observe(mk(1, 1, 0, 0, 3, 32, 16, 20, true, AddressSpace::kShared));
        d.issue_fence(1, 1, 0, "cta", 1, kSharedView, 0);
        d.mbarrier({Kind::kClusterProxyRelease, 0, cluster, 1, 1, 0, 1});
        d.mbarrier({Kind::kComplete, 0, cluster});
        d.mbarrier({Kind::kAcquire, 0, cluster, 0, 0, 0, 1});

        auto remote = [&](unsigned offset, const char* mnemonic, unsigned lane = 0) {
            auto a = mk(0, 0, 0, lane, 4, 48, offset, offset + 4, false, AddressSpace::kShared);
            a.mnemonic = mnemonic;
            a.set_shared_owner(1);
            return d.observe(a).size();
        };
        CHECK_EQ(remote(0, "UTMASTG"), 0u);
        CHECK_EQ(remote(4, "UBLKCP"), 0u);
        CHECK_EQ(remote(8, "LDS"), 1u);         // generic remote observer
        CHECK_EQ(remote(12, "UTMASTG", 1), 1u); // lane 1 did not acquire
        CHECK_EQ(remote(16, "UTMASTG"), 1u);   // later write
        auto global = mk(0, 0, 0, 0, 5, 64, 0, 4, false, AddressSpace::kGlobal);
        global.mnemonic = "UTMALDG";
        CHECK_EQ(d.observe(global).size(), 1u);
    }
}

TEST(async_arrive_releases_previous_copies_only) {
    using Kind = semu::MbarrierSync::Kind;
    RaceDetector d;
    d.set_enabled(true);
    // A plain STS, an LDGSTS, ARRIVES, then another LDGSTS. Only the middle
    // word participates in this mbarrier phase.
    d.observe(mk(0, 0, 0, 0, 1, 0, 0, 4, true, AddressSpace::kShared));
    auto copy = mk(0, 0, 0, 0, 2, 16, 4, 8, true, AddressSpace::kShared);
    copy.mnemonic = "LDGSTS";
    d.observe(copy);
    d.mbarrier({Kind::kCopyRelease, 0, 32, 0, 0, 0, 1});
    copy.instruction = 4;
    copy.byte_begin = 8;
    copy.byte_end = 12;
    d.observe(copy);
    d.mbarrier({Kind::kComplete, 0, 32});
    d.mbarrier({Kind::kAcquire, 0, 32, 0, 0, 1, 1});
    auto races = d.observe(mk(0, 0, 1, 0, 6, 80, 0, 12, false, AddressSpace::kShared));
    CHECK_EQ(races.size(), 2u);
    CHECK_EQ(races.at(0).overlap_begin, 0u);
    CHECK_EQ(races.at(1).overlap_begin, 8u);
}

TEST(async_engine_requires_wait_even_by_issuer) {
    using Kind = semu::MbarrierSync::Kind;
    for (bool wait : {false, true}) {
        RaceDetector d;
        d.set_enabled(true);
        auto copy = mk(0, 0, 0, 0, 1, 16, 0, 16, true, AddressSpace::kShared);
        copy.mnemonic = "LDGSTS";
        d.observe(copy);
        d.mbarrier({Kind::kCommitCopies, 0, 3, 0, 0, 0});
        if (wait) d.mbarrier({Kind::kWaitGroup, 0, 3, 0, 0, 0});
        auto read = mk(0, 0, 0, 0, 3, 48, 0, 4, false, AddressSpace::kShared);
        CHECK_EQ(d.observe(read).empty(), wait);
        // A group wait by lane zero does not synchronize a peer lane.
        read.lane = 1;
        read.byte_begin = 4;
        read.byte_end = 8;
        CHECK_EQ(d.observe(read).size(), 1u);
        d.cta_barrier(0, 0, {0});
        read.byte_begin = 8;
        read.byte_end = 12;
        CHECK_EQ(d.observe(read).empty(), wait);
    }
}

TEST(plain_read_does_not_erase_pending_async_reader) {
    using Kind = semu::MbarrierSync::Kind;
    for (bool wait : {false, true}) {
        RaceDetector d;
        d.set_enabled(true);
        auto source = mk(0, 0, 0, 0, 1, 16, 0, 16, false, AddressSpace::kShared);
        source.mnemonic = "UTMASTG";
        d.observe(source);
        d.mbarrier({Kind::kCommitBulk, 0, 2, 0, 0, 0});
        d.observe(mk(0, 0, 0, 0, 2, 32, 0, 16, false, AddressSpace::kShared));
        if (wait) d.mbarrier({Kind::kWaitGroup, 0, 2, 0, 0, 0});
        auto write = mk(0, 0, 0, 0, 4, 64, 0, 8, true, AddressSpace::kShared);
        auto reports = d.observe(write);
        CHECK_EQ(reports.empty(), wait);
        if (!wait) CHECK_EQ(reports.at(0).first.pc, 16u);
    }
}

TEST(partial_group_wait_clocks) {
    using Kind = semu::MbarrierSync::Kind;
    for (unsigned waits = 0; waits <= 2; ++waits) {
        RaceDetector d;
        d.set_enabled(true);
        for (unsigned n = 0; n < 2; ++n) {
            auto copy = mk(0, 0, 0, 5, n + 1, 16 * n, 4 * n, 4 * n + 4,
                           true, AddressSpace::kShared);
            copy.mnemonic = "LDGSTS";
            d.observe(copy);
            d.mbarrier({Kind::kCommitCopies, 0, 3, 0, 0, 0});
        }
        // A different SB cannot retire these groups.
        d.mbarrier({Kind::kWaitGroup, 0, 2, 0, 0, 0});
        for (unsigned n = 0; n < waits; ++n)
            d.mbarrier({Kind::kWaitGroup, 0, 3, 0, 0, 0});
        d.cta_barrier(0, 0, {0, 1});
        const auto races = d.observe(mk(0, 0, 1, 0, 9, 128, 0, 8, false, AddressSpace::kShared));
        CHECK_EQ(races.size(), 2u - waits);
        if (waits < 2) CHECK_EQ(races.at(0).overlap_begin, waits * 4u);
    }
}

TEST(converged_group_wait_only_orders_completed_copies) {
    using Kind = semu::MbarrierSync::Kind;
    RaceDetector d;
    d.set_enabled(true);
    for (unsigned n = 0; n < 2; ++n) {
        auto copy = mk(0, 0, 0, 0, n + 1, 16 * n, 8 * n, 8 * n + 8,
                       true, AddressSpace::kShared);
        copy.mnemonic = "LDGSTS";
        d.observe(copy);
        d.mbarrier({Kind::kCommitCopies, 0, 3, 0, 0, 0});
    }
    d.mbarrier({Kind::kWaitGroup, 0, 3, 0, 0, 0, 3});
    CHECK(d.observe(mk(0, 0, 0, 1, 3, 32, 0, 4, false, AddressSpace::kShared)).empty());
    CHECK_EQ(d.observe(mk(0, 0, 0, 1, 4, 48, 8, 12, false, AddressSpace::kShared)).size(), 1u);
    CHECK_EQ(d.observe(mk(0, 0, 1, 1, 5, 64, 4, 8, false, AddressSpace::kShared)).size(), 1u);
    d.mbarrier({Kind::kWaitGroup, 0, 3, 0, 0, 0, 3});
    CHECK(d.observe(mk(0, 0, 0, 1, 6, 80, 12, 16, false, AddressSpace::kShared)).empty());
}

TEST(warp_sync_merges_only_arrived_members_and_completed_work) {
    using Kind = semu::MbarrierSync::Kind;
    RaceDetector d;
    d.set_enabled(true);
    auto copy = mk(0, 0, 0, 0, 1, 0, 0, 16, true, AddressSpace::kShared);
    copy.mnemonic = "LDGSTS";
    d.observe(copy);
    d.mbarrier({Kind::kCommitCopies, 0, 0, 0, 0, 0});
    d.mbarrier({Kind::kWarpSync, 0, 0, 0, 0, 0, 3});
    CHECK_EQ(d.observe(mk(0, 0, 0, 1, 2, 16, 0, 4, false, AddressSpace::kShared)).size(), 1u);
    d.mbarrier({Kind::kWaitGroup, 0, 0, 0, 0, 0});
    d.mbarrier({Kind::kWarpSync, 0, 0, 0, 0, 0, 3});
    d.mbarrier({Kind::kWarpSync, 0, 0, 0, 0, 0, 12});
    CHECK(d.observe(mk(0, 0, 0, 1, 3, 32, 4, 8, false, AddressSpace::kShared)).empty());
    CHECK_EQ(d.observe(mk(0, 0, 0, 2, 4, 48, 8, 12, false, AddressSpace::kShared)).size(), 1u);
    d.mbarrier({Kind::kWarpSync, 0, 0, 0, 0, 0, 6});
    CHECK(d.observe(mk(0, 0, 0, 2, 5, 64, 12, 16, false, AddressSpace::kShared)).empty());
}

TEST(multicast_call_waits_for_its_bulk_release_but_regular_calls_stay_synchronous) {
    using Kind = semu::MbarrierSync::Kind;
    RaceDetector d;
    d.set_enabled(true);
    auto load = mk(0, 0, 0, 0, 1, 0, 0, 8, true, AddressSpace::kShared);
    load.mnemonic = "CALL";
    d.mbarrier({Kind::kBulkBegin, 0, 32, 0, 0, 0, 1});
    d.observe(load);
    d.mbarrier({Kind::kBulkRelease, 0, 32, 0, 0, 0, 1, true});
    // A returned CALL leaves the copy outstanding even for its issuer.
    auto conflict = d.observe(mk(0, 0, 0, 0, 2, 16, 0, 4, false, AddressSpace::kShared));
    CHECK_EQ(conflict.size(), 1u);
    if (!conflict.empty()) CHECK(conflict[0].first.mnemonic == "CALL.BULK");
    d.mbarrier({Kind::kAcquire, 0, 32, 0, 0, 1, 1});
    CHECK(d.observe(mk(0, 0, 1, 0, 3, 32, 4, 8, false, AddressSpace::kShared)).empty());

    auto sync = mk(0, 0, 0, 0, 4, 48, 8, 12, false, AddressSpace::kShared);
    sync.mnemonic = "CALL";
    d.observe(sync);
    CHECK(d.observe(mk(0, 0, 0, 0, 5, 64, 8, 12, true, AddressSpace::kShared)).empty());
}

TEST(tma_barriers_and_store_groups_have_distinct_returns) {
    using Kind = semu::MbarrierSync::Kind;
    RaceDetector d;
    d.set_enabled(true);
    for (unsigned i = 0; i < 2; ++i) {
        const auto offset = 32u + 8 * i;
        auto load = mk(0, 0, 0, 0, 1 + i, 16 * i, 4 * i, 4 * i + 4,
                       true, AddressSpace::kShared);
        load.mnemonic = "UTMALDG";
        d.mbarrier({Kind::kBulkBegin, 0, offset, 0, 0, 0, 1});
        d.observe(load);
        d.mbarrier({Kind::kBulkRelease, 0, offset, 0, 0, 0, 1, true});
    }
    auto store = mk(0, 0, 0, 0, 3, 32, 0, 4, true, AddressSpace::kGlobal);
    store.mnemonic = "UTMASTG";
    d.observe(store);
    d.mbarrier({Kind::kCommitBulk, 0, 2, 0, 0, 0});
    d.mbarrier({Kind::kAcquire, 0, 40, 0, 0, 1, 1});
    CHECK_EQ(d.observe(mk(0, 0, 1, 0, 4, 48, 0, 8, false, AddressSpace::kShared)).size(), 1u);
    CHECK_EQ(d.observe(mk(0, 0, 1, 0, 5, 64, 0, 4, false, AddressSpace::kGlobal)).size(), 1u);
    d.mbarrier({Kind::kWaitGroup, 0, 2, 0, 0, 0});
    d.cta_barrier(0, 0, {0, 2});
    CHECK(d.observe(mk(0, 0, 2, 0, 6, 80, 0, 4, false, AddressSpace::kGlobal)).empty());
    CHECK_EQ(d.observe(mk(0, 0, 2, 0, 7, 96, 0, 8, false, AddressSpace::kShared)).size(), 2u);
}

namespace {

RaceAccess flag(unsigned cta, unsigned warp, unsigned instruction, bool write,
                const char* order = "strong", const char* scope = "gpu") {
    auto access = mk(cta, cta, warp, 0, instruction, instruction * 16, 32, 36, write,
                     AddressSpace::kGlobal);
    access.mem_order = order;
    access.scope = scope;
    return access;
}

RaceAccess payload(unsigned cta, unsigned warp, unsigned instruction, bool write,
                   unsigned begin = 0) {
    return mk(cta, cta, warp, 0, instruction, instruction * 16, begin, begin + 4, write,
              AddressSpace::kGlobal);
}

}  // namespace

TEST(lane_epoch_matches_full_vector_after_chained_synchronization) {
    RaceDetector epochs, full;
    epochs.set_enabled(true);
    full.set_enabled(true);
    // A reclaimed CTA forces full comparisons for the rest of a launch.
    // Use an unrelated CTA so both detectors see identical actor histories.
    full.reclaim_cta(99);
    std::mt19937 rng(0x96107u);
    for (unsigned i = 1; i <= 1024; ++i) {
        const unsigned cta = rng() % 3;
        const unsigned warp = rng() % 3;
        const unsigned lane = rng() % 4;
        const unsigned kind = rng() % 12;
        const bool write = (rng() & 1u) != 0;
        auto access = kind < 3 ? flag(cta, warp, i, write, write ? "release" : "acquire")
                               : payload(cta, warp, i, write, 4 * (rng() % 8));
        access.lane = lane;
        if (kind >= 9) access.space = AddressSpace::kShared;
        if (kind == 11) access.mnemonic = "LDGSTS";
        if (i % 7 == 0) {
            epochs.cta_barrier(cta, cta, {0, 1, 2});
            full.cta_barrier(cta, cta, {0, 1, 2});
        }
        CHECK_EQ(epochs.observe(access).size(), full.observe(access).size());
    }
    CHECK(!epochs.reports().empty());
    CHECK(epochs.reports_to_json() == full.reports_to_json());
}

TEST(strong_access_requires_matched_scope_and_complete_overlap) {
    RaceDetector d;
    d.set_enabled(true);
    CHECK(d.observe(flag(0, 0, 1, true)).empty());
    CHECK(d.observe(flag(1, 0, 2, false)).empty());
    CHECK(d.observe(flag(2, 0, 3, true)).empty());  // WAR and WAW are both scoped
    CHECK_EQ(d.observe(flag(3, 0, 4, false, "strong", "cta")).size(), 1u);
    CHECK_EQ(d.observe(flag(5, 0, 5, false, "weak")).size(), 1u);
    auto partial = flag(4, 0, 6, false);
    partial.byte_begin += 2;
    CHECK_EQ(d.observe(partial).size(), 1u);
}

TEST(disabled_detector_records_no_publication_or_shadow) {
    RaceDetector d;
    d.observe(payload(0, 0, 1, true));
    d.atomic_rmw(flag(0, 0, 2, true, "release"));
    d.cta_barrier(0, 0, {0, 1});
    d.set_enabled(true);
    CHECK(d.observe(flag(1, 0, 3, false, "weak")).empty());
    CHECK(d.observe(payload(1, 0, 4, false)).empty());
}

TEST(strong_flag_fence_snapshot_wait_mask_and_scope) {
    using enum semu::RaceFence;
    for (unsigned variant = 0; variant < 7; ++variant) {
        RaceDetector d;
        d.set_enabled(true);
        d.observe(payload(1, 0, 1, true));
        d.issue_fence(1, 1, 0, variant == 1 ? "cta" : "gpu", variant == 2 ? 2 : 1,
                      kMembar, 0);
        d.observe(payload(1, 0, 2, true, 4));
        d.observe(flag(1, 0, 3, true));
        d.observe_issued(flag(0, 0, 4, false), 3);
        d.issue_fence(0, 0, 0, variant == 3 ? "cta" : "gpu", variant == 4 ? 2 : 1,
                      variant == 5 ? kLocalWait : kInvalidate, variant == 6 ? 4 : 8);
        CHECK_EQ(d.observe(payload(0, 0, 5, false)).size(), variant ? 1u : 0u);
        // Even the valid handshake cannot publish a write after the first fence.
        CHECK_EQ(d.observe(payload(0, 0, 6, false, 4)).size(), 1u);
    }
}

TEST(strong_local_wait_and_relaxed_fence_pair) {
    using enum semu::RaceFence;
    for (auto kind : {kLocalWait, kMembar}) {
        RaceDetector d;
        d.set_enabled(true);
        d.observe(payload(0, 0, 1, true));
        d.fence(0, 0, 0, "cta");
        d.observe(flag(0, 0, 2, true, "relaxed", "sm"));
        d.observe_issued(flag(0, 1, 3, false, "relaxed", "sm"), 5);
        d.issue_fence(0, 0, 1, "cta", 1, kind, kind == kMembar ? 0 : 32);
        CHECK(d.observe(payload(0, 1, 4, false)).empty());
        CHECK_EQ(d.observe(payload(0, 2, 5, false)).size(), 1u);
    }
}

TEST(shared_flag_requires_release_whole_word_and_matching_wait) {
    using enum semu::RaceFence;
    for (unsigned variant = 0; variant < 6; ++variant) {
        RaceDetector d;
        d.set_enabled(true);
        auto st = mk(0, 0, 0, 0, 2, 32, 16, 20, true, AddressSpace::kShared);
        auto ld = mk(0, 0, 1, 0, 3, 48, 16, 20, false, AddressSpace::kShared);
        st.mnemonic = "STS";
        ld.mnemonic = "LDS";
        if (variant == 2) ld.byte_begin += 2;
        if (variant == 4) ld.mnemonic = "LDSM";
        if (variant == 5) {
            st.set_shared_owner(1);
            ld.set_shared_owner(1);
        }
        d.observe(payload(0, 0, 1, true));
        if (variant != 1) d.fence(0, 0, 0, "cta");
        d.observe(st);
        CHECK_EQ(d.observe_issued(ld, 2).size(), variant == 0 || variant == 3 ? 0u : 1u);
        d.issue_fence(0, 0, 1, "sm", 1, kLocalWait, variant == 3 ? 2 : 4);
        CHECK_EQ(d.observe(payload(0, 1, 4, false)).size(), variant ? 1u : 0u);
        st.warp = 2;
        st.instruction = 5;
        d.fence(0, 0, 2, "cta");
        CHECK(!d.observe(st).empty()); // stores to a shared flag still conflict
    }
}

TEST(strong_overwrite_breaks_observation_but_rmw_can_relay) {
    for (unsigned variant = 0; variant < 5; ++variant) {
        RaceDetector d;
        d.set_enabled(true);
        d.observe(payload(0, 0, 0, true, 4));
        d.observe(payload(0, 0, 1, true));
        d.observe(flag(0, 0, 2, true, "release"));
        auto middle = flag(1, 0, 3, true);
        if (variant == 1) middle.byte_begin += 2;
        if (variant >= 2) {
            middle.is_atomic = true;
            middle.atomic_op = variant == 3 ? "REDG" : "ATOMG";
        }
        if (variant == 4) middle.scope = "cta";
        d.observe(middle);
        d.observe(flag(2, 0, 4, false, "acquire"));
        CHECK_EQ(d.observe(payload(2, 0, 5, false)).size(), variant == 2 || variant == 3 ? 0u : 1u);
        // A relaxed RMW can extend the release sequence without acquiring.
        CHECK_EQ(d.observe(payload(1, 0, 6, false)).size(), 1u);
        d.fence(1, 1, 0, "gpu");
        // The second payload word avoids deduplication with the earlier read.
        CHECK_EQ(d.observe(payload(1, 0, 7, false, 4)).size(), variant == 2 ? 0u : 1u);
    }
}

int main(int argc, char** argv) {
    (void)argc;
    (void)argv;
    int failures = semu_test::run_all("semu-race");
    if (failures == 0) {
        std::fprintf(stdout, "[  PASSED  ] all semu race tests\n");
    }
    return failures == 0 ? 0 : 1;
}
