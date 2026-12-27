#include <semu/interpreter/fast.hpp>

#include <algorithm>
#include <bit>
#include <bitset>
#include <limits>
#include <numeric>

#include <semu/decoder/shape_in.hpp>
#include <semu/interpreter/interpreter.hpp>

#include "broadcast.hpp"
#include "global.hpp"
#include "internal.hpp"
#include "local.hpp"
#include "loop.hpp"
#include "shared.hpp"
#include "uniform.hpp"

namespace semu::fast {
namespace {

constexpr std::uint32_t kGlobalTag = 1u << 29;
constexpr std::uint32_t kBroadcastTag = 2u << 29;
constexpr std::uint32_t kIndexTag = 3u << 29;
constexpr std::uint32_t kGuardTag = 4u << 29;
constexpr std::uint32_t kSharedTag = 5u << 29;
constexpr std::uint32_t kUniformTag = 6u << 29;
constexpr std::uint32_t kLocalTag = 7u << 29;
constexpr std::uint32_t kTagMask = 7u << 29;
constexpr auto kNoBlock = std::numeric_limits<std::uint32_t>::max();

// Bound each pure loop visit so other warps receive issue opportunities.
constexpr std::size_t kBatchLimit = 64;

}  // namespace

#ifndef SEMU_WITH_LLVM
bool llvm_available() { return false; }
void compile(std::span<const CompileRequest>) {}
#endif

struct Program::Block {
    std::vector<Op> ops;
    std::size_t words = 0;  // includes NOP padding and loop control
    Loop loop;
    std::vector<RegisterBinding> inputs;
    std::vector<RegisterBinding> outputs;
    std::uint8_t predicates = 0;
    std::uint8_t written_predicates = 0;
    bool check_fp = false;
    unsigned repeats = 1;
    VectorKernel vector = vector_kernel();
    std::shared_ptr<const Compiled> compiled;

    // The compiled path needs one popcount per distinct predicate rather
    // than a second walk through every operation in a long arithmetic chain.
    struct Counts {
        std::uint8_t fp = 0, ignored = 0, precise = 0;
        bool approximate = false;
    };
    static_assert(kBlockLimit <= std::numeric_limits<std::uint8_t>::max());
    std::array<Counts, 16> counts{};
    std::uint16_t fp_guards = 0;

    // Many short DFMA blocks differ only in register allocation. Give
    // equal dataflow the same JIT key while retaining all aliasing. Map
    // entire even/odd pairs together, reserving R254 and RZ in place.
    void rename_registers(std::array<std::uint8_t, 256>& physical) {
        std::array<std::uint8_t, 127> slots;
        slots.fill(kZero);
        unsigned next = 0;
        auto rename = [&](std::uint32_t reg) -> std::uint8_t {
            if (reg >= 254) return static_cast<std::uint8_t>(reg);
            auto& slot = slots[reg / 2];
            if (slot == kZero) {
                slot = static_cast<std::uint8_t>(next);
                physical[next++] = static_cast<std::uint8_t>(reg & ~1u);
                physical[next++] = static_cast<std::uint8_t>(reg | 1u);
            }
            return static_cast<std::uint8_t>(slot | (reg & 1));
        };
        for (auto& op : ops) {
            for (auto& src : op.src)
                if (src.kind == Kind::kGpr) src.value = rename(src.value);
            if (!op.predicate_only()) op.dst = rename(op.dst);
        }
    }

