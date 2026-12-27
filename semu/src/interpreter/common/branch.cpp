// Control addresses are kernel-relative byte offsets internally. LEPC, RPC
// and ABS forms see the launch's text VA. Relative branch displacements
// count four-byte units, except LEPC's signed 58-bit byte immediate.
#include "operands.hpp"
#include "checked.hpp"
#include "../../memory/module_storage.hpp"

#include <bit>

namespace semu {
namespace {

using enum isa::Mnemonic;

// The CUDA __assertfail ABI passes message, file, line and function in
// R4:R5, R6:R7, R8 and R10:R11. Treat diagnostic strings as untrusted
// device data. Read only bounded, printable text from this module.
std::string assertion_message(ModuleStorage& storage, const ThreadState& thread) {
    auto text = [&](unsigned reg) {
        const auto& r = thread.gpr;
        const auto address = r[reg] | (std::uint64_t{r[reg + 1]} << 32);
        std::string result;
        for (unsigned i = 0; i < 256; ++i) {
            unsigned char ch = 0;
            if (!ModuleStorage::owns(address) ||
                !storage.copy(address + i, &ch, nullptr, 1).ok() || !ch) break;
            result += ch >= 32 && ch < 127 ? static_cast<char>(ch) : '?';
        }
        return result;
    };
    std::string result = "device assertion failed";
    if (auto message = text(4); !message.empty()) result += " (" + message + ")";
    if (auto file = text(6); !file.empty())
        result += " at " + file + ":" + std::to_string(thread.gpr[8]);
    if (auto name = text(10); !name.empty()) result += " in " + name;
    return result;
}

std::optional<std::uint64_t> target_offset(bool relative, std::uint64_t pc,
                                           std::uint64_t pair, std::int64_t immediate,
                                           std::uint64_t base, std::uint64_t size) {
    std::int64_t disp;
    if (!checked_mul4(immediate, &disp)) return std::nullopt;
    std::uint64_t offset;
    if (relative) {
        // BRX and RET.REL use a signed register displacement. ptxas often
        // chooses immediate = -(pc+16)/4 so the register alone is the PC.
        std::int64_t sum;
        if (pc > INT64_MAX - 16 || !checked_add(static_cast<std::int64_t>(pc) + 16, disp, &sum) ||
            !checked_add(sum, std::bit_cast<std::int64_t>(pair), &sum) || sum < 0)
            return std::nullopt;
        offset = static_cast<std::uint64_t>(sum);
    } else {
        // JMX = register + byte offset. The issuing PC has no contribution.
        std::uint64_t address;
        if (!checked_add(pair, disp, &address) || address < base) return std::nullopt;
        offset = address - base;
    }
    if (offset % 16 || offset / 16 >= size / 16) return std::nullopt;
    return offset;
}

std::uint32_t selected_lanes(const Operands& ops, const WarpState& w, std::uint32_t mask,
                             bool conditional) {
    // See notes/sm90/instr/jmp.md and sassdbg/probe_jmp_modifiers.py.
    // .U.ALL / .U.ANY vote over the pre-guard group and redirect the entire
    // group. UPq is an independent gate. DIV/CONV test missing members.
    const auto cond = conditional ? ops.value("cond") : 0;
    if (cond == 1 || ops.modifier_type("cond") == "UONLY") {
        if (!ops.pred(ops.find({"UPq"}), 0)) return 0;
        if (ops.value("usel") ? !mask : mask != w.issue_mask) return 0;
        mask = w.issue_mask;
    }
    auto pp = ops.find({"Pp"});
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        if (!ops.pred(pp, lane)) mask &= ~(1u << lane);
    }
    if (cond == 2 || cond == 3) {
        const auto ur = ops.find({"URb"});
        const auto required = ur ? ops.u32(ur, 0) ^ (Operands::invert(ur) ? UINT32_MAX : 0u)
                                  : UINT32_MAX;
        const bool missing = (required & ~mask) != 0;
        if (missing != (cond == 2)) return 0;
    }
    return mask;
}

}  // namespace

std::optional<std::uint64_t> Interpreter::probe_branch_target(
    const std::string& mnemonic, std::uint64_t pc, std::uint64_t pair,
    std::int64_t off, std::uint64_t text_size) {
    if (mnemonic != "BRX" && mnemonic != "JMX") return std::nullopt;
    return target_offset(mnemonic == "BRX", pc, pair, off, 0, text_size);
}

