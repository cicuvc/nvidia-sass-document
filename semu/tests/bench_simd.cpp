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
#include "simd_polling.hpp"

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
    std::uint64_t instructions = 0;
    unsigned actual_workers = 1;
    std::vector<fx::PollDifference> polling{};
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
         MemoryConfig memory = {}, bool summary = false, bool allow_polling = false,
         std::string_view observe = {}) {
    if (allow_polling && (summary || workers != 1))
        throw std::invalid_argument("--allow-polling requires snapshots and one worker");
    std::vector<Series> series{{FastBackend::kScalar, "scalar"},
                               {FastBackend::kSimd, "simd"}};
    if (observe.empty()) {
        if (fast::llvm_available()) series.push_back({FastBackend::kLlvm, "llvm"});
    } else {
        // Recording instruction-level events disables block execution for
        // every backend. Time this shared dispatch path once per round.
        if (observe != "l1" && observe != "l2" && observe != "memory" &&
            observe != "race" && observe != "trace")
            throw std::invalid_argument("unknown observer");
        series.pop_back();
    }
    InterpreterResult reference;
    std::vector<std::uint8_t> reference_bytes;
    const auto probe_round = samples + 3;
    const auto rounds = probe_round + (allow_polling ? 1 : 0);
    for (unsigned round = 0; round < rounds; ++round) {
        const bool probe = round == probe_round;
        // Rotate the order to distribute thermal and background effects.
        // The extra untimed PC profile always runs scalar first.
        for (unsigned i = 0; i < series.size(); ++i) {
            auto& s = series[probe ? i : (i + round) % series.size()];
            auto opts = fx::options(s.backend);
            opts.fast_fp_fallback = policy;
            opts.worker_count = workers;
            opts.retain_cta_state = !summary;
            opts.collect_hotspots = probe;
            if (!observe.empty()) {
                opts.model.simulated_sm_count = 4;
                opts.model.deterministic_seed = 548;
                opts.report_trace = observe == "trace";
                if (observe == "l1" || observe == "memory")
                    opts.model.l1tex = L1TexMode::kTraceOnly;
                if (observe == "l2" || observe == "memory")
                    opts.model.l2 = L2Mode::kFunctionalEvents;
                if (observe == "race") opts.model.race = RaceMode::kReport;
            }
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
            const bool first = !round && !i;
            if (result.fault || (!first && (!fx::same_architectural_state(reference, result) ||
                                            global != reference_bytes))) {
                std::fprintf(stderr, "benchmark state mismatch on %s/%s, sample %u\n",
                             name.data(), s.name, round);
                return false;
            }
            if (!observe.empty() && !first &&
                (result.trace != reference.trace ||
                 result.memory_events.size() != reference.memory_events.size() ||
                 result.race_reports.size() != reference.race_reports.size())) {
                std::fprintf(stderr, "observation mismatch on %s, sample %u\n", name.data(), round);
                return false;
            }
            if (!round) {
                s.first_ms = ms;
                s.instructions = result.dynamic_instructions;
                s.actual_workers = result.workers;
            }
            const auto expected = allow_polling ? s.instructions : series.front().instructions;
            if (result.dynamic_instructions != expected) {
                std::fprintf(stderr, "issue count mismatch on %s/%s, sample %u, "
                             "expected %llu, got %llu\n", name.data(), s.name, round,
                             static_cast<unsigned long long>(expected),
                             static_cast<unsigned long long>(result.dynamic_instructions));
                return false;
            }
            if (probe) {
                std::uint64_t total = 0;
                for (const auto& entry : result.pc_hotspots) total += entry.second;
                if (!i) reference.pc_hotspots = result.pc_hotspots;
                auto diff = fx::polling_differences(k, reference.pc_hotspots, result.pc_hotspots);
                if (total != s.instructions || !diff) {
                    std::fprintf(stderr, "unexpected PC counts on %s/%s\n", name.data(), s.name);
                    return false;
                }
                s.polling = std::move(*diff);
                continue;
            }
            s.stats = result.fast_stats;
            if (!memory.global && s.backend != FastBackend::kScalar &&
                !s.stats.simd_instructions && !s.stats.jit_instructions) {
                std::fprintf(stderr, "no accelerated instructions on %s/%s\n",
                             name.data(), s.name);
                return false;
            }
            if (first) {
                reference = std::move(result);
                reference_bytes = std::move(global);
            }
            if (round >= 3) s.times.push_back(ms);
        }
    }
    double baseline = 0;
    for (auto& s : series) {
        std::sort(s.times.begin(), s.times.end());
        const double median = s.times[samples / 2];
        if (s.backend == FastBackend::kScalar) baseline = median;
        std::printf(
            "{\"workload\":\"%s\",\"backend\":\"%s\",\"workers\":%d,\"actual_workers\":%u,"
            "\"checked\":%s,\"cooperative\":%s,"
            "\"arch\":\"%s\",\"summary\":%s,\"coalesced_instructions\":%llu,\"broadcast_instructions\":%llu,"
            "\"grid\":%u,\"block\":%u,\"body\":%u,\"samples\":%u,"
            "\"warp_instructions\":%llu,\"simd_instructions\":%llu,"
            "\"jit_instructions\":%llu,\"first_ms\":%.6f,\"median_ms\":%.6f,"
            "\"p10_ms\":%.6f,\"p90_ms\":%.6f,\"ns_per_issue\":%.3f,"
            "\"speedup_vs_scalar\":%.3f",
            name.data(), s.name, workers, s.actual_workers,
            policy == FastFpFallback::kExceptional ? "true" : "false",
            env.cooperative_grid ? "true" : "false",
            architecture_info(k.architecture).name.data(),
            summary ? "true" : "false",
            static_cast<unsigned long long>(s.stats.coalesced_instructions),
            static_cast<unsigned long long>(s.stats.broadcast_instructions),
            env.grid[0], env.block[0], length, samples,
            static_cast<unsigned long long>(s.instructions),
            static_cast<unsigned long long>(s.stats.simd_instructions),
            static_cast<unsigned long long>(s.stats.jit_instructions),
            s.first_ms, median, s.times[(samples - 1) / 10], s.times[(samples - 1) * 9 / 10],
            1e6 * median / s.instructions, baseline / median);
        if (!observe.empty()) {
            std::printf(",\"observe\":\"%s\",\"memory_events\":%zu,\"trace_lines\":%zu,"
                        "\"race_reports\":%zu", observe.data(), reference.memory_events.size(),
                        reference.trace.size(), reference.race_reports.size());
        }
        if (allow_polling) {
            std::printf(",\"polling_differences\":[");
            const char* separator = "";
            for (const auto& d : s.polling) {
                std::printf("%s{\"pc\":%llu,\"scalar_visits\":%llu,\"visits\":%llu}", separator,
                            static_cast<unsigned long long>(d.pc),
                            static_cast<unsigned long long>(d.scalar_visits),
                            static_cast<unsigned long long>(d.visits));
                separator = ",";
            }
            std::printf("]");
        }
        std::printf("}\n");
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
bool replay_case(int argc, char** argv, bool summary, FastFpFallback policy, bool polling,
                 std::string_view observe) {
    LaunchEnv env;
    if (argc == 18 && std::string_view(argv[17]) == "--cooperative")
        env.cooperative_grid = true;
    else if (argc != 17)
        throw std::invalid_argument("use bench_simd.py for saved cases");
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
    for (unsigned i = 0; i < 3; ++i) {
        env.grid[i] = number(argv[5 + i], i == 0 ? INT32_MAX : 65535);
        env.block[i] = number(argv[8 + i], 1024);
        env.cluster[i] = number(argv[11 + i], 16);
    }
    const auto shared = number(argv[14], 1 << 20, 0);
    const auto workers = number(argv[15], 256);
    const auto samples = number(argv[16], 1000);
    return run(name, *kernel, env, workers, 0, samples, policy, {&global, &params, shared},
               summary, polling, observe);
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
        const bool summary = argc > 1 && std::string_view(argv[1]) == "--summary";
        const bool polling = argc > 1 && std::string_view(argv[1]) == "--allow-polling";
        if (summary || polling) {
            --argc;
            ++argv;
        }
        std::string_view observe;
        constexpr std::string_view prefix = "--observe=";
        if (argc > 1 && std::string_view(argv[1]).starts_with(prefix)) {
            observe = std::string_view(argv[1]).substr(prefix.size());
            if (observe.empty()) throw std::invalid_argument("missing observer");
            --argc;
            ++argv;
        }
        if (argc > 1 && std::string_view(argv[1]) == "--case")
            return replay_case(argc, argv, summary, policy, polling, observe) ? 0 : 1;
        if (summary || polling || !observe.empty())
            throw std::invalid_argument("expected --case");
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
