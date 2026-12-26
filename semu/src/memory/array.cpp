#include <semu/memory/array.hpp>

#include <cmath>

namespace semu {

std::string ArrayView::validation_error() const {
    if (levels.empty() || levels.size() > 32 || !layers)
        return "invalid array level or layer count";
    if ((channels != 1 && channels != 2 && channels != 4) ||
        (bits != 8 && bits != 16 && bits != 32) ||
        (kind == ChannelKind::kFloat && bits == 8) ||
        ((kind == ChannelKind::kUnorm || kind == ChannelKind::kSnorm) && bits == 32))
        return "unsupported array channel format";
    if (!floating_result() && (filter == FilterMode::kLinear || mip_filter == FilterMode::kLinear))
        return "linear filtering requires float or normalized channels";
    if (!std::isfinite(mip_bias)) return "invalid mip bias";
    const auto bytes = texel_bytes();
    for (const auto& level : levels) {
        if (!level.width || !level.height || !level.depth)
            return "empty array level";
        const auto payload = std::uint64_t(level.width) * bytes;
        const auto row = level.row_bytes(bytes);
        if (row < payload || row > UINT64_MAX / level.height)
            return "invalid array row pitch";
        const auto slice = level.slice_bytes(bytes);
        const auto slices = std::uint64_t(level.depth) * layers;
        if (slice < row * level.height || slice > UINT64_MAX / slices)
            return "invalid array slice pitch";
        if (level.base % bytes || row % bytes || slice % bytes)
            return "misaligned array layout";
        const auto extent = slice * (slices - 1) + row * (level.height - 1) + payload;
        if (level.base > UINT64_MAX - (extent - 1)) return "array address overflow";
        if (!level.residency.empty() &&
            level.residency.size() != slices * level.height * level.width)
            return "array residency size does not match its extent";
    }
    return {};
}

}  // namespace semu
