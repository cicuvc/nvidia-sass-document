#pragma once

#include <array>
#include <cstdint>

#include <semu/tensor/tensor.hpp>

namespace semu::tensor {

// One row of A or one column of B, in increasing K order. Binary MMAs
// keep 32 products in each slot. Sparse products skip absent pairs.
using Vector = std::array<std::uint32_t, 64>;

enum class Arithmetic { kFloat, kInteger, kBinary, kSignedFixed };
enum class Scaling { kNone, kE8M0, kUE4M3 };

struct Product {
    Arithmetic arithmetic = Arithmetic::kFloat;
    Format a = Format::kF16;
    Format b = Format::kF16;
    unsigned bits = 16;   // 32 for TF32 and packed binary
    unsigned count = 16;  // participating vector entries
    bool signed_a = false;
    bool signed_b = false;
    bool saturate = false;
    bool negate_a = false;
    bool negate_b = false;
    bool half_output = false;
    bool fast = false;
    Scaling scaling = Scaling::kNone;
    unsigned block = 32;

    // Inputs are raw scalar encodings. FP16 accumulators occupy the low
    // half. Each byte of the scale words covers one block of products.
    std::uint32_t dot(const Vector& av, const Vector& bv, std::uint32_t acc,
                      std::uint32_t scale_a = 0, std::uint32_t scale_b = 0) const;
};

// Encoding indices in srcFmtA/B as extracted in the ISA field order.
Format qmma_format(unsigned value);

// PTX matrix descriptors are in units of sixteen bytes. The address of
// one vector element is obtained from its coordinates before swizzling.
struct SharedLayout {
    explicit SharedLayout(std::uint64_t descriptor);
    std::uint32_t address(unsigned row, unsigned byte, bool transposed) const;
    bool valid() const { return width != 0; }

    unsigned base;
    unsigned leading;
    unsigned stride;
    unsigned phase;
    unsigned width;
    unsigned atom;
};

// c[0..3] held by a thread of an m16n8 instruction. The same layout
// repeats in the M and N dimensions for a warpgroup tile.
constexpr unsigned row(unsigned lane, unsigned element) {
    return lane / 4 + (element / 2 % 2) * 8;
}

constexpr unsigned column(unsigned lane, unsigned element) {
    return lane % 4 * 2 + element % 2 + element / 4 * 8;
}

}  // namespace semu::tensor
