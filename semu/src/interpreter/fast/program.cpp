#include <semu/interpreter/fast.hpp>

#include <bit>
#include <bitset>
#include <limits>

#include <semu/decoder/shape_in.hpp>
#include <semu/interpreter/interpreter.hpp>

#include "broadcast.hpp"
#include "global.hpp"
#include "internal.hpp"
#include "loop.hpp"

namespace semu::fast {
namespace {

constexpr std::uint32_t kGlobalTag = 1u << 31;
constexpr std::uint32_t kBroadcastTag = 1u << 30;
constexpr auto kNoBlock = std::numeric_limits<std::uint32_t>::max();
constexpr std::size_t kBlockLimit = 128;

// Bound each pure loop visit so other warps receive issue opportunities.
constexpr std::size_t kBatchLimit = 64;

}  // namespace

#ifndef SEMU_WITH_LLVM
bool llvm_available() { return false; }
void compile(std::span<const CompileRequest>) {}
#endif

struct Program::Block {
    std::vector<Op> ops;
    Loop loop;
    std::vector<std::uint8_t> inputs;
    std::vector<std::uint8_t> outputs;
    std::uint8_t predicates = 0;
    bool check_fp = false;
    VectorKernel vector = vector_kernel();
    std::shared_ptr<const Compiled> compiled;

    // The compiled path needs one popcount per distinct predicate rather
    // than a second walk through every operation in a long arithmetic chain.
    struct Counts {
        std::uint8_t fp = 0, ignored = 0;
        bool approximate = false;
    };
    static_assert(kBlockLimit <= std::numeric_limits<std::uint8_t>::max());
    std::array<Counts, 16> counts{};
    std::uint16_t fp_guards = 0;

    // Registers read before first definition are the only live-ins. Guarded
    // definitions also read their previous destination for non-taking lanes.
    // A register written multiple times needs just one final scatter.
    Block(std::vector<Op> code, const RunOptions& options, Loop control = {})
        : ops(std::move(code)), loop(control) {
        std::bitset<256> incoming;
        std::bitset<256> written;
        auto read = [&](std::uint32_t reg) {
            if (reg != kZero && !written[reg] && !incoming[reg]) {
                incoming.set(reg);
                inputs.push_back(static_cast<std::uint8_t>(reg));
            }
        };
        auto predicate = [&](std::uint8_t index) {
            if ((index & 7) != kTrue) predicates |= 1u << (index & 7);
        };
        for (const auto& op : ops) {
            for (unsigned j = 0; j < op.src.size(); ++j) {
                const auto& src = op.src[j];
                if (src.kind != Kind::kGpr) continue;
                read(src.value);
                if (op.reads_pair(j)) read(src.high().value);
            }
            if (op.compare()) continue;
            predicate(op.guard);
            if (op.select()) predicate(op.aux);
            for (unsigned j = 0; j < (op.writes_pair() ? 2u : 1u); ++j) {
                const auto dst = static_cast<std::uint8_t>(op.dst + j);
                if (op.guard != kTrue) read(dst);
                if (dst != kZero && !written[dst]) {
                    written.set(dst);
                    outputs.push_back(dst);
                }
            }
            if ((op.arithmetic() || op.code == Code::kTruncate) &&
                options.fast_fp_fallback == FastFpFallback::kExceptional)
                check_fp = true;
            if (options.fast_backend == FastBackend::kLlvm &&
                (op.native_fp() || op.code == Code::kFSelect)) {
                fp_guards |= 1u << op.guard;
                auto& count = counts[op.guard];
                ++count.fp;
                if (op.ignored_modifier) ++count.ignored;
                count.approximate |= op.native_fp();
            }
        }
    }

    void arithmetic(Tile& tile, const WarpState& w, FastExecutionStats& stats) const {
        if (compiled && compiled->entry(tile.regs, w.ur.data(), tile.masks)) {
            stats.jit_instructions += ops.size();
            for (unsigned bits = fp_guards; bits; bits &= bits - 1) {
                const auto guard = std::countr_zero(bits);
                const auto lanes = std::popcount(tile.masks[guard]);
                const auto count = counts[guard];
                stats.fast_fp_ops += count.fp * lanes;
                stats.ignored_modifier_ops += count.ignored * lanes;
                stats.any_fast_fp |= count.approximate && lanes != 0;
            }
        } else {
            vector(ops, tile, w.ur.data(), check_fp, stats);
            stats.simd_instructions += ops.size();
        }
    }

    std::size_t span() const { return loop.span ? loop.span : ops.size(); }

