#pragma once

#include <semu/exec/mechanism.hpp>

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
public:
    struct Issue {
        int owner = 0;
        std::uint64_t issuer = 0;
        std::uint64_t pc = 0;
        std::uint64_t ready = 0;
        TmemAccess kind{};
        bool pair = false;
        bool copy4 = false;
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

        // PTX 9.7.18.6.2. Shape equality for an accumulator is tested
        // using the full sorted footprint supplied by MatrixExecutor.
        bool ordered_before(const Issue& next) const {
            using enum TmemAccess;
            if (issuer != next.issuer || pair != next.pair) return false;
            switch (kind) {
                case kLoad: return next.kind == kStore;
                case kStore: return next.kind == kLoad || next.kind == kStore;
                case kInput:
                    return next.kind == kResult || next.kind == kCopy || next.kind == kShift;
                case kAccumulator:
                case kResult:
                    return (next.kind == kAccumulator || next.kind == kResult) &&
                           addresses == next.addresses;
                case kCopy:
                    return next.kind == kInput &&
                           (copy4 || addresses.front() == next.addresses.front());
                case kShift:
                    return next.kind == kInput || (next.kind == kCopy && next.copy4);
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
                if (hazard == HazardKind::kRaw) {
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
