#include "operands.hpp"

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

// An ARV waits for sibling lanes but not for other warps. WAIT can consume
// an already completed epoch, including after a faster warp starts its next
// epoch. A lane exit may satisfy a pending warp or cluster rendezvous.
void Interpreter::advance_cluster(WarpState& w) {
    auto& local = ctas_[w.local_cta_id];
    auto* owner = &local;
    std::vector<CtaState*> group;
    if (cluster_topology_) {
        const auto cluster = cluster_topology_->cluster_id(w.cta_id);
        for (auto& cta : ctas_) {
            if (cluster_topology_->cluster_id(cta.cta_id) != cluster) continue;
            group.push_back(&cta);
            if (cluster_topology_->cta_rank(cta.cta_id) == 0) owner = &cta;
        }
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
                if (b.ordered) record_mbarrier(warp, live, *owner, cluster_clock, Sync::kRelease);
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

}  // namespace semu