    std::uint64_t run(WarpState& w, std::uint64_t pc, std::uint32_t mask,
                      std::uint64_t remaining, FastExecutionStats& stats) const {
        static_assert(kNumGprs == 256 && kLanesPerWarp == 32);
        // Deliberately avoid zeroing 32 KiB for each run. Inputs, RZ, and
        // masks used by this block are initialized on every path.
        Tile tile;
        tile.regs[kZero] = {};
        tile.masks[kTrue] = mask;
        tile.masks[kTrue | kInvert] = 0;
        for (unsigned bits = predicates; bits; bits &= bits - 1) {
            const unsigned p = std::countr_zero(bits);
            std::uint32_t set = 0;
            for (unsigned lane = 0; lane < 32; ++lane)
                set |= static_cast<std::uint32_t>(w.threads[lane].pred[p]) << lane;
            tile.masks[p] = set & mask;
            tile.masks[p | kInvert] = ~set & mask;
        }
        for (auto r : inputs)
            for (unsigned lane = 0; lane < 32; ++lane)
                tile.regs[r].lane[lane] = w.threads[lane].gpr[r];

        const auto count = span();
        std::uint32_t taken = 0;
        std::uint64_t issued = 0;
        for (std::size_t i = 0; i < kBatchLimit; ++i) {
            if (loop.counter != kZero) w.ur[loop.counter] += loop.increment;
            arithmetic(tile, w, stats);
            issued += count;
            if (!loop.span) break;
            taken = loop.branch(w, tile, mask);
            // Materialize lane PCs at the first split. A finite instruction
            // budget can also require a return before the next iteration.
            if (taken != mask || remaining - issued < count) break;
        }

        // Partial warps and lanes that exited earlier keep all original state.
        for (auto bits = mask; bits; bits &= bits - 1) {
            const auto lane = std::countr_zero(bits);
            auto& t = w.threads[lane];
            for (auto r : outputs) t.gpr[r] = tile.regs[r].lane[lane];
            if (ops.back().compare())
                t.pred[ops.back().dst] = (tile.masks[kResultMask] >> lane) & 1;
            t.pc = (taken >> lane) & 1 ? pc : pc + count * 16;
        }
        return issued;
    }
};

Program::~Program() = default;

std::shared_ptr<const Program> Program::build(const Kernel& kernel,
                                              const RunOptions& options) {
    if (options.mode != ExecutionMode::kFast ||
        kernel.predecoded.size() >= kBroadcastTag ||
        options.fast_backend == FastBackend::kScalar ||
        options.report_trace || options.collect_hotspots ||
        options.model.l1tex != L1TexMode::kOff ||
        options.model.l2 != L2Mode::kOff || options.model.race != RaceMode::kOff)
        return {};

    auto plan = std::shared_ptr<Program>(new Program);
    plan->entries_.assign(kernel.predecoded.size(), kNoBlock);
    const auto targets = branch_targets(kernel);
    std::vector<Op> pending;
    auto finish = [&](std::size_t end) {
        if (pending.size() >= 2 ||
            (!pending.empty() && (pending[0].writes_pair() || pending[0].conversion() ||
                                  pending[0].code == Code::kMadHigh))) {
            plan->entries_[end - pending.size()] =
                static_cast<std::uint32_t>(plan->blocks_.size());
            plan->blocks_.emplace_back(std::move(pending), options);
        }
        pending.clear();
    };
    for (std::size_t i = 0; i < kernel.predecoded.size(); ++i) {
        if (targets[i].split || pending.size() == kBlockLimit) finish(i);
        const auto end = targets[i].backedge;
        if (end > i && end - i < kBlockLimit) {
            std::vector<Op> body;
            if (auto loop = Loop::lower(kernel, i, end, options.fast_fp_fallback, body)) {
                plan->entries_[i] = static_cast<std::uint32_t>(plan->blocks_.size());
                plan->blocks_.emplace_back(std::move(body), options, *loop);
                i = end;
                continue;
            }
        }
        const auto& w = kernel.predecoded[i];
        if (w.unique && w.inst) {
            if (auto load = Broadcast::lower(*w.inst)) {
                finish(i);
                plan->entries_[i] = kBroadcastTag |
                    static_cast<std::uint32_t>(plan->broadcasts_.size());
                plan->broadcasts_.push_back(*load);
                continue;
            }
            if (auto transfer = GlobalOp::lower(*w.inst)) {
                finish(i);
                plan->entries_[i] = kGlobalTag | static_cast<std::uint32_t>(plan->memory_ops_.size());
                plan->memory_ops_.push_back(*transfer);
                continue;
            }
            if (auto op = lower(*w.inst, options.fast_fp_fallback)) {
                pending.push_back(*op);
                if (op->compare()) finish(i + 1);
                continue;
            }
        }
        finish(i);
    }
    finish(kernel.predecoded.size());
    if (plan->blocks_.empty() && plan->memory_ops_.empty() && plan->broadcasts_.empty())
        return {};
    if (options.fast_backend == FastBackend::kLlvm && llvm_available()) {
        std::vector<CompileRequest> requests;
        requests.reserve(plan->blocks_.size());
        for (auto& block : plan->blocks_)
            requests.push_back({block.ops, block.check_fp, &block.compiled});
        compile(requests);
    }
    return plan;
}

std::uint64_t Program::execute(WarpState& w, std::uint64_t pc,
                               std::uint32_t mask, std::uint64_t remaining,
                               FastExecutionStats& stats, MemoryService* memory) const {
    const auto index = pc / 16;
    if (!mask || pc % 16 || index >= entries_.size()) return 0;
    const auto id = entries_[index];
    if (id == kNoBlock || !remaining) return 0;
    if (id & (kGlobalTag | kBroadcastTag)) {
        if (!memory) return 0;
        if (id & kGlobalTag) {
            if (!memory_ops_[id & ~kGlobalTag].execute(w, mask, *memory)) return 0;
            ++stats.coalesced_instructions;
        } else {
            if (!broadcasts_[id & ~kBroadcastTag].execute(w, mask, *memory)) return 0;
            ++stats.broadcast_instructions;
        }
        for (auto bits = mask; bits; bits &= bits - 1)
            w.threads[std::countr_zero(bits)].pc = pc + 16;
        return 1;
    }
    const auto& block = blocks_[id];
    if (block.span() > remaining) return 0;

    // Keep instruction-by-instruction interleaving while two runnable PC
    // groups could naturally converge. Predicated vector arithmetic itself
    // never changes an execution group's membership.
    for (auto other = ~mask; other; other &= other - 1) {
        const auto& lane = w.threads[std::countr_zero(other)];
        if (lane.active && !lane.exited) return 0;
    }
    return block.run(w, pc, mask, remaining, stats);
}

}  // namespace semu::fast
