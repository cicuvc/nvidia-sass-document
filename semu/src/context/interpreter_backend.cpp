#include <semu/context/interpreter_backend.hpp>

#include "../memory/allocation.hpp"
#include "../memory/values.hpp"

#include <array>
#include <mutex>
#include <utility>

namespace semu {
namespace {

// The interpreter issues naturally aligned transactions of at most 16 bytes.
// Overlapping transactions therefore use the same lock, irrespective of
// width. In particular an RMW cannot interleave with a scalar load or store.
// No runtime allocation may be created or freed while a launch is running.
class RuntimeFabric final : public IMemoryFabric {
public:
    RuntimeFabric(IRuntimeServices& runtime, IMemoryFabric* peer)
        : runtime_(runtime), context_(dynamic_cast<const Context*>(&runtime)), peer_(peer) {}

    std::optional<FabricAddress> route(FabricEndpoint source, std::uint64_t address,
                                       std::uint64_t bytes) const override {
        if (context_) {
            // Inspect only allocation metadata. All data accesses use
            // runtime services, including accesses to interior pointers.
            if (auto* a = lookup(address)) {
                if (a->space != AddressSpace::kGlobal ||
                    !a->contains(address - a->base.va, bytes)) return std::nullopt;
                return FabricAddress{source, address};
            }
            return peer_ ? peer_->route(source, address, bytes) : std::nullopt;
        }
        // A v1 runtime without an allocation map checks the span on access.
        return FabricAddress{source, address};
    }

    Status transact(const FabricRequest& request, MemValue& result) override {
        const auto va = request.virtual_address;
        if (peer_ && context_ && !lookup(va)) return peer_->transact(request, result);
        const DevicePtr ptr{va};
        const auto bytes = request.bytes;
        DeviceAccess access{bytes, bytes, AddressSpace::kGlobal, AccessKind::kLoad, {}};
        std::array<std::uint8_t, sizeof(MemValue)> buffer{};
        // Other runtime implementations need not support concurrent calls.
        const auto index = context_ ? (va / sizeof(MemValue)) % locks_.size() : 0;
        std::lock_guard lock(locks_[index].mutex);
        if (request.kind != AccessKind::kStore) {
            auto st = runtime_.read_typed(ptr, buffer.data(), bytes, access);
            if (st.failed()) return st;
            result = mem::load(buffer.data(), bytes);
            if (request.kind == AccessKind::kLoad) return st;
        }
        // MemoryService validates the opcode, width and CAS operands before
        // calling the fabric. Use its arithmetic for FP and 128-bit atomics.
        const auto value = request.kind == AccessKind::kAtomic
            ? mem::reduce(request.atomic, bytes, result, request.value, &request.compare)
            : request.value;
        mem::store(buffer.data(), value, bytes);
        access.kind = AccessKind::kStore;
        return runtime_.write_typed(ptr, buffer.data(), bytes, access);
    }

    Status fence(FabricEndpoint source, AccessScope scope) override {
        return peer_ ? peer_->fence(source, scope) : Status::success();
    }

private:
    const Allocation* lookup(std::uint64_t va) const {
        return mem::find_containing(context_->memory().allocations(), va);
    }

    struct alignas(64) Stripe { std::mutex mutex; };
    IRuntimeServices& runtime_;
    const Context* context_;
    IMemoryFabric* peer_;
    std::array<Stripe, 256> locks_;
};

}  // namespace

InterpreterBackend::InterpreterBackend(RunOptions options) : options_(std::move(options)) {}

BackendResources InterpreterBackend::resources() const {
    // Start above the generic local and shared address windows. Module and
    // grid constants are in separate windows above 0x700000000000.
    return {0x1000000000ull, options_.model.simulated_sm_count, true};
}

Status InterpreterBackend::launch(const BackendLaunchRequest& request) {
    previous_.reset();
    if (!runtime_) return Status::failure(Error::illegal_state("no runtime bound"));
    if (!request.kernel || request.constant_bank.size() != 0x10000)
        return Status::failure(Error::invalid_argument("missing kernel or launch bank"));
    auto options = options_;
    auto& memory = options.memory;
    if (memory.has_global() || memory.params || !memory.constant0.empty() || memory.shared_size)
        return Status::failure(Error::invalid_argument(
            "Context supplies global storage, parameters, constant0 and shared size"));
    if (memory.fabric && !dynamic_cast<const Context*>(runtime_))
        return Status::failure(Error::not_supported("peer routing requires a Context allocation map"));

    const auto& cfg = request.config;
    LaunchEnv env;
    env.grid = {cfg.grid_x, cfg.grid_y, cfg.grid_z};
    env.block = {cfg.block_x, cfg.block_y, cfg.block_z};
    env.cooperative_grid = cfg.cooperative_grid;
    if (request.cluster) env.cluster = request.cluster->dims();
    const auto static_end = std::uint64_t{0x400} + request.kernel->meta.static_shared;
    if (static_end > kWindowBytes || cfg.extra_shared > kWindowBytes - static_end)
        return Status::failure(Error::out_of_range("shared window exceeds 24-bit address space"));
    // The default window rounds static storage up to SR_SMEMSIZE granularity.
    if (cfg.extra_shared) memory.shared_size = static_end + cfg.extra_shared;
    memory.constant0 = request.constant_bank;
    RuntimeFabric fabric(*runtime_, memory.fabric);
    memory.fabric = &fabric;

    BasicMemoryEvent event;
    event.kind = EventKind::kLaunch;
    event.domain = request.kernel_name;
    runtime_->emit_event(event);
    previous_ = InterpreterRegistry::default_impl()->run_result(*request.kernel, env, options);
    if (!previous_->fault) return Status::success();
    const auto& fault = *previous_->fault;
    event.kind = EventKind::kFault;
    event.pc = fault.pc().value_or(0);
    event.error = fault.code();
    event.reason = fault.to_report();
    runtime_->emit_event(event);
    return Status::failure(fault);
}

}  // namespace semu
