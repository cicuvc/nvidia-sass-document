#pragma once

#include <algorithm>
#include <cstdint>
#include <optional>
#include <set>
#include <span>
#include <string>
#include <string_view>
#include <utility>

#include <semu/cubin/cubin.hpp>
#include <semu/memory/array.hpp>

namespace semu::array_ref {

// Observed in ptxas 13.1 and 13.4 for opaque PTX object references.
// These are symbol bindings, distinct from a .u64 texture-object handle
// passed by value in the ordinary argument buffer.
struct Kind {
    std::uint32_t relocation;
    std::uint32_t kparam_flags;
    std::uint32_t kparam_flags_v2;
    std::uint8_t symbol_type;
};
inline constexpr Kind kTexture{6, 0x1f600, 0x06000000, 10};    // R_CUDA_TEX_HEADER_INDEX
inline constexpr Kind kSampler{0x65, 0x1f800, 0x08000000, 11}; // R_CUDA_SAMP_HEADER_INDEX_0
inline constexpr Kind kSurface{0x34, 0x1f700, 0x07000000, 12}; // R_CUDA_SURF_HEADER_INDEX
inline constexpr Kind kKinds[]{kTexture, kSampler, kSurface};

struct Parameter {
    std::uint32_t ordinal;
    std::uint32_t index;
    std::uint8_t type;
};

// Slots are offsets in c[0]. The simulator uses the primary ELF symbol
// index for each object, making handles discoverable with semu inspect.
struct Headers {
    std::set<std::uint32_t> slots;
    std::set<std::uint32_t> local_symbols;
};

inline Status validate(const Kernel& kernel, std::span<const SymbolInfo> symbols,
                       std::span<const Parameter> refs, const Headers& headers,
                       bool independent) {
    const auto invalid = [&](std::string_view why) {
        return Status::failure(Error(ErrorCode::kBadCubin,
            "invalid array reference in " + kernel.symbol_name + ": " + std::string(why)));
    };
    std::uint64_t bytes = kernel.meta.cbank_param_size;
    std::set<std::uint32_t> ordinals;
    for (const auto& p : kernel.meta.params) {
        bytes = std::max(bytes, std::uint64_t(p.offset) + p.size);
        ordinals.insert(p.ordinal);
    }
    if (!headers.slots.empty() &&
        *headers.slots.begin() < architecture_info(kernel.architecture).param_base + bytes)
        return invalid("header overlaps launch data");

    std::set<std::uint32_t> indices;
    for (const auto& p : refs) {
        if (!p.index || p.index >= symbols.size() || !indices.insert(p.index).second ||
            !ordinals.insert(p.ordinal).second)
            return invalid("duplicate or invalid parameter index");
        const auto& symbol = symbols[p.index];
        if (symbol.type != p.type || symbol.shndx != kernel.text_section ||
            symbol.bind || symbol.name.empty() || symbol.value || symbol.size ||
            (!independent && p.type == kSampler.symbol_type))
            return invalid("parameter symbol mismatch");
    }
    for (const auto index : headers.local_symbols)
        if (!indices.contains(index)) return invalid("no matching opaque parameter");
    return Status::success();
}

// EIATTR_SAMPLER_INIT stores three address codes and one filter code.
// A 0xff byte leaves that field unspecified. A completely unspecified
// sampler is supplied by the caller. For partial initializers, unspecified
// fields use the same defaults as a dynamically bound ArrayView.
struct Initializer {
    std::optional<std::uint32_t> fields;
    std::optional<std::uint32_t> force;

    Status install(ArrayBindings& bindings, std::uint32_t index) const {
        const auto packed = fields.value_or(UINT32_MAX);
        if (packed == UINT32_MAX && !force) return Status::success();
        ArrayView state;
        state.levels.emplace_back().width = 1;
        for (unsigned axis = 0; axis < 3; ++axis) {
            switch ((packed >> (8 * axis)) & 0xff) {
                case 0: state.address[axis] = AddressMode::kWrap; break;
                case 1: state.address[axis] = AddressMode::kMirror; break;
                case 3: state.address[axis] = AddressMode::kClamp; break;
                case 4: state.address[axis] = AddressMode::kBorder; break;
                case 0xff: break;
                default:
                    return Status::failure(Error(ErrorCode::kUnsupportedMetadata,
                        "unsupported EIATTR_SAMPLER_INIT address mode"));
            }
        }
        const auto filter = packed >> 24;
        if ((filter > 1 && filter != 0xff) || force.value_or(0) > 1)
            return Status::failure(Error(ErrorCode::kBadCubin, "invalid sampler initializer"));
        if (filter == 1) state.filter = FilterMode::kLinear;
        state.force_unnormalized_coordinates = force.value_or(0);
        bindings.emplace(index, std::move(state));
        return Status::success();
    }
};

}  // namespace semu::array_ref
