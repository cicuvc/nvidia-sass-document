// All three ISAs expose the same address components under different
// operand layouts. Bind roles once before visiting the active lanes.
#include "access.hpp"
#include "checked.hpp"
#include "multicast.hpp"
#include "windows.hpp"

#include <bit>

namespace semu {
namespace {

using M = isa::Mnemonic;
using Space = AddressSpace;

struct Transfer {
    Space space = Space::kGlobal;
    bool load = false;
    bool atomic = false;
};

Transfer transfer(M m) {
    switch (m) {
        case M::kLDS: return {Space::kShared, true};
        case M::kSTS: return {Space::kShared};
        case M::kLDL: return {Space::kLocal, true};
        case M::kSTL: return {Space::kLocal};
        case M::kLD:
        case M::kLDGMC:
        case M::kLDG: return {Space::kGlobal, true};
        case M::kATOMS:
        case M::kREDS: return {Space::kShared, false, true};
        case M::kATOM:
        case M::kATOMG:
        case M::kUREDGR:
        case M::kREDG: return {Space::kGlobal, false, true};
        default: return {Space::kGlobal};
    }
}

// X4/X8/X16 scale the lane register alone. The uniform base and the
// displacement are byte offsets (tests/asm_construct/probe_redg_reds.py).
struct Address {
    Operands::Value ra;
    Operands::Value ur;
    std::int64_t disp;
    std::uint32_t scale;
    bool pair;
    bool ur_pair;

    explicit Address(const Operands& ops, Space space)
        : ra(ops.find({"Ra", "URa"})),
          ur(ops.find({"memoryDescriptor"}) ? nullptr : ops.find({"Ra_URb", "Ra_URc"})),
          disp(Operands::literal(ops.find({"Ra_offset", "URa_offset"}))),
          scale(1), pair(false), ur_pair(false) {
        if (space == Space::kShared) {
            const auto stride = ops.value("stride");
            if (stride > 0 && stride <= 3) scale = 2u << stride;
        } else if (space == Space::kGlobal) {
            const bool extended = ops.value("e") || ops.modifier_type("e").starts_with("EONLY");
            const bool narrow = ops.has("input_reg_sz_32_dist") ||
                                ops.has("input_reg_sz_32_bit75_dist") ||
                                ops.has("input_reg_sz_32_100_dist");
            pair = extended && !narrow;
            ur_pair = extended && ur;
        }
    }

