// Blackwell tensor memory. Transfer permutations and shift boundaries
// follow the B200 probes in notes/sm100/instr/{ldtm,sttm,utcshift}.md.
#include "matrix.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <utility>

#include <semu/exec/mechanism.hpp>
#include <semu/tensor/mbarrier.hpp>

namespace semu {
namespace {

using enum isa::Mnemonic;

struct Coord {
    unsigned row;
    unsigned col;
};

Coord transfer_coord(unsigned layout, unsigned t, unsigned j) {
    const unsigned q = t / 4, p = t % 4;
    switch (layout) {
        case 0: return {q + 8 * (j & 1), p + 4 * (j >> 1)};
        case 1: return {q + 8 * (j / 2 & 1), 2 * p + (j & 1) + 8 * (j >> 2)};
        case 2: return {t, j};
        case 3: return {q + 8 * (p & 1), p / 2 + 2 * j};
        default: return {t % 16, j};  // one half of split 16dp32bit
    }
}

// UTCATOMSWS allocates in 32-column units. Failure is observable by the
// caller, whose machine-code loop implements the actual blocking retry.
std::pair<unsigned, bool> find_and_set(std::uint32_t& word, std::uint32_t* peer,
                                       unsigned n, bool align) {
    if (n == 0 || n > 16) return {0, false};
    const unsigned step = align ? n : 1;
    const std::uint32_t bits = (1u << n) - 1;
    const auto occupied = word | (peer ? *peer : 0);
    for (unsigned i = 0; i + n <= 16; i += step) {
        if ((occupied & (bits << i)) == 0) {
            word |= bits << i;
            if (peer) *peer |= bits << i;
            return {i, true};
        }
    }
    return {0, false};
}

std::uint32_t unpack_byte(const MatrixTile& src, unsigned r, unsigned i, unsigned fmt) {
    const unsigned bits = fmt == 1 ? 4 : 6;
    const unsigned bit = i / 16 * 128 + i % 16 * bits;
    auto value = src(r, bit / 32) >> (bit % 32);
    if (bit % 32 + bits > 32)
        value |= src(r, bit / 32 + 1) << (32 - bit % 32);
    return (value & ((1u << bits) - 1)) << (bits == 4 ? 2 : 0);
}

}  // namespace

void TensorMemory::shift(unsigned col) {
    for (unsigned partition = 0; partition < kRows; partition += 32)
        for (unsigned i = partition; i < partition + 31; ++i)
            for (unsigned j = 0; j < 8; ++j)
                (*this)(i, col + j) = (*this)(i + 1, col + j);
}

CtaState* MatrixExecutor::cluster_rank(unsigned rank) {
    const auto& topology = sim.cluster_topology_;
    if (!topology) return rank == 0 ? &cta : nullptr;
    if (!topology->valid_rank(rank)) return nullptr;
    const auto grid_id = topology->grid_cta(topology->cluster_id(cta.cta_id), rank);
    for (auto& target : sim.ctas_)
        if (static_cast<std::uint64_t>(target.cta_id) == grid_id) return &target;
    return nullptr;
}

CtaState* MatrixExecutor::peer_cta() {
    if (!sim.cluster_topology_) return nullptr;
    return cluster_rank(sim.cluster_topology_->cta_rank(cta.cta_id) ^ 1);
}

Status MatrixExecutor::tmem_check(TmemAccess kind, std::span<const std::uint32_t> addresses) {
    if (!tracking_tmem() || addresses.empty()) return Status::success();
    auto hazard = sim.mechanism_->tmem_access(cta, state().memory().words, addresses, kind);
    if (!hazard) return Status::success();
    if (fault) *fault = std::move(hazard);
    return Status::failure(Error::internal("tensor memory hazard"));
}

Status MatrixExecutor::tmem_region(TmemAccess kind, unsigned row, unsigned col,
                                   unsigned height, unsigned width, unsigned row_stride) {
    if (!tracking_tmem()) return Status::success();
    std::vector<std::uint32_t> addresses;
    addresses.reserve(height * width);
    for (unsigned i = 0; i < height; ++i)
        for (unsigned j = 0; j < width; ++j)
            addresses.push_back(((row + i * row_stride) << 16) | (col + j));
    return tmem_check(kind, addresses);
}

Status MatrixExecutor::tmem_transfer() {
    const bool store = inst.mnemonic == kSTTM;
    const unsigned layout = ops.value("layout"), num = ops.value("num");
    if (layout > 5 || num > 7 || mask != 0xffffffffu)
        return fail(FaultKind::kIllegalState, "invalid tensor transfer shape or partial warp");
    const unsigned count = (1u << num) * std::array{2u, 4u, 1u, 1u, 1u, 1u}[layout];
    const bool packed = ops.value(store ? "expand" : "pack");
    const auto address = ops.u32(ops.find({"URb", "URc"}), 0) +
        static_cast<std::uint32_t>(ops.value(store ? "Sc_offset" : "Sb_offset"));
    const unsigned row = address >> 16, col = address & 0xffff;
    const unsigned lane_alignment = layout == 2 ? 32 : 16;
    if (row % lane_alignment)
        return fail(FaultKind::kAlignmentFault, "misaligned TMEM row");
    const unsigned width = count * (layout <= 3 && layout != 2 ? 2 : 1) * (packed ? 2 : 1);
    if (row >= TensorMemory::kRows || col + width > TensorMemory::kColumns)
        return fail(FaultKind::kIllegalMemoryAccess, "TMEM transfer out of range");

    auto& memory = state().memory();
    const unsigned partition = (warp.warp_id % 4) * 32 + row % 32;
    // All six transfer permutations cover a contiguous rectangle. The
    // split 16dp form only moves the selected 16 lanes.
    auto st = tmem_region(store ? TmemAccess::kStore : TmemAccess::kLoad,
                          partition, col, lane_alignment, width);
    if (st.failed()) return st;
    const unsigned rb = ops.value("Rb");
    const auto rd = ops.find({"Rd"});
    for (unsigned lane = 0; lane < 32; ++lane) {
        if (layout >= 4 && lane / 16 != layout - 4) continue;
        for (unsigned j = 0; j < count; ++j) {
            const auto pos = transfer_coord(layout, lane, j);
            const auto r = partition + pos.row, c = col + pos.col * (packed ? 2 : 1);
            if (store) {
                const auto value = gpr(warp, lane, rb + j);
                memory(r, c) = packed ? value & 0xffff : value;
                if (packed) memory(r, c + 1) = value >> 16;
            } else {
                const auto value = packed ? (memory(r, c) & 0xffff) | (memory(r, c + 1) << 16)
                                          : memory(r, c);
                ops.write(rd, lane, value, j);
            }
        }
    }
    return Status::success();
}

Status MatrixExecutor::tmem_allocate() {
    const auto rd = ops.find({"URd"}), pu = ops.find({"UPu"});
    const bool pair = ops.value("cluster_sz");
    auto* peer = pair ? peer_cta() : nullptr;
    if (pair && !peer) return fail(FaultKind::kIllegalState, "missing peer CTA");
    if (inst.mnemonic == kUTCLDSWS || inst.mnemonic == kUTCSTSWS) {
        // In the B200 probe UTCLDSWS reads zero after allocation and
        // after UTCSTSWS. It does not expose the allocation bitmap.
        if (inst.mnemonic == kUTCLDSWS) {
            if (pair) ops.write_pair(rd, 0, 0);
            else ops.write(rd, 0, 0);
        }
        return Status::success();
    }
    auto* lo = &state().sws;
    std::uint32_t* hi = nullptr;
    if (peer) {
        if (!peer->matrix) peer->matrix = std::make_shared<MatrixState>();
        hi = &peer->matrix->sws;
        if (sim.cluster_topology_->cta_rank(cta.cta_id) & 1) std::swap(lo, hi);
    }
    const auto rb = ops.find({"URb"});
    // ptxas issues the paired reservation only from the even rank.
    // Each CTA later releases its share with an ordinary 1CTA AND.
    // FIND_AND_SET always takes and returns one scalar register.
    if (ops.has("align")) {
        const auto [index, ok] = find_and_set(*lo, hi, ops.u32(rb, 0), ops.value("align"));
        ops.write(rd, 0, index);
        ops.write_pred(pu, 0, ok);
        return Status::success();
    }
    // Unlike FIND_AND_SET these variants use 64-bit operands for
    // 2CTA. Model each half as one CTA's state, in cluster rank order.
    const auto arg = pair ? ops.u64(rb, 0) : ops.u32(rb, 0);
    const auto result = *lo | (std::uint64_t{hi ? *hi : 0} << 32);
    auto next = result;
    if (const auto desired = ops.find({"URc"})) {
        if (result == arg) next = pair ? ops.u64(desired, 0) : ops.u32(desired, 0);
        ops.write_pred(pu, 0, result == arg);
    } else if (ops.value("op")) {
        next |= arg;
    } else {
        next &= arg;
    }
    *lo = static_cast<std::uint32_t>(next);
    if (hi) *hi = static_cast<std::uint32_t>(next >> 32);
    if (pair) ops.write_pair(rd, 0, result);
    else ops.write(rd, 0, static_cast<std::uint32_t>(result));
    return Status::success();
}

Status MatrixExecutor::tmem_commit() {
    const auto ra = ops.find({"URa"});
    if (!ra) return Status::success();  // FLUSH, no deferred arithmetic
    const auto address = ops.u32(ra, 0);
    const auto offset = address & 0x00ffffff;
    if (offset & 7) return fail(FaultKind::kAlignmentFault, "misaligned mbarrier");
    const bool transaction = ops.value("paramtype");
    const auto delta = transaction ? ops.u32(ops.find({"URb"}), 0) : 0;
    std::vector<CtaState*> targets;
    if (ops.value("multicast")) {
        auto bits = ops.u32(ops.find({"URc"}), 0) & 0xffff;
        for (; bits; bits &= bits - 1) {
            auto* target = cluster_rank(std::countr_zero(bits));
            if (!target) return fail(FaultKind::kIllegalMemoryAccess, "invalid multicast rank");
            targets.push_back(target);
        }
    } else {
        auto target = sim.resolve_shared_target(warp, address, fault);
        if (!target) return Status::failure(Error::internal("invalid UTCBAR target"));
        targets.push_back(&sim.ctas_[target->cta_local_idx]);
    }

    // A UTCBAR issued by any non-empty group of lanes contributes one
    // arrival. Prepare multicast completions first so faults are atomic.
    std::vector<std::pair<MbarrierState, bool>> updates;
    for (auto* target : targets) {
        if (offset + sizeof(std::uint64_t) > warp.shared_limit(target->shared.size()))
            return fail(FaultKind::kIllegalMemoryAccess, "mbarrier out of range");
        auto* barrier = sim.mbarrier_at(*target, offset, true);
        if (!barrier) return fail(FaultKind::kIllegalState, "invalid or missing mbarrier");
        auto copy = *barrier;
        const auto result = mbarrier_notify(&copy, !transaction, delta);
        if (result.fault) return fail(FaultKind::kIllegalState, result.error);
        updates.emplace_back(copy, result.completion.completed);
    }
    for (unsigned i = 0; i < targets.size(); ++i) {
        auto& target = *targets[i];
        const bool deferred = sim.mechanism_ &&
            sim.mechanism_->defer_mbarrier(target, offset, !transaction, delta);
        if (!deferred) *sim.mbarrier_at(target, offset, false) = updates[i].first;
        sim.record_mbarrier(warp, mask, target, offset, MbarrierSync::Kind::kRelease,
                            !deferred && updates[i].second);
    }
    return Status::success();
}

Status MatrixExecutor::prepare_copy(MatrixTile& dest, unsigned address,
                                    const tensor::SharedLayout& layout) {
    const unsigned mode = ops.value("mode"), fmt = ops.value("src_fmt");
    const unsigned row = address >> 16, col = address & 0xffff;
    constexpr unsigned heights[] = {128, 0, 4, 128, 64, 64, 32};
    if (mode >= std::size(heights) || !heights[mode] || fmt > 2)
        return fail(FaultKind::kIllegalState, "invalid tensor copy shape");
    const auto rows = heights[mode];
    const unsigned dest_rows = mode == 2 ? 4 : 128;
    const unsigned words = mode <= 2 ? 8 : 4;
    if (mode != 2 && row) return fail(FaultKind::kAlignmentFault, "misaligned copy row");
    // 4dp256bit refreshes one row per 32-row partition. Row 31 is a
    // common destination after a shift. All other forms cover 128 rows.
    if (row >= 32 || col + words > TensorMemory::kColumns)
        return fail(FaultKind::kIllegalMemoryAccess, "TMEM copy out of range");

    if (!fmt && rows == dest_rows) return load_tile(dest, layout, rows, words, 32, false);
    MatrixTile src;
    auto st = load_tile(src, layout, rows, words, 32, false);
    if (st.failed()) return st;
    dest.resize(dest_rows, words);
    for (unsigned i = 0; i < dest_rows; ++i) {
        // Broadcast one 32-row segment to four partitions, or each of
        // two segments to partitions 0,2 and 1,3 or to 0,1 and 2,3.
        const unsigned r = mode == 5 ? i / 64 * 32 + i % 32 : i % rows;
        for (unsigned j = 0; j < words; ++j) {
            auto value = src(r, j);
            if (fmt) {
                value = 0;
                for (unsigned b = 0; b < 4; ++b)
                    value |= unpack_byte(src, r, 4 * j + b, fmt) << (8 * b);
            }
            dest(i, j) = value;
        }
    }
    return Status::success();
}

Status MatrixExecutor::tmem_copy_or_shift() {
    const auto address = ops.u32(ops.find({"URa"}), 0) +
                         static_cast<std::uint32_t>(ops.value("Sa_offset"));
    const unsigned row = address >> 16, col = address & 0xffff;
    std::optional<MatrixExecutor> peer;
    if (ops.value("cluster_sz")) {
        auto* other = peer_cta();
        if (!other || unsigned(warp.warp_id) >= other->warps.size())
            return fail(FaultKind::kIllegalState, "missing peer CTA");
        peer.emplace(sim, other->warps[warp.warp_id], mask, inst, pc, fault);
    }
    if (inst.mnemonic == kUTCSHIFT) {
        if (row % 32) return fail(FaultKind::kAlignmentFault, "misaligned shift row");
        if (row >= TensorMemory::kRows || col + 8 > TensorMemory::kColumns)
            return fail(FaultKind::kIllegalMemoryAccess, "TMEM shift out of range");
        auto st = tmem_region(TmemAccess::kShift, 0, col, TensorMemory::kRows, 8);
        if (st.failed()) return st;
        if (peer) {
            st = peer->tmem_region(TmemAccess::kShift, 0, col, TensorMemory::kRows, 8);
            if (st.failed()) return st;
        }
        state().memory().shift(col);
        if (peer) peer->state().memory().shift(col);
        return Status::success();
    }
    // Validate and read both CTA sources before either TMEM becomes
    // visible. A shortened shared memory view may reject just one CTA.
    const tensor::SharedLayout layout(ops.u64(ops.find({"URb"}), 0));
    MatrixTile local, remote;
    auto st = prepare_copy(local, address, layout);
    if (st.failed()) return st;
    if (peer) {
        st = peer->prepare_copy(remote, address, layout);
        if (st.failed()) return st;
    }
    const unsigned height = local.elements.size() / local.count;
    const unsigned stride = height == 4 ? 32 : 1;
    st = tmem_region(TmemAccess::kCopy, row, col, height, local.count, stride);
    if (st.failed()) return st;
    if (peer) {
        st = peer->tmem_region(TmemAccess::kCopy, row, col, height, remote.count, stride);
        if (st.failed()) return st;
    }
    auto commit = [&](TensorMemory& mem, const MatrixTile& tile) {
        for (unsigned i = 0; i < tile.elements.size() / tile.count; ++i)
            for (unsigned j = 0; j < tile.count; ++j)
                mem(row + i * stride, col + j) = tile(i, j);
    };
    commit(state().memory(), local);
    if (peer) commit(peer->state().memory(), remote);
    return Status::success();
}

}  // namespace semu
