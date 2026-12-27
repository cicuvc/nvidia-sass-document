#pragma once

#include <cstdint>
#include <vector>

#include <semu/decoder/decoded_base.hpp>
#include <semu/exec/mechanism.hpp>

#include "mechanism_lsu.hpp"

namespace semu::mechanism_detail {

// TMA command defaults, including an out-of-line SM120 multicast
// helper whose individual data operations are absent from the cubin.
inline constexpr unsigned bulk_credits = 4;
inline constexpr unsigned bulk_dispatch = 8;
inline constexpr unsigned bulk_latency = 350;

// Admission domains and forwarding domains deliberately differ. On Hopper,
// e.g., IMAD shares service with HADD2 and a forwarding path with FFMA.
enum class Pipe {
    kFrontend, kControl, kAlu, kAluLite, kFmaHeavy, kFmaLite, kFp64,
    kUniform, kTensor, kXU, kLsu, kConstant, kSpecial, kTma, kGmma,
    kTensorMemory, kTmemTransfer, kTensorCopy, kUmma, kSoftwareState, kControlState, kStateMove,
    kTexture, kSurfaceStore, kSurfaceAtomic, kBarrierRead, kCount
};
enum class Bypass {
    kNone, kAlu, kFma, kHalf, kHalfMma, kDouble, kClmad, kUniform, kUmov, kHopperUldc, kHopperUldc64,
    kR2ur, kTensor, kGmma,
    kElect, kVoteu, kUr2up, kUsetmaxreg,
};
enum class UniformPredicateUse { kVector, kSync, kUniform, kGuard, kBranch, kLate };
enum class Order { kNone, kShared, kNarrow, kWide, kGmma, kTexture, kSurfaceStore, kCount };
enum class WidePart { kNone, kLow, kHigh, kHiProduct };
enum class Collector {
    kOrdinary, kAddress, kMufu, kReciprocal, kSleep, kRedux, kFastMio, kWideI2f, kPhaseCheck,
    kArrive, kImage, kRelativeReturn, kBranchHigh, kVoteMask, kWideStore, kSplitStore, kHopperStore,
    kShuffle, kTmemLoad, kTmemStore, kUniformCopy,
};

struct Register {
    RegisterFile file{};
    unsigned index = 0;
    bool operator==(const Register&) const = default;
    bool uniform() const {
        return file == RegisterFile::kUniform ||
               file == RegisterFile::kUniformPredicate;
    }
};

enum class Role { kRead, kGuard, kAccumulator, kSelector, kWrite };
struct Access {
    Register reg;
    Role role{};
    unsigned word = 0;  // position within a multi-register operand
    unsigned reuse_slot = 0;  // A/B/C = 1/2/3; zero when ineligible
    std::uint32_t lanes = 0xffffffffu;  // PR selection may vary by lane
    bool write() const { return role == Role::kWrite; }
};

// R[URn] samples the committed UR file at issue, before GPR collection.
struct Indexed {
    unsigned ur;
    unsigned words;
    Role role;
};

struct TensorGaps {
    // Zero uses the final result timestamp.
    unsigned scalar = 0;
    unsigned memory = 0;
    unsigned accumulator = 0;
};

// Dynamic descriptor and address registers are sampled on issue.
struct TmemOperands {
    std::uint8_t descriptor = 255;
    std::uint8_t base = 255;
    std::uint16_t columns = 0;
    bool odd_offset = false;
    bool same_parity = false;  // 16dp256bit presents four even or four odd columns
    bool observed_load = false;  // measured AS visibility on this LDTM shape
    bool scaled = false;
    bool tmem_a = false;
    bool ws = false;
    bool reuse = false;
    bool measured_as = false;
    std::uint8_t buffer = 0;
};

struct Plan {
    std::vector<Access> accesses;
    std::vector<Indexed> indexed;
    std::optional<Register> predicate_mask;
    Architecture architecture{};
    Pipe pipe = Pipe::kFrontend;
    Bypass bypass = Bypass::kNone;
    Collector collector = Collector::kOrdinary;
    UniformPredicateUse uniform_predicate = UniformPredicateUse::kVector;
    Order ordered = Order::kNone;
    LoadPath load_path = LoadPath::kNone;
    MechanismTiming timing;
    TensorGaps tensor;
    unsigned credits = 1;
    unsigned min_gap = 1;
    bool sm_shared = false;
    bool late_rf = false;
    bool double_input = false;  // late XU read of a coupled FP64 result
    bool early_uniform = false;  // sampled before queued GPR collection
    bool scalar_udp = false;  // GB202 fixed uniform arithmetic
    std::uint8_t uniform_rows = 0;
    bool packed = false;
    bool clock_sample = false;
    bool wide_multiply = false;
    bool high_multiply = false;
    bool slow_guard = false;
    bool sync_sleep = false;
    bool control_wait = false;
    std::uint8_t hopper_uld_gap = 0;
    std::uint8_t hopper_coord_gap = 0;  // HFMA2.MMA result to image Ra
    bool hopper_lod = false;  // TEX.LL also feeds the level through Rb[0]
    std::uint8_t r2ur_gap = 15;
    std::uint8_t fma_w4_slot = 0;  // 1 = Ra, 2 = Rb
    std::uint8_t wide_addend_gap = 0;
    bool ldg_descriptor = false;
    bool async_copy = false;
    std::uint8_t bulk_size_ur = 255;  // unmasked linear G.S/S.G transfer count
    bool bulk_transfer = false;
    bool bulk_store = false;
    bool bulk_commit = false;
    bool commit = false;
    bool depbar = false;
    unsigned drain_mask = 0;  // DEPBAR list, independent of control req bits
    int count_sb = -1;
    unsigned threshold = 0;
    int threshold_ur = -1;
    bool gmma_commit = false;
    bool gmma_fence = false;
    bool bgmma_sr = false;
    int gmma_wait = -1;
    bool cluster_reader = false;
    bool cluster_writer = false;
    bool tmem_pair = false;
    bool tmem_copy4 = false;
    bool tmem_store_wait = false;
    bool tmem_flush = false;
    TmemOperands tmem;
    // A runtime-supplied result latency replaces even the bypass estimate.
    bool custom_latency = false;
    bool custom_read = false;
    bool custom_interval = false;
    bool uses_tmem() const {
        return pipe == Pipe::kTensorMemory || pipe == Pipe::kTmemTransfer ||
               pipe == Pipe::kTensorCopy || pipe == Pipe::kUmma;
    }
    // GB202 shared/shuffle: issuing with an empty execution mask still
    // carries earlier in-order reads and returns. Skipping the PC does not.
    bool carries_scoreboard(std::uint32_t mask) const {
        return mask || (architecture == Architecture::kSm120 && ordered == Order::kShared);
    }
};

Plan decode(Architecture architecture, const DecodedInstruction& inst,
            const MechanismOptions& options);

}  // namespace semu::mechanism_detail
