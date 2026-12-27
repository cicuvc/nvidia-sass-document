// Translate a decoded word once to its physical register accesses and timing
// policy. No interpretation of disassembly text, no second ISA decoder.
#include "mechanism_internal.hpp"
#include "../tensor/tmem_transfer.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <string>
#include <string_view>

#include <semu/decoder/decoded_access.hpp>
#include <semu/decoder/shape_in.hpp>
#include <semu/interpreter/interpreter.hpp>

namespace semu::mechanism_detail {
namespace {

using File = RegisterFile;
using Kind = shape::OperandKind;
using Name = std::string_view;

std::uint64_t size_bits(const DecodedInstruction& inst, Name key) {
    if (inst.shape_variant >= isa::kNumVariants) return 0;
    const int index = isa::metadata::size_key_index(key);
    if (index < 0) return 0;
    const auto fn = isa::metadata::kSizeFns[inst.shape_variant][index];
    return fn ? static_cast<std::uint64_t>(std::max<std::int64_t>(0, fn(inst.word))) : 0;
}

unsigned word_count(std::uint64_t bits) {
    return static_cast<unsigned>((std::clamp<std::uint64_t>(bits, 1, 8192) + 31) / 32);
}

bool split_texture_result(isa::Mnemonic op) {
    using enum isa::Mnemonic;
    return op == kTEX || op == kTLD || op == kTLD4 ||
           op == kTXD || op == kTXQ || op == kTMML;
}

// ILABEL is the physical operand footprint. ISRC_A may describe the whole
// address even when Ra is 32 bits and the remaining component is a UR pair.
unsigned operand_words(const DecodedInstruction& inst, Name name) {
    if (split_texture_result(inst.mnemonic)) {
        // Hopper's label describes the encoded base. ISRC_A/B include
        // all coordinates and derivatives, e.g. four words for TXD.2D Rb.
        if (inst.architecture == Architecture::kSm90 && (name == "Ra" || name == "Rb")) {
            const auto bits = size_bits(inst, name == "Ra" ? "ISRC_A_SIZE" : "ISRC_B_SIZE");
            return bits ? word_count(bits) : 0;
        }
        // Rd and Rd2 are independently allocated. Blackwell TEX, TLD,
        // TLD4 and TXD omit IDEST2_SIZE. Each pair of enabled channels
        // occupies two words or, with 16-bit conversion, one packed word.
        if (name == "Rd2") {
            const auto mask = static_cast<unsigned>(shape::op_value(inst, "wmsk").value_or(15));
            const auto count = std::popcount(mask & 15u);
            if (count <= 2) return 0;
            if (const auto bits = size_bits(inst, "IDEST2_SIZE")) return word_count(bits);
            return count == 4 && !shape::slot_value(inst, "rm16").value_or(0) ? 2 : 1;
        }
    }
    if (name == "Rd" || name == "URd")
        return word_count(size_bits(inst, "IDEST_SIZE"));
    if (name == "Rd2" || name == "URd2")
        return word_count(size_bits(inst, "IDEST2_SIZE"));
    if (auto bits = size_bits(inst, "ILABEL_" + std::string(name) + "_SIZE"))
        return word_count(bits);
    if (name == "Rb2") return word_count(size_bits(inst, "ISRC_B2_SIZE"));
    if (name.starts_with("UR")) name.remove_prefix(1);
    if (name.size() == 2 && name.front() == 'R' &&
        name.back() >= 'a' && name.back() <= 'i') {
        std::string key = "ISRC_A_SIZE";
        key[5] = static_cast<char>('A' + name[1] - 'a');
        return word_count(size_bits(inst, key));
    }
    return 1;
}

void add_range(Plan& plan, File file, unsigned base, unsigned words,
               Role role, unsigned reuse = 0) {
    // PT/UPT/RZ/URZ do not occupy physical registers. The decoder maps
    // SM90/SM100 URZ to 255 before accesses reach the model.
    const unsigned limit = file == File::kGpr ? 255 : file == File::kUniform ? kNumUrs : 7;
    if (base >= limit) return;
    for (unsigned n = 0; n < std::min(words, limit - base); ++n) {
        const Register reg{file, base + n};
        // Aliased sources create a single physical dependency. Preserve a
        // non-accumulator use if one word feeds both input ports.
        auto same = [&](const Access& old) {
            if (old.reg != reg) return false;
            if (old.role == Role::kGuard || role == Role::kGuard)
                return old.role == role;
            return old.write() == (role == Role::kWrite);
        };
        auto found = std::find_if(plan.accesses.begin(), plan.accesses.end(), same);
        if (found == plan.accesses.end())
            plan.accesses.push_back({reg, role, n, reuse});
        else if (role == Role::kRead)
            found->role = Role::kRead;
    }
}

void decode_accesses(const DecodedInstruction& inst, Plan& plan) {
    if (inst.guard_pred >= 0 && inst.guard_pred < 7 && !plan.commit && !plan.depbar)
        add_range(plan, inst.guard_uniform ? File::kUniformPredicate : File::kPredicate,
                  static_cast<unsigned>(inst.guard_pred), 1, Role::kGuard);
    if (inst.shape_variant >= isa::kNumVariants) return;
    const auto& shape_info = shape::kShapeManifests[inst.shape_variant];
    for (unsigned i = 0; i < shape_info.n_ops; ++i) {
        const Name slot = shape_info.ops[i].slot;
        if (slot == "UPg" || slot == "Pg") continue;
        const auto* operand = shape::operand_field(inst.shape_variant, &inst, i);
        if (!operand) continue;
        const auto kind = static_cast<Kind>(operand->kind);
        if (kind == Kind::kBindlessConstant) {
            add_range(plan, File::kUniform, shape::constant_bank(*operand), 2, Role::kRead);
            continue;
        }
        if (kind != Kind::kRegister && kind != Kind::kUniformRegister &&
            kind != Kind::kPredicate && kind != Kind::kUniformPredicate) continue;
        const auto base = static_cast<unsigned>(shape::operand_value_as_i64(*operand));
        if (kind == Kind::kPredicate || kind == Kind::kUniformPredicate) {
            const bool output = slot == "Pu" || slot == "Pv" ||
                                slot == "UPu" || slot == "UPv";
            // High halves of divergent handles accumulate mismatches.
            // The initial R2UR replaces Pu without reading its old value.
            if (inst.mnemonic == isa::Mnemonic::kR2UR && slot == "Pu" &&
                shape::slot_value(inst, "OR").value_or(0))
                add_range(plan, File::kPredicate, base, 1, Role::kRead);
            add_range(plan, kind == Kind::kPredicate ? File::kPredicate : File::kUniformPredicate,
                      base, 1, output ? Role::kWrite : Role::kRead);
            continue;
        }
        const auto file = kind == Kind::kRegister ? File::kGpr : File::kUniform;
        const bool dest = slot == "Rd" || slot == "Rd2" ||
                          slot == "URd" || slot == "URd2";
        const Role role = dest ? Role::kWrite :
                          slot == "Rc" || slot == "URc" ? Role::kAccumulator : Role::kRead;
        const auto reuse = slot == "Ra" ? 1 : slot == "Rb" ? 2 : slot == "Rc" ? 3 : 0;
        Name index_key = slot == "URd" ? "IDEST_INDEX_RF_SIZE" :
                         slot == "URc" ? "ISRC_C_INDEX_RF_SIZE" :
                         slot == "URb" ? "ISRC_B_INDEX_RF_SIZE" : "";
        if (!index_key.empty()) {
            if (auto bits = size_bits(inst, index_key)) {
                add_range(plan, File::kUniform, base, 1, Role::kSelector);
                plan.indexed.push_back({base, word_count(bits), role});
                continue;
            }
        }
        add_range(plan, file, base, operand_words(inst, slot), role, reuse);
    }

    // PR and UPR are special operand tokens rather than numbered predicates.
    // The immediate mask is exact. Register masks are narrowed at issue.
    const Name name = isa::mnemonic_name(inst.mnemonic);
    if (name == "LDTM" || name == "STTM") {
        // Layouts 4/5 use a warp-collective address but transfer data on
        // opposite half-warps. Back-to-back loads often target the same Rd.
        const auto layout = shape::slot_value(inst, "layout").value_or(2);
        if (layout == 4 || layout == 5)
            for (auto& a : plan.accesses)
                if (a.reg.file == File::kGpr)
                    a.lanes = layout == 4 ? 0x0000ffffu : 0xffff0000u;
    }
    if (name == "R2P" || name == "P2R" || name == "UR2UP" || name == "UP2UR") {
        const auto file = name.starts_with("U") ? File::kUniformPredicate : File::kPredicate;
        const auto role = name == "R2P" || name == "UR2UP" ? Role::kWrite : Role::kRead;
        if (const auto rb = shape::op_value(inst, "Rb"))
            plan.predicate_mask = Register{File::kGpr, static_cast<unsigned>(*rb)};
        if (const auto urb = shape::op_value(inst, "URb"))
            plan.predicate_mask = Register{File::kUniform, static_cast<unsigned>(*urb)};
        const unsigned bits = static_cast<unsigned>(shape::op_value(inst, "Sb").value_or(127));
        for (unsigned i = 0; i < 7; ++i)
            if (bits & (1u << i)) add_range(plan, file, i, 1, role);
    }
}

Name virtual_queue(const DecodedInstruction& inst) {
    if (inst.shape_variant >= isa::kNumVariants) return {};
    const auto& variant = isa::kVariants[inst.shape_variant];
    for (unsigned i = 0; i < variant.npreds; ++i)
        if (Name(variant.preds[i].key) == "VIRTUAL_QUEUE")
            return variant.preds[i].value;
    return {};
}

void decode_barrier(const DecodedInstruction& inst, Plan& plan) {
    const auto get = [&](const char* field, int fallback) {
        return static_cast<int>(shape::op_value(inst, field).value_or(fallback));
    };
    if (plan.depbar) {
        plan.drain_mask = get("scoreboard_list", 0x3f) & 0x3f;
        plan.count_sb = get("sbidx", -1);
        plan.threshold_ur = get("URb", -1);
        plan.threshold = get("cnt", 0) & 0x3f;
    }
    using Op = isa::Mnemonic;
    const auto op = inst.mnemonic;
    if (inst.architecture == Architecture::kSm100) {
        if (op == Op::kUBLKCP &&
            (shape::slot_value(inst, "src") == 1) != (shape::slot_value(inst, "dst") == 1) &&
            !shape::slot_value(inst, "multicast").value_or(0) &&
            !shape::slot_value(inst, "byte_mask").value_or(0))
            plan.bulk_size_ur = get("URc", 255);
        plan.tmem_pair = shape::slot_value(inst, "cluster_sz").value_or(0) != 0;
        plan.tmem_copy4 = op == Op::kUTCCP && shape::slot_value(inst, "mode") == 2;
        plan.tmem_store_wait = inst.variant_class == isa::VariantClass::kfence_t_;
        plan.tmem_flush = op == Op::kUTCBAR && get("URa", -1) == -1;
        if (op == Op::kUTCHMMA || op == Op::kUTCIMMA || op == Op::kUTCQMMA ||
            op == Op::kUTCMXQMMA || op == Op::kUTCOMMA) {
            auto& t = plan.tmem;
            t.descriptor = get("URh", 255);
            t.scaled = shape::op_lookup(inst, "tmemI") != nullptr;
            t.tmem_a = shape::op_lookup(inst, "tmemA") != nullptr;
            t.ws = shape::slot_value(inst, "ws").value_or(0);
            t.reuse = shape::slot_value(inst, t.ws ? "reuse_b" : "reuse_a").value_or(0);
            t.buffer = shape::slot_value(inst, "buffer").value_or(0) & 3;
            t.measured_as = inst.variant_class == isa::VariantClass::kutchmma_1cta__A_tmem && !t.ws;
        }
        if (op == Op::kLDTM || op == Op::kSTTM) {
            const bool load = op == Op::kLDTM;
            const auto layout = shape::slot_value(inst, "layout").value_or(2);
            const auto num = shape::slot_value(inst, "num").value_or(0);
            const bool packed = shape::slot_value(inst, load ? "pack" : "expand").value_or(0);
            auto& t = plan.tmem;
            t.columns = TmemTransfer::shape(layout, num, packed).columns;
            t.same_parity = layout == 1;
            t.base = get(load ? "URb" : "URc", 255);
            t.odd_offset = get(load ? "Sb_offset" : "Sc_offset", 0) & 1;
            t.observed_load = load && layout == 2 && !packed &&
                              (num == 0 || num == 1 || num == 4);
        }
    }
    plan.async_copy = op == Op::kLDGSTS;
    plan.bulk_store = op == Op::kUTMASTG || op == Op::kUTMAREDG ||
                      ((op == Op::kUBLKRED || op == Op::kUBLKCP) &&
                       shape::slot_value(inst, "dst") != 1);
    plan.bulk_transfer = plan.bulk_store || op == Op::kUTMALDG || op == Op::kUBLKCP ||
                         op == Op::kUBLKRED ||
                         op == Op::kSTAS || op == Op::kREDAS || op == Op::kUGETNEXTWORKID;
    plan.bulk_commit = op == Op::kUTMACMDFLUSH;
    const Name name = isa::mnemonic_name(inst.mnemonic);
    if (name == "WARPGROUP") {
        plan.gmma_wait = get("gsbcnt", -1);
        plan.gmma_fence = Name(isa::variant_class_name(inst.variant_class)) ==
                          "warpgroup_arrive_";
    } else if (name.ends_with("GMMA")) {
        plan.gmma_commit = get("gsb", 7) == 0;
        plan.bgmma_sr = inst.architecture == Architecture::kSm90 && op == Op::kBGMMA &&
                        shape::op_lookup(inst, "Rb");
    }
}

// Directed register inputs observed in compiler schedules. Instructions
// sharing service need not collect the same operands at the same clock.
void classify_inputs(const DecodedInstruction& inst, Name name, Name variant,
                     bool wide_convert, Plan& plan) {
    const auto arch = plan.architecture;
    const bool gb202 = arch == Architecture::kSm120;
    if (name == "LDG") {
        plan.collector = Collector::kAddress;
        plan.ldg_descriptor = shape::op_lookup(inst, "memoryDescriptor") != nullptr;
    } else if (!gb202 && (name == "STG" || name == "STS")) {
        const auto bits = size_bits(inst, "ILABEL_Rb_SIZE");
        if (name == "STG" && shape::op_lookup(inst, "Rb2"))
            plan.collector = Collector::kSplitStore;
        else if (bits == 64 || (name == "STG" && bits == 128))
            plan.collector = Collector::kWideStore;
        else if (arch == Architecture::kSm90 && (bits == 32 || bits == 128))
            plan.collector = Collector::kHopperStore;
    } else if (!gb202 && variant == "shfl__RII") {
        plan.collector = Collector::kShuffle;
    } else if (name == "MUFU") {
        const auto op = shape::slot_value(inst, "mufuop").value_or(0);
        plan.collector = !gb202 && op == 4 ? Collector::kReciprocal : Collector::kMufu;
        plan.double_input = op == 6 || op == 7;  // RCP64H / RSQ64H
        if (!gb202 && op == 2) plan.fma_w4_slot = 2;  // FFMA -> EX2
    } else if (name == "NANOSLEEP") {
        plan.collector = Collector::kSleep;
        plan.sync_sleep = shape::slot_value(inst, "syncs").value_or(0) != 0;
    } else if (name == "REDUX" || name == "CREDUX") {
        plan.collector = Collector::kRedux;
    } else if (variant == "syncs_phasechk_") {
        plan.collector = Collector::kPhaseCheck;
    } else if (variant == "ret__REL") {
        plan.collector = Collector::kRelativeReturn;
    } else if (!gb202 && variant == "brx_") {
        // Gluon warp dispatch sign-extends the displacement from a c[2]
        // jump table just before BRX. Its upper word arrives at W4.
        plan.collector = Collector::kBranchHigh;
    } else if (variant == "ldc__RaNonRZ") {
        plan.fma_w4_slot = 1;
    } else if (arch == Architecture::kSm100 && variant == "syncs_arrive_") {
        plan.collector = Collector::kArrive;
        plan.fma_w4_slot = 2;
    } else if ((!gb202 && variant == "f2i__Rb_32b") ||
               variant == "f2f_f64_upconvert__R_R32_R_RRR" ||
               variant == "frnd__f32_R") {
        plan.fma_w4_slot = 2;
    } else if (variant == "f2i__Rb_64b" || variant == "f2f_f64_downconvert__RRR_RRR") {
        plan.double_input = true;
    } else if (name == "FLO" || (arch == Architecture::kSm100 && variant == "popc__RUR_RUR")) {
        plan.collector = Collector::kVoteMask;
    } else if (name == "I2F" && size_bits(inst, "ISRC_B_SIZE") == 64) {
        plan.collector = Collector::kWideI2f;
    } else {
        const bool narrow = !wide_convert &&
            (name == "I2F" || (!gb202 && name == "F2F") || (gb202 && name == "F2I") ||
             variant == "f2f_f32_upconvert__RRR_RRR");
        const bool fast_input = variant == "i2f_Rd64__Rb_16b" ||
            (!gb202 && (variant == "f2i__Rb_16b" || variant == "i2f_Rd64__Rb_32b"));
        if (narrow || fast_input || name == "POPC" || name == "MATCH" || name == "FCHK")
            plan.collector = Collector::kFastMio;
    }
}

// Calibrated service domains. read_latency and result_latency are measured
// relative to service start for queued operations. The individual constants
// and their evidence limits are listed in docs/MECHANISM.md.
void classify(Architecture arch, const DecodedInstruction& inst, Plan& plan) {
    const bool hopper = arch == Architecture::kSm90;
    const bool gb202 = arch == Architecture::kSm120;
    const Name name = isa::mnemonic_name(inst.mnemonic);
    const Name variant = isa::variant_class_name(inst.variant_class);
    const Name queue = virtual_queue(inst);
    plan.architecture = arch;
    if (name.starts_with("UCGABAR")) {
        plan.cluster_reader = !name.ends_with("SET");
        plan.cluster_writer = name.ends_with("SET") || name.ends_with("ARV");
    } else if (!gb202 && name == "EXIT") {
        plan.cluster_reader = true;
    }
    auto route = [&](Pipe pipe, Bypass bypass, MechanismTiming timing,
                     unsigned credits = 1) {
        plan.pipe = pipe;
        plan.bypass = bypass;
        plan.timing = timing;
        plan.credits = credits;
    };
    const bool scalar_fp64 = name == "DFMA" || name == "DMUL" ||
                             name == "DADD" || name == "DSETP" || name == "CLMAD";
    const bool wide_convert = (name == "F2F" || name == "I2F" || name == "F2I" ||
                               name == "FRND") &&
                              (size_bits(inst, "IDEST_SIZE") == 64 ||
                               size_bits(inst, "ISRC_B_SIZE") == 64);
    classify_inputs(inst, name, variant, wide_convert, plan);
    if (!gb202 && name == "CS2R") {
        const auto sr = shape::op_value(inst, "SRa").value_or(-1);
        plan.clock_sample = sr == 1 || (sr >= 80 && sr <= 83);
    }
    if (gb202 && (scalar_fp64 || wide_convert || name == "DMMA")) {
        const bool long_op = name == "DFMA" || name == "DMMA" || name == "CLMAD";
        const bool wide_result = size_bits(inst, "IDEST_SIZE") >= 64;
        route(Pipe::kFp64, Bypass::kNone,
              {8, long_op ? 56u : 48u, wide_result ? 19u : 18u}, wide_convert ? 6 : 7);
        plan.sm_shared = true;
        plan.min_gap = 2;
        plan.ordered = Order::kWide;
    } else if (hopper && inst.mnemonic == isa::Mnemonic::kHFMA2_MMA) {
        // GH100 HFMA2.MMA saturates the same local service as DADD.
        // Its fine/coarse visibility also tracks FP64 rather than HFMA2.
        route(Pipe::kFp64, Bypass::kHalfMma, {0, 8, 2}, 12);
    } else if (scalar_fp64) {
        // Unlike GB202's redirected fp64, H100 and B200 have local fixed
        // arithmetic. The calibrated H100 gap includes both halves of D.
        const bool clmad = name == "CLMAD";
        route(Pipe::kFp64, clmad ? Bypass::kClmad : Bypass::kDouble, {0, clmad ? 10u : 8u, 2}, 12);
        if (hopper && name == "DFMA" && !inst.schedule.yield_off) plan.min_gap = 3;
    } else if (queue == "$VQ_MUFU" || queue == "$VQ_FMA64" || name == "MUFU") {
        route(Pipe::kXU, Bypass::kNone, {6, 18, 8}, 2);
        plan.ordered = gb202 ? Order::kNarrow : Order::kNone;
        plan.min_gap = 2;
        plan.late_rf = true;
    } else if (name == "LDGDEPBAR") {
        route(Pipe::kFrontend, Bypass::kNone, {0, 45, 1});
    } else if (hopper && (name == "ULDC" || name == "LDCU")) {
        // Hopper ULDC is coupled. Blackwell LDCU below is decoupled with
        // a write scoreboard even when both load the ABI descriptor.
        const auto tap = size_bits(inst, "IDEST_SIZE") == 64 ? Bypass::kHopperUldc64
                                                             : Bypass::kHopperUldc;
        route(Pipe::kUniform, tap, {0, 5, 1});
    } else if (name == "LDC" || name == "LDCU" || name == "ULDC") {
        route(Pipe::kConstant, Bypass::kNone, {0, 32, 2}, 4);
    } else if (gb202 && name == "SETLMEMBASE") {
        // A 4x15 pad still failed intermittently on GB202. This is a
        // stress window, not a measured latency. IMechanismTiming may
        // override it through the result latency of SETLMEMBASE.
        route(Pipe::kSpecial, Bypass::kNone, {4, 96, 2}, 4);
    } else if (!gb202 && variant == "bmov_clear__Rd") {
        // H800 and B200 MACTIVE streams admit up to twelve W1EG
        // instructions before exposing their four-clock service rate.
        route(Pipe::kStateMove, Bypass::kNone, {0, 24, 1}, 6);
        plan.sm_shared = true;
    } else if (!hopper && name == "B2R") {
        // SR_CLOCKLO / B2R / req-NOP takes 32 (B200) or 33 (GB202)
        // clocks including W4 + W2. Pipelined reads settle at 14 or 15.
        route(Pipe::kBarrierRead, Bypass::kNone, {4, gb202 ? 27u : 26u, gb202 ? 15u : 14u}, 4);
        plan.sm_shared = !gb202;
    } else if (gb202 && name == "BMOV") {
        // BMOV enters through VQ_UNORDERED, then uses the same SM-wide
        // service as convergence-stack operations. A GPR write source
        // additionally occupies the subcore's late collector.
        const bool gpr = shape::op_value(inst, "Rb").value_or(255) != 255;
        route(Pipe::kStateMove, Bypass::kNone, {gpr ? 6u : 0u, 24, gpr ? 2u : 1u}, 4);
        plan.sm_shared = true;
        plan.late_rf = gpr;
        plan.min_gap = 4;
    } else if (gb202 && (name == "YIELD" || name == "NANOSLEEP" ||
                         name == "BSSY" || name == "BSYNC" || name == "WARPSYNC")) {
        // GB202 stream rates, see notes/sm120/cbu_topology.md. Separate
        // single-warp resolution from sustained aggregate service. Only
        // immediate-all WARPSYNC takes the local converged path.
        const bool local = name == "WARPSYNC" && variant.ends_with("__RIR");
        const bool handoff = name == "YIELD" || name == "NANOSLEEP";
        const bool mask = name == "WARPSYNC" && !local;
        const unsigned clocks = local ? 5 : mask ? 37 : name == "YIELD" ? 53 :
                                name == "NANOSLEEP" ? 94 : name == "BSYNC" ? 14 : 4;
        route(local ? Pipe::kControl : Pipe::kControlState, Bypass::kNone,
              {mask ? 6u : 0u, clocks, handoff ? 4u : mask ? 2u : 1u}, 12);
        plan.control_wait = name != "BSSY";
        plan.slow_guard = true;
        plan.sm_shared = !local;
        plan.late_rf = mask;
    } else if (name == "S2R" || name == "S2UR" || name == "BMOV") {
        const auto sr = shape::op_value(inst, "SRa").value_or(-1);
        const bool ctaid = sr >= 37 && sr <= 39;
        route(Pipe::kSpecial, Bypass::kNone, {0, ctaid ? 100u : 24u, 2}, 4);
    } else if (name == "R2UR") {
        // A fixed cross-lane operation with an early GPR collector. The
        // predicate output and uniform register have different taps.
        route(Pipe::kUniform, Bypass::kR2ur, {0, 15, 2}, 4);
    } else if (name == "REDUX") {
        route(Pipe::kSpecial, Bypass::kNone, {6, 16, 2}, 4);
    } else if (queue == "$VQ_SW_STATE") {
        // UTCATOMSWS claims both scoreboards despite using UDP encoding.
        route(Pipe::kSoftwareState, Bypass::kNone, {6, 32, 4}, 4);
        plan.sm_shared = true;
    } else if (queue == "$VQ_TEX" || queue == "$VQ_SUST" || queue == "$VQ_SUATOM") {
        // CUDA texture fetches and surface loads return in order in
        // these compiler schedules, including unclaimed intermediate
        // loads before DEPBAR.LE. Stores and atomics have separate VQs.
        const bool fetch = queue == "$VQ_TEX";
        const bool store = queue == "$VQ_SUST";
        const auto pipe = fetch ? Pipe::kTexture : store ? Pipe::kSurfaceStore : Pipe::kSurfaceAtomic;
        route(pipe, Bypass::kNone, {6, store ? 32u : 350u, 4}, 8);
        plan.collector = Collector::kImage;
        // CUDA arrays: ULDC feeds SULD at W2 and TEX at W3.
        if (hopper) {
            plan.hopper_uld_gap = split_texture_result(inst.mnemonic) ? 3 : 2;
            // SURED occupies VQ_SUST, but only the reduction form has
            // evidence for this early coordinate input.
            plan.hopper_coord_gap = fetch ? 7 : name == "SURED" ? 6 : 0;
            plan.hopper_lod = name == "TEX" && shape::slot_value(inst, "lodlc").value_or(0) >= 2;
        }
        plan.sm_shared = true;
        if (fetch) plan.ordered = Order::kTexture;
        if (store) plan.ordered = Order::kSurfaceStore;
    } else if (queue == "$VQ_AGU" || queue == "$VQ_AGU_UNORDERED_WR" ||
               queue == "$VQ_ATOM_UNORDERED" || queue == "$VQ_SYNCS_UNORDERED_WR") {
        const bool shared = name == "LDS" || name == "LDSM" || name == "STS" ||
                            name == "STSM" || name == "SHFL";
        const bool global = name == "LD" || name == "LDG" || name == "LDL" ||
                            name == "ATOMG" || name == "ATOM" || plan.async_copy;
        const auto width = shape::slot_value(inst, "sz").value_or(-1);
        // B200's four-way LDS.128 burst is closed after each group
        // of three. Its measured span fits the exchange return stage
        // plus service of the actual 128-byte wavefronts.
        const bool exchange = name == "SHFL" ||
            (arch == Architecture::kSm100 && name == "LDS" && width == 6);
        const auto latency = global ? 350u : exchange ? 26u : 32u;
        route(Pipe::kLsu, Bypass::kNone, {6, latency, gb202 ? 2u : 1u}, gb202 ? 4 : 8);
        // Sustained SM100 spill/fill streams can reuse a single SB over
        // 64 times. Bound cold returns separately from MIOC admission.
        if (arch == Architecture::kSm100 && (name == "LDG" || name == "LD" || name == "LDL"))
            plan.timing.return_credits = 63;
        if (name == "LDG" && width == 4) plan.load_path = LoadPath::kGlobal;
        if (name == "LDS" && (width == 4 || width == 5 || width == 6))
            plan.load_path = LoadPath::kShared;
        if (arch != Architecture::kSm100 && name == "SHFL") plan.load_path = LoadPath::kShuffle;
        // Hopper LDG.E.128 in integer dot products and STG in CUDA
        // surface copies both take the descriptor at two clocks.
        if (hopper && (name == "STG" || name == "LDG") &&
            shape::op_lookup(inst, "memoryDescriptor"))
            plan.hopper_uld_gap = 2;
        plan.sm_shared = true;
        plan.late_rf = true;
        // ptxas relies on a younger SHFL's WR covering earlier LDS
        // results. Do not order LDG returns ($VQ_AGU_UNORDERED_WR).
        if (shared && queue == "$VQ_AGU") plan.ordered = Order::kShared;
    } else if (queue == "$VQ_WORKID") {
        route(Pipe::kTma, Bypass::kNone, {6, 32, 4}, 4);
        plan.sm_shared = true;
    } else if (queue == "$VQ_TMA_UNORDERED_WR" || queue == "$VQ_TMA_CMD_FLUSH") {
        const bool data = plan.bulk_transfer;
        route(Pipe::kTma, Bypass::kNone,
              {8, data ? bulk_latency : 8u, data && hopper ? 12u : bulk_dispatch}, bulk_credits);
        plan.sm_shared = true;
    } else if (name == "HGMMA" || name == "QGMMA" || name == "IGMMA" || name == "BGMMA") {
        route(Pipe::kGmma, Bypass::kGmma, {6, 32, 4}, 8);
        plan.ordered = Order::kGmma;
        // Hopper Triton MX dot emits adjacent register-A HGMMA.64x32
        // with an Rc dependency at W3. Retain W4 for descriptor-A.
        plan.tensor.accumulator = shape::op_value(inst, "Ra") ? 3u : 4u;
    } else if (plan.tmem.descriptor != 255) {
        // B200: the first six UTCHMMAs enter at full cadence. Other
        // subcores have independent credits but share the tensor service.
        route(Pipe::kUmma, Bypass::kNone, {6, 32, 2}, 6);
        plan.sm_shared = true;
    } else if (name == "LDTM" || name == "STTM") {
        // Opposite directions of the same subcore's ordinary TMEM port.
        // Only STTM has a late GPR read and exposes a read scoreboard.
        const bool load = name == "LDTM";
        plan.collector = load ? Collector::kTmemLoad : Collector::kTmemStore;
        // Six is the smallest window (credits return at end of
        // service) that hides the loop branch on a three-beat load.
        route(Pipe::kTmemTransfer, Bypass::kNone, {load ? 0u : 6u, 32, 2}, load ? 6 : 4);
    } else if (inst.mnemonic == isa::Mnemonic::kUTCCP) {
        // B200 base and 4x32dp128bit streams both saturate the SM
        // after 64 shared bytes per clock. A single issuing warp
        // needs two such intervals in the 4--32 copy burst.
        const auto tile = TmemCopy::shape(shape::slot_value(inst, "mode").value_or(0));
        const auto interval = std::max(2u, tile.shared_bytes() / 64);
        route(Pipe::kTensorCopy, Bypass::kNone, {6, std::max(32u, 2 * interval), interval}, 4);
    } else if (queue == "$VQ_TMEM" || queue.starts_with("$VQ_TC_")) {
        route(Pipe::kTensorMemory, Bypass::kNone, {6, 32, 2}, 4);
    } else if (name == "HMMA" || name == "IMMA" || name == "DMMA" ||
               name == "QMMA" || name == "OMMA" || name == "MXQMMA") {
        // Hopper short forms forward earlier. The physical A width
        // distinguishes compressed IMMA.SP.16832 from dense IMMA.16832,
        // and is independent of the output format (F16 or F32).
        const bool mma = name == "HMMA" || name == "IMMA";
        if (mma && hopper) {
            const auto a_bits = size_bits(inst, "ISRC_A_SIZE");
            if (name == "IMMA" && a_bits == 32) plan.tensor = {13, 12, 14};
            else if (a_bits == 64) plan.tensor = {16, 15, 16};
            else plan.tensor = {24, 23, 24};
        } else if (mma && !gb202) plan.tensor = {19, 19, 20};
        else if (mma && name == "IMMA") plan.tensor = {26, 26, 27};
        else if (mma) plan.tensor = {28, 28, 29};
        else plan.tensor = {0, 0, 24};
        // Estimate Hopper's writeback from the four-clock difference
        // between the long-form Rc path and the static resource table.
        const auto latency = mma ? plan.tensor.accumulator + (hopper ? 4u : 0u) : 28u;
        route(Pipe::kTensor, Bypass::kTensor, {0, latency, 4}, 4);
    } else if (name == "ELECT") {
        // ELECT uses the CBU but has coupled predicate and UR outputs.
        route(Pipe::kControl, Bypass::kElect, {0, 5, 1});
        plan.slow_guard = true;
    } else if (inst.pipe == isa::Pipe::kcbu_pipe || queue == "$VQ_CBU") {
        route(Pipe::kControl, Bypass::kNone, {0, 4, 1});
        plan.slow_guard = true;
    } else if (inst.pipe == isa::Pipe::kudp_pipe) {
        const bool move = name == "UMOV";
        const auto tap = move ? Bypass::kUmov : name == "VOTEU" ? Bypass::kVoteu :
                         name == "UR2UP" ? Bypass::kUr2up :
                         name == "USETMAXREG" ? Bypass::kUsetmaxreg : Bypass::kUniform;
        // Direct GB202 UMOV -> indexed MOV/HMMA probes switch from the old
        // selector at W4 to the new one at W5. ALU data has a W1 bypass.
        const unsigned umov_write = gb202 ? 5 : 2;
        route(Pipe::kUniform, tap, {0, move ? umov_write : 4u, 1});
    } else if (name == "IMAD" || name == "IMUL" || name == "IMUL32I" ||
               name == "IMAD32I" || name == "IDP" || name == "IDP4A" ||
               name == "FSWZADD") {
        plan.wide_multiply = size_bits(inst, "IDEST_SIZE") == 64;
        plan.high_multiply = variant.find("_hi_") != Name::npos;
        const auto service = plan.wide_multiply || plan.high_multiply ? 4u : 2u;
        const auto latency = plan.wide_multiply && !hopper ? 7u :
                             plan.high_multiply && gb202 ? 9u : 6u;
        route(Pipe::kFmaHeavy, Bypass::kFma, {0, latency, service}, 12);
        plan.slow_guard = true;
    } else if (inst.pipe == isa::Pipe::kfmalighter_pipe ||
               name == "FADD2" || name == "FFMA2" || name == "FMUL2") {
        const bool pair = name == "FADD2" || name == "FFMA2" || name == "FMUL2";
        route(pair ? Pipe::kFmaHeavy : Pipe::kFmaLite, Bypass::kFma,
              {0, 6, pair ? 2u : 1u}, pair ? 12 : 5);
        plan.packed = pair;
    } else if (inst.pipe == isa::Pipe::kfp16_pipe || name == "HADD2" ||
               name == "HFMA2" || name == "HMUL2") {
        route(Pipe::kFmaHeavy, hopper ? Bypass::kHalf : Bypass::kFma, {0, 6, 2}, 12);
        plan.packed = true;
    } else if (inst.pipe == isa::Pipe::kint_pipe) {
        if (hopper && (name == "IADD3" || name == "LEA" || name == "ISETP" ||
                       variant == "i2fp__RUR"))
            plan.hopper_uld_gap = 2;
        const bool transport = name == "IADD" || name == "MOV" || name == "SEL";
        const bool light = transport || name == "IADD32I" || name == "MOV32I" ||
                           name == "VIADD" || name == "FSEL" || name == "FMNMX" ||
                           name == "IMNMX" || name == "FSET" || name == "FSETP" ||
                           name == "ISETP" || name == "VIMNMX";
        // B200 MOV and ISETP share admission with IADD3 and LOP3.
        // Only GB202 exposes a distinct light-integer service here.
        const bool heavy = !gb202 || !light;
        route(heavy ? Pipe::kAlu : Pipe::kAluLite,
              gb202 && light ? Bypass::kFma : Bypass::kAlu,
              {0, 6, heavy ? 2u : 1u}, heavy ? 12 : gb202 && transport ? 3 : 5);
        plan.slow_guard = name == "MOV32I" || variant == "mov__RI";
    } else if (inst.pipe == isa::Pipe::kmio_pipe || !queue.empty()) {
        route(Pipe::kSpecial, Bypass::kNone, {4, 20, 2}, 4);
    }

    if (gb202) {
        // One 128-bit row per read. Broadcast all its requested words,
        // including both halves of a descriptor or wide UDP operand.
        static_assert(kNumUrs <= 128);
        std::uint32_t rows = 0;
        for (const auto& use : plan.accesses)
            if (!use.write() && use.reg.file == File::kUniform)
                rows |= 1u << (use.reg.index >> 2);
        plan.uniform_rows = static_cast<std::uint8_t>(std::popcount(rows));
        plan.scalar_udp = plan.bypass == Bypass::kUniform || plan.bypass == Bypass::kUmov ||
                          plan.bypass == Bypass::kUr2up;
    }
    // SM90 static texture and sampler references reuse the same UR
    // with UMOV at W1 after TXQ and TEX, including when RD is live.
    plan.early_uniform = plan.pipe == Pipe::kLsu || plan.pipe == Pipe::kGmma ||
                         (hopper && (name == "TXQ" || name == "TEX")) ||
                         plan.collector == Collector::kTmemStore ||
                         (gb202 && scalar_fp64 && name != "CLMAD");
    const bool imad_urc = name == "IMAD" && shape::op_lookup(inst, "URc");
    if (hopper && (imad_urc || variant == "imad__RUR_RUR" || variant == "mov__RU")) {
        // CUDA 13.1/13.4 static image addresses and vprintf thread
        // indices consume IMAD.URc and IMAD.URb at W2 respectively.
        plan.hopper_uld_gap = variant == "imad__RRU_RRU" || variant == "imad__RUR_RUR" ? 2 : 3;
        if (variant == "mov__RU") plan.collector = Collector::kUniformCopy;
    }

    // TABLE_TRUE(UGPR) has distinct R2UR taps. Triton test_cat_nd feeds
    // ISETP.URb at W13 on all targets. TMA gather transfers URs to GPRs
    // at W13 with B200 IMAD.URc or GB202 MOV.URb.
    if (plan.pipe == Pipe::kUniform || plan.uses_tmem() ||
        plan.pipe == Pipe::kGmma || plan.pipe == Pipe::kTma || plan.depbar ||
        plan.collector == Collector::kImage || name == "ISETP" ||
        (!gb202 && imad_urc) || (gb202 && variant == "mov__RU"))
        plan.r2ur_gap = 13;
    // Gluon scaled matmul emits R2UR -> I2F.RP URb at W13 on SM100.
    // Gather/scatter also emits R2UR.FILL or R2UR.BROADCAST -> MOV.SPILL at W13.
    if (arch == Architecture::kSm100 &&
        (variant == "i2f__UR_32b" || variant == "mov_nonconformity__RU"))
        plan.r2ur_gap = 13;
    if (!hopper && variant == "ldcu_const_RCR_")
        plan.r2ur_gap = 14;  // SR_CgaSize-indexed c[0] cluster dimensions

    // IMAD.WIDE collects Rc.high on its second pass. On GB202, MOV
    // and IMAD share the scalar bypass class but differ on this tap.
    if (!gb202) {
        if (plan.bypass == Bypass::kAlu) plan.wide_addend_gap = 3;
        if (plan.bypass == Bypass::kFma) plan.wide_addend_gap = 2;
    } else if (name == "IMAD") {
        plan.wide_addend_gap = 2;
    } else if (name == "SHF" || name == "MOV" || name == "LEA" || name == "IADD" ||
               name == "HFMA2" || name == "LOP3") {
        plan.wide_addend_gap = 3;
    }

    using Up = UniformPredicateUse;
    if (name == "BRA" || name == "JMP") plan.uniform_predicate = Up::kBranch;
    else if (name == "SYNCS") plan.uniform_predicate = Up::kSync;
    else if (plan.pipe == Pipe::kTensor || plan.pipe == Pipe::kGmma ||
             plan.uses_tmem() || name == "ULDC" || name == "LDCU")
        plan.uniform_predicate = Up::kLate;
    else if (inst.pipe == isa::Pipe::kudp_pipe) plan.uniform_predicate = Up::kUniform;
}

}  // namespace

Plan decode(Architecture arch, const DecodedInstruction& inst,
            const MechanismOptions& options) {
    Plan plan;
    plan.commit = inst.mnemonic == isa::Mnemonic::kLDGDEPBAR;
    plan.depbar = inst.mnemonic == isa::Mnemonic::kDEPBAR;
    decode_barrier(inst, plan);
    decode_accesses(inst, plan);
    classify(arch, inst, plan);
    if (options.timing) {
        const auto timing = options.timing->timing(arch, inst, plan.timing);
        plan.custom_latency = timing.result_latency != plan.timing.result_latency;
        plan.custom_read = timing.read_latency != plan.timing.read_latency;
        plan.custom_interval = timing.issue_interval != plan.timing.issue_interval;
        if (plan.custom_interval) plan.load_path = LoadPath::kNone;
        plan.timing = timing;
        plan.timing.issue_interval = std::max(1u, plan.timing.issue_interval);
        plan.timing.result_latency = std::max(1u, plan.timing.result_latency);
    }
    return plan;
}

}  // namespace semu::mechanism_detail
