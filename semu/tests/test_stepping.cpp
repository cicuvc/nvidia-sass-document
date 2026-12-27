#include "warp_fixture.hpp"
#include "../src/memory/module_storage.hpp"

namespace {
using namespace semu;
using namespace semu_test;

constexpr Word128 add{0x40205738a, 0xfca00001e0100}; // ATOM.E.ADD PT, R5, [R2.64], R4

TEST(step_consistency_commits_flat_and_module_atomics_once) {
    for (auto arch : targets) {
        for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast, ExecutionMode::kMechanism}) {
            constexpr auto base = ModuleStorage::kBase;
            auto k = program(arch, {mov(4, 1), add, mov(3, base >> 32), add, exit_word});
            k.globals = std::make_shared<ModuleStorage>();
            // A replay cannot materialize this section just to check one word.
            k.globals->add(base, 1ull << 34, false, {});
            std::uint8_t value = 23;
            CHECK(k.globals->copy(base, nullptr, &value, 1).ok());
            std::vector<std::uint8_t> image{12, 0, 0, 0};
            RunOptions options;
            options.mode = mode;
            options.memory.global = &image;
            options.retain_cta_state = false;
            std::vector<CtaState> state;
            for (unsigned n = 0; n < 2; ++n) {
                CHECK(Interpreter::step_consistent(k, {}, options, &state));
                CHECK_EQ(image.at(0), 13 + n);
                CHECK(k.globals->copy(base, &value, nullptr, 1).ok());
                CHECK_EQ(value, 24 + n);
                CHECK_EQ(state.at(0).warps.at(0).threads[0].gpr[5], 23 + n);
            }
        }
    }
}

TEST(step_consistency_rejects_unreplayable_requests_before_issue) {
    struct Peer final : IMemoryFabric {
        mutable int calls = 0;
        std::optional<FabricAddress> route(FabricEndpoint, std::uint64_t address,
                                           std::uint64_t) const override {
            ++calls;
            return FabricAddress{{1, 0}, address};
        }
        Status transact(const FabricRequest&, MemValue&) override {
            ++calls;
            return Status::success();
        }
        Status fence(FabricEndpoint, AccessScope) override {
            ++calls;
            return Status::success();
        }
    } peer;
    const auto k = program(Architecture::kSm90, {mov(4, 1), add, exit_word});
    RunOptions options;
    std::vector<std::uint8_t> image(4);
    options.memory.global = &image;
    CHECK(!Interpreter::step_consistent(k, {}, options, nullptr));
    CHECK_EQ(image[0], 0u);
    std::vector<CtaState> state;
    options.memory.fabric = &peer;
    CHECK(!Interpreter::step_consistent(k, {}, options, &state));
    CHECK_EQ(peer.calls, 0);
    CHECK_EQ(image[0], 0u);
    options.memory.fabric = nullptr;
    options.instruction_limit = 1;
    CHECK(!Interpreter::step_consistent(k, {}, options, &state));
    CHECK(state.empty());
}

}  // namespace