    // Registers read before first definition are the only live-ins. Guarded
    // definitions also read their previous destination for non-taking lanes.
    // A register written multiple times needs just one final scatter.
    Block(std::vector<Op> code, const RunOptions& options, std::size_t span, Loop control = {})
        : ops(std::move(code)), words(span), loop(control) {
        // nvcc can emit an exact, unrolled repetition of a short register
        // sequence. Keep a single body, preserving every dynamic operation.
        if (!ops.empty() && (!loop.span || loop.independent_counter) &&
            std::none_of(ops.begin(), ops.end(), [](const Op& op) { return op.predicate_writes(); })) {
            // C++ has a register-resident path for one accumulator. Keep
            // other C++ sequences in a contiguous dispatch loop. LLVM can
            // also carry several distinct destination values through phis.
            const unsigned limit = options.fast_backend == FastBackend::kLlvm ? 16u :
                                   ops.front().arithmetic() ? 1u : 0u;
            for (std::size_t step = 1; step <= limit && step * 2 <= ops.size(); ++step) {
                if (ops.size() % step || !std::equal(ops.begin() + step, ops.end(), ops.begin()))
                    continue;
                repeats = static_cast<unsigned>(ops.size() / step);
                ops.resize(step);
                break;
            }
        }
        if (ops.empty()) return;
        // Most operations have one destination and reuse earlier operands.
        // Reserve once per block, allowing vector growth for extra words.
        inputs.reserve(ops.size());
        outputs.reserve(ops.size());
        std::array<std::uint8_t, 256> physical;
        std::iota(physical.begin(), physical.end(), 0u);
        if (options.fast_backend == FastBackend::kLlvm) rename_registers(physical);
        std::bitset<256> incoming;
        std::bitset<256> written;
        auto read = [&](std::uint32_t reg) {
            if (reg != kZero && !written[reg] && !incoming[reg]) {
                incoming.set(reg);
                inputs.push_back({static_cast<std::uint8_t>(reg), physical[reg]});
            }
        };
        auto predicate = [&](std::uint8_t index) {
            const auto p = index & 7;
            if (p != kTrue && !(written_predicates & (1u << p))) predicates |= 1u << p;
        };
        for (const auto& op : ops) {
            for (unsigned j = 0; j < op.src.size(); ++j) {
                const auto& src = op.src[j];
                if (src.kind != Kind::kGpr) continue;
                read(src.value);
                if (op.reads_pair(j)) read(src.high().value);
            }
            predicate(op.guard);
            predicate(op.condition);
            predicate(op.carry_in2);
            if (op.code == Code::kPredicateLut)
                for (auto p : op.predicate_inputs) predicate(p);
            written_predicates |= op.predicate_writes();
            const unsigned writes = op.predicate_only() ? 0 : op.writes_pair() ? 2 : 1;
            for (unsigned j = 0; j < writes; ++j) {
                const auto dst = static_cast<std::uint8_t>(op.dst + j);
                if (op.guard != kTrue) read(dst);
                if (dst != kZero && !written[dst]) {
                    written.set(dst);
                    outputs.push_back({dst, physical[dst]});
                }
            }
            if ((op.arithmetic() || op.fp64() ||
                 op.code == Code::kTruncate || op.code == Code::kBfloat) &&
                options.fast_fp_fallback == FastFpFallback::kExceptional)
                check_fp = true;
            if (options.fast_backend == FastBackend::kLlvm && op.counts_fp()) {
                fp_guards |= 1u << op.guard;
                auto& count = counts[op.guard];
                if (op.exact_conversion()) ++count.precise;
                else ++count.fp;
                if (op.ignored_modifier) ++count.ignored;
                count.approximate |= op.native_fp();
            }
        }
    }

    bool repeating() const { return repeats > 1 || loop.independent_counter; }

    void arithmetic(Tile& tile, const WarpState& w, FastExecutionStats& stats,
                    unsigned iterations = 1) const {
        const unsigned passes = iterations * repeats;
        if (compiled && compiled->entry(tile.regs, w.ur.data(), tile.masks, passes)) {
            stats.jit_instructions += ops.size() * passes;
            for (unsigned bits = fp_guards; bits; bits &= bits - 1) {
                const auto guard = std::countr_zero(bits);
                const auto lanes = std::popcount(tile.masks[guard]) * passes;
                const auto count = counts[guard];
                stats.fast_fp_ops += count.fp * lanes;
                stats.precise_fallback_ops += count.precise * lanes;
                stats.ignored_modifier_ops += count.ignored * lanes;
                stats.any_fast_fp |= count.approximate && lanes != 0;
            }
            // Counts use the input guards, including loop-carried flags.
            // Materialize the new predicate values only after counting.
            for (unsigned bits = written_predicates; bits; bits &= bits - 1) {
                const auto p = std::countr_zero(bits);
                tile.define(p, tile.masks[kResultMask + p]);
            }
        } else {
            vector(ops, tile, w.ur.data(), check_fp, stats, passes);
            stats.simd_instructions += ops.size() * passes;
        }
    }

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
            tile.define(p, set);
        }
        for (auto [local, gpr] : inputs) {
            for (unsigned lane = 0; lane < 32; ++lane)
                tile.regs[local].lane[lane] = w.threads[lane].gpr[gpr];
        }

