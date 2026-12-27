#pragma once

#include <semu/memory/array.hpp>
#include <semu/memory/memory_service.hpp>

namespace semu::array {

// Keep image dimensions, format, texels and sparse residency on the
// texture object. A separate PTX sampler controls addressing and filtering
// and can force texel coordinates. Neither object is copied per sample.
struct TextureView {
    const ArrayView& image;
    const ArrayView& sampler;
    bool normalized;

    TextureView(const ArrayView& source, const ArrayView* separate)
        : image(source), sampler(separate ? *separate : source),
          normalized(source.normalized_coordinates &&
                     !(separate && separate->force_unnormalized_coordinates)) {}
};

struct Request {
    unsigned dimensions = 1;
    std::uint32_t layer = 0;
    std::array<double, 3> coordinates{};
    std::array<int, 3> offset{};
    bool cube = false;
    bool integer = false;
    int gather = -1;
    double lod = 0;
};

// At most two 2x2x2 trilinear footprints. Retain actual addresses so L2,
// races and watchpoints see the same bytes that supplied each result.
struct Result {
    MemValue value{};
    bool resident = true;
    unsigned count = 0;
    std::array<std::uint64_t, 16> addresses{};
};

bool resident(const ArrayLevel& level, std::uint64_t x, unsigned y, std::uint64_t z);
MemValue unpack(const ArrayView& view, const MemValue& raw);
MemValue pack(const ArrayView& view, const MemValue& values);
Status sample(MemoryService& memory, const GlobalAccess& access,
              const TextureView& texture, Request request, Result& out);

}  // namespace semu::array
