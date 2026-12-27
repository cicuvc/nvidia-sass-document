#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <vector>

#include <semu/exec/execution.hpp>
#include <semu/tensor/matrix.hpp>

#include "matrix_fast_integer.hpp"

namespace semu {

struct WarpState;

namespace matrix_detail {
// Checked wide operands are zero or have exponents in [-63, 60].
inline constexpr std::uint32_t kWideMin = 0x20000000u;
inline constexpr std::uint32_t kWideEnd = 0x5e000000u;
}  // namespace matrix_detail

// False leaves both the register file and execution statistics intact.
bool dense_hmma(WarpState& warp, unsigned ra, unsigned rb, unsigned rc, unsigned rd,
                tensor::Format format, bool subtract, const RunOptions& options,
                FastExecutionStats& stats);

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
        if (!checked_) {
            // Widen one contiguous vector of columns at a time. The same
            // converter can then process a contiguous row of A below.
            std::array<std::uint32_t, kColumns> row;
            for (unsigned k = 0; k < depth; ++k) {
                for (unsigned col = 0; col < columns; ++col) row[col] = read(col, k);
                widen(row.data(), tile_.data() + k * columns, columns, product_.b, lookup_b_);
            }
            std::fill_n(valid_b_.begin(), columns, true);
            return;
        }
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
    // outputs untouched for per-element handling by result(). For a
    // scaled row, supply one B scale word for each output column.
    bool store_row(std::span<std::uint32_t> output, bool accumulate,
                   std::uint32_t scale_a = 0, std::span<const std::uint32_t> scale_b = {});

    // Warp and warpgroup outputs share the same 16x8 fragment pattern.
    // Gather C into consecutive columns, then scatter to the temporary
    // result registers. The caller commits only after all inputs were read.
    template<std::size_t Words, class Read>
    bool store_fragment(unsigned row, unsigned columns, bool accumulate, Read read,
                        std::uint32_t (&result)[32][Words], std::uint32_t scale_a = 0,
                        std::span<const std::uint32_t> scale_b = {}) {
        if (row >= 16 || columns % 8 || columns > 2 * Words ||
            !can_store(columns, accumulate))
            return false;
        std::array<std::uint32_t, 2 * Words> values;
        const auto visit = [&](auto pair) {
            for (unsigned col = 0; col < columns; col += 8) {
                const auto reg = col / 8 * 4 + row / 8 * 2;
                for (unsigned p = 0; p < 4; ++p)
                    pair(row % 8 * 4 + p, reg, col + 2 * p);
            }
        };
        if (accumulate) visit([&](unsigned lane, unsigned reg, unsigned col) {
            values[col] = read(lane, reg);
            values[col + 1] = read(lane, reg + 1);
        });
        if (!write_row({values.data(), columns}, accumulate, scale_a, scale_b)) return false;
        visit([&](unsigned lane, unsigned reg, unsigned col) {
            result[lane][reg] = values[col];
            result[lane][reg + 1] = values[col + 1];
        });
        return true;
    }

    // False asks the caller to compute this element with Product::dot.
    bool result(unsigned column, std::uint32_t acc, std::uint32_t& value,
                std::uint32_t scale_a = 0, std::uint32_t scale_b = 0);

private:
    static constexpr unsigned kColumns = 256;
    static constexpr unsigned kDepth = 64;

    struct Lookup;
    static const Lookup* byte_lookup(tensor::Format format);
    void widen(const std::uint32_t* input, float* output, unsigned length,
               tensor::Format format, const Lookup* bytes) const;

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

    bool can_store(std::size_t width, bool accumulate) const {
        if (!vectorized_ || end_ <= first_ || width != end_ - first_ || product_.half_output)
            return false;
        if (!integer_) return !checked_;
        return product_.scaling == tensor::Scaling::kNone &&
               product_.arithmetic != tensor::Arithmetic::kSignedFixed &&
               !(accumulate && product_.saturate);
    }
    bool write_row(std::span<std::uint32_t> output, bool accumulate,
                   std::uint32_t scale_a, std::span<const std::uint32_t> scale_b);
    bool write_scaled(std::span<std::uint32_t> output, bool accumulate,
                      std::uint32_t scale_a, std::span<const std::uint32_t> scale_b);

    float* sums(unsigned group) { return tile_.data() + (depth_ + group) * columns_; }
    bool scaled_sum(unsigned column, std::uint32_t sa, std::uint32_t sb, float& sum);

    void count_vector_issue();
    bool convert(std::uint32_t bits, tensor::Format format, const Lookup* table,
                 float& value) const;
};

}  // namespace semu
