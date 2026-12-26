// Shared interpreter -- control flow: BRA/BRX/JMP/JMX/BSSY/BSYNC/EXIT/BAR/DEPBAR/LDGDEPBAR/ELECT.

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
#include "operands.hpp"

namespace semu {
std::optional<std::uint64_t> Interpreter::branch_target(
    const DecodedInstruction& inst, std::uint64_t pc,
    ThreadState& t) const {
    const isa::Mnemonic m = inst.mnemonic;
    std::int64_t target_s = 0;
    if (m == isa::Mnemonic::kBRA || m == isa::Mnemonic::kJMP) {
        // Target read from the concrete struct fields by opcode: BRA
        // {2-op 0x947, 3-op 0x1547/0x1947}, JMP {2-op 0x94a, 3-op
        // 0x1550/0x194a} (uniform-pred / UR-target forms).
        std::int64_t imm = 0;
        const std::uint16_t op2 = semu::opcode_of(inst.word.lo, inst.word.hi);
        if (op2 == 0x1547 || op2 == 0x1947) {
            imm = shape::operand_value_as_i64(
                static_cast<const shape::DecodedBRA3_0*>(&inst)->sImm);
        } else if (op2 == 0x1550 || op2 == 0x194a) {
            imm = shape::operand_value_as_i64(
                static_cast<const shape::DecodedJMP3_0*>(&inst)->Sa);
        } else if (op2 == 0x947) {
            imm = shape::operand_value_as_i64(
                static_cast<const shape::DecodedBRA2*>(&inst)->sImm);
        } else {  // 0x94a (JMP 2-op)
            imm = shape::operand_value_as_i64(
                static_cast<const shape::DecodedJMP2*>(&inst)->Sa);
        }
        if (m == isa::Mnemonic::kBRA) {
            const std::int64_t disp = imm;
            std::int64_t scaled;
            if (!checked_mul4(disp, &scaled)) return std::nullopt;
            // pc + 16 + scaled (checked).
            std::int64_t base;
            if (!checked_add(static_cast<std::int64_t>(pc), 16, &base))
                return std::nullopt;
            if (!checked_add(base, scaled, &target_s)) return std::nullopt;
        } else {
            // JMP absolute: Sa*4 (55-bit field, SCALE 4).  Real targets are
            // small positive kernel offsets; a value that sign-extends
            // negative (huge unsigned) is rejected below, matching the old
            // INT64_MAX guard.
            if (imm < 0) return std::nullopt;
            if (!checked_mul4(imm, &target_s)) return std::nullopt;
        }
    } else if (m == isa::Mnemonic::kBRX || m == isa::Mnemonic::kJMX) {
        // BRX/JMX use a 64-bit register pair Ra:R(a+1) (verified:
        // test_brx target = next_pc + sign-extended(Ra:R(a+1)) + off*4).
        const std::uint64_t rv =
            (m == isa::Mnemonic::kBRX)
                ? shape::operand_value_as_i64(
                      static_cast<const shape::DecodedBRX3*>(&inst)->Ra)
                : shape::operand_value_as_i64(
                      static_cast<const shape::DecodedJMX3*>(&inst)->Ra);
        const int rlo = static_cast<int>(rv);
        const std::uint64_t low = (rlo == kRegRz) ? 0 : read_reg(t, rlo);
        const std::uint64_t high =
            (rlo == kRegRz || rlo + 1 > kNumGprs - 1) ? 0
            : read_reg(t, rlo + 1);
        const std::uint64_t pair = low | (high << 32);
        // pair is the raw 64-bit displacement (two's complement).
        const std::int64_t disp = static_cast<std::int64_t>(pair);
        const std::int64_t off_v =
            (m == isa::Mnemonic::kBRX)
                ? shape::operand_value_as_i64(
                      static_cast<const shape::DecodedBRX3*>(&inst)->Ra_offset)
                : shape::operand_value_as_i64(
                      static_cast<const shape::DecodedJMX3*>(&inst)->Ra_offset);
        std::int64_t scaled;
        if (!checked_mul4(off_v, &scaled)) return std::nullopt;
        std::int64_t base = (m == isa::Mnemonic::kBRX)
            ? static_cast<std::int64_t>(pc) + 16
            : static_cast<std::int64_t>(pc);
        if (!checked_add(base, disp, &base)) return std::nullopt;
        if (!checked_add(base, scaled, &target_s)) return std::nullopt;
    } else if (m == isa::Mnemonic::kBSSY) {
        // BSSY target is Sa*4 absolute (30-bit field, no PC add).
        const auto& d = *static_cast<const shape::DecodedBSSY3*>(&inst);
        const std::int64_t sav = shape::operand_value_as_i64(d.Sa);
        if (sav < 0) return std::nullopt;
        if (!checked_mul4(sav, &target_s)) return std::nullopt;
    } else {
        return std::nullopt;
    }
    if (target_s % 16 != 0) return std::nullopt;
    if (target_s < 0 || target_s >= static_cast<std::int64_t>(kernel_.text_size))
        return std::nullopt;
    return static_cast<std::uint64_t>(target_s);
}

std::optional<std::uint64_t> Interpreter::probe_branch_target(
    const std::string& mnemonic, std::uint64_t pc, std::uint64_t pair,
    std::int64_t off, std::uint64_t text_size) {
    if (mnemonic != "BRX" && mnemonic != "JMX") return std::nullopt;
    const std::int64_t disp = static_cast<std::int64_t>(pair);
    std::int64_t scaled;
    if (!checked_mul4(off, &scaled)) return std::nullopt;
    std::int64_t base = (mnemonic == "BRX")
        ? static_cast<std::int64_t>(pc) + 16
        : static_cast<std::int64_t>(pc);
    if (!checked_add(base, disp, &base)) return std::nullopt;
    if (!checked_add(base, scaled, &base)) return std::nullopt;
    if (base < 0) return std::nullopt;
    const std::uint64_t target = static_cast<std::uint64_t>(base);
    if (target % 16 != 0 || target / 16 >= text_size / 16) return std::nullopt;
    return target;
}

std::optional<std::uint64_t> Interpreter::validate_control_target(
    std::uint64_t target) const {
    if (target % 16 != 0 || target / 16 >= kernel_.predecoded.size()) {
        return std::nullopt;
    }
    return target;
}

Status Interpreter::do_bra(WarpState& w, std::uint32_t mask,
                           const DecodedInstruction& inst, std::uint64_t pc,
                           std::optional<Fault>* fault) {
    // execute_group has already applied @Pg. Pp and the uniform UPq
    // in BRA.U/JMP.U are independent operands, not scheduling guards.
    Operands ops(inst, w, *memory_);
    const auto pp = ops.find({"Pp"});
    const auto uq = ops.find({"UPq"});
    if (!ops.pred(uq, 0)) return Status::success();
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        auto& t = w.threads[lane];
        if (ops.pred(pp, lane)) {
            auto target = branch_target(inst, pc, t);
            if (!target) {
                Fault f(FaultKind::kInvalidInstruction,
                        "cannot resolve branch target at pc 0x" +
                            std::to_string(pc) + " (overflow/underflow)");
                f.set_warp(static_cast<std::uint32_t>(w.warp_id)).set_pc(pc);
                if (fault) *fault = std::move(f);
                return Status::failure(Error::internal("branch fault"));
            }
            // Medium-1: shared control-target validation.
            auto v = validate_control_target(*target);
            if (!v) {
                Fault f(FaultKind::kInvalidInstruction,
                        "branch target 0x" + std::to_string(*target) +
                            " from pc 0x" + std::to_string(pc) +
                            " is not a valid instruction boundary");
                f.set_warp(static_cast<std::uint32_t>(w.warp_id)).set_pc(pc);
                if (fault) *fault = std::move(f);
                return Status::failure(Error::internal("branch fault"));
            }
            t.pc = *v;
        }
    }
    return Status::success();
}

