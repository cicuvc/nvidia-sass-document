// Blackwell tcgen05 matrix multiplication. The idesc controls arithmetic
// and shape, the gdescs control only SMEM layout. The issuing warp may
// have a single elected lane (a U-path instruction executes once).
#include "matrix.hpp"
#include "matrix_fast.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <span>

#include <semu/exec/mechanism.hpp>
#include <semu/fp/fp.hpp>

namespace semu {
namespace {

using enum isa::Mnemonic;
using tensor::Format;

struct Umma {
    unsigned m, n, ctas;
    bool sparse, ws, tmem_a, transpose_a, transpose_b, scaled;
    unsigned selector, scale_d, scale_a_id, scale_b_id;
    unsigned column_shift = 0;
    std::array<bool, 256> zero{};
    tensor::Product product;

    unsigned rows() const { return m / ctas; }
    unsigned part_n() const { return n / ctas; }
    unsigned partitions() const {
        return ws || (ctas == 2 && !sparse) ? 128 / rows() : 1;
    }
    // PTX layouts: M64 AS uses 16 rows in each 32-row chunk. M32 and
    // M64 WS distribute N across chunks, as does M128 2CTA dense.
    unsigned physical_row(unsigned row, unsigned part) const {
        if (rows() == 64 && partitions() == 1) return row / 16 * 32 + row % 16;
        return row + part * rows();
    }
    bool valid_origin(unsigned address) const {
        const auto row = address >> 16;
        return row == 0 || (row == 16 && rows() == 64 && partitions() == 1);
    }
    static bool disabled(const WarpState& warp, unsigned base, unsigned row) {
        return (MatrixExecutor::ur(warp, base + row / 32) >> (row % 32)) & 1;
    }
    // Addresses are validated by the caller. M64 AS has noncontiguous
    // physical rows, and disabled D rows leave both C and D untouched.
    std::vector<std::uint32_t> addresses(unsigned origin, unsigned width,
                                         unsigned parts, const WarpState& warp,
                                         unsigned disable = 255) const {
        std::vector<std::uint32_t> words;
        words.reserve(parts * rows() * width);
        for (unsigned p = 0; p < parts; ++p)
            for (unsigned i = 0; i < rows(); ++i) {
                const auto base = origin + (physical_row(i, p) << 16);
                if (disabled(warp, disable, base >> 16)) continue;
                for (unsigned j = 0; j < width; ++j) words.push_back(base + j);
            }
        return words;
    }
    // PTX ISA §9.7.18.4.3 examples 2–4. A one bit skips a column
    // (substitute zero), a zero bit consumes B. Each group of 32
    // datapath lanes has its own phase when M is 32 or 64.
    bool decode_mask(std::uint64_t desc) {
        column_shift = desc >> 56 & 63;
        if (column_shift > (m == 32 ? 16 : 32)) return false;
        if (!(desc >> 39 & 1)) return true;
        const unsigned skip = (desc >> 40 & 255) + 1;
        const unsigned use = (desc >> 48 & 255) + 1;
        const unsigned width = n / partitions();
        for (unsigned i = 0; i < n; ++i) {
            const unsigned part = i / width;
            const unsigned start = desc >> (8 * part) & 255;
            const bool first_skip = desc >> (32 + part) & 1;
            const unsigned pos = (i % width + start) % (use + skip);
            zero[i] = first_skip ? pos < skip : pos >= use;
        }
        return true;
    }
};

std::optional<Umma> decode_umma(const Operands& ops, isa::Mnemonic op) {
    const unsigned d = ops.u32(ops.find({"URh"}), 0);
    Umma s{};
    s.ctas = 1 + unsigned(ops.value("cluster_sz"));
    s.sparse = d & 4;
    s.ws = ops.value("ws");
    s.tmem_a = ops.find({"tmemA"});
    s.scaled = ops.find({"tmemI"});
    s.transpose_a = d & (1u << 15);
    s.transpose_b = d & (1u << 16);
    s.scale_a_id = d >> 29 & 3;
    s.scale_b_id = d >> 4 & 3;
    s.scale_d = ops.value("scaleU4");
    s.selector = d & 3;
    s.n = (d >> 17 & 63) * 8;
    s.m = s.scaled ? (d >> 27 & 3) * 128 : (d >> 24 & 31) * 16;
    if (s.ctas > 2 || s.n == 0 || s.n > 256 || s.n % (8 * s.ctas)) return std::nullopt;
    const auto rows = s.rows();
    if (s.m != rows * s.ctas || !(rows == 128 || rows == 64 || (s.ws && rows == 32)))
        return std::nullopt;
    if (s.ws && (s.ctas != 1 || !s.decode_mask(ops.u64(ops.find({"URi"}), 0))))
        return std::nullopt;

    auto& p = s.product;
    p.half_output = !s.scaled && ((d >> 4 & 3) == 0);
    p.negate_a = d & (1u << 13);
    p.negate_b = d & (1u << 14);
    if (s.scaled)
        p.scaling = (d >> 23 & 1) ? tensor::Scaling::kE8M0 : tensor::Scaling::kUE4M3;
    const unsigned af = d >> 7 & 7, bf = d >> 10 & 7;
    switch (op) {
        case kUTCHMMA: {
            constexpr Format types[] = {Format::kF16, Format::kBf16, Format::kTf32};
            if (af > 2 || bf > 2 || (af == 2) != (bf == 2)) return std::nullopt;
            p.a = types[af];
            p.b = types[bf];
            p.bits = af == 2 ? 32 : 16;
            break;
        }
        case kUTCIMMA:
            if (af > 1 || bf > 1) return std::nullopt;
            p.arithmetic = tensor::Arithmetic::kInteger;
            p.bits = 8;
            p.half_output = false;
            p.signed_a = af;
            p.signed_b = bf;
            p.saturate = d & 8;
            break;
        case kUTCQMMA:
            if (af > 5 || bf > 5) return std::nullopt;
            p.bits = 8;
            // PTX idesc assigns E2M3 before E3M2, unlike warp QMMA.
            p.a = tensor::qmma_format(af == 3 || af == 4 ? 7 - af : af);
            p.b = tensor::qmma_format(bf == 3 || bf == 4 ? 7 - bf : bf);
            break;
        case kUTCMXQMMA:
            p.arithmetic = tensor::Arithmetic::kSignedFixed;
            p.signed_a = p.signed_b = true;
            p.bits = 8;
            break;
        case kUTCOMMA:
            p.bits = 4;
            p.block = ops.value("scale_vector_sz") ? 32 : 16;
            p.a = p.b = Format::kMxfp4E2M1;
            break;
        default: return std::nullopt;
    }
    p.count = 256 / p.bits;  // stored K, sparse B has twice this extent
    if (s.sparse && s.selector >= (p.bits <= 8 ? 1u : 2u)) return std::nullopt;
    return s;
}

unsigned sparse_index(const Umma& s, const MatrixTile& meta, unsigned row, unsigned k) {
    const bool tf32 = s.product.bits == 32;
    const auto pair = s.product.bits == 4 ? 2u : 1u;
    const auto entry = k / pair;
    const auto bit = entry * (tf32 ? 4u : 2u);
    const auto selected = (meta(row, bit / 32) >> (bit % 32)) & 3;
    if (tf32) return k * 2 + (selected == 2);
    return (entry / 2 * 4 + selected) * pair + k % pair;
}

std::uint32_t scale_input(std::uint32_t value, const Umma& s) {
    if (!s.scale_d) return value;
    const bool half = s.product.half_output;
    if (half) value = fp::f16_to_f32(value);
    const auto scaled = fp::fmul_scaled(value, 0x3f800000, fp::Rnd::kRn, false, false,
                                         -static_cast<int>(s.scale_d));
    return half ? fp::f32_to_f16(scaled, fp::Rnd::kRn, false) : scaled;
}

// B200 scale tags: both scales come from the output CTA and the 32-row
// partition containing D. The four copies of a logical scale vector
// can differ, particularly across the N halves of M128 dense pairs.
template <unsigned Width>
struct ScaleTile {
    std::array<std::array<std::uint32_t, Width>, 4> words;
    bool partitioned = false;

