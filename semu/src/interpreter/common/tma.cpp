// Experimental CPU model of the SASS bulk engine. Tensor-map operations
// retain their decode-only capability status pending device differential
// validation. See docs/ASYNC.md for supported layouts and evidence limits.
#include "operands.hpp"
#include "tma_float.hpp"
#include "tma_reduce.hpp"
#include "windows.hpp"
#include "../../memory/module_storage.hpp"

#include <algorithm>
#include <bit>
#include <limits>

namespace semu {
namespace {

using Op = isa::Mnemonic;

// Common transfer description for byte-contiguous and tensor loads/stores.
// The tile is expanded and checked before any shared or global write.
struct Transfer {
    TileAccessSet tile;
    std::uint32_t shared = 0;               // local shared base
    std::uint32_t shared_rank = 0;          // high byte before address expansion
    std::optional<std::uint32_t> barrier;    // shared offset 0 is valid
    std::optional<std::uint32_t> remote;     // UBLKCP.S.S or UBLKRED.S.S destination
    std::optional<std::uint16_t> multicast;  // target CTA ranks
    std::optional<bulk::Reduction> reduce;
    bool load = false;
    bool pair = false;
    bool tf32 = false;
    bool nan_fill = false;
    bool pack_six = false;

    void shared_address(std::uint32_t addr) {
        shared_rank = addr >> 24;
        shared = addr & 0xffffffu;
    }
};

using Prepared = StatusOr<Transfer>;

Prepared invalid(std::string reason) {
    return Prepared::failure(Error::invalid_argument(std::move(reason)));
}

Prepared unsupported(std::string reason) {
    return Prepared::failure(Error::not_supported(std::move(reason)));
}

bool fits(std::uint64_t offset, std::uint64_t bytes, std::uint64_t size) {
    return offset <= size && bytes <= size - offset;
}

Prepared expand_linear(Transfer cmd, std::uint64_t global, std::uint32_t bytes,
                       std::size_t shared_size, bool masked = false, unsigned selectors = 0xffffu) {
    if ((global | cmd.shared | cmd.remote.value_or(0)) & 15u)
        return Prepared::failure(Error(ErrorCode::kAlignmentViolation,
                                       "bulk addresses must be 16-byte aligned"));
    if (!fits(cmd.shared, bytes, shared_size) ||
        bytes > std::numeric_limits<std::uint64_t>::max() - global)
        return Prepared::failure(Error(ErrorCode::kOob, "bulk copy out of bounds"));

    // Byte masks repeat over every 16-byte chunk. Leave disabled destination
    // bytes untouched and exclude them from the race and profiler footprints.
    auto& tile = cmd.tile;
    tile.element_bytes = cmd.reduce ? bulk::width(cmd.reduce->type) : masked ? 1 : 16;
    for (std::uint32_t i = 0; i < bytes; i += tile.element_bytes) {
        if (!(selectors & (1u << (i & 15u)))) continue;
        tile.global.push_back(global + i);
        tile.shared.push_back(i);
        tile.out_of_bounds.push_back(false);
    }
    tile.total_global_bytes = tile.global.size() * tile.element_bytes;
    return Prepared::success(std::move(cmd));
}

Prepared linear_command(Op op, const Operands& args, std::size_t shared_size) {
    Transfer cmd;
    const auto a = args.find({"URa"}), b = args.find({"URb"}), c = args.find({"URc"});
    if (!a || !b || !c) return invalid("missing bulk source, destination or size");
    const auto source_shared = op == Op::kUBLKRED || args.value("src") == 1;
    const auto dest_shared = args.value("dst") == 1;
    if (!source_shared && !dest_shared) return unsupported("bulk global to global");
    cmd.load = !source_shared;
    cmd.shared_address(args.u32(source_shared ? a : b, 0));
    const auto parameter = args.u32(c, 0);
    const auto bytes = (parameter & 0xffffu) * 16u;
    const bool masked = args.value("byte_mask") != 0;
    const auto selectors = masked ? parameter >> 16 : 0xffffu;
    if (args.value("multicast")) cmd.multicast = parameter >> 16;
    if (dest_shared) {
        // UBLKCP.S.G, UBLKCP.S.S and UBLKRED.S.S use the same pair
        // for the shared destination and its completion barrier.
        cmd.barrier = args.u64(b, 0) >> 32;
        if (source_shared) cmd.remote = args.u32(b, 0);
    }
    if (op == Op::kUBLKRED) {
        cmd.reduce = bulk::Reduction{static_cast<bulk::Type>(args.value("sz")),
                                     static_cast<unsigned>(args.value("op"))};
        if (!cmd.reduce->valid()) return unsupported("bulk reduction type or operation");
    }
    const auto global = cmd.remote ? 0 : args.u64(cmd.load ? a : b, 0);
    return expand_linear(std::move(cmd), global, bytes, shared_size, masked, selectors);
}

StatusOr<TensorMap> descriptor(MemoryService& memory, std::uint64_t address, TensorMapMode mode) {
    using Result = StatusOr<TensorMap>;
    std::array<std::uint8_t, 128> blob{};
    if (address & 63)
        return Result::failure(Error(ErrorCode::kAlignmentViolation,
                                     "tensor map requires 64-byte alignment"));
    if (!memory.global_mapped(address, blob.size()))
        return Result::failure(Error(ErrorCode::kOob, "tensor map outside global window"));
    for (unsigned i = 0; i < blob.size(); i += 16) {
        MemValue value{};
        auto status = memory.ldg(DevicePtr{0}, address + i, 0, {16}, value);
        if (status.failed()) return Result::failure(status.take_error());
        for (unsigned b = 0; b < 16; ++b)
            blob[i + b] = static_cast<std::uint8_t>(value[b / 4] >> (8 * (b % 4)));
    }
    return parse_tensor_map(blob.data(), mode);
}

// Both native uniform TMA instructions and per-lane device calls use
// the same descriptor validation, address expansion and commit path.
struct TensorInput {
    std::uint64_t address;
    TensorMapMode layout;
    unsigned rank;
    std::span<const std::uint32_t> origin;
    unsigned offsets;
    bool rows = false;
    std::optional<unsigned> reduction = std::nullopt;
};

Prepared expand_tensor(Transfer cmd, const TensorInput& tile, Architecture arch,
                       MemoryService& memory, std::size_t shared_size) {
    auto parsed = descriptor(memory, tile.address, tile.layout);
    if (parsed.failed()) return Prepared::failure(parsed.take_error());
    const auto& map = parsed.value();
    if (map.rank != tile.rank) return invalid("TMA dimension does not match descriptor");
    if (arch == Architecture::kSm90 && (map.swizzle > 3 || map.dtype_code >= 11))
        return unsupported("extended swizzles and sub-byte maps require Blackwell");
    if (map.swizzle == 5 && !cmd.load)
        return invalid("8-byte flip swizzle is load-only");
    if (map.swizzle == 6 && cmd.load && arch == Architecture::kSm120)
        return invalid("64-byte atomicity load is illegal on SM120");
    if (map.dtype_code == 12 && !cmd.load)
        return invalid("padded U4 supports loads only");
    cmd.pack_six = map.dtype_code == 13 && !cmd.load;
    if (map.tf32 && map.dtype_code != 7 && map.dtype_code != 8)
        return invalid("TF32 conversion requires an FP32 tensor map");
    if (map.oob_fill && (map.dtype_code < 6 || map.dtype_code > 10))
        return invalid("NaN fill requires a floating tensor map");
    cmd.tf32 = map.tf32;
    cmd.nan_fill = map.oob_fill != 0;
    if (tile.reduction) {
        auto type = bulk::tensor_type(map.dtype_code);
        if (!type) return unsupported("tensor reduction data type");
        cmd.reduce = bulk::Reduction{*type, *tile.reduction};
        if (!cmd.reduce->valid()) return unsupported("tensor reduction operation");
    }
    auto expanded = tile.layout == TensorMapMode::kTiled
        ? expand_tma_tile(map, tile.origin, cmd.shared, shared_size, tile.rows)
        : expand_im2col_tile(map, tile.origin, cmd.shared, shared_size, tile.offsets);
    if (expanded.failed()) return Prepared::failure(expanded.take_error());
    cmd.tile = std::move(expanded.value());
    return Prepared::success(std::move(cmd));
}

Prepared tensor_command(const DecodedInstruction& inst, const Operands& args,
                        const WarpState& warp, MemoryService& memory,
                        std::size_t shared_size) {
    Transfer cmd;
    cmd.load = inst.mnemonic == Op::kUTMALDG;
    const auto rank = static_cast<unsigned>(args.value("dim")) + 1;
    const auto mode = args.value("mode", args.value("im2col"));
    const bool rows = cmd.load ? mode == 4 : mode == 2;
    const bool wide = cmd.load && (mode == 2 || mode == 3);
    const bool im2col = mode == 1 || wide;
    if (mode != 0 && !rows && !im2col) return unsupported("unknown tensor instruction mode");
    if (wide && (inst.architecture == Architecture::kSm90 ||
                 (mode == 2 && inst.architecture != Architecture::kSm100)))
        return unsupported("wide IM2COL mode unavailable on this target");
    cmd.pair = args.value("cluster_sz") != 0;
    if (cmd.pair && (!cmd.load || inst.architecture != Architecture::kSm100))
        return unsupported("two-CTA tensor issue requires an SM100 load");
    const auto ur = static_cast<unsigned>(args.value("URb", kNumUrs));
    const auto desc = static_cast<unsigned>(args.value("URa", kNumUrs));
    const unsigned limit = inst.architecture == Architecture::kSm90 ? 63 : kNumUrs;
    const auto start = cmd.load ? 2u : 1u;
    const auto coords = rows ? 5u : rank;
    if (!fits(ur, start + coords, limit) || !fits(desc, 2, limit))
        return invalid("incomplete TMA coordinate block or descriptor pair");
    const auto layout = im2col ? static_cast<TensorMapMode>(mode) : TensorMapMode::kTiled;
    cmd.shared_address(warp.ur[ur]);
    if (cmd.load) cmd.barrier = warp.ur[ur + 1];
    // ptxas emits UPRMT URc, offsets, 0x5410, ctaMask when both are
    // present, and UMOV URc, (ctaMask << 16) for a multicast tiled load.
    const auto extra = args.find({"URc"});
    const auto packed = extra ? args.u32(extra, 0) : 0;
    if (args.value("multicast")) cmd.multicast = packed >> 16;
    TensorInput tile{args.u64(args.find({"URa"}), 0), layout, rank,
                     std::span(warp.ur).subspan(ur + start, coords),
                     cmd.load ? packed & 0xffffu : 0u, rows};
    if (inst.mnemonic == Op::kUTMAREDG)
        tile.reduction = static_cast<unsigned>(args.value("op"));
    return expand_tensor(std::move(cmd), tile, inst.architecture, memory, shared_size);
}

// CUDA 13.1/13.4 lower PTX multicast on SM120 to a guarded ordinary
// transfer or one of these named device helpers. Accept exact names only.
struct MulticastCall {
    unsigned rank = 0;  // zero for byte-contiguous cp.async.bulk
    bool im2col = false;