Status Interpreter::do_bssy(WarpState& w, const DecodedInstruction& inst,
                            std::uint64_t pc, std::uint32_t mask,
                            std::optional<Fault>* fault) {
    // BSSY arms a participant mask. Its relative Sa displacement is only
    // an annotation. The live PC after a BSYNC is always the fall-through
    // PC of that lane (notes/sm90/instr/bssy.md, "Verified").
    (void)fault;
    Operands ops(inst, w, *memory_);
    const auto participants = ops.find({"Pp"});
    if (participants) {
        for (auto bits = mask; bits; bits &= bits - 1) {
            unsigned lane = std::countr_zero(bits);
            if (!ops.pred(participants, lane)) mask &= ~(1u << lane);
        }
    }
    if (!mask) return Status::success();
    WarpState::SyncEntry entry;
    entry.return_pc = pc + 16;
    entry.reconverge_pc = pc + 16 + 4 * static_cast<std::uint64_t>(ops.value("Sa"));
    entry.barrier_register = static_cast<std::uint32_t>(ops.value("barReg"));
    entry.participating_lanes = mask;
    entry.pending_lanes = mask;
    w.sync_stack.push_back(entry);
    return Status::success();
}

void Interpreter::converge_completed_sync(WarpState& w) {
    std::erase_if(w.sync_stack, [&](const WarpState::SyncEntry& entry) {
        if (entry.pending_lanes) return false;
        for (auto bits = entry.arrived_lanes; bits; bits &= bits - 1) {
            auto& thread = w.threads[std::countr_zero(bits)];
            if (!thread.exited) thread.active = true;
        }
        return true;
    });
}

