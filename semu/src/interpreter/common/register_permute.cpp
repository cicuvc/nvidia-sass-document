#include "integer.hpp"

#include <algorithm>
#include <array>
#include <bit>

namespace semu {
namespace {
using namespace alu;

// These four SM90 instructions operate on registers within a single lane.
// See notes/sm90/instr/{genmetadata,gather,scatter,spmetadata}.md.
Word insert(Word base, Word value, unsigned start, unsigned width) {
    const Word mask = low_mask(width);
    return (base & ~(mask << start)) | ((value & mask) << start);
}

struct GenMetadata {
    unsigned bits, stride, count, start, base, step, infinity;
    bool signed_int, minimum, absolute, sortidx;

    explicit GenMetadata(const Operands& ops) {
        // F16, E8M7, U8, S8, U4, S4, E6M9, in FMT order.
        constexpr unsigned infinities[] = {0x7c00, 0x7f80, 0, 0, 0, 0, 0x7e00};
        const unsigned fmt = ops.value("fmt");
        infinity = infinities[fmt];
        signed_int = fmt == 3 || fmt == 5;
        bits = infinity ? 16 : (fmt < 4 ? 8 : 4);
        stride = 2u << ops.value("idxsize");
        count = 1u << ops.value("num");
        start = stride * (ops.value("mdidx") & ~1u);
        step = ops.value("seq") ? 4 : 0;
        base = 4 * ops.value("vecidx6") * (step ? count : 1);
        const unsigned func = ops.value("func");
        minimum = func & 2;
        absolute = func & 1;
        sortidx = ops.value("sortidx");
    }

    // Ascending integer ranks preserve subnormals and distinguish -0 from +0.
    // NaNs win both extrema, with the opposite tie order to numeric values.
    int rank(Word raw, int index) const {
        int value = static_cast<int>(raw);
        if (infinity) {
            const unsigned mag = raw & 0x7fff;
            if (mag > infinity) return (minimum ? -0x40000 : 0x40000) - index;
            value = static_cast<int>(mag);
            if (!absolute && (raw & 0x8000)) value = -value - 1;
        } else if (signed_int) {
            value = sign_extend(raw, bits);
            // Equal integer magnitudes put -x immediately below +x.
            if (absolute) value = value < 0 ? -2 * value - 1 : 2 * value;
        }
        return 4 * value + index;
    }

    Word operator()(Word a, Word b, Word c, unsigned) const {
        Double data = (Double{b} << 32) | a;
        for (unsigned group = 0; group < count; ++group) {
            std::array<int, 4> ranks;
            for (int i = 0; i < 4; ++i) {
                ranks[i] = rank(static_cast<Word>(data) & low_mask(bits), i);
                data >>= bits;
            }
            std::array<unsigned, 4> order{0, 1, 2, 3};
            std::sort(order.begin(), order.end(),
                      [&](unsigned x, unsigned y) { return ranks[x] < ranks[y]; });
            unsigned x = order[minimum ? 0 : 2], y = order[minimum ? 1 : 3];
            if (!sortidx && x > y) std::swap(x, y);
            const unsigned offset = base + step * group;
            const Word pair = (offset + x) | ((offset + y) << stride);
            c = insert(c, pair, start + group * 2 * stride, 2 * stride);
        }
        return c;
    }
};

struct Gather {
    unsigned bits, stride, count, index_start, src_start, dst_start;

    explicit Gather(const Operands& ops) {
        bits = 16u >> ops.value("datasize");
        stride = 2u << ops.value("idxsize");
        count = 2u << ops.value("num");
        // Even 2G/4G align the metadata start to just one index pair.
        index_start = stride * (ops.value("mdidx") & ~1u);
        const unsigned width = bits * count;
        src_start = width == 8 ? 16 * ops.value("srchalf") : 0;
        dst_start = (8 * ops.value("dstbyte")) & ~(width - 1);
    }

