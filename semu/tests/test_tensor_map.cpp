// L0 unit tests: tensor-map descriptor parsing + tile expansion (Phase 9).
#include <semu/tensor/tensor_map.hpp>

#include <cstdint>
#include <vector>

#include "test_framework.hpp"

using namespace semu;

namespace {

// Build a tiled-mode descriptor blob following the cutensormap layout
// (tools/tma_helper.py semantics).  Returns 128 bytes.
std::vector<std::uint8_t> build_tiled(
    std::uint32_t rank, std::uint32_t dtype, std::uint64_t base,
    const std::vector<std::uint64_t>& dims,
    const std::vector<std::uint64_t>& strides,
    const std::vector<std::uint32_t>& box,
    const std::vector<std::uint32_t>& elem,
    std::uint32_t swizzle = 0, std::uint32_t interleave = 0) {
    std::vector<std::uint8_t> b(128, 0);
    auto w32 = [&b](std::size_t off, std::uint32_t v) {
        b[off] = v & 0xff; b[off + 1] = (v >> 8) & 0xff;
        b[off + 2] = (v >> 16) & 0xff; b[off + 3] = (v >> 24) & 0xff;
    };
    w32(0, static_cast<std::uint32_t>(base & 0xffffffffu));      // w0
    w32(4, static_cast<std::uint32_t>(base >> 32));              // w1
    std::uint32_t w2 = (rank - 1) << 4;
    w2 |= (dtype << 7);
    w2 |= (interleave & 3) << 11;
    w2 |= (std::min(swizzle, 3u)) << 13;
    w2 |= (std::max(swizzle, 3u) - 3) << 19;
    w32(8, w2);  // w2 at byte offset 8.
    for (std::uint32_t i = 0; i + 1 < rank; ++i) {
        const std::uint64_t sd = strides[i];
        const std::uint32_t low =
            static_cast<std::uint32_t>((sd >> 4) & 0xffffffffu);
        w32(12 + 4 * i, low);  // w3+i: low 32 of stride/16
        b[28] |= static_cast<std::uint8_t>(((sd >> 36) & 0xF) << (4 * i));
    }
    for (std::uint32_t i = 0; i < rank; ++i)
        w32(32 + 4 * i, static_cast<std::uint32_t>(dims[i] - 1));
    std::uint32_t w13 = 0;
    for (std::uint32_t i = 0; i < rank; ++i)
        w13 |= ((elem[i] - 1) & 7) << (3 * i);
    w13 |= (box[0] - 1) << 24;
    w32(52, w13);
    for (std::uint32_t i = 1; i < rank; ++i)
        b[56 + i - 1] = static_cast<std::uint8_t>(box[i] - 1);
    return b;
}

}  // namespace

TEST(tensor_map_parse_tiled_2d) {
    auto blob = build_tiled(2, 6, 0x0BE00000ULL, {16, 16}, {32, 0}, {16, 8},
                            {1, 1});
    auto r = parse_tensor_map(blob.data());
    CHECK(r.ok());
    if (!r.ok()) return;
    const TensorMap& tm = r.value();
    CHECK(tm.rank == 2);
    CHECK(tm.dtype_code == 6);
    CHECK(tm.element_bytes == 2);
    CHECK(tm.base_addr == 0x0BE00000ULL);
    CHECK(tm.global_dims[0] == 16);
    CHECK(tm.global_dims[1] == 16);
    CHECK(tm.strides[0] == 32);
    CHECK(tm.box_dims[0] == 16);
    CHECK(tm.box_dims[1] == 8);
    CHECK(tm.element_strides[0] == 1);
    CHECK(tm.swizzle == 0);
    CHECK(tm.mode == TensorMapMode::kTiled);
}

