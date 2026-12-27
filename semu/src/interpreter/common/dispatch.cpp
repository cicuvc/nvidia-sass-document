#include <semu/interpreter/interpreter.hpp>

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdio>
#include <cstring>

#include <semu/decoder/shape_in.hpp>
#include "coverage.hpp"
#include "packed.hpp"
#include "predicate.hpp"
#include "integer.hpp"
#include "sfu.hpp"
#include "fp_vector.hpp"

namespace semu {
Status Interpreter::execute_group(int cta_idx, int warp, std::uint64_t pc,
                                  std::uint32_t mask,
                                  std::optional<Fault>* fault,
                                  std::uint32_t* exec_mask_out) {
    const std::uint64_t idx = pc / 16;
    if (pc % 16 || idx >= kernel_.predecoded.size()) {

        Fault f(FaultKind::kInvalidInstruction,
                "pc 0x" + std::to_string(pc) + " outside kernel text");
        f.set_warp(static_cast<std::uint32_t>(warp)).set_pc(pc);
        if (fault) *fault = std::move(f);
        return Status::failure(Error::internal("interpreter fault"));
    }
    const PredecodedWord& w = kernel_.predecoded[idx];
    if (!w.unique || !w.inst) {
        Fault f(FaultKind::kInvalidInstruction,
                "word at pc 0x" + std::to_string(pc) + ": " + w.reason);
        f.set_warp(static_cast<std::uint32_t>(warp)).set_pc(pc);
        if (fault) *fault = std::move(f);
        return Status::failure(Error::internal("interpreter fault"));
    }
    const DecodedInstruction& inst = *w.inst;

    auto& cta = ctas_[cta_idx];
    auto& ws = cta.warps[warp];
    ws.issue_mask = mask;
    ws.preferred_lanes = mask;
    if (inst.guard_pred < 0 || inst.guard_pred > 7)
        return Status::failure(Error::invalid_argument("invalid guard predicate"));

    if (mechanism_) {
        mechanism_->begin(ws, sm_of_cta(ws.cta_id), warp_linear_id(ws), pc, mask, inst);
        mechanism_->advance_shared(cta);
    }
    if (inst.schedule.req_bit_set && !cta.async_groups.empty())
        drain_async_groups(cta, ws.warp_id, inst.schedule.req_bit_set);
    // The req is sampled at warp issue, including for a predicated-off
    // instruction. CTA-local acquisition needs only the response wait.
    if (ws.race_local_reads & inst.schedule.req_bit_set)
        record_fence(ws, mask, "sm", RaceFence::kLocalWait, inst.schedule.req_bit_set);
    // Predicate reads precede any writes, including writes to the guard.
    auto exec_mask = mask;
    if (inst.guard_pred == 7) {
        if (inst.guard_not) exec_mask = 0;
    } else if (inst.guard_uniform) {
        if (ws.upred[inst.guard_pred] == inst.guard_not) exec_mask = 0;
    } else {
        for (auto bits = mask; bits; bits &= bits - 1) {
            const int lane = std::countr_zero(bits);
            if (ws.threads[lane].pred[inst.guard_pred] == inst.guard_not)
                exec_mask &= ~(1u << lane);
        }
    }
    if (exec_mask_out) *exec_mask_out = exec_mask;
    if (mechanism_) {
        if (auto hazard = mechanism_->issue(ws, exec_mask)) {
            if (fault) *fault = std::move(hazard);
            return Status::failure(Error::internal("issue hazard"));
        }
    }
    for (auto bits = mask; bits; bits &= bits - 1)
        ws.threads[std::countr_zero(bits)].pc = pc + 16;
    if (options_.collect_hotspots) ++pc_hotspots_[pc];

    // DEPBAR and LDGDEPBAR are warp-level scoreboard operations. Their
    // control effects still happen with every lane predicated off. Compute
    // R2B faults at issue even with an always-false guard.
    const bool issue = exec_mask || inst.mnemonic == isa::Mnemonic::kLDGDEPBAR ||
                       inst.mnemonic == isa::Mnemonic::kDEPBAR ||
                       inst.mnemonic == isa::Mnemonic::kR2B;
    auto status = issue ? dispatch(ws, inst, pc, exec_mask, fault) : Status::success();
    if (mechanism_) mechanism_->finish(ws, status.ok());
    // ALU constant sources are resolved once before any output writes.
    if (status.failed() && fault && !*fault) {
        switch (status.error().code()) {
            case ErrorCode::kOob:
            case ErrorCode::kBadAddress:
            case ErrorCode::kAlignmentViolation:
                *fault = memory_error_to_fault(status.error(), pc, warp).set_active_mask(exec_mask);
                break;
            default: break;
        }
    }
    return status;
}

Status Interpreter::dispatch(WarpState& ws, const DecodedInstruction& inst,
                             std::uint64_t pc, std::uint32_t mask,
                             std::optional<Fault>* fault) {
    switch (inst.mnemonic) {
#define SEMU_OP(name, call) case isa::Mnemonic::k##name: return call;
#define SEMU_ARCH_OP(name, target, call) \
    SEMU_OP(name, inst.architecture == Architecture::target \
                     ? (call) : do_unsupported(ws, inst, pc, mask, fault))
#include "ops.inc"
#undef SEMU_ARCH_OP
#undef SEMU_OP
        default: return do_unsupported(ws, inst, pc, mask, fault);
    }
}

bool interpreter_handles(const DecodedInstruction& inst) {
    if (cuda_array_op(inst.mnemonic)) {
        if (inst.shape_variant >= isa::kNumVariants) return false;
        const auto& v = isa::kVariants[inst.shape_variant];
        return cuda_array_variant(isa::variant_class_name(v.variant_class));
    }
    return has_handler(inst.mnemonic, inst.architecture);
}

bool Interpreter::supports(const DecodedInstruction& inst) const {
    return interpreter_handles(inst);
}

Status Interpreter::do_unsupported(WarpState& w,
                                   const DecodedInstruction& inst,
                                   std::uint64_t pc, std::uint32_t mask,
                                   std::optional<Fault>* fault) {
    // decode-only instruction actually hit -> UnsupportedInstruction.
    Fault f(FaultKind::kUnsupportedInstruction,
            "instruction '" + std::string(isa::mnemonic_name(inst.mnemonic)) + "' (" + std::string(isa::variant_class_name(inst.variant_class)) +
                ") is decode-only and not yet implemented at pc 0x" +
                std::to_string(pc));
    f.set_warp(static_cast<std::uint32_t>(w.warp_id)).set_pc(pc)
        .set_active_mask(mask).set_instruction(inst.word);
    if (fault) *fault = std::move(f);
    return Status::failure(Error::internal("interpreter fault"));
}


}  // namespace semu
