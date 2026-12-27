// CPU integration of runtime pointers, cluster DSMEM and __grid_constant__.
#include <semu/context/interpreter_backend.hpp>

#include "test_framework.hpp"

#include <array>
#include <cstring>
#include <fstream>
#include <iterator>

namespace {
using namespace semu;
using Bytes = std::vector<std::uint8_t>;
constexpr std::array targets{Architecture::kSm90, Architecture::kSm100, Architecture::kSm120};
constexpr unsigned blocks = 16, lanes = 32, n = blocks * lanes;

void run(ExecutionMode mode, char** paths) {
    RunOptions options;
    options.mode = mode;
    options.worker_count = 4;
    options.retain_cta_state = false;
    auto backend = std::make_shared<InterpreterBackend>(options);
    auto context = Context::create(backend);
    CHECK(context.ok());
    if (context.failed()) return;
    auto& ctx = context.value();
    const auto output = ctx.memory().allocate(AddressSpace::kGlobal, 4 * n).value();
    const auto counter = ctx.memory().allocate(AddressSpace::kGlobal, 8).value();
    Bytes frame(8 + 4 * lanes);
    std::memcpy(frame.data(), &output.va, 8);
    for (unsigned i = 0; i < lanes; ++i) {
        unsigned value = 1 + 3 * i;
        std::memcpy(frame.data() + 8 + 4 * i, &value, 4);
    }
    const std::vector args{KernelArg::raw(frame), KernelArg::pointer(counter),
                           KernelArg::pointer(counter.add(4).value())};
    LaunchConfig cfg;
    cfg.grid_x = blocks;
    cfg.block_x = lanes;
    cfg.extra_shared = 4 * lanes;

    // Retain all three functions after releasing the module handles.
    std::vector<Function> functions;
    for (unsigned i = 0; i < targets.size(); ++i) {
        std::ifstream file(paths[i], std::ios::binary);
        auto module = ctx.load_module(Bytes(std::istreambuf_iterator<char>{file}, {}));
        CHECK(module.ok());
        if (module.failed()) return;
        auto fn = ctx.function(module.value(), "update");
        CHECK(fn.ok());
        if (fn.failed()) return;
        CHECK(fn.value().kernel().architecture == targets[i]);
        CHECK_EQ(fn.value().meta().static_shared, 0u);
        CHECK(fn.value().meta().cluster_dims && (*fn.value().meta().cluster_dims)[0] == 2);
        functions.push_back(std::move(fn.value()));
    }
    unsigned launches = 0;
    for (const auto index : {0, 1, 2, 0}) {
        const auto& fn = functions[index];
        auto ran = ctx.launch(fn, cfg, args);
        CHECK(ran.ok());
        if (ran.failed()) {
            std::fprintf(stderr, "%s\n", ran.take_error().describe().c_str());
            if (auto* r = backend->last_result(); r && r->fault)
                std::fprintf(stderr, "%s\n", r->fault->to_report().c_str());
            return;
        }
        ++launches;
        const auto* r = backend->last_result();
        CHECK(r && !r->fault);
        if (!r) return;
        CHECK_EQ(r->workers, mode == ExecutionMode::kMechanism ? 1u : 4u);
        CHECK_EQ(ctx.memory().allocations().size(), 2u);
        CHECK_EQ(ran.value().layout.param_base, architecture_info(targets[index]).param_base);
        std::uint64_t grid_id{};
        const auto slot = targets[index] == Architecture::kSm90 ? 0x30 : 0x140;
        std::memcpy(&grid_id, ran.value().param_bank.data() + slot, sizeof(grid_id));
        CHECK_EQ(grid_id, launches);
        std::array<unsigned, n> observed{};
        unsigned count{};
        float sum{};
        CHECK(ctx.read(output, observed.data(), 4 * n).ok());
        CHECK(ctx.read(counter, &count, 4).ok());
        CHECK(ctx.read(counter.add(4).value(), &sum, 4).ok());
        CHECK_EQ(count, n * launches);
        CHECK_EQ(sum, 0.25f * n * launches);
        for (unsigned i = 0; i < n; ++i) {
            const auto expected = launches * (1 + 3 * (31 - i % lanes) + ((i / lanes) ^ 1));
            CHECK_EQ(observed[i], expected);
            if (observed[i] != expected) return;
        }
    }
}
}  // namespace

int main(int argc, char** argv) {
    if (argc != 4) return 2;
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast, ExecutionMode::kMechanism})
        run(mode, argv + 1);
    return semu_test::fail_count() ? 1 : 0;
}
