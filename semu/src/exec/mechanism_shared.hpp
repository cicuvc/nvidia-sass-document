#pragma once

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <map>
#include <optional>
#include <span>
#include <unordered_map>
#include <utility>
#include <vector>

#include <semu/interpreter/interpreter.hpp>

namespace semu::mechanism_detail {

// Per-CTA asynchronous shared transfers. The destination of a transfer
// and the owner of its completion barrier may be different CTAs.
class SharedPipeline {
    using Cycle = std::uint64_t;
    static constexpr unsigned max_fragment = 16;

public:
    struct Notification {
        std::uint64_t pc;
        std::uint32_t offset;
        std::uint32_t arrivals;
        std::uint64_t bytes;
        CtaState* data_owner;
    };

    explicit SharedPipeline(HazardPolicy policy) : delayed_(policy == HazardPolicy::kStale) {}

    void set_callback(Mechanism::MbarrierCallback callback) {
        completed_ = std::move(callback);
    }

    void defer(const CtaState& target, Cycle end, Notification n) {
        if (n.data_owner == &target) n.data_owner = nullptr;
        queues_[target.cta_id][end].notifications.push_back(n);
    }

    // All policies track overlapping bytes. Only stale mode actually
    // delays the write, so only that policy needs to copy the payload.
    bool stage(const MechanismIssue& issuer, int cta, std::uint64_t offset,
               std::span<const std::uint32_t> words, std::uint32_t bytes,
               const AtomicOperation* reduction = nullptr) {
        if (!bytes || bytes > max_fragment || bytes > words.size_bytes()) return false;
        Fragment part{issuer.pc, bytes, false};
        if (reduction) part.reduction = *reduction;
        if (delayed_) std::copy_n(words.begin(), (bytes + 3) / 4, part.value.begin());
        queues_[cta][issuer.completion].fragments.emplace(offset, part);
        return delayed_;
    }

    void source(const MechanismIssue& issuer, std::uint64_t offset, std::uint32_t bytes) {
        if (!bytes || bytes > max_fragment) return;
        queues_[issuer.cta][issuer.completion].fragments.emplace(
            offset, Fragment{issuer.pc, bytes, true});
    }

    // Preview only. The scheduler reevaluates this when another warp
    // arrives. Neither live mbarriers nor race clocks should change.
    Cycle resume(const CtaState& owner, std::uint32_t offset, std::uint32_t phase,
                 Cycle deadline, Cycle now) const {
        const auto live = owner.mbarriers.find(offset);
        if (live == owner.mbarriers.end() || live->second.phase != phase ||
            live->second.invalid || live->second.corrupted) return now;
        const auto queue = queues_.find(owner.cta_id);
        if (queue == queues_.end()) return deadline;
        auto trial = live->second;
        for (const auto& [finish, batch] : queue->second) {
            if (finish >= deadline) break;
            for (const auto& n : batch.notifications) {
                if (n.offset != offset) continue;
                auto r = mbarrier_notify(&trial, n.arrivals, n.bytes);
                if (r.fault || r.completion.completed) return finish;
            }
        }
        return deadline;
    }

    void advance(CtaState& cta, Cycle until) {
        const auto found = queues_.find(cta.cta_id);
        if (found == queues_.end()) return;
        auto& queue = found->second;
        const auto end = queue.upper_bound(until);
        for (auto it = queue.begin(); it != end; ++it) {
            publish(cta, it->second);
            for (const auto& n : it->second.notifications) {
                // Publish data before flipping the phase. Do not visit
                // peer notifications recursively. Two CTAs may each
                // have a pending transfer targeting the other.
                if (n.data_owner) publish_peer(*n.data_owner, it->first);
                auto slot = cta.mbarriers.find(n.offset);
                if (slot == cta.mbarriers.end()) continue;
                auto r = mbarrier_notify(&slot->second, n.arrivals, n.bytes);
                if (r.fault) slot->second.corrupted = true;
                if (r.completion.completed && completed_) completed_(cta, n.offset);
            }
        }
        queue.erase(queue.begin(), end);
        if (queue.empty()) queues_.erase(found);
    }

    template <class Report>
    void reset(CtaState& target, Cycle now, std::uint32_t offset, Report report) {
        advance(target, now);
        auto found = queues_.find(target.cta_id);
        if (found == queues_.end()) return;
        for (auto& [end, batch] : found->second) {
            // An old transfer cannot signal the new barrier. A trap
            // aborts reinitialization and leaves the old transfer live.
            bool trap = false;
            std::erase_if(batch.notifications, [&](const Notification& n) {
                if (n.offset != offset || trap) return false;
                trap = report(n.pc, end);
                return !trap;
            });
            if (trap) return;
        }
    }

    template <class Report>
    void access(CtaState& cta, Cycle now, std::uint64_t offset, std::uint64_t bytes,
                bool write, bool atomic, Report report) {
        advance(cta, now);
        auto found = queues_.find(cta.cta_id);
        if (found == queues_.end()) return;
        const auto from = offset >= max_fragment ? offset - max_fragment + 1 : 0;
        for (const auto& [end, batch] : found->second) {
            for (auto it = batch.fragments.lower_bound(from); it != batch.fragments.end(); ++it) {
                const auto& [start, part] = *it;
                if (start >= offset && start - offset >= bytes) break;
                if (start < offset && offset - start >= part.length) continue;
                if (part.read && !write) continue;
                if (atomic && part.reduction && offset == start && bytes == part.length) continue;
                const auto kind = part.read ? HazardKind::kWar :
                                  write ? HazardKind::kWaw : HazardKind::kRaw;
                if (report(kind, std::max(offset, start), part.pc, end)) return;
            }
        }
    }

private:
    struct Fragment {
        std::uint64_t pc;
        unsigned length;
        bool read;
        MemValue value{};
        std::optional<AtomicOperation> reduction{};
    };
    struct Batch {
        // Search by start address to bound overlap checks on swizzled tiles.
        std::multimap<std::uint64_t, Fragment> fragments;
        std::vector<Notification> notifications;
    };
    std::unordered_map<int, std::map<Cycle, Batch>> queues_;
    Mechanism::MbarrierCallback completed_;
    bool delayed_;

    void publish_peer(CtaState& peer, Cycle until) {
        auto found = queues_.find(peer.cta_id);
        if (found == queues_.end()) return;
        for (auto& [finish, batch] : found->second) {
            if (finish > until) break;
            publish(peer, batch);
        }
    }

    void publish(CtaState& cta, Batch& batch) {
        if (delayed_) {
            for (const auto& [offset, part] : batch.fragments) {
                if (part.read || offset > cta.shared.size() ||
                    part.length > cta.shared.size() - offset) continue;
                if (part.reduction) {
                    // REDAS and UBLKRED.S.S reduce against the value present
                    // at completion, including any earlier atomic writeback.
                    MemValue old{};
                    [[maybe_unused]] auto status = MemoryService::atomic_shared(
                        cta.shared, offset, part.length, *part.reduction, part.value, old);
                    assert(status.ok() && "invalid preflighted shared atomic");
                } else {
                    for (unsigned i = 0; i < part.length; ++i)
                        cta.shared[offset + i] = static_cast<std::uint8_t>(
                            part.value[i / 4] >> (8 * (i % 4)));
                }
            }
        }
        batch.fragments.clear();
    }
};

}  // namespace semu::mechanism_detail
