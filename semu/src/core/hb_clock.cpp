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

void HbClock::merge_from(std::span<HbClock* const> sources) {
    // Neighboring lanes often differ only in their latest local event.
    // Merge each common history once, including every lane's own epoch.
    const Entries* previous = nullptr;
    for (const auto* source : sources) {
        if (previous != source->base_.get()) {
            previous = source->base_.get();
            merge(*source);
        } else if (source->latest_) {
            include(source->actor_, source->latest_);
        }
    }
}

void HbClock::merge_into(std::span<HbClock* const> receivers) const {
    // Unlike a barrier, an acquire must preserve each receiver's private
    // events. Combine only their shared base with the publication, then
    // restore any private component that is still ahead.
    std::shared_ptr<Entries> previous;
    HbClock combined;
    bool first = true;
    for (auto* receiver : receivers) {
        if (first || previous != receiver->base_) {
            first = false;
            previous = receiver->base_;
            combined.base_ = previous;
            combined.merge(*this);
        }
        receiver->base_ = combined.base_;
        if (receiver->latest_ && receiver->latest_ <= combined.epoch(receiver->actor_))
            receiver->latest_ = 0;
    }
}

void HbClock::barrier(std::span<HbClock* const> participants) {
    HbClock joined;
    joined.merge_from(participants);
    for (auto* clock : participants) *clock = joined;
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
