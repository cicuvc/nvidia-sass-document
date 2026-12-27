// Per-launch storage, warp initialization and CTA slot reuse.
#include "host_workers.hpp"
#include "launch_support.hpp"
#include "windows.hpp"

#include <algorithm>

namespace semu {
namespace {

// The submitting thread owns these objects until all workers have joined.
// Use an empty owner so borrowing a pointer needs no control-block allocation.
template<class T>
std::shared_ptr<T> borrow(T* ptr) {
    return std::shared_ptr<T>(std::shared_ptr<T>{}, ptr);
}

// Debugger construction and single-worker fallbacks may receive a different
// requested count. Cluster address translation uses the real count.
RunOptions worker_options(RunOptions options, int workers) {
    options.worker_count = workers;
    return options;
}

}  // namespace

namespace launch {

std::uint64_t shared_window(const Kernel& kernel, const MemoryConfig& config) {
    if (config.shared_size) return config.shared_size;
    // A zero option asks for the driver-provided window. Static symbols
    // start after the reserved ABI area. SR_SMEMSIZE reports a 128B multiple.
    const auto top = std::uint64_t{0x400} + kernel.meta.static_shared;
    return (top + 127) & ~std::uint64_t{127};
}

std::shared_ptr<MemoryService> make_memory(const Kernel& kernel,
                                          const LaunchEnv& env,
                                          const RunOptions& options) {
    const auto& config = options.memory;
    LaunchConstants launch{env.grid, env.block, env.cluster, kernel.meta.static_shared};
    // shared_size describes the entire byte-addressable CTA window.
    const auto static_end = std::uint64_t{0x400} + kernel.meta.static_shared;
    if (!config.shared_size)
        launch.static_shared = static_cast<std::uint32_t>(shared_window(kernel, config) - 0x400);
    else if (config.shared_size > static_end)
        launch.dynamic_shared = static_cast<std::uint32_t>(config.shared_size - static_end);
    launch.sm_count = std::max(options.model.simulated_sm_count, 1u);
    launch.cooperative_grid = env.cooperative_grid;
    std::span<const std::uint8_t> params;
    if (config.params) params = *config.params;
    auto memory = std::make_shared<MemoryService>(kernel, launch, params);
    if (!config.constant0.empty()) {
        // Context already materialized the launch ABI. Keep all its driver
        // slots and the cubin's other literal banks.
        memory->write_constant(0, config.constant0.data(), config.constant0.size());
    }
    memory->set_fabric(config.endpoint, config.fabric);
    if (auto window = config.global_backing()) {
        // An explicit empty image has no valid global byte. Preserve its
        // presence so that an access faults even without an allocation.
        if (!window->empty()) {
            // A failed allocation leaves the base null. Subsequent ordinary
            // accesses then report an unmapped address, even at offset zero.
            (void)memory->setup_global(window->size(), kernel.symbol_name);
        }
        memory->set_global_view(*window);
    }
    memory->install_array_queries(kernel.architecture, config.arrays);
    return memory;
}

}  // namespace launch

Interpreter::~Interpreter() = default;

Interpreter::Interpreter(const Kernel& kernel, const LaunchEnv& env,
                         std::uint64_t limit, const RunOptions& options)
    : Interpreter(kernel, env, limit, options, nullptr, 0, 1, nullptr) {}

// Parallel workers share launch storage and event IDs. With a queue each
// worker keeps one CTA or cluster resident. A snapshot worker retains its
// entire strided subset for the final merge.
Interpreter::Interpreter(const Kernel& kernel, const LaunchEnv& env,
                         std::uint64_t limit, const RunOptions& options,
                         MemoryService* shared_memory, int worker_id,
                         int worker_count, RaceDetector* shared_detector,
                         L2EventEngine* shared_l2, launch::PendingCtas* pending)
    : kernel_(kernel), env_(env), pending_ctas_(pending), limit_(limit),
      options_(worker_options(options, worker_count)) {
    if (options_.mode == ExecutionMode::kMechanism) {
        mechanism_ = std::make_unique<Mechanism>(kernel.architecture, options_.mechanism,
                                                 env_.code_base);
        mechanism_->set_mbarrier_callback([this](const CtaState& c, std::uint32_t off) {
            if (!c.warps.empty())
                record_mbarrier(c.warps.front(), 0, c, off, MbarrierSync::Kind::kComplete);
        });
    }
    if (shared_memory) {
        memory_ = borrow(shared_memory);
    } else {
        memory_ = launch::make_memory(kernel, env, options_);
    }
    l2_engine_enabled_ = options_.model.l2 == L2Mode::kFunctionalEvents;
    if (shared_l2) {
        l2_engine_ = borrow(shared_l2);
        l2_engine_shared_ = true;
    } else if (l2_engine_enabled_) {
        l2_engine_ = std::make_shared<L2EventEngine>(
            options_.model.simulated_sm_count, options_.model.deterministic_seed);
    }
    if (env_.cluster[0] > 1 || env_.cluster[1] > 1 || env_.cluster[2] > 1) {
        auto topo = ClusterTopology::build(env_.cluster, env_.grid[0],
                                           env_.grid[1], env_.grid[2], kernel_.architecture);
        if (topo.ok()) cluster_topology_ = topo.value();
    }
    // The launch enables a shared detector once and replays worker logs
    // after the join. Changing its mode here would race on the host.
    if (shared_detector) {
        race_detector_ = borrow(shared_detector);
    } else if (mechanism_ || options_.model.race == RaceMode::kReport) {
        race_detector_ = std::make_shared<RaceDetector>();
        race_detector_->set_enabled(true);
    }
    // Only a single local CTA can irrevocably commit in issue order
    // without a grid barrier clock or an inter-CTA merge.
    if (race_detector_ && (shared_detector || env_.cooperative_grid ||
                           env_.grid != std::array<std::uint32_t, 3>{1, 1, 1}))
        race_log_ = std::make_unique<RaceLog>();
    const auto blocks = std::uint64_t{env.grid[0]} * env.grid[1] * env.grid[2];
    if (cluster_topology_ && (pending || worker_count > 1)) {
        const auto size = cluster_topology_->cluster_size();
        const auto count = blocks / size;
        ctas_.reserve(pending ? size : ((count + worker_count - 1) / worker_count) * size);
        for (std::uint64_t cluster = worker_id; cluster < count; cluster += worker_count) {
            for (std::uint64_t rank = 0; rank < size; ++rank) {
                const auto index = static_cast<int>(ctas_.size());
                const auto id = cluster_topology_->grid_cta(cluster, rank);
                initialize_cta(ctas_.emplace_back(), static_cast<int>(id), index);
            }
            if (pending) break;
        }
        return;
    }
    ctas_.reserve(pending ? 1 : (blocks + worker_count - 1) / worker_count);
    for (std::uint64_t id = worker_id; id < blocks; id += worker_count) {
        const auto index = static_cast<int>(ctas_.size());
        initialize_cta(ctas_.emplace_back(), static_cast<int>(id), index);
        if (pending) break;
    }
}

void Interpreter::initialize_cta(CtaState& cta, int id, int local_index) {
    cta.cta_id = id;
    const auto size = launch::shared_window(kernel_, options_.memory);
    if (!pending_ctas_) {
        // The debugger and traces can inspect each distinct address map.
        // Summary executions address shared storage by its local byte offset.
        auto base = memory_->register_cta_shared(size, id);
        if (base.ok()) cta.shared_base = base.value();
    }
    cta.shared.assign(size, 0);
    // CUDA 13.1 AT_ENTRY_FRAGMENT_TMEM_CTA2_V2. The matching nvcc
    // prologue in tests/utcatomsws_test.cu alternates a one-arrival
    // rendezvous between CTA partners. Infer the initial parity from
    // which rank publishes the first transaction. This is a model of
    // that entry fragment, not a general initialization of shared bytes.
    const auto& fragments = kernel_.meta.entry_fragments;
    constexpr std::uint32_t tmem_cta2_v2 = 7, rendezvous = 0x48;
    if (kernel_.meta.tcgen05_cta2 && cluster_topology_ && size >= rendezvous + 8 &&
        std::find(fragments.begin(), fragments.end(), tmem_cta2_v2) != fragments.end()) {
        const bool odd = cluster_topology_->cta_rank(id) & 1;
        const auto word = MbarrierState::from_init_word(
            0x1ffffeull | (odd ? 0 : 1ull << 63)).encode();
        for (unsigned i = 0; i < 8; ++i)
            cta.shared[rendezvous + i] = static_cast<std::uint8_t>(word >> (i * 8));
    }
    const auto threads = env_.block[0] * env_.block[1] * env_.block[2];
    const unsigned warps = (threads + kLanesPerWarp - 1) / kLanesPerWarp;
    const auto local_size = options_.memory.local_size ? options_.memory.local_size :
        std::max(4096u, window::LocalFrame(kernel_.meta).bytes());
    cta.warps.reserve(warps);
    for (unsigned w = 0; w < warps; ++w) {
        // C++20 aggregate initialization supplies the three IDs. An empty
        // emplace_back() would first zero the entire WarpState and then
        // initialize the same 32 register files again through their defaults.
        auto& ws = cta.warps.emplace_back(static_cast<int>(w), id, local_index);
        ws.register_limit = kernel_.meta.regcount ? (kernel_.meta.regcount + 7) & ~7u : 256u;
        ws.local.resize(local_size);
        const unsigned live = std::min<unsigned>(kLanesPerWarp, threads - w * kLanesPerWarp);
        ws.active_lanes = (std::uint64_t{1} << live) - 1;
        for (unsigned lane = live; lane < kLanesPerWarp; ++lane) {
            ws.threads[lane].active = false;
            ws.threads[lane].exited = true;
        }
    }
}

bool Interpreter::refill_cta(const fast::Program* reusable) {
    if (!pending_ctas_) return false;
    for (const auto& cta : ctas_)
        for (const auto& warp : cta.warps)
            if (!warp.done) return false;  // preserve deadlock diagnostics
    const auto next = pending_ctas_->claim();
    if (!next) return false;

    if (reusable && !cluster_topology_) {
        reusable->reset_cta(ctas_.front(), static_cast<int>(*next));
    } else {
        // Reuse only storage. Reconstruct every state object so no predicates,
        // barriers, queued copies or matrix fragments leak into the next CTA.
        for (std::size_t rank = 0; rank < ctas_.size(); ++rank) {
            auto& cta = ctas_[rank];
            const auto id = cluster_topology_ ? cluster_topology_->grid_cta(*next, rank) : *next;
            auto storage = std::move(cta.warps);
            auto shared = std::move(cta.shared);
            storage.clear();
            cta = CtaState{};
            cta.warps = std::move(storage);
            cta.shared = std::move(shared);
            initialize_cta(cta, static_cast<int>(id), static_cast<int>(rank));
        }
    }
    rr_ = 0;
    return true;
}

}  // namespace semu