        const auto count = words;
        std::uint32_t taken = 0;
        std::uint64_t issued = 0;
        for (std::size_t i = 0; i < kBatchLimit; ++i) {
            if (loop.counter != kZero) w.ur[loop.counter] += loop.increment;
            if (!loop.independent_counter) arithmetic(tile, w, stats);
            issued += count;
            if (!loop.span) break;
            taken = loop.branch(w, tile, mask);
            // Materialize lane PCs at the first split. A finite instruction
            // budget can also require a return before the next iteration.
            if (taken != mask || remaining - issued < count) break;
        }
        if (loop.independent_counter)
            arithmetic(tile, w, stats, static_cast<unsigned>(issued / count));

        // A full warp can scatter one contiguous vector at a time, in the
        // same order as the gather above. No per-lane register-list walks.
        // Straight-line PCs retire once at the end of Program::execute.
        if (!loop.span && mask == ~0u) {
            for (auto [local, gpr] : outputs) {
                for (unsigned lane = 0; lane < 32; ++lane)
                    w.threads[lane].gpr[gpr] = tile.regs[local].lane[lane];
            }
            for (unsigned bits = written_predicates; bits; bits &= bits - 1) {
                const auto dst = std::countr_zero(bits);
                for (unsigned lane = 0; lane < 32; ++lane)
                    w.threads[lane].pred[dst] = (tile.masks[dst] >> lane) & 1;
            }
            return issued;
        }
        // Partial warps and lanes that exited earlier keep all original state.
        for (auto bits = mask; bits; bits &= bits - 1) {
            const auto lane = std::countr_zero(bits);
            auto& t = w.threads[lane];
            for (auto [local, gpr] : outputs) t.gpr[gpr] = tile.regs[local].lane[lane];
            for (unsigned ps = written_predicates; ps; ps &= ps - 1) {
                const auto dst = std::countr_zero(ps);
                t.pred[dst] = (tile.masks[dst] >> lane) & 1;
            }
            if (loop.span) t.pc = (taken >> lane) & 1 ? pc : pc + count * 16;
        }
        if (loop.span) w.preferred_lanes = taken == mask ? mask : mask & ~taken;
        return issued;
    }
};

Program::~Program() = default;

