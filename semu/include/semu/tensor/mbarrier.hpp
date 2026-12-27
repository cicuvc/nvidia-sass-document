#pragma once

// Shared-memory mbarrier logical model (SIM_PLAN Phase 9 subset).
//
// The mbarrier is a 64-bit word in shared memory at a barrier address.  Its
// bit layout (authoritative, Phase 9 subset fix):
//
//   bit0       reserved
//   bits[1:20]  Expected  (int20 two's complement of the per-phase arrival
//                          count, i.e. init(n) stores (0x100000 - n) & 0xFFFFF)
//   bits[21:41] tx        (int21 two's complement of outstanding transaction
//                          bytes: expect_tx subtracts bytes from this field,
//                          TMA/complete_tx adds bytes back toward zero)
//   bit42       Lock/poison (normally zero; injecting one makes the next
//                            mbarrier operation fault on real sm_120)
//   bits[43:62] Arrive    (int20 two's complement of the remaining arrivals in
//                          the current phase)
//   bit63       Phase     (current phase parity)
//
// Observations (verified on sm_120 after SYNCS.CCTL.IV evicted the mbarrier
// cache entry to shared memory; tests/asm_construct/test_mbarrier_state.py):
//
//   init(n)    -> phase 0 expects n arrivals; pending arrivals = n; pending
//                 tx = 0.  init(0) writes a word with bit63 already SET, so
//                 phase 0 is immediately complete (the parity reads as 1).
//   arrive     -> pending arrivals -= 1; when the pending arrivals reach 0
//                 AND the pending tx reaches 0 the phase completes: the
//                 parity bit flips and the arrival count reloads to n.
//   arrive     -> arriving when the current phase's arrivals are already
//                 satisfied (over-arrival) FAULTS.  The logical model marks
//                 it locked/permanently stuck; the device boundary is
//                 verified (init(0) then arrive traps), but a natural
//                 transient write of physical bit42 was not observed.
//   expect_tx  -> pending tx += k (A0TR / A1TR tx part).
//   complete_tx-> pending tx -= k. A completion can precede expect_tx.
//                 The v0 balance is signed, in [-0xfffff, 0xfffff].
//                 An invalid completion operand (e.g. 0xffffffc0) can
//                 corrupt the barrier and fault on the next operation.
//   A phase completes only when BOTH the arrivals and the tx drain to zero.
//   phasechk(parity P) is TRUE iff the phase with parity P has completed,
//   i.e. iff the current phase parity != P.  On a Locked / CCTL.IV barrier
//   the phase never completes (predicate stays false) / phasechk returns
//   false.  On a corrupted barrier the next op faults.
//
// The module keeps the LOGICAL fields (expected / pending / pending_tx /
// phase / locked / invalid) authoritative and provides encode/decode so the
// SYNCS.LD observes the live word. Only CCTL writeback / eviction makes a
// cached change visible to an ordinary LDS.

#include <cstdint>
#include <string>

namespace semu {

// Encoding constants (authoritative Phase 9 subset bit layout).
constexpr std::uint64_t kMbarrierPhaseBit = 1ULL << 63;
constexpr std::uint64_t kMbarrierLockBit = 1ULL << 42;

struct MbarrierState {
    bool initialized = false;
    bool invalid = false;   // CCTL.IV: stops completing; phasechk false
    bool corrupted = false; // out-of-range completion (next op traps)
    bool locked = false;    // over-arrival: barrier permanently stuck
    std::uint32_t expected = 0;    // arrivals needed per phase (n)
    std::uint32_t pending = 0;     // remaining arrivals in current phase
    std::int64_t pending_tx = 0;   // expected bytes minus completed bytes
    std::uint32_t phase = 0;       // current phase parity (0/1)
    bool reserved = false;         // preserve bit 0 across ordinary EXCH / CAS

    // Encode the logical state to the shared 64-bit word per the
    // authoritative layout above.
    std::uint64_t encode() const {
        std::uint64_t w = reserved;
        const std::uint64_t expected_field =
            (static_cast<std::uint64_t>(0x100000) - expected) & 0xFFFFF;
        const std::uint64_t arrive_field =
            (static_cast<std::uint64_t>(0x100000) - pending) & 0xFFFFF;
        w |= expected_field << 1;
        const auto tx_field = (0ULL - static_cast<std::uint64_t>(pending_tx)) & 0x1FFFFF;
        w |= tx_field << 21;
        if (locked) w |= kMbarrierLockBit;
        w |= arrive_field << 43;
        if (phase) w |= kMbarrierPhaseBit;
        return w;
    }

