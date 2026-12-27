#pragma once

#include <array>

namespace semu {

// A warp moves one contiguous rectangle in a 32-row TMEM partition.
// PACK16BIT and EXPAND16BIT double its columns without changing the
// number of 32-bit words in each active lane's register group.
struct TmemTransfer {
    unsigned words;
    unsigned rows;
    unsigned columns;

    static constexpr TmemTransfer shape(unsigned layout, unsigned num, bool packed) {
        // 16dp128b, 16dp256b, 32dp32b, 16dp64b and two split 16dp32b half-warps.
        constexpr std::array words_per_unit{2u, 4u, 1u, 1u, 1u, 1u};
        if (layout >= words_per_unit.size() || num > 7) return {};
        const auto count = words_per_unit[layout] << num;
        const auto width = count * (layout <= 3 && layout != 2 ? 2u : 1u);
        return {count, layout == 2 ? 32u : 16u, width * (packed ? 2u : 1u)};
    }
};

// UTCCP's mode combines the tile size and multicast fan-out. It
// determines traffic on the shared source independently of the number
// of destination rows. Compressed elements still occupy 16-byte blocks.
struct TmemCopy {
    unsigned source_rows;
    unsigned destination_rows;
    unsigned words;

    static constexpr TmemCopy shape(unsigned mode) {
        constexpr std::array heights{128u, 0u, 4u, 128u, 64u, 64u, 32u};
        if (mode >= heights.size() || !heights[mode]) return {};
        return {heights[mode], mode == 2 ? 4u : 128u, mode <= 2 ? 8u : 4u};
    }

    constexpr unsigned shared_bytes() const { return source_rows * words * 4; }
};

}  // namespace semu
