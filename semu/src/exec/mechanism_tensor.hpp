#pragma once

#include "mechanism_internal.hpp"

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <span>
#include <unordered_map>
#include <utility>
#include <vector>

namespace semu::mechanism_detail {

// TMEM operations are pipelined only for specific producer/consumer
// operand pairs. Physical addresses identify the owning CTA's cells,
// while the issuing warp identifies the pipeline (including .2CTA work).
class TensorPipeline {
    static constexpr unsigned read_clock_gap = 5;
    static constexpr unsigned pair_phase = 18;

public:
    struct Timing {
        unsigned latency;
        unsigned first_pair = 0;  // relative to service start
        unsigned interval = 0;    // zero keeps the ordinary pipe interval
        unsigned turnaround = 0;  // extra delay for reuse of a WS buffer ID
        unsigned shared_waves = 0; // 128-byte shared operand reads
    };

    // B200 b200_mio_admission_depth.md: six 7-clock intervals followed
    // by one 15-clock interval. At that cadence the seventh producer
    // receives its first credit at 6*7 + (15-7), independent of N.
    static constexpr unsigned credit_return = 50;

    // Equivalent service times from tcgen05_ws_sass_throughput.md.
    // The measured dense BF16 shapes have 32 bytes/input row or column,
    // 128 input bytes/clock and 256 output elements/clock. Other kinds,
    // sparse and paired jobs extrapolate this per-SM cost.
    static Timing timing(const Plan& plan, std::span<const std::uint32_t> ur) {
        const auto& probe = plan.tmem;
        if (probe.columns) {
            const auto base = probe.base < ur.size() ? ur[probe.base] : 0;
            const auto odd = (base & 1u) ^ probe.odd_offset;
            // B200 ordinary transfers touch one aligned pair of columns
            // per clock. Each 16dp256bit phase uses a single bank instead.
            const unsigned beats = probe.same_parity ? probe.columns : (probe.columns + odd + 1) / 2;
            Timing transfer{plan.timing.result_latency};
            if (!plan.custom_interval) transfer.interval = beats;
            if (!plan.custom_latency) {
                // The measured clock-to-clock span is 23 + beats for LDTM.
                // Subtract the pre-read stall of 5 and the wait NOP's 8.
                if (plan.collector == Collector::kTmemLoad) transfer.latency = 10 + beats;
                else transfer.latency = std::max(transfer.latency, beats + plan.timing.read_latency);
            }
            return transfer;
        }
        if (probe.descriptor >= ur.size()) return {plan.timing.result_latency};
        const auto d = ur[probe.descriptor];
        const unsigned ctas = 1 + unsigned(plan.tmem_pair);
        const unsigned m = (probe.scaled ? (d >> 27 & 3) * 128 : (d >> 24 & 31) * 16) / ctas;
        const unsigned n = (d >> 17 & 63) * 8;
        if (m == 0 || n == 0 || m > 128 || n > 256) return {plan.timing.result_latency};
        const unsigned a = probe.tmem_a || (!probe.ws && probe.reuse) ? 0 : m;
        const unsigned b = probe.ws && probe.reuse ? 0 : (d & 4 ? 2 : 1) * n / ctas;
        Timing timing{plan.timing.result_latency};
        timing.interval = std::max(m * n / 256, (a + b) / 4);
        // The B200 contention experiment used a dense, single-CTA MMA.
        // For shared A, a collector hit removes the entire A read.
        if (!plan.custom_interval && !plan.tmem_pair && !probe.ws && !(d & 4))
            timing.shared_waves = (a + b) / 4;
        if (probe.ws && probe.reuse) {
            // Small WS tiles retain a service floor even when all B
            // data is reused. Rotating buffer IDs does not remove it.
            if (probe.tmem_a) timing.interval = std::max(timing.interval, 9u);
            else if (n == 64) timing.interval = std::max(timing.interval, m / 4 + 7);
            else if (m == 32 && n == 128) timing.interval = 18;
        } else if (probe.ws) {
            if (probe.tmem_a) timing.turnaround = m == 128 ? 10 : 12;
            else if (m == 32) timing.turnaround = 4;
            else if (m == 128 && n >= 128) timing.turnaround = 10;
        }
        // tcgen05_as_tmem_snapshot.md reports +223 from the first
        // post-MMA clock to the completion poll for the 128-cycle tile.
        // Use that 97-clock residual as an upper-bound estimate elsewhere.
        if (!plan.custom_latency) timing.latency = timing.interval + 97;
        if (plan.custom_interval) {
            timing.interval = plan.timing.issue_interval;
            timing.turnaround = 0;
        }
        constexpr auto bf16_m128n256k16 = (8u << 24) | (32u << 17) | 0x490u;
        if (!plan.custom_latency && probe.measured_as && d == bf16_m128n256k16) {
            // The measured phase is pre-LDTM clock minus post-MMA
            // clock. The two clock reads are modeled at -5 and +2.
            timing.first_pair = 2 + pair_phase + read_clock_gap;
        }
        return timing;
    }

