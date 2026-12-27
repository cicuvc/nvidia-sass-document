// mbarrier logical model (SIM_PLAN Phase 9 subset).

#include <semu/tensor/mbarrier.hpp>

#include <sstream>

namespace semu {
namespace {

MbarrierResult update(MbarrierState* s, std::uint32_t inc,
                      std::uint64_t tx_delta, bool tx_is_complete, bool drop) {
    MbarrierResult r;
    if (!s || !s->initialized) {
        r.fault = true;
        r.error = "mbarrier not initialized";
        return r;
    }
    if (s->corrupted) {
        r.fault = true;
        r.error = "mbarrier corrupted (out-of-range prior completion)";
        return r;
    }
    if (s->invalid) {
        r.fault = true;
        r.error = "mbarrier invalidated (CCTL.IV)";
        return r;
    }
    r.old_word = s->encode();
    if (s->locked || inc > s->pending || (drop && inc > s->expected)) {
        s->locked = true;
        r.fault = true;
        r.error = "mbarrier locked or over-arrival";
        return r;
    }
    // PTX v0 tx-count is signed. A remote multicast may complete before
    // the destination CTA executes its own arrive.expect_tx. A physical
    // SYNCS.LD then exposes a positive field (negated logical balance).
    constexpr std::int64_t limit = 0xfffff;
    if (tx_delta > limit ||
        (tx_is_complete ? s->pending_tx < -limit + static_cast<std::int64_t>(tx_delta)
                        : s->pending_tx > limit - static_cast<std::int64_t>(tx_delta))) {
        r.error = "mbarrier transaction count out of range";
        if (tx_is_complete) {
            // GB202 A0TR(64), A0TX(0xffffffc0) faults on the next probe.
            s->corrupted = true;
            r.ok = true;
        } else {
            r.fault = true;
        }
        return r;
    }
    r.ok = true;
    const auto delta = static_cast<std::int64_t>(tx_delta);
    s->pending_tx += tx_is_complete ? -delta : delta;
    s->pending -= inc;
    if (drop) s->expected -= inc;

    // Phase completion: pending arrivals == 0 AND pending tx == 0.
    if (s->pending == 0 && s->pending_tx == 0) {
        s->phase ^= 1;
        s->pending = s->expected;  // reload for the next phase
        r.completion.completed = true;
        r.completion.new_phase = s->phase;
    }
    return r;
}

}  // namespace

MbarrierResult mbarrier_arrive(MbarrierState* s, std::uint32_t inc,
                               std::uint64_t tx_delta, bool tx_is_complete) {
    return update(s, inc, tx_delta, tx_is_complete, false);
}

MbarrierResult mbarrier_arrive_drop(MbarrierState* state, std::uint32_t count,
                                    std::uint64_t expected_bytes) {
    return update(state, count, expected_bytes, false, true);
}

MbarrierResult mbarrier_phasechk(const MbarrierState& s,
                                 std::uint32_t parity) {
    MbarrierResult r;
    if (!s.initialized) {
        r.fault = true;
        r.error = "mbarrier not initialized";
        return r;
    }
    if (s.corrupted) {
        r.fault = true;
        r.error = "mbarrier corrupted (out-of-range prior completion)";
        return r;
    }
    r.ok = true;
    r.old_word = s.encode();
    // Inval / Locked: the barrier stops completing; phasechk stays false.
    if (s.invalid || s.locked) {
        r.predicate = false;
        return r;
    }
    r.predicate = (s.phase != (parity & 1));
    return r;
}

void mbarrier_invalidate(MbarrierState* s) {
    if (s) s->invalid = true;
}

std::string describe_mbarrier(const MbarrierState& s) {
    std::ostringstream os;
    if (!s.initialized) return "uninitialized";
    os << "expected=" << s.expected << " pending=" << s.pending
       << " tx=" << s.pending_tx << " phase=" << s.phase
       << (s.invalid ? " INVALID" : "")
       << (s.locked ? " LOCKED(over-arrival)" : "")
       << (s.corrupted ? " CORRUPTED(tx-range)" : "");
    return os.str();
}

}  // namespace semu
