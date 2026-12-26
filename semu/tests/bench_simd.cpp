// End-to-end fast scalar vs SIMD vs (optional) ORC, including scheduling,
// plan construction and register marshaling. Decode and validation are untimed.
#include <semu/interpreter/fast.hpp>

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cstdio>
#include <string_view>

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

unsigned number(const char* text, unsigned upper) {
    unsigned v = 0;
    const auto end = text + std::char_traits<char>::length(text);
    auto [next, error] = std::from_chars(text, end, v);
    if (error != std::errc{} || end != next || v == 0 || v > upper)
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
    }
    words.push_back(fx::stop);
    return fx::kernel(words);
}

bool run(std::string_view name, const LaunchEnv& env, int workers,
         unsigned length, unsigned samples) {
    const auto k = workload(name, length);
    std::vector<Series> series{{FastBackend::kScalar, "scalar"},
                               {FastBackend::kSimd, "simd"}};
    if (fast::llvm_available()) series.push_back({FastBackend::kLlvm, "llvm"});
    InterpreterResult reference;
    for (unsigned round = 0; round < samples + 3; ++round) {
        // Rotate the order to distribute thermal and background effects.
        for (unsigned i = 0; i < series.size(); ++i) {
            auto& s = series[(i + round) % series.size()];
            auto opts = fx::options(s.backend);
            opts.worker_count = workers;
            opts.instruction_limit = 1ULL << 40;
            const auto begin = Clock::now();
            auto result = Interpreter::run_result(k, env, opts);
            const auto end = Clock::now();
            const double ms = std::chrono::duration<double, std::milli>(end - begin).count();
            if (result.fault ||
                (round + i && !fx::same_state(reference, result))) {
                std::fprintf(stderr, "benchmark mismatch on %s/%s, sample %u\n",
                             name.data(), s.name, round);
                return false;
            }
            s.stats = result.fast_stats;
            if (s.backend != FastBackend::kScalar &&
                !s.stats.simd_instructions && !s.stats.jit_instructions) {
                std::fprintf(stderr, "no accelerated instructions on %s/%s\n",
                             name.data(), s.name);
                return false;
            }
            if (!round && !i) reference = std::move(result);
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
            "\"grid\":%u,\"block\":%u,\"body\":%u,\"samples\":%u,"
            "\"warp_instructions\":%llu,\"simd_instructions\":%llu,"
            "\"jit_instructions\":%llu,\"first_ms\":%.6f,\"median_ms\":%.6f,"
            "\"p10_ms\":%.6f,\"p90_ms\":%.6f,\"ns_per_issue\":%.3f,"
            "\"speedup_vs_scalar\":%.3f}\n",
            name.data(), s.name, workers, env.grid[0], env.block[0], length, samples,
            static_cast<unsigned long long>(reference.dynamic_instructions),
            static_cast<unsigned long long>(s.stats.simd_instructions),
            static_cast<unsigned long long>(s.stats.jit_instructions),
            s.first_ms, median, s.times[(samples - 1) / 10], s.times[(samples - 1) * 9 / 10],
            1e6 * median / reference.dynamic_instructions, baseline / median);
    }
    return true;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc > 6) throw std::invalid_argument("too many arguments");
        LaunchEnv env;
        env.grid[0] = argc > 1 ? number(argv[1], 4096) : 8;
        env.block[0] = argc > 2 ? number(argv[2], 1024) : 128;
        const auto workers = argc > 3 ? number(argv[3], 256) : 1;
        const auto length = argc > 4 ? number(argv[4], 65536) : 512;
        const auto samples = argc > 5 ? number(argv[5], 1000) : 15;
        for (const auto name : {"fp32", "integer", "masked", "mixed"})
            if (!run(name, env, workers, length, samples)) return 1;
        return 0;
    } catch (const std::exception& err) {
        std::fprintf(stderr, "%s\nusage: %s [grid [block [workers [body [samples]]]]]\n",
                     err.what(), argv[0]);
        return 2;
    }
}
