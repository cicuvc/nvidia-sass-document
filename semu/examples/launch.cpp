// Execute tests/m2_smoke.cubin, whose kernel k computes b[i] = a[i]*2 + 1.
#include <semu/cubin/cubin.hpp>
#include <semu/decoder/decoder.hpp>
#include <semu/interpreter/interpreter.hpp>

#include <bit>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <iterator>
#include <utility>
#include <vector>

namespace {
using Bytes = std::vector<std::uint8_t>;

template <class UInt>
void append(Bytes& output, UInt value) {
    for (unsigned i = 0; i < sizeof(value); ++i)
        output.push_back(static_cast<std::uint8_t>(value >> (i * 8)));
}

Bytes image(float first, float second) {
    Bytes data;
    for (float x : {1.f, 2.f, first, second})
        append(data, std::bit_cast<std::uint32_t>(x));
    return data;
}
}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        std::cerr << "usage: semu_example_launch tests/m2_smoke.cubin\n";
        return 2;
    }
    std::ifstream input(argv[1], std::ios::binary);
    if (!input) {
        std::cerr << "Cannot open " << argv[1] << '\n';
        return 1;
    }
    Bytes binary(std::istreambuf_iterator<char>{input}, {});
    auto module = semu::Module::load(std::move(binary));
    if (module.failed()) {
        std::cerr << module.take_error().describe() << '\n';
        return 1;
    }
    const auto* kernel = module.value().find_kernel("k");
    if (!kernel || kernel->predecoded.empty()) {
        std::cerr << "Expected a nonempty kernel named k\n";
        return 1;
    }
    const auto& decoder = semu::Decoder::instance(kernel->architecture);
    const auto& first = kernel->predecoded.front();
    std::cout << semu::architecture_info(decoder.architecture()).name << ' '
              << decoder.disassemble({first.lo, first.hi}, true) << '\n';

    // Parameter bytes start at offset zero in this vector. Pointer arguments
    // are offsets into the global image, independent of host addresses.
    Bytes params;
    append(params, std::uint64_t{0});
    append(params, std::uint64_t{8});
    append(params, std::uint32_t{2});
    semu::LaunchEnv env;
    env.block = {32, 1, 1};
    using enum semu::ExecutionMode;
    for (auto mode : {kPrecise, kFast, kMechanism}) {
        auto global = image(0, 0);
        semu::RunOptions options;
        options.mode = mode;
        options.memory.global = &global;
        options.memory.params = &params;
        options.retain_cta_state = false;
        auto result = semu::Interpreter::run_result(*kernel, env, options);
        if (result.fault) {
            std::cerr << result.fault->to_report() << '\n';
            return 1;
        }
        if (result.limit_reached || global != image(3, 5)) {
            std::cerr << "Kernel did not finish with the expected output\n";
            return 1;
        }
        std::cout << (mode == kPrecise ? "precise" : mode == kFast ? "fast" : "mechanism")
                  << "   b = [3, 5]   warp instructions = " << result.dynamic_instructions << '\n';
    }
}