    // AS M128N256K16 with TMEM A reads B one N8 group at a time. The
    // two K8 halves have distinct STS sensitivity in the B200 probe.
    // See notes/sm100/arch/tcgen05_as_b_staging.md, measured against
    // the first post-MMA clock. The writer issues 5 after its clock.
    static std::uint64_t source_ready(std::uint64_t first_pair, unsigned n, unsigned k) {
        const auto post = first_pair - pair_phase - read_clock_gap;
        const auto limit = post + 5 + (n / 8) * 2 + 1;
        const auto lead = k < 8 ? 9u : 8u;
        // N0 can precede service. Clamp only at the launch epoch so
        // queued operations still protect N0 while awaiting admission.
        return limit > lead ? limit - lead : 0;
    }

    struct Issue {
        int owner = 0;
        std::uint64_t issuer = 0;
        std::uint64_t pc = 0;
        std::uint64_t ready = 0;
        TmemAccess kind{};
        bool pair = false;
        bool copy4 = false;
        std::uint64_t first_pair = 0;
        std::uint64_t tensor_start = 0;
        bool observed_load = false;
        std::vector<std::uint32_t> addresses;
        std::vector<std::uint32_t> before;

        bool writes() const {
            using enum TmemAccess;
            return kind == kStore || kind == kResult || kind == kCopy || kind == kShift;
        }
        // A shift moves row i+1 into i inside each 32-row partition.
        // The first row is write-only and the last row is read-only.
        bool writes(std::uint32_t address) const {
            return writes() && (kind != TmemAccess::kShift || ((address >> 16) & 31) != 31);
        }
        bool reads(std::uint32_t address) const {
            return !writes() || (kind == TmemAccess::kShift && ((address >> 16) & 31) != 0);
        }

        // A contiguous LDTM also progresses one pair per clock. An odd
        // x2 start can return both new words even at a phase when two
        // independent x1 reads of these columns disagree.
        bool visible_to(const Issue& next, std::uint32_t address) const {
            if (!first_pair || !next.observed_load) return false;
            const auto col = address & 0xffff;
            const auto dest = addresses.front() & 0xffff;
            const auto src = next.addresses.front() & 0xffff;
            if (col < dest || col < src) return false;
            const auto beat = col / 2 - src / 2;
            // An observer behind an earlier transfer samples its first
            // pair on service, though the race is diagnosed at issue.
            return next.first_pair + beat >= first_pair + (col - dest) / 2;
        }

