// End-to-end fast scalar vs SIMD vs (optional) ORC, including scheduling,
// plan construction and register marshaling. Decode and validation are untimed.
#include <semu/interpreter/fast.hpp>

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string_view>

#include <semu/cubin/cubin.hpp>

#include "simd_fixture.hpp"

namespace {

namespace fx = semu_test::simd;
using namespace semu;
using Clock = std::chrono::steady_clock;

struct Series {
    FastBackend backend;
    const char* name;
    double first_ms = 0;
    std::vector<double> times{};
    FastExecutionStats stats{};
};

unsigned number(const char* text, unsigned upper, unsigned lower = 1) {
    unsigned v = 0;
    const auto end = text + std::char_traits<char>::length(text);
    auto [next, error] = std::from_chars(text, end, v);
    if (error != std::errc{} || end != next || v < lower || v > upper)
        throw std::invalid_argument("argument out of range");
    return v;
}

Kernel workload(std::string_view name, unsigned length) {
    std::vector<Word128> words{
        fx::tid, fx::lt13, fx::one, fx::half, fx::two, fx::from_tid};
    for (unsigned i = 0; i < length; ++i) {
        if (name == "fp32") words.push_back(fx::fma);
        if (name == "integer") words.push_back(i % 2 ? fx::mad : fx::add);
        if (name == "masked") words.push_back(i % 2 ? fx::pred_fma : fx::pred_add);
        if (name == "mixed") words.push_back(i % 4 ? fx::fma : fx::add);
        if (name == "half") {
            // F2FP.F16.F32.PACK_AB R3,R1,R3, HADD2.F32 R3,-RZ,R3.H0_H0
            words.push_back(i % 2 ? Word128{0x20000003ff037230, 0x000fca0000004100}
                                  : Word128{0x000000030103723e, 0x000fca00000000ff});
        }
        if (name == "bf16") {
            // F2FP.BF16.F32.PACK_AB R3,R3,R2, LOP3 R3,R3,0xffff0000,RZ,AND
            words.push_back(i % 2 ? Word128{0xffff000003037812, 0x000fca00078ec0ff}
                                  : Word128{0x000000020303723e, 0x000fca00000010ff});
        }
    }
    words.push_back(fx::stop);
    return fx::kernel(words);
}

bool run(std::string_view name, const Kernel& k, const LaunchEnv& env, int workers,
         unsigned length, unsigned samples, FastFpFallback policy,
         MemoryConfig memory = {}, bool summary = false) {
    std::vector<Series> series{{FastBackend::kScalar, "scalar"},
                               {FastBackend::kSimd, "simd"}};
    if (fast::llvm_available()) series.push_back({FastBackend::kLlvm, "llvm"});
    InterpreterResult reference;
    std::vector<std::uint8_t> reference_bytes;
    for (unsigned round = 0; round < samples + 3; ++round) {
        // Rotate the order to distribute thermal and background effects.
        for (unsigned i = 0; i < series.size(); ++i) {
            auto& s = series[(i + round) % series.size()];
            auto opts = fx::options(s.backend);
            opts.fast_fp_fallback = policy;
            opts.worker_count = workers;
            opts.retain_cta_state = !summary;
            opts.instruction_limit = 1ULL << 40;
            std::vector<std::uint8_t> global;
            if (memory.global) {
                global = *memory.global;
                opts.memory = memory;
                opts.memory.global = &global;
            }
            const auto begin = Clock::now();
            auto result = Interpreter::run_result(k, env, opts);
            const auto end = Clock::now();
            const double ms = std::chrono::duration<double, std::milli>(end - begin).count();
            if (result.fault || (round + i &&
                (!fx::same_state(reference, result) || global != reference_bytes))) {
                std::fprintf(stderr, "benchmark mismatch on %s/%s, sample %u\n",
                             name.data(), s.name, round);
                return false;
            }
            s.stats = result.fast_stats;
            if (!memory.global && s.backend != FastBackend::kScalar &&
                !s.stats.simd_instructions && !s.stats.jit_instructions) {
                std::fprintf(stderr, "no accelerated instructions on %s/%s\n",
                             name.data(), s.name);
                return false;
            }
            if (!round && !i) {
                reference = std::move(result);
                reference_bytes = std::move(global);
            }
            if (!round) s.first_ms = ms;
            if (round >= 3) s.times.push_back(ms);
        }
    }
    double baseline = 0;
    for (auto& s : series) {
        std::sort(s.times.begin(), s.times.end());
        const double median = s.times[samples / 2];
        if (s.backend == FastBackend::kScalar) baseline = median;
        std::printf(
            "{\"workload\":\"%s\",\"backend\":\"%s\",\"workers\":%d,"
            "\"checked\":%s,"
            "\"arch\":\"%s\",\"summary\":%s,\"coalesced_instructions\":%llu,\"broadcast_instructions\":%llu,"
            "\"grid\":%u,\"block\":%u,\"body\":%u,\"samples\":%u,"
            "\"warp_instructions\":%llu,\"simd_instructions\":%llu,"
            "\"jit_instructions\":%llu,\"first_ms\":%.6f,\"median_ms\":%.6f,"
            "\"p10_ms\":%.6f,\"p90_ms\":%.6f,\"ns_per_issue\":%.3f,"
            "\"speedup_vs_scalar\":%.3f}\n",
            name.data(), s.name, workers, policy == FastFpFallback::kExceptional ? "true" : "false",
            architecture_info(k.architecture).name.data(),
            summary ? "true" : "false",
            static_cast<unsigned long long>(s.stats.coalesced_instructions),
            static_cast<unsigned long long>(s.stats.broadcast_instructions),
            env.grid[0], env.block[0], length, samples,
            static_cast<unsigned long long>(reference.dynamic_instructions),
            static_cast<unsigned long long>(s.stats.simd_instructions),
            static_cast<unsigned long long>(s.stats.jit_instructions),
            s.first_ms, median, s.times[(samples - 1) / 10], s.times[(samples - 1) * 9 / 10],
            1e6 * median / reference.dynamic_instructions, baseline / median);
    }
    return true;
}

std::vector<std::uint8_t> binary(const std::filesystem::path& path) {
    std::ifstream file(path, std::ios::binary);
    if (!file) throw std::runtime_error("cannot open " + path.string());
    return {std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
}

// bench_simd.py parses the replay manifest and validates expected.bin with
// the same helper as the Triton correctness suite. Keep that dependency out
// of the standalone C++ benchmark and the timed launch loop.
bool replay_case(int argc, char** argv, bool summary, FastFpFallback policy) {
    if (argc != 17) throw std::invalid_argument("use bench_simd.py for saved cases");
    const auto path = std::filesystem::path(argv[2]);
    const std::string_view name(argv[3]);
    if (name.find_first_not_of("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_.$")
        != std::string_view::npos) throw std::invalid_argument("invalid symbol");
    auto image = Module::load(binary(path / "kernel.cubin"));
    if (image.failed()) throw std::runtime_error(image.take_error().describe());
    const auto* kernel = image.value().find_kernel(std::string(name));
    if (!kernel) throw std::invalid_argument("unknown symbol");
    auto global = binary(path / "initial.bin");
    std::vector<std::uint8_t> params;
    std::string_view hex(argv[4]);
    while (!hex.empty()) {
        if (hex.size() < 2) throw std::invalid_argument("short hex parameter");
        std::uint8_t byte = 0;
        auto [end, ec] = std::from_chars(hex.data(), hex.data() + 2, byte, 16);
        if (ec != std::errc{} || end != hex.data() + 2)
            throw std::invalid_argument("invalid parameter");
        params.push_back(byte);
        hex.remove_prefix(2);
    }
    LaunchEnv env;
    for (unsigned i = 0; i < 3; ++i) {
        env.grid[i] = number(argv[5 + i], 65535);
        env.block[i] = number(argv[8 + i], 1024);
        env.cluster[i] = number(argv[11 + i], 16);
    }
    const auto shared = number(argv[14], 1 << 20, 0);
    const auto workers = number(argv[15], 256);
    const auto samples = number(argv[16], 1000);
    return run(name, *kernel, env, workers, 0, samples, policy, {&global, &params, shared}, summary);
}

}  // namespace

int main(int argc, char** argv) {
    const auto executable = argv[0];
    try {
        auto policy = FastFpFallback::kNone;
        if (argc > 1 && std::string_view(argv[1]) == "--checked") {
            policy = FastFpFallback::kExceptional;
            --argc;
            ++argv;
        }
        if (argc > 1 && std::string_view(argv[1]) == "--case")
            return replay_case(argc, argv, false, policy) ? 0 : 1;
        if (argc > 2 && std::string_view(argv[1]) == "--summary" &&
            std::string_view(argv[2]) == "--case")
            return replay_case(argc - 1, argv + 1, true, policy) ? 0 : 1;
        if (argc > 6) throw std::invalid_argument("too many arguments");
        LaunchEnv env;
        env.grid[0] = argc > 1 ? number(argv[1], 4096) : 8;
        env.block[0] = argc > 2 ? number(argv[2], 1024) : 128;
        const auto workers = argc > 3 ? number(argv[3], 256) : 1;
        const auto length = argc > 4 ? number(argv[4], 65536) : 512;
        const auto samples = argc > 5 ? number(argv[5], 1000) : 15;
        for (const auto name : {"fp32", "integer", "masked", "mixed", "half", "bf16"})
            if (!run(name, workload(name, length), env, workers, length, samples, policy)) return 1;
        return 0;
    } catch (const std::exception& err) {
        std::fprintf(stderr, "%s\nusage: %s [--checked] [grid [block [workers [body [samples]]]]]\n",
                     err.what(), executable);
        return 2;
    }
}