TEST(tensor_map_parse_rank5) {
    auto blob = build_tiled(5, 2, 0x1000ULL, {16, 16, 8, 8, 8},
                            {32, 512, 4096, 32768, 0}, {8, 8, 8, 8, 8},
                            {1, 1, 1, 1, 1});
    auto r = parse_tensor_map(blob.data());
    CHECK(r.ok());
    if (!r.ok()) return;
    CHECK(r.value().rank == 5);
    CHECK(r.value().global_dims[4] == 8);
    CHECK(r.value().strides[1] == 512);
    CHECK(r.value().strides[2] == 4096);
    CHECK(r.value().strides[3] == 32768);
    CHECK(r.value().element_bytes == 4);
}

TEST(tensor_map_expand_2d_coords) {
    auto blob = build_tiled(2, 6, 0, {16, 16}, {32, 0}, {16, 8}, {1, 1});
    auto r = parse_tensor_map(blob.data());
    CHECK(r.ok());
    if (!r.ok()) return;
    std::uint32_t c[2] = {0, 0};
    auto a = expand_tile(r.value(), c);
    CHECK(a.ok());
    if (!a.ok()) return;
    CHECK(a.value().global.size() == 16u * 8u);
    CHECK(a.value().element_bytes == 2);
    CHECK(a.value().shared.size() == a.value().global.size());
    CHECK(a.value().global[0] == 0);
    CHECK(a.value().shared[0] == 0);
    CHECK(a.value().global[1] == 2);
    CHECK(a.value().shared[1] == 2);
    CHECK(a.value().global[8] == 32);     // row 1, col 0
    CHECK(a.value().shared[8] == 16);     // shared: 8 elems per row * 2B
    CHECK(!a.value().approximate);
    std::uint32_t c8[2] = {0, 8};
    auto a8 = expand_tile(r.value(), c8);
    CHECK(a8.ok());
    if (!a8.ok()) return;
    CHECK(a8.value().global[0] == 16);
    CHECK(a8.value().global[1] == 18);
    CHECK(a8.value().global[7] == 30);
}

TEST(tensor_map_expand_3d) {
    auto blob = build_tiled(3, 2, 0, {16, 16, 8}, {32, 16, 0}, {16, 8, 8},
                            {1, 1, 1});
    auto r = parse_tensor_map(blob.data());
    CHECK(r.ok());
    if (!r.ok()) return;
    std::uint32_t c[3] = {0, 0, 0};
    auto a = expand_tile(r.value(), c);
    CHECK(a.ok());
    if (!a.ok()) return;
    CHECK(a.value().global.size() == 16u * 8u * 8u);
    CHECK(a.value().global[1] == 4);   // element (0,0,1): 4 bytes
    CHECK(a.value().shared[1] == 4);
    CHECK(a.value().global[8] == 16);  // element (0,1,0): +16B stride
    CHECK(a.value().shared[8] == 32);  // 8 * 4B
}

TEST(tensor_map_swizzle_approximate) {
    auto blob = build_tiled(2, 6, 0, {16, 16}, {32, 0}, {16, 8}, {1, 1},
                            /*swizzle=*/2);
    auto r = parse_tensor_map(blob.data());
    CHECK(r.ok());
    if (!r.ok()) return;
    CHECK(r.value().swizzle == 2);
    std::uint32_t c[2] = {0, 0};
    auto a = expand_tile(r.value(), c);
    CHECK(a.ok());
    if (!a.ok()) return;
    CHECK(a.value().approximate);
}

