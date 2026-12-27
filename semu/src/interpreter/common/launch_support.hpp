#pragma once

#include <span>
#include <semu/interpreter/interpreter.hpp>

#include "race_log.hpp"

namespace semu {
namespace launch {

std::uint64_t shared_window(const Kernel& kernel, const MemoryConfig& config);
std::shared_ptr<MemoryService> make_memory(const Kernel& kernel, const LaunchEnv& env,
                                           const RunOptions& options);

}  // namespace launch

void replay_l2_logs(L2EventEngine& engine, std::span<std::vector<L2RequestDescriptor>> logs,
                    std::vector<MemoryEvent>& events);
void normalize_memory_event_ids(std::vector<MemoryEvent>& events);

}  // namespace semu