Status Interpreter::do_bra(WarpState& w, std::uint32_t mask,
                           const DecodedInstruction& inst, std::uint64_t pc,
                           std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    const auto m = inst.mnemonic;
    mask = selected_lanes(ops, w, mask, m != kCALL && m != kRET);
    if (!mask) return Status::success();
    if (mask != w.issue_mask) w.preferred_lanes = w.issue_mask & ~mask;
    if (auto status = ops.resolve(8); !status.ok()) return status;
    const auto reg = ops.find({"Ra", "URa"});
    const auto field = ops.find({"sImm", "Sa", "Ra_offset", "UR_offset", "Sa_offset"});
    const bool indirect = field && shape::is_constant(*field);
    const auto immediate = indirect ? 0 : Operands::literal(field);
    const bool relative = m == kBRA || m == kBRX || m == kBRXU ||
                          (m == kCALL && ops.has("rel")) ||
                          (m == kRET && ops.modifier_type("addr") == "RELONLY");
    const auto depth = ops.value("depth");
    const bool increment = m == kCALL ? !depth : m != kRET && depth == 1;
    const bool decrement = m == kRET ? !depth : m != kCALL && depth == 2;
    const bool varying = Operands::kind(reg) == Operands::Kind::kRegister;
    const bool write_rpc = m == kBRX || m == kJMX ||
                           ((m == kRET || (m == kCALL && !relative)) && varying);
    std::uint64_t target = 0;
    bool cached = false;
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        // Uniform, constant and immediate destinations are resolved once.
        if (!cached) {
            const auto value = ops.u64(indirect ? field : reg, lane);
            if (m == kCALL && !relative && kernel_.globals) {
                std::int64_t disp;
                std::uint64_t address;
                if (checked_mul4(immediate, &disp) && checked_add(value, disp, &address)) {
                    const auto name = kernel_.globals->external(address);
                    if (!name.empty()) {
                        // CUDA builtins use CALL.ABS.NOINC through c[4]
                        // or an ABS55 relocation. Return synchronously to the
                        // fall-through PC already installed by dispatch.
                        if (!increment && (!reg || (write_rpc && !immediate))) {
                            std::optional<Status> status;
                            if (name == "vprintf") status = do_vprintf(w, lane, inst, pc, fault);
                            else if (inst.architecture == Architecture::kSm120 &&
                                     name.starts_with("__cuda_syscall_cp_async_bulk"))
                                status = do_bulk(w, 1u << lane, inst, pc, fault);
                            else status = do_texture_call(w, lane, name, inst, pc, fault);
                            if (status) {
                                if (!status->ok()) return std::move(*status);
                                if (write_rpc) w.threads[lane].rpc = env_.code_base + pc;
                                continue;
                            }
                        }
                        const bool assertion = name == "__assertfail";
                        const auto message = assertion
                            ? assertion_message(*kernel_.globals, w.threads[lane])
                            : "unsupported external function " + std::string(name);
                        if (fault)
                            *fault = Fault(assertion ? FaultKind::kIllegalState
                                                     : FaultKind::kUnsupportedInstruction, message)
                                         .set_cta(w.cta_id).set_warp(w.warp_id).set_pc(pc)
                                         .set_active_mask(mask).set_instruction(inst.word);
                        return Status::failure(Error(assertion ? ErrorCode::kIllegalState
                                                               : ErrorCode::kNotSupported, message));
                    }
                }
            }
            const auto offset = target_offset(relative, pc, value, immediate, env_.code_base,
                                              kernel_.predecoded.size() * 16);
            if (!offset) {
                if (fault)
                    *fault = Fault(FaultKind::kInvalidInstruction,
                                   "branch target is outside aligned kernel text")
                                 .set_warp(w.warp_id).set_pc(pc).set_active_mask(1u << lane)
                                 .set_instruction(inst.word);
                return Status::failure(Error::internal("invalid control target"));
            }
            target = *offset;
            cached = !varying;
        }
        auto& t = w.threads[lane];
        t.pc = target;
        // No implicit return stack. The counter and RPC are independent.
        if (increment) ++t.call_depth;
        if (decrement && t.call_depth) --t.call_depth;
        if (write_rpc) t.rpc = env_.code_base + pc;
    }
    return Status::success();
}

Status Interpreter::do_pc(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                          std::uint64_t pc) {
    Operands ops(inst, w, *memory_);
    const auto rd = ops.find({"Rd", "URd"});
    if (inst.mnemonic == kLEPC || inst.mnemonic == kULEPC) {
        const auto off = ops.find({"sImm58"});
        const auto address = env_.code_base + pc +
                             (off ? 16u + static_cast<std::uint64_t>(Operands::literal(off)) : 0);
        for (auto bits = mask; bits; bits &= bits - 1) {
            ops.write_pair(rd, std::countr_zero(bits), address);
            if (Operands::uniform(rd)) break;
        }
        return Status::success();
    }
    const bool wide = ops.find({"Rpc"});
    const unsigned shift = ops.value("RpcN") ? 32 : 0;
    const auto rb = ops.find({"Rb", "URb", "Sb"});
    if (auto st = ops.resolve(wide ? 8 : 4); !st.ok()) return st;
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        auto& rpc = w.threads[lane].rpc;
        if (rd) {
            ops.write(rd, lane, static_cast<std::uint32_t>(rpc >> shift));
        } else if (wide) {
            rpc = ops.u64(rb, lane);
            if (Operands::kind(rb) == Operands::Kind::kUImm) rpc *= 4;
        } else {
            rpc = (rpc & ~(std::uint64_t{UINT32_MAX} << shift)) |
                  (std::uint64_t{ops.u32(rb, lane)} << shift);
        }
    }
    return Status::success();
}

}  // namespace semu