TEST(interleaved_tiled_addresses_match_gb202) {
    // The source contained increasing u32s. These are the measured first
    // words of each 16-byte slice, with a 1-KiB aligned shared base.
    auto check = [](unsigned rank, std::vector<std::uint64_t> dims,
                    std::vector<std::uint64_t> strides, std::vector<unsigned> box,
                    std::vector<unsigned> steps, std::vector<unsigned> origin,
                    std::vector<unsigned> starts) {
        auto blob = build_tiled(rank, 2, 0, dims, strides, box, steps, 0, 1);
        auto map = parse_tensor_map(blob.data()).value();
        const auto result = expand_tma_tile(map, origin, 1024, 2048);
        CHECK(result.ok());
        const auto& tile = result.value();
        CHECK_EQ(tile.total_global_bytes, starts.size() * 16);
        CHECK_EQ(tile.shared.size(), starts.size() * 4);
        for (unsigned i = 0; i < tile.global.size(); ++i) {
            CHECK_EQ(tile.global[i], 4u * (starts[i / 4] + i % 4));
            CHECK_EQ(tile.shared[i], 4u * i);
        }
    };
    check(3, {8,6,4}, {256,2048}, {4,2,2}, {1,1,1}, {1,2,1},
          {644,648,652,656,1156,1160,1164,1168});
    check(3, {8,6,4}, {256,2048}, {4,2,2}, {2,1,1}, {1,2,1},
          {644,652,1156,1164});
    check(4, {4,2,2,2}, {128,512,2048}, {2,2,2,2}, {1,1,1,1}, {0,0,0,0},
          {0,4,32,36,512,516,544,548});
    check(5, {4,2,2,2,2}, {128,512,2048,8192}, {2,2,2,2,2}, {1,1,1,1,1}, {0,0,0,0,0},
          {0,4,32,36,128,132,160,164,2048,2052,2080,2084,2176,2180,2208,2212});
}

TEST(interleaved_im2col_wrap_and_channel_slice) {
    auto blob = build_tiled(3, 2, 0, {4,8,4}, {64,512}, {4,1,1}, {1,1,1}, 0, 1);
    auto map = parse_tensor_map(blob.data()).value();
    map.mode = TensorMapMode::kIm2col;
    map.channels_per_pixel = 4;
    map.pixels_per_column = 6;
    constexpr std::array origin{1u, 2u, 0u};
    auto tile = expand_im2col_tile(map, origin, 1024, 1120, 0);
    CHECK(tile.ok());
    constexpr std::array starts{36u, 40u, 44u, 160u, 164u, 168u};
    for (unsigned i = 0; i < starts.size(); ++i)
        CHECK_EQ(tile.value().global[4 * i], 4u * starts[i]);
    // The filter offset affects the sampled width but does not advance
    // the channel slice or change the wrap to the next batch.
    tile = expand_im2col_tile(map, origin, 1024, 1120, 1);
    CHECK(tile.ok());
    CHECK_EQ(tile.value().total_global_bytes, 80u);
    CHECK(tile.value().out_of_bounds[8]);
    CHECK_EQ(tile.value().global[12], 164u * 4);

    map.interleave = 2;
    map.swizzle = 1;
    map.channels_per_pixel = 8;
    tile = expand_im2col_tile(map, std::array{0u,1u,0u}, 1024, 1216, 0);
    CHECK(tile.ok());
    CHECK_EQ(tile.value().total_global_bytes, 192u);
    // The fifth pixel is on an odd 128-byte line. Each 32-byte group
    // swaps its two 16-byte halves independently.
    CHECK_EQ(tile.value().shared[32], 144u);
    CHECK_EQ(tile.value().shared[36], 128u);
    CHECK_EQ(tile.value().global[36], 148u * 4);
    map.strides[0] = 48;
    CHECK(expand_im2col_tile(map, origin, 0, 1024, 0).failed());
}