    Word operator()(Word a, Word b, Word c, unsigned) const {
        const Double data = (Double{b} << 32) | a;
        Word out = b;
        for (unsigned i = 0; i < count; ++i) {
            // A pair of indices chooses two of four elements in its group.
            const unsigned select = (c >> (index_start + i * stride)) & 3;
            const unsigned shift = src_start + (4 * (i / 2) + select) * bits;
            out = insert(out, static_cast<Word>(data >> shift), dst_start + i * bits, bits);
        }
        return out;
    }
};

// Each four-index group has two packed output positions. A lone hit uses
// its high bit. A duplicate pair uses its low bit. Distinct hits sort by
// index, irrespective of the order of their source elements.
unsigned sparse_position(unsigned index, unsigned other) {
    const unsigned pair = (index / 4) * 2;
    if (index / 4 != other / 4) return pair + ((index >> 1) & 1);
    if (index == other) return pair + (index & 1);
    return pair + (index > other);
}

// SPMETADATA follows SCATTER.SP's source selection and collision rules.
// It scatters two-bit indices into a field of Rc initialized to (0,3) per group.
template<bool Metadata>
struct Scatter {
    unsigned bits, stride, index_start, lanes, vector, enabled, span, dst_start;
    bool sparse;

    explicit Scatter(const Operands& ops) {
        // U4_H0/H1, U8, U4_B0..B3, U8_H0/H1 in IDXSIZE_scatter order.
        const unsigned format = ops.value("idxsize");
        stride = (format == 2 || format >= 7) ? 8 : 4;
        constexpr unsigned starts[] = {0, 16, 0, 0, 8, 16, 24, 0, 16};
        index_start = starts[format];
        constexpr unsigned group[] = {1, 4, 2};  // THREAD, QUAD, PAIR
        lanes = group[ops.value("mode")];
        bits = 8u << ops.value("elsize");
        vector = ops.value("vecidx");
        enabled = ops.value("mask");
        sparse = Metadata || ops.value("sparse");
        span = (32 / bits) * (sparse ? 2 : 1);
        dst_start = Metadata ? span * ops.value("destidx") : 0;
    }

    Word operator()(Word a, Word b, Word c, unsigned lane) const {
        if constexpr (Metadata) c = insert(c, 0xcc, dst_start, span);
        const unsigned base = (vector * lanes + lane % lanes) * span;
        auto relative = [&](unsigned src) {
            const unsigned index = (b >> (index_start + src * stride)) & low_mask(stride);
            return index - base;  // unsigned underflow also misses the window
        };
        // Write high source positions first so the lowest enabled source
        // wins a collision. SP permits at most one other enabled source.
        for (unsigned left = enabled; left;) {
            const unsigned src = std::bit_width(left) - 1;
            left ^= 1u << src;
            const unsigned index = relative(src);
            if (index >= span) continue;
            unsigned position = index;
            if (sparse) {
                const unsigned rest = enabled ^ (1u << src);
                const unsigned other = rest ? relative(std::countr_zero(rest)) : span;
                position = sparse_position(index, other);
            }
            if constexpr (Metadata)
                c = insert(c, index, dst_start + 2 * position, 2);
            else
                c = insert(c, a >> (src * bits), position * bits, bits);
        }
        return c;
    }
};
}  // namespace

Status execute_register_permute(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                                MemoryService& memory) {
    Operands ops(inst, w, memory);
    const auto d = ops.find({"Rd"});
    const auto a = ops.find({"Ra"});
    const auto b = ops.find({"Rb"});
    const auto c = ops.find({"Rc"});
    auto run = [&](auto op) {
        for (; mask; mask &= mask - 1) {
            const unsigned lane = std::countr_zero(mask);
            ops.write(d, lane, op(ops.u32(a, lane), ops.u32(b, lane), ops.u32(c, lane), lane));
        }
    };
    switch (inst.mnemonic) {
        case isa::Mnemonic::kGATHER: run(Gather(ops)); break;
        case isa::Mnemonic::kGENMETADATA: run(GenMetadata(ops)); break;
        case isa::Mnemonic::kSCATTER: run(Scatter<false>(ops)); break;
        case isa::Mnemonic::kSPMETADATA: run(Scatter<true>(ops)); break;
        default: return Status::failure(Error::invalid_argument("unknown register permutation"));
    }
    return Status::success();
}

}  // namespace semu