std::shared_ptr<const Program> Program::build(const Kernel& kernel,
                                              const RunOptions& options) {
    if (options.mode != ExecutionMode::kFast ||
        kernel.predecoded.size() >= kGlobalTag ||
        options.fast_backend == FastBackend::kScalar ||
        options.report_trace ||
        options.model.l1tex != L1TexMode::kOff ||
        options.model.l2 != L2Mode::kOff || options.model.race != RaceMode::kOff)
        return {};

    auto plan = std::shared_ptr<Program>(new Program);
    plan->entries_.assign(kernel.predecoded.size(), kNoBlock);
    const auto targets = branch_targets(kernel);
    std::vector<Op> pending;
    unsigned predicate_writes = 0;
    std::size_t words = 0;
    auto finish = [&](std::size_t end) {
        if (words != 0) {
            plan->entries_[end - words] =
                static_cast<std::uint32_t>(plan->blocks_.size());
            plan->blocks_.emplace_back(std::move(pending), options, words);
        }
        words = 0;
        predicate_writes = 0;
        pending.clear();
    };
    for (std::size_t i = 0; i < kernel.predecoded.size(); ++i) {
        if (targets[i].split || words == kBlockLimit) finish(i);
        const auto end = targets[i].backedge;
        if (end > i && end - i < kBlockLimit) {
            std::vector<Op> body;
            if (auto loop = Loop::lower(kernel, i, end, options.fast_fp_fallback, body)) {
                plan->entries_[i] = static_cast<std::uint32_t>(plan->blocks_.size());
                plan->blocks_.emplace_back(std::move(body), options, loop->span, *loop);
                i = end;
                continue;
            }
        }
        const auto& w = kernel.predecoded[i];
        if (w.unique && w.inst) {
            // nvcc pads DFMA sequences with several NOPs per instruction.
            // Retain them in the PC span and budget only, never in FP/ALU
            // statistics. Dependency-sensitive execution is gated outside.
            if (w.inst->mnemonic == isa::Mnemonic::kNOP && interpreter_handles(*w.inst)) {
                ++words;
                continue;
            }
            // Triton uses @P EXIT or @P BRA to protect the final partial
            // tile. A full tile can continue past a wholly disabled guard.
            if ((w.inst->mnemonic == isa::Mnemonic::kEXIT ||
                 w.inst->mnemonic == isa::Mnemonic::kBRA) &&
                !w.inst->guard_uniform && w.inst->guard_pred >= 0 &&
                w.inst->guard_pred < kTrue && interpreter_handles(*w.inst)) {
                finish(i);
                plan->entries_[i] = kGuardTag | w.inst->guard_pred |
                                    (w.inst->guard_not ? kInvert : 0);
                continue;
            }
            // Most straight-line instructions are vector ALU. Try that
            // path before probing the specialized memory and UR decoders.
            if (auto op = lower(*w.inst, options.fast_fp_fallback)) {
                // JIT FP counters are grouped by live-in guard. Start
                // a new block if an FP op consumes a newly computed guard.
                // Selects and integer chains still forward their flags.
                if (options.fast_backend == FastBackend::kLlvm && op->counts_fp() &&
                    (predicate_writes & (1u << (op->guard & 7))))
                    finish(i);
                ++words;
                pending.push_back(*op);
                predicate_writes |= op->predicate_writes();
                continue;
            }
            auto add = [&](std::uint32_t tag, auto& table, auto op) {
                if (!op) return false;
                finish(i);
                plan->entries_[i] = tag | static_cast<std::uint32_t>(table.size());
                table.push_back(*op);
                return true;
            };
            if (add(kIndexTag, plan->index_ops_, IndexOp::lower(*w.inst)) ||
                add(kUniformTag, plan->uniform_ops_, UniformOp::lower(*w.inst)) ||
                add(kBroadcastTag, plan->broadcasts_, Broadcast::lower(*w.inst)) ||
                add(kGlobalTag, plan->memory_ops_, GlobalOp::lower(*w.inst)) ||
                (!options.memory.fabric &&
                 (add(kSharedTag, plan->shared_ops_, SharedOp::lower(*w.inst)) ||
                  add(kLocalTag, plan->local_ops_, LocalOp::lower(*w.inst)))))
                continue;
        }
        finish(i);
    }
    finish(kernel.predecoded.size());
    if (plan->blocks_.empty() && plan->memory_ops_.empty() && plan->broadcasts_.empty() &&
        plan->index_ops_.empty() && plan->shared_ops_.empty() && plan->local_ops_.empty() &&
        plan->uniform_ops_.empty())
        return {};
    if (!options.retain_cta_state) {
        // Bound *architectural* GPR writes, including high words of pairs
        // and registers renamed by LLVM. Cubin regcount is not a guarantee.
        auto writes = [&](unsigned reg, unsigned bytes = 4) {
            plan->written_gprs_ = std::max(plan->written_gprs_, reg + (bytes + 3) / 4);
        };
        for (const auto& block : plan->blocks_)
            for (const auto& dst : block.outputs) writes(dst.gpr);
        for (const auto& op : plan->index_ops_)
            if (!op.uniform) writes(op.destination);
        for (const auto& op : plan->broadcasts_)
            if (!op.uniform) writes(op.destination, mem_width_info(op.size).bytes);
        for (const auto& op : plan->memory_ops_)
            if (!op.write) writes(op.data, op.width);
        for (const auto& op : plan->shared_ops_)
            if (!op.write) writes(op.data, op.matrices ? 4u * op.matrices : op.width);
        for (const auto& op : plan->local_ops_)
            if (!op.write) writes(op.data, op.width);
    }
    if (options.fast_backend == FastBackend::kLlvm && llvm_available()) {
        std::vector<CompileRequest> requests;
        requests.reserve(plan->blocks_.size());
        for (auto& block : plan->blocks_) {
            if (block.ops.empty()) continue;
            requests.push_back({block.ops, block.check_fp, block.repeating(),
                                block.inputs, block.outputs, &block.compiled});
        }
        compile(requests);
    }
    return plan;
}