    bool decode(std::string_view name) {
        if (name == "__cuda_syscall_cp_async_bulk_multicast") return true;
        constexpr std::string_view prefix = "__cuda_syscall_cp_async_bulk_tensor_";
        if (!name.starts_with(prefix)) return false;
        name.remove_prefix(prefix.size());
        if (name.empty() || name.front() < '1' || name.front() > '5') return false;
        rank = name.front() - '0';
        name.remove_prefix(1);
        im2col = rank >= 3 && name == "d_im2col_multicast";
        return im2col || name == "d_tile_multicast";
    }

    std::uint32_t inputs() const {
        if (!rank) return 0xffu << 4;
        // Shared destination, descriptor, N coordinates, mask, mbarrier.
        // Only IM2COL needs an extra stack argument for numerical results.
        return (15u << 4) | (((1u << rank) - 1) << 8) | (7u << 13) | (im2col ? 2u : 0u);
    }
};

Prepared multicast_command(MulticastCall call, const ThreadState& t, unsigned offsets,
                            MemoryService& memory, std::size_t shared_size) {
    const auto& r = t.gpr;
    const unsigned signal = call.rank ? 14 : 10;
    if (r[5] || r[signal + 1])
        return invalid("multicast shared addresses must be zero-extended");
    Transfer cmd;
    cmd.load = true;
    cmd.shared_address(r[4]);
    cmd.barrier = r[signal];
    cmd.multicast = static_cast<std::uint16_t>(r[signal - 1]);
    const auto source = r[6] | (std::uint64_t{r[7]} << 32);
    if (!call.rank) {
        if (r[8] & 15u) return invalid("unaligned multicast bulk size");
        return expand_linear(std::move(cmd), source, r[8], shared_size);
    }
    const auto layout = call.im2col ? TensorMapMode::kIm2col : TensorMapMode::kTiled;
    const TensorInput tile{source, layout, call.rank, std::span(r).subspan(8, call.rank), offsets};
    return expand_tensor(std::move(cmd), tile, Architecture::kSm120, memory, shared_size);
}

struct Destination {
    CtaState* cta;
    std::uint32_t address;
    CtaState* signal = nullptr;
    MbarrierState* barrier = nullptr;
    std::uint32_t barrier_addr = 0;
};

// PTX b6p2x16 on a store has sixteen one-byte shared inputs. Pack the
// least significant six bits of each byte into three 32-bit global words.
std::array<std::uint32_t, 3> pack_u6(const MemValue& input) {
    auto four = [](std::uint32_t x) {
        return (x & 0x3fu) | ((x >> 2) & 0xfc0u) |
               ((x >> 4) & 0x3f000u) | ((x >> 6) & 0xfc0000u);
    };
    const auto a = four(input[0]), b = four(input[1]);
    const auto c = four(input[2]), d = four(input[3]);
    return {a | (b << 24), (b >> 8) | (c << 16), (c >> 16) | (d << 8)};
}

}  // namespace

Status Interpreter::do_utmacmdflush(WarpState& w, const DecodedInstruction& inst,
                                    std::uint64_t) {
    // TMA bulk-group completion uses the read scoreboard. Its groups and
    // LDGSTS groups drain through the same counters but have distinct commits.
    const auto sb = inst.schedule.src_rel_sb;
    auto& cta = ctas_[w.local_cta_id];
    if (sb >= 0 && sb < static_cast<int>(cta.sb_group_count.size())) {
        auto& group = cta.async_groups.emplace_back();
        group.warp_id = w.warp_id;
        group.scoreboard = sb;
        group.sealed = true;
        ++cta.sb_group_count[sb];
        record_mbarrier(w, 0, cta, sb, MbarrierSync::Kind::kCommitBulk);
    }
    return Status::success();
}

Status Interpreter::do_utmacctl(WarpState&, const DecodedInstruction&, std::uint64_t) {
    // Descriptors are fetched afresh for every transfer. Prefetch and
    // invalidation need no additional functional state in this model.
    return Status::success();
}

Status Interpreter::do_bulk(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                            std::uint64_t pc, std::optional<Fault>* fault) {
    if (!mask || inst.mnemonic == Op::kUBLKPF || inst.mnemonic == Op::kUTMAPF)
        return Status::success();
    const auto lane = static_cast<unsigned>(std::countr_zero(mask));
    auto fail = [&](Error error) {
        if (fault) {
            auto f = memory_error_to_fault(error, pc, w.warp_id);
            if (error.code() == ErrorCode::kNotSupported)
                f = Fault(FaultKind::kUnsupportedInstruction, error.message());
            else if (error.code() == ErrorCode::kIllegalState)
                f = Fault(FaultKind::kIllegalState, error.message());
            else if (error.code() == ErrorCode::kInvalidArgument)
                f = Fault(FaultKind::kInvalidInstruction, error.message());
            *fault = f.set_pc(pc).set_cta(w.cta_id).set_warp(w.warp_id)
                       .set_active_mask(mask).set_instruction(inst.word);
        }
        return Status::failure(std::move(error));
    };
    auto& local = ctas_[w.local_cta_id];
    Operands args(inst, w, *memory_);
    const auto shared_limit = w.shared_limit(local.shared.size());
    const bool helper = inst.mnemonic == Op::kCALL;
    MulticastCall call;
    unsigned offsets = 0;
    if (helper) {
        // do_bra routes one lane at a time. Resolve the compiler's ABS55
        // direct form or register pair without fabricating a TMA word, so
        // faults, memory events and dependencies retain the CALL site.
        const auto reg = args.find({"Ra"});
        const auto address = reg ? args.u64(reg, lane)
                                 : static_cast<std::uint64_t>(args.value("Sa")) * 4;
        if (inst.architecture != Architecture::kSm120 || !kernel_.globals ||
            !call.decode(kernel_.globals->external(address)))
            return fail(Error::not_supported("unsupported multicast device call"));
        if (mechanism_) {
            if (auto hazard = mechanism_->external_gprs(w, mask, call.inputs(), 0)) {
                if (fault) *fault = std::move(hazard);
                return Status::failure(Error::illegal_state("multicast argument hazard"));
            }
        }
        if (call.im2col) {
            auto backing = w.local_backing;
            if (mechanism_) {
                if (auto hazard = mechanism_->local_access(lane, backing)) {
                    if (fault) *fault = std::move(hazard);
                    return Status::failure(Error::illegal_state("multicast local base hazard"));
                }
            }
            // The ABI uses one u16 per spatial axis on the outgoing
            // stack. Repack them as the URc low half for the native model.
            const window::LocalFrame frame(kernel_.meta);
            const auto bits = 16u / (call.rank - 2);
            for (unsigned i = 0; i < call.rank - 2; ++i) {
                std::uint64_t addr = std::uint64_t{w.threads[lane].gpr[1]} + 2 * i;
                MemValue value{};
                auto st = window::read_local_argument(*memory_, w, frame, backing, lane,
                                                      addr, {2}, value);
                if (!st.ok()) return fail(st.take_error());
                record_debug_access(w, lane, AddressSpace::kLocal, addr, 2, false, false);
                offsets |= (value[0] & ((1u << bits) - 1u)) << (bits * i);
            }
        }
    }
    const bool linear = inst.mnemonic == Op::kUBLKCP || inst.mnemonic == Op::kUBLKRED;
    auto result = helper ? multicast_command(call, w.threads[lane], offsets, *memory_, shared_limit)
                : linear ? linear_command(inst.mnemonic, args, shared_limit)
                         : tensor_command(inst, args, w, *memory_, shared_limit);
    if (result.failed()) return fail(result.take_error());
    const auto& cmd = result.value();
    const auto& tile = cmd.tile;
    const auto width = tile.element_bytes;
    // A packed U6 store consumes the complete shared group once. The
    // following two global writes reuse its already packed 96-bit value.
    const auto shared_width = [&](std::size_t i) {
        return cmd.pack_six ? (i % 3 ? 0u : 16u) : width;
    };
    const auto bytes = tile.global.size() * width;
    const auto reduction = cmd.reduce ? std::optional{cmd.reduce->operation()} : std::nullopt;
    if (!cmd.remote) {
        const auto mapped = [&](std::uint64_t address, std::uint64_t size) {
            return cmd.load ? memory_->global_mapped(address, size)
                            : memory_->global_writable(address, size);
        };
        for (std::size_t i = 0; i < tile.global.size();) {
            const auto first = i++;
            if (tile.out_of_bounds[first]) continue;
            const auto base = tile.global[first];
            if (base % width)
                return fail(Error(ErrorCode::kAlignmentViolation, "unaligned bulk element"));
            // One mapping query per contiguous run. A straddling run may
            // still consist of individually routable aligned elements.
            while (i < tile.global.size() && !tile.out_of_bounds[i] &&
                   tile.global[i] > base && tile.global[i] - base == (i - first) * width)
                ++i;
            if (mapped(base, (i - first) * width)) continue;
            for (std::size_t j = first; j < i; ++j)
                if (!mapped(tile.global[j], width))
                    return fail(Error(ErrorCode::kOob, "bulk global address out of bounds"));
        }
    }

    // Resolve every target before mutating the first. A 2CTA load writes
    // the same tile as a 1CTA load. Its signal can go to the paired CTA.
    std::vector<Destination> targets;
    if (cmd.pair && (!cluster_topology_ || cluster_topology_->cluster_size() % 2))
        return fail(Error::invalid_argument("two-CTA tensor load requires complete CTA pairs"));
    if (!cmd.load && cmd.shared_rank &&
        (!cluster_topology_ || cluster_topology_->cta_rank(w.cta_id) != cmd.shared_rank))
        return fail(Error::invalid_argument("bulk source must be local to the issuing CTA"));
    const auto signal_rank = cmd.barrier.value_or(0) >> 24;
    if (cmd.remote && !cmd.reduce &&
        (!cluster_topology_ || (*cmd.remote >> 24) == cluster_topology_->cta_rank(w.cta_id)))
        return fail(Error::invalid_argument("UBLKCP.S.S requires a different CTA in the cluster"));
    if (cmd.multicast) {
        if (!helper && inst.architecture == Architecture::kSm120)
            return fail(Error::not_supported("native multicast unsupported on SM120"));
        if (!*cmd.multicast)
            return fail(Error::invalid_argument("multicast requires a nonempty cluster mask"));
        const auto size = cluster_topology_ ? cluster_topology_->cluster_size() : 1u;
        if (*cmd.multicast >> size)
            return fail(Error::invalid_argument("multicast rank outside cluster"));
        for (unsigned ranks = *cmd.multicast; ranks; ranks &= ranks - 1) {
            const unsigned rank = std::countr_zero(ranks);
            auto target = resolve_shared_target(w, (rank << 24) | cmd.shared, fault, true);
            if (!target) return Status::failure(Error::invalid_argument("multicast rank"));
            targets.push_back({&ctas_[target->cta_local_idx], target->offset});
        }
    } else if (cmd.remote || (cmd.load && (cluster_topology_ || cmd.shared_rank || signal_rank))) {
        const auto addr = cmd.remote.value_or((cmd.shared_rank << 24) | cmd.shared);
        if (((addr >> 24) ^ signal_rank) > (cmd.pair ? 1u : 0u))
            return fail(Error::invalid_argument("bulk destination and barrier CTA mismatch"));
        auto target = resolve_shared_target(w, addr, fault, true);
        if (!target) return Status::failure(Error::invalid_argument("remote shared address"));
        targets.push_back({&ctas_[target->cta_local_idx], target->offset});
    } else {
        targets.push_back({&local, cmd.shared});
    }
    if (cmd.barrier) {
        for (auto& target : targets) {
            target.signal = target.cta;
            if (cmd.pair) {
                const auto rank = cluster_topology_->cta_rank(target.cta->cta_id);
                const auto owner = static_cast<std::uint32_t>((rank & ~1u) | (signal_rank & 1u));
                auto signal = resolve_shared_target(w, owner << 24, fault, true);
                if (!signal) return Status::failure(Error::invalid_argument("TMA signal rank"));
                target.signal = &ctas_[signal->cta_local_idx];
            }
            if (mechanism_) mechanism_->advance_shared(*target.signal);
            const auto addr = *cmd.barrier & 0x00ffffffu;
            if (addr & 7)
                return fail(Error(ErrorCode::kAlignmentViolation, "unaligned TMA barrier"));
            if (!fits(addr, 8, w.shared_limit(target.signal->shared.size())) ||
                !fits(target.address, bytes, w.shared_limit(target.cta->shared.size())))
                return fail(Error(ErrorCode::kOob, "bulk destination outside target CTA"));
            auto* b = mbarrier_at(*target.signal, addr, true);
            if (!b || !b->initialized || b->locked || b->invalid || b->corrupted)
                return fail(Error::illegal_state("invalid bulk completion barrier"));
            target.barrier = b;
            target.barrier_addr = addr;
        }
    }

    // Validate all outstanding asynchronous dependencies before a trapping
    // command can update the first byte. No fragment can alias this command's
    // own pending ranges during this pass.
    if (mechanism_) {
        for (std::size_t i = 0; i < tile.global.size(); ++i) {
            if (!cmd.load && tile.out_of_bounds[i]) continue;
            if (!shared_width(i)) continue;
            const auto s = std::uint64_t{cmd.shared} + tile.shared[i];
            auto check = [&](CtaState& cta, std::uint64_t addr, bool write) {
                auto hazard = mechanism_->shared_access(cta, lane, addr, shared_width(i), write,
                                                        write && reduction.has_value());
                if (!hazard) return true;
                if (fault) *fault = std::move(hazard);
                return false;
            };
            if (!cmd.load && !check(local, s, false))
                return Status::failure(Error::illegal_state("bulk source hazard"));
            if (cmd.load || cmd.remote)
                for (const auto& target : targets)
                    if (!check(*target.cta, cmd.load ? s : target.address + tile.global[i], true))
                        return Status::failure(Error::illegal_state("bulk destination hazard"));
        }
    }

    // A uniform transfer has one issuer, with no interleaved instruction
    // between elements. Track its contiguous byte runs for race analysis.
    // Global and shared addresses are independent. Keep reductions at
    // element granularity for the atomic range rule, and DSM copies in
    // their original source/destination order in case they alias.
    struct Range {
        AddressSpace space;
        std::uint64_t begin = 0, size = 0;
        bool write = false;
        const CtaState* owner = nullptr;
    };
    Range global{AddressSpace::kGlobal}, shared{AddressSpace::kShared};
    const bool race = race_detector_ && race_detector_->enabled();
    auto flush = [&](Range& range) {
        if (!range.size) return;
        record_race_access(w, inst, pc, lane, range.space, range.begin, range.size,
                           range.write, false, "", "", range.owner);
        range.size = 0;
    };
    auto flush_ranges = [&] {
        flush(shared);
        flush(global);
    };
    auto transfer_error = [&](Error error) {
        flush_ranges();  // retain only the successfully committed prefix
        return fail(std::move(error));
    };
    const auto event = [&](AddressSpace space, std::uint64_t addr, bool write,
                           bool atomic, const char* kind, const CtaState* owner = nullptr) {
        const auto size = space == AddressSpace::kShared ? shared_width(0) : width;
        record_debug_access(w, lane, space, addr, size, write, atomic);
        if (race) {
            if (cmd.remote || reduction) {
                record_race_access(w, inst, pc, lane, space, addr, size, write, atomic, "", "", owner);
            } else {
                auto& range = space == AddressSpace::kShared ? shared : global;
                if (range.owner == owner && range.write == write &&
                    addr >= range.begin && addr - range.begin == range.size) {
                    range.size += size;
                } else {
                    flush(range);
                    range = {space, addr, size, write, owner};
                }
            }
        }
        if (space == AddressSpace::kGlobal)
            record_l2_access(w, inst, pc, mask, kind, space, addr, width, lane);
    };
    const bool profile = options_.model.l1tex == L1TexMode::kTraceOnly;
    std::vector<LaneByteRange> shared_ranges, global_ranges, peer_ranges;
    const auto global_kind = cmd.load ? "tma-load-read" : "tma-store-write";
    std::array<std::uint32_t, 3> packed{};
    if (cmd.barrier)
        record_mbarrier(w, 1u << lane, *targets.front().signal, targets.front().barrier_addr,
                        MbarrierSync::Kind::kBulkBegin);
    for (std::size_t i = 0; i < tile.global.size(); ++i) {
        const std::uint64_t s = std::uint64_t{cmd.shared} + tile.shared[i];
        const auto g = tile.global[i];
        const bool skip = tile.out_of_bounds[i];
        if (!cmd.load && skip) continue;
        MemValue value{};
        if (cmd.load) {
            if (!skip) {
                auto read = memory_->ldg(DevicePtr{0}, g, 0, {width}, value);
                if (read.failed()) return transfer_error(read.take_error());
                if (cmd.tf32) value[0] = bulk::tf32_load(value[0]);
            } else if (cmd.nan_fill) {
                // Measured 16-bit repeating pattern for FP16/BF16/FP32/FP64.
                // This fill bypasses the TF32 converter.
                value.fill(bulk::kOobWord);
            }
            for (auto& target : targets) {
                if (!mechanism_ || !mechanism_->stage_bulk_copy(*target.cta, s, value, width)) {
                    auto write = MemoryService::sts(target.cta->shared, s, 0, {width}, value);
                    if (write.failed()) return transfer_error(write.take_error());
                }
                event(AddressSpace::kShared, s, true, false, "tma-shared", target.cta);
            }
        } else {
            if (const auto size = shared_width(i)) {
                auto read = MemoryService::lds(local.shared, s, 0, {size}, value);
                if (read.failed()) return transfer_error(read.take_error());
                if (cmd.pack_six) packed = pack_u6(value);
            }
            if (cmd.pack_six) value = {packed[i % 3]};
            auto& target = targets.front();
            const bool remote = cmd.remote.has_value();
            MemValue old{};
            if (remote) {
                const auto addr = target.address + g;
                if (!mechanism_ || !mechanism_->stage_bulk_copy(*target.cta, addr, value,
                                                                width, reduction ? &*reduction : nullptr)) {
                    auto write = reduction
                        ? MemoryService::atomic_shared(target.cta->shared, addr, width, *reduction,
                                                       value, old)
                        : MemoryService::sts(target.cta->shared, addr, 0, {width}, value);
                    if (write.failed()) return transfer_error(write.take_error());
                }
            } else {
                auto write = reduction ? memory_->atomic_global(g, width, *reduction, value, old) :
                                         memory_->stg(DevicePtr{0}, g, 0, {width}, value);
                if (write.failed()) return transfer_error(write.take_error());
            }
            if (const auto size = shared_width(i)) {
                if (mechanism_) mechanism_->stage_bulk_source(s, size);
                event(AddressSpace::kShared, s, false, false, "tma-shared");
            }
            if (remote) {
                event(AddressSpace::kShared, target.address + g, true, reduction.has_value(),
                      "tma-shared", target.cta);
                if (profile) peer_ranges.push_back({target.address + g, width, true});
            }
        }
        if (profile && shared_width(i)) shared_ranges.push_back({s, shared_width(i), true});
        if (!skip && !cmd.remote) {
            event(AddressSpace::kGlobal, g, !cmd.load, cmd.reduce.has_value(), global_kind);
            if (profile) global_ranges.push_back({g, width, true});
        }
    }
    flush_ranges();
    for (auto& target : targets) {
        if (!target.barrier) continue;
        if (mechanism_ && mechanism_->defer_mbarrier(*target.signal, target.barrier_addr,
                                                    0, bytes, target.cta)) {
            record_mbarrier(w, 1u << lane, *target.signal, target.barrier_addr,
                            MbarrierSync::Kind::kBulkRelease);
            continue;
        }
        const auto completion = mbarrier_notify(target.barrier, 0, bytes);
        if (completion.fault) return fail(Error::illegal_state(completion.error));
        record_mbarrier(w, 1u << lane, *target.signal, target.barrier_addr,
                        MbarrierSync::Kind::kBulkRelease, completion.completion.completed);
    }
    if (profile) {
        record_memory_event(w, inst, pc, mask, cmd.load ? "tma-load" : "tma-store",
                            shared_width(0), AddressSpace::kShared, cmd.load, shared_ranges, 1u << lane);
        if (!peer_ranges.empty())
            record_memory_event(w, inst, pc, mask, reduction ? "tma-shared-reduce" : "tma-shared-copy",
                                width, AddressSpace::kShared, true, peer_ranges, 1u << lane);
        if (!global_ranges.empty())
            record_memory_event(w, inst, pc, mask, global_kind, width,
                                AddressSpace::kGlobal, !cmd.load, global_ranges, 1u << lane);
    }
    return Status::success();
}

}  // namespace semu
