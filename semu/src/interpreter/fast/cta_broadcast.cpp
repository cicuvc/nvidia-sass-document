#include "cta_broadcast.hpp"

#include <array>

#include <semu/decoder/decoded_access.hpp>
#include <semu/interpreter/interpreter.hpp>

#include "../common/integer.hpp"
#include "broadcast.hpp"
#include "internal.hpp"
#include "uniform.hpp"

namespace semu::fast {
namespace {

using M = isa::Mnemonic;
constexpr unsigned kTidX = 33, kCtaidX = 37;  // encoded S2R/S2UR selectors

// Target one ordinary memory lock stripe per column. This is a scheduling
// hint. The bounds and non-aliasing proof does not depend on lock geometry.
constexpr unsigned kColumnBytes = 512;

// Within a short scalar program, first and last suffice to describe a
// nondecreasing affine function of CTAID.X. Reject wrapping arithmetic,
// carries and variable-by-variable products. This proof only decides
// issue order. All memory operations still go through MemoryService.
struct GridAddresses {
    struct Value {
        std::uint32_t first, last;
        static Value constant(std::uint32_t n) { return {n, n}; }
    };
    std::array<Value, kNumGprs> regs{};
    std::array<Value, kNumGprs> uniform{};  // includes canonical URZ at 255
    std::optional<GlobalOp> load;

    // a*b+c stays affine when one factor is constant. Testing the last
    // element then proves the absence of overflow over the entire grid.
    static bool mad(Value& out, Value a, Value b, Value c) {
        if (a.first != a.last && b.first != b.last) return false;
        const auto last = std::uint64_t{a.last} * b.last + c.last;
        if (last > UINT32_MAX) return false;
        out = {a.first * b.first + c.first, static_cast<std::uint32_t>(last)};
        return true;
    }

    bool apply(const UniformOp& op) {
        if (load) return false;
        auto read = [&](unsigned i) {
            return op.src[i] == UniformOp::kImmediate ?
                Value::constant(static_cast<std::uint32_t>(op.literal)) : uniform[op.src[i]];
        };
        const Value a = read(0), b = read(1), c = read(2);
        auto& dst = uniform[op.dst];
        using U = UniformOp::Code;
        switch (op.code) {
            case U::kMove: dst = a; return true;
            case U::kLea: return mad(dst, a, Value::constant(1u << op.aux), b);
            case U::kLeaHigh:
                // UPs start clear and all accepted LEAs have zero carry.
                if (op.carry_in >= kTrue || c.last || a.last > (UINT32_MAX >> op.aux))
                    return false;
                dst = b;
                return true;
            case U::kMadUnsigned64:
                if (op.src[2] != kZero || !mad(dst, a, b, {})) return false;
                uniform[op.dst + 1] = {};
                return true;
            default: return false;
        }
    }

    bool preserves(unsigned dst, unsigned words) const {
        return dst + words <= load->address || dst >= load->address + 2u;
    }

    bool apply(const Op& op) {
        if (op.predicate_only() || op.dst == kZero) return true;
        if (load) return preserves(op.dst, op.writes_pair() ? 2 : 1);
        for (const auto& s : op.src) if (s.mod != Mod::kNone) return false;
        auto read = [&](Source s) {
            if (s.kind == Kind::kLiteral) return Value::constant(s.value);
            return s.kind == Kind::kUniform ? uniform[s.value] : regs[s.value];
        };
        const Value a = read(op.src[0]), b = read(op.src[1]);
        auto& dst = regs[op.dst];
        switch (op.code) {
            case Code::kMov: dst = a; return true;
            case Code::kMad: return mad(dst, a, b, read(op.src[2]));
            case Code::kAddPair:
                if (read(op.src[0].high()).last || read(op.src[1].high()).last ||
                    !mad(dst, a, Value::constant(1), b)) return false;
                regs[op.dst + 1] = {};
                return true;
            default: return false;
        }
    }

