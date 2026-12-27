#include "array_sampler.hpp"

#include <algorithm>
#include <bit>
#include <cmath>

#include <semu/fp/fp.hpp>

namespace semu::array {
namespace {

using Word = std::uint32_t;
using Index = std::int64_t;

Word mask_for(unsigned bits) { return UINT32_MAX >> (32 - bits); }

Word channel(const ArrayView& view, Word x) {
    const Word sign = 1u << (view.bits - 1);
    const auto sx = std::bit_cast<std::int32_t>((x ^ sign) - sign);
    switch (view.kind) {
        case ChannelKind::kFloat: return view.bits == 16 ? fp::f16_to_f32(x) : x;
        case ChannelKind::kSint: return static_cast<Word>(sx);
        case ChannelKind::kUint: return x;
        case ChannelKind::kUnorm:
            return std::bit_cast<Word>(static_cast<float>(x) / mask_for(view.bits));
        case ChannelKind::kSnorm:
            return std::bit_cast<Word>(std::max(-1.f, static_cast<float>(sx) / (sign - 1)));
    }
    return 0;
}

Word encode(const ArrayView& view, Word value) {
    if (view.kind == ChannelKind::kFloat)
        return view.bits == 16 ? fp::f32_to_f16(value, fp::Rnd::kRn, false) : value;
    const auto mask = mask_for(view.bits);
    if (view.kind == ChannelKind::kUint) return std::min(value, mask);
    const int max = static_cast<int>(mask >> 1);
    if (view.kind == ChannelKind::kSint)
        return std::clamp(std::bit_cast<std::int32_t>(value), -max - 1, max) & mask;
    const auto x = std::bit_cast<float>(value);
    if (std::isnan(x)) return 0;
    const auto scaled = view.kind == ChannelKind::kUnorm ?
        std::clamp(x, 0.f, 1.f) * mask : std::clamp(x, -1.f, 1.f) * max;
    return static_cast<int>(std::nearbyint(scaled)) & mask;
}

// Return false for a border sample. Wrap and mirror must reduce *negative*
// coordinates by Euclidean division, including at a negative period.
bool address(Index& x, unsigned size, AddressMode mode) {
    if (x >= 0 && x < size) return true;
    if (mode == AddressMode::kBorder) return false;
    if (mode == AddressMode::kClamp) {
        x = std::clamp<Index>(x, 0, size - 1);
    } else {
        const Index period = mode == AddressMode::kWrap ? size : Index(size) * 2;
        x %= period;
        if (x < 0) x += period;
        if (x >= size) x = period - 1 - x;
    }
    return true;
}

void mix(MemValue& a, const MemValue& b, float w) {
    if (w == 0) return;
    if (w == 1) { a = b; return; }
    for (unsigned i = 0; i < a.size(); ++i)
        a[i] = std::bit_cast<Word>((1 - w) * std::bit_cast<float>(a[i]) +
                                        w * std::bit_cast<float>(b[i]));
}

bool project_cube(Request& req, unsigned layers) {
    if (layers < 6 || layers % 6) return false;
    const auto [x, y, z] = req.coordinates;
    const double d = std::max({std::abs(x), std::abs(y), std::abs(z)});
    if (!d || !std::isfinite(d)) return false;
    double u, v;
    unsigned face;
    if (std::abs(x) == d) {
        face = x > 0 ? 0 : 1;
        u = x > 0 ? -z : z;
        v = -y;
    } else if (std::abs(y) == d) {
        face = y > 0 ? 2 : 3;
        u = x;
        v = y > 0 ? z : -z;
    } else {
        face = z > 0 ? 4 : 5;
        u = z > 0 ? x : -x;
        v = -y;
    }
    req.layer = std::min(req.layer, layers / 6 - 1) * 6 + face;
    req.coordinates = {0.5 * (u / d + 1), 0.5 * (v / d + 1), 0};
    req.dimensions = 2;
    return true;
}

struct Sampler {
    MemoryService& memory;
    const GlobalAccess& access;
    const TextureView& texture;
    const Request& req;
    Result& result;

    Status fetch(const ArrayLevel& level, std::array<Index, 3> pos, MemValue& value) const {
        const auto& view = texture.image;
        const unsigned extents[]{level.width, level.height, level.depth};
        for (unsigned axis = 0; axis < req.dimensions; ++axis) {
            if (!address(pos[axis], extents[axis], texture.sampler.address[axis])) {
                value = texture.sampler.border;
                return Status::success();
            }
        }
        const auto z = std::uint64_t(req.layer) * level.depth + pos[2];
        if (!resident(level, pos[0], pos[1], z)) {
            result.resident = false;
            return Status::success();
        }
        const auto bytes = view.texel_bytes();
        const auto addr = level.base + z * level.slice_bytes(bytes) +
                          pos[1] * level.row_bytes(bytes) + pos[0] * bytes;
        MemValue raw{};
        auto status = memory.load_global(addr, {bytes}, raw, access);
        if (status.ok()) {
            result.addresses[result.count++] = addr;
            value = unpack(view, raw);
        }
        return status;
    }

