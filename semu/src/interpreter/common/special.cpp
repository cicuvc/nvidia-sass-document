// Special register numbers are from the target's SpecialRegister enum.
// The virtual layout is shared with LaunchConstants and generic LD/ST.
#include "operands.hpp"
#include "special_registers.hpp"
#include "windows.hpp"

#include <algorithm>
#include <bit>

namespace semu {

Status Interpreter::do_s2r(WarpState& w, const DecodedInstruction& inst,
                           std::uint32_t mask, std::uint64_t pc,
                           std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    const auto rd = ops.find({"Rd", "URd"});
    const auto sr = static_cast<unsigned>(ops.value("SRa"));
    const bool wide = ops.value("sz") == 1;
    const std::uint64_t clock = mechanism_ ? mechanism_->current_cycle() : executed_;
    // CLOCK is measured in SM cycles. GLOBALTIMER reports nanoseconds.
    // Split before multiplication so that a long run can wrap the 64-bit
    // result naturally without truncating the intermediate scaled time.
    auto nanoseconds = clock;
    if (mechanism_ && (sr == 82 || sr == 83 || (wide && sr == 81))) {
        const auto khz = std::max(1u, options_.mechanism.clock_khz);
        nanoseconds = (clock / khz) * 1'000'000 + (clock % khz) * 1'000'000 / khz;
    }
    const auto& cta = ctas_[w.local_cta_id];
    auto read = [&](unsigned id, unsigned lane) -> std::optional<std::uint32_t> {
        auto get = [&](SpecialReg reg) {
            return resolve_sr(reg, lane, w.warp_id, w.cta_id, env_);
        };
        // No monitor is programmed on the virtual device. PMTRIG events
        // do not implicitly select a counter or change snapshot values.
        if (id >= 100 && id < 132) return 0;
        switch (id) {
            case 0: return lane;
            case 1: case 80: return static_cast<std::uint32_t>(clock);
            case 81: return static_cast<std::uint32_t>(clock >> 32);
            case 82: return static_cast<std::uint32_t>(nanoseconds);
            case 83: return static_cast<std::uint32_t>(nanoseconds >> 32);
            case 2: return inst.architecture == Architecture::kSm120 ? 0x2aa83020u : 0x2aa84020u;
            case 3: return lane | (static_cast<unsigned>(w.warp_id) << 8);
            case 32: return get(SpecialReg::kTidX) | (get(SpecialReg::kTidY) << 16) |
                            (get(SpecialReg::kTidZ) << 26);
            case 33: return get(SpecialReg::kTidX);
            case 34: return get(SpecialReg::kTidY);
            case 35: return get(SpecialReg::kTidZ);
            case 37: return cta.coordinate_override[0].value_or(get(SpecialReg::kCtaidX));
            case 38: return cta.coordinate_override[1].value_or(get(SpecialReg::kCtaidY));
            case 39: return cta.coordinate_override[2].value_or(get(SpecialReg::kCtaidZ));
            case 40: return env_.block[0] * env_.block[1] * env_.block[2];
            case 46: return kLocalWindow >> 32;
            case 47: return kSharedWindow >> 32;
            case 48: return static_cast<std::uint32_t>(kSharedWindow);
            case 49: case 53: return kWindowBytes;
            case 50: {
                // Round the hardware size readout only. Keep the requested
                // dynamic size in constant0 and the actual bounds unchanged.
                const auto bytes = std::max<std::size_t>(0x400, cta.shared.size());
                return (bytes + 127) & ~std::size_t{127};
            }
            case 51: case 54: return 0;
            case 52: return static_cast<std::uint32_t>(kLocalWindow);
            case 55: return window::LocalFrame(kernel_.meta).lower;
            case 56: return get(SpecialReg::kLaneMaskEq);
            case 57: return get(SpecialReg::kLaneMaskLt);
            case 58: return get(SpecialReg::kLaneMaskLe);
            case 59: return get(SpecialReg::kLaneMaskGt);
            case 60: return get(SpecialReg::kLaneMaskGe);
            case 61: return w.register_limit;
            case 62: return std::max(kernel_.meta.num_barriers, 1u);
            case 64: case 65: case 66: return 0;  // no pending device errors
            case 67: return sm_of_cta(w.cta_id);
            case 68: return 0;
            case 135: return w.warp_id / 4;
            case 136: return cluster_topology_ ? cluster_topology_->cta_rank(w.cta_id) : 0;
            case 137: return cluster_topology_ ? cluster_topology_->cluster_id(w.cta_id) : w.cta_id;
            case 138:
                // GB202 reads zero for SR_CgaSize with 1, 2 or 4 CTAs.
                // SM100 ptxas likewise subtracts SR_CgaSize * 0xa0 from
                // c[0][0x2b0] to select the cluster reciprocal table.
                if (inst.architecture != Architecture::kSm90) return 0;
                return cluster_topology_ ? cluster_topology_->cluster_size() : 1;
            case 139: return cta.register_pool;
            case 255: return 0;  // SRZ, both halves of a CS2R zeroing idiom
            default: return std::nullopt;
        }
    };
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        const auto lo = read(sr, lane);
        const auto hi = wide && sr != 255 ? read(sr + 1, lane) : std::optional<std::uint32_t>{0};
        if (!lo || !hi) {
            if (fault)
                *fault = Fault(FaultKind::kUnsupportedInstruction,
                               "unsupported special register " + std::to_string(sr))
                             .set_warp(w.warp_id).set_pc(pc).set_active_mask(mask);
            return Status::failure(Error::internal("unknown special register"));
        }
        ops.write(rd, lane, *lo);
        if (wide) ops.write(rd, lane, *hi, 1);
        if (Operands::uniform(rd)) break;
    }
    return Status::success();
}

