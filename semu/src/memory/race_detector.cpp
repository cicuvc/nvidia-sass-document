// Data-race detector (Phase 6 Step 2D).
//
// FastTrack-style interval shadow: every writer/reader records a vector-clock
// SNAPSHOT at the access; happens-before is a directed test on those
// snapshots, never on a mutable live clock.  WAW (write/write), RAW
// (read-after-write) and WAR (write-after-read) are each checked by comparing
// the new access against the interval's writer and every reader.

#include <semu/memory/race_detector.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <iterator>
#include <sstream>

namespace semu {

namespace {

// Stable serialization of an actor + access for dedup keys and JSON.
std::string actor_str(const RaceAccess& a) {
    return "l" + std::to_string(a.actor().launch) + ":sm" +
           std::to_string(a.actor().sm) + ":c" + std::to_string(a.actor().cta) +
           ":w" + std::to_string(a.actor().warp) + ":L" +
           std::to_string(a.actor().lane);
}

bool is_release_order(const std::string& o) {
    return o == "release" || o == "acq_rel" || o == "sc";
}
bool is_acquire_order(const std::string& o) {
    return o == "acquire" || o == "acq_rel" || o == "sc";
}

// Scopes in the single-device topology form nested domains. Scope tests
// are bilateral. The SASS SM domain can span CTAs resident on that SM.
constexpr int cta_scope = 0, sm_scope = 1, device_scope = 2;

int radius(const std::string& s) {
    if (s.empty() || s == "nosco" || s == "cta") return cta_scope;
    if (s == "sm") return sm_scope;
    if (s == "gpu" || s == "sys" || s == "vc") return device_scope;
    return -1;
}

int distance(const RaceActor& a, const RaceActor& b) {
    if (a.sm != b.sm) return device_scope;
    return a.cta == b.cta ? cta_scope : sm_scope;
}

bool strong(const RaceAccess& a) {
    if (a.order_scope_ok == "race-analysis-unsupported") return false;
    const auto& o = a.mem_order;
    return a.is_atomic || o == "relaxed" || o == "strong" || o == "STRONG" ||
           is_acquire_order(o) || is_release_order(o);
}

// At CTA scope ptxas uses plain STS/LDS for a shared flag. The release
// fence, full-word access and load scoreboard are the observable protocol.
// Keep ordinary shared races, DSM, matrix tiles and async engines separate.
bool local_word(const RaceAccess& a) {
    if (a.space != AddressSpace::kShared || a.cta != a.shared_owner()) return false;
    if (a.mnemonic != (a.is_write ? "STS" : "LDS")) return false;
    const auto bytes = a.byte_end - a.byte_begin;
    return std::has_single_bit(bytes) && bytes <= 16 && !(a.byte_begin & (bytes - 1));
}

bool bulk_proxy(const RaceAccess& a) {
    const auto& op = a.mnemonic;
    return op == "UBLKCP" || op == "UBLKRED" || op == "UTMALDG" || op == "UTMASTG" ||
           op == "UTMAREDG" || op == "CALL.BULK";
}

bool async_proxy(const RaceAccess& a) {
    const auto& op = a.mnemonic;
    return bulk_proxy(a) || op == "STAS" || op == "REDAS" || op == "UGETNEXTWORKID";
}

bool compatible(const RaceAccess& a, const RaceAccess& b) {
    if (!strong(a) || !strong(b) || a.byte_begin != b.byte_begin ||
        a.byte_end != b.byte_end || async_proxy(a) != async_proxy(b)) return false;
    const auto d = distance(a.actor(), b.actor());
    return d <= radius(a.scope) && d <= radius(b.scope);
}

bool rmw(const RaceAccess& a) {
    // Public clients also use atomic_rmw for an atomic store or load, which
    // does not carry the name of an RMW operation.
    return a.is_atomic && a.is_write && !a.atomic_op.empty();
}

bool reduction(const RaceAccess& a) {
    return a.atomic_op.starts_with("RED") || a.atomic_op == "UREDGR" || a.atomic_op == "SURED";
}

}  // namespace

std::string classify_order_scope(const std::string& sem,
                                 const std::string& sco) {
    // Supported: relaxed/weak with any scope; acquire/release/acq_rel/sc/
    // strong with any device scope the model recognizes (cta/sm/vc/gpu/sys
    // or the default nosco).  MMIO ordering and unknown orders/scopes ->
    // unsupported.  The scope is meaningful: the release/acquire clock merge
    // is scoped per (location, scope) domain, and an unrecognized scope is
    // not something the HB model can honor.
    const std::string o = sem.empty() ? "relaxed" : sem;
    const std::string s = sco;
    if (o == "WEAK" || o == "weak" || o == "relaxed") return "supported";
    if (o == "MMIO" || o == "mmio") return "race-analysis-unsupported";
    if (o == "STRONG" || o == "strong" || o == "acq_rel" || o == "acquire" ||
        o == "release" || o == "sc") {
        const bool known_scope =
            s.empty() || s == "nosco" || s == "cta" || s == "sm" ||
            s == "vc" || s == "gpu" || s == "sys";
        return known_scope ? "supported" : "race-analysis-unsupported";
    }
    return "race-analysis-unsupported";
}

// Directed happens-before test between two accesses with their clock
// snapshots.  `prior -> current` iff:
//   - same lane: program order (instruction ids strictly increase)
//   - same warp: program order across dynamic instructions; lanes of ONE
//     dynamic instruction (same id) are concurrent participants
//   - otherwise: current's snapshot dominates prior's (vector clock)
bool RaceDetector::happens_before(const RaceAccess& prior,
                                  const HbClock& prior_clock,
                                  const RaceAccess& current,
                                  const HbClock& current_clock,
                                  std::string* why) const {
    const RaceActor pa = prior.actor();
    const RaceActor ca = current.actor();
    // Asynchronous snapshots carry only their engine's epoch. Even the
    // issuer may read stale bytes if it runs ahead of its own transfer.
    // Ordinary accesses always tick their physical actor before sampling.
    // Only a failed ordering check needs a diagnostic. Avoid allocating
    // and discarding a string on every ordered shadow interval.
    const auto prior_epoch = prior_clock.epoch(pa);
    if (!prior_epoch) {
        const bool acquired = current_clock.dominates(prior_clock);
        if (!acquired && why) *why = "missing async completion wait";
        return acquired;
    }
    if (pa == ca) {
        if (prior.instruction < current.instruction) return true;
        if (why) *why = "later instruction of same lane";
        return false;
    }
    if (pa.sm == ca.sm && pa.cta == ca.cta && pa.warp == ca.warp) {
        if (prior.instruction < current.instruction) return true;
        // Equal instruction ids: the two lanes are concurrent participants of
        // one dynamic warp instruction.
        if (why) *why = "concurrent lanes of one warp instruction";
        return false;
    }
    // Only pa can advance its own epoch. Every transfer of that epoch
    // merges at least the full snapshot recorded at the event. Thus a
    // single component proves dominance, even after transitive handoffs.
    // Reclaiming a CTA can restart a lane's clock within a launch while
    // global shadow records survive. Compare all components in that case.
    const bool observed = epochs_unique_ ? current_clock.epoch(pa) >= prior_epoch
                                         : current_clock.dominates(prior_clock);
    if (observed) return true;
    if (shared_proxy_ && prior.space == AddressSpace::kShared &&
        current.space == AddressSpace::kShared && prior.cta == prior.shared_owner() &&
        prior.cta == current.shared_owner() && bulk_proxy(current) && !async_proxy(prior)) {
        // The restricted acquire belongs to this async proxy, not to the
        // issuing lane's ordinary program clock or to a peer allocation.
        const auto it = shared_proxy_->incoming.find(ca);
        if (it != shared_proxy_->incoming.end()) {
            const auto& sources = *it->second;
            const auto src = sources.find(prior.cta);
            if (src != sources.end() && (epochs_unique_ ? src->second.epoch(pa) >= prior_epoch
                                                        : src->second.dominates(prior_clock))) {
                return true;
            }
        }
    }
    if (why) *why = "no happens-before edge (no barrier/atomic/fence sync)";
    return false;
}

RaceDetector::ReleaseKey RaceDetector::key_of(const RaceAccess& a) const {
    ReleaseKey k;
    k.space = a.space;
    k.domain = a.space == AddressSpace::kShared ? a.shared_owner() : a.alloc_id.id;
    // Global releases are keyed by the CURRENT generation (queried) so a
    // reused VA never aliases a prior allocation's release clock.
    k.gen = a.space == AddressSpace::kGlobal ? current_generation(a.alloc_id)
                                             : a.generation;
    k.begin = a.byte_begin;
    k.end = a.byte_end;
    return k;
}

std::string RaceDetector::dedup_key(const RaceAccess& a, const RaceAccess& b,
                                    std::uint64_t ob,
                                    std::uint64_t oe) const {
    // Canonical actor order: a reversed observation of the same pair must
    // produce the same key (Medium fix) so it dedups into one report.
    const std::string sa = actor_str(a);
    const std::string sb = actor_str(b);
    const std::string first = sa < sb ? sa : sb;
    const std::string second = sa < sb ? sb : sa;
    auto key = first + "<->" + second + ":" + std::to_string(ob) + "-" +
               std::to_string(oe) + ":" +
               std::string(a.space == AddressSpace::kShared ? "shared" : "global");
    // One instruction can multicast the same byte offset to different
    // allocations. Keep each affected owner distinct in the reports.
    if (a.shared_owner() != a.cta || b.shared_owner() != b.cta)
        key += ":cta" + std::to_string(a.shared_owner());
    return key;
}

void RaceDetector::report(const RaceAccess& first, const RaceAccess& second,
                          std::uint64_t ob, std::uint64_t oe,
                          const std::string& why,
                          std::vector<RaceReport>* out) {
    RaceReport r;
    r.first = first;
    r.second = second;
    r.overlap_begin = ob;
    r.overlap_end = oe;
    r.reason = why.empty() ? "no happens-before" : why;
    r.sync_chain = "none";
    r.key = dedup_key(first, second, ob, oe);
    auto it = reports_.find(r.key);
    if (it != reports_.end()) {
        it->second.occurrence++;
    } else {
        r.occurrence = 1;
        reports_[r.key] = r;
        out->push_back(r);
    }
}

void RaceDetector::check_interval(const RaceAccess& access,
                                  const HbClock& clock,
                                  const ShadowInterval& iv, std::uint64_t ob,
                                  std::uint64_t oe,
                                  std::vector<RaceReport>* out) {
    // PTX 8.7: two mutually scoped strong accesses to the same complete
    // range do not race. The exemption is per pair, so an intervening weak
    // reader can still race with an atomic writer.
    // An aligned load can poll a local shared flag before or after its
    // publication. Require the writer to have a release snapshot. Two
    // writes or any partial overlap must still go through the race check.
    auto shared_flag = [&](const RaceAccess& prior) {
        if (access.is_write == prior.is_write || access.byte_begin != prior.byte_begin ||
            access.byte_end != prior.byte_end || !local_word(access) || !local_word(prior))
            return false;
        if (!access.is_write) return release_clocks_.contains(key_of(prior));
        const auto it = ordering_.find(access.actor());
        return it != ordering_.end() && !it->second.releases.empty();
    };
    if (iv.has_write && !compatible(iv.last_write, access) && !shared_flag(iv.last_write)) {
        std::string why;
        if (!happens_before(iv.last_write, iv.writer_clock, access, clock,
                            &why)) {
            report(iv.last_write, access, ob, oe, why, out);
        }
    }

    // WAR: a new write vs every recorded reader (directed reader -> write).
    if (access.is_write) {
        for (const auto& [ractor, rr] : iv.readers) {
            (void)ractor;
            const RaceAccess& racc = rr.first;
            const HbClock& rclock = rr.second;
            std::string why;
            if (!compatible(racc, access) && !shared_flag(racc) &&
                !happens_before(racc, rclock, access, clock, &why)) {
                report(racc, access, ob, oe, why, out);
            }
        }
    }
}

void RaceDetector::launch() {
    std::lock_guard<std::mutex> lk(mutex_);
    epochs_unique_ = true;
    clocks_.clear();
    release_clocks_.clear();
    ordering_.clear();
    mbarriers_.clear();
    shared_proxy_.reset();
    committed_.clear();
    producers_.clear();
    global_shadow_.clear();
    shared_shadow_.clear();
}

void RaceDetector::reclaim_cta(std::uint32_t cta) {
    std::lock_guard<std::mutex> lk(mutex_);
    epochs_unique_ = false;
    shared_shadow_.erase(cta);
    std::erase_if(ordering_, [=](const auto& entry) { return entry.first.cta == cta; });
    std::erase_if(mbarriers_, [=](const auto& entry) { return entry.first.first == cta; });
    if (shared_proxy_) {
        const auto owned = [=](const auto& entry) { return entry.first.cta == cta; };
        std::erase_if(shared_proxy_->outgoing, owned);
        std::erase_if(shared_proxy_->incoming, owned);
        std::erase_if(shared_proxy_->clusters, [=](const auto& e) { return e.first.first == cta; });
    }
    std::erase_if(committed_, [=](const auto& entry) { return std::get<0>(entry.first) == cta; });
    std::erase_if(producers_, [=](const auto& entry) { return entry.first.cta == cta; });
    // Drop clocks and release clocks for this CTA's actors.
    for (auto it = clocks_.begin(); it != clocks_.end();) {
        if (it->first.cta == cta) it = clocks_.erase(it);
        else ++it;
    }
    for (auto it = release_clocks_.begin(); it != release_clocks_.end();) {
        if (it->first.space == AddressSpace::kShared && it->first.domain == cta) {
            it = release_clocks_.erase(it);
        } else {
            ++it;
        }
    }
}

void RaceDetector::reclaim_allocation(AllocationId id) {
    std::lock_guard<std::mutex> lk(mutex_);
    generations_[id.id]++;  // bump generation; old shadow is stale
    // Drop every global shadow interval for this allocation (any generation)
    // so a reused VA never aliases the previous allocation's history.
    for (auto it = global_shadow_.begin(); it != global_shadow_.end();) {
        if (it->first.first == id.id) it = global_shadow_.erase(it);
        else ++it;
    }
    for (auto it = release_clocks_.begin(); it != release_clocks_.end();) {
        if (it->first.space == AddressSpace::kGlobal &&
            it->first.domain == id.id) {
            it = release_clocks_.erase(it);
        } else {
            ++it;
        }
    }
}

void RaceDetector::cta_barrier(std::uint32_t cta, std::uint32_t sm,
                               const std::vector<std::uint32_t>& warps) {
    if (!enabled_) return;
    std::lock_guard<std::mutex> lk(mutex_);
    std::vector<HbClock*> participants;
    participants.reserve(warps.size() * kRaceLanesPerWarp);
    for (std::uint32_t w : warps)
        for (std::uint32_t lane = 0; lane < kRaceLanesPerWarp; ++lane)
            participants.push_back(&actor_clock({0, sm, cta, w, lane}));
    HbClock::barrier(participants);
}

void RaceDetector::named_barrier(std::uint32_t cta, std::uint32_t sm,
                                 const std::vector<std::uint32_t>& warps) {
    cta_barrier(cta, sm, warps);
}

// Incoming synchronization is checked against the issuer's live program
// clock. A later observer must acquire the operation's own clock to observe
// its return. Keep these clocks disjoint until the appropriate wait.
std::pair<RaceActor, const HbClock&> RaceDetector::access_stamp(
    const RaceAccess& access, const HbClock& program) {
    auto token = access.actor();
    const auto& op = access.mnemonic;
    const bool copy = op == "LDGSTS";
    if (!copy && !async_proxy(access)) return {token, program};
    auto& producer = producers_[token];
    HbClock* engine = nullptr;
    // Physical lane clocks use launch 0. Synthetic channels never change
    // the issuer in reports and are discarded on every launch boundary.
    if (copy) {
        token.launch = 1;
        engine = &producer.copies;
    } else if (!producer.loading) {
        token.launch = 2;
        engine = &producer.stores;
    } else {
        auto& load = producer.loads.at(producer.last_load);
        token.launch = load.channel;
        engine = &load.clock;
    }
    engine->tick(token);
    return {token, *engine};
}

void RaceDetector::update_group(const MbarrierSync& event) {
    using Kind = MbarrierSync::Kind;
    const GroupKey key{event.cta, event.warp, event.offset};
    if (event.kind == Kind::kWaitGroup) {
        auto queue = committed_.find(key);
        if (queue == committed_.end()) return;
        const auto& group = queue->second.front();
        if (group.copies && event.mask) {
            // A converged SASS wait holds the entire issuing warp behind
            // the marker. Share the completed copies only, without making
            // unrelated stores or newer transfers visible to a peer.
            HbClock completed;
            for (const auto& [actor, clock] : group.snapshots) completed.merge(clock);
            for (auto bits = event.mask; bits; bits &= bits - 1) {
                const auto lane = static_cast<unsigned>(std::countr_zero(bits));
                actor_clock({0, event.sm, event.cta, event.warp, lane}).merge(completed);
            }
        } else {
            for (const auto& [actor, clock] : group.snapshots) actor_clock(actor).merge(clock);
        }
        queue->second.pop_front();
        if (queue->second.empty()) committed_.erase(queue);
        return;
    }
    // LDGDEPBAR is a warp-wide FIFO marker behind all older copies.
    // Empty commits count and never acquire a younger copy on wait.
    auto& group = committed_[key].emplace_back();
    group.copies = event.kind == Kind::kCommitCopies;
    for (unsigned lane = 0; lane < kRaceLanesPerWarp; ++lane) {
        const RaceActor actor{0, event.sm, event.cta, event.warp, lane};
        const auto found = producers_.find(actor);
        if (found == producers_.end()) continue;
        const auto& p = found->second;
        group.snapshots.emplace_back(actor, group.copies ? p.copies : p.stores);
    }
}

void RaceDetector::SharedProxy::sync(const MbarrierSync& event) {
    using Kind = MbarrierSync::Kind;
    const BarrierKey key{event.owner, event.offset};
    if (event.kind == Kind::kClusterProxyRelease) {
        for (auto bits = event.mask; bits; bits &= bits - 1) {
            const auto lane = static_cast<std::uint32_t>(std::countr_zero(bits));
            auto release = outgoing.find({0, event.sm, event.cta, event.warp, lane});
            if (release == outgoing.end()) continue;
            clusters[key].pending[event.cta].merge(release->second);
            outgoing.erase(release);
        }
        return;
    }
    auto it = clusters.find(key);
    if (it == clusters.end()) return;
    auto& cluster = it->second;
    if (event.kind == Kind::kComplete && !cluster.pending.empty()) {
        // Hold previous snapshots until all waiting lanes acquire them.
        // A later round cannot undo visibility established in an older round.
        if (cluster.visible)
            for (const auto& [owner, clock] : *cluster.visible)
                cluster.pending[owner].merge(clock);
        cluster.visible = std::make_shared<const Sources>(std::move(cluster.pending));
        cluster.pending.clear();
    }
    if (event.kind == Kind::kAcquire && cluster.visible) {
        for (auto bits = event.mask; bits; bits &= bits - 1) {
            const auto lane = static_cast<std::uint32_t>(std::countr_zero(bits));
            incoming[{0, event.sm, event.cta, event.warp, lane}] = cluster.visible;
        }
    }
}

void RaceDetector::mbarrier(const MbarrierSync& event) {
    if (!enabled_) return;
    std::lock_guard<std::mutex> lk(mutex_);
    const auto key = std::pair{event.owner, event.offset};
    using Kind = MbarrierSync::Kind;
    if (shared_proxy_ && (event.kind == Kind::kClusterProxyRelease ||
                          event.kind == Kind::kComplete || event.kind == Kind::kAcquire))
        shared_proxy_->sync(event);
    if (event.kind == Kind::kClusterProxyRelease) return;
    if (event.kind == Kind::kCommitCopies || event.kind == Kind::kCommitBulk ||
        event.kind == Kind::kWaitGroup) {
        update_group(event);
        return;
    }
    if (event.kind == Kind::kReset) {
        mbarriers_.erase(key);
        return;
    }
    // Assemble just the named lanes. WARPSYNC joins them, while a phase
    // release or acquire transfers history in one direction only.
    std::array<HbClock*, kRaceLanesPerWarp> clocks;
    std::size_t count = 0;
    if (event.kind == Kind::kWarpSync || event.kind == Kind::kRelease ||
        event.kind == Kind::kAcquire) {
        for (auto bits = event.mask; bits; bits &= bits - 1) {
            const auto lane = static_cast<std::uint32_t>(std::countr_zero(bits));
            clocks[count++] = &actor_clock({0, event.sm, event.cta, event.warp, lane});
        }
    }
    const auto lanes = std::span(clocks).first(count);
    if (event.kind == Kind::kWarpSync) {
        HbClock::barrier(lanes);
        return;
    }
    auto& phases = mbarriers_[key];
    if (event.kind == Kind::kRelease) phases.pending.merge_from(lanes);
    if (event.kind == Kind::kAcquire) phases.visible.merge_into(lanes);
    const bool engine = event.kind == Kind::kCopyRelease || event.kind == Kind::kBulkBegin ||
                        event.kind == Kind::kBulkRelease;
    for (auto bits = engine ? event.mask : 0u; bits; bits &= bits - 1) {
        const auto lane = static_cast<std::uint32_t>(std::countr_zero(bits));
        const RaceActor actor{0, event.sm, event.cta, event.warp, lane};
        if (event.kind == Kind::kCopyRelease) {
            const auto it = producers_.find(actor);
            if (it != producers_.end()) phases.pending.merge(it->second.copies);
        }
        if (event.kind == Kind::kBulkBegin) {
            auto& p = producers_[actor];
            p.last_load = key;
            p.loading = true;
            auto& stream = p.loads[key];
            if (!stream.channel) stream.channel = 2 + static_cast<std::uint32_t>(p.loads.size());
        }
        if (event.kind == Kind::kBulkRelease) {
            auto& p = producers_[actor];
            // A multicast publishes the same transfer to each receiver.
            auto it = p.loads.find(p.last_load);
            if (it != p.loads.end()) phases.pending.merge(it->second.clock);
            p.loading = false;
        }
    }
    // Only the final arrival/completion publishes a phase. Keep the
    // completed snapshot stable while new participants start the next phase.
    if (event.completed || event.kind == Kind::kComplete) {
        phases.visible = std::move(phases.pending);
        phases.pending = HbClock{};
    }
}

void RaceDetector::grid_sync(GridBarrierClock& grid, const RaceAccess& access,
                             GridSync signal) {
    if (!enabled_ || !signal.participants || access.cta >= signal.participants) return;
    std::lock_guard<std::mutex> lk(mutex_);
    const bool phase = (signal.counter >> 31) != 0;
    if (access.is_atomic) {
        // One elected lane per CTA performs the ADD after its local CTA
        // barrier. The ADD returns the OLD phase, including on the last CTA.
        if (phase == grid.phase && grid.arrived.insert(access.cta).second)
            grid.pending.merge(actor_clock(access.actor()));
        return;
    }
    // Every CTA must have arrived, and the poll must actually observe the
    // sign-bit transition. Keep the completed snapshot separate while early
    // CTAs start the next phase and late CTAs finish polling this one.
    if (phase != grid.phase && grid.arrived.size() == signal.participants) {
        grid.phase = phase;
        grid.visible = std::move(grid.pending);
        grid.pending = HbClock{};
        grid.arrived.clear();
    }
    if (phase == grid.phase && !grid.arrived.contains(access.cta))
        actor_clock(access.actor()).merge(grid.visible);
}

void RaceDetector::fence(std::uint32_t cta, std::uint32_t sm,
                         std::uint32_t warp, const std::string& scope) {
    issue_fence(cta, sm, warp, scope, ~0u, RaceFence::kMembar, 0);
}

void RaceDetector::issue_fence(std::uint32_t cta, std::uint32_t sm, std::uint32_t warp,
                               const std::string& scope, std::uint32_t mask,
                               RaceFence kind, unsigned waits) {
    if (!enabled_ || radius(scope) < 0) return;
    std::lock_guard<std::mutex> lk(mutex_);
    for (auto bits = mask; bits; bits &= bits - 1) {
        RaceActor actor{0, sm, cta, warp, static_cast<unsigned>(std::countr_zero(bits))};
        // A lane that has never accessed memory or acquired a barrier has
        // nothing to publish and no previous strong load.
        const auto current = clocks_.find(actor);
        if (current == clocks_.end()) continue;
        if (kind != RaceFence::kMembar && !ordering_.contains(actor)) continue;
        auto& clock = current->second;
        auto& order = ordering_[actor];
        if (kind == RaceFence::kSharedView) {
            // CUDA 13 lowers the restricted proxy release to MEMBAR.ALL.CTA
            // then FENCE.VIEW.ASYNC.S. A standalone view fence also appears
            // around mbarrier initialization and publishes no generic data.
            if (const auto src = order.releases.find(cta_scope); src != order.releases.end()) {
                if (!shared_proxy_) shared_proxy_ = std::make_unique<SharedProxy>();
                shared_proxy_->outgoing[actor] = src->second;
            }
            continue;
        }
        std::erase_if(order.reads, [&](const auto& read) {
            const auto& [key, reach, local, sb] = read.first;
            if (reach > radius(scope)) return false;
            if (kind != RaceFence::kMembar) {
                if (!(waits & (1u << sb))) return false;
                if (kind == RaceFence::kLocalWait && !local) return false;
            }
            clock.merge(read.second);
            return true;
        });
        // A release begins here. A later strong write publishes only this
        // snapshot, even if other stores issue between the fence and flag.
        if (kind == RaceFence::kMembar) order.releases[radius(scope)] = clock;
    }
}

void RaceDetector::atomic_rmw(const RaceAccess& access) {
    observe(access);
}

// PTX 8.8 and 8.9. The observed writer must match the whole location and
// the scopes of the writer and reader must include each other. An RMW
// sequence can relay another actor's release to this read.
void RaceDetector::receive(const RaceAccess& access, unsigned write_sb) {
    if ((!strong(access) && !local_word(access)) || async_proxy(access) ||
        (access.is_write && !rmw(access)) || reduction(access)) return;
    const auto actor = access.actor();
    const auto key = key_of(access);
    const int scope = radius(access.scope);
    const bool acquire = is_acquire_order(access.mem_order);
    if (acquire) {
        // A prior strong read of the same location can also begin an
        // acquire pattern completed by this operation.
        if (auto it = ordering_.find(actor); it != ordering_.end()) {
            std::erase_if(it->second.reads, [&](const auto& read) {
                const auto& [location, reach, local, sb] = read.first;
                if (reach > scope || key < location || location < key) return false;
                actor_clock(actor).merge(read.second);
                return true;
            });
        }
    }
    const auto it = release_clocks_.find(key);
    if (it == release_clocks_.end()) return;
    const auto& pub = it->second;
    if (distance(pub.writer, actor) > std::min(pub.scope, scope)) return;
    auto& clock = actor_clock(actor);
    for (const auto& [source, snapshot] : pub.sources) {
        const auto& [origin, release_scope] = source;
        const auto reach = distance(origin, actor);
        if (reach > release_scope || clock.dominates(snapshot)) continue;
        if (acquire && reach <= scope) {
            clock.merge(snapshot);
        } else {
            auto& reads = ordering_[actor].reads;
            reads[{key, reach, scope <= sm_scope, write_sb}].merge(snapshot);
        }
    }
}

void RaceDetector::publish(const RaceAccess& access, const HbClock& clock) {
    // Asynchronous operations publish through their own completion paths.
    // Any overlapping write still ends the old generic observation chain.
    const bool generic = (strong(access) || local_word(access)) && !async_proxy(access);
    if (!generic && release_clocks_.empty()) return;
    const auto actor = access.actor();
    const auto order = ordering_.find(actor);
    const bool release = is_release_order(access.mem_order);
    if (release_clocks_.empty() && order == ordering_.end() && !release) return;
    const auto key = key_of(access);
    const auto same_domain = [&](const ReleaseKey& k) {
        return key.space == k.space && key.domain == k.domain && key.gen == k.gen;
    };
    Published next;
    next.writer = actor;
    next.scope = radius(access.scope);
    // A plain or partial overwrite ends the observation chain. The registry
    // contains disjoint locations, so at most one predecessor can overlap.
    auto lower = key;
    lower.end = 0;
    auto it = release_clocks_.lower_bound(lower);
    if (it != release_clocks_.begin()) {
        auto prev = std::prev(it);
        if (same_domain(prev->first) && prev->first.end > key.begin) it = prev;
    }
    while (it != release_clocks_.end() && same_domain(it->first) &&
           it->first.begin < key.end) {
        auto& old = it->second;
        if (generic && rmw(access) && it->first.begin == key.begin &&
            it->first.end == key.end &&
            distance(old.writer, actor) <= std::min(old.scope, next.scope))
            next.sources = std::move(old.sources);
        it = release_clocks_.erase(it);
    }
    if (!generic) return;
    if (release) next.sources[{actor, next.scope}].merge(clock);
    if (order != ordering_.end()) {
        for (const auto& [scope, snapshot] : order->second.releases)
            next.sources[{actor, scope}].merge(snapshot);
    }
    if (!next.sources.empty()) release_clocks_.emplace(key, std::move(next));
}

std::vector<RaceReport> RaceDetector::observe(const RaceAccess& access) {
    return observe_issued(access, 7);
}

std::vector<RaceReport> RaceDetector::observe_issued(const RaceAccess& access,
                                                     unsigned write_sb) {
    if (!enabled_) return {};
    std::lock_guard<std::mutex> lk(mutex_);
    std::vector<RaceReport> out;
    RaceActor a = access.actor();

    // Resolve the current generation for a global allocation (query, so an
    // address reused after reclaim gets a fresh shadow domain).
    RaceAccess acc = access;
    // On SM120 a device helper issues multicast copies from a CALL.
    // Only accesses inside this lane's kBulkBegin / kBulkRelease pair
    // belong to the engine. Ordinary device calls stay synchronous.
    if (acc.mnemonic == "CALL") {
        const auto it = producers_.find(a);
        if (it != producers_.end() && it->second.loading) acc.mnemonic = "CALL.BULK";
    }
    if (acc.space == AddressSpace::kGlobal) {
        acc.generation = current_generation(acc.alloc_id);
    }

    receive(acc, write_sb & 7u);
    auto& clock = clocks_[a];
    clock.tick(a);
    // A synchronous read cannot replace a still outstanding async read
    // of the same source range by the same issuer.
    const auto [reader, stamp] = access_stamp(acc, clock);

    auto& shadow = acc.space == AddressSpace::kShared
                       ? shared_shadow_[acc.shared_owner()]
                       : global_shadow_[{acc.alloc_id.id, acc.generation}];

    // Intervals are disjoint. Split only the two boundary intervals,
    // preserving the untouched fragments with their entire access history.
    // Exact hits and full interior intervals update their histories in place.
    auto split = [&](auto it, std::uint64_t at) {
        auto right = it->second;
        right.begin = at;
        it->second.end = at;
        return shadow.emplace_hint(std::next(it), at, std::move(right));
    };
    auto pos = acc.byte_begin;
    auto it = shadow.lower_bound(pos);
    if (pos < acc.byte_end && it != shadow.begin() && std::prev(it)->second.end > pos)
        it = split(std::prev(it), pos);
    while (pos < acc.byte_end) {
        if (it == shadow.end() || pos < it->first) {
            // A gap contains no prior events.
            const auto end = it == shadow.end() ? acc.byte_end : std::min(acc.byte_end, it->first);
            it = shadow.try_emplace(it, pos);
            it->second.begin = pos;
            it->second.end = end;
        } else {
            if (it->second.end > acc.byte_end) split(it, acc.byte_end);
            check_interval(acc, clock, it->second, pos, it->second.end, &out);
        }
        auto& iv = it->second;
        if (acc.is_write) {
            iv.has_write = true;
            iv.last_write = acc;
            iv.writer_clock = stamp;
            iv.readers.clear();
        } else {
            iv.readers[reader] = {acc, stamp};
        }
        pos = iv.end;
        ++it;
    }
    if (acc.is_write) publish(acc, clock);
    return out;
}

std::vector<RaceReport> RaceDetector::reports() const {
    std::lock_guard<std::mutex> lk(mutex_);
    std::vector<RaceReport> out;
    out.reserve(reports_.size());
    for (const auto& [k, r] : reports_) out.push_back(r);
    return out;
}

std::string RaceDetector::reports_to_json() const {
    std::lock_guard<std::mutex> lk(mutex_);
    std::ostringstream o;
    o << "[";
    bool first = true;
    for (const auto& [k, r] : reports_) {
        if (!first) o << ",";
        first = false;
        o << "{\"key\":\"" << r.key << "\",\"count\":" << r.occurrence
          << ",\"overlap\":[" << r.overlap_begin << "," << r.overlap_end
          << "],\"reason\":\"" << r.reason << "\",\"sync\":\"" << r.sync_chain
          << "\",\"a\":{\"pc\":" << r.first.pc << ",\"insn\":\""
          << r.first.mnemonic << "\",\"kind\":\""
          << (r.first.is_write ? "write" : "read")
          << "\",\"actor\":\"" << actor_str(r.first) << "\",\"order\":\""
          << r.first.mem_order << "\",\"scope\":\"" << r.first.scope
          << "\",\"order_scope_ok\":\"" << r.first.order_scope_ok
          << "\",\"atomic\":" << (r.first.is_atomic ? "true" : "false")
          << "},\"b\":{\"pc\":" << r.second.pc << ",\"insn\":\""
          << r.second.mnemonic << "\",\"kind\":\""
          << (r.second.is_write ? "write" : "read")
          << "\",\"actor\":\"" << actor_str(r.second) << "\",\"order\":\""
          << r.second.mem_order << "\",\"scope\":\"" << r.second.scope
          << "\",\"order_scope_ok\":\"" << r.second.order_scope_ok
          << "\",\"atomic\":" << (r.second.is_atomic ? "true" : "false")
          << "}}";
    }
    o << "]";
    return o.str();
}

}  // namespace semu
