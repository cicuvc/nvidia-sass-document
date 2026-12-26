// Happens-before vector clock (Phase 6 Step 2D).

#include <semu/core/hb_clock.hpp>

#include <sstream>

namespace semu {

HbClock::Entries& HbClock::writable() {
    if (!base_) base_ = std::make_shared<Entries>();
    else if (base_.use_count() > 1) base_ = std::make_shared<Entries>(*base_);
    return *base_;
}

void HbClock::tick(RaceActor actor) {
    if (latest_ && actor != actor_) {
        writable()[actor_] = latest_;
        latest_ = 0;
    }
    latest_ = epoch(actor) + 1;
    actor_ = actor;
}

void HbClock::include(RaceActor actor, std::uint64_t value) {
    if (value <= epoch(actor)) return;
    if (latest_ && actor == actor_) latest_ = value;
    else writable()[actor] = value;
}

void HbClock::merge(const HbClock& other) {
    if (this == &other) return;
    if (other.base_ && base_ != other.base_) {
        // A barrier usually publishes a superset to every participant.
        // The merged clock can be shared by all of them until another
        // synchronization changes a component.
        if (!other.latest_ && (!base_ || base_->size() <= other.base_->size()) &&
            other.dominates(*this)) {
            *this = other;
            return;
        }
        for (const auto& [a, e] : *other.base_) include(a, e);
    }
    if (other.latest_) include(other.actor_, other.latest_);
}

void HbClock::acquire(RaceActor actor, const HbClock& other) {
    tick(actor);
    merge(other);
}

std::uint64_t HbClock::epoch(RaceActor actor) const {
    if (latest_ && actor == actor_) return latest_;
    if (!base_) return 0;
    auto it = base_->find(actor);
    return it == base_->end() ? 0 : it->second;
}

bool HbClock::dominates(const HbClock& other) const {
    if (other.latest_ && epoch(other.actor_) < other.latest_) return false;
    if (!other.base_ || base_ == other.base_) return true;
    for (const auto& [a, e] : *other.base_)
        if (epoch(a) < e) return false;
    return true;
}

std::string HbClock::to_string() const {
    std::ostringstream o;
    o << "{";
    bool first = true;
    Entries snapshot = base_ ? *base_ : Entries{};
    if (latest_) snapshot[actor_] = latest_;
    for (const auto& [a, e] : snapshot) {
        if (!first) o << ",";
        first = false;
        o << "(" << a.launch << "," << a.sm << "," << a.cta << "," << a.warp
          << "," << a.lane << "):" << e;
    }
    o << "}";
    return o.str();
}

}  // namespace semu
