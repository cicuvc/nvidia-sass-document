#pragma once

// CUtensorMap descriptor parser (SIM_PLAN Phase 9 subset).
//
// The 128-byte tensor-map object consumed by the TMA instructions
// (UTMALDG / UTMASTG / UTMAREDG) has a private bit layout (the
// driver API documents only the encode calls).  This module reconstructs the
// layout empirically (see notes/sm90/arch/cutensormap.md and
// tools/tma_helper.py) and exposes a pure-CPU parser + tile-address
// expansion.  No CUDA runtime dependency.
//
// Address-expansion model (tiled mode, swizzle NONE): the tile at coordinates
// c[0..rank-1] covers boxDim[i] elements along dim i starting at element
// c[i].  The global byte address of box element (j0..j_{rank-1}) is
//
//     base + sum_i (c[i] + j_i * elementStrides[i]) * byte_stride_i
//
// where byte_stride_i = reconstructed globalStrides[i] for i < rank-1 and
// elementSize for the innermost dimension (the innermost dim is contiguous).
// The shared side is written row-major with the box dims:
//
//     shared_off = sum_i j_i * (prod_{k>i} boxDim[k]) * elementSize
//
// expand_tile retains the original outermost-first analysis convention.
// expand_tma_tile consumes driver descriptor order (axis zero contiguous)
// and includes the shared base when selecting swizzle rows.

#include <array>
#include <cstdint>
#include <span>
#include <string>
#include <vector>

#include <semu/core/status.hpp>

namespace semu {

enum class TensorMapMode : std::uint8_t {
    kTiled = 0,
    kIm2col = 1,
    kIm2colW128 = 2,
    kIm2colW = 3,
};

// Parsed descriptor fields (documented in cutensormap.md).  All arrays are
// rank-sized (padding unused).
struct TensorMap {
    TensorMapMode mode = TensorMapMode::kTiled;
    std::uint32_t rank = 0;
    // Hardware element-type code (NOT the CUtensorMapDataType enum).
    std::uint32_t dtype_code = 0;
    std::uint32_t element_bytes = 0;
    std::uint32_t interleave = 0;   // 0 / 1 (16B) / 2 (32B)
    std::uint32_t swizzle = 0;      // 0..6
    std::uint32_t oob_fill = 0;     // float OOB-fill flag
    bool tf32 = false;              // TFLOAT32 flag
    std::uint32_t l2_promotion = 0;
    bool wide = false;              // >= 2^16 total elements / interleaved tile

    std::uint64_t base_addr = 0;    // w0..w1 (64-bit global address)
    std::array<std::uint64_t, 5> global_dims{};   // w8..w12 (element counts)
    std::array<std::uint64_t, 5> strides{};       // reconstructed byte strides
    std::array<std::uint32_t, 5> box_dims{};      // w13/w14 (boxDim[i])
    std::array<std::uint32_t, 5> element_strides{};  // w13 3-bit packed
    std::uint32_t tile_bytes = 0;   // w16 (transfer size)
    std::uint32_t swizzle_info = 0; // w18 raw
    std::uint32_t l2c_atomicity = 0;  // swizzle atomicity (w2 bits[22])
    std::uint32_t cga_swizzle_override = 0;  // w2 bit[23]

    // im2col fields (mode == kIm2col).
    std::uint32_t channels_per_pixel = 0;
    std::uint32_t pixels_per_column = 0;
    // Signed offsets from the first and last spatial pixel respectively.
    std::array<std::int32_t, 3> pixel_lower{};
    std::array<std::int32_t, 3> pixel_upper{};

    bool valid() const { return rank >= 1 && rank <= 5; }
    std::string describe() const;
};

// Parse a 128-byte CUtensorMap blob.  `blob` must point at exactly 128
// bytes.  Returns a structured error on a malformed descriptor (rank 0 or
// >5, bad dtype, reserved flags) — never guesses.
StatusOr<TensorMap> parse_tensor_map(const std::uint8_t* blob);

// The descriptor's IM2COL marker is shared by three instruction modes.
// UTMALDG.W and .W128 use two signed 16-bit corners even for ranks 4 and 5.
StatusOr<TensorMap> parse_tensor_map(const std::uint8_t* blob, TensorMapMode mode);

// Parallel global addresses and offsets relative to the shared tile base.
// Each entry describes one transfer of element_bytes. Packed sub-byte types
// use bytes or words instead of individual elements. Padded U6 stores read
// a 16-byte source group once for every three global words.
struct TileAccessSet {
    std::vector<std::uint64_t> global;   // byte addresses including base_addr
    std::vector<std::uint32_t> shared;   // shared byte offsets within the tile
    std::uint32_t element_bytes = 0;
    std::uint64_t total_global_bytes = 0;  // useful bytes, excluding OOB
    bool approximate = false;  // true when a swizzle != 0 pattern was folded
                               // to the linear layout (documented limitation)
    std::vector<bool> out_of_bounds;  // parallel to global, skip / fill
};

// Expand a tile at coordinates `coords` (rank entries, innermost last —
// the SASS coordinate block order is {coord[rank-1] .. coord[0]}).  For
// swizzle != 0 the expansion is linear (approximate) unless the tile is
// single-row / fits one 128-byte line.  `coords` must have rank entries.
StatusOr<TileAccessSet> expand_tile(const TensorMap& tm,
                                    const std::uint32_t* coords);

// Hardware layout used by the interpreter. Coordinates may be negative
// (two's complement 32-bit). GATHER4 / SCATTER4 supply one column and four
// independent row coordinates. shared_bytes bounds all generated offsets.
StatusOr<TileAccessSet> expand_tma_tile(const TensorMap& tm,
                                       std::span<const std::uint32_t> coords,
                                       std::uint32_t shared_base,
                                       std::uint64_t shared_bytes,
                                       bool four_rows = false);

// Standard IM2COL and IM2COL_NO_OFFS. Coordinates are C,W[,H[,D]],N,
// or W[,H[,D]],C/slice,N when using a 16- or 32-byte interleaved layout.
// The unsigned offsets in the low half of URc are zero on stores. In .W
// and .W128 they contain wHalo in bits 0..10 and wOffset in bits 11..15.
StatusOr<TileAccessSet> expand_im2col_tile(const TensorMap& tm,
                                          std::span<const std::uint32_t> coords,
                                          std::uint32_t shared_base,
                                          std::uint64_t shared_bytes,
                                          std::uint16_t packed_offsets);

}  // namespace semu
