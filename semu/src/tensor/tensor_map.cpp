// Tensor-map descriptor parsing + tile address expansion (SIM_PLAN Phase 9
// subset).  Pure CPU; no CUDA dependency.  Layout documented in
// notes/sm90/arch/cutensormap.md, cross-checked against tools/tma_helper.py
// (the bit-accurate forward constructor verified byte-for-byte against the
// driver).

#include <semu/tensor/tensor_map.hpp>

#include <algorithm>
#include <bit>
#include <limits>
#include <sstream>

namespace semu {

namespace {

std::uint32_t le32(const std::uint8_t* p) {
    return static_cast<std::uint32_t>(p[0]) |
           (static_cast<std::uint32_t>(p[1]) << 8) |
           (static_cast<std::uint32_t>(p[2]) << 16) |
           (static_cast<std::uint32_t>(p[3]) << 24);
}
std::uint64_t le64(const std::uint8_t* p) {
    return static_cast<std::uint64_t>(le32(p)) |
           (static_cast<std::uint64_t>(le32(p + 4)) << 32);
}

unsigned spatial_bits(unsigned rank) {
    return rank == 3 ? 16 : rank == 4 ? 8 : 5;
}

bool width_only(TensorMapMode mode) {
    return mode == TensorMapMode::kIm2colW || mode == TensorMapMode::kIm2colW128;
}

std::int32_t signed_corner(std::uint32_t packed, unsigned i, unsigned bits) {
    const auto sign = 1u << (bits - 1);
    const auto field = (packed >> (i * bits)) & (2 * sign - 1);
    return std::bit_cast<std::int32_t>((field ^ sign) - sign);
}

// Element-type hardware code -> element size in bytes (tma_helper ELEM_BYTES).
std::uint32_t element_bytes_for_code(std::uint32_t code) {
    switch (code) {
        case 0: return 1;    // UINT8
        case 1: return 2;    // UINT16
        case 2: return 4;    // UINT32
        case 3: return 4;    // INT32
        case 4: return 8;    // UINT64
        case 5: return 8;    // INT64
        case 6: return 2;    // FLOAT16
        case 7: return 4;    // FLOAT32 / TFLOAT32
        case 8: return 4;    // FLOAT32_FTZ / TFLOAT32_FTZ
        case 9: return 8;    // FLOAT64
        case 10: return 2;   // BFLOAT16
        case 11: case 12: case 13: return 0;  // packed U4/U6: not byte-addressed
        default: return 0;
    }
}

}  // namespace

std::string TensorMap::describe() const {
    std::ostringstream os;
    switch (mode) {
        case TensorMapMode::kTiled: os << "tiled"; break;
        case TensorMapMode::kIm2col: os << "im2col"; break;
        case TensorMapMode::kIm2colW128: os << "im2col.w128"; break;
        case TensorMapMode::kIm2colW: os << "im2col.w"; break;
    }
    os << " rank=" << rank << " dtype=" << dtype_code
       << " elem=" << element_bytes << " base=0x" << std::hex << base_addr
       << std::dec << " swizzle=" << swizzle
       << " interleave=" << interleave
       << " tile_bytes=" << tile_bytes << " wide=" << wide;
    os << " dims=[";
    for (std::uint32_t i = 0; i < rank; ++i)
        os << (i ? "," : "") << global_dims[i];
    os << "] box=[";
    for (std::uint32_t i = 0; i < rank; ++i)
        os << (i ? "," : "") << box_dims[i];
    os << "] strides=[";
    for (std::uint32_t i = 0; i + 1 < rank; ++i)
        os << (i ? "," : "") << strides[i];
    os << "]";
    return os.str();
}

StatusOr<TensorMap> parse_tensor_map(const std::uint8_t* blob) {
    return parse_tensor_map(blob, blob && (blob[8] & 1) ? TensorMapMode::kIm2col
                                                        : TensorMapMode::kTiled);
}

StatusOr<TensorMap> parse_tensor_map(const std::uint8_t* blob, TensorMapMode mode) {
    if (!blob) {
        return StatusOr<TensorMap>::failure(Error(
            ErrorCode::kInvalidArgument, "null tensor-map blob"));
    }
    TensorMap tm;
    tm.base_addr = le64(blob + 0);
    const std::uint32_t w2 = le32(blob + 8);
    const std::uint32_t w7 = le32(blob + 28);
    const std::uint32_t w13 = le32(blob + 52);
    const std::uint32_t w14 = le32(blob + 56);
    const std::uint32_t w16 = le32(blob + 64);
    const std::uint32_t w18 = le32(blob + 72);

    if ((mode != TensorMapMode::kTiled) != bool(w2 & 1))
        return StatusOr<TensorMap>::failure(Error::invalid_argument(
            "TMA instruction mode disagrees with descriptor"));
    tm.mode = mode;
    tm.rank = ((w2 >> 4) & 0x7) + 1;
    tm.dtype_code = (w2 >> 7) & 0xF;
    tm.element_bytes = element_bytes_for_code(tm.dtype_code);
    tm.interleave = (w2 >> 11) & 0x3;
    tm.swizzle = ((w2 >> 13) & 0x3) + ((w2 >> 19) & 0x3);
    tm.oob_fill = (w2 >> 15) & 0x1;
    tm.tf32 = (w2 >> 16) & 0x1;
    tm.l2_promotion = (w2 >> 17) & 0x3;
    tm.wide = (w2 >> 21) & 0x1;
    tm.l2c_atomicity = (w2 >> 22) & 0x1;
    tm.cga_swizzle_override = (w2 >> 23) & 0x1;

    if (!tm.valid()) {
        return StatusOr<TensorMap>::failure(Error(
            ErrorCode::kInvalidArgument,
            "tensor-map rank " + std::to_string(tm.rank) + " out of 1..5"));
    }
    // A packed U4/U6 descriptor has no fixed byte size for one logical
    // element. The execution path derives a transfer width from the group.
    if (tm.element_bytes == 0 && (tm.dtype_code < 11 || tm.dtype_code > 13)) {
        return StatusOr<TensorMap>::failure(Error(
            ErrorCode::kInvalidArgument,
            "tensor-map dtype code " + std::to_string(tm.dtype_code) +
                " is reserved/unknown"));
    }

    // Global dims (w8..w12, rank entries).
    for (std::uint32_t i = 0; i < tm.rank; ++i) {
        tm.global_dims[i] = std::uint64_t{le32(blob + 32 + 4 * i)} + 1;
    }
    // Global strides: (w3..w6) low 32 bits of stride/16, w7 high nibbles.
    for (std::uint32_t i = 0; i + 1 < tm.rank; ++i) {
        const std::uint32_t low = le32(blob + 12 + 4 * i);
        const std::uint32_t hi = (w7 >> (4 * i)) & 0xF;
        tm.strides[i] = (std::uint64_t{hi} << 36) | (std::uint64_t{low} << 4);
    }

    // Element strides: 3-bit packed in w13 [15:0].
    for (std::uint32_t i = 0; i < tm.rank; ++i) {
        tm.element_strides[i] = ((w13 >> (3 * i)) & 0x7) + 1;
    }
    // Swizzle info raw word (w18).
    tm.swizzle_info = w18;

    if (tm.mode == TensorMapMode::kTiled) {
        tm.box_dims[0] = ((w13 >> 24) & 0xFF) + 1;
        for (std::uint32_t i = 1; i < tm.rank; ++i) {
            tm.box_dims[i] = ((w14 >> (8 * (i - 1))) & 0xFF) + 1;
        }
        tm.tile_bytes = w16;
    } else {
        // im2col: w13 byte3 = cpp-1; w15 = ppc-1; w16 = tile bytes.
        tm.channels_per_pixel = ((w13 >> 24) & 0xFF) + 1;
        tm.pixels_per_column = le32(blob + 60) + 1;
        tm.tile_bytes = w16;
        const auto bits = width_only(mode) ? 16 : spatial_bits(tm.rank);
        const auto axes = width_only(mode) ? 1u : tm.rank > 2 ? tm.rank - 2 : 0;
        for (unsigned i = 0; i < axes; ++i) {
            tm.pixel_lower[i] = signed_corner(w14, i, bits);
            tm.pixel_upper[i] = signed_corner(w14 >> 16, i, bits);
        }
        tm.box_dims[0] = tm.channels_per_pixel;
    }
    return StatusOr<TensorMap>::success(std::move(tm));
}

namespace {

using TileResult = StatusOr<TileAccessSet>;

TileResult invalid_map(const char* reason) {
    return TileResult::failure(Error::invalid_argument(reason));
}

TileResult unsupported_map(const char* reason) {
    return TileResult::failure(Error(ErrorCode::kNotSupported, reason));
}

using Position = std::array<std::uint64_t, 5>;

// One logical group is contiguous in global memory. A shared-memory slot
// may include padding which the transfer neither reads nor initializes.
// Use word-sized transactions for 12-byte groups so that preflight, fabric
// routing, mbarrier accounting and memory events all use legal widths.
struct Group {
    unsigned elements;
    unsigned width;
    unsigned words;
    unsigned slot;

