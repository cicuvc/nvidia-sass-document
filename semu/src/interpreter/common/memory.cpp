// Memory ordering, shared addressing and LDGSTS.
#include "access.hpp"
#include "matrix.hpp"
#include "operands.hpp"
#include "checked.hpp"
#include "shared_address.hpp"
#include "special_registers.hpp"

#include <array>
#include <bit>
#include <cstring>
#include <sstream>

namespace semu {

Status access_failure(Error cause, unsigned lane, std::optional<std::uint64_t> address,
                      std::uint64_t bytes) {
    std::ostringstream message;
    message << cause.message() << " (lane " << lane << ", " << bytes
            << (bytes == 1 ? " byte" : " bytes");
    if (address) message << " at 0x" << std::hex << *address;
    message << ')';
    const auto code = cause.code();
    return Status::failure(Error(code, message.str(), std::move(cause)));
}

Status Interpreter::do_membar(WarpState& w, std::uint32_t mask,
                              const DecodedInstruction& inst) {
    Operands ops(inst, w, *memory_);
    const auto scov = ops.modifier_type("sco") == "VCONLY" ? 5 : ops.value("sco", 2);
    const auto scope = scov == 0 || scov == 6 ? AccessScope::kCta :
                       scov == 1 ? AccessScope::kSm : scov == 3 ? AccessScope::kSystem :
                       scov == 5 ? AccessScope::kVirtualCluster : AccessScope::kGpu;
    if (auto st = memory_->order_global(scope); !st.ok()) return st;
    record_fence(w, mask, race_scope(scope), RaceFence::kMembar, 0);
    return Status::success();
}

Status Interpreter::do_fence(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst) {
    const auto space = Operands(inst, w, *memory_).modifier_type("memType");
    if (space == "SONLY" || space == "TONLY") {
        if (space == "SONLY" && race_release_seen_)
            record_fence(w, mask, "cta", RaceFence::kSharedView, 0);
        if (auto& matrix = ctas_[w.local_cta_id].matrix)
            matrix->forget_activation();
        return Status::success();
    }
    if (auto st = memory_->order_global(AccessScope::kGpu); !st.ok()) return st;
    // FENCE.VIEW manages proxy visibility. It cannot serve as a generic
    // release/acquire fence for a pair of strong global accesses.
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

// Wider scopes use a data-cache CCTL.IVALL in addition to the wait on
// the load scoreboard. Cache maintenance does not release prior stores.
Status Interpreter::do_cctl(WarpState& w, std::uint32_t mask,
                            const DecodedInstruction& inst) {
    const auto waits = static_cast<unsigned>(inst.schedule.req_bit_set);
    if (!waits || !race_detector_ || !race_detector_->enabled()) return Status::success();
    Operands ops(inst, w, *memory_);
    if (ops.value("cop") == 4 && ops.value("cache") == 0 &&
        ops.modifier_type("cache") != "IONLY" && ops.modifier_type("cache") != "CONLY")
        record_fence(w, mask, "sys", RaceFence::kInvalidate, waits);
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
    const auto local = cluster_member(cluster, rank);
    if (local >= ctas_.size() || ctas_[local].cta_id != static_cast<int>(tgt_cta)) {
        if (fault) {
            *fault = Fault(
                FaultKind::kUnsupportedInstruction,
                "DSMEM target CTA " + std::to_string(tgt_cta) +
                " is not owned by this interpreter worker")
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
    const auto rank = cluster_topology_ ? cluster_topology_->cta_rank(w.cta_id) : 0;
    auto destination = [&](unsigned lane, std::uint64_t* address) {
        const auto base = std::uint64_t{ops.u32(rb, lane)} + shared_base;
        return checked_add(base, shared_disp, address);
    };
    auto source = [&](unsigned lane, std::uint64_t* address) {
        const auto base = wide ? ops.u64(ra, lane) : ops.u32(ra, lane);
        return checked_uadd(base, global_base, address) &&
               checked_add(*address, global_disp, address) && *address <= UINT64_MAX - (bytes - 1);
    };
    std::uint32_t goff[kLanesPerWarp]{}, soff[kLanesPerWarp]{};
    std::uint32_t reads = 0;
    // In fast mode cp.async is visible immediately. Read one complete
    // warp through MemoryService only after checking every lane. Any
    // refusal repeats the ordinary lane path with no committed effects.
    if (mask == ~0u && fast_mode() && options_.fast_backend != FastBackend::kScalar &&
        !debug_capture_ && !report_trace_ && !cluster_topology_ && !env_.cooperative_grid &&
        !options_.memory.fabric && options_.model.race == RaceMode::kOff &&
        options_.model.l1tex == L1TexMode::kOff && options_.model.l2 == L2Mode::kOff &&
        access.order == AccessOrder::kWeak && access.scope == AccessScope::kDefault &&
        !access.descriptor.va && std::endian::native == std::endian::little) {
        std::array<std::uint64_t, kLanesPerWarp> addresses;
        std::array<std::uint8_t, kLanesPerWarp * 16> values;
        // A false Pnz still writes zeros. Only the ordinary lane path
        // handles that case and partially enabled issue guards.
        unsigned lane = 0;
        for (; lane < kLanesPerWarp; ++lane) {
            std::uint64_t dst;
            if (!ops.pred(pnz, lane) || !destination(lane, &dst) ||
                dst > shared_limit || bytes > shared_limit - dst || dst % bytes ||
                !source(lane, &addresses[lane])) break;
            soff[lane] = static_cast<std::uint32_t>(dst);
        }
        auto payload = std::span(values).first(bytes * kLanesPerWarp);
        if (lane == kLanesPerWarp &&
            memory_->global_indexed_transfer(addresses, payload, bytes, false).ok()) {
            // Scatter in lane order, including repeated shared addresses.
            for (unsigned i = 0; i < kLanesPerWarp; ++i) {
                std::memcpy(cta.shared.data() + soff[i], values.data() + i * bytes, bytes);
                open.copies.push_back({bytes, i});
            }
            open.committed_bytes += bytes * kLanesPerWarp;
            ++fast_stats_.coalesced_instructions;
            return Status::success();
        }
    }
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        std::uint64_t address = 0;
        const bool valid = destination(lane, &address);
        const auto dst = cta_shared_offset(address, rank);
        if (!valid || dst > shared_limit || bytes > shared_limit - dst) {
            auto status = access_failure(
                Error(ErrorCode::kBadAddress, "LDGSTS shared destination out of bounds"),
                lane, valid ? std::optional{address} : std::nullopt, bytes);
            if (fault)
                *fault = memory_error_to_fault(status.error(), pc, w.warp_id)
                             .set_active_mask(1u << lane);
            return status;
        }
        MemValue val{};
        if (ops.pred(pnz, lane)) {
            std::uint64_t src = 0;
            if (!source(lane, &src)) {
                // Address-only profiler fixtures have no global backing.
                // Mark their prediction unavailable and never access wrapped VAs.
                if (!options_.memory.has_global() && !options_.memory.fabric &&
                    options_.model.l1tex == L1TexMode::kTraceOnly)
                    continue;
                return access_failure(Error(ErrorCode::kBadAddress, "LDGSTS source overflow"),
                                      lane, std::nullopt, bytes);
            }
            auto status = memory_->load_global(src, {bytes}, val, access);
            if (status.failed()) {
                status = access_failure(status.error(), lane, src, bytes);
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
