#include <semu/context/interpreter_backend.hpp>

#include "warp_fixture.hpp"

#include <algorithm>
#include <cstring>
#include <fstream>
#include <iterator>

namespace {
using namespace semu;
using namespace semu_test;
using Bytes = std::vector<std::uint8_t>;

const char* smoke = SEMU_CONTEXT_SMOKE;
constexpr std::array modes{ExecutionMode::kPrecise, ExecutionMode::kFast,
                           ExecutionMode::kMechanism};

Bytes read_image(const char* path) {
    std::ifstream input(path, std::ios::binary);
    CHECK(input.good());
    return Bytes(std::istreambuf_iterator<char>{input}, {});
}

struct Sink final : IEventSink {
    bool emit(const BasicMemoryEvent& e) override {
        events.push_back(e);
        return !stop;
    }
    bool stop = false;
    std::vector<BasicMemoryEvent> events;
};

struct PeerInput final : IMemoryFabric {
    static constexpr auto base = 0x5000000000ull;
    static constexpr FabricEndpoint source{2, 1}, target{3, 0};
    unsigned reads = 0;

    std::optional<FabricAddress> route(FabricEndpoint from, std::uint64_t va,
                                       std::uint64_t bytes) const override {
        if (from != source || va < base || va - base >= 8 || bytes > 8 - (va - base))
            return std::nullopt;
        return FabricAddress{target, va - base};
    }
    Status transact(const FabricRequest& req, MemValue& out) override {
        if (req.destination.endpoint != target || req.kind != AccessKind::kLoad || req.bytes != 4)
            return Status::failure(Error::invalid_argument("unexpected peer transaction"));
        ++reads;
        out[0] = req.destination.address == 0 ? 0x3f800000 : 0x40000000;
        return Status::success();
    }
    Status fence(FabricEndpoint, AccessScope) override { return Status::success(); }
};

TEST(context_local_output_can_consume_a_peer_input) {
    PeerInput peer;
    RunOptions options;
    options.memory.endpoint = PeerInput::source;
    options.memory.fabric = &peer;
    auto context = Context::create(std::make_shared<InterpreterBackend>(options));
    auto& ctx = context.value();
    auto module = ctx.load_module(read_image(smoke));
    CHECK(module.ok());
    if (module.failed()) return;
    auto fn = ctx.function(module.value(), "k");
    CHECK(fn.ok());
    if (fn.failed()) return;
    auto output = ctx.memory().allocate(AddressSpace::kGlobal, 8).value();
    LaunchConfig cfg;
    cfg.block_x = 32;
    const auto result = ctx.launch(fn.value(), cfg, {
        KernelArg::integer(PeerInput::base), KernelArg::pointer(output), KernelArg::integer(2)});
    CHECK(result.ok());
    float values[2]{};
    CHECK(ctx.read(output, values, sizeof(values)).ok());
    CHECK(values[0] == 3 && values[1] == 5);
    CHECK_EQ(peer.reads, 2u);
}

TEST(context_reuses_allocations_and_preserves_launch_banks) {
    const auto cubin = read_image(smoke);
    for (const auto mode : modes) {
        RunOptions opts;
        opts.mode = mode;
        opts.model.simulated_sm_count = 7;
        auto engine = std::make_shared<InterpreterBackend>(opts);
        auto context = Context::create(engine);
        CHECK(context.ok());
        if (context.failed()) return;
        auto& ctx = context.value();
        auto module = ctx.load_module(cubin);
        CHECK(module.ok());
        if (module.failed()) return;
        auto fn = ctx.function(module.value(), "k");
        CHECK(fn.ok());
        if (fn.failed()) return;
        const auto arch = fn.value().kernel().architecture;
        const auto& abi = architecture_info(arch);
        const auto a = ctx.memory().allocate(AddressSpace::kGlobal, 16).value();
        // Leave an unmapped gap after a. Each lane independently resolves
        // its VA, so an immediately adjacent allocation would be readable.
        const auto b = ctx.memory().allocate(AddressSpace::kGlobal, 8, 64).value();
        CHECK(a.va > UINT32_MAX);
        const auto p = a.add(4).value();
        const float input[]{77, 1, 2, 55};
        CHECK(ctx.write(a, input, sizeof(input)).ok());
        LaunchConfig cfg;
        cfg.block_x = 32;
        cfg.extra_shared = 128;
        auto args = [](DevicePtr src, DevicePtr dst) {
            return std::vector{KernelArg::pointer(src), KernelArg::pointer(dst),
                               KernelArg::integer(2)};
        };
        CHECK(engine->last_result() == nullptr);
        Sink sink;
        ctx.set_event_sink(&sink);
        auto first = ctx.launch(fn.value(), cfg, args(p, b));
        CHECK(first.ok());
        if (first.failed()) {
            std::fprintf(stderr, "%s\n", first.take_error().describe().c_str());
            continue;
        }
        CHECK(first.value().has_shared && first.value().shared_views.empty());
        CHECK_EQ(ctx.memory().allocations().size(), 2u);
        CHECK(engine->last_result() && engine->last_result()->execution_mode == mode);
        CHECK_EQ(sink.events.size(), 1u);
        if (!sink.events.empty()) CHECK(sink.events.front().kind == EventKind::kLaunch);
        float out[4]{};
        CHECK(ctx.read(b, out, 8).ok());
        CHECK(out[0] == 3 && out[1] == 5);
        auto bank = first.value().param_bank;
        CHECK_EQ(bank[arch == Architecture::kSm90 ? 0x10c : 0x2d0], 7u);
        const auto grid_slot = arch == Architecture::kSm90 ? 0x30 : 0x140;
        const auto grid_id = [grid_slot](const auto& image) {
            std::uint64_t id{};
            std::memcpy(&id, image.data() + grid_slot, sizeof(id));
            return id;
        };
        CHECK_EQ(grid_id(bank), 1u);
        // Swap source and destination and preserve a custom driver slot.
        const auto sp = std::uint32_t{0xf00120};
        std::memcpy(bank.data() + abi.param_base, &b.va, sizeof(b.va));
        std::memcpy(bank.data() + abi.param_base + 8, &p.va, sizeof(p.va));
        std::memcpy(bank.data() + abi.stack_pointer, &sp, sizeof(sp));
        const auto custom_id = std::uint64_t{0x123456789abc};
        std::memcpy(bank.data() + grid_slot, &custom_id, sizeof(custom_id));
        auto second = ctx.launch(fn.value(), cfg, bank, ParamPackFormat::kFullBankImage);
        CHECK(second.ok());
        if (second.ok()) CHECK(second.value().param_bank == bank);
        CHECK(ctx.read(a, out, sizeof(out)).ok());
        CHECK(out[0] == 77 && out[1] == 7 && out[2] == 11 && out[3] == 55);
        // A pointer into an allocation can pass KPARAM validation while a
        // later lane's load overruns the end of the same allocation.
        const auto tail = a.add(12).value();
        CHECK(ctx.launch(fn.value(), cfg, args(tail, b)).failed());
        CHECK(engine->last_result() && engine->last_result()->fault.has_value());
        if (!sink.events.empty()) {
            CHECK(sink.events.back().kind == EventKind::kFault);
            CHECK(!sink.events.back().reason.empty());
        }
        const auto count = sink.events.size();
        sink.stop = true;
        CHECK(ctx.launch(fn.value(), cfg, args(tail, b)).failed());
        CHECK(ctx.event_stopped());
        CHECK_EQ(sink.events.size(), count + 1);
        sink.stop = false;
        ctx.debug_set_counters(ctx.debug_nonce(), 0xffffffffu);
        const auto resumed = ctx.launch(fn.value(), cfg, args(p, b));
        CHECK(resumed.ok());
        if (resumed.ok()) CHECK_EQ(grid_id(resumed.value().param_bank), 0x100000000ull);
        CHECK(!ctx.event_stopped());
        CHECK(!engine->last_result()->fault);
        CHECK(ctx.memory().free(a).ok());
        CHECK(ctx.launch(fn.value(), cfg, args(p, b)).failed());
        CHECK(!engine->last_result()->fault);
    }
}

TEST(runtime_global_rmw_is_linearizable_across_cta_workers) {
    RunOptions options;
    options.mode = ExecutionMode::kFast;
    options.worker_count = 4;
    InterpreterBackend backend(options);
    auto ctx = Context::create();
    auto& runtime = ctx.value();
    auto addr = runtime.memory().allocate(AddressSpace::kGlobal, 16).value();
    const auto lo = mov(2, static_cast<std::uint32_t>(addr.va));
    const auto hi = mov(3, static_cast<std::uint32_t>(addr.va >> 32));
    // ATOM.E.ADD PT, R5, [R2.64], R4
    const Word128 add{0x40205738a, 0xfca00001e0100};
    const auto kernel = program(Architecture::kSm120, {lo, hi, mov(4, 1), add, exit_word});
    Bytes bank(0x10000);
    BackendLaunchRequest request;
    request.kernel = &kernel;
    request.constant_bank = bank;
    request.config.block_x = 32;
    request.config.grid_x = 64;
    CHECK(backend.launch(request).failed());
    backend.bind_runtime(&runtime);
    CHECK(backend.launch(request).ok());
    auto* result = backend.last_result();
    CHECK(result && !result->fault);
    if (!result || result->fault) return;
    CHECK_EQ(result->workers, 4u);
    std::vector<unsigned> previous;
    for (const auto& cta : result->ctas)
        for (const auto& lane : cta.warps.front().threads)
            previous.push_back(lane.gpr[5]);
    std::sort(previous.begin(), previous.end());
    CHECK_EQ(previous.size(), 2048u);
    for (unsigned i = 0; i < previous.size(); ++i) CHECK_EQ(previous[i], i);
    std::uint32_t sum = 0;
    CHECK(runtime.read(addr, &sum, 4).ok());
    CHECK_EQ(sum, 2048u);

    // ATOMG.E.CAS.128 R16,[R2],R8,R12
    const Word128 cas{0x8021073a9, 0xfca00001ee90c};
    const auto wide = program(Architecture::kSm120,
        {lo, hi, mov(8, sum), mov(9, 0), mov(10, 0), mov(11, 0),
         mov(12, 5), mov(13, 6), mov(14, 7), mov(15, 8), cas, exit_word});
    request.kernel = &wide;
    CHECK(backend.launch(request).ok());
    std::array<unsigned, 4> words{};
    CHECK(runtime.read(addr, words.data(), 16).ok());
    CHECK((words == std::array{5u, 6u, 7u, 8u}));
    unsigned wins = 0;
    for (const auto& cta : backend.last_result()->ctas)
        for (const auto& lane : cta.warps.front().threads)
            wins += lane.gpr[16] == sum;
    CHECK_EQ(wins, 1u);
}

TEST(reject_ambiguous_storage) {
    auto context = Context::create();
    const auto k = program(Architecture::kSm90, {exit_word});
    BackendLaunchRequest request;
    request.kernel = &k;
    Bytes bank(0x10000);
    request.constant_bank = bank;
    for (unsigned i = 0; i < 4; ++i) {
        RunOptions options;
        if (i == 0) options.memory.global = &bank;
        if (i == 1) options.memory.params = &bank;
        if (i == 2) options.memory.constant0 = bank;
        if (i == 3) options.memory.shared_size = bank.size();
        InterpreterBackend backend(options);
        backend.bind_runtime(&context.value());
        CHECK(backend.launch(request).failed());
        CHECK(!backend.last_result());
    }
}

}  // namespace

int main(int argc, char** argv) {
    if (argc > 1) smoke = argv[1];
    return semu_test::run_all("semu-interpreter-backend");
}
