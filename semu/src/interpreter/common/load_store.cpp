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

// X4/X8/X16 scale only the lane register. The uniform base is in bytes.
// LDG/STG.256 encode their signed displacement in 32-byte units.
struct Address {
    Operands::Value ra;
    Operands::Value ur;
    std::int64_t disp;
    std::uint32_t scale;
    bool pair;
    bool ur_pair;

    Address(const Operands& ops, Space space, bool wide)
        : ra(ops.find({"Ra", "URa"})),
          ur(ops.find({"memoryDescriptor"}) ? nullptr : ops.find({"Ra_URb", "Ra_URc"})),
          disp(Operands::literal(ops.find({"Ra_offset", "URa_offset"})) * (wide ? 32 : 1)),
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
    return integer_atomic(ops.value("op"), sz & 1, sz == 0);
}

}  // namespace

Status Interpreter::do_memory(WarpState& w, std::uint32_t mask,
                              const DecodedInstruction& inst, std::uint64_t pc,
                              std::optional<Fault>* fault) {
    Operands ops(inst, w, *memory_);
    const auto m = inst.mnemonic;
    const auto [nominal, load, atomic] = transfer(m);
    const window::LocalFrame frame(kernel_.meta);
    const bool generic = m == M::kLD || m == M::kST || m == M::kATOM;
    if (m == M::kUSTGR || m == M::kUREDGR)
        mask &= 0u - mask;  // one uniform request for the whole group
    const auto rd = ops.find({"Rd"});
    const auto rb = ops.find({"Rb", "URb"});
    const auto rc = ops.find({"Rc"});
    const auto extra = ops.find({"Rd2", "Rb2"});
    const Address address(ops, nominal, extra != nullptr);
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
    // CUDA lowers atomicAdd(ptr, 1u) to POPC.INC. Each participating
    // lane contributes one to its own address. ARRIVE also lacks Rb
    // but operates on a different, 64-bit state.
    const bool unit_increment = atomic && !rb && ops.modifier_type("op") == "POPC.INCONLY";
    if (atomic) {
        if (unit_increment) {
            width = MemWidthInfo{4};
            op = AtomicOperation{AtomicOp::kAdd};
        } else {
            op = atomic_operation(ops, width);
        }
        if (!op) return do_unsupported(w, inst, pc, mask, fault);
    }
    if (race_detector_ && race_detector_->enabled()) {
        order = race_order(access.order, atomic);
        if (!order.empty()) scope = race_scope(access.scope);
    }
    if (!width.valid) return Status::failure(Error(ErrorCode::kBadAddress, "invalid access width"));
    const unsigned words = static_cast<unsigned>((width.bytes + 3) / 4);
    const unsigned bytes = extra ? 32 : static_cast<unsigned>(width.bytes);
    const std::string kind = atomic ? "atomic" : load ? "load" : "store";
    std::vector<LaneByteRange> ranges;
    const bool trace = options_.model.l1tex != L1TexMode::kOff;
    const bool observe = mechanism_ && mechanism_->needs_load_addresses();
    if (trace || observe) ranges.resize(kLanesPerWarp);
    std::array<std::uint32_t, 4> committed{};
    const auto backing_base = window::local_base(w, warp_linear_id(w));

    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        const bool zero = load && !ops.pred(pnz, lane);
        std::uint64_t addr = 0;
        if (!zero && (!address.resolve(ops, lane, addr) || addr > UINT64_MAX - (bytes - 1)))
            return access_failure(Error(ErrorCode::kBadAddress, "memory address overflow"),
                                  lane, std::nullopt, bytes);
        const auto effective = addr;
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
                return access_failure(Error(ErrorCode::kBadAddress, "shared address overflow"),
                                      lane, effective, bytes);
            auto target = resolve_shared_target(w, static_cast<std::uint32_t>(addr), fault, generic);
            if (!target) return Status::failure(Error::internal("invalid DSMEM target"));
            owner = &ctas_[target->cta_local_idx];
            addr = target->offset;
            storage = &owner->shared;
            const auto bound = w.shared_limit(storage->size());
            if (addr > bound || bytes > bound - addr)
                return access_failure(Error(ErrorCode::kBadAddress, "shared access exceeds window"),
                                      lane, effective, bytes);
            if (mechanism_) {
                if (auto hazard = mechanism_->shared_access(*owner, lane, addr, bytes, !load, atomic)) {
                    if (fault) *fault = std::move(hazard);
                    return Status::failure(Error::internal("asynchronous copy hazard"));
                }
            }
        } else if (space == Space::kLocal) {
            if (generic && addr < frame.lower)
                return access_failure(Error(ErrorCode::kBadAddress, "invalid generic local address"),
                                      lane, effective, bytes);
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
            const auto val = unit_increment ? MemValue{1} : read_words(w, lane, rc ? rc : rb, words);
            const auto compare = read_words(w, lane, rb, words);
            auto cmp = rc ? &compare : nullptr;
            auto st = storage ? MemoryService::atomic_shared(*storage, addr, bytes, *op, val, data[0], cmp)
                             : memory_->atomic_global(addr, bytes, *op, val, data[0], cmp, access);
            if (!st.ok()) return access_failure(st.error(), lane, effective, bytes);
            if (cmp) success = data[0] == compare;
        } else if (!zero) {
            if (extra && addr % bytes)
                return access_failure(
                    Error(ErrorCode::kAlignmentViolation, "misaligned 256-bit memory transfer"),
                    lane, effective, bytes);
            for (unsigned part = 0; part < (extra ? 2u : 1u); ++part) {
                auto& block = data[part];
                const auto offset = addr + part * 16;
                Status st = Status::success();
                if (!load) block = read_words(w, lane, part ? extra : rb, words);
                if (selected != 255) {
                    // LDG/STG.256 select dwords independently in each half.
                    // A masked store also applies when a global address
                    // aliases the striped backing of the local window.
                    unsigned src = 0;
                    for (unsigned i = 0; i < 4; ++i) {
                        if (!(selected & (1u << (4 * part + i)))) continue;
                        const auto address = offset + i * 4;
                        MemValue value{};
                        if (!load) value[0] = block[src++];
                        if (alias) {
                            st = window::backing_transfer(w, frame, address - backing_base,
                                                          {4}, load, value);
                        } else if (load) {
                            st = memory_->load_global(address, {4}, value, access);
                        } else {
                            st = memory_->store_global(address, {4}, value, access);
                        }
                        if (!st.ok()) return access_failure(st.error(), lane, address, 4);
                        if (load) block[i] = value[0];
                    }
                } else if (space == Space::kLocal && !storage) {
                    st = window::local_transfer(*memory_, *local_backing, frame, lane, offset,
                                                width, load, block, access);
                } else if (alias) {
                    st = window::backing_transfer(w, frame, offset - backing_base, width, load, block);
                } else if (load) {
                    st = storage ? MemoryService::lds(*storage, offset, 0, width, block)
                                 : memory_->load_global(offset, width, block, access);
                } else {
                    st = storage ? MemoryService::sts(*storage, offset, 0, width, block)
                                : memory_->store_global(offset, width, block, access);
                }
                if (!st.ok())
                    return access_failure(st.error(), lane, effective + part * 16, width.bytes);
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
        // Keep coalescing and load-service events sector based. Race checks
        // and watchpoints must see only the bytes selected by the word mask.
        auto observe_bytes = [&](std::uint64_t start, unsigned length) {
            if (space != Space::kLocal)
                record_race_access(w, inst, pc, lane, space, start, length, !load, atomic,
                                   order, scope, owner);
            record_debug_access(w, lane, space, start, length, !load, atomic);
        };
        if (selected == 255) {
            observe_bytes(addr, bytes);
        } else {
            for (unsigned bits = selected; bits; bits &= bits - 1)
                observe_bytes(addr + 4 * std::countr_zero(bits), 4);
        }
        if (space == Space::kGlobal)
            record_l2_access(w, inst, pc, mask, kind, space, addr, bytes, lane);
        if (!ranges.empty()) ranges[lane] = {addr, bytes, true};
        committed[static_cast<unsigned>(space)] |= 1u << lane;
    }
    if (observe) mechanism_->observe_load(ranges);
    // A single generic instruction can address different spaces per lane.
    if (trace) {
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