    const auto& for_row(unsigned row) const { return words[partitioned ? row / 32 : 0]; }
};

struct Inputs {
    MatrixTile a, b, metadata;
    ScaleTile<128> scale_a;
    ScaleTile<256> scale_b;
    TensorMemory* memory = nullptr;
    MatrixState* storage = nullptr;
};

// Each row holds words for logical entries r, r+32, r+64, ... .
// The alternative A layout uses all 128 lanes with one word per row.
template <unsigned Width>
Status scales(MatrixExecutor& exec, ScaleTile<Width>& out, unsigned count, TensorMemory& mem,
              unsigned address, unsigned id, bool full) {
    const unsigned row = address >> 16, col = address & 0xffff;
    const unsigned height = full ? 128 : 32;
    if (count > Width || row + height > TensorMemory::kRows ||
        col + (count + height - 1) / height > TensorMemory::kColumns)
        return exec.fail(FaultKind::kIllegalMemoryAccess, "TMEM scales out of range");
    // PTX §9.7.18.10.7 uses four partitions at row zero. Keep the
    // single-block fallback for an explicitly offset scale origin.
    out.partitioned = !row && !full;
    const unsigned copies = out.partitioned ? 4 : 1;
    if (exec.tracking_tmem()) {
        std::vector<std::uint32_t> addresses(count * copies);
        for (unsigned part = 0; part < copies; ++part) {
            for (unsigned i = 0; i < count; ++i) {
                const unsigned lane = part * height + i % height;
                addresses[part * count + i] = address + (lane << 16) + i / height;
            }
        }
        auto st = exec.tmem_check(TmemAccess::kScale, addresses);
        if (st.failed()) return st;
    }
    for (unsigned part = 0; part < copies; ++part)
        for (unsigned i = 0; i < count; ++i)
            out.words[part][i] = mem(row + part * height + i % height, col + i / height) >> (8 * id);
    return Status::success();
}

Status metadata(MatrixExecutor& exec, MatrixTile& dst, TensorMemory& mem, const Umma& s,
                unsigned address) {
    const auto row = address >> 16, col = address & 0xffff;
    const unsigned n = s.product.bits <= 8 ? 2 : 1;
    const auto start = col + n * s.selector;
    if (!s.valid_origin(address) || start + n > TensorMemory::kColumns)
        return exec.fail(FaultKind::kIllegalMemoryAccess, "TMEM metadata out of range");
    if (exec.tracking_tmem()) {
        auto st = exec.tmem_check(TmemAccess::kInput,
            s.addresses(address + n * s.selector, n, 1, exec.warp));
        if (st.failed()) return st;
    }
    dst.resize(s.rows(), n);
    // PTX ISA §9.7.18.10.9.4, figures 287–292. FP16 and TF32 interleave
    // two logical rows in each TMEM word. Physical row r stores K-low
    // and physical row r+8 K-high. For FP8, INT8 and FP4 the metadata
    // instead occupies two complete columns per logical row.
    for (unsigned i = 0; i < s.rows(); ++i) {
        const unsigned r = row + s.physical_row(i, 0);
        if (n == 1) {
            const auto shift = (i / 8 % 2) * 16;
            const auto low = mem(r & ~8u, start) >> shift;
            const auto high = mem(r | 8u, start) >> shift;
            dst(i, 0) = (low & 0xffff) | (high << 16);
        } else {
            dst(i, 0) = mem(r, start);
            dst(i, 1) = mem(r, start + 1);
        }
    }
    return Status::success();
}

Status tensor_a(MatrixExecutor& exec, MatrixTile& dst, TensorMemory& mem, const Umma& s,
                unsigned address) {
    const unsigned row = address >> 16, col = address & 0xffff;
    if (!s.valid_origin(address) || col + 8 > TensorMemory::kColumns)
        return exec.fail(FaultKind::kIllegalMemoryAccess, "TMEM A out of range");
    if (exec.tracking_tmem()) {
        auto st = exec.tmem_check(TmemAccess::kInput,
            s.addresses(address, 8, s.partitions(), exec.warp));
        if (st.failed()) return st;
    }
    const auto bits = s.product.bits, packed = 32 / bits;
    dst.resize(s.rows() * s.partitions(), s.product.count);
    for (unsigned part = 0; part < s.partitions(); ++part) {
        for (unsigned i = 0; i < s.rows(); ++i) {
            const auto r = row + s.physical_row(i, part);
            for (unsigned k = 0; k < s.product.count; ++k) {
                const auto word = mem(r, col + k / packed);
                dst(i + part * s.rows(), k) = (word >> (k % packed * bits)) &
                                              (0xffffffffu >> (32 - bits));
            }
        }
    }
    return Status::success();
}

void multiply(const Umma& s, const Inputs* inputs, unsigned cta,
              unsigned destination, bool accumulate, const WarpState& warp,
              unsigned disable, FastMatrix& batch) {
    const auto& src = inputs[cta];
    const auto& p = s.product;
    const auto width = s.n / s.partitions();
    auto& memory = *src.memory;
    tensor::Vector a{}, b{};
    std::array<unsigned, 64> index{};
    for (unsigned part = 0; part < s.partitions(); ++part) {
        for (unsigned i = 0; i < s.rows(); ++i) {
            const auto row = (destination >> 16) + s.physical_row(i, part);
            if (s.disabled(warp, disable + cta * 4, row)) continue;
            for (unsigned k = 0; k < p.count; ++k) {
                a[k] = src.a(s.tmem_a ? i + part * s.rows() : i, k);
                if (s.sparse) index[k] = sparse_index(s, src.metadata, i, k);
            }
            batch.row(a, s.sparse ? index.data() : nullptr, part * width, width);
            auto* dst = &memory(row, destination & 0xffff);
            const auto sa = s.scaled ? src.scale_a.for_row(row)[i] : 0;
            std::span<const std::uint32_t> scales_b;
            if (s.scaled) scales_b = std::span(src.scale_b.for_row(row)).first(width);
            if ((!accumulate || !s.scale_d) &&
                batch.store_row({dst, width}, accumulate, sa, scales_b))
                continue;
            for (unsigned j = 0; j < width; ++j) {
                const auto n = part * width + j;
                auto& d = dst[j];
                const auto acc = accumulate ? scale_input(d, s) : 0;
                const auto& peer = inputs[n / s.part_n()];
                const auto r = n % s.part_n();
                const auto sb = s.scaled ? scales_b[j] : 0;
                if (batch.result(n, acc, d, sa, sb)) continue;
                if (s.zero[n])
                    b.fill(0);
                else
                    for (unsigned k = 0; k < p.count; ++k)
                        b[k] = peer.b(r + s.column_shift, s.sparse ? index[k] : k);
                d = p.dot(a, b, acc, sa, sb);
            }
        }
    }
}

}  // namespace

Status MatrixExecutor::umma() {
    const auto decoded = decode_umma(ops, inst.mnemonic);
    if (!decoded) return fail(FaultKind::kIllegalState, "invalid instruction descriptor");
    const auto& s = *decoded;
    const auto destination = ops.u32(ops.find({"URc"}), 0);
    if (!s.valid_origin(destination))
        return fail(FaultKind::kAlignmentFault, "invalid TMEM output row");
    if ((destination & 0xffff) + s.n / s.partitions() > TensorMemory::kColumns)
        return fail(FaultKind::kIllegalMemoryAccess, "TMEM output out of range");

    const auto a_source = ops.u64(ops.find({"URa"}), 0);
    const auto b_source = ops.u64(ops.find({"URb"}), 0);
    const auto a_address = static_cast<std::uint32_t>(a_source);
    // A retained collector bypasses tensor_a(). ASHIFT still touches
    // memory even on a reuse hit, so validate its own destination.
    const bool shift_a = s.tmem_a && ops.value("ashift");
    if (shift_a && (!s.valid_origin(a_address) ||
                    (a_address & 0xffff) + 8 > TensorMemory::kColumns))
        return fail(FaultKind::kIllegalMemoryAccess, "TMEM A shift out of range");
    const auto e_address = ops.u32(ops.find({"URe"}), 0);
    if ((s.sparse && (e_address >> 16) != (destination >> 16)) ||
        (s.tmem_a && (a_address >> 16) != (destination >> 16)))
        return fail(FaultKind::kAlignmentFault, "mismatched TMEM input and output rows");
    const auto i_reg = static_cast<unsigned>(ops.value("URi", 255));
    const auto scale_full = (ops.u32(ops.find({"URh"}), 0) >> 26) & 1;
    const unsigned buffer = ops.value("buffer");
    const auto slot = MatrixState::collector(warp.warp_id,
        s.ws ? buffer : MatrixState::kActivation);
    Inputs input[2];
    const bool accumulate = ops.pred(ops.find({"UPp"}), 0);
    const unsigned disable = s.scaled || s.ws ? 255 : i_reg;
    auto gather = [&](MatrixExecutor& exec, unsigned owner) -> Status {
        auto& in = input[owner];
        auto& storage = exec.state();
        auto& memory = storage.memory();
        in.storage = &storage;
        in.memory = &memory;
        if (s.sparse) {
            auto st = metadata(exec, in.metadata, memory, s, e_address);
            if (st.failed()) return st;
        }
        if (s.scaled) {
            auto st = scales(exec, in.scale_a, s.rows(), memory,
                             ur(warp, i_reg), s.scale_a_id, scale_full);
            if (st.failed()) return st;
            // B is sharded between CTAs. Its local scale vector instead
            // covers all physical D columns, N/2 for M128 pairs and N for M256.
            st = scales(exec, in.scale_b, s.n / s.partitions(), memory,
                        ur(warp, i_reg + 1), s.scale_b_id, false);
            if (st.failed()) return st;
        }

        for (bool a : {true, false}) {
            auto& tile = a ? in.a : in.b;
            const bool reuse = (s.ws != a) && ops.value(a ? "reuse_a" : "reuse_b");
            const auto mn = a ? s.rows() : s.part_n() + s.column_shift;
            const auto count = s.product.count * (!a && s.sparse ? 2u : 1u);
            const auto rows = mn * (a && s.tmem_a ? s.partitions() : 1u);
            const auto saved = storage.collectors.find(slot);
            if (reuse && saved != storage.collectors.end() && saved->second.count == count &&
                saved->second.elements.size() == rows * count) {
                tile = saved->second;
            } else if (a && s.tmem_a) {
                auto st = tensor_a(exec, tile, memory, s, a_address);
                if (st.failed()) return st;
            } else {
                const tensor::SharedLayout layout(a ? a_source : b_source);
                // F8F6F4 uses padded 16-element shared-memory chunks.
                // FP6 consumes 12 bytes, FP4 consumes 8, each expanded
                // into sixteen byte-sized containers on load.
                const auto type = a ? s.product.a : s.product.b;
                const unsigned stored = type == Format::kFp8E2M1 ? 4 :
                    type == Format::kFp8E2M3 || type == Format::kFp8E3M2 ? 6 :
                    s.product.bits;
                auto st = exec.load_tile(tile, layout, mn, count, s.product.bits,
                                         a ? s.transpose_a : s.transpose_b, stored);
                if (st.failed()) return st;
            }
        }
        if (exec.tracking_tmem()) {
            const auto output = s.addresses(destination, s.n / s.partitions(),
                                            s.partitions(), warp, disable + 4 * owner);
            if (accumulate) {
                auto st = exec.tmem_check(TmemAccess::kAccumulator, output);
                if (st.failed()) return st;
            }
            auto st = exec.tmem_check(TmemAccess::kResult, output);
            if (st.failed()) return st;
            if (shift_a)
                return exec.tmem_region(TmemAccess::kShift, 0, a_address & 0xffff,
                                        TensorMemory::kRows, 8);
        }
        return Status::success();
    };

    unsigned rank = 0;
    if (s.ctas == 2) {
        auto* peer = peer_cta();
        if (!peer || unsigned(warp.warp_id) >= peer->warps.size())
            return fail(FaultKind::kIllegalState, "missing cluster peer");
        rank = sim.cluster_topology_->cta_rank(warp.cta_id) & 1;
        MatrixExecutor remote(*this, *peer);
        auto st = gather(remote, rank ^ 1);
        if (st.failed()) return st;
    }
    auto st = gather(*this, rank);
    if (st.failed()) return st;
    FastMatrix batch(s.product, sim.options_, sim.fast_stats_);
    const auto depth = s.product.count * (s.sparse ? 2 : 1);
    if (s.ctas == 1 && !s.ws) {
        // Only WS can shift or zero columns. Other single-CTA B tiles
        // already contain the exact columns and order the product needs.
        batch.prepare(s.n, depth, input[0].b);
    } else {
        batch.prepare(s.n, depth, [&](unsigned n, unsigned k) {
            return s.zero[n] ? 0 : input[n / s.part_n()].b(n % s.part_n() + s.column_shift, k);
        });
    }
    for (unsigned i = 0; i < s.ctas; ++i) {
        multiply(s, input, i, destination, accumulate, warp, disable, batch);
        if (shift_a) input[i].memory->shift(a_address & 0xffff);
        // Commit retained tiles only after both CTAs have validated
        // their inputs. On B200 a WS discard preserves other B IDs,
        // while an intervening AS operation invalidates all four.
        auto& saved = input[i].storage->collectors;
        if (!s.ws && !saved.empty()) {
            for (unsigned b = 0; b < 4; ++b)
                saved.erase(MatrixState::collector(warp.warp_id, b));
        }
        if (ops.value(s.ws ? "keep_b" : "keep_a"))
            saved[slot] = std::move(s.ws ? input[i].b : input[i].a);
        else
            saved.erase(slot);
    }
    return Status::success();
}

}  // namespace semu
