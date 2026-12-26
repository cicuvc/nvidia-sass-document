#pragma once

#include <cstdint>
#include <memory>
#include <vector>

namespace semu {

struct FastExecutionStats;
struct Kernel;
class MemoryService;
struct RunOptions;
struct WarpState;

namespace fast {

struct Broadcast;
struct GlobalOp;

// An immutable plan for an already decoded kernel. Workers can share the plan.
// Each call uses its own register tile. No pointers into the kernel, warp, or
// caller's RunOptions are retained.
class Program final {
public:
    // Returns null when the caller needs single-issue execution or when no
    // profitable run of pure instructions could be lowered.
    static std::shared_ptr<const Program> build(const Kernel&, const RunOptions&);

    // 'mask' is the set of runnable lanes at this PC, before predicates.
    // Execute a whole run, committing registers, PCs and counters together.
    // Zero means no change: the normal interpreter must handle the next word.
    std::uint64_t execute(WarpState&, std::uint64_t pc, std::uint32_t mask,
                          std::uint64_t remaining, FastExecutionStats&,
                          MemoryService* memory = nullptr) const;

    ~Program();
    Program(const Program&) = delete;
    Program& operator=(const Program&) = delete;

private:
    Program() = default;
    struct Block;
    std::vector<std::uint32_t> entries_;
    std::vector<Block> blocks_;
    std::vector<GlobalOp> memory_ops_;
    std::vector<Broadcast> broadcasts_;
};

// The optional LLVM backend and a native target are present. The SIMD backend
// is always compiled and does not require LLVM.
bool llvm_available();

}  // namespace fast
}  // namespace semu