    // Seed from an init word written by mbarrier.init (SYNCS.EXCH.64 / a
    // plain STS.32 pair).  The count field at bits[1:20] is the complement
    // form, so expected = (0x100000 - field) & 0xFFFFF.  At initialization
    // the arrival count starts equal to the expected count and no tx is
    // outstanding; the parity comes from bit63.  init(0) stores a word whose
    // bit63 is already SET (0x100000 << 43 has bit63 high), so the parity of
    // the immediately-complete phase 0 reads as 1 — no extra flip is needed.
    static MbarrierState from_init_word(std::uint64_t w) {
        MbarrierState s;
        s.initialized = true;
        s.invalid = false;
        s.corrupted = false;
        s.locked = (w >> 42) & 1;
        const std::uint64_t count_field = (w >> 1) & 0xFFFFF;
        const std::uint64_t expected =
            (static_cast<std::uint64_t>(0x100000) - count_field) & 0xFFFFF;
        s.expected = static_cast<std::uint32_t>(expected);
        s.pending = s.expected;
        s.pending_tx = 0;
        s.phase = (w >> 63) & 1;
        return s;
    }

    // Restore an in-progress barrier, or retain an arbitrary word exchanged
    // by a uniform shared atomic. Do not reset an existing phase's progress.
    static MbarrierState from_storage_word(std::uint64_t w) {
        auto s = from_init_word(w);
        s.reserved = (w & 1) != 0;
        s.pending = (0x100000u - static_cast<std::uint32_t>(w >> 43)) & 0xfffffu;
        const auto tx = (0x200000u - static_cast<std::uint32_t>(w >> 21)) & 0x1fffffu;
        s.pending_tx = static_cast<std::int64_t>(tx) - ((tx & 0x100000u) ? 0x200000 : 0);
        return s;
    }
};

// A completed-phase notification (produced by arrive/complete_tx/expect_tx
// when a phase flips).  Consumers (the debugger / profiler / interpreter)
// use it to report async completion.
struct MbarrierCompletion {
    bool completed = false;   // a phase completed on this op
    std::uint32_t new_phase = 0;
};

// One mbarrier's operation outcomes: the resulting predicate (phasechk) or
// the token (arrive returns the OLD state word), plus any phase flip.
struct MbarrierResult {
    bool ok = false;             // op succeeded (no trap)
    bool fault = false;          // structured fault (uninitialized / corrupt
                                 // / over-arrival / invalidated)
    std::string error;           // fault message when fault
    std::uint64_t old_word = 0;  // arrive token / phasechk reads
    bool predicate = false;      // phasechk result
    MbarrierCompletion completion;
};

// Apply one arrival: `inc` arrivals (+1 or +R) and `tx_delta` tx bytes
// (A1TR: +R; A1T0: 0; ART0: +R arrivals only; A0TR/A0TX: tx only).  The
// `is_complete_tx` flag selects complete_tx (subtract) vs expect_tx (add).
// Returns the old word and any phase flip. OLDSTATE tokens only guarantee
// the high word. The low half for TMASK is supplied by the issuing warp.
MbarrierResult mbarrier_arrive(MbarrierState* s, std::uint32_t inc,
                               std::uint64_t tx_delta, bool tx_is_complete);

// SYNCS.ARRIVE.OPTOUT also drops the arrival count from subsequent phases.
MbarrierResult mbarrier_arrive_drop(MbarrierState* state, std::uint32_t count,
                                    std::uint64_t expected_bytes = 0);

// Completion-side update. UTCBAR contributes an arrival, a TMA transaction
// completes bytes with arrivals=0. Both update the same cached phase.
inline MbarrierResult mbarrier_notify(MbarrierState* state,
                                      std::uint32_t arrivals = 1,
                                      std::uint64_t completed_bytes = 0) {
    return mbarrier_arrive(state, arrivals, completed_bytes, true);
}

// phasechk / try_wait.parity: `parity` is the PTX parity (0/1); returns
// predicate = (current phase != parity) when the barrier is valid and
// initialized, false when invalid/locked, fault when uninitialized/corrupted.
MbarrierResult mbarrier_phasechk(const MbarrierState& s, std::uint32_t parity);

// CCTL.IV invalidate.
void mbarrier_invalidate(MbarrierState* s);

std::string describe_mbarrier(const MbarrierState& s);

}  // namespace semu
