// Special register numbers are from the target's SpecialRegister enum.
// The virtual layout is shared with LaunchConstants and generic LD/ST.
#include "operands.hpp"
#include "shared.hpp"

#include <bit>

namespace semu {
namespace {
constexpr std::uint64_t kDefaultLocalBacking = 0x100000000000ull;
}

Status Interpreter::do_s2r(WarpState& w, const DecodedInstruction& inst,
                           std::uint32_t mask, std::uint64_t pc,
                           std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    const auto rd = ops.find({"Rd", "URd"});
    const auto sr = static_cast<unsigned>(ops.value("SRa"));
    const bool wide = ops.value("sz") == 1;
    const std::uint64_t clock = mechanism_ ? mechanism_->current_cycle() : executed_;
    const auto& cta = ctas_[w.local_cta_id];
    auto read = [&](unsigned id, unsigned lane) -> std::optional<std::uint32_t> {
        auto get = [&](SpecialReg reg) {
            return resolve_sr(reg, lane, w.warp_id, w.cta_id, env_);
        };
        switch (id) {
            case 0: return lane;
            case 1: case 80: case 82: return static_cast<std::uint32_t>(clock);
            case 81: case 83: return static_cast<std::uint32_t>(clock >> 32);
            case 2: return inst.architecture == Architecture::kSm120 ? 0x2aa83020u : 0x2aa84020u;
            case 3: return lane | (static_cast<unsigned>(w.warp_id) << 8);
            case 32: return get(SpecialReg::kTidX) | (get(SpecialReg::kTidY) << 16) |
                            (get(SpecialReg::kTidZ) << 26);
            case 33: return get(SpecialReg::kTidX);
            case 34: return get(SpecialReg::kTidY);
            case 35: return get(SpecialReg::kTidZ);
            case 37: return get(SpecialReg::kCtaidX);
            case 38: return get(SpecialReg::kCtaidY);
            case 39: return get(SpecialReg::kCtaidZ);
            case 40: return env_.block[0] * env_.block[1] * env_.block[2];
            case 46: return kLocalWindow >> 32;
            case 47: return kSharedWindow >> 32;
            case 48: return static_cast<std::uint32_t>(kSharedWindow);
            case 49: case 53: return kWindowBytes;
            case 50: return std::max<std::size_t>(0x400, cta.shared.size());
            case 51: case 54: return 0;
            case 52: return static_cast<std::uint32_t>(kLocalWindow);
            case 55: return kStackPointer - 0x400;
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
            case 138: return cluster_topology_ ? cluster_topology_->cluster_size() : 1;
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
        case isa::Mnemonic::kGETLMEMBASE: {
            auto rd = ops.find({"Rd"});
            const auto address = w.local_backing.value_or(
                kDefaultLocalBacking + warp_linear_id(w) * kLanesPerWarp * w.local.size());
            for (auto bits = mask; bits; bits &= bits - 1)
                ops.write_pair(rd, std::countr_zero(bits), address);
            break;
        }
        case isa::Mnemonic::kSETLMEMBASE:
            w.local_backing = ops.u64(ops.find({"Ra"}), lane);
            break;
        default: return Status::failure(Error::internal("unknown resource instruction"));
    }
    return Status::success();
}

}  // namespace semu
