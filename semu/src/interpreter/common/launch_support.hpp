#pragma once

#include <cfenv>
#include <cstdio>
#include <span>
#include <semu/interpreter/interpreter.hpp>

namespace semu {
namespace launch {

std::uint64_t shared_window(const Kernel& kernel, const MemoryConfig& config);
std::shared_ptr<MemoryService> make_memory(const Kernel& kernel, const LaunchEnv& env,
                                           const RunOptions& options);

}  // namespace launch

void replay_race_logs(RaceDetector& detector, std::span<std::vector<RaceEvent>> logs,
                      bool ordered_exchange = false);
void replay_l2_logs(L2EventEngine& engine, std::span<std::vector<L2RequestDescriptor>> logs,
                    std::vector<MemoryEvent>& events);
void normalize_memory_event_ids(std::vector<MemoryEvent>& events);

// Pin host round-to-nearest once per fast execution on each worker. The
// guard stays in the caller's optional and restores the previous mode.
struct FenvGuard {
    int saved = FE_TONEAREST;
    bool armed = false;  // owns the "RN is set" obligation
    FenvGuard() = default;
    FenvGuard(const FenvGuard&) = delete;
    FenvGuard& operator=(const FenvGuard&) = delete;
    // Save the caller's mode and pin RN.  Returns false (and leaves the mode
    // untouched) on any failure.
    bool arm() {
        saved = std::fegetround();
        if (saved == -1) return false;
        if (std::fesetround(FE_TONEAREST) != 0) return false;
        armed = true;
        return true;
    }
    ~FenvGuard() {
        if (armed) {
            if (std::fesetround(saved) != 0) {
                // Cannot report from a destructor; make it observable in
                // debug/test output so a lost restore is never silent.
                std::fprintf(stderr,
                             "semu: fast-mode fenv restore to mode %d "
                             "failed\n", saved);
            }
        }
    }
};

}  // namespace semu
