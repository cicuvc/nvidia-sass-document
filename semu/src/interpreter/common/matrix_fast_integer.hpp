#pragma once

#include <cstdint>
#include <span>
#include <vector>

#include "../../tensor/matrix_integer.hpp"

namespace semu {

// Exact integer products for fast MMA issues. The B tile is reused by
// every row. Sparse A selects a different pair of B indices on each row.
class FastIntegerMatrix {
public:
    explicit FastIntegerMatrix(const tensor::Product& product) : product_(product) {}

    bool prepare(unsigned columns, unsigned depth, bool simd);
    void column(unsigned column, const tensor::Vector& values);
    bool row(const tensor::Vector& a, const unsigned* indices, unsigned first,
             unsigned width, bool simd);
    std::span<const std::uint32_t> sums() const {
        return std::span(data_).subspan(output_, columns_);
    }
    std::uint32_t result(unsigned column, std::uint32_t acc,
                         std::uint32_t scale_a, std::uint32_t scale_b) const {
        const auto dot = static_cast<std::int32_t>(data_[output_ + column]);
        return tensor::detail::finish_integer(product_, dot, acc, scale_a, scale_b);
    }

private:
    enum class Packing { kPairs, kSparse, kBytes, kBinary };

    const tensor::Product& product_;
    Packing packing_ = Packing::kPairs;
    unsigned columns_ = 0;
    unsigned depth_ = 0;
    unsigned words_ = 0;
    unsigned output_ = 0;
    // K-major B, then one output row and (only for VNNI) a bias row.
    std::vector<std::uint32_t> data_;
};

}  // namespace semu