Status Interpreter::do_bsync(WarpState& w, const DecodedInstruction& inst,
                             std::uint64_t pc, std::uint32_t mask,
                             std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    const auto barreg = static_cast<unsigned>(ops.value("barReg"));
    const auto pp = ops.find({"Pp"});
    const bool peel = inst.mnemonic == isa::Mnemonic::kBREAK;
    auto it = std::find_if(w.sync_stack.rbegin(), w.sync_stack.rend(),
                           [&](const auto& e) { return e.barrier_register == barreg; });
    if (it == w.sync_stack.rend()) {
        if (fault)
            *fault = Fault(FaultKind::kUnsupportedInstruction,
                           std::string(peel ? "BREAK" : "BSYNC") + " B" +
                           std::to_string(barreg) + " with no matching BSSY entry")
                         .set_warp(w.warp_id).set_pc(pc);
        return Status::failure(Error::internal("unarmed convergence barrier"));
    }
    // BREAK peels just the participating lanes that take it. It never
    // branches. Arrivals retain their own PC, advanced by execute_group.
    for (auto bits = mask & it->pending_lanes; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        if (!ops.pred(pp, lane)) continue;
        const auto bit = 1u << lane;
        it->pending_lanes &= ~bit;
        if (peel) {
            it->participating_lanes &= ~bit;
        } else {
            it->arrived_lanes |= bit;
            w.threads[lane].active = false;
        }
    }
    converge_completed_sync(w);
    return Status::success();
}

// WARPSYNC joins at the issuing PC with a programmer-specified member
// mask. A disjoint subset can have its own live barrier at the same PC.
// BSSY names B0..B15. Reserve a separate tag for these anonymous waits.
Status Interpreter::do_warpsync(WarpState& w, const DecodedInstruction& inst,
                                std::uint64_t pc, std::uint32_t mask,
                                std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    auto pp = ops.find({"Pp"});
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        if (!ops.pred(pp, lane)) mask &= ~(1u << lane);
    }
    if (inst.mnemonic == isa::Mnemonic::kENDCOLLECTIVE) {
        w.collective_mask &= ~mask;
        return Status::success();
    }
    auto src = ops.find({"Ra"});
    std::uint32_t live = 0;
    for (unsigned lane = 0; lane < kLanesPerWarp; ++lane)
        if (!w.threads[lane].exited) live |= 1u << lane;
    const bool collective = ops.modifier_type("div") == "COLLECTIVEONLY";
    while (mask) {
        const unsigned lane = std::countr_zero(mask);
        const auto members = src ? ops.u32(src, lane) & live : live;
        if (!(members & (1u << lane))) {
            if (fault)
                *fault = Fault(FaultKind::kInvalidInstruction,
                               "WARPSYNC mask excludes executing lane")
                             .set_warp(w.warp_id).set_pc(pc).set_active_mask(mask);
            return Status::failure(Error::internal("invalid WARPSYNC mask"));
        }
        std::uint32_t arrived = 0;
        for (auto bits = mask & members; bits; bits &= bits - 1) {
            const unsigned l = std::countr_zero(bits);
            if (!src || (ops.u32(src, l) & live) == members) arrived |= 1u << l;
        }
        mask &= ~arrived;
        if (collective) w.collective_mask |= arrived;
        if (arrived == members) continue;
        constexpr auto tag = UINT32_MAX;
        auto it = std::find_if(w.sync_stack.begin(), w.sync_stack.end(), [&](const auto& entry) {
            return entry.barrier_register == tag && entry.return_pc == pc + 16 &&
                   (entry.participating_lanes & live) == members;
        });
        if (it == w.sync_stack.end()) {
            w.sync_stack.push_back({pc + 16, pc + 16, tag, members, members, 0});
            it = w.sync_stack.end() - 1;
        }
        it->pending_lanes &= ~arrived;
        it->arrived_lanes |= arrived;
        for (auto bits = arrived; bits; bits &= bits - 1)
            w.threads[std::countr_zero(bits)].active = false;
    }
    converge_completed_sync(w);
    return Status::success();
}

