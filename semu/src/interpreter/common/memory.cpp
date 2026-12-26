// Memory ordering, shared addressing and LDGSTS.
#include "access.hpp"
#include "matrix.hpp"
#include "operands.hpp"
#include "checked.hpp"
#include "special_registers.hpp"

#include <bit>

namespace semu {
Status Interpreter::do_membar(WarpState& w, const DecodedInstruction& inst) {
    Operands ops(inst, w, *memory_);
    const auto scov = ops.modifier_type("sco") == "VCONLY" ? 5 : ops.value("sco", 2);
    const auto scope = scov == 0 || scov == 6 ? AccessScope::kCta :
                       scov == 1 ? AccessScope::kSm : scov == 3 ? AccessScope::kSystem :
                       scov == 5 ? AccessScope::kVirtualCluster : AccessScope::kGpu;
    if (auto st = memory_->order_global(scope); !st.ok()) return st;
    if (race_detector_ && race_detector_->enabled()) {
        constexpr const char* names[]{"nosco", "cta", "sm", "vc", "gpu", "sys"};
        RaceEvent ev;
        ev.kind = RaceEvent::kFence;
        ev.cta = static_cast<std::uint32_t>(w.cta_id);
        ev.sm = sm_of_cta(static_cast<std::uint32_t>(w.cta_id));
        ev.ordinal = race_ordinal_[ev.cta]++;
        ev.warp = static_cast<std::uint32_t>(w.warp_id);
        ev.scope = names[static_cast<unsigned>(scope)];
        race_log_.push_back(std::move(ev));
    }
    return Status::success();
}

Status Interpreter::do_fence(WarpState& w, const DecodedInstruction& inst) {
    const auto space = Operands(inst, w, *memory_).modifier_type("memType");
    if (space == "SONLY" || space == "TONLY") {
        if (auto& matrix = ctas_[w.local_cta_id].matrix)
            matrix->forget_activation();
        return Status::success();
    }
    if (auto st = memory_->order_global(AccessScope::kGpu); !st.ok()) return st;
    if (race_detector_ && race_detector_->enabled()) {
        // FENCE (fence.g / fence.membar.gl): gpu scope.
        RaceEvent ev;
        ev.kind = RaceEvent::kFence;
        ev.cta = static_cast<std::uint32_t>(w.cta_id);
        ev.sm = sm_of_cta(static_cast<std::uint32_t>(w.cta_id));
        ev.ordinal = race_ordinal_[ev.cta]++;
        ev.warp = static_cast<std::uint32_t>(w.warp_id);
        ev.scope = "gpu";
        race_log_.push_back(std::move(ev));
    }
    return Status::success();
}

Status Interpreter::do_errbar(WarpState& w, const DecodedInstruction& inst,
                              std::uint64_t pc) {
    (void)w; (void)inst; (void)pc;
    // Cache/error-reporting barrier emitted around MEMBAR (IVALL): functional
    // no-op in the single-writer model.
    return Status::success();
}

Status Interpreter::do_cgaerrbar(WarpState& w, const DecodedInstruction& inst,
                                  std::uint64_t pc) {
    (void)inst;
    (void)pc;
    w.cluster_barrier.ordered = true;
    return Status::success();
}

Status Interpreter::do_cctl(WarpState& w, const DecodedInstruction& inst,
                            std::uint64_t pc) {
    (void)w; (void)inst; (void)pc;
    // Cache control (IVALL/WBALL around MEMBAR): functional no-op.
    return Status::success();
}

// Deterministic CTA -> SM mapping (High-3): with simulated_sm_count > 1 the
// CTA's SM is cta % count (explicit multi-SM topology shared by the race, L2
// and subcore layers); with 1 the launch's env_.sm_id applies.
std::uint32_t Interpreter::sm_of_cta(std::uint32_t cta) const {
    const std::uint32_t n =
        options_.model.simulated_sm_count > 0
            ? options_.model.simulated_sm_count
            : 1;
    if (n > 1) return cta % n;
    return static_cast<std::uint32_t>(env_.sm_id);
}

// ---------------------------------------------------------------------------
// Phase 9 subset: mbarrier / TMA / cp.async functional handlers
// ---------------------------------------------------------------------------

// Resolve a shared byte offset into the (CTA-local index, offset) pair.
// When clusters are enabled and the address's high byte is a nonzero cluster
// rank, translate to the peer CTA's shared window (DSMEM).  Cross-CTA access
// only works when the target CTA is present in THIS interpreter instance
// (single worker / the worker owning that CTA); otherwise it is a structured
// error.
std::optional<Interpreter::SharedTarget> Interpreter::resolve_shared_target(
    const WarpState& w, std::uint32_t shared_addr,
    std::optional<Fault>* fault, bool explicit_rank) {
    SharedTarget out;
    const std::uint32_t rank = shared_addr >> 24;
    const std::uint32_t off = shared_addr & 0xFFFFFF;
    if (off >= w.shared_top) {
        if (fault)
            *fault = Fault(FaultKind::kIllegalMemoryAccess, "address above USETSHMSZ bound")
                         .set_warp(w.warp_id).set_cta(w.cta_id);
        return std::nullopt;
    }
    if (!cluster_topology_ || (rank == 0 && !explicit_rank)) {
        out.cta_local_idx = static_cast<std::size_t>(w.local_cta_id);
        out.offset = shared_addr;
        out.target_rank = 0;
        return out;
    }
    // DSMEM: rank -> grid-linear target CTA within the source CTA's cluster.
    const std::uint64_t src_cta = static_cast<std::uint64_t>(w.cta_id);
    const std::uint64_t cluster = cluster_topology_->cluster_id(src_cta);
    if (!cluster_topology_->valid_rank(rank)) {
        if (fault) {
            *fault = Fault(FaultKind::kIllegalMemoryAccess,
                           "DSMEM rank " + std::to_string(rank) +
                               " out of range for cluster size " +
                               std::to_string(cluster_topology_->cluster_size()))
                         .set_warp(static_cast<std::uint32_t>(w.warp_id));
        }
        return std::nullopt;
    }
    const std::uint64_t tgt_cta =
        cluster_topology_->grid_cta(cluster, rank);
    // Find the target CTA's local index (must be in this worker's subset).
    std::size_t local = 0;
    bool found = false;
    for (; local < ctas_.size(); ++local) {
        if (ctas_[local].cta_id == static_cast<int>(tgt_cta)) {
            found = true;
            break;
        }
    }
    if (!found) {
        if (fault) {
            *fault = Fault(
                FaultKind::kUnsupportedInstruction,
                "DSMEM target CTA " + std::to_string(tgt_cta) +
                    " is not owned by this interpreter worker (cluster "
                    "cross-CTA access requires single-worker determinism)")
                    .set_warp(static_cast<std::uint32_t>(w.warp_id));
        }
        return std::nullopt;
    }
    out.cta_local_idx = local;
    out.offset = off;
    out.target_rank = rank;
    return out;
}

// cp.async uses two distinct predicates. The issue guard removes lanes
// entirely. A false Pnz suppresses the global read and still commits zeros
// to the destination (ptxas cp.async ... ignore-src on sm90/100/120).
Status Interpreter::do_ldgsts(WarpState& w, std::uint32_t mask,
                              const DecodedInstruction& inst, std::uint64_t pc,
                              std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    const auto sz = ops.value("sz") - (ops.modifier_type("sz") == "SZ_32_64_128" ? 4 : 0);
    if (sz < 0 || sz > 2) return do_unsupported(w, inst, pc, mask, fault);
    const unsigned bytes = 4u << sz;
    const auto ra = ops.find({"Ra"});
    const auto rb = ops.find({"Rb"});
    const auto pnz = ops.find({"Pnz"});
    const bool wide = ops.has("input_reg_sz_64_dist");
    // A descriptor pair controls cache policy. Only non-descriptor forms
    // use the uniform operand as an additive global address component.
    const auto global_base = ops.find({"memoryDescriptor"}) ? 0 :
                             ops.u64(ops.find({"Ra_URc"}), 0);
    const auto access = global_access(ops);
    const auto shared_base = ops.u32(ops.find({"Rb_URc"}), 0);
    const auto global_disp = Operands::literal(ops.find({"Ra_offset"}));
    const auto shared_disp = Operands::literal(ops.find({"Rb_offset"}));

    auto& cta = ctas_[w.local_cta_id];
    auto& open = cta.open_group(w.warp_id);
    const auto shared_limit = w.shared_limit(cta.shared.size());
    std::uint32_t goff[kLanesPerWarp]{}, soff[kLanesPerWarp]{};
    std::uint32_t reads = 0;
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        const auto s = std::uint64_t{ops.u32(rb, lane)} + shared_base;
        std::uint64_t dst = 0;
        if (!checked_add(s, shared_disp, &dst) || dst > shared_limit ||
            bytes > shared_limit - dst) {
            if (fault)
                *fault = Fault(FaultKind::kIllegalMemoryAccess,
                               "LDGSTS shared destination out of bounds")
                             .set_pc(pc).set_warp(w.warp_id).set_active_mask(1u << lane);
            return Status::failure(Error::internal("memory fault"));
        }
        MemValue val{};
        if (ops.pred(pnz, lane)) {
            const auto g = wide ? ops.u64(ra, lane) : ops.u32(ra, lane);
            std::uint64_t src = 0;
            if (!checked_uadd(g, global_base, &src) ||
                !checked_add(src, global_disp, &src) || src > UINT64_MAX - (bytes - 1)) {
                // Address-only profiler fixtures have no global backing.
                // Mark their prediction unavailable and never access wrapped VAs.
                if (!options_.memory.global && !options_.memory.fabric &&
                    options_.model.l1tex == L1TexMode::kTraceOnly)
                    continue;
                return Status::failure(Error(ErrorCode::kBadAddress, "LDGSTS source overflow"));
            }
            auto status = memory_->load_global(src, {bytes}, val, access);
            if (status.failed()) {
                if (fault)
                    *fault = memory_error_to_fault(status.error(), pc, w.warp_id)
                                 .set_active_mask(1u << lane);
                return status;
            }
            goff[lane] = static_cast<std::uint32_t>(src);
            reads |= 1u << lane;
            if (race_detector_ && race_detector_->enabled())
                record_race_access(w, inst, pc, lane, AddressSpace::kGlobal, src, bytes,
                                   false, false, "", "");
            if (l2_engine_enabled_)
                record_l2_access(w, inst, pc, mask, "load", AddressSpace::kGlobal, src, bytes, lane);
            record_debug_access(w, lane, AddressSpace::kGlobal, src, bytes, false, false);
        }
        if (mechanism_) {
            if (auto hazard = mechanism_->shared_access(cta, lane, dst, bytes, true)) {
                if (fault) *fault = std::move(hazard);
                return Status::failure(Error::internal("asynchronous copy conflict"));
            }
        }
        if (!mechanism_ || !mechanism_->stage_async_copy(dst, val, bytes)) {
            for (unsigned i = 0; i < bytes; ++i)
                cta.shared[dst + i] = static_cast<std::uint8_t>(val[i / 4] >> (8 * (i % 4)));
        }
        soff[lane] = static_cast<std::uint32_t>(dst);
        open.copies.push_back({bytes, lane});
        open.committed_bytes += bytes;
        if (race_detector_ && race_detector_->enabled())
            record_race_access(w, inst, pc, lane, AddressSpace::kShared, dst, bytes,
                               true, false, "", "");
        record_debug_access(w, lane, AddressSpace::kShared, dst, bytes, true, false);
    }
    // UnifiedV1 requires a matched pair of accesses per lane.
    if (options_.model.l1tex == L1TexMode::kTraceOnly)
        record_coupled_l1_to_shared(w, inst, pc, reads, goff, soff, bytes, reads != mask);
    return Status::success();
}

// High-4: warp-linear id across the whole launch.  ceil(block_threads/32) so
// a block smaller than 32 threads still gives each warp a distinct id (floor
// division collapsed every warp of such a block onto the same id).
std::uint64_t Interpreter::warp_linear_id(const WarpState& w) const {
    const std::uint64_t block_threads = static_cast<std::uint64_t>(
        env_.block[0]) * env_.block[1] * env_.block[2];
    const std::uint64_t warps_per_cta =
        (block_threads + kLanesPerWarp - 1) / kLanesPerWarp;
    return static_cast<std::uint64_t>(w.cta_id) * warps_per_cta +
           static_cast<std::uint64_t>(w.warp_id);
}

std::uint32_t Interpreter::special_register_value(SpecialReg sr,
                                                  std::uint32_t cta_id,
                                                  std::uint32_t warp_id,
                                                  int lane) const {
    return resolve_sr(sr, lane, static_cast<int>(warp_id),
                      static_cast<int>(cta_id), env_);
}

}  // namespace semu
