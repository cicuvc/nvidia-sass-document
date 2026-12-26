#pragma once

#include <semu/tensor/tensor.hpp>

namespace semu::tensor::detail {

// C is the exact FP32 widening of an FP16 accumulator. Round the final
// fixed-point sum once to binary16, with no intermediate FP32 rounding.
std::uint32_t fda_half(std::uint32_t c, const std::uint32_t* a, const std::uint32_t* b,
                       std::size_t k, Format format_a, Format format_b, int scale_exp);

}  // namespace semu::tensor::detail