Status Interpreter::do_exit(WarpState& w, const DecodedInstruction& inst,
                            std::uint32_t mask, std::uint64_t pc) {
    (void)pc;
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (!(mask & (1u << lane))) continue;
        ThreadState& t = w.threads[lane];
        if (!t.active || t.exited) continue;
        bool take = true;
        if (inst.guard_pred != 7) {
            const bool pv = t.pred[inst.guard_pred];
            take = inst.guard_not ? !pv : pv;
        }
        if (take) {
            t.exited = true;
            t.active = false;
            // Step 5: remove this lane from any sync entry's pending set —
            // an exited lane no longer needs to reach the BSYNC join point.
            for (auto& e : w.sync_stack) {
                const std::uint32_t bit = (1u << lane);
                if (e.participating_lanes & bit) {
                    e.pending_lanes &= ~bit;
                    // If the lane was already waiting (arrived), it never
                    // will; drop it so completion can still trigger.
                    e.arrived_lanes &= ~bit;
                }
            }
            // If removing this lane completes any sync entry, converge
            // them safely (helper handles multiple completions).
            converge_completed_sync(w);
        }
    }
    if (cluster_topology_ || w.cluster_barrier.arrived) advance_cluster(w);
    return Status::success();
}

Status Interpreter::do_bar(WarpState& w, const DecodedInstruction& inst,
                           std::uint32_t mask, std::uint64_t pc,
                           std::optional<Fault>* fault) {
    (void)mask;
    (void)pc;
    (void)fault;
    // BAR.SYNC n: all participating warps arrive at barrier n; the warp
    // waits (suspended) until every warp in the CTA has arrived.

    // BAR3 (RED/SCAN forms) vs BAR2 (ARV/SYNC forms): the barrier-id field is
    // a typed member of the concrete struct — select by variant class.
    const bool is_bar3 =
        inst.variant_class == isa::VariantClass::kbar__RED_II_optionalCount_II ||
        inst.variant_class == isa::VariantClass::kbar__RED_IR_optionalCount_IR ||
        inst.variant_class == isa::VariantClass::kbar__RED_RI_optionalCount_RI ||
        inst.variant_class == isa::VariantClass::kbar__RED_RR_RR ||
        inst.variant_class == isa::VariantClass::kbar__RED_dfrBlk_II_optionalCount_II ||
        inst.variant_class == isa::VariantClass::kbar__RED_dfrBlk_IR_optionalCount_IR ||
        inst.variant_class == isa::VariantClass::kbar__RED_dfrBlk_RI_optionalCount_RI ||
        inst.variant_class == isa::VariantClass::kbar__RED_dfrBlk_RR_RR ||
        inst.variant_class == isa::VariantClass::kbar__SCAN_II_II ||
        inst.variant_class == isa::VariantClass::kbar__SCAN_IR_IR ||
        inst.variant_class == isa::VariantClass::kbar__SCAN_RI_RI ||
        inst.variant_class == isa::VariantClass::kbar__SCAN_RR_RR;
    const std::uint64_t bid =
        is_bar3
            ? static_cast<std::uint64_t>(
                  static_cast<const shape::DecodedBAR3*>(&inst)->barname)
            : static_cast<std::uint64_t>(
                  static_cast<const shape::DecodedBAR2*>(&inst)->barname);
    CtaState& cta = ctas_[w.local_cta_id];
    auto& bar = cta.barriers[bid];
    if (std::find(bar.arrived.begin(), bar.arrived.end(), w.warp_id) ==
        bar.arrived.end()) {
        bar.arrived.push_back(w.warp_id);
    }
    const std::uint64_t total_threads = static_cast<std::uint64_t>(
        env_.block[0]) * env_.block[1] * env_.block[2];
    const int nwarps = static_cast<int>((total_threads + kLanesPerWarp - 1) /
                                        kLanesPerWarp);
    if (static_cast<int>(bar.arrived.size()) >= nwarps) {
        // All warps arrived: release every warp suspended at this barrier.
        // Phase 6 Step 2D: the barrier establishes happens-before across all
        // participating warps (race detector merges their clocks).  Buffered
        // as a race event so it is replayed in deterministic order.
        if (race_detector_ && race_detector_->enabled()) {
            std::vector<std::uint32_t> warps;
            for (int wi = 0; wi < nwarps; ++wi) warps.push_back(
                static_cast<std::uint32_t>(wi));
            RaceEvent ev;
            ev.kind = RaceEvent::kCtaBarrier;
            ev.cta = static_cast<std::uint32_t>(cta.cta_id);
            ev.sm = sm_of_cta(static_cast<std::uint32_t>(cta.cta_id));
            ev.ordinal = race_ordinal_[ev.cta]++;
            ev.warps = std::move(warps);
            race_log_.push_back(std::move(ev));
        }
        bar.arrived.clear();
        for (auto& ws : cta.warps) {
            if (ws.waiting_barrier == static_cast<int>(bid)) {
                for (auto& t : ws.threads) {
                    if (t.exited) continue;
                    t.active = true;  // resume
                }
                ws.waiting_barrier = -1;
            }
        }
        return Status::success();
    }
    // Suspend this warp at the barrier: its active lanes stop being
    // runnable until released by the last arrival.
    w.waiting_barrier = static_cast<int>(bid);
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (w.threads[lane].active && !w.threads[lane].exited) {
            w.threads[lane].active = false;  // suspended at barrier
        }
    }
    return Status::success();
}

