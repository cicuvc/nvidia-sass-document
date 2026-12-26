#include "host_workers.hpp"
#include "operands.hpp"

#include <algorithm>
#include <bit>

namespace semu {

Status Interpreter::do_async_control(WarpState& w, std::uint32_t mask,
                                     const DecodedInstruction& inst, std::uint64_t pc,
                                     std::optional<Fault>* fault) {
    using Op = isa::Mnemonic;
    using Sync = MbarrierSync::Kind;
    if (!mask) return Status::success();

    auto& local = ctas_[w.local_cta_id];
    Operands args(inst, w, *memory_);
    const unsigned lane = std::countr_zero(mask);
    auto fail = [&](Error error) {
        if (fault) {
            auto f = memory_error_to_fault(error, pc, w.warp_id);
            if (error.code() == ErrorCode::kIllegalState)
                f = Fault(FaultKind::kIllegalState, error.message());
            if (error.code() == ErrorCode::kInvalidArgument)
                f = Fault(FaultKind::kInvalidInstruction, error.message());
            *fault = f.set_pc(pc).set_cta(w.cta_id).set_warp(w.warp_id)
                       .set_active_mask(mask).set_instruction(inst.word);
        }
        return Status::failure(std::move(error));
    };
    switch (inst.mnemonic) {
        case Op::kPREEXIT:
            // griddepcontrol.launch_dependents is idempotent within a CTA.
            local.dependents_released = true;
            return Status::success();
        case Op::kACQBULK:
            // All predecessor grids have completed on our serial launch path.
            return Status::success();
        case Op::kACQSHMINIT:
            // Launch-time shared initialization is complete before issue.
            // This acquire does not drain ordinary UMEMSETS operations.
            return Status::success();
        case Op::kUSETSHMSZ: {
            // The launch window includes the reserved prefix. The physical
            // backing can end inside its last 128-byte allocation unit.
            const auto top = w.shared_top == UINT32_MAX ?
                static_cast<std::uint32_t>((local.shared.size() + 127) & ~std::size_t{127}) :
                w.shared_top;
            if (inst.variant_class == isa::VariantClass::kusetshmsz__FLUSH) {
                w.shared_committed_top = top;
                return Status::success();
            }
            const auto next = args.u32(args.find({"Sb", "URb"}), lane);
            if (next % 128 || next > top)
                return fail(Error::invalid_argument("invalid shared window shrink"));
            w.shared_top = next;
            return Status::success();
        }
        case Op::kUMEMSETS: case Op::kUGETNEXTWORKID:
            break;
        default:
            return do_unsupported(w, inst, pc, mask, fault);
    }

    const auto addr = args.u32(args.find({"URa"}), lane);
    const auto rank = cluster_topology_ ? cluster_topology_->cta_rank(w.cta_id) : 0;
    auto is_local = [&](std::uint32_t ptr) {
        return (ptr >> 24) == 0 || (ptr >> 24) == rank;
    };
    if (!is_local(addr)) return fail(Error(ErrorCode::kBadAddress, "expected local shared address"));
    auto check_write = [&](CtaState& target, std::uint32_t off, std::uint32_t bytes) {
        if (std::uint64_t{off} + bytes > w.shared_limit(target.shared.size()))
            return fail(Error(ErrorCode::kOob, "shared range out of bounds"));
        if (mechanism_) {
            auto hazard = mechanism_->shared_access(target, lane, off, bytes, true);
            if (hazard) {
                if (fault) *fault = std::move(hazard);
                return Status::failure(Error::illegal_state("shared write hazard"));
            }
        }
        return Status::success();
    };
    auto record_write = [&](CtaState& owner, std::uint32_t off, std::uint32_t bytes) {
        record_debug_access(w, lane, AddressSpace::kShared, off, bytes, true, false);
        record_race_access(w, inst, pc, lane, AddressSpace::kShared, off, bytes, true,
                           false, "", "", &owner);
        if (options_.model.l1tex != L1TexMode::kOff) {
            std::vector<LaneByteRange> ranges(kLanesPerWarp);
            ranges[lane] = {off, bytes, true};
            record_memory_event(w, inst, pc, mask, "store", bytes, AddressSpace::kShared,
                                true, ranges, 1u << lane);
        }
    };
    const auto base = addr & 0x00ffffffu;
    if (inst.mnemonic == Op::kUMEMSETS) {
        const auto offset = base + args.value("URa_offset");
        const auto count = args.u32(args.find({"URc"}), lane);
        if (offset < 0 || offset > 0x00ffffff || count > (1u << 21))
            return fail(Error(ErrorCode::kOob, "invalid UMEMSETS range"));
        if (offset % 8)
            return fail(Error(ErrorCode::kAlignmentViolation, "unaligned UMEMSETS"));
        const auto bytes = count * 8u;
        if (!bytes) return Status::success();
        auto status = check_write(local, offset, bytes);
        if (status.failed()) return status;
        std::fill_n(local.shared.begin() + offset, bytes, 0);
        record_write(local, offset, bytes);
        return Status::success();
    }

    // UGETNEXTWORKID. Validate every multicast destination before changing
    // shared memory or the mbarrier at any rank.
    const auto bar = args.u32(args.find({"URb"}), lane);
    if (!is_local(bar)) return fail(Error(ErrorCode::kBadAddress, "expected local work barrier"));
    const auto barrier = bar & 0x00ffffffu;
    if (base % 16 || barrier % 8)
        return fail(Error(ErrorCode::kAlignmentViolation, "unaligned work response or barrier"));
    if (base < barrier + 8 && barrier < base + 16)
        return fail(Error::illegal_state("work response overlaps completion barrier"));

    const bool all = args.value("cast") != 0 && cluster_topology_.has_value();
    const unsigned size = all ? cluster_topology_->cluster_size() : 1;
    std::vector<std::pair<CtaState*, MbarrierState*>> targets;
    for (unsigned i = 0; i < size; ++i) {
        auto* owner = &local;
        if (all) {
            auto peer = resolve_shared_target(w, (i << 24) | base, fault, true);
            if (!peer) return Status::failure(Error::invalid_argument("invalid work response rank"));
            owner = &ctas_[peer->cta_local_idx];
        }
        auto status = check_write(*owner, base, 16);
        if (status.failed()) return status;
        if (barrier + 8 > w.shared_limit(owner->shared.size()))
            return fail(Error(ErrorCode::kOob, "work barrier out of bounds"));
        auto* state = mbarrier_at(*owner, barrier, true);
        if (!state || !state->initialized || state->locked || state->invalid || state->corrupted)
            return fail(Error::illegal_state("invalid work completion barrier"));
        targets.emplace_back(owner, state);
    }

    // Steal through the same allocator as the workers, once per request
    // even when broadcasting. Eager launches have no pending candidates.
    // PTX query_cancel on both Blackwell targets extracts x, packed y/z
    // and bit zero of word two. GB202's no-work handle starts with 2.
    MemValue response{2, 0, 0, 0};
    if (pending_ctas_ && env_.grid[1] <= 65536 && env_.grid[2] <= 65536) {
        if (auto claim = pending_ctas_->claim()) {
            // query_cancel.get_first_ctaid names the rank-zero block,
            // including in a multidimensional cluster tiling.
            const auto id = cluster_topology_
                ? static_cast<unsigned>(cluster_topology_->grid_cta(*claim, 0)) : *claim;
            const auto yz = id / env_.grid[0];
            response = {id % env_.grid[0], yz % env_.grid[1] | (yz / env_.grid[1] << 16), 1, 0};
        }
    }
    for (auto [owner, state] : targets) {
        if (!mechanism_ || !mechanism_->stage_bulk_copy(*owner, base, response, 16)) {
            auto status = MemoryService::sts(owner->shared, base, 0, {16}, response);
            if (status.failed()) return fail(status.take_error());
        }
        record_mbarrier(w, 1u << lane, *owner, barrier, Sync::kBulkBegin);
        record_write(*owner, base, 16);
        bool complete = false;
        if (!mechanism_ || !mechanism_->defer_mbarrier(*owner, barrier, 0, 16)) {
            auto result = mbarrier_notify(state, 0, 16);
            if (result.fault) return fail(Error::illegal_state(result.error));
            complete = result.completion.completed;
        }
        record_mbarrier(w, 1u << lane, *owner, barrier, Sync::kBulkRelease, complete);
    }
    return Status::success();
}

}  // namespace semu