    bool resolve(const Operands& ops, unsigned lane, std::uint64_t& effective) const {
        const auto base = pair ? ops.u64(ra, lane) : ops.u32(ra, lane) * scale;
        const auto uniform = ur_pair ? ops.u64(ur, lane) : ops.u32(ur, lane);
        std::uint64_t addr = 0;
        return checked_uadd(base, uniform, &addr) && checked_add(addr, disp, &effective);
    }
};

std::optional<AtomicOperation> atomic_operation(const Operands& ops, MemWidthInfo& width) {
    const auto sz = ops.modifier_type("sz") == "ONLY64_atom" ? 2 : ops.value("sz");
    if (ops.modifier_type("op") == "ATOMICFPOPS") {
        // Both Hopper SZ_F16x2RN_... and Blackwell SZ_0 have the same codes.
        const auto op = ops.value("op");
        if (op < 0 || op > 2 || sz < 0 || (sz >= 6 && sz < 9) || sz > 15)
            return std::nullopt;
        const auto format = sz < 3 ? AtomicFormat::kF16 : sz < 6 ? AtomicFormat::kBF16 :
                            sz < 15 ? AtomicFormat::kF32 : AtomicFormat::kF64;
        width = {sz == 15 ? 8u : 4u << (sz % 3)};
        return AtomicOperation{static_cast<AtomicOp>(op), format, sz >= 9 && sz < 12};
    }
    if (sz < 0 || sz > 4) return std::nullopt;
    width = {sz < 2 ? 4u : sz < 4 ? 8u : 16u};
    if (ops.has("cas")) return AtomicOperation{AtomicOp::kCas};
    if (!ops.find({"Rb", "URb"})) return std::nullopt;
    switch (ops.value("op")) {
        case 0: return AtomicOperation{AtomicOp::kAdd};
        case 1: return AtomicOperation{sz & 1 ? AtomicOp::kMinSigned : AtomicOp::kMin};
        case 2: return AtomicOperation{sz & 1 ? AtomicOp::kMaxSigned : AtomicOp::kMax};
        case 3: if (!sz) return AtomicOperation{AtomicOp::kInc}; break;
        case 4: if (!sz) return AtomicOperation{AtomicOp::kDec}; break;
        case 5: return AtomicOperation{AtomicOp::kAnd};
        case 6: return AtomicOperation{AtomicOp::kOr};
        case 7: return AtomicOperation{AtomicOp::kXor};
        case 8: return AtomicOperation{AtomicOp::kExch};
        default: break;
    }
    return std::nullopt;
}

MemValue read_words(const WarpState& w, unsigned lane, Operands::Value reg, unsigned count) {
    MemValue data{};
    if (Operands::kind(reg) == Operands::Kind::kUniformRegister) {
        const auto r = reg->v.ureg_idx;
        for (unsigned i = 0; i < count && r + i < kNumUrs; ++i) data[i] = w.ur[r + i];
        return data;
    }
    const auto& t = w.threads[lane];
    if (Operands::kind(reg) != Operands::Kind::kRegister) return data;
    const unsigned r = reg->v.reg_idx;
    for (unsigned i = 0; i < count && r + i < 255; ++i) data[i] = t.gpr[r + i];
    return data;
}

}  // namespace

Status Interpreter::do_memory(WarpState& w, std::uint32_t mask,
                              const DecodedInstruction& inst, std::uint64_t pc,
                              std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    const auto m = inst.mnemonic;
    const auto [nominal, load, atomic] = transfer(m);
    const window::LocalFrame frame(kernel_.meta);
    const Address address(ops, nominal);
    const bool generic = m == M::kLD || m == M::kST || m == M::kATOM;
    if (m == M::kUSTGR || m == M::kUREDGR)
        mask &= 0u - mask;  // one uniform request for the whole group
    const auto rd = ops.find({"Rd"});
    const auto rb = ops.find({"Rb", "URb"});
    const auto rc = ops.find({"Rc"});
    const auto extra = ops.find({"Rd2", "Rb2"});
    const auto pnz = ops.find({"Pnz"});
    const auto pu = ops.find({"Pu"});
    const unsigned selected = extra ? static_cast<unsigned>(ops.value("word_mask", 255)) : 255;
    MemWidthInfo width = extra ? MemWidthInfo{16} : mem_width_info(ops.value("sz", 4));
    std::optional<AtomicOperation> op;
    auto access = global_access(ops);
    if (m == M::kLDGMC) width = multicast_load(ops, access);
    if (m == M::kQSPC) {
        const auto rank = cluster_topology_ ? cluster_topology_->cta_rank(w.cta_id) : 0;
        const auto size = cluster_topology_ ? cluster_topology_->cluster_size() : 1;
        const auto shared = ctas_[w.local_cta_id].shared.size();
        constexpr unsigned spaces[]{1, 4, 2, 8};  // G, L, S, D
        const auto query = spaces[ops.value("space") & 3];
        for (auto bits = mask; bits; bits &= bits - 1) {
            const unsigned lane = std::countr_zero(bits);
            std::uint64_t addr{};
            if (!address.resolve(ops, lane, addr))
                return Status::failure(Error(ErrorCode::kBadAddress, "QSPC address overflow"));
            const auto flags = window::query(addr, w, frame, shared, rank, size);
            ops.write_pred(pu, lane, (flags & query) != 0);
            ops.write(rd, lane, flags);
        }
        return Status::success();
    }
    std::string order, scope;
    if (atomic) {
        op = atomic_operation(ops, width);
        if (!op) return do_unsupported(w, inst, pc, mask, fault);
        const auto sem = ops.value("sem");
        const auto sco = ops.value("sco");
        static constexpr const char* scopes[]{"nosco", "cta", "sm", "vc", "gpu", "sys"};
        order = sem == 2 ? "acq_rel" : sem == 3 ? "mmio" : "relaxed";
        scope = sco >= 0 && sco < 6 ? scopes[sco] : "nosco";
    }
    if (!width.valid) return Status::failure(Error(ErrorCode::kBadAddress, "invalid access width"));
    const unsigned words = static_cast<unsigned>((width.bytes + 3) / 4);
    const unsigned bytes = extra ? 32 : static_cast<unsigned>(width.bytes);
    const std::string kind = atomic ? "atomic" : load ? "load" : "store";
    std::vector<LaneByteRange> ranges;
    if (options_.model.l1tex != L1TexMode::kOff) ranges.resize(kLanesPerWarp);
    std::array<std::uint32_t, 4> committed{};
    const auto backing_base = window::local_base(w, warp_linear_id(w));

    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        const bool zero = load && !ops.pred(pnz, lane);
        std::uint64_t addr = 0;
        if (!zero && (!address.resolve(ops, lane, addr) || addr > UINT64_MAX - (bytes - 1)))
            return Status::failure(Error(ErrorCode::kBadAddress, "memory address overflow"));
        auto space = generic ? window::space(addr) : nominal;
        if (generic && space == Space::kShared) addr -= kSharedWindow;
        if (generic && space == Space::kLocal) addr -= kLocalWindow;
        const bool alias = space == Space::kGlobal &&
                           addr - backing_base < w.local.size() * kLanesPerWarp;
        CtaState* owner = nullptr;
        std::vector<std::uint8_t>* storage = nullptr;
        std::optional<std::uint64_t> local_backing;
        if (space == Space::kShared) {
            if (addr > UINT32_MAX)
                return Status::failure(Error(ErrorCode::kBadAddress, "shared address overflow"));
            auto target = resolve_shared_target(w, static_cast<std::uint32_t>(addr), fault, generic);
            if (!target) return Status::failure(Error::internal("invalid DSMEM target"));
            owner = &ctas_[target->cta_local_idx];
            addr = target->offset;
            storage = &owner->shared;
            const auto bound = w.shared_limit(storage->size());
            if (addr > bound || bytes > bound - addr)
                return Status::failure(Error(ErrorCode::kBadAddress, "shared access exceeds window"));
            if (mechanism_) {
                if (auto hazard = mechanism_->shared_access(*owner, lane, addr, bytes, !load, atomic)) {
                    if (fault) *fault = std::move(hazard);
                    return Status::failure(Error::internal("asynchronous copy hazard"));
                }
            }
        } else if (space == Space::kLocal) {
            if (generic && addr < frame.lower)
                return Status::failure(Error(ErrorCode::kBadAddress, "invalid generic local address"));
            local_backing = w.local_backing;
            if (mechanism_ && !zero) {
                if (auto hazard = mechanism_->local_access(lane, local_backing)) {
                    if (fault) *fault = std::move(hazard);
                    return Status::failure(Error::internal("local base hazard"));
                }
            }
            if (!local_backing) {
                storage = &w.local_for(lane);
                if (storage->size() <= kWindowBytes && addr >= kWindowBytes - storage->size() &&
                    addr < kWindowBytes)
                    addr -= kWindowBytes - storage->size();
            }
        }

        std::array<MemValue, 2> data{};
        bool success = true;
        if (atomic && (alias || (space == Space::kLocal && !storage)))
            return do_unsupported(w, inst, pc, mask, fault);
        if (atomic) {
            // atom.cas(addr, Rb=compare, Rc=replacement), including RZ.
            const auto val = read_words(w, lane, rc ? rc : rb, words);
            const auto compare = read_words(w, lane, rb, words);
            auto cmp = rc ? &compare : nullptr;
            auto st = storage ? MemoryService::atomic_shared(*storage, addr, bytes, *op, val, data[0], cmp)
                             : memory_->atomic_global(addr, bytes, *op, val, data[0], cmp, access);
            if (!st.ok()) return st;
            if (cmp) success = data[0] == compare;
        } else if (!zero) {
            if (extra && addr % bytes)
                return Status::failure(Error(ErrorCode::kAlignmentViolation,
                                             "misaligned 256-bit memory transfer"));
            for (unsigned part = 0; part < (extra ? 2u : 1u); ++part) {
                auto& block = data[part];
                const auto offset = addr + part * 16;
                Status st = Status::success();
                if (!load) block = read_words(w, lane, part ? extra : rb, words);
                if (space == Space::kLocal && !storage) {
                    st = window::local_transfer(*memory_, *local_backing, frame, lane, offset,
                                                width, load, block, access);
                } else if (alias) {
                    st = window::backing_transfer(w, frame, offset - backing_base, width, load, block);
                } else if (load) {
                    st = storage ? MemoryService::lds(*storage, offset, 0, width, block)
                                 : memory_->load_global(offset, width, block, access);
                } else {
                    if (extra && selected != 255) {
                        unsigned src = 0;
                        for (unsigned i = 0; i < 4; ++i) {
                            if (!(selected & (1u << (4 * part + i)))) continue;
                            st = memory_->store_global(offset + i * 4, {4}, {block[src++]}, access);
                            if (!st.ok()) return st;
                        }
                    } else {
                        st = storage ? MemoryService::sts(*storage, offset, 0, width, block)
                                    : memory_->store_global(offset, width, block, access);
                    }
                }
                if (!st.ok()) return st;
            }
        }
        // Destinations may alias address or data sources.
        if (load || atomic) {
            for (unsigned part = 0; part < (extra ? 2u : 1u); ++part) {
                unsigned dst = 0;
                for (unsigned i = 0; i < words; ++i) {
                    if (selected & (1u << (4 * part + i)))
                        ops.write(part ? extra : rd, lane, data[part][i], dst++);
                }
            }
            ops.write_pred(pu, lane, !zero && success);
        }
        if (zero) continue;
        if (space != Space::kLocal)
            record_race_access(w, inst, pc, lane, space, addr, bytes, !load, atomic,
                               order, scope, owner);
        if (space == Space::kGlobal)
            record_l2_access(w, inst, pc, mask, kind, space, addr, bytes, lane);
        record_debug_access(w, lane, space, addr, bytes, !load, atomic);
        if (!ranges.empty()) ranges[lane] = {addr, bytes, true};
        committed[static_cast<unsigned>(space)] |= 1u << lane;
    }
    // A single generic instruction can address different spaces per lane.
    if (!ranges.empty()) {
        for (auto space : {Space::kGlobal, Space::kLocal, Space::kShared}) {
            const auto lanes = committed[static_cast<unsigned>(space)];
            if (!lanes) continue;
            auto per_space = ranges;
            for (unsigned i = 0; i < kLanesPerWarp; ++i)
                if (!(lanes & (1u << i))) per_space[i] = {};
            record_memory_event(w, inst, pc, mask, kind, bytes, space, !load, per_space, lanes);
        }
    }
    return Status::success();
}

}  // namespace semu
