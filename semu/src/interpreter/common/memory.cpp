// Special registers, memory ordering, shared addressing and LDGSTS.

#include <semu/interpreter/interpreter.hpp>

#include <algorithm>
#include <cfenv>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>

#include <semu/fp/fast_fp.hpp>
#include <semu/fp/fp.hpp>
#include <semu/memory/l1tex_model.hpp>

#include <semu/decoder/shape_in.hpp>
#include "isa_data.hpp"

#include "shared.hpp"

namespace semu {
Status Interpreter::do_membar(WarpState& w, const DecodedInstruction& inst) {
    memory_->membar();
    if (race_detector_ && race_detector_->enabled()) {
        std::string scope = "gpu";
        // sco member present on membar_ / membar_async_ only (the tma
        // barrier form has no cohere-scope field).
        std::uint64_t scov = 2;
        if (inst.variant_class == isa::VariantClass::kmembar_ ||
            inst.variant_class == isa::VariantClass::kmembar_async_) {
            scov = static_cast<std::uint64_t>(
                static_cast<const shape::DecodedMEMBAR0*>(&inst)->sco);
        }
        if (scov == 0) scope = "cta";
        else if (scov == 1) scope = "sm";
        else if (scov == 3) scope = "sys";
        else if (scov == 5) scope = "vc";
        else scope = "gpu";
        RaceEvent ev;
        ev.kind = RaceEvent::kFence;
        ev.cta = static_cast<std::uint32_t>(w.cta_id);
        ev.sm = sm_of_cta(static_cast<std::uint32_t>(w.cta_id));
        ev.ordinal = race_ordinal_[ev.cta]++;
        ev.warp = static_cast<std::uint32_t>(w.warp_id);
        ev.scope = std::move(scope);
        race_log_.push_back(std::move(ev));
    }
    return Status::success();
}

Status Interpreter::do_fence(WarpState& w) {
    memory_->membar();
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
    (void)w; (void)inst; (void)pc;
    // Cluster-level error barrier: functional no-op in the single-writer
    // model.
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
    std::optional<Fault>* fault) {
    SharedTarget out;
    const std::uint32_t rank = shared_addr >> 24;
    const std::uint32_t off = shared_addr & 0xFFFFFF;
    if (!cluster_topology_ || rank == 0) {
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

// Functional LDGSTS (cp.async): perform the global->shared copy per active
// lane and accumulate committed bytes into the CTA's open async group.  Also
// records the trace-only coupled prediction (kept from the old trace-only
// path).
Status Interpreter::do_ldgsts(WarpState& w, std::uint32_t mask,
                              const DecodedInstruction& inst, std::uint64_t pc,
                              std::optional<Fault>* fault) {
    CtaState& cta = ctas_[static_cast<std::size_t>(w.local_cta_id)];
    std::uint32_t goff[kLanesPerWarp] = {};
    std::uint32_t soff[kLanesPerWarp] = {};
    // LDGSTS layouts vary: 6-op A [Rb,Rb_URc,Rb_offset,Ra,Ra_offset,Pnz];
    // 6-op B [Rb,Rb_offset,Ra,Ra_URc,Ra_offset,Pnz]; 7-op memdesc
    // [Rb,Rb_URc,Rb_offset,memdesc,Ra_URd,Ra,Ra_offset,Pnz]; 7-op desc_RRU
    // [Rb,Rb_offset,memdesc,Ra_URc,Ra,Ra_offset,Pnz].  Distinguish by the
    // kind of ops[1] (uniform register => A/memdesc, immediate => B/desc_RRU).
    std::uint64_t wide = 0, szv = 0;
    // LDGSTS6 (RUR/RR32U/RR64U/no-ra) vs kldgsts__desc_RRU (7-op) and
    // kldgsts_memdesc_ (8-op) — each form reads its own named fields.  The
    // shared-side base register (ops[0]) always is the `Rb` role; the
    // offset roles are Rb_offset / Ra_offset; the global base is `Ra`.
    const shape::OperandValue* sbase_op = nullptr;
    const shape::OperandValue* goff_op = nullptr;
    const shape::OperandValue* soff_op = nullptr;
    const shape::OperandValue* gbase_op = nullptr;
    // Uniform base (Ra_URc / Ra_URd) contributes the high 32 bits on the
    // RR/memdesc layouts; the RUR layouts carry none (base stays 0).
    std::uint64_t ur_base = 0;
    if (inst.variant_class != isa::VariantClass::kldgsts__desc_RRU &&
        inst.variant_class != isa::VariantClass::kldgsts_memdesc_) {
        const bool is_rur =
            inst.variant_class == isa::VariantClass::kldgsts__RUR ||
            inst.variant_class == isa::VariantClass::kldgsts_no_ra__RUR;
        if (is_rur) {
            const auto& d = *static_cast<const shape::DecodedLDGSTS6_0*>(&inst);
            wide = static_cast<std::uint64_t>(d.input_reg_sz_64_dist);
            szv = static_cast<std::uint64_t>(d.sz);
            sbase_op = &d.Rb; gbase_op = &d.Ra;
            goff_op = &d.Ra_offset; soff_op = &d.Rb_offset;
        } else {
            const auto& d = *static_cast<const shape::DecodedLDGSTS6_1*>(&inst);
            wide = static_cast<std::uint64_t>(d.input_reg_sz_64_dist);
            szv = static_cast<std::uint64_t>(d.sz);
            sbase_op = &d.Rb; gbase_op = &d.Ra;
            goff_op = &d.Ra_offset; soff_op = &d.Rb_offset;
            ur_base = read_ur_pair_ov(w, d.Ra_URc);
        }
    } else if (inst.variant_class == isa::VariantClass::kldgsts_memdesc_) {
        // 8-op memdesc: [Rb,Rb_URc,Rb_offset,memdesc,Ra_URd,Ra,Ra_offset,Pnz]
        const auto& d = *static_cast<const shape::DecodedLDGSTS8*>(&inst);
        wide = static_cast<std::uint64_t>(d.input_reg_sz_64_dist);
        szv = static_cast<std::uint64_t>(d.sz);
        sbase_op = &d.Rb; gbase_op = &d.Ra;
        goff_op = &d.Ra_offset; soff_op = &d.Rb_offset;
        ur_base = read_ur_pair_ov(w, d.Ra_URd);
    } else {
        // 7-op desc_RRU: [Rb,Rb_offset,memdesc,Ra_URc,Ra,Ra_offset,Pnz]
        const auto& d = *static_cast<const shape::DecodedLDGSTS7*>(&inst);
        wide = static_cast<std::uint64_t>(d.input_reg_sz_64_dist);
        szv = static_cast<std::uint64_t>(d.sz);
        sbase_op = &d.Rb; gbase_op = &d.Ra;
        goff_op = &d.Ra_offset; soff_op = &d.Rb_offset;
        ur_base = read_ur_pair_ov(w, d.Ra_URc);
    }
    const std::int64_t rao_v = shape::operand_value_as_i64(*goff_op);
    const std::int64_t rbo_v = shape::operand_value_as_i64(*soff_op);
    const std::uint32_t ew = szv == 1 ? 8u : szv == 2 ? 16u : 4u;

    std::uint32_t goff_valid_mask = 0;
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (!(mask & (1u << lane))) continue;
        ThreadState& t = w.threads[lane];
        if (!t.active || t.exited) continue;
        const std::uint64_t s = read_reg_ov(t, *sbase_op);
        std::uint64_t g = 0;
        if (wide) {
            g = read_addr_pair_ov(t, *gbase_op);
        } else {
            g = read_reg_ov(t, *gbase_op);
        }
        std::uint64_t gadd = 0, gv = 0, sv = 0;
        if (!checked_uadd(g, ur_base, &gadd) ||
            !checked_add(gadd, rao_v, &gv) ||
            !checked_add(s, rbo_v, &sv)) {
            continue;  // lane excluded: address computation failed
        }
        goff[lane] = static_cast<std::uint32_t>(gv);
        soff[lane] = static_cast<std::uint32_t>(sv);
        goff_valid_mask |= (1u << lane);
        MemValue val{};
        Status st = memory_->ldg(DevicePtr{0}, gv, 0,
                                 MemWidthInfo{ew, false, true}, val);
        if (st.failed()) {
            if (fault) {
                *fault = memory_error_to_fault(
                             st.error(), pc,
                             static_cast<std::uint32_t>(w.warp_id))
                             .set_active_mask(mask & (1u << lane));
            }
            return Status::failure(Error::internal("memory fault"));
        }
        if (sv > cta.shared.size() || ew > cta.shared.size() - sv) {
            if (fault) {
                *fault = Fault(FaultKind::kIllegalMemoryAccess,
                               "LDGSTS shared destination out of bounds")
                             .set_pc(pc)
                             .set_warp(static_cast<std::uint32_t>(w.warp_id))
                             .set_active_mask(mask & (1u << lane));
            }
            return Status::failure(Error::internal("memory fault"));
        }
        if (mechanism_) {
            if (auto hazard = mechanism_->shared_access(cta, lane, sv, ew, true)) {
                if (fault) *fault = std::move(hazard);
                return Status::failure(Error::internal("asynchronous copy conflict"));
            }
        }
        if (!mechanism_ || !mechanism_->stage_async_copy(sv, val, ew)) {
            for (std::uint32_t i = 0; i < ew; ++i)
                cta.shared[sv + i] =
                    static_cast<std::uint8_t>(val[i / 4] >> (8 * (i % 4)));
        }
        // Race + profiler observability: the committed global read range and
        // the shared write range.
        if (race_detector_ && race_detector_->enabled()) {
            record_race_access(w, inst, pc, static_cast<std::uint32_t>(lane),
                               AddressSpace::kGlobal, gv, ew, false, false, "",
                               "");
            record_race_access(w, inst, pc, static_cast<std::uint32_t>(lane),
                               AddressSpace::kShared, sv, ew, true, false, "",
                               "");
        }
    }
    // cp.async committed-bytes accounting: each lane commits `ew` bytes.
    const std::uint32_t committed = static_cast<std::uint32_t>(
        __builtin_popcount(goff_valid_mask)) * ew;
    if (committed) {
        auto& open = cta.open_group(w.warp_id);
        for (auto bits = goff_valid_mask; bits; bits &= bits - 1)
            open.copies.push_back({ew, static_cast<unsigned>(std::countr_zero(bits))});
        open.committed_bytes += committed;
    }
    // Trace-only coupled prediction (kept for the L1TEX profiler).  The
    // coupled event carries ldgsts_goff/ldgsts_soff, which the profiler uses
    // to recompute the extended access-set counters — so no separate raw
    // event is emitted here (the profiler's expansion must match this
    // functional copy exactly; tests verify that).
    if (options_.model.l1tex == L1TexMode::kTraceOnly) {
        record_coupled_l1_to_shared(w, inst, pc, goff_valid_mask, goff, soff,
                                    ew, goff_valid_mask != mask);
    }
    // Phase 7 debug capture: shared writes committed.
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (!(goff_valid_mask & (1u << lane))) continue;
        record_debug_access(w, static_cast<std::uint32_t>(lane),
                            AddressSpace::kShared, soff[lane], ew, true, false);
    }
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

// ---------------------------------------------------------------------------
// Phase 9 subset: TMA family (UTMALDG / UTMASTG / UTMAREDG /
// UTMACMDFLUSH / UTMACCTL)
// ---------------------------------------------------------------------------
// UTMALDG: tensor load (global -> shared).  One elected thread issues it on
// the uniform datapath.  URb is the coordinate block:
//   {URb+0 = dst smem, URb+1 = mbarrier addr, URb+2 = coord[rank-1], ...,
//    last = coord[0]}  (2D verified; higher ranks follow ISRC_B_SIZE).
// URa = 64-bit pointer to the 128-byte tensor-map descriptor in global memory.
// The copy engine decrements the mbarrier's pending tx count by the tile
// bytes as data lands (complete_tx) — that flips the phase when drained.
//
// UTMASTG / UTMAREDG: tensor store / reduce (shared -> global).  URb block:
//   {URb+0 = shared src, URb+1 = coord[rank-1], ..., coord[0]} (no mbarrier).
// Completion is via the bulk-async-group (UTMACMDFLUSH + DEPBAR.LE).
//
// All are decode-only safe: an unparseable descriptor / im2col / swizzle tile
// faults as kNotSupported rather than fabricating a wrong copy.
// ===========================================================================
// Phase 9 subset: TMA family — one handler per instruction (plan-b refactor).
// prepare_tma fetches/parses the 128-byte tensor-map descriptor + coordinate
// block and expands the tile; do_utmaldg/do_utmastg/do_utmaredg then run the
// direction-specific copy; flush/ctl are standalone no-ops.
// ===========================================================================

// URb (coordinate block base) / URa (128-bit descriptor pointer pair) sit at
// ops[1]/ops[2] in every UTMALDG/UTMASTG/UTMAREDG form (the desc forms append
// desc/URe at [3]/[4]).  Fetches the descriptor, parses the tensor map,
// reads the coordinate block from URb and expands the tile.  On success `out`
// carries the committed access set + the direction-specific URb fields.
std::uint32_t Interpreter::special_register_value(SpecialReg sr,
                                                  std::uint32_t cta_id,
                                                  std::uint32_t warp_id,
                                                  int lane) const {
    return resolve_sr(sr, lane, static_cast<int>(warp_id),
                      static_cast<int>(cta_id), env_);
}

// Phase 9 tensor core: HMMA / QMMA / OMMA (dense F32-accumulator shapes).
//
// Functional semantics is delegated to semu::tensor (the C++ port of
// tools/hmma_model.py), so the interpreter result equals the Python model
// bit-for-bit by construction.  Per lane the handler reads the lane's own
// fragment registers (consecutive words from each base operand), folds the
// k-products via the engine's fragment functions and writes the 4 F32
// accumulator words to Rd..Rd+3.
//
// Hardware contract: HMMA/QMMA/OMMA results are NOT scoreboarded on the
// tensor pipe (INST_TYPE_COUPLED_MATH).  A D read closer than ~16 instructions
// after the MMA faults 0x715 on SM120; the interpreter is synchronous, so it
// does not need the padding itself, but hand-written tests keep the NOPs to
// stay faithful to the hardware contract (see AGENTS.md / ASSEMBLER_MANUAL.md).
// ===========================================================================
// Phase 9 tensor core — one handler per mnemonic (plan-b refactor).  The
// per-lane fragment compute is the shared `tensor_lane_core` (mode:
// 0=HMMA 1=QMMA 2=OMMA); each do_<MNEMONIC> casts its concrete shape, applies
// the dense-shape gates and resolves tensor::Shape/Format.
// ===========================================================================

// Unsupported tensor variant fault (sparse / indexedRF / rowcol / scale /
// F16-accumulator alternatives are decode-only).
Status Interpreter::do_shfl(WarpState& w, std::uint32_t mask,
                            const DecodedInstruction& inst) {
    // SHFL.idx/mode Pu, Rd, Ra, Sb/Rb, Rc/Sc — warp shuffle.
    // Roles: [Pu, Rd, Ra, 2nd (idx), 3rd (segment base)].
    const auto& d = *static_cast<const shape::DecodedSHFL5*>(&inst);
    const std::uint64_t mode = static_cast<std::uint64_t>(d.shflmd);
    // Gather all active-lane Ra values (per-lane).
    std::array<std::uint32_t, kLanesPerWarp> vals{};
    for (int lane = 0; lane < kLanesPerWarp; ++lane)
        vals[lane] = read_reg_ov(w.threads[lane], d.Ra);
    const auto seg_kind = static_cast<shape::OperandKind>(d.c.kind);
    const std::int64_t seg_v = shape::operand_value_as_i64(d.c);
    const auto idx_kind = static_cast<shape::OperandKind>(d.b.kind);
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (!(mask & (1u << lane))) continue;
        ThreadState& t = w.threads[lane];
        if (!t.active || t.exited) continue;
        const std::uint32_t seg =
            (seg_kind == shape::OperandKind::kRegister && seg_v != 255)
            ? read_reg_ov(t, d.c) & 0x1f
            : 0;
        std::uint32_t idx = 0;
        if (idx_kind == shape::OperandKind::kUImm ||
            idx_kind == shape::OperandKind::kSImm) {
            idx = static_cast<std::uint32_t>(
                      shape::operand_value_as_i64(d.b)) &
                  0x1f;
        } else if (idx_kind == shape::OperandKind::kRegister) {
            idx = read_reg_ov(t, d.b) & 0x1f;
        }
        int srclane = -1;
        const int laneid = lane;
        switch (mode) {
            case 0:  // IDX: source lane = seg_base + idx
                srclane = static_cast<int>(seg + (idx & 0x1f));
                break;
            case 1:  // UP: source lane = lane - idx (own if out of range)
                srclane = laneid - static_cast<int>(idx);
                break;
            case 2:  // DOWN: source lane = lane + idx (own if >= bound)
                srclane = laneid + static_cast<int>(idx);
                break;
            case 3:  // BFLY: source lane = lane ^ idx
                srclane = laneid ^ static_cast<int>(idx);
                break;
            default: break;
        }
        const bool valid = (srclane >= 0 && srclane < kLanesPerWarp);
        if (valid && (mask & (1u << srclane))) {
            write_rd_ov(w, t, d.Rd, vals[srclane], 0);
            write_pred_ov(t, d.Pu, true);
        } else {
            write_rd_ov(w, t, d.Rd, vals[lane], 0);
            write_pred_ov(t, d.Pu, false);
        }
    }
    return Status::success();
}


}  // namespace semu
