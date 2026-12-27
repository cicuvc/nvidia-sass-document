// Standalone CPU differential against the pinned SFU-Sim C API. See
// ../third_party/sfu_sim/README.md for the opt-in build and commands.
#include "../src/fp/mufu.hpp"
#include <mufu_model.h>

#include <algorithm>
#include <atomic>
#include <charconv>
#include <cstdint>
#include <cstdio>
#include <string_view>
#include <thread>
#include <vector>

namespace {
using namespace semu::fp;
using U32 = std::uint32_t;
using U64 = std::uint64_t;

template<class T>
bool compare(const char* name, MufuOp op, MufuFormat fmt, T (*reference)(T),
             bool full, unsigned jobs) {
    const bool exhaustive = full || sizeof(T) == 2;
    const U64 count = U64{1} << (exhaustive ? 8 * sizeof(T) : 20);
    constexpr U64 chunk = 1u << 16;
    std::atomic<U64> next{0}, errors{0}, first{U64{1} << 32};
    auto worker = [&] {
        U64 bad = 0, least = U64{1} << 32;
        for (;;) {
            const U64 begin = next.fetch_add(chunk, std::memory_order_relaxed);
            if (begin >= count) break;
            for (U64 i = begin; i < begin + chunk; ++i) {
                const U32 word = static_cast<U32>(i);
                const T bits = static_cast<T>(exhaustive ? word : word * 2654435761u);
                if (mufu(op, bits, fmt) != reference(bits)) {
                    ++bad;
                    least = std::min<U64>(least, bits);
                }
            }
        }
        errors.fetch_add(bad);
        auto prev = first.load();
        while (prev > least && !first.compare_exchange_weak(prev, least)) {}
    };
    {
        std::vector<std::jthread> threads;
        for (unsigned i = 1; i < jobs && i < count / chunk; ++i) threads.emplace_back(worker);
        worker();
    }
    std::printf("%-11s %llu checked, %llu mismatches", name,
                static_cast<unsigned long long>(count),
                static_cast<unsigned long long>(errors.load()));
    if (errors) {
        const auto x = static_cast<T>(first.load());
        std::printf(", first %08x, semu %08x, reference %08x",
                    U32{x}, mufu(op, x, fmt), U32{reference(x)});
    }
    std::puts("");
    std::fflush(stdout);
    return errors == 0;
}

}  // namespace

int main(int argc, char** argv) {
    bool full = false;
    unsigned jobs = 1;
    if (argc == 3 && std::string_view(argv[1]) == "--full") {
        const std::string_view n(argv[2]);
        const auto end = n.data() + n.size();
        const auto result = std::from_chars(n.data(), end, jobs);
        full = result.ec == std::errc{} && result.ptr == end && jobs && jobs <= 256;
    }
    if (argc != 1 && !full) {
        std::fprintf(stderr, "usage: %s [--full WORKERS]\n", argv[0]);
        return 2;
    }
    bool ok = true;
    auto check = [&](const char* name, MufuOp op, auto reference,
                     MufuFormat fmt = MufuFormat::F32) {
        ok &= compare(name, op, fmt, reference, full, jobs);
    };
    check("EX2.F16", MufuOp::Exp2, sfu_mufu_ex2_f16, MufuFormat::F16);
    check("TANH.F16", MufuOp::Tanh, sfu_mufu_tanh_f16, MufuFormat::F16);
    check("EX2.BF16", MufuOp::Exp2, sfu_mufu_ex2_bf16, MufuFormat::BF16);
    check("TANH.BF16", MufuOp::Tanh, sfu_mufu_tanh_bf16, MufuFormat::BF16);
    check("COS", MufuOp::Cos, sfu_mufu_cos);
    check("SIN", MufuOp::Sin, sfu_mufu_sin);
    check("EX2", MufuOp::Exp2, sfu_mufu_ex2);
    check("LG2", MufuOp::Log2, sfu_mufu_lg2);
    check("RCP", MufuOp::Reciprocal, sfu_mufu_rcp);
    check("RSQ", MufuOp::Rsqrt, sfu_mufu_rsq);
    check("SQRT", MufuOp::Sqrt, sfu_mufu_sqrt);
    check("TANH", MufuOp::Tanh, sfu_mufu_tanh);
    check("RCP64H", MufuOp::Reciprocal64H, sfu_mufu_rcp64h);
    check("RSQ64H", MufuOp::Rsqrt64H, sfu_mufu_rsq64h);
    return !ok;
}
