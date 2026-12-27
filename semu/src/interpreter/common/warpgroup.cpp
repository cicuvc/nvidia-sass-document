// Hopper warpgroup tensor instructions. WGMMA and its fences rendezvous
// at the same dynamic PC in four consecutive warps. A short ARRIVE can
// overlap SR operand collection. Arithmetic still completes synchronously.
#include "matrix.hpp"
#include "matrix_fast.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <utility>

#include <semu/exec/mechanism.hpp>

namespace semu {
namespace {

using enum isa::Mnemonic;
using tensor::Format;
using tensor::Product;

struct Shape {
    Product product;
    unsigned columns;
    bool sparse;
};

Shape group_shape(const Operands& ops, isa::Mnemonic op) {
    const unsigned size = ops.value("size");
    unsigned n = (size % 32 + 1) * 8;
    Product p;
    p.negate_a = ops.value("negA") || ops.negate(ops.find({"Ra"}));
    p.negate_b = ops.value("negB") || ops.negate(ops.find({"Rb"}));
    p.half_output = !ops.value("dstfmt", 1);
    switch (op) {
        case kHGMMA: {
            const unsigned fmt = ops.value("srcfmt");
            p.bits = fmt == 2 ? 32 : 16;
            p.count = 256 / p.bits;
            p.a = p.b = std::array{Format::kF16, Format::kBf16,
                                   Format::kTf32, Format::kE6M9}[fmt];
            break;
        }
        case kQGMMA:
            p.bits = 8;
            p.count = 32;
            p.a = tensor::qmma_format(ops.value("srcfmtA"));
            p.b = tensor::qmma_format(ops.value("srcfmtB"));
            break;
        case kIGMMA:
        case kBGMMA: {
            const bool binary = op == kBGMMA;
            const unsigned index = binary ? size : size / 3;
            n = index <= 3 ? (index + 1) * 8 : (index - 1) * 16;
            p.arithmetic = binary ? tensor::Arithmetic::kBinary : tensor::Arithmetic::kInteger;
            p.bits = binary ? 32 : 8;
            p.count = binary ? 8 : 32;
            p.signed_a = ops.value("srcfmtA");
            p.signed_b = ops.value("srcfmtB");
            p.saturate = ops.value("sat");
            break;
        }
        default: break;
    }
    return {p, n, ops.find({"Re"}) != nullptr};
}

// H100 SP.REGOFFSET with selector 0, as used by cuSPARSELt. Follow
// the lane that supplied the corresponding 32-bit A word. Each lane
// stores consecutive metadata fields for that word, then for row r+8,
// followed by the second K strip. See tests/h100_sparse_layout.py.
unsigned regoffset_column(const WarpState& warp, unsigned re, unsigned row,
                          unsigned k, unsigned bits) {
    const unsigned packed = 32 / bits;
    const unsigned word = k / packed;
    const unsigned lane = row % 8 * 4 + word % 4;
    const unsigned field = (word / 4 * 2 + row / 8) * packed + k % packed;
    const unsigned shift = field * (bits == 32 ? 4 : 2);
    const auto selected = (MatrixExecutor::gpr(warp, lane, re) >> shift) & 3;
    return bits == 32 ? k * 2 + (selected == 2) : k / 2 * 4 + selected;
}

// Register-A and register-B are local to the warp's 16-row output band.
// In A the halves of M alternate before K, in B the halves of K precede
// the next eight N columns. See the H100 lane probes in hgmma.md.
void gather_registers(MatrixTile& tile, const WarpState& warp, unsigned first,
                      unsigned mn, unsigned count, unsigned bits, bool a) {
    tile.resize(mn, count);
    const unsigned packed = 32 / bits;
    const auto field = 0xffffffffu >> (32 - bits);
    for (unsigned row = 0; row < mn; ++row) {
        for (unsigned k = 0; k < count; ++k) {
            const unsigned word = k / packed;
            const auto lane = row % 8 * 4 + word % 4;
            const auto reg = a ? word / 4 * 2 + row / 8 :
                             row / 8 * (count / (4 * packed)) + word / 4;
            const auto raw = MatrixExecutor::gpr(warp, lane, first + reg);
            tile(row, k) = raw >> (k % packed * bits) & field;
        }
    }
}

}  // namespace

Status MatrixExecutor::warpgroup() {
    const unsigned base = static_cast<unsigned>(warp.warp_id) & ~3u;
    if (mask != 0xffffffffu || base + 4 > cta.warps.size() ||
        base / 4 >= state().groups.size())
        return fail(FaultKind::kIllegalState, "requires four complete warps");
    auto& group = state().groups[base / 4];
    const auto bit = 1u << (warp.warp_id % 4);
    // A short ARRIVE can still be in flight at the next SR BGMMA.
    // Keep validating the four producer PCs, but let the scheduler see
    // the consumer before a late warp has issued its producer.
    const auto next = pc / 16 + 1;
    const bool overlap = sim.mechanism_ && inst.mnemonic == kWARPGROUP &&
        next < sim.kernel_.predecoded.size() && sim.kernel_.predecoded[next].inst &&
        sim.mechanism_->overlap_gmma_arrive(*sim.kernel_.predecoded[next].inst);
    const auto join_pc = overlap ? pc + 16 : pc;
    if ((group.arrived || group.fenced) && group.pc != join_pc)
        return fail(FaultKind::kIllegalState, "mismatched warpgroup PCs");
    if (!group.arrived && !group.fenced) {
        for (unsigned i = 0; i < 4; ++i)
            for (const auto& lane : cta.warps[base + i].threads)
                if (lane.exited)
                    return fail(FaultKind::kIllegalState, "a warpgroup participant exited");
    }

    group.pc = join_pc;
    if (overlap) {
        if (group.arrived && !group.fenced)
            return fail(FaultKind::kIllegalState, "mismatched warpgroup ARRIVE");
        group.fenced |= bit;
        if (group.fenced == 15) ++group.pending[0];
        return Status::success();
    }
    if (group.fenced && !(group.fenced & bit))
        return fail(FaultKind::kIllegalState, "missing warpgroup ARRIVE");

    if (inst.mnemonic == kBGMMA && sim.mechanism_ &&
        sim.mechanism_->sample_early_bgmma(cta, group.arrived)) {
        // Snapshot only B. The peers can still update their live GPRs,
        // including aliased C inputs, before collective evaluation.
        const auto [p, n, sparse] = group_shape(ops, inst.mnemonic);
        group.early_b.resize(4);
        for (unsigned i = 1; i < 4; ++i)
            if (!(group.arrived & (1u << i)))
                gather_registers(group.early_b[i], cta.warps[base + i], ops.value("Rb"),
                                 n, sparse ? 2 * p.count : p.count, p.bits, false);
    }
    group.arrived |= bit;
    if (group.arrived != 15) {
        for (auto& lane : warp.threads) lane.active = false;
        return Status::success();
    }
    group.arrived = 0;
    group.fenced = 0;
    for (unsigned i = 0; i < 4; ++i)
        for (auto& lane : cta.warps[base + i].threads) lane.active = true;

    if (inst.mnemonic == kWARPGROUPSET) {
        group.pending[ops.value("mode") & 1] = ur(cta.warps[base], ops.value("URb"));
    } else if (inst.mnemonic == kWARPGROUP) {
        switch (ops.value("mode")) {
            case 0: ++group.pending[0]; break;  // ARRIVE
            case 1: group.pending[0] = 0; break;  // WAIT
            case 2:  // DEPBAR.LE
                group.pending[1] = std::min(group.pending[1], unsigned(ops.value("gsbcnt")));
                break;
        }
    } else {
        auto st = group_mma(base);
        if (st.failed()) return st;
        group.pending[0] = 0;
        if (ops.value("gsb", 7) == 0) ++group.pending[1];
    }
    return Status::success();
}

Status MatrixExecutor::group_mma(unsigned base) {
    auto early_b = std::exchange(state().groups[base / 4].early_b, {});
    const auto [p, n, sparse] = group_shape(ops, inst.mnemonic);
    if (n == 0 || n > 256) return fail(FaultKind::kIllegalState, "invalid tile width");
    const bool regoffset = sparse && ops.value("spformat");
    if (regoffset && ops.value("id") != 0)
        return fail(FaultKind::kUnsupportedInstruction, "unmeasured REGOFFSET selector");

    // SS has one visible gdesc, covering A and B. The RS B descriptor
    // keeps its position at +2 in that group. Both come from warp zero,
    // regardless of which warp is the last to arrive.
    const auto& leader = cta.warps[base];
    const auto descriptor = ops.value("URa", ops.value("URb"));
    const bool reg_a = ops.find({"Ra"}), reg_b = ops.find({"Rb"});
    const unsigned ks = p.count;
    const unsigned kd = sparse ? 2 * ks : ks;
    MatrixTile a, b;
    if (!reg_a) {
        const tensor::SharedLayout layout(ur_pair(leader, descriptor));
        auto st = load_tile(a, layout, 64, ks, p.bits, ops.value("tnspA"));
        if (st.failed()) return st;
    }
    if (!reg_b) {
        const tensor::SharedLayout layout(ur_pair(leader, descriptor + 2));
        auto st = load_tile(b, layout, n, kd, p.bits, ops.value("tnspB"));
        if (st.failed()) return st;
    }

    FastMatrix batch(p, sim.options_, sim.fast_stats_);
    if (!reg_b) batch.prepare(n, kd, b);
    const unsigned re = ops.value("Re"), id = ops.value("id");
    const unsigned rd = ops.value("Rd");
    const unsigned words = n / (p.half_output ? 4 : 2);
    for (unsigned band = 0; band < 4; ++band) {
        auto& w = cta.warps[base + band];
        const Operands args(inst, w, *sim.memory_);
        const unsigned rc = args.pred(args.find({"UPp"}), 0) ? ops.value("Rc") : 255;
        if (reg_a) gather_registers(a, w, ops.value("Ra"), 16, ks, p.bits, true);
        if (reg_b) {
            if (!early_b.empty() && early_b[band].count)
                b = std::move(early_b[band]);
            else
                gather_registers(b, w, ops.value("Rb"), n, kd, p.bits, false);
            batch.prepare(n, kd, b);
        }
        tensor::Vector av{}, bv{};
        std::array<unsigned, 64> index{};
        std::uint32_t results[32][128]{};
        for (unsigned row = 0; row < 16; ++row) {
            for (unsigned k = 0; k < ks; ++k) {
                av[k] = a(reg_a ? row : band * 16 + row, k);
                if (regoffset) index[k] = regoffset_column(w, re, row, k, p.bits);
                else if (sparse) index[k] = sparse_column(w, re, row, k, ks, id, p.bits);
            }
            batch.row(av, sparse ? index.data() : nullptr);
            if (batch.store_fragment(row, n, rc != 255, [&](unsigned lane, unsigned off) {
                    return gpr(w, lane, rc + off);
                }, results)) continue;
            for (unsigned col = 0; col < n; ++col) {
                const auto lane = row % 8 * 4 + col % 8 / 2;
                const auto element = col / 8 * 4 + row / 8 * 2 + col % 2;
                const auto slot = p.half_output ? element / 2 : element;
                const auto shift = p.half_output && (element & 1) ? 16u : 0u;
                const auto acc = gpr(w, lane, rc + slot) >> shift;
                std::uint32_t value;
                if (!batch.result(col, acc, value)) {
                    for (unsigned k = 0; k < ks; ++k) bv[k] = b(col, sparse ? index[k] : k);
                    value = p.dot(av, bv, acc);
                }
                results[lane][slot] |= value << shift;
            }
        }
        for (unsigned lane = 0; lane < 32; ++lane)
            for (unsigned j = 0; j < words && rd + j < 255; ++j)
                w.threads[lane].gpr[rd + j] = results[lane][j];
    }
    return Status::success();
}

}  // namespace semu
