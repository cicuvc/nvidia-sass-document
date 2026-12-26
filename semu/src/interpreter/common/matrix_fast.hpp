#pragma once

#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <vector>

#include <semu/exec/execution.hpp>
#include <semu/tensor/matrix.hpp>

#include "matrix_fast_integer.hpp"

namespace semu {

// Per-issue fast matrix path. The existing instruction handlers still
// gather fragments, resolve sparse indices and commit registers or TMEM.
// prepare() widens B once in K-major order so eight adjacent outputs share
// a SIMD operation. A is widened once per logical row.
class FastMatrix {
public:
    FastMatrix(const tensor::Product& product, const RunOptions& options,
               FastExecutionStats& stats);

    template<class ReadB>
    void prepare(unsigned columns, unsigned depth, const ReadB& read) {
        end_ = 0;
        if (!enabled_) return;
        if (!columns || columns > kColumns || !depth || depth > 2 * kDepth) {
            enabled_ = false;
            return;
        }
        columns_ = columns;
        depth_ = depth;
        if (integer_) {
            enabled_ = integer_->prepare(columns, depth, simd_);
            if (!enabled_) return;
            tensor::Vector b;
            for (unsigned col = 0; col < columns; ++col) {
                for (unsigned k = 0; k < depth; ++k) b[k] = read(col, k);
                integer_->column(col, b);
            }
            return;
        }
        // Keep the per-group accumulators immediately after the B tile.
        tile_.resize(columns * (depth + groups_));
        for (unsigned col = 0; col < columns; ++col) {
            bool valid = true;
            for (unsigned k = 0; k < depth; ++k) {
                auto& value = tile_[k * columns + col];
                if (!convert(read(col, k), product_.b, lookup_b_, value)) valid = false;
            }
            valid_b_[col] = valid;
        }
    }

    // Optional K indices select the B elements present in sparse A. WS
    // layouts may consume only part of the output columns in one row.
    void row(const tensor::Vector& a, const unsigned* indices = nullptr,
             unsigned first = 0, unsigned width = 0);

    // TMEM holds a contiguous output row. A failed store leaves all
    // outputs untouched for per-element handling by result().
    bool store_row(std::span<std::uint32_t> output, bool accumulate);

    // False asks the caller to compute this element with Product::dot.
    bool result(unsigned column, std::uint32_t acc, std::uint32_t& value,
                std::uint32_t scale_a = 0, std::uint32_t scale_b = 0);

private:
    static constexpr unsigned kColumns = 256;
    static constexpr unsigned kDepth = 64;

    struct Lookup;
    static const Lookup* byte_lookup(tensor::Format format);

    const tensor::Product& product_;
    FastExecutionStats* stats_;
    const Lookup* lookup_a_ = nullptr;
    const Lookup* lookup_b_ = nullptr;
    bool enabled_;
    bool checked_;
    bool simd_;
    bool vectorized_ = false;
    bool counted_ = false;
    unsigned first_ = 0;
    unsigned end_ = 0;
    unsigned columns_ = 0;
    unsigned depth_ = 0;
    unsigned groups_ = 1;
    std::optional<FastIntegerMatrix> integer_;
    std::vector<float> tile_;
    std::array<bool, kColumns> valid_b_;

    float* sums(unsigned group) { return tile_.data() + (depth_ + group) * columns_; }
    bool scaled_sum(unsigned column, std::uint32_t sa, std::uint32_t sb, float& sum);

    void count_vector_issue();
    bool convert(std::uint32_t bits, tensor::Format format, const Lookup* table,
                 float& value) const;
};

}  // namespace semu
