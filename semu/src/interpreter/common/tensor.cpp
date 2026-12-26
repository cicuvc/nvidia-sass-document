// Warp MMAs. Gather A/B by their packed fragment coordinates, then commit
// D as a group. A, B and C may all alias D in real compiler output.
#include "matrix.hpp"

#include <array>
#include <bit>
#include <cmath>

#include <semu/fp/fp.hpp>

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
        const auto packed = 32 / bits;
        const auto word = k / packed;
        const auto lane = (row % 8) * 4 + word % 4;
        const auto reg = base + word / 4 * (rows / 8) + row / 8;
        const auto value = MatrixExecutor::gpr(warp, lane, reg);
        return (value >> ((k % packed) * bits)) & (0xffffffffu >> (32 - bits));
    }
};

std::uint64_t pair(const WarpState& w, unsigned lane, unsigned reg) {
    return MatrixExecutor::gpr(w, lane, reg) |
           (std::uint64_t{MatrixExecutor::gpr(w, lane, reg + 1)} << 32);
}

void dmma(WarpState& warp, unsigned rd, unsigned ra, unsigned rb, unsigned rc,
          unsigned size, fp::Rnd rounding, bool fast) {
    const unsigned halves = size == 0 ? 1 : 2;
    const unsigned count = size == 0 ? 4 : 2u << size;
    std::uint64_t results[32][4]{};
    for (unsigned lane = 0; lane < 32; ++lane) {
        for (unsigned j = 0; j < halves * 2; ++j) {
            auto d = pair(warp, lane, rc + j * 2);
            for (unsigned k = 0; k < count; ++k) {
                const auto a = pair(warp, lane / 4 * 4 + k % 4,
                                    ra + 2 * (k / 4 * halves + j / 2));
                const auto b = pair(warp, tensor::column(lane, j) * 4 + k % 4,
                                    rb + 2 * (k / 4));
                if (fast) {
                    d = std::bit_cast<std::uint64_t>(
                        std::fma(std::bit_cast<double>(a), std::bit_cast<double>(b),
                                 std::bit_cast<double>(d)));
                } else {
                    d = fp::fma64(a, b, d, rounding, false);
                }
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

// TID metadata is distributed by groups of four lanes. Every selected
// 32-bit word describes two rows of 16 columns (or 8 for TF32). The TF32
// selectors encode one retained value out of each pair, all others 2:4.
unsigned MatrixExecutor::sparse_column(const WarpState& w, unsigned re, unsigned row,
                                       unsigned k, unsigned count, unsigned id, bool tf32) {
    const unsigned half = tf32 ? 4 : 8;
    const unsigned words = count / half;
    const unsigned lane = row % 8 * 4 + ((id * words + k / half) % 4);
    const auto meta = MatrixExecutor::gpr(w, lane, re);
    const auto offset = (row / 8) * 16 + (k % half) * (tf32 ? 4 : 2);
    const auto selected = (meta >> offset) & 3;
    if (tf32) return k * 2 + (selected == 2);
    return k / 2 * 4 + selected;
}

namespace {

std::uint32_t scale_word(const WarpState& w, unsigned base, unsigned row,
                         unsigned selector, unsigned count) {
    // In a lane quad the two A half-rows use different scaling-factor
    // threads. B has only one row group. URi also selects a byte within
    // the 32-bit scale operand for the single-block case.
    const unsigned lane = (row % 8) * 4 + ((row / 8 + (selector >> 2)) % 4);
    const auto word = MatrixExecutor::gpr(w, lane, base);
    return word >> (8 * (selector & (4 - count)));
}

}  // namespace

Status MatrixExecutor::warp_mma() {
    if (mask != 0xffffffffu)
        return fail(FaultKind::kIllegalState, "matrix multiply requires a complete warp");
    const auto op = inst.mnemonic;
    const unsigned size = ops.value("size");
    const unsigned ra = ops.value("Ra"), rb = ops.value("Rb");
    unsigned rd = ops.value("Rd", 255), rc = ops.value("Rc", 255);
    if (ops.find({"indexURd"})) {
        rd = ops.u32(ops.find({"URd"}), 0) & 255;
        rc = ops.u32(ops.find({"URc"}), 0) & 255;
    }
    if (!ops.pred(ops.find({"UPp"}), 0)) rc = 255;
    const bool fast = sim.options_.mode == ExecutionMode::kFast;
    if (op == kDMMA) {
        dmma(warp, rd, ra, rb, rc, size, static_cast<fp::Rnd>(ops.value("rnd")), fast);
        return Status::success();
    }

    Product p;
    p.fast = fast;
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
            p.count = 16u << size;
            p.a = tensor::qmma_format(ops.value("srcFmtA"));
            p.b = tensor::qmma_format(ops.value("srcFmtB"));
            p.half_output = !ops.value("dstfmt");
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
    const unsigned re = ops.value("Re"), rh = ops.value("Rh");
    const unsigned id = ops.value("id", ops.value("sparseId"));
    const unsigned scale_select = ops.u32(ops.find({"URi"}), 0);
    const Fragment a{warp, ra, rows, p.bits}, b{warp, rb, 8, p.bits};
    tensor::Vector current_a{}, current_b{};
    std::uint32_t results[32][4]{};
    for (unsigned row = 0; row < rows; ++row) {
        for (unsigned k = 0; k < p.count; ++k) current_a[k] = a(row, k);
        for (unsigned col = 0; col < 8; ++col) {
            const unsigned lane = row % 8 * 4 + col / 2;
            const unsigned reg = row / 8 * 2 + col % 2;
            const unsigned slot = p.half_output ? reg / 2 : reg;
            const unsigned shift = p.half_output && (reg % 2) ? 16 : 0;
            const auto acc = gpr(warp, lane, rc + slot) >> shift;
            for (unsigned k = 0; k < p.count; ++k) {
                const unsigned pos = sparse ? sparse_column(warp, re, row, k,
                                                    p.count, id, p.bits == 32) : k;
                current_b[k] = b(col, pos);
            }
            std::uint32_t sa = 0, sb = 0;
            if (scaled) {
                sa = scale_word(warp, re, row, scale_select, p.count / p.block);
                sb = scale_word(warp, rh, col, scale_select >> 16, p.count / p.block);
            }
            const auto d = p.dot(current_a, current_b, acc, sa, sb);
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