    unsigned bytes() const { return width * words; }
};

Group group_for(const TensorMap& map) {
    if (map.interleave && map.element_bytes) {
        // Interleaved width coordinates address complete channel slices.
        // Preserve per-element accesses for floating conversion and fills.
        const auto slice = map.interleave == 1 ? 16u : 32u;
        return {1, map.element_bytes, slice / map.element_bytes, slice};
    }
    switch (map.dtype_code) {
        case 11: return {2, 1, 1, 1};     // b4x16, two nibbles per byte
        case 12: return {16, 4, 2, 16};   // b4x16_p64
        case 13: return {16, 4, 3, 16};   // b6x16_p32, b6p2x16 on a store
        default: return {1, map.element_bytes, 1, map.element_bytes};
    }
}

// PTX 5.5.7. The absolute shared address selects the row. Swizzles 4..6
// use the same 128-byte span with larger atomic units.
std::uint64_t shared_offset(unsigned mode, std::uint32_t base, std::uint64_t offset) {
    const auto line = (offset + base) >> 7;
    switch (mode) {
        case 0: return offset;
        case 4: return offset ^ ((line & 3) << 5);
        case 5: return offset ^ ((line & 3) << 5) ^ ((line & 1) << 3);
        case 6: return offset ^ ((line & 1) << 6);
        default: return offset ^ ((line & ((1u << mode) - 1)) << 4);
    }
}

// Both traversal modes use the same global byte address calculation, OOB
// handling and physical shared layout. Transfer no data until the complete
// access set has passed validation.
template<class NextPosition>
TileResult collect(const TensorMap& tm, std::uint32_t shared_base,
                   std::uint64_t shared_bytes, std::uint64_t count, NextPosition next) {
    const auto group = group_for(tm);
    if (tm.interleave > 2 || !std::has_single_bit(group.width) || group.width > 8)
        return unsupported_map("unsupported tensor-map type or interleave");
    if (tm.interleave) {
        if (tm.rank < 3 || tm.dtype_code >= 11 || tm.base_addr % group.slot)
            return invalid_map("invalid interleaved tensor rank, type or base");
        for (unsigned d = 1; d < tm.rank; ++d)
            if (tm.strides[d - 1] % group.slot)
                return invalid_map("misaligned interleaved tensor stride");
    }
    if (tm.swizzle > 6) return unsupported_map("unsupported swizzle atomicity");
    if ((tm.swizzle && (shared_base & 127)) || (shared_base % group.slot))
        return invalid_map("invalid shared tile alignment");
    if (shared_base > shared_bytes) return invalid_map("shared tile base out of range");
    if (tm.global_dims[0] % group.elements || tm.box_dims[0] % group.elements)
        return invalid_map("incomplete sub-byte group");
    if (group.elements == 16) {
        if (tm.box_dims[0] != 128 || tm.global_dims[0] % 128 || tm.base_addr % 32 ||
            tm.swizzle == 1 || tm.swizzle == 2 || tm.swizzle == 5)
            return invalid_map("invalid padded tensor dimensions, address or swizzle");
        for (unsigned d = 1; d < tm.rank; ++d)
            if (tm.strides[d - 1] % 32)
                return invalid_map("padded tensor stride must be 32-byte aligned");
    }

    const auto groups = count / group.elements;
    const auto entries = groups * group.words;
    // Each wide pixel begins at a new swizzle span, even if only a few
    // channels are selected. Leave the rest of that row untouched.
    std::uint64_t pixel_groups = 1, padding = 0;
    if (width_only(tm.mode)) {
        pixel_groups = tm.channels_per_pixel / group.elements;
        const auto span = tm.swizzle == 2 ? 64u : 128u;
        const auto used = pixel_groups * group.slot;
        if (!pixel_groups || used % 16 || used > span)
            return invalid_map("invalid wide IM2COL channel geometry");
        padding = span - used;
    }
    if (groups > (shared_bytes - shared_base) / group.slot || entries > (1u << 24))
        return invalid_map("tile exceeds shared window");

    TileAccessSet out;
    out.element_bytes = group.width;
    out.global.reserve(entries);
    out.shared.reserve(entries);
    out.out_of_bounds.reserve(entries);
    constexpr auto max_address = std::numeric_limits<std::uint64_t>::max();
    for (std::uint64_t i = 0; i < groups; ++i) {
        auto a = tm.base_addr;
        auto position = next(i * group.elements);
        if (position[0] % group.elements || (group.elements == 16 && !i && position[0] % 128))
            return invalid_map("misaligned sub-byte tensor coordinate");
        bool oob = false;
        for (unsigned d = 0; d < tm.rank; ++d)
            oob |= position[d] >= tm.global_dims[d];
        if (!oob) {
            position[0] /= group.elements;
            for (unsigned d = 0; d < tm.rank; ++d) {
                const auto stride = d ? tm.strides[d - 1] : group.bytes();
                if (!stride || position[d] > (max_address - a) / stride)
                    return invalid_map("tensor-map address overflow or zero stride");
                a += position[d] * stride;
            }
            if (a > max_address - (group.bytes() - 1))
                return invalid_map("tensor-map element crosses the address limit");
            out.total_global_bytes += group.bytes();
        }
        for (unsigned word = 0; word < group.words; ++word) {
            const auto offset = i * group.slot + word * group.width +
                                (padding ? i / pixel_groups * padding : 0);
            const auto s = shared_offset(tm.swizzle, shared_base, offset);
            if (s + group.width > shared_bytes - shared_base || s > UINT32_MAX - shared_base)
                return invalid_map("swizzled tile exceeds shared window");
            out.global.push_back(oob ? 0 : a + word * group.width);
            out.shared.push_back(static_cast<std::uint32_t>(s));
            out.out_of_bounds.push_back(oob);
        }
    }
    return TileResult::success(std::move(out));
}

// CUDA 13's wide IM2COL walks W then N. H and D stay fixed, even when
// the copy crosses the end of an image. A start left of the bounding box
// is legal. Only the sampled coordinates determine OOB fill.
TileResult expand_width(const TensorMap& tm, std::span<const std::uint32_t> coords,
                        std::uint32_t shared_base, std::uint64_t shared_bytes,
                        std::uint16_t packed) {
    const bool fixed = tm.mode == TensorMapMode::kIm2colW128;
    const auto halo = packed & 0x7ffu;
    const auto shift = packed >> 11;
    if (tm.interleave || (tm.swizzle != 2 && tm.swizzle != 3 && tm.swizzle != 4))
        return invalid_map("wide IM2COL requires a 64- or 128-byte swizzle without interleave");
    if (halo >= (fixed ? 32u : 512u)) return invalid_map("wide IM2COL halo out of range");
    const auto limit = static_cast<std::int64_t>(tm.global_dims[1]) + tm.pixel_upper[0];
    std::int64_t w = std::bit_cast<std::int32_t>(coords[1]);
    if (limit <= tm.pixel_lower[0] || w >= limit)
        return invalid_map("invalid wide IM2COL bounding box or starting coordinate");

    const auto channels = tm.channels_per_pixel;
    const auto segment = fixed ? 32u : tm.pixels_per_column;
    const auto count = (fixed ? 4u : 1u) * (segment + halo) * channels;
    const auto batch = tm.rank - 1;
    Position pixel{};
    std::copy(coords.begin(), coords.end(), pixel.begin());
    std::int64_t resume_w = w;
    auto resume_n = pixel[batch];
    return collect(tm, shared_base, shared_bytes, count, [&](std::uint64_t i) {
        const auto channel = i % channels;
        if (i && !channel) {
            w += tm.element_strides[1];
            if (w >= limit) {
                w = tm.pixel_lower[0];
                pixel[batch] += tm.element_strides[batch];
            }
            // .W128 copies four 32-pixel segments. The halo following
            // each segment overlaps the beginning of the next segment.
            if (fixed && halo) {
                const auto index = (i / channels) % (segment + halo);
                if (index == segment) {
                    resume_w = w;
                    resume_n = pixel[batch];
                } else if (!index) {
                    w = resume_w;
                    pixel[batch] = resume_n;
                }
            }
        }
        Position position = pixel;
        position[0] += channel;
        position[1] = static_cast<std::uint64_t>(w + shift);
        return position;
    });
}

}  // namespace

TileResult expand_tma_tile(const TensorMap& tm, std::span<const std::uint32_t> coords,
                           std::uint32_t shared_base, std::uint64_t shared_bytes,
                           bool four_rows) {
    if (!tm.valid() || coords.size() != (four_rows ? 5u : tm.rank))
        return invalid_map("tensor-map coordinates do not match rank");
    if (tm.mode != TensorMapMode::kTiled)
        return invalid_map("expected a tiled tensor map");
    if (four_rows && (tm.rank != 2 || tm.box_dims[1] != 1))
        return invalid_map("gather4/scatter4 requires four single-row boxes");

    // Non-interleaved tensors always access dimension zero contiguously.
    // In NC/xDHWx, the penultimate coordinate selects one channel slice.
    // GB202 keeps that coordinate fixed even for box sizes greater than one.
    const auto step = [&](unsigned d) {
        return (d || tm.interleave) ? tm.element_strides[d] : 1u;
    };
    std::array<std::uint32_t, 5> extent{};
    std::uint64_t count = 1;
    for (unsigned d = 0; d < tm.rank; ++d) {
        if (!tm.global_dims[d] || !tm.element_strides[d] || !tm.box_dims[d])
            return invalid_map("zero tensor-map extent or stride");
        extent[d] = 1 + (tm.box_dims[d] - 1) / step(d);
        if (four_rows && d == 1) extent[d] = 4;
        if (tm.interleave && d + 2 == tm.rank) extent[d] = 1;
        if (count > (1u << 24) / extent[d]) return invalid_map("tile exceeds shared window");
        count *= extent[d];
    }
    return collect(tm, shared_base, shared_bytes, count, [&](std::uint64_t linear) {
        Position position{};
        for (unsigned d = 0; d < tm.rank; ++d) {
            const auto n = linear % extent[d];
            linear /= extent[d];
            const bool row = four_rows && d == 1;
            const auto origin = std::bit_cast<std::int32_t>(coords[row ? n + 1 : d]);
            const auto delta = row ? 0 : n * step(d);
            // Negative coordinates wrap into the high unsigned OOB range.
            position[d] = static_cast<std::uint64_t>(origin) + delta;
        }
        return position;
    });
}

TileResult expand_im2col_tile(const TensorMap& tm, std::span<const std::uint32_t> coords,
                              std::uint32_t shared_base, std::uint64_t shared_bytes,
                              std::uint16_t packed_offsets) {
    if (!tm.valid() || tm.rank < 3 || (tm.mode != TensorMapMode::kIm2col && !width_only(tm.mode)) ||
        coords.size() != tm.rank)
        return invalid_map("expected an IM2COL tensor map of rank 3 to 5");
    if (!tm.channels_per_pixel || tm.channels_per_pixel > 256 ||
        (tm.mode != TensorMapMode::kIm2colW128 &&
         (!tm.pixels_per_column || tm.pixels_per_column > 1024)))
        return invalid_map("invalid IM2COL channels or pixels");
    for (unsigned d = 0; d < tm.rank; ++d)
        if (!tm.global_dims[d] || tm.global_dims[d] > (1ull << 32) ||
            !tm.element_strides[d] || tm.element_strides[d] > 8)
            return invalid_map("invalid IM2COL extent or stride");
    if (width_only(tm.mode))
        return expand_width(tm, coords, shared_base, shared_bytes, packed_offsets);

    // Unlike tiled copies, the pixel count stays fixed under strided
    // traversal. The unshifted filter base wraps at the pixel box. URc
    // offsets affect only the sampled pixel, including OOB padding.
    const auto batch = tm.rank - 1;
    const auto channel_axis = tm.interleave ? tm.rank - 2 : 0u;
    const auto channels = tm.interleave ? 1u : tm.channels_per_pixel;
    const auto first_spatial = tm.interleave ? 0u : 1u;
    const auto bits = spatial_bits(tm.rank);
    std::array<std::int64_t, 5> base{}, limit{}, offset{};
    for (unsigned d = 0; d < tm.rank; ++d) {
        base[d] = std::bit_cast<std::int32_t>(coords[d]);
        if (d == channel_axis || d == batch) continue;
        const auto axis = d - first_spatial;
        limit[d] = static_cast<std::int64_t>(tm.global_dims[d]) + tm.pixel_upper[axis];
        if (base[d] < tm.pixel_lower[axis] || base[d] >= limit[d])
            return invalid_map("IM2COL filter base outside pixel box");
        offset[d] = (packed_offsets >> (axis * bits)) & ((1u << bits) - 1);
    }
    const auto count = channels * tm.pixels_per_column;
    return collect(tm, shared_base, shared_bytes, count, [&](std::uint64_t i) {
        const auto channel = i % channels;
        if (i && !channel) {
            // W advances first, then H and D when present, then the batch.
            for (unsigned d = first_spatial; d <= batch; ++d) {
                if (d == channel_axis) continue;
                base[d] += tm.element_strides[d];
                if (d == batch || base[d] < limit[d]) break;
                base[d] = tm.pixel_lower[d - first_spatial];
            }
        }
        Position position{};
        for (unsigned d = 0; d <= batch; ++d)
            position[d] = static_cast<std::uint64_t>(base[d] + offset[d]);
        position[channel_axis] += channel;
        return position;
    });
}

TileResult expand_tile(const TensorMap& tm, const std::uint32_t* coords) {
    if (!tm.valid() || !coords) return invalid_map("invalid tensor map for expansion");
    // Compatibility with the portable analysis API: innermost axis last,
    // no shared base supplied, and swizzled maps marked approximate.
    auto map = tm;
    map.swizzle = 0;
    std::array<std::uint32_t, 5> reversed{};
    std::reverse_copy(coords, coords + tm.rank, reversed.begin());
    std::reverse(map.global_dims.begin(), map.global_dims.begin() + tm.rank);
    std::reverse(map.box_dims.begin(), map.box_dims.begin() + tm.rank);
    std::reverse(map.element_strides.begin(), map.element_strides.begin() + tm.rank);
    std::reverse(map.strides.begin(), map.strides.begin() + tm.rank - 1);
    auto result = expand_tma_tile(map, std::span(reversed).first(tm.rank), 0, 1u << 30);
    if (result.ok()) result.value().approximate = tm.swizzle != 0;
    return result;
}

}  // namespace semu
