#include "integer.hpp"

#include <bit>

namespace semu {
namespace {
using namespace alu;

// SM90 GATHER and SCATTER are lane-local register operations. The selectors
// and sparse tie cases are measured in notes/sm90/instr/{gather,scatter}.md.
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
            const Word value = static_cast<Word>(data >> shift) & low_mask(bits);
            const unsigned dst = dst_start + i * bits;
            out = (out & ~(low_mask(bits) << dst)) | (value << dst);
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

struct Scatter {
    unsigned bits, stride, index_start, lanes, vector, enabled, span;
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
        sparse = ops.value("sparse");
        span = (32 / bits) * (sparse ? 2 : 1);
    }

    Word operator()(Word a, Word b, Word c, unsigned lane) const {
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
            const Word value = (a >> (src * bits)) & low_mask(bits);
            const unsigned dst = position * bits;
            c = (c & ~(low_mask(bits) << dst)) | (value << dst);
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
    if (inst.mnemonic == isa::Mnemonic::kGATHER) run(Gather(ops));
    else run(Scatter(ops));
    return Status::success();
}

}  // namespace semu
