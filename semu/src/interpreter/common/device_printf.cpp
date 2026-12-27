#include "device_printf.hpp"
#include "windows.hpp"
#include "../../memory/module_storage.hpp"

#include <algorithm>

namespace semu {

bool Interpreter::may_print(const Kernel& k) {
    // An external address can arrive in a per-lane register at runtime.
    // Non-calling siblings in the same module retain normal parallelism.
    return k.globals && k.globals->imports("vprintf") &&
           std::any_of(k.predecoded.begin(), k.predecoded.end(), [](const auto& word) {
               return word.inst && word.inst->mnemonic == isa::Mnemonic::kCALL;
           });
}

Status Interpreter::do_vprintf(WarpState& w, unsigned lane, const DecodedInstruction& inst,
                               std::uint64_t pc, std::optional<Fault>* fault) {
    const auto mask = 1u << lane;
    if (mechanism_) {
        if (auto hazard = mechanism_->external_gprs(w, mask, 0xfu << 4, 1u << 4)) {
            if (fault) *fault = std::move(hazard);
            return Status::failure(Error::internal("vprintf argument or result hazard"));
        }
    }
    // CUDA 13.1/13.4 on Linux, sm_90, sm_100 and sm_120:
    // R4:R5 = format, R6:R7 = packed argument address, R4 = return value.
    auto& regs = w.threads[lane].gpr;
    const auto pair = [&](unsigned i) { return regs[i] | (std::uint64_t{regs[i + 1]} << 32); };
    const auto format = pair(4);
    if (!format) {
        regs[4] = UINT32_MAX;  // CUDA specifies -1 for a null format.
        return Status::success();
    }
    const auto bad = [](const char* why) {
        return Status::failure(Error(ErrorCode::kBadAddress, why));
    };
    const window::LocalFrame frame(kernel_.meta);
    const auto alias = window::local_base(w, warp_linear_id(w));
    // Guard both ends of the interval. A read at the end of a local or
    // DSMEM window cannot continue into another address space or rank.
    auto read = [&](std::uint64_t base, unsigned offset, unsigned bytes, std::uint64_t& out) -> Status {
        std::uint64_t address, end;
        if (!checked_uadd(base, offset, &address) || !checked_uadd(address, bytes - 1, &end) ||
            window::space(base) != window::space(end))
            return bad("vprintf address crosses window");
        const auto space = window::space(base);
        MemValue value{};
        CtaState* owner = nullptr;
        auto st = Status::success();
        if (space == AddressSpace::kLocal) {
            address -= kLocalWindow;
            if (address < frame.lower) return bad("vprintf outside local frame");
            auto backing = w.local_backing;
            if (mechanism_) {
                if (auto hazard = mechanism_->local_access(lane, backing)) {
                    if (fault) *fault = std::move(hazard);
                    return Status::failure(Error::internal("vprintf local base hazard"));
                }
            }
            if (backing) {
                st = window::local_transfer(*memory_, *backing, frame, lane, address,
                                            {bytes}, true, value, {});
            } else {
                auto& storage = w.local_for(lane);
                const auto start = kWindowBytes - storage.size();
                if (address < start) return bad("vprintf local frame is not allocated");
                address -= start;
                st = MemoryService::lds(storage, address, 0, {bytes}, value);
            }
        } else if (space == AddressSpace::kShared) {
            if ((base >> 24) != (end >> 24)) return bad("vprintf address crosses shared rank");
            auto target = resolve_shared_target(w, static_cast<std::uint32_t>(address), fault, true);
            if (!target) return bad("invalid vprintf DSMEM target");
            owner = &ctas_[target->cta_local_idx];
            address = target->offset;
            const auto limit = w.shared_limit(owner->shared.size());
            if (address > limit || bytes > limit - address) return bad("vprintf outside shared allocation");
            if (mechanism_) {
                if (auto hazard = mechanism_->shared_access(*owner, lane, address, bytes, false, false)) {
                    if (fault) *fault = std::move(hazard);
                    return Status::failure(Error::internal("vprintf shared access hazard"));
                }
            }
            st = MemoryService::lds(owner->shared, address, 0, {bytes}, value);
        } else if (base - alias < w.local.size() * kLanesPerWarp) {
            st = window::backing_transfer(w, frame, address - alias, {bytes}, true, value);
        } else {
            // The ordinary compute-only mode allows speculative reads of
            // missing global memory. An external ABI pointer must be mapped.
            if (!memory_->global_mapped(address, bytes)) return bad("unmapped vprintf pointer");
            st = memory_->load_global(address, {bytes}, value, {});
        }
        if (!st.ok()) return st;
        if (space != AddressSpace::kLocal)
            record_race_access(w, inst, pc, lane, space, address, bytes, false, false, "", "", owner);
        record_debug_access(w, lane, space, address, bytes, false, false);
        out = value[0] | (std::uint64_t{value[1]} << 32);
        return Status::success();
    };
    device_printf::Call call{read, pair(6), {device_printf::kOutputLimit - device_stdout_.size(), {}}};
    if (auto st = call.run(format); !st.ok()) {
        if (fault && !*fault) {
            auto f = st.error().code() == ErrorCode::kNotSupported
                         ? Fault(FaultKind::kUnsupportedInstruction, st.error().message())
                         : memory_error_to_fault(st.error(), pc, w.warp_id);
            *fault = f.set_cta(w.cta_id).set_warp(w.warp_id).set_pc(pc).set_active_mask(mask)
                      .set_instruction(inst.word);
        }
        return st;
    }
    device_stdout_ += call.output.bytes;
    device_stdout_truncated_ |= call.output.truncated;
    regs[4] = call.count;
    return Status::success();
}

}  // namespace semu
