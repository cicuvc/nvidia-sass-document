#include <semu/interpreter/fast.hpp>

#include <bit>
#include <bitset>
#include <limits>

#include <semu/decoder/shape_in.hpp>
#include <semu/interpreter/interpreter.hpp>

#include "broadcast.hpp"
#include "global.hpp"
#include "internal.hpp"

namespace semu::fast {
namespace {

constexpr std::uint32_t kGlobalTag = 1u << 31;
constexpr std::uint32_t kBroadcastTag = 1u << 30;
constexpr auto kNoBlock = std::numeric_limits<std::uint32_t>::max();
constexpr std::size_t kBlockLimit = 128;

// Direct loop backedges frequently target the first arithmetic instruction
// after a constant setup. Split there so every iteration uses the same plan.
// An indirect jump into the middle remains safe: it just runs conventionally
// up to the next entry. Targets here only affect optimization, never control.
std::vector<bool> branch_targets(const Kernel& kernel) {
    std::vector<bool> targets(kernel.predecoded.size());
    for (std::size_t i = 0; i < targets.size(); ++i) {
        const auto& w = kernel.predecoded[i];
        if (!w.unique || !w.inst || w.inst->mnemonic != isa::Mnemonic::kBRA)
            continue;
        const auto* d = dynamic_cast<const shape::DecodedBRA2*>(w.inst.get());
        if (!d) continue;
        const auto disp = shape::operand_value_as_i64(d->sImm);
        // The operand counts units of four bytes, each SASS word is 16.
        if (disp % 4 != 0) continue;
        const auto target = static_cast<std::int64_t>(i) + 1 + disp / 4;
        if (target >= 0 && static_cast<std::uint64_t>(target) < targets.size())
            targets[target] = true;
    }
    return targets;
}

}  // namespace

#ifndef SEMU_WITH_LLVM
bool llvm_available() { return false; }
std::shared_ptr<const Compiled> compile(std::span<const Op>, bool) { return {}; }
#endif

struct Program::Block {
    std::vector<Op> ops;
    std::vector<std::uint8_t> inputs;
    std::vector<std::uint8_t> outputs;
    std::uint8_t predicates = 0;
    bool check_fp = false;
    VectorKernel vector = vector_kernel();
    std::shared_ptr<const Compiled> compiled;

    // Registers read before first definition are the only live-ins. Guarded
    // definitions also read their previous destination for non-taking lanes.
    // A register written multiple times needs just one final scatter.
    Block(std::vector<Op> code, const RunOptions& options)
        : ops(std::move(code)) {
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
            if (op.arithmetic() &&
                options.fast_fp_fallback == FastFpFallback::kExceptional)
                check_fp = true;
        }
        if (options.fast_backend == FastBackend::kLlvm)
            compiled = compile(ops, check_fp);
    }

    void run(WarpState& w, std::uint64_t next_pc, std::uint32_t mask,
             FastExecutionStats& stats) const {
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

        if (compiled && compiled->entry(tile.regs, w.ur.data(), tile.masks)) {
            stats.jit_instructions += ops.size();
            for (const auto& op : ops) {
                if (!op.arithmetic() && op.code != Code::kFSelect) continue;
                const auto lanes = std::popcount(tile.masks[op.guard]);
                stats.fast_fp_ops += lanes;
                if (lanes && op.arithmetic()) stats.any_fast_fp = true;
                if (op.ignored_modifier) stats.ignored_modifier_ops += lanes;
            }
        } else {
            vector(ops, tile, w.ur.data(), check_fp, stats);
            stats.simd_instructions += ops.size();
        }

        // Partial warps and lanes that exited earlier keep all original state.
        for (auto bits = mask; bits; bits &= bits - 1) {
            const auto lane = std::countr_zero(bits);
            auto& t = w.threads[lane];
            for (auto r : outputs) t.gpr[r] = tile.regs[r].lane[lane];
            if (ops.back().compare())
                t.pred[ops.back().dst] = (tile.masks[kResultMask] >> lane) & 1;
            t.pc = next_pc;
        }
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
        if (targets[i] || pending.size() == kBlockLimit) finish(i);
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
    const auto count = block.ops.size();
    if (count > remaining) return 0;

    // Keep instruction-by-instruction interleaving while two runnable PC
    // groups could naturally converge. Predicated vector arithmetic itself
    // never changes an execution group's membership.
    for (auto other = ~mask; other; other &= other - 1) {
        const auto& lane = w.threads[std::countr_zero(other)];
        if (lane.active && !lane.exited) return 0;
    }
    block.run(w, pc + count * 16, mask, stats);
    return count;
}

}  // namespace semu::fast
