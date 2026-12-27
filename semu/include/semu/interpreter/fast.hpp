#pragma once

#include <cstdint>
#include <map>
#include <memory>
#include <vector>

namespace semu {

struct CtaState;
struct FastExecutionStats;
class Interpreter;
struct Kernel;
struct LaunchEnv;
class MemoryService;
struct RunOptions;
struct WarpState;

namespace fast {

struct Broadcast;
struct GlobalOp;
struct IndexOp;
struct LocalOp;
struct SharedOp;
struct UniformOp;

// An immutable plan for an already decoded kernel. Workers can share the plan.
// Each call uses its own register tile. No pointers into the kernel, warp, or
// caller's RunOptions are retained.
class Program final {
public:
    // Returns null when the caller needs single-issue execution or when no
    // profitable run of pure instructions could be lowered.
    static std::shared_ptr<const Program> build(const Kernel&, const RunOptions&);

    // 'mask' is the set of runnable lanes at this PC, before predicates.
    // Execute complete blocks, committing registers, PCs and counters together.
    // Optional launch state supplies runtime values for S2R and memory.
    // Zero means no change: the normal interpreter must handle the next word.
    std::uint64_t execute(WarpState&, std::uint64_t pc, std::uint32_t mask,
                          std::uint64_t remaining, FastExecutionStats&,
                          MemoryService* memory = nullptr,
                          const LaunchEnv* env = nullptr, const CtaState* cta = nullptr) const;

    ~Program();
    Program(const Program&) = delete;
    Program& operator=(const Program&) = delete;

private:
    friend class ::semu::Interpreter;
    friend class CtaBroadcast;
    void reset_warp(WarpState&, std::uint32_t lanes) const;
    // A committed async group can be retired by any instruction's
    // scoreboard mask. Only issue a block independent of all such waits.
    unsigned independent_span(const Kernel&, const CtaState&, std::uint64_t pc) const;
    // A shared transfer owns one scheduling turn. Only the launch loop
    // may authorize writing a CTA's shared memory.
    bool execute_shared(CtaState&, unsigned warp, std::uint64_t pc, std::uint32_t mask) const;
    // A scalar issue inside a planned ALU block has the same bounded
    // register outputs, even if divergent scheduling split the block.
    bool covers_alu(std::uint64_t pc) const;
    // Only after the worker verified every issue in a completed CTA.
    void reset_cta(CtaState&, int id) const;
    void record_hotspots(std::map<std::uint64_t, std::uint64_t>&,
                         std::uint64_t pc, std::uint64_t issued) const;
    unsigned written_gprs_ = 0;
    Program() = default;
    struct Block;
    std::vector<std::uint32_t> entries_;
    std::vector<Block> blocks_;
    std::vector<GlobalOp> memory_ops_;
    std::vector<LocalOp> local_ops_;
    std::vector<SharedOp> shared_ops_;
    std::vector<UniformOp> uniform_ops_;
    std::vector<Broadcast> broadcasts_;
    std::vector<IndexOp> index_ops_;
};

// The optional LLVM backend and a native target are present. The SIMD backend
// is always compiled and does not require LLVM.
bool llvm_available();

}  // namespace fast
}  // namespace semu