void Program::record_hotspots(std::map<std::uint64_t, std::uint64_t>& counts,
                              std::uint64_t pc, std::uint64_t issued) const {
    // execute() retires a contiguous prefix OR complete iterations of one
    // loop. NOP padding, guarded-off words and the backedge count as issues.
    const auto id = entries_[pc / 16];
    const auto loop_span = id & kTagMask ? 0u : blocks_[id].loop.span;
    const auto words = loop_span ? loop_span : issued;
    const auto visits = issued / words;
    for (std::uint64_t i = 0; i < words; ++i) counts[pc + 16 * i] += visits;
}

bool Program::covers_alu(std::uint64_t pc) const {
    // Only block heads have entries. A declined issue may be in the
    // interior of one bounded straight-line block. Reject gaps, memory
    // and loop control, which have no such write-set guarantee.
    const auto word = pc / 16;
    if (word >= entries_.size()) return false;
    auto first = word;
    while (first && word - first < kBlockLimit && entries_[first] == kNoBlock) --first;
    const auto id = entries_[first];
    return id < blocks_.size() && word - first < blocks_[id].words && !blocks_[id].loop.span;
}

void Program::reset_cta(CtaState& cta, int id) const {
    // Only independent CTAs can enter here. Their initial shared image
    // is zero and their barrier map is empty. No matrix state, async
    // transfers or special launch fragments can have been admitted.
    cta.cta_id = id;
    if (!shared_ops_.empty()) std::fill(cta.shared.begin(), cta.shared.end(), 0);
    cta.barriers.clear();
    for (auto& w : cta.warps) {
        w.cta_id = id;
        reset_warp(w, w.active_lanes);
    }
}

void Program::reset_warp(WarpState& w, std::uint32_t lanes) const {
    w.ur = {};
    w.upred = {};
    w.sync_stack.clear();
    w.issue_mask = 0;
    w.waiting_barrier = -1;
    w.barrier_result = 0;
    w.preferred_lanes = 0;
    w.done = false;
    if (!local_ops_.empty()) {
        // Restore the initial shape as well as zero contents. Only
        // lane zero has backing until the other lanes first touch it.
        std::fill(w.local.begin(), w.local.end(), 0);
        for (auto& bytes : w.lane_local) bytes.clear();
    }
    for (auto bits = lanes; bits; bits &= bits - 1) {
        auto& t = w.threads[std::countr_zero(bits)];
        std::fill_n(t.gpr.begin(), written_gprs_, 0u);
        t.pred = {};
        t.pc = 0;
        t.rpc = 0;
        t.call_depth = 0;
        t.exited = false;
        t.active = true;
    }
}

unsigned Program::independent_span(const Kernel& kernel, const CtaState& cta,
                                   std::uint64_t pc) const {
    const auto word = pc / 16;
    if (pc % 16 || word >= entries_.size()) return 0;
    const auto id = entries_[word];
    const auto tag = id & kTagMask;
    if (id == kNoBlock || tag == kGlobalTag || tag == kLocalTag) return 0;
    if (!tag && blocks_[id].loop.span) return 0;
    // Include every encoded word, notably predicated-off instructions
    // and NOP padding. A scoreboard held by any warp vetoes the block.
    const auto span = tag ? 1u : static_cast<unsigned>(blocks_[id].words);
    // Peers may be polling an mbarrier. Preserve every scheduling
    // decision, even for operations updating only registers.
    if (!cta.mbarriers.empty() && (span != 1 || tag == kSharedTag)) return 0;
    unsigned waits = 0;
    for (unsigned i = 0; i < span; ++i)
        waits |= kernel.predecoded[word + i].inst->schedule.req_bit_set;
    if (waits >> cta.sb_group_count.size()) return 0;
    for (; waits; waits &= waits - 1)
        if (cta.sb_group_count[std::countr_zero(waits)]) return 0;
    return span;
}

bool Program::execute_shared(CtaState& cta, unsigned warp, std::uint64_t pc,
                             std::uint32_t mask) const {
    if (shared_ops_.empty() || pc % 16 || pc / 16 >= entries_.size()) return false;
    const auto id = entries_[pc / 16];
    if ((id & kTagMask) != kSharedTag || !cta.mbarriers.empty()) return false;
    // In fast mode LDGSTS data is visible immediately, including open
    // copies. The worker checks waits on sealed groups before each call.
    // Matrix instructions also commit their data synchronously.
    const auto& op = shared_ops_[id & ~kTagMask];
    auto& w = cta.warps[warp];
    if (!op.execute(w, mask, cta.shared)) return false;
    for (auto bits = mask; bits; bits &= bits - 1)
        w.threads[std::countr_zero(bits)].pc = pc + 16;
    w.issue_mask = mask;
    w.preferred_lanes = mask;
    return true;
}