Status Interpreter::do_resources(WarpState& w, const DecodedInstruction& inst,
                                 std::uint32_t mask) {
    Operands ops(inst, w, *memory_);
    const unsigned lane = std::countr_zero(mask);
    auto& cta = ctas_[w.local_cta_id];
    switch (inst.mnemonic) {
        case isa::Mnemonic::kUVIRTCOUNT:
            w.virtual_count_released += ops.u32(ops.find({"Sa", "URa"}), lane);
            break;
        case isa::Mnemonic::kUSETMAXREG: {
            // Counts are absolute registers per thread. Track a CTA-local
            // pool in the same units so allocations can actually fail.
            auto requested = ops.u32(ops.find({"Sb", "URb"}), lane);
            if (auto dest = ops.find({"UPu"})) {
                const bool ok = requested <= 256 && requested <= w.register_limit + cta.register_pool;
                ops.write_pred(dest, lane, ok);
                if (!ok) break;
            } else if (requested > w.register_limit) {
                return Status::failure(Error::invalid_argument("invalid register deallocation"));
            }
            cta.register_pool = cta.register_pool + w.register_limit - requested;
            w.register_limit = requested;
            break;
        }
        case isa::Mnemonic::kSETCTAID: {
            const auto dim = ops.value("dim");
            const auto ra = ops.find({"Ra"});
            if (dim == 3) {
                // tests/asm_construct/test_setctaid.py
                const auto coords = ops.u64(ra, lane);
                cta.coordinate_override = {static_cast<std::uint32_t>(coords),
                                           (coords >> 32) & 0xffffu, coords >> 48};
            } else {
                cta.coordinate_override.at(dim) = ops.u32(ra, lane);
            }
            break;
        }
        case isa::Mnemonic::kGETLMEMBASE: {
            auto rd = ops.find({"Rd"});
            const auto address = w.local_backing.value_or(
                window::local_base(w, warp_linear_id(w)));
            for (auto bits = mask; bits; bits &= bits - 1)
                ops.write_pair(rd, std::countr_zero(bits), address);
            break;
        }
        case isa::Mnemonic::kSETLMEMBASE:
            w.local_backing = ops.u64(ops.find({"Ra"}), lane);
            if (w.local_backing == window::local_base(w, warp_linear_id(w)))
                w.local_backing.reset();
            break;
        default: return Status::failure(Error::internal("unknown resource instruction"));
    }
    return Status::success();
}

Status Interpreter::do_hint(WarpState& w, std::uint32_t mask,
                            const DecodedInstruction& inst, std::uint64_t pc,
                            std::optional<Fault>* fault) {
    using enum isa::Mnemonic;
    Operands ops(inst, w, *memory_);
    const auto pp = ops.find({"Pp"});
    for (auto bits = mask; bits; bits &= bits - 1) {
        const auto lane = std::countr_zero(bits);
        if (!ops.pred(pp, lane)) mask &= ~(1u << lane);
    }
    if (!mask) return Status::success();
    switch (inst.mnemonic) {
        case kPMTRIG:
            w.pm_events |= static_cast<std::uint16_t>(ops.value("imm"));
            break;
        case kNANOTRAP:
            // Runtime-handled events have no visible effect on a compute
            // launch. See tests/asm_construct/test_nanotrap.py.
            break;
        case kBPT: {
            const auto code = ops.value("Sb");
            // test_bpt_trap.py observed CUDA_ERROR_LAUNCH_FAILED for these
            // selectors. BPT.INT is masked on ordinary compute launches.
            if (ops.value("bpt") != 3 || (code != 1 && code != 3 && code != 7)) break;
            if (fault)
                *fault = Fault(FaultKind::kIllegalState, "BPT.TRAP " + std::to_string(code))
                             .set_pc(pc).set_cta(w.cta_id).set_warp(w.warp_id)
                             .set_active_mask(mask).set_instruction(inst.word);
            return Status::failure(Error::internal("device trap"));
        }
        case kYIELD:
        case kNANOSLEEP: {
            for (auto bits = mask; bits; bits &= bits - 1)
                w.threads[std::countr_zero(bits)].rpc = env_.code_base + pc + 16;
            if (!mechanism_) {
                w.preferred_lanes = ~mask;
                break;
            }
            if (inst.mnemonic == kYIELD) {
                mechanism_->yield_lanes(mask);
                break;
            }
            // The .RAND duration is a hint. Use its unjittered value so
            // simulated schedules are repeatable, without sleeping the host.
            auto duration = ops.find({"Rb", "URb", "Sb"});
            if (ops.value("warp") || ops.value("clear")) {
                mechanism_->sleep_lanes(w.active_lanes, ops.u32(duration, std::countr_zero(mask)));
            } else if (Operands::kind(duration) != Operands::Kind::kRegister) {
                mechanism_->sleep_lanes(mask, ops.u32(duration, 0));
            } else {
                for (auto bits = mask; bits; bits &= bits - 1) {
                    const auto lane = std::countr_zero(bits);
                    mechanism_->sleep_lanes(1u << lane, ops.u32(duration, lane));
                }
            }
            break;
        }
        default: return Status::failure(Error::internal("unknown scheduling hint"));
    }
    return Status::success();
}

}  // namespace semu