Status Interpreter::do_elect(WarpState& w, std::uint32_t mask,
                             const DecodedInstruction& inst) {
    // ELECT Pu, URd, Pp: leader election — lowest active lane with Pp.
    // Roles: [Pu, URd, <Pp|URa>] (the third role is Pp on the Pp form,
    // URa on the source form).
    const shape::OperandValue* pu = nullptr;
    const shape::OperandValue* urd = nullptr;
    const shape::OperandValue* src = nullptr;
    if (inst.variant_class == isa::VariantClass::kelect_Pp_) {
        const auto& d = *static_cast<const shape::DecodedELECT3_0*>(&inst);
        pu = &d.Pu; urd = &d.URd; src = &d.Pp;
    } else {
        const auto& d = *static_cast<const shape::DecodedELECT3_1*>(&inst);
        pu = &d.Pu; urd = &d.URd; src = &d.URa;
    }
    const bool has_pp =
        static_cast<shape::OperandKind>(src->kind) ==
        shape::OperandKind::kPredicate;
    const std::uint64_t r =
        static_cast<std::uint64_t>(shape::operand_value_as_i64(*urd));
    int leader = -1;
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (!(mask & (1u << lane))) continue;
        const ThreadState& t = w.threads[lane];
        bool p = false;
        if (has_pp) read_pred_ov(t, *src, &p);
        if (p) { leader = lane; break; }
    }
    for (int lane = 0; lane < kLanesPerWarp; ++lane) {
        if (!(mask & (1u << lane))) continue;
        ThreadState& t = w.threads[lane];
        if (!t.active || t.exited) continue;
        const bool is_leader = (lane == leader);
        write_pred_ov(t, *pu, is_leader);
        // URd = leader lane id for all lanes.
        if (r < kNumUrs)
            w.ur[r] = static_cast<std::uint32_t>(leader);
    }
    return Status::success();
}


}  // namespace semu
