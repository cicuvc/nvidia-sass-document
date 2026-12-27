#include "warp_fixture.hpp"
#include "../src/memory/module_storage.hpp"

#include <bit>

namespace {
using namespace semu;
using namespace semu_test;

// nvcc 13.1 emits CALL.ABS.NOINC R10 for vprintf on all three targets.
// R4:R5 names a module string, R6:R7 points to the packed arguments.
constexpr Word128 call{0x000000000a007343, 0x000fea0003c00000};
constexpr unsigned args_base = 8;

Kernel printing(Architecture arch, const std::string& format, const std::string& name = "vprintf") {
    auto storage = std::make_shared<ModuleStorage>();
    const auto target = storage->bind_external(name);
    const auto base = ModuleStorage::kBase;
    std::vector<std::uint8_t> bytes(format.begin(), format.end());
    bytes.push_back(0);
    storage->add(base, bytes.size(), true, bytes);
    auto k = program(arch, {
        mov(10, static_cast<std::uint32_t>(target)), mov(11, target >> 32),
        mov(4, static_cast<std::uint32_t>(base)), mov(5, base >> 32),
        mov(6, args_base), mov(7, 0), call, exit_word,
    });
    k.globals = std::move(storage);
    return k;
}

void put(std::vector<std::uint8_t>& args, std::uint64_t value, unsigned bytes = 4) {
    while (args.size() % bytes) args.push_back(0xcc);
    for (unsigned i = 0; i < bytes; ++i)
        args.push_back(static_cast<std::uint8_t>(value >> (i * 8)));
}

TEST(device_printf_preserves_raw_bytes_and_argument_count_when_stepping) {
    for (auto arch : targets) {
        auto k = printing(arch, "%d %.2f %#llX %c%c");
        std::vector<std::uint8_t> image(args_base);
        put(image, 0x80000000);
        put(image, std::bit_cast<std::uint64_t>(-0.0), 8);
        put(image, UINT64_MAX, 8);
        put(image, 0xff);
        put(image, 0);
        std::string line = "-2147483648 -0.00 0XFFFFFFFFFFFFFFFF ";
        line += static_cast<char>(0xff);
        line += '\0';
        LaunchEnv env;
        env.grid[0] = 2;
        env.block[0] = 2;
        for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast, ExecutionMode::kMechanism}) {
            RunOptions options;
            options.mode = mode;
            options.worker_count = 2;
            options.memory.global = &image;
            const auto result = Interpreter::run_result(k, env, options);
            CHECK(!result.fault);
            CHECK_EQ(result.workers, 1u);
            CHECK(result.device_stdout == line + line + line + line);
            CHECK(!result.device_stdout_truncated);
            std::vector<CtaState> stepped;
            CHECK(Interpreter::step_consistent(k, env, options, &stepped));
            CHECK_EQ(stepped.size(), 2u);
            for (const auto& cta : stepped)
                for (unsigned lane = 0; lane < 2; ++lane)
                    CHECK_EQ(cta.warps.at(0).threads.at(lane).gpr[4], 5u);
        }
    }
}

TEST(device_printf_caps_arguments_and_bytes_across_lanes) {
    auto k = printing(Architecture::kSm90, "%*d");
    std::vector<std::uint8_t> image(args_base);
    put(image, 1u << 20);
    put(image, 5);
    RunOptions options;
    options.memory.global = &image;
    for (unsigned lanes : {1u, 2u}) {
        LaunchEnv env;
        env.block[0] = lanes;
        auto result = Interpreter::run_result(k, env, options);
        CHECK(!result.fault);
        CHECK_EQ(result.device_stdout.size(), 1u << 20);
        CHECK(result.device_stdout.ends_with(" 5"));
        CHECK_EQ(result.device_stdout_truncated, lanes == 2);
        CHECK_EQ(result.ctas.at(0).warps.at(0).threads.at(lanes - 1).gpr[4], 2u);
    }
    std::string format;
    image.resize(args_base);
    for (unsigned i = 0; i < 32; ++i) {
        format += "%u";
        put(image, 9);
    }
    k = printing(Architecture::kSm100, format + "%u");
    auto result = Interpreter::run_result(k, {}, options);
    CHECK(!result.fault);
    CHECK(result.device_stdout == std::string(32, '9') + "%u");
    CHECK_EQ(result.ctas.at(0).warps.at(0).threads.at(0).gpr[4], 32u);
}

TEST(device_printf_rejects_bad_strings_and_unrelated_calls) {
    for (auto arch : targets) {
        for (const auto& kernel : {printing(arch, "bad%n"), printing(arch, "oops", "vprintf_extra"),
                                   printing(arch, std::string(4096, 'a'))}) {
            auto result = Interpreter::run_result(kernel, {});
            CHECK(result.fault && result.fault->kind() == FaultKind::kUnsupportedInstruction);
            CHECK(result.device_stdout.empty());
        }
        const auto result = Interpreter::run_result(printing(arch, "unmapped %d"), {});
        CHECK(result.fault && result.fault->kind() == FaultKind::kIllegalMemoryAccess);
        CHECK(result.device_stdout.empty());
    }
}

}  // namespace
