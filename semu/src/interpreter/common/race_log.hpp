// Per-worker, issue-ordered race replay. Noncooperative single-CTA
// launches can feed the detector directly and never allocate a RaceLog.
#pragma once

#include <cstdint>
#include <deque>
#include <memory>
#include <optional>
#include <set>
#include <span>
#include <string>
#include <tuple>
#include <variant>

#include <semu/memory/race_detector.hpp>

namespace semu {

class RaceLog {
    // One copy of the strings and access policy per distinct site, even
    // for an instruction in a persistent loop. A PC can name multiple
    // sites, e.g. the two sides of LDGSTS and different DSM destinations.
    static auto site_key(const RaceAccess& a) {
        return std::tie(a.pc, a.space, a.alloc_id.id, a.generation, a.is_write,
                        a.is_atomic, a.mem_order, a.scope, a.mnemonic, a.atomic_op,
                        a.order_scope_ok);
    }
    struct SiteLess {
        bool operator()(const RaceAccess& a, const RaceAccess& b) const {
            return site_key(a) < site_key(b);
        }
    };

    struct Access {
        const RaceAccess* site;
        std::uint64_t instruction, begin, end;
        std::uint32_t warp, lane;
        unsigned write_sb;
        std::optional<GridSync> grid;
    };
    struct Fence {
        std::uint32_t warp, mask;
        unsigned waits;
        RaceFence kind;
        std::string scope;
    };

public:
    struct Entry {
        std::uint32_t cta, sm;
        std::variant<Access, Fence, MbarrierSync> payload;
        void apply(RaceDetector& detector, std::unique_ptr<GridBarrierClock>& grid) const;
    };

    // Stable references into a node-based set survive ownership transfer
    // from an interpreter to the launching thread. Copies would alias it.
    RaceLog() = default;
    RaceLog(RaceLog&&) = default;
    RaceLog& operator=(RaceLog&&) = default;
    RaceLog(const RaceLog&) = delete;
    RaceLog& operator=(const RaceLog&) = delete;

    void access(const RaceAccess& a, unsigned write_sb, std::optional<GridSync> grid) {
        if (!last_ || site_key(*last_) != site_key(a)) last_ = &*sites_.insert(a).first;
        ordered_ |= grid.has_value() || a.cta != a.shared_owner();
        events_.push_back({a.cta, a.sm, Access{last_, a.instruction, a.byte_begin,
                                              a.byte_end, a.warp, a.lane, write_sb, grid}});
    }
    void fence(std::uint32_t cta, std::uint32_t sm, std::uint32_t warp,
               std::uint32_t mask, const char* scope, RaceFence kind, unsigned waits) {
        events_.push_back({cta, sm, Fence{warp, mask, waits, kind, scope}});
    }
    void mbarrier(const MbarrierSync& sync) {
        ordered_ |= sync.cta != sync.owner;
        events_.push_back({sync.cta, sync.sm, sync});
    }

    bool issue_order() const { return ordered_; }
    using value_type = Entry;
    auto size() const { return events_.size(); }
    auto begin() const { return events_.begin(); }
    auto end() const { return events_.end(); }

private:
    std::set<RaceAccess, SiteLess> sites_;
    const RaceAccess* last_ = nullptr;
    // Deque growth never transiently duplicates a large worker log.
    std::deque<Entry> events_;
    bool ordered_ = false;
};

void replay_race_logs(RaceDetector& detector, std::span<RaceLog> logs,
                      bool ordered_exchange = false);

}  // namespace semu
