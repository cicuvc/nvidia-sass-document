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

}  // namespace semu