        // PTX 9.7.18.6.2. Shape equality for an accumulator is tested
        // using the full sorted footprint supplied by MatrixExecutor.
        bool ordered_before(const Issue& next) const {
            using enum TmemAccess;
            if (issuer != next.issuer || pair != next.pair) return false;
            const bool input = next.kind == kInput || next.kind == kScale;
            switch (kind) {
                case kLoad: return next.kind == kStore;
                case kStore: return next.kind == kLoad || next.kind == kStore;
                case kInput:
                case kScale:
                    return next.kind == kResult || next.kind == kCopy || next.kind == kShift;
                case kAccumulator:
                case kResult:
                    return (next.kind == kAccumulator || next.kind == kResult) &&
                           addresses == next.addresses;
                case kCopy:
                    // PTX does not guarantee forwarding to C or D.
                    // Gluon initializes C with a stream of UTCCPs.
                    // Its first MMA can issue early, yet reach the
                    // tensor unit only after the last write completes.
                    if (next.kind == kAccumulator || next.kind == kResult)
                        return ready <= next.tensor_start;
                    if (!input) return false;
                    if (copy4 || addresses.front() == next.addresses.front()) return true;
                    // A 256-column B scale vector consists of two 128-value
                    // groups. Gluon issues separate 4x32dp128bit copies to
                    // the two block addresses before a single scaled MMA.
                    return next.kind == kScale && addresses.size() == 128 * 4 &&
                           next.addresses.size() > 128 * 4 &&
                           addresses.front() == next.addresses.front() + 4;
                case kShift:
                    return input || (next.kind == kCopy && next.copy4);
            }
            return false;
        }
    };

    template <class Report>
    void access(Issue issue, std::span<std::uint32_t> words, std::uint64_t now,
                HazardPolicy policy, Report report) {
        auto& dst = issue.addresses;
        if (dst.empty()) return;
        std::sort(dst.begin(), dst.end());
        dst.erase(std::unique(dst.begin(), dst.end()), dst.end());
        const auto cell = [&](std::uint32_t address) {
            const auto row = address >> 16;
            const auto col = address & 0xffff;
            assert(col < 512 && row * 512 + col < words.size());
            return words.data() + row * 512 + col;
        };
        auto& pending = live_[issue.owner];
        std::erase_if(pending, [now](const Issue& op) { return op.ready <= now; });
        for (const auto& prior : pending) {
            const auto& src = prior.addresses;
            if ((!prior.writes() && !issue.writes()) || src.back() < dst.front() ||
                dst.back() < src.front() || prior.ordered_before(issue)) continue;
            // One diagnostic per conflicting transaction. kStale still
            // needs every overlapping word, including packed transfers.
            bool reported = false;
            std::size_t i = 0, j = 0;
            while (i < src.size() && j < dst.size()) {
                if (src[i] < dst[j]) { ++i; continue; }
                if (dst[j] < src[i]) { ++j; continue; }
                const auto address = src[i];
                if (!prior.writes(address) && !issue.writes(address)) {
                    ++i;
                    ++j;
                    continue;
                }
                const auto hazard = !prior.writes(address) ? HazardKind::kWar :
                                    issue.reads(address) ? HazardKind::kRaw : HazardKind::kWaw;
                if (!reported) report(hazard, src[i], prior.pc, prior.ready);
                reported = true;
                if (policy != HazardPolicy::kStale) break;
                // The preimage of the oldest outstanding write is the
                // visible value. Restore the latest value after this issue.
                if (hazard == HazardKind::kRaw && !prior.visible_to(issue, address)) {
                    auto* ptr = cell(address);
                    if (restore_.try_emplace(ptr, Saved{*ptr}).second) *ptr = prior.before[i];
                }
                ++i;
                ++j;
            }
        }
        if (policy == HazardPolicy::kStale && issue.writes()) {
            issue.before.reserve(dst.size());
            for (auto address : dst) {
                auto* ptr = cell(address);
                auto saved = restore_.find(ptr);
                issue.before.push_back(saved == restore_.end() ? *ptr : saved->second.value);
                // If D aliases a read operand, keep the new result.
                if (saved != restore_.end() && issue.writes(address)) saved->second.overwritten = true;
            }
        }
        // All operand checks in one instruction see the same older set.
        issuing_.push_back(std::move(issue));
    }

    void finish(bool success) {
        for (const auto& [ptr, saved] : restore_)
            if (!success || !saved.overwritten) *ptr = saved.value;
        restore_.clear();
        if (success)
            for (auto& issue : issuing_)
                live_[issue.owner].push_back(std::move(issue));
        issuing_.clear();
    }

private:
    struct Saved {
        std::uint32_t value;
        bool overwritten = false;
    };
    std::unordered_map<int, std::vector<Issue>> live_;
    std::vector<Issue> issuing_;
    std::unordered_map<std::uint32_t*, Saved> restore_;
};

}  // namespace semu::mechanism_detail
