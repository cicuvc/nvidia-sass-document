#pragma once

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <string_view>
#include <utility>

#include <semu/memory/array.hpp>

namespace semu::cli {

inline bool parse_array(std::string_view spec, ArrayBindings& arrays) {
    auto number = [](std::string_view s, auto& value) {
        if (s.empty()) return false;
        const auto end = s.data() + s.size();
        const auto parsed = std::from_chars(s.data(), end, value);
        return parsed.ec == std::errc{} && parsed.ptr == end;
    };
    auto next = [&]() {
        const auto at = spec.find(',');
        const auto item = spec.substr(0, at);
        spec = at == spec.npos ? std::string_view{} : spec.substr(at + 1);
        return item;
    };
    if (spec.empty() || spec.back() == ',') return false;
    std::uint32_t handle;
    ArrayView view;
    auto& first = view.levels.emplace_back();
    if (!number(next(), handle) || !number(next(), first.base)) return false;
    auto format = next();
    if (format.empty()) return false;
    const auto x = format.find('x');
    if (x != format.npos) {
        if (!number(format.substr(x + 1), view.channels)) return false;
        format = format.substr(0, x);
    }
    const auto at = format.find_first_of("0123456789");
    if (at == format.npos || !number(format.substr(at), view.bits)) return false;
    auto name = format.substr(0, at);
    if (name == "f") view.kind = ChannelKind::kFloat;
    else if (name == "u") view.kind = ChannelKind::kUint;
    else if (name == "s") view.kind = ChannelKind::kSint;
    else if (name == "unorm") view.kind = ChannelKind::kUnorm;
    else if (name == "snorm") view.kind = ChannelKind::kSnorm;
    else return false;
    if (!number(next(), first.width) || !number(next(), first.height) ||
        !number(next(), first.depth)) return false;
    while (!spec.empty()) {
        auto opt = next();
        auto& level = view.levels.back();
        if (opt == "linear") view.filter = FilterMode::kLinear;
        else if (opt == "mip-linear") view.mip_filter = FilterMode::kLinear;
        else if (opt == "normalized") view.normalized_coordinates = true;
        else if (opt == "force-unnormalized") view.force_unnormalized_coordinates = true;
        else if (opt == "wrap") view.address.fill(AddressMode::kWrap);
        else if (opt == "mirror") view.address.fill(AddressMode::kMirror);
        else if (opt == "border") view.address.fill(AddressMode::kBorder);
        else if (opt == "clamp") view.address.fill(AddressMode::kClamp);
        else if (opt == "linear-memory") view.surface_linear = true;
        else if (opt.starts_with("channel-type=")) {
            if (!number(opt.substr(13), view.channel_data_type.emplace())) return false;
        } else if (opt.starts_with("channel-order=")) {
            if (!number(opt.substr(14), view.channel_order.emplace())) return false;
        } else if (opt.starts_with("layers=")) {
            if (!number(opt.substr(7), view.layers)) return false;
            view.layered = true;
        } else if (opt.starts_with("pitch=")) {
            if (!number(opt.substr(6), level.row_pitch)) return false;
        } else if (opt.starts_with("slice=")) {
            if (!number(opt.substr(6), level.slice_pitch)) return false;
        } else if (opt.starts_with("mip=")) {
            ArrayLevel mip;
            if (!number(opt.substr(4), mip.base) || view.levels.size() >= 32) return false;
            mip.width = std::max(1u, level.width / 2);
            mip.height = std::max(1u, level.height / 2);
            mip.depth = std::max(1u, level.depth / 2);
            view.levels.push_back(mip);
        } else return false;
    }
    return view.validation_error().empty() && arrays.emplace(handle, std::move(view)).second;
}

}  // namespace semu::cli
