// Warp MMAs. Gather A/B by their packed fragment coordinates, then commit
// D as a group. A, B and C may all alias D in real compiler output.
#include "matrix.hpp"
#include "matrix_fast.hpp"

#include <array>
#include <bit>
#include <cmath>

#include <semu/fp/fp.hpp>

#include "exceptional.hpp"

namespace semu {
namespace {

using enum isa::Mnemonic;
using tensor::Format;
using tensor::Product;

struct Fragment {
    const WarpState& warp;
    unsigned base;
    unsigned rows;
    unsigned bits;

    // A and B use the same distribution with M and N interchanged:
    // groups of four lanes cover a 16-byte strip of one row. Successive
    // strips alternate the top and bottom eight rows in register order.
    std::uint32_t operator()(unsigned row, unsigned k) const {
        const auto bit = k * bits;
        const auto word = bit / 32;
        const auto lane = (row % 8) * 4 + word % 4;
        const auto reg = base + word / 4 * (rows / 8) + row / 8;
        const auto value = MatrixExecutor::gpr(warp, lane, reg);
        return (value >> (bit % 32)) & (0xffffffffu >> (32 - bits));
    }
};

// DMMA permits both absolute value and negation on each FP64 source,
// including C. Apply them to each register pair after the lane shuffle.
std::uint64_t pair(const WarpState& w, Operands::Value src, unsigned lane, unsigned offset) {
    if (!src) return 0;
    const unsigned reg = src->v.reg_idx + offset;
    auto bits = MatrixExecutor::gpr(w, lane, reg) |
                (std::uint64_t{MatrixExecutor::gpr(w, lane, reg + 1)} << 32);
    if (src->flags & 2) bits &= 0x7fffffffffffffffull;
    if (src->flags & 1) bits ^= 0x8000000000000000ull;
    return bits;
}

void dmma(WarpState& warp, const Operands& ops, unsigned rd, unsigned size,
          const RunOptions& options, FastExecutionStats& stats) {
    const auto ra = ops.find({"Ra"}), rb = ops.find({"Rb"});
    const auto rc = ops.pred(ops.find({"UPp"}), 0) ? ops.find({"Rc"}) : nullptr;
    const auto rounding = static_cast<fp::Rnd>(ops.value("rnd"));
    const bool fast = options.mode == ExecutionMode::kFast;
    const bool native = fast && (rounding == fp::Rnd::kRn ||
                                 options.fast_fp_fallback == FastFpFallback::kNone);
    const bool checked = options.fast_fp_fallback == FastFpFallback::kExceptional;
    const unsigned halves = size == 0 ? 1 : 2;
    const unsigned count = size == 0 ? 4 : 2u << size;
    std::uint64_t results[32][4]{};
    for (unsigned lane = 0; lane < 32; ++lane) {
        for (unsigned j = 0; j < halves * 2; ++j) {
            auto d = pair(warp, rc, lane, j * 2);
            for (unsigned k = 0; k < count; ++k) {
                const auto a = pair(warp, ra, lane / 4 * 4 + k % 4,
                                    2 * (k / 4 * halves + j / 2));
                const auto b = pair(warp, rb, tensor::column(lane, j) * 4 + k % 4,
                                    2 * (k / 4));
                if (native && !(checked && (exceptional_f64(a) || exceptional_f64(b) ||
                                            exceptional_f64(d)))) {
                    const auto v = std::bit_cast<std::uint64_t>(
                        std::fma(std::bit_cast<double>(a), std::bit_cast<double>(b),
                                 std::bit_cast<double>(d)));
                    if (!checked || !exceptional_f64(v)) {
                        ++stats.fast_fp_ops;
                        if (rounding != fp::Rnd::kRn) ++stats.ignored_modifier_ops;
                        stats.any_fast_fp = true;
                        d = v;
                        continue;
                    }
                }
                if (fast) ++stats.precise_fallback_ops;
                d = fp::fma64(a, b, d, rounding, false);
            }
            results[lane][j] = d;
        }
    }
    for (unsigned lane = 0; lane < 32; ++lane) {
        for (unsigned j = 0; j < halves * 2; ++j) {
            if (rd + 2 * j + 1 >= 255) break;
            auto& r = warp.threads[lane].gpr;
            r[rd + 2 * j] = static_cast<std::uint32_t>(results[lane][j]);
            r[rd + 2 * j + 1] = static_cast<std::uint32_t>(results[lane][j] >> 32);
        }
    }
}

}  // namespace

// PTX §9.7.16.6.2. The metadata layout depends on element width.
// For half and TF32, the two halves of one word describe rows r and
// r+8. For INT8, FP8 and pairs of FP4, consecutive lanes describe
// those two rows instead, with 32 columns per metadata word.
unsigned MatrixExecutor::sparse_column(const WarpState& w, unsigned re, unsigned row,
                                       unsigned k, unsigned count, unsigned id,
                                       unsigned bits) {
    const bool tf32 = bits == 32;
    const unsigned chunk = tf32 ? 4 : 8;
    const unsigned index = bits <= 8 ? (id + k / 16) * 2 + row / 8
                                     : id * (count / chunk) + k / chunk;
    const unsigned lane = row % 8 * 4 + index % 4;
    const auto meta = MatrixExecutor::gpr(w, lane, re);
    const auto offset = bits <= 8 ? k % 16 * 2
                                  : row / 8 * 16 + k % chunk * (tf32 ? 4 : 2);
    const auto selected = (meta >> offset) & 3;
    if (tf32) return k * 2 + (selected == 2);
    return k / 2 * 4 + selected;
}

namespace {

std::uint32_t scale_word(const WarpState& w, unsigned base, unsigned row,
                         unsigned selector, bool a) {
    // ptxas packs PTX {byte-id, thread-id} pairs in URi as
    // {A[1:0], A[2], B[4:3], B[6:5]}. A selects a pair of lanes,
    // B a single lane. Each quad covers two A rows and one B column.
    const auto slot = a ? ((selector >> 2 & 1) * 2 + row / 8) : (selector >> 5 & 3);
    const auto byte = a ? (selector & 3) : (selector >> 3 & 3);
    return MatrixExecutor::gpr(w, row % 8 * 4 + slot, base) >> (8 * byte);
}

}  // namespace

Status MatrixExecutor::warp_mma() {
    if (mask != 0xffffffffu)
        return fail(FaultKind::kIllegalState, "matrix multiply requires a complete warp");
    const auto op = inst.mnemonic;
    // In dense 16x8x16 HMMA the operand layout is fixed. Read
    // the named fields together, including the UP predicate on C.
    const auto* h = op == kHMMA ? dynamic_cast<const shape::DecodedHMMA5*>(&inst) : nullptr;
    if (h && h->size == shape::SIZE_1688_16816_1684::k_16816 &&
        h->dstfmt == shape::FloatNo64::kF32 &&
        (h->srcfmt == shape::SRCFMT::kF16 || h->srcfmt == shape::SRCFMT::kBF16)) {
        const auto type = h->srcfmt == shape::SRCFMT::kF16 ? Format::kF16 : Format::kBf16;
        const auto rc = ops.pred(&h->UPp, 0) ? h->Rc.v.reg_idx : 255;
        const auto subtract = Operands::negate(&h->Ra) != Operands::negate(&h->Rb);
        if (dense_hmma(warp, h->Ra.v.reg_idx, h->Rb.v.reg_idx, rc, h->Rd.v.reg_idx,
                       type, subtract, sim.options_, sim.fast_stats_))
            return Status::success();
    }
    const unsigned size = ops.value("size");
    const unsigned ra = ops.value("Ra"), rb = ops.value("Rb");
    unsigned rd = ops.value("Rd", 255), rc = ops.value("Rc", 255);
    if (ops.find({"indexURd"})) {
        rd = ops.u32(ops.find({"URd"}), 0) & 255;
        rc = ops.u32(ops.find({"URc"}), 0) & 255;
    }
    if (op == kDMMA) {
        dmma(warp, ops, rd, size, sim.options_, sim.fast_stats_);
        return Status::success();
    }
    if (!ops.pred(ops.find({"UPp"}), 0)) rc = 255;

    Product p;
    p.negate_a = (ops.find({"Ra"})->flags & 1) != 0;
    p.negate_b = (ops.find({"Rb"})->flags & 1) != 0;
    const bool sparse = ops.find({"id", "sparseId"});
    const bool scaled = ops.find({"Rh"});
    unsigned rows = 16;
    switch (op) {
        case kIMMA:
            p.arithmetic = tensor::Arithmetic::kInteger;
            p.bits = 8;
            p.signed_a = ops.value("srcFmtA");
            p.signed_b = ops.value("srcFmtB");
            p.saturate = ops.value("SAT");
            rows = size < 4 ? 8 : 16;
            p.count = size == 0 || size == 4 ? 16 : size == 6 ? 64 : 32;
            break;
        case kBMMA:
            p.arithmetic = tensor::Arithmetic::kBinary;
            p.bits = 32;
            p.count = size == 2 ? 8 : 4;
            rows = size == 0 ? 8 : 16;
            break;
        case kHMMA:
            p.bits = ops.value("srcfmt") == 2 ? 32 : 16;
            p.count = std::array{8u, 16u, 4u, 32u}[size];
            p.a = p.b = std::array{Format::kF16, Format::kBf16, Format::kTf32,
                                   Format::kE6M9}[ops.value("srcfmt")];
            p.half_output = !ops.value("dstfmt");
            break;
        case kQMMA:
            p.bits = 8;
            // SF uses single-value enums (16832 or 16864, F32). Their
            // encoded zero does not mean K16 or a half accumulator.
            p.count = scaled ? (sparse ? 64 : 32) : 16u << size;
            p.a = tensor::qmma_format(ops.value("srcFmtA"));
            p.b = tensor::qmma_format(ops.value("srcFmtB"));
            // GB202 unscaled QMMA reads all six low bits of an E2M1
            // byte like E2M3. Legal PTX puts the nibble at [5:2] and
            // clears [1:0], so both readings agree for those inputs.
            if (!scaled) {
                if (p.a == Format::kFp8E2M1) p.a = Format::kFp8E2M3;
                if (p.b == Format::kFp8E2M1) p.b = Format::kFp8E2M3;
            }
            p.half_output = !scaled && !ops.value("dstfmt");
            break;
        case kOMMA:
            if (ops.value("srcFmtA") || ops.value("srcFmtB"))
                return fail(FaultKind::kUnsupportedInstruction, "unknown E0M3 encoding");
            p.bits = 4;
            p.a = p.b = Format::kMxfp4E2M1;
            p.count = sparse ? 128 : 64;
            p.block = ops.value("scaleVectorSz") ? 32 : 16;
            break;
        case kMXQMMA:
            p.arithmetic = tensor::Arithmetic::kSignedFixed;
            p.signed_a = p.signed_b = true;
            p.bits = 8;
            p.count = 32;
            break;
        default:
            return fail(FaultKind::kInvalidInstruction, "unknown matrix arithmetic");
    }
    if (scaled) {
        p.scaling = ops.value("scalefmt") ? tensor::Scaling::kUE4M3 : tensor::Scaling::kE8M0;
    }
    if (sparse) {
        p.count /= 2;
        if (ops.value("spformat"))
            return fail(FaultKind::kUnsupportedInstruction, "REGOFFSET sparse metadata");
    }
    if (p.count > tensor::Vector{}.size())
        return fail(FaultKind::kIllegalState, "invalid matrix K dimension");
    const unsigned re = ops.value("Re"), rh = ops.value("Rh");
    const unsigned id = ops.value("id", ops.value("sparseId"));
    const unsigned scale_select = ops.u32(ops.find({"URi"}), 0);
    if (scaled) {
        const auto group_mask = p.count / p.block - 1;
        if ((scale_select | (scale_select >> 3)) & group_mask)
            return fail(FaultKind::kIllegalState, "misaligned block scale selection");
    }
    // The indexed form resolves C and D from uniform registers above.
    if (!h && op == kHMMA && p.count == 16 && !sparse && !p.half_output &&
        dense_hmma(warp, ra, rb, rc, rd, p.a, p.negate_a != p.negate_b,
                   sim.options_, sim.fast_stats_))
        return Status::success();
    const Fragment a{warp, ra, rows, p.bits}, b{warp, rb, 8, p.bits};
    std::uint32_t scale_a[16]{}, scale_b[8]{};
    if (scaled) {
        // SP.SF uses a Re pair {metadata, scale A}.
        for (unsigned i = 0; i < rows; ++i)
            scale_a[i] = scale_word(warp, re + sparse, i, scale_select, true);
        for (unsigned j = 0; j < 8; ++j)
            scale_b[j] = scale_word(warp, rh, j, scale_select, false);
    }
    FastMatrix batch(p, sim.options_, sim.fast_stats_);
    batch.prepare(8, p.count * (sparse ? 2 : 1), b);
    tensor::Vector current_a{}, current_b{};
    std::array<unsigned, 64> index{};
    std::uint32_t results[32][4]{};
    for (unsigned row = 0; row < rows; ++row) {
        for (unsigned k = 0; k < p.count; ++k) {
            current_a[k] = a(row, k);
            const unsigned unit = p.bits == 4 ? 2 : 1;
            if (sparse)
                index[k] = sparse_column(warp, re, row, k / unit, p.count / unit, id,
                                         p.bits) * unit + k % unit;
        }
        batch.row(current_a, sparse ? index.data() : nullptr);
        if (batch.store_fragment(row, 8, rc != 255, [&](unsigned lane, unsigned off) {
                return gpr(warp, lane, rc + off);
            }, results, scale_a[row], scale_b)) continue;
        for (unsigned col = 0; col < 8; ++col) {
            const unsigned lane = row % 8 * 4 + col / 2;
            const unsigned reg = row / 8 * 2 + col % 2;
            const unsigned slot = p.half_output ? reg / 2 : reg;
            const unsigned shift = p.half_output && (reg % 2) ? 16 : 0;
            const auto acc = gpr(warp, lane, rc + slot) >> shift;
            std::uint32_t value;
            if (batch.result(col, acc, value, scale_a[row], scale_b[col])) {
                results[lane][slot] |= value << shift;
                continue;
            }
            for (unsigned k = 0; k < p.count; ++k) current_b[k] = b(col, sparse ? index[k] : k);
            const auto d = p.dot(current_a, current_b, acc, scale_a[row], scale_b[col]);
            results[lane][slot] |= d << shift;
        }
    }
    const unsigned n = rows / (p.half_output ? 8 : 4);
    for (unsigned lane = 0; lane < 32; ++lane) {
        for (unsigned reg = 0; reg < n && rd + reg < 255; ++reg)
            warp.threads[lane].gpr[rd + reg] = results[lane][reg];
    }
    return Status::success();
}

Status Interpreter::do_hmma(WarpState& w, std::uint32_t mask,
                            const DecodedInstruction& inst, std::uint64_t pc,
                            std::optional<Fault>* fault) {
    return do_matrix(w, mask, inst, pc, fault);
}

Status Interpreter::do_qmma(WarpState& w, std::uint32_t mask,
                            const DecodedInstruction& inst, std::uint64_t pc,
                            std::optional<Fault>* fault) {
    return do_matrix(w, mask, inst, pc, fault);
}

Status Interpreter::do_omma(WarpState& w, std::uint32_t mask,
                            const DecodedInstruction& inst, std::uint64_t pc,
                            std::optional<Fault>* fault) {
    return do_matrix(w, mask, inst, pc, fault);
}

}  // namespace semu
