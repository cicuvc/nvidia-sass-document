#include "warp_fixture.hpp"
#include "../src/memory/module_storage.hpp"
#include "../src/memory/array_query.hpp"

#include <bit>
#include <cstring>
#include <algorithm>

namespace {
using namespace semu;
using namespace semu_test;

using Bytes = std::vector<std::uint8_t>;
constexpr auto sm120 = Architecture::kSm120;

// nvcc-compiled tex2D<float>(..., &resident), Rd and y both in R5.
// SM90 and SM100 also pass the LOD in R6.
constexpr Word128 sparse[] = {
    {0x2000040604057f60, 0x1f6c00099001ff},
    {0x28ff040604057f60, 0x116c00089001ff},
    {0x20ff04ff04057f60, 0x116c00081001ff},
};

std::uint32_t bits(float x) { return std::bit_cast<std::uint32_t>(x); }

struct Arrays {
    Bytes global = Bytes(256, 0xa5);
    ArrayBindings arrays;
    ArrayView& view = arrays[7];
    RunOptions options;

    Arrays() {
        view.kind = ChannelKind::kUint;
        view.bits = 8;
        view.levels.push_back({16, 4, 3, 1, 8});
        for (unsigned y = 0; y < 3; ++y)
            for (unsigned x = 0; x < 4; ++x)
                global[16 + y * 8 + x] = static_cast<std::uint8_t>(1 + x + 4 * y);
        options.memory.global = &global;
        options.memory.arrays = &arrays;
    }
};

TEST(array_layout_rejects_overflow_before_launch) {
    Arrays a;
    auto& level = a.view.levels.front();
    CHECK(a.view.validation_error().empty());
    level.row_pitch = 2;
    CHECK(!a.view.validation_error().empty());
    level.row_pitch = UINT64_MAX;
    CHECK(!a.view.validation_error().empty());
    level.row_pitch = 8;
    level.base = UINT64_MAX - 17;
    CHECK(!a.view.validation_error().empty());
    level.base = 0;
    a.view.layers = 2;
    level.slice_pitch = UINT64_MAX;
    const auto k = program(sm120, {exit_word});
    const auto result = Interpreter::run_result(k, {}, a.options);
    CHECK(result.fault && result.fault->kind() == FaultKind::kIllegalState);
    level.slice_pitch = 24;
    level.residency.resize(23);
    CHECK(!a.view.validation_error().empty());
    level.residency.resize(24);
    CHECK(a.view.validation_error().empty());
    a.view.filter = FilterMode::kLinear;
    CHECK(!a.view.validation_error().empty());
    a.view.kind = ChannelKind::kUnorm;
    CHECK(a.view.validation_error().empty());
}

TEST(volume_gradient_call_abi_handles_sparse_lanes_and_invalid_frames) {
    // ptxas 13.1 CALL.ABS.NOINC R6. R6:R7 is both the external address
    // on entry and part of the R5:R8 result after a synchronous return.
    constexpr Word128 call{0x0000000006007343, 0x034fea0003c00000};
    constexpr auto symbol = "__cuda_syscall_tex_grad_pred_3d_v4_u32_f32";
    for (auto arch : targets) {
        Arrays a;
        a.view.levels[0].residency.assign(12, 1);
        a.view.levels[0].residency[5] = 0;
        auto k = program(arch, {call, exit_word});
        k.globals = std::make_shared<ModuleStorage>();
        const auto address = k.globals->bind_external(symbol);
        const auto unknown = k.globals->bind_external(std::string(symbol) + "_unrecognized");
        LaunchEnv env;
        env.block = {2, 1, 1};
        for (unsigned test = 0; test < 3; ++test) {
            Interpreter sim(k, env, 1024, a.options);
            auto& w = sim.ctas().at(0).warps.at(0);
            for (unsigned lane = 0; lane < 2; ++lane) {
                auto& r = w.threads[lane].gpr;
                const auto target = test == 2 ? unknown : address;
                r[1] = test == 1 ? 0 : kStackPointer - 16;
                r[4] = 7;
                r[5] = 0;
                r[6] = static_cast<std::uint32_t>(target);
                r[7] = static_cast<std::uint32_t>(target >> 32);
                r[8] = bits(lane + 0.5f);
                r[9] = bits(1.5f);
                r[10] = bits(0.5f);
                r[12] = r[13] = r[14] = 0;
            }
            StepGroupFrame frame;
            sim.step_group(&frame, nullptr, nullptr);
            if (test) {
                CHECK(frame.fault);
                if (test == 2 && frame.fault)
                    CHECK(frame.fault->kind() == FaultKind::kUnsupportedInstruction);
                continue;
            }
            CHECK(!frame.fault);
            CHECK(w.threads[0].gpr[4] == 1 && w.threads[0].gpr[5] == 5);
            for (unsigned i = 4; i <= 8; ++i) CHECK(w.threads[1].gpr[i] == 0);
            CHECK(w.threads[0].pc == 16 && w.threads[1].pc == 16);
        }
    }
}

TEST(independent_sampler_keeps_texture_geometry_and_residency) {
    // tex.level.2d.v4.f32.f32 from CUDA 13.1 texmode_independent.
    constexpr Word128 words[]{
        {0x2000040604047f60, 0x000f6200099e0f06},
        {0x28ff040604047f60, 0x00216200089e0f06},
        {0x28ff040604047f60, 0x00116c00089e0f06},
    };
    for (unsigned i = 0; i < targets.size(); ++i) {
        Arrays a;
        a.view.normalized_coordinates = true;
        a.view.levels[0].residency.assign(12, 1);
        a.view.levels[0].residency[11] = 0;
        auto& state = a.arrays[9];
        state.levels.push_back({0, 1, 1, 1});
        state.address.fill(AddressMode::kBorder);
        state.border[0] = 43;
        auto k = program(targets[i], {words[i], exit_word});
        k.globals = std::make_shared<ModuleStorage>();
        k.globals->array_queries = array_query::kIndependent;
        for (unsigned test = 0; test < 6; ++test) {
            state.force_unnormalized_coordinates = test != 0;
            state.filter = test == 4 ? FilterMode::kLinear : FilterMode::kPoint;
            Interpreter sim(k, {}, 1024, a.options);
            auto& w = sim.ctas().at(0).warps.at(0);
            w.ur[4] = 7;
            w.ur[5] = test == 3 ? 10 : 9;
            auto& t = w.threads[0];
            t.gpr[4] = bits(test == 2 ? -1.f : test == 5 ? 3.5f : 1.25f);
            t.gpr[5] = bits(test == 5 ? 2.5f : 1.25f);
            t.gpr[6] = bits(0);
            StepGroupFrame frame;
            sim.step_group(&frame, nullptr, nullptr);
            // No sampler binding, or linear filtering on integer data.
            if (test == 3 || test == 4) {
                CHECK(frame.fault);
                continue;
            }
            CHECK(!frame.fault);
            // The normalized access hits the border. The forced access
            // uses the texture's own pitch, never the sampler's geometry.
            CHECK(t.gpr[4] == (test == 5 ? 0u : test == 1 ? 6u : 43u));
            CHECK(frame.accesses.size() == (test == 1 ? 1u : 0u));
        }
    }
}

TEST(texture_miss_predicate_mask_and_pitch) {
    Arrays a;
    LaunchEnv env;
    env.block = {3, 1, 1};
    a.view.levels[0].residency.assign(12, 1);
    a.view.levels[0].residency[5] = 0;
    for (unsigned i = 0; i < targets.size(); ++i) {
        WarpFixture f(targets[i], {sparse[i], exit_word}, env, a.options);
        f.w.ur[4] = 7;
        for (unsigned lane = 0; lane < 4; ++lane) {
            auto& t = f.w.threads[lane];
            t.gpr[4] = bits(lane + 0.25f);
            t.gpr[5] = bits(1.5f);
            t.pred[0] = lane != 1;
        }
        StepGroupFrame frame;
        f.engine.step_group(&frame, nullptr, nullptr);
        CHECK(!frame.fault);
        CHECK(frame.accesses.size() == 2);
        if (frame.accesses.size() == 2) {
            CHECK(frame.accesses[0].address == 24 && frame.accesses[0].width == 1);
            CHECK(frame.accesses[1].address == 26 && frame.accesses[1].lane == 2);
        }
        const auto& t = f.w.threads;
        CHECK(t[0].gpr[5] == 5 && !t[0].pred[0]);
        CHECK(t[1].gpr[5] == 0 && t[1].pred[0]);
        CHECK(t[2].gpr[5] == 7 && !t[2].pred[0]);
        CHECK(t[3].gpr[5] == bits(1.5f) && t[3].pred[0]);
    }
}

TEST(integer_texture_level_handles_hopper_and_blackwell_lod_codes) {
    // nvcc 13.1 tex.level.2d.v4.f32.s32. TLD.LL.CL R6, R4, R4, R6,
    // UR4 overwrites both the coordinates and the integer level.
    constexpr Word128 words[]{
        {0x2000040604047f66, 0x001f6c00099e2f06},
        {0x20ff040604047f66, 0x00116c00089e1f06},
        {0x20ff040604047f66, 0x00116c00089e1f06},
    };
    Arrays a;
    a.view.levels.push_back({64, 2, 1, 1});
    a.view.normalized_coordinates = true;
    a.global[65] = 19;
    for (unsigned i = 0; i < targets.size(); ++i) {
        for (int level : {-1, 0, 1, 2}) {
            WarpFixture f(targets[i], {words[i], exit_word}, {}, a.options);
            f.w.ur[4] = 7;
            auto& r = f.w.threads[0].gpr;
            r[4] = 1;
            r[5] = 0;
            r[6] = static_cast<std::uint32_t>(level);
            StepGroupFrame frame;
            f.engine.step_group(&frame, nullptr, nullptr);
            CHECK(!frame.fault && frame.accesses.size() == 1);
            CHECK(r[4] == (level <= 0 ? 2u : 19u));
        }
    }
}

TEST(gather_signed_offsets_use_separate_bytes) {
    // nvcc 13.1 tld4.r.2d.v4.f32.f32 with (-8, +7) in R8.
    // The lower output pair also starts at R8.
    for (auto arch : targets) {
        const Word128 word = arch == Architecture::kSm90
            ? Word128{0x200004080c087f63, 0x002f6600081e1f0a}
            : Word128{0x20ff04080c087f63, 0x002f6600081e1f0a};
        Arrays a;
        WarpFixture f(arch, {word, exit_word}, {}, a.options);
        f.w.ur[4] = 7;
        auto& r = f.w.threads[0].gpr;
        r[8] = 0xffffc7f8;
        r[12] = bits(9.5f);
        r[13] = bits(-6.5f);
        StepGroupFrame frame;
        f.engine.step_group(&frame, nullptr, nullptr);
        CHECK(!frame.fault && frame.accesses.size() == 4);
        CHECK(r[8] == 6 && r[9] == 7 && r[10] == 3 && r[11] == 2);
    }
}

TEST(texture_address_modes_and_filtered_footprint) {
    Arrays a;
    a.view.normalized_coordinates = true;
    a.view.border[0] = 31;
    auto sample = [&](float x, float y, unsigned reads) {
        WarpFixture f(sm120, {sparse[2], exit_word}, {}, a.options);
        f.w.ur[4] = 7;
        auto& t = f.w.threads[0];
        t.gpr[4] = bits(x);
        t.gpr[5] = bits(y);
        StepGroupFrame frame;
        f.engine.step_group(&frame, nullptr, nullptr);
        CHECK(!frame.fault && frame.accesses.size() == reads);
        return t.gpr[5];
    };
    a.view.address[0] = AddressMode::kClamp;
    CHECK(sample(-0.3f, 0, 1) == 1);
    a.view.address[0] = AddressMode::kMirror;
    CHECK(sample(-0.3f, 0, 1) == 2);
    CHECK(sample(1.5f, 0, 1) == 2);
    a.view.address[0] = AddressMode::kBorder;
    CHECK(sample(-0.3f, 0, 0) == 31);
    a.view.address[0] = AddressMode::kWrap;
    CHECK(sample(-0.3f, 0, 1) == 3);
    a.view.kind = ChannelKind::kSnorm;
    a.view.filter = FilterMode::kLinear;
    a.view.normalized_coordinates = false;
    a.global[16] = a.global[25] = 128;
    a.global[17] = a.global[24] = 127;
    CHECK(sample(1, 1, 4) == bits(0));
    CHECK(sample(0.5f, 0.5f, 1) == bits(-1));
    a.view.kind = ChannelKind::kSint;
    a.view.filter = FilterMode::kPoint;
    CHECK(sample(0, 0, 1) == 0xffffff80);
}

TEST(texture_half_results_use_both_destinations) {
    // Set RM16 or F16RM on the same three TEX words as the dependency
    // tests. R5 and R7 must retain their original values.
    constexpr Word128 words[]{
        {0x4000041410047f60, 0x002f6200099e8f06},
        {0x48ff041410047f60, 0x008f6200089e8f06},
        {0x40ff04ff04047f60, 0x008f6200081e8f06},
    };
    Arrays a;
    a.view.kind = ChannelKind::kFloat;
    a.view.channels = 4;
    a.view.bits = 32;
    a.view.levels[0] = {16, 1};
    constexpr float texel[]{1, -2, 0.5f, -1};
    std::memcpy(a.global.data() + 16, texel, sizeof(texel));
    for (unsigned i = 0; i < targets.size(); ++i) {
        WarpFixture f(targets[i], {words[i], exit_word}, {}, a.options);
        f.w.ur[4] = 7;
        auto& r = f.w.threads[0].gpr;
        r[5] = bits(0.25f);
        r[7] = 0x01234567;
        f.step();
        CHECK(r[4] == 0xc0003c00 && r[6] == 0xbc003800);
        CHECK(r[5] == bits(0.25f) && r[7] == 0x01234567);
    }
}

TEST(surface_out_of_bounds_and_fault_reporting) {
    // 2D read into R12 and write from R4, 16 bytes. The 1D trap reads R16.
    constexpr Word128 ignore{0x60ff0400100c7f99, 0x10f6800081ead00};
    constexpr Word128 write{0x60ff040410007f9d, 0x3e4000810ad00};
    constexpr Word128 trap{0x10ff040010047f99, 0x2f6200081ead00};
    constexpr Word128 near{0x68ff04000e057f99, 0x2f6e00081ea500};
    Arrays a;
    const auto before = a.global;
    WarpFixture f(sm120, {near, ignore, write, trap, exit_word}, {}, a.options);
    f.w.ur[4] = 7;
    auto& r = f.w.threads[0].gpr;
    r[14] = 64;
    r[15] = 1000;
    r[16] = UINT32_MAX;
    r[12] = 17;
    f.step();
    CHECK(r[5] == 0x0c0b);
    f.step(2);
    CHECK(r[12] == 0 && before == a.global);
    StepGroupFrame frame;
    f.engine.step_group(&frame, nullptr, nullptr);
    CHECK(frame.fault && frame.fault->kind() == FaultKind::kIllegalMemoryAccess);
    CHECK(frame.fault && frame.fault->pc() == 48);
    WarpFixture missing(sm120, {sparse[2], exit_word}, {}, a.options);
    missing.engine.step_group(&frame, nullptr, nullptr);
    CHECK(frame.fault && frame.fault->kind() == FaultKind::kIllegalMemoryAccess);
}

TEST(surface_aliases_texture_and_atomics_are_visible) {
    constexpr Word128 add{0x70ff040002007f9f, 0x11e40008114100};
    Arrays a;
    a.view.bits = 32;
    a.view.levels[0] = {16, 4, 3};
    a.arrays[8] = a.view;
    std::fill(a.global.begin(), a.global.end(), 0);
    LaunchEnv env;
    env.block = {32, 1, 1};
    WarpFixture f(sm120, {add, sparse[2], exit_word}, env, a.options);
    f.w.ur[4] = 7;
    for (auto& t : f.w.threads) {
        t.gpr[0] = 3;
        t.gpr[2] = 4;
        t.gpr[3] = 2;
        t.gpr[4] = bits(1.5f);
        t.gpr[5] = bits(2.5f);
    }
    StepGroupFrame frame;
    f.engine.step_group(&frame, nullptr, nullptr);
    CHECK(!frame.fault && frame.accesses.size() == 32);
    for (const auto& entry : frame.accesses) {
        CHECK(entry.address == 52 && entry.width == 4);
        CHECK(entry.atomic && entry.write);
    }
    f.w.ur[4] = 8;
    f.step();
    for (auto& t : f.w.threads) CHECK(t.gpr[5] == 96 && !t.pred[0]);
}

TEST(surface_strong_store_respects_sm_scope) {
    // Two CTAs issue the same SUST.STRONG.SM at x=y=0. A complete
    // overlap is atomic within its declared domain only.
    constexpr Word128 write{0x60ff040410007f9d, 0x3e4000810ad00};
    const auto kernel = program(sm120, {write, exit_word});
    Arrays a;
    a.view.bits = 32;
    a.view.levels[0] = {16, 4, 3};
    a.arrays[0] = a.view;
    a.options.model.race = RaceMode::kReport;
    LaunchEnv env;
    env.grid = {2, 1, 1};
    env.block = {1, 1, 1};
    for (unsigned sms : {1u, 2u}) {
        a.options.model.simulated_sm_count = sms;
        const auto r = Interpreter::run_result(kernel, env, a.options);
        CHECK(!r.fault);
        CHECK_EQ(r.race_reports.size(), sms - 1u);
        if (!r.race_reports.empty()) {
            const auto& race = r.race_reports.front();
            CHECK(race.first.mem_order == "strong" && race.first.scope == "sm");
            CHECK(race.overlap_begin == 16 && race.overlap_end == 32);
        }
    }
}

}  // namespace

int main() { return semu_test::run_all("semu-array"); }
