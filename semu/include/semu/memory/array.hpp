#pragma once

#include <array>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace semu {

// Logical CUDA array views backed by global virtual addresses. A texture
// and a surface can refer to the same bytes via different object handles.
enum class ChannelKind { kUint, kSint, kFloat, kUnorm, kSnorm };
enum class AddressMode { kClamp, kWrap, kMirror, kBorder };
enum class FilterMode { kPoint, kLinear };

struct ArrayLevel {
    std::uint64_t base = 0;
    std::uint32_t width = 0;
    std::uint32_t height = 1;
    std::uint32_t depth = 1;
    // Zero selects a packed layout. Array layers are consecutive volumes.
    std::uint64_t row_pitch = 0;
    std::uint64_t slice_pitch = 0;
    // Optional byte per texel, in x, y, z, layer order without padding.
    // Entries equal to zero describe unmapped texels.
    std::vector<std::uint8_t> residency{};

    std::uint64_t row_bytes(unsigned texel_bytes) const {
        return row_pitch ? row_pitch : std::uint64_t(width) * texel_bytes;
    }
    std::uint64_t slice_bytes(unsigned texel_bytes) const {
        return slice_pitch ? slice_pitch : row_bytes(texel_bytes) * height;
    }
};

struct ArrayView {
    ChannelKind kind = ChannelKind::kFloat;
    unsigned bits = 32;
    unsigned channels = 1;
    std::vector<ArrayLevel> levels;
    std::uint32_t layers = 1;  // six faces per cube
    bool normalized_coordinates = false;
    std::array<AddressMode, 3> address{};
    FilterMode filter = FilterMode::kPoint;
    FilterMode mip_filter = FilterMode::kPoint;
    float mip_bias = 0;
    // Returned channel bits, including for floating point borders.
    std::array<std::uint32_t, 4> border{};

    // Additional query attributes. The PTX source language defines the
    // channel enumerations. A missing enum cannot be guessed from kind.
    std::optional<std::uint32_t> channel_data_type{};
    std::optional<std::uint32_t> channel_order{};
    bool surface_linear = false;
    bool layered = false;  // distinguish layers=1 from a non-array
    // Independent PTX samplers can override the texture's coordinate mode.
    bool force_unnormalized_coordinates = false;

    unsigned texel_bytes() const { return bits / 8 * channels; }
    bool floating_result() const {
        return kind == ChannelKind::kFloat || kind == ChannelKind::kUnorm ||
               kind == ChannelKind::kSnorm;
    }
    // Checks all derived strides and offsets before they are used by a
    // worker. MemoryService validates actual accesses against the backing.
    std::string validation_error() const;
};

// The key is the object index passed to SASS in the low word of the handle.
using ArrayBindings = std::map<std::uint32_t, ArrayView>;

}  // namespace semu