std::uint64_t Program::execute(WarpState& w, std::uint64_t pc,
                               std::uint32_t mask, std::uint64_t remaining,
                               FastExecutionStats& stats, MemoryService* memory,
                               const LaunchEnv* env, const CtaState* cta) const {
    if (!mask || !remaining || pc % 16 || pc / 16 >= entries_.size() ||
        entries_[pc / 16] == kNoBlock) return 0;

    // While two runnable PC groups could converge, keep single-issue
    // interleaving. Otherwise adjacent broadcasts, arithmetic and ordinary
    // transfers share a scheduling decision, with a bounded issue count.
    bool uniform_pc = true;
    for (auto other = ~mask; other; other &= other - 1) {
        const auto& lane = w.threads[std::countr_zero(other)];
        if (lane.active && !lane.exited) {
            uniform_pc = false;
            break;
        }
    }

    std::uint64_t issued = 0;
    bool advance_pc = false;
    while (issued < remaining && issued < kBlockLimit && pc / 16 < entries_.size()) {
        const auto id = entries_[pc / 16];
        if (id == kNoBlock) break;
        if (const auto tag = id & kTagMask) {
            const auto index = id & ~kTagMask;
            // A peer may be polling an mbarrier. Keep the scheduling
            // turns of uniform address setup and the DSMEM rank read
            // so the new lowering does not move an arrival across polls.
            const bool separate = cta && !cta->mbarriers.empty() &&
                (tag == kUniformTag || tag == kLocalTag ||
                 (tag == kIndexTag && index_ops_[index].sr == 136));
            if (separate && issued) break;
            if (tag == kGuardTag) {
                const bool invert = index & kInvert;
                auto bits = mask;
                for (; bits; bits &= bits - 1)
                    if (w.threads[std::countr_zero(bits)].pred[index & 7] != invert) break;
                if (bits) break;  // even one executing lane needs normal control flow
            } else if (tag == kIndexTag) {
                if (!env || !cta || !index_ops_[index].execute(w, mask, *env, *cta)) break;
                if (!index_ops_[index].uniform) ++stats.simd_instructions;
            } else if (tag == kUniformTag) {
                uniform_ops_[index].execute(w, mask);
            } else if (tag == kGlobalTag) {
                if (!memory || !memory_ops_[index].execute(w, mask, *memory)) break;
                ++stats.coalesced_instructions;
            } else if (tag == kLocalTag) {
                if (env && env->cluster != std::array<std::uint32_t, 3>{1, 1, 1}) break;
                if (!local_ops_[index].execute(w, mask)) break;
            } else if (tag == kSharedTag) {
                break; // separate scheduling turn, even for a uniform load
            } else {
                if (!memory || !broadcasts_[index].execute(w, mask, *memory)) break;
                ++stats.broadcast_instructions;
            }
            ++issued;
            pc += 16;
            advance_pc = true;
            if (!uniform_pc || separate) break;
            continue;
        }
        const auto& block = blocks_[id];
        if (!uniform_pc || block.words > remaining - issued) break;
        if (issued && (block.loop.span || block.words > kBlockLimit - issued)) break;
        if (block.ops.empty()) {
            issued += block.words;
            pc += 16 * block.words;
            advance_pc = true;
            continue;
        }
        const auto count = block.run(w, pc, mask, remaining - issued, stats);
        issued += count;
        pc += 16 * count;
        advance_pc = !block.loop.span;
        if (block.loop.span) break;  // a branch may have split the warp
    }
    // Retire only the successful prefix. A declined operation will be
    // retried by the scalar path at the correct PC with all prior writes.
    if (advance_pc && mask == ~0u) {
        for (auto& t : w.threads) t.pc = pc;
    } else if (advance_pc) {
        for (auto bits = mask; bits; bits &= bits - 1)
            w.threads[std::countr_zero(bits)].pc = pc;
    }
    if (issued) {
        w.issue_mask = mask;
        if (advance_pc) w.preferred_lanes = mask;
    }
    return issued;
}

}  // namespace semu::fast
