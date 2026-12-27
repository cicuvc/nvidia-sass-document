#include "operands.hpp"
#include "checked.hpp"
#include "tma_reduce.hpp"

#include <bit>

namespace semu {
namespace {

using Op = isa::Mnemonic;
using Sync = MbarrierSync::Kind;

// Separate from every 24-bit shared offset and every named CTA barrier.
constexpr std::uint32_t cluster_clock = 0xffffffffu;
constexpr int cluster_wait = 0x100;

std::uint32_t participants(const WarpState& w) {
    std::uint32_t mask = 0;
    for (unsigned i = 0; i < kLanesPerWarp; ++i)
        if (!w.threads[i].exited) mask |= 1u << i;
    return mask;
}

void activate(WarpState& w, std::uint32_t mask, bool active) {
    for (auto bits = mask; bits; bits &= bits - 1)
        w.threads[std::countr_zero(bits)].active = active;
}

}  // namespace

std::size_t Interpreter::cluster_member(std::uint64_t cluster, std::uint64_t rank) const {
    // A streaming worker keeps exactly one cluster, indexed by rank.
    // Retained parallel workers pack their assigned clusters in increasing
    // cluster order. Debug sessions preserve the original grid order.
    if (pending_ctas_) return rank;
    if (options_.worker_count > 1)
        return (cluster / options_.worker_count) * cluster_topology_->cluster_size() + rank;
    return cluster_topology_->grid_cta(cluster, rank);
}

// An ARV waits for sibling lanes but not for other warps. WAIT can consume
// an already completed epoch, including after a faster warp starts its next
// epoch. A lane exit may satisfy a pending warp or cluster rendezvous.
void Interpreter::advance_cluster(WarpState& w) {
    auto& local = ctas_[w.local_cta_id];
    auto* owner = &local;
    std::vector<CtaState*> group;
    if (cluster_topology_) {
        const auto cluster = cluster_topology_->cluster_id(w.cta_id);
        const auto size = cluster_topology_->cluster_size();
        group.reserve(size);
        for (std::uint64_t rank = 0; rank < size; ++rank)
            group.push_back(&ctas_.at(cluster_member(cluster, rank)));
        owner = group.front();
    } else {
        group.push_back(&local);
    }

    bool complete = true;
    bool pending = false;
    for (auto* cta : group) {
        for (auto& warp : cta->warps) {
            auto& b = warp.cluster_barrier;
            const auto live = participants(warp);
            if (!live) continue;
            if (!b.aligned && (b.arrived & live) == live) {
                // CUDA 13 ptxas prefixes a release arrival with MEMBAR,
                // ERRBAR and CGAERRBAR. Relaxed arrival omits this sequence.
                if (b.ordered) {
                    record_mbarrier(warp, live, *owner, cluster_clock, Sync::kRelease);
                } else if (race_release_seen_) {
                    record_mbarrier(warp, live, *owner, cluster_clock, Sync::kClusterProxyRelease);
                }
                b.ordered = false;
                b.aligned = true;
                activate(warp, live, true);
            }
            complete &= b.aligned && !b.released;
            pending |= b.aligned;
        }
    }
    if (!pending) return;
    if (complete) record_mbarrier(w, 0, *owner, cluster_clock, Sync::kComplete);
    for (auto* cta : group) {
        for (auto& warp : cta->warps) {
            auto& b = warp.cluster_barrier;
            if (!b.aligned) continue;
            const auto live = participants(warp);
            if (!live) continue;
            if (complete) {
                b.released = true;
                ++b.token;
            }
            if ((b.waiting & live) != live) continue;
            if (!b.released) {
                warp.waiting_barrier = cluster_wait;
                continue;
            }
            record_mbarrier(warp, live, *owner, cluster_clock, Sync::kAcquire);
            activate(warp, live, true);
            warp.waiting_barrier = -1;
            b.waiting = b.arrived = 0;
            b.aligned = b.released = false;
        }
    }
}

Status Interpreter::do_cgabar(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                              std::uint64_t pc, std::optional<Fault>* fault) {
    auto& b = w.cluster_barrier;
    auto invalid = [&](const char* reason) {
        if (fault)
            *fault = Fault(FaultKind::kIllegalState, reason)
                .set_pc(pc).set_cta(w.cta_id).set_warp(w.warp_id)
                .set_active_mask(mask).set_instruction(inst.word);
        return Status::failure(Error::illegal_state(reason));
    };
    // GET/SET expose an opaque token. The hardware bit layout is unknown.
    Operands args(inst, w, *memory_);
    switch (inst.mnemonic) {
        case Op::kUCGABAR_GET: case Op::kUCGABARGET:
            args.write(args.find({"URd"}), 0, b.token);
            return Status::success();
        case Op::kUCGABAR_SET: case Op::kUCGABARSET:
            if (b.arrived) return invalid("cluster barrier SET with a pending arrival");
            b.token = args.u32(args.find({"URb"}), 0);
            return Status::success();
        case Op::kUCGABAR_ARV: case Op::kUCGABARARV:
            if (b.arrived & mask) return invalid("duplicate cluster arrival before WAIT");
            b.arrived |= mask;
            break;
        case Op::kUCGABAR_WAIT: case Op::kUCGABARWAIT:
            if (!b.aligned) return invalid("cluster WAIT without ARV");
            b.waiting |= mask;
            break;
        default:
            return do_unsupported(w, inst, pc, mask, fault);
    }
    activate(w, mask, false);
    advance_cluster(w);
    return Status::success();
}

Status Interpreter::do_stas(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                            std::uint64_t pc, std::optional<Fault>* fault) {
    const bool reduce = inst.mnemonic == Op::kREDAS;
    Operands args(inst, w, *memory_);
    const auto size = args.value("sz");
    std::optional<AtomicOperation> atomic;
    unsigned width = 0;
    if (reduce) {
        // REDAS and UBLKRED share the first three integer types and op
        // numbering. Of the 64-bit operations REDAS admits ADD only.
        const bulk::Reduction r{static_cast<bulk::Type>(size),
                                static_cast<unsigned>(args.value("op"))};
        if (size < 0 || size > 2 || (size == 2 && r.op != 0) || !r.valid())
            return do_unsupported(w, inst, pc, mask, fault);
        atomic = r.operation();
        width = bulk::width(r.type);
    } else {
        if (size < 4 || size > 6) return do_unsupported(w, inst, pc, mask, fault);
        width = 4u << (size - 4);
    }
    auto fail = [&](unsigned lane, Error error) {
        if (fault) {
            auto f = memory_error_to_fault(error, pc, w.warp_id);
            if (error.code() == ErrorCode::kIllegalState)
                f = Fault(FaultKind::kIllegalState, error.message());
            *fault = f.set_pc(pc).set_cta(w.cta_id).set_warp(w.warp_id)
                       .set_active_mask(1u << lane).set_instruction(inst.word);
        }
        return Status::failure(std::move(error));
    };
    if (!cluster_topology_)
        return fail(std::countr_zero(mask), Error::illegal_state("async DSMEM needs a cluster"));
    const auto src = args.find({"Rb"});
    const auto first = static_cast<unsigned>(Operands::literal(src, 255));
    const auto base = args.find({"Ra"});
    const auto uniform = args.u64(args.find({"Ra_URc"}), 0);
    const auto disp = Operands::literal(args.find({"Ra_offset"}));
    const bool narrow = inst.variant_class == isa::VariantClass::kstas__Ra32 ||
                        inst.variant_class == isa::VariantClass::kredas__Ra32;
    struct Request {
        CtaState* target{};
        std::uint32_t offset{};
        std::uint32_t barrier{};
        MbarrierState* state{};
    };
    std::array<Request, kLanesPerWarp> requests{};
    // Validate the full issue before staging any transfer. R[a+1] (or
    // UR[c+1] for a narrow lane base) carries the target mbarrier address.
    for (auto bits = mask; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        const auto addr = narrow ? args.u32(base, lane) : args.u64(base, lane);
        std::uint64_t pair = 0;
        if (!checked_uadd(addr, uniform, &pair) || !checked_add(pair, disp, &pair))
            return fail(lane, Error(ErrorCode::kBadAddress, "async DSMEM address overflow"));
        const auto data = static_cast<std::uint32_t>(pair);
        const auto bar = static_cast<std::uint32_t>(pair >> 32);
        if ((data >> 24) != (bar >> 24))
            return fail(lane, Error::illegal_state("async DSMEM and mbarrier target different CTAs"));
        auto target = resolve_shared_target(w, data, fault, true);
        if (!target) return Status::failure(Error::invalid_argument("async DSMEM rank"));
        auto& cta = ctas_[target->cta_local_idx];
        if (reduce && cta.cta_id == w.cta_id)
            return fail(lane, Error::illegal_state("REDAS target must be a peer CTA"));
        const auto off = target->offset;
        const auto m = bar & 0x00ffffffu;
        if (off % width || m % 8)
            return fail(lane, Error(ErrorCode::kAlignmentViolation, "misaligned async DSMEM pair"));
        const auto limit = w.shared_limit(cta.shared.size());
        if (std::uint64_t{off} + width > limit || std::uint64_t{m} + 8 > limit)
            return fail(lane, Error(ErrorCode::kOob, "async DSMEM address outside target CTA"));
        if (mechanism_) {
            auto hazard = mechanism_->shared_access(cta, lane, off, width, true, reduce);
            if (hazard) {
                if (fault) *fault = std::move(hazard);
                return Status::failure(Error::illegal_state("async DSMEM hazard"));
            }
        }
        auto* state = mbarrier_at(cta, m, true);
        if (!state || !state->initialized || state->locked || state->invalid || state->corrupted)
            return fail(lane, Error::illegal_state("invalid async DSMEM completion barrier"));
        requests[lane] = {&cta, off, m, state};
    }
    std::vector<LaneByteRange> ranges;
    if (options_.model.l1tex != L1TexMode::kOff) ranges.resize(kLanesPerWarp);
    for (auto bits = mask; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        const auto& [target, off, barrier, state] = requests[lane];
        MemValue value{}, old{};
        for (unsigned i = 0; i < width / 4 && first + i < 255; ++i)
            value[i] = w.threads[lane].gpr[first + i];
        if (!mechanism_ || !mechanism_->stage_bulk_copy(*target, off, value, width,
                                                        atomic ? &*atomic : nullptr)) {
            auto status = reduce ?
                MemoryService::atomic_shared(target->shared, off, width, *atomic, value, old) :
                MemoryService::sts(target->shared, off, 0, {width}, value);
            if (status.failed()) return fail(lane, status.take_error());
        }
        record_mbarrier(w, 1u << lane, *target, barrier, Sync::kBulkBegin);
        record_debug_access(w, lane, AddressSpace::kShared, off, width, true, reduce);
        record_race_access(w, inst, pc, lane, AddressSpace::kShared, off, width, true,
                           reduce, "", "", target);
        if (!ranges.empty()) ranges[lane] = {off, width, true};
        bool complete = false;
        if (!mechanism_ || !mechanism_->defer_mbarrier(*target, barrier, 0, width)) {
            auto result = mbarrier_notify(state, 0, width);
            if (result.fault) return fail(lane, Error::illegal_state(result.error));
            complete = result.completion.completed;
        }
        record_mbarrier(w, 1u << lane, *target, barrier, Sync::kBulkRelease, complete);
    }
    if (!ranges.empty())
        record_memory_event(w, inst, pc, mask, reduce ? "atomic" : "store",
                            width, AddressSpace::kShared, true, ranges, mask);
    return Status::success();
}

}  // namespace semu
