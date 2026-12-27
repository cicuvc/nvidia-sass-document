#include <semu/memory/array.hpp>

#include <cmath>
#include <cstring>

#include <semu/memory/memory_service.hpp>

#include "array_query.hpp"
#include "module_storage.hpp"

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

namespace {

// Address modes are PTX enum values. Clamp to edge differs from the
// legacy OpenGL half-border mode, which occupies slot 2.
unsigned address_enum(AddressMode mode) {
    switch (mode) {
        case AddressMode::kWrap:   return 0;
        case AddressMode::kMirror: return 1;
        case AddressMode::kClamp:  return 3;
        case AddressMode::kBorder: return 4;
    }
    return 0;
}

void descriptor(ModuleStorage& storage, std::uint64_t base,
                const ArrayView& view, bool texture) {
    // Offsets observed in ptxas output for single-attribute txq and suq.
    // Only install attributes with a defined value. Language-specific
    // channel enums cannot be inferred from a channel width alone.
    std::array<std::optional<std::uint32_t>, 13> slots{};
    const auto layers = view.layered || view.layers > 1 ? view.layers : 0;
    if (texture) {
        for (unsigned i = 0; i < 3; ++i) slots[3 + i] = address_enum(view.address[i]);
        slots[6] = view.filter == FilterMode::kLinear;
        slots[7] = view.normalized_coordinates;
        slots[8] = view.channel_data_type;
        slots[9] = view.channel_order;
        slots[10] = layers;
        slots[11] = view.levels.size() > 1 ? static_cast<unsigned>(view.levels.size()) : 0;
        slots[12] = 0;  // No multisampling in ArrayView.
    } else {
        slots[3] = view.channel_data_type;
        slots[4] = view.channel_order;
        slots[5] = view.surface_linear;
        slots[7] = layers;
    }
    // Combine adjacent fields so vectorized loads can span them.
    std::array<std::uint32_t, 13> values{};
    for (unsigned i = 0; i < slots.size();) {
        if (!slots[i]) { ++i; continue; }
        const unsigned begin = i;
        while (i < slots.size() && slots[i]) {
            values[i] = *slots[i];
            ++i;
        }
        const auto bytes = (i - begin) * sizeof(std::uint32_t);
        const auto* payload = reinterpret_cast<const std::uint8_t*>(values.data() + begin);
        storage.add(base + begin * 4, bytes, true, {payload, bytes});
    }
}

}  // namespace

void MemoryService::install_array_queries(Architecture arch, const ArrayBindings* views) {
    if (!module_ || !module_->array_queries) return;
    if (!launch_storage_) launch_storage_ = std::make_shared<ModuleStorage>();
    for (const auto* table : {&array_query::kTexture, &array_query::kSurface}) {
        if (!(module_->array_queries & table->flag)) continue;
        auto slot = arch == Architecture::kSm90 ? table->hopper_slot : table->blackwell_slot;
        std::memcpy(constant_.data() + slot, &table->base, sizeof(table->base));
        if (!views) continue;
        std::map<std::uint32_t, const ArrayView*> entries;
        for (const auto& [handle, view] : *views) {
            auto [it, fresh] = entries.try_emplace(handle * table->stride, &view);
            // Ambiguous after UIMAD wrap. Leave the entry unmapped rather
            // than alias the metadata of a different object.
            if (!fresh) it->second = nullptr;
        }
        for (const auto& [offset, view] : entries) {
            if (view) descriptor(*launch_storage_, table->base + offset, *view,
                                 table == &array_query::kTexture);
        }
    }
}

}  // namespace semu