    Status level(const ArrayLevel& level, MemValue& value) const {
        const bool gather = req.gather >= 0;
        const bool linear = gather || (!req.integer && texture.sampler.filter == FilterMode::kLinear);
        const unsigned extents[]{level.width, level.height, level.depth};
        std::array<Index, 3> base{};
        std::array<float, 3> weights{};
        for (unsigned i = 0; i < req.dimensions; ++i) {
            double p = req.coordinates[i];
            if (!req.integer && (texture.normalized || req.cube)) p *= extents[i];
            if (std::isnan(p)) p = 0;
            // Bound conversions for nonfinite or very large coordinates.
            p = std::clamp(p, -0x1p60, 0x1p60);
            if (linear) p = std::nearbyint((p - 0.5) * 256) / 256;
            base[i] = static_cast<Index>(std::floor(p)) + req.offset[i];
            weights[i] = static_cast<float>(p - std::floor(p));
        }
        if (!linear) return fetch(level, base, value);
        std::array<MemValue, 8> taps{};
        const unsigned n = 1u << req.dimensions;
        for (unsigned i = 0; i < n; ++i) {
            auto pos = base;
            bool used = true;
            for (unsigned j = 0; j < req.dimensions; ++j) {
                if (!(i & (1u << j))) continue;
                ++pos[j];
                if (!gather && weights[j] == 0) used = false;
            }
            if (!used) continue;
            auto status = fetch(level, pos, taps[i]);
            if (!status.ok()) return status;
        }
        if (gather) {
            // CUDA y increases downward. PTX orders the four taps
            // counter-clockwise from the lower left.
            constexpr unsigned order[]{2, 3, 1, 0};
            for (unsigned i = 0; i < 4; ++i) value[i] = taps[order[i]][req.gather];
        } else {
            for (unsigned axis = 0; axis < req.dimensions; ++axis) {
                const unsigned step = 1u << axis;
                for (unsigned i = 0; i < n; i += step * 2)
                    mix(taps[i], taps[i + step], weights[axis]);
            }
            value = taps[0];
        }
        return Status::success();
    }
};

}  // namespace

bool resident(const ArrayLevel& level, std::uint64_t x, unsigned y, std::uint64_t z) {
    return level.residency.empty() || level.residency[(z * level.height + y) * level.width + x];
}

MemValue unpack(const ArrayView& view, const MemValue& raw) {
    MemValue result{};
    for (unsigned i = 0; i < view.channels; ++i) {
        const unsigned bit = i * view.bits;
        const auto x = (raw[bit / 32] >> (bit % 32)) & mask_for(view.bits);
        result[i] = channel(view, x);
    }
    return result;
}

MemValue pack(const ArrayView& view, const MemValue& values) {
    MemValue result{};
    for (unsigned i = 0; i < view.channels; ++i) {
        const unsigned bit = i * view.bits;
        result[bit / 32] |= encode(view, values[i]) << (bit % 32);
    }
    return result;
}

Status sample(MemoryService& memory, const GlobalAccess& access, const TextureView& texture,
              Request req, Result& out) {
    const auto& view = texture.image;
    if (req.cube && !project_cube(req, view.layers))
        return Status::failure(Error(ErrorCode::kBadAddress, "invalid cubemap or direction"));
    req.layer = std::min(req.layer, view.layers - 1);
    Sampler sampler{memory, access, texture, req, out};
    const double max_lod = static_cast<double>(view.levels.size() - 1);
    const double bias = req.integer ? 0.0 : texture.sampler.mip_bias;
    const double lod = std::clamp(std::isnan(req.lod) ? 0.0 : req.lod + bias, 0.0, max_lod);
    const bool interpolate = texture.sampler.mip_filter == FilterMode::kLinear && !req.integer &&
                             req.gather < 0;
    const unsigned first = static_cast<unsigned>(interpolate ? lod : lod + 0.5);
    auto status = sampler.level(view.levels[first], out.value);
    if (status.ok() && interpolate && lod > first) {
        MemValue next{};
        status = sampler.level(view.levels[first + 1], next);
        mix(out.value, next, static_cast<float>(lod - first));
    }
    if (!out.resident) out.value = {};
    return status;
}

}  // namespace semu::array