TEST(wide_im2col_gb202) {
    // cuTensorMapEncodeIm2colWide(U32, {16,12,4}, {64,768}, 0,0,4,8)
    // UTMALDG.3D.W at (0,6,1) with halo 2 and W offset 3. Captured
    // first word of each 64-byte unswizzled row, out-of-range pixels 0.
    auto blob = build_tiled(3, 2, 0, {16,12,4}, {64,768}, {4,1,1}, {1,1,1}, 2);
    blob[8] |= 1;
    blob[60] = 7;
    auto result = parse_tensor_map(blob.data(), TensorMapMode::kIm2colW);
    CHECK(result.ok());
    if (result.failed()) return;
    auto map = result.value();
    const std::array origin{0u,6u,1u};
    constexpr std::uint16_t packed = (3u << 11) | 2u;
    auto tile = expand_im2col_tile(map, origin, 1024, 2048, packed);
    CHECK(tile.ok());
    if (tile.failed()) return;
    constexpr std::array words{336u,352u,368u,0u,0u,0u,432u,448u,464u,480u};
    constexpr std::array rows{0u,64u,144u,208u,288u,352u,432u,496u,512u,576u};
    CHECK_EQ(tile.value().global.size(), 40u);
    CHECK_EQ(tile.value().total_global_bytes, 112u);
    for (unsigned i = 0; i < words.size(); ++i) {
        CHECK_EQ(tile.value().global[4 * i], words[i] * 4);
        CHECK_EQ(tile.value().shared[4 * i], rows[i]);
        CHECK_EQ(tile.value().out_of_bounds[4 * i], words[i] == 0);
    }
    // The row stride affects bounds even when the useful bytes fit.
    CHECK(expand_im2col_tile(map, origin, 1024, 1600, packed).failed());
    CHECK(expand_im2col_tile(map, origin, 1024, 2048, 512).failed());
    CHECK(parse_tensor_map(blob.data(), TensorMapMode::kTiled).failed());
    map.interleave = 1;
    CHECK(expand_im2col_tile(map, origin, 1024, 2048, packed).failed());
    map.interleave = 0;
    map.swizzle = 0;
    CHECK(expand_im2col_tile(map, origin, 1024, 2048, packed).failed());
}

TEST(wide_im2col_fixed_width_segments) {
    auto blob = build_tiled(5, 2, 0, {16,256,4,4,2}, {64,16384,65536,262144},
                            {4,1,1,1,1}, {1,1,1,1,1}, 3);
    blob[8] |= 1;
    blob[56] = 0xf3; blob[57] = 0xfe;  // lower -269
    blob[58] = 0x02; blob[59] = 0x01;  // upper +258
    auto parsed = parse_tensor_map(blob.data(), TensorMapMode::kIm2colW128);
    CHECK(parsed.ok());
    if (parsed.failed()) return;
    const auto& map = parsed.value();
    CHECK_EQ(map.pixel_lower[0], -269);
    CHECK_EQ(map.pixel_upper[0], 258);
    const std::array origin{0u,0u,1u,2u,0u};
    auto tile = expand_im2col_tile(map, origin, 0, 24576, 2);
    CHECK(tile.ok());
    if (tile.failed()) return;
    CHECK_EQ(tile.value().global.size(), 4u * 34u * 4u);
    for (unsigned i = 0; i < 4 * 34; ++i) {
        auto x = 32 * (i / 34) + i % 34;
        CHECK_EQ(tile.value().global[i * 4], 64u * x + 16384u + 131072u);
    }
    CHECK(expand_im2col_tile(map, origin, 0, 24576, 32).failed());
}

TEST(tensor_map_im2col_requires_pixel_coordinates) {
    auto blob = build_tiled(3, 6, 0, {16, 16, 16}, {256, 32, 0}, {4, 4, 4},
                            {1, 1, 1});
    blob[8] |= 0x1;  // im2col marker bit
    auto r = parse_tensor_map(blob.data());
    CHECK(r.ok());
    if (!r.ok()) return;
    CHECK(r.value().mode == TensorMapMode::kIm2col);
    std::uint32_t c[3] = {0, 0, 0};
    auto a = expand_tile(r.value(), c);
    CHECK(a.failed());  // the compatibility API only expands tiled descriptors
}

int main() {
    int failures = semu_test::run_all("semu-tensor-map");
    if (failures == 0) std::fprintf(stdout, "[  PASSED  ] all tensor-map tests\n");
    return failures == 0 ? 0 : 1;
}
