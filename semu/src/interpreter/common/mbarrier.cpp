// Shared-memory transaction barriers and the uniform shared atomic family.
// Evidence: notes/sm90/instr/{syncs,arrives}.md and the mbarrier_state and
// syncs_variants real-device probes in tests/asm_construct/.
#include "operands.hpp"

#include <bit>

namespace semu {
namespace {

bool valid_word(const CtaState& cta, std::uint32_t offset) {
    return !(offset & 7) && offset <= cta.shared.size() && cta.shared.size() - offset >= 8;
}

std::uint64_t backing(const CtaState& cta, std::uint32_t offset) {
    std::uint64_t value = 0;
    for (unsigned i = 0; i < 8; ++i)
        value |= std::uint64_t{cta.shared[offset + i]} << (8 * i);
    return value;
}

// CCTL writes just the selected live entries. WB keeps them resident, IV
// also evicts them so a new initialization can reuse the shared word.
void writeback(CtaState& cta, bool evict, std::optional<std::uint32_t> offset = {}) {
    for (auto it = cta.mbarriers.begin(); it != cta.mbarriers.end();) {
        const auto addr = it->first;
        if ((offset && addr != *offset) || !valid_word(cta, addr)) {
            ++it;
            continue;
        }
        if (it->second.initialized) {
            const auto bits = it->second.encode();
            for (unsigned i = 0; i < 8; ++i)
                cta.shared[addr + i] = static_cast<std::uint8_t>(bits >> (8 * i));
        }
        if (evict) it = cta.mbarriers.erase(it);
        else ++it;
    }
}

MbarrierResult arrive(MbarrierState* barrier, unsigned type, std::uint32_t rb, bool drop) {
    // paramtype is orthogonal to the token encoding and OPTOUT. The TCNT
    // alternate class has exactly the effect of ARRIVE.RED.A0TR.
    switch (type) {
        case 0: return drop ? mbarrier_arrive_drop(barrier, 1, rb) :
                              mbarrier_arrive(barrier, 1, rb, false);
        case 1: return drop ? mbarrier_arrive_drop(barrier, 1) : mbarrier_notify(barrier);
        case 2: return mbarrier_arrive(barrier, 0, 1, false);
        case 3: return mbarrier_arrive(barrier, 0, rb, false);
        case 4: return mbarrier_notify(barrier, 0, rb);
        case 5: return drop ? mbarrier_arrive_drop(barrier, rb) : mbarrier_notify(barrier, rb);
        default: return {false, true, "invalid SYNCS paramtype", 0, false, {}};
    }
}

}  // namespace

MbarrierState* Interpreter::mbarrier_at(CtaState& cta, std::uint32_t off, bool create) {
    if (!valid_word(cta, off)) return nullptr;
    auto it = cta.mbarriers.find(off);
    if (it != cta.mbarriers.end()) return &it->second;
    if (!create) return nullptr;
    // STS can initialize a word. A prior writeback can also leave a phase
    // with pending arrivals or early completion bytes in the shared image.
    const auto word = backing(cta, off);
    if (!word) return nullptr;
    return &cta.mbarriers.emplace(off, MbarrierState::from_storage_word(word)).first->second;
}

Status Interpreter::do_syncs(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                             std::uint64_t pc, std::optional<Fault>* fault) {
    if (!mask) return Status::success();
    using V = isa::VariantClass;
    using Sync = MbarrierSync::Kind;
    const auto op = inst.variant_class;
    auto& local = ctas_[w.local_cta_id];
    Operands args(inst, w, *memory_);
    auto fail = [&](FaultKind kind, const std::string& cause, std::uint32_t lanes) {
        if (fault)
            *fault = Fault(kind, cause).set_pc(pc).set_cta(w.cta_id)
                         .set_warp(w.warp_id).set_active_mask(lanes).set_instruction(inst.word);
        return Status::failure(Error::invalid_argument(cause));
    };
    const auto reset = [&](CtaState& cta, std::uint32_t off, std::uint32_t lanes) {
        if (mechanism_) {
            if (auto hazard = mechanism_->reset_mbarrier(cta, off, lanes)) {
                if (fault) *fault = std::move(hazard);
                return false;
            }
        }
        record_mbarrier(w, lanes, cta, off, Sync::kReset);
        return true;
    };

    // In this interpreter SYNCS updates have already issued synchronously.
    // FLUSH does not publish a live cache entry to its shared backing.
    if (op == V::ksyncs_flush_) return Status::success();
    const bool evict = args.value("cctlop") == 0;
    if (op == V::ksyncs_cctl_all_) {
        if (evict)
            for (const auto& [off, _] : local.mbarriers)
                if (!reset(local, off, mask))
                    return Status::failure(Error::illegal_state("busy mbarrier cache"));
        writeback(local, evict);
        return Status::success();
    }
    if (op == V::ksyncs_uniform_exch_ || op == V::ksyncs_uniform_cas_ ||
        op == V::ksyncs_uniform_ld_) {
        auto off = args.u32(args.find({"URa"}), 0) +
                   static_cast<std::uint32_t>(args.value("URa_offset"));
        if (cluster_topology_ && (off >> 24) == cluster_topology_->cta_rank(w.cta_id))
            off &= 0x00ffffffu;
        if (off >= w.shared_top || !valid_word(local, off))
            return fail(off & 7 ? FaultKind::kAlignmentFault : FaultKind::kIllegalMemoryAccess,
                        "SYNCS uniform atomic requires an aligned shared word", mask);
        const auto* live = mbarrier_at(local, off, false);
        const auto old = live ? live->encode() : backing(local, off);
        const auto b = args.u64(args.find({"URb"}), 0);
        if (op == V::ksyncs_uniform_exch_ || (op == V::ksyncs_uniform_cas_ && b == old)) {
            // CAS compresses the adjacent URb (compare) and URc (new) pairs.
            const auto bits = op == V::ksyncs_uniform_exch_ ? b : args.u64(args.find({"URc"}), 0);
            if (!reset(local, off, mask))
                return Status::failure(Error::illegal_state("busy mbarrier word"));
            local.mbarriers[off] = MbarrierState::from_storage_word(bits);
        }
        args.write_pair(args.find({"URd"}), 0, old);
        return Status::success();
    }

    const auto ra = args.find({"Ra"});
    const auto rd = args.find({"Rd"});
    const auto rb = args.find({"Rb"});
    const auto pu = args.find({"Pu"});
    const auto bias = args.u32(args.find({"Ra_URc"}), 0) +
                      static_cast<std::uint32_t>(args.value("Ra_offset"));
    const auto param = static_cast<unsigned>(args.value("paramtype", 3));
    const auto retval = args.value("retval", op == V::ksyncs_tcnt_ ? 2 : 0);
    const bool drop = args.value("optout") != 0;
    // Per-thread arrive counts are important even when all lanes address
    // the same barrier. Model simultaneous arrivals in ascending lane order.
    for (auto bits = mask; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        const auto addr = args.u32(ra, lane) + bias;
        // Sink-only ARRIVE.RED accepts a mapped address. Rank zero in
        // that form must identify the first CTA, even when rank one issues.
        auto target = resolve_shared_target(w, addr, fault, retval == 2);
        if (!target) return Status::failure(Error::invalid_argument("SYNCS shared address"));
        auto& cta = ctas_[target->cta_local_idx];
        if (mechanism_ && &cta != &local) mechanism_->advance_shared(cta);
        const auto off = target->offset;
        if (!valid_word(cta, off))
            return fail(off & 7 ? FaultKind::kAlignmentFault : FaultKind::kIllegalMemoryAccess,
                        "SYNCS requires an aligned shared word", 1u << lane);
        if (op == V::ksyncs_cctl_) {
            if (evict && !reset(cta, off, 1u << lane))
                return Status::failure(Error::illegal_state("busy mbarrier word"));
            writeback(cta, evict, off);
            continue;
        }
        auto* barrier = mbarrier_at(cta, off, true);
        if (op == V::ksyncs_ld_) {
            // .WATCH has the same observed value as LD. Its monitoring
            // side effects remain uncharacterized.
            args.write_pair(rd, lane, barrier ? barrier->encode() : 0);
            continue;
        }
        if (!barrier) return fail(FaultKind::kIllegalState, "uninitialized mbarrier", 1u << lane);
        const auto value = args.u32(rb, lane);
        if (op == V::ksyncs_phasechk_) {
            auto r = mbarrier_phasechk(*barrier, value >> 31);
            if (r.fault) return fail(FaultKind::kIllegalState, r.error, 1u << lane);
            args.write_pred(pu, lane, r.predicate);
            if (mechanism_)
                mechanism_->watch_phase(lane, cta, off, !r.predicate && args.value("wait"));
            if (r.predicate) record_mbarrier(w, 1u << lane, cta, off, Sync::kAcquire);
            continue;
        }
        if (op != V::ksyncs_arrive_ && op != V::ksyncs_tcnt_)
            return do_unsupported(w, inst, pc, mask, fault);

        auto r = arrive(barrier, param, value, drop);
        if (r.fault) return fail(FaultKind::kIllegalState, r.error, 1u << lane);
        if (param != 2 && param != 3)
            record_mbarrier(w, 1u << lane, cta, off, Sync::kRelease, r.completion.completed);
        else if (r.completion.completed)
            // A0T1/A0TR can balance prior completions after the last
            // arrival. Publish the phase without adding another release.
            record_mbarrier(w, 0, cta, off, Sync::kComplete);
        if (retval != 2) {
            // OLDSTATE has an opaque low word. TMASK returns MACTIVE there,
            // including the actual leader bit when a single lane is elected.
            const auto token = (r.old_word & 0xffffffff00000000ull) | (retval == 1 ? mask : 0u);
            args.write_pair(rd, lane, token);
        }
    }
    return Status::success();
}

Status Interpreter::do_arrives(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                               std::uint64_t pc, std::optional<Fault>* fault) {
    Operands args(inst, w, *memory_);
    const auto mode = args.value("barop");
    if (mode != 1 && mode != 2) return do_unsupported(w, inst, pc, mask, fault);
    auto off = args.u32(args.find({"Ra_URc"}), 0) +
               static_cast<std::uint32_t>(args.value("Ra_offset"));
    if (cluster_topology_ && (off >> 24) == cluster_topology_->cta_rank(w.cta_id))
        off &= 0x00ffffffu;
    auto& cta = ctas_[w.local_cta_id];
    auto* barrier = off < w.shared_top ? mbarrier_at(cta, off, true) : nullptr;
    // cp.async.mbarrier.arrive lowers to SYNCS.A0T1 + ARRIVES.TRANSCNT.
    // Each thread contributes one transaction credit regardless of how
    // many bytes it copied. The .noinc form consumes an existing arrival.
    const auto count = static_cast<unsigned>(std::popcount(mask));
    if (mechanism_ && barrier && barrier->initialized && !barrier->corrupted &&
        !barrier->invalid && !barrier->locked &&
        mechanism_->defer_mbarrier(cta, off, mode == 1 ? count : 0, mode == 2 ? count : 0)) {
        record_mbarrier(w, mask, cta, off, MbarrierSync::Kind::kCopyRelease);
        return Status::success();
    }
    const auto result = mode == 2 ? mbarrier_notify(barrier, 0, count) :
                                   mbarrier_notify(barrier, count);
    if (!result.fault) {
        record_mbarrier(w, mask, cta, off, MbarrierSync::Kind::kCopyRelease,
                        result.completion.completed);
        return Status::success();
    }
    if (fault) {
        auto kind = valid_word(cta, off) ? FaultKind::kIllegalState :
                    off & 7 ? FaultKind::kAlignmentFault : FaultKind::kIllegalMemoryAccess;
        *fault = Fault(kind, result.error).set_pc(pc).set_cta(w.cta_id)
                     .set_warp(w.warp_id).set_active_mask(mask).set_instruction(inst.word);
    }
    return Status::failure(Error::invalid_argument(result.error));
}

}  // namespace semu