    bool apply(const Broadcast& op, MemoryService& memory) {
        if (load) return false;
        const auto width = mem_width_info(op.size);
        MemValue words;
        if (!memory.ldc(op.bank, op.displacement, width, words).ok()) return false;
        for (unsigned i = 0; i < (width.bytes + 3u) / 4; ++i)
            (op.uniform ? uniform : regs)[op.destination + i] = Value::constant(words[i]);
        return true;
    }

    bool apply(const IndexOp& op, unsigned grid) {
        if (load) return !op.uniform && preserves(op.destination, 1);
        if (op.sr != kCtaidX) return false;
        (op.uniform ? uniform : regs)[op.destination] = {0, grid - 1};
        return true;
    }

    bool apply(const GlobalOp& op) {
        if (load) return false;
        load = op;
        return preserves(op.data, (op.width + 3) / 4);
    }

    bool disjoint(const GlobalOp& store, unsigned grid, const MemoryService& memory) const {
        // The one LDG and the final STG must name the same bytes. After
        // LDG we preserved the address pair and rejected all UR writes.
        if (!load || grid < 2 || load->address != store.address ||
            load->displacement != store.displacement || load->width != store.width ||
            load->descriptor != store.descriptor || memory.global_base().is_null())
            return false;
        if (store.descriptor != kZero &&
            (uniform[store.descriptor].last || uniform[store.descriptor + 1].last))
            return false;
        const auto [first, last] = regs[store.address];
        if (regs[store.address + 1].last || last <= first) return false;
        const auto base = std::int64_t{first} + store.displacement;
        const auto bytes = std::uint64_t{grid} * store.width;
        return base >= 0 && base % store.width == 0 && last - first == bytes - store.width &&
               static_cast<std::uint64_t>(base) + bytes <= memory.global_size();
    }
};

bool uniform_integer(const DecodedInstruction& inst) {
    switch (inst.mnemonic) {
        case M::kUIADD3: case M::kUIADD3_64: case M::kULEA:
        case M::kUIMAD: case M::kUMOV: case M::kUSHF: break;
        default: return false;
    }
    // Reject implicit constant operands and any conversion from a lane
    // register. Only UR, UP and integer literals can feed these operations.
    if (inst.shape_variant >= isa::kNumVariants) return false;
    for (unsigned i = 0; i < inst.n_ops; ++i) {
        const auto* field = shape::operand_field(inst.shape_variant, &inst, i);
        if (!field) return false;
        using K = shape::OperandKind;
        switch (static_cast<K>(field->kind)) {
            case K::kUniformRegister: case K::kUniformPredicate:
            case K::kSImm: case K::kUImm: break;
            default: return false;
        }
    }
    return true;
}

bool plain_exit(const DecodedInstruction& inst) {
    return inst.mnemonic == M::kEXIT && !inst.guard_uniform &&
           shape::op_value(inst, "Pp") == kTrue && !shape::op_flag(inst, "Pp", 2);
}

// The only thread-varying value allowed before EXIT is TID.X, consumed
// solely by one integer comparison against a literal. Evaluate the guard
// for the entire block, including warps that will have no surviving lane.
std::optional<unsigned> elect(const Op& op, unsigned tid, unsigned threads, bool keep_set) {
    if (op.code != Code::kCompare || op.logical || op.condition != kTrue ||
        tid == kZero || op.src[0] != Source{tid, Kind::kGpr}) return {};
    const auto& rhs = op.src[1];
    if (rhs.kind != Kind::kLiteral && rhs != Source{}) return {};
    const auto sign = (op.aux & 8) ? 0x80000000u : 0;
    const auto y = sign ^ (rhs.kind == Kind::kLiteral ? rhs.value : 0u);
    std::optional<unsigned> survivor;
    for (unsigned i = 0; i < threads; ++i) {
        const auto x = sign ^ i;
        const bool pred = op.aux & (x < y ? 1 : x == y ? 2 : 4);
        if (pred != keep_set) continue;
        if (survivor) return {};
        survivor = i;
    }
    return survivor;
}

void accumulate(FastExecutionStats& total, const FastExecutionStats& warp, unsigned count) {
    total.fast_fp_ops += count * warp.fast_fp_ops;
    total.precise_fallback_ops += count * warp.precise_fallback_ops;
    total.ignored_modifier_ops += count * warp.ignored_modifier_ops;
    total.any_fast_fp |= warp.any_fast_fp;
    total.simd_instructions += count * warp.simd_instructions;
    total.jit_instructions += count * warp.jit_instructions;
    total.broadcast_instructions += count * warp.broadcast_instructions;
    total.coalesced_instructions += count * warp.coalesced_instructions;
}

}  // namespace

std::optional<CtaBroadcast> CtaBroadcast::lower(const Kernel& kernel, const LaunchEnv& env,
                                                 const RunOptions& options,
                                                 MemoryService* memory) {
    const auto threads = env.block[0];
    if (threads < 64 || threads % 32 || env.block[1] != 1 || env.block[2] != 1 ||
        !options.memory.has_global() || options.memory.fabric || options.retain_cta_state)
        return {};
    CtaBroadcast plan;
    const auto grid = env.grid[0];
    const auto workers = static_cast<unsigned>(options.worker_count);
    std::optional<GridAddresses> addresses;
    // The widest scalar transfer is 16 bytes. Smaller grids cannot
    // contain a full tile after the initial per-worker assignments.
    if (memory && workers > 1 && workers <= 256 && grid >= workers * (kColumnBytes / 16 + 1) &&
        env.grid[1] == 1 && env.grid[2] == 1)
        addresses.emplace();
    const auto& words = kernel.predecoded;
    auto get = [&](unsigned i) -> const DecodedInstruction* {
        return i < words.size() && words[i].unique ? words[i].inst.get() : nullptr;
    };
    unsigned tid = kZero;
    std::optional<Op> test;
    bool loaded = false;
    unsigned start = 0;
    auto flush = [&](unsigned end) {
        if (end > start) plan.steps_.push_back({start * 16, end - start, nullptr});
    };
    for (unsigned i = 0; i < 128; ++i) {
        const auto* inst = get(i);
        if (!inst || !interpreter_handles(*inst)) return {};
        if (plain_exit(*inst)) {
            if (!loaded || !test || inst->guard_pred != test->dst) return {};
            const auto survivor = elect(*test, tid, threads, inst->guard_not);
            const auto* write = get(i + 1);
            const auto* end = get(i + 2);
            if (!survivor || !write || !end || !plain_exit(*end) ||
                end->guard_pred != kTrue || end->guard_not) return {};
            const auto store = GlobalOp::lower(*write);
            if (!store || !store->write || store->guard != kTrue) return {};
            flush(i);
            plan.issues_ = (i + 1) * (threads / 32) + 2;
            plan.survivor_ = *survivor;
            plan.predicate_ = test->dst;
            plan.keep_set_ = inst->guard_not;
            plan.store_ = *store;
            // Only reorder complete tiles of independent, in-bounds CTAs,
            // with enough budget for the entire launch. A partial grant
            // still uses the normal retry protocol for its individual CTA.
            if (addresses && std::uint64_t{grid} * plan.issues_ <= options.instruction_limit &&
                addresses->disjoint(*store, grid, *memory)) {
                const unsigned span = workers * (kColumnBytes / store->width);
                plan.workers_ = workers;
                plan.end_ = grid - (grid - workers) % span;
            }
            return plan;
        }
        if (inst->guard_pred != kTrue || inst->guard_not) return {};
        if (inst->mnemonic == M::kNOP) continue;
        if (const auto op = UniformOp::lower(*inst)) {
            // An instruction writing a UR may still consume TID.X or
            // another lane-varying value (R2UR, REDUX).
            if (op->reads_lanes()) return {};
            if (addresses && !addresses->apply(*op)) addresses.reset();
            continue;
        }
        if (uniform_integer(*inst)) {
            addresses.reset();
            flush(i);
            plan.steps_.push_back({i * 16, 1, inst});
            start = i + 1;
            continue;
        }
        // Once TID.X appears, reject any other read or overwrite of it,
        // including an implicit high word of a register pair.
        auto overlaps = [&](unsigned reg, unsigned count = 1) {
            return tid != kZero && reg <= tid && tid - reg < count;
        };
        if (const auto index = IndexOp::lower(*inst)) {
            if (addresses && !addresses->apply(*index, grid)) addresses.reset();
            if (index->sr == kTidX && tid == kZero) tid = index->destination;
            else if (index->sr < kCtaidX || (!index->uniform && overlaps(index->destination)))
                return {};
            continue;
        }
        if (const auto b = Broadcast::lower(*inst)) {
            if (addresses && !addresses->apply(*b, *memory)) addresses.reset();
            if (!b->uniform && overlaps(b->destination, (mem_width_info(b->size).bytes + 3) / 4))
                return {};
            continue;
        }
        if (const auto load = GlobalOp::lower(*inst)) {
            if (addresses && !addresses->apply(*load)) addresses.reset();
            if (load->write || overlaps(load->address, 2) ||
                overlaps(load->data, (load->width + 3) / 4)) return {};
            loaded = true;
            continue;
        }
        const auto op = fast::lower(*inst, options.fast_fp_fallback);
        if (!op || op->condition != kTrue || op->carry_in2 != kFalse || op->collective())
            return {};
        if (addresses && !addresses->apply(*op)) addresses.reset();
        if (op->predicate_writes()) {
            if (test || tid == kZero || op->code != Code::kCompare) return {};
            test = *op;
            continue;
        }
        if (overlaps(op->dst, op->writes_pair() ? 2 : 1)) return {};
        for (unsigned j = 0; j < op->src.size(); ++j) {
            const auto& src = op->src[j];
            if (src.kind == Kind::kGpr && overlaps(src.value, op->reads_pair(j) ? 2 : 1))
                return {};
        }
    }
    return {};
}

unsigned CtaBroadcast::grid_id(unsigned ticket) const {
    if (ticket < workers_ || ticket >= end_) return ticket;
    // Transpose a tile with one column per worker and roughly one memory
    // stripe of single-element stores per column. The initial assignments
    // and the partial tail remain unchanged. Each ticket names one CTA.
    const unsigned height = kColumnBytes / store_.width;
    const auto offset = (ticket - workers_) % (height * workers_);
    return ticket - offset + (offset % workers_) * height + offset / workers_;
}

bool CtaBroadcast::execute(CtaState& cta, const Program& program, const LaunchEnv& env,
                           MemoryService& memory, FastExecutionStats& total) const {
    auto& warp = cta.warps[survivor_ / 32];
    warp.cta_id = cta.cta_id;
    FastExecutionStats stats;
    auto issue = [&] {
        for (const auto& s : steps_) {
            if (s.uniform) {
                const auto op = s.uniform->mnemonic == M::kUSHF ? execute_bits : execute_integer;
                if (!op(warp, ~0u, *s.uniform, memory).ok()) return false;
            } else if (program.execute(warp, s.pc, ~0u, s.words, stats, &memory, &env, &cta) !=
                       s.words) return false;
        }
        const auto lane = survivor_ % 32;
        for (unsigned i = 0; i < 32; ++i)
            if ((warp.threads[i].pred[predicate_] == keep_set_) != (i == lane)) return false;
        // This is the first externally visible write. A declined store
        // changes no bytes and the regular scheduler can retry the CTA.
        return store_.execute(warp, 1u << lane, memory);
    };
    const bool success = issue();
    // A uniform scalar step can only define UR/UP. Every GPR write
    // belongs to the ordinary plan, even if the store was declined.
    program.reset_warp(warp, ~0u);
    if (!success) return false;
    accumulate(total, stats, cta.warps.size());
    ++total.coalesced_instructions; // one surviving warp executes STG
    return true;
}

}  // namespace semu::fast
