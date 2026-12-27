// ELF64 cubin loader for Hopper and Blackwell.
//
// Parses a raw cubin byte image into sections, symbols, per-kernel metadata
// and pre-decoded kernel text:
//
//   - ELF64 little-endian validation (magic, class, data, machine EM_CUDA,
//     target e_flags / OSABI / ABI version allowlist).
//   - Section header table + string tables, resolved strictly through ELF
//     sh_link relationships; every range check is overflow-safe
//     (offset <= size && size <= size - offset form).
//   - Symbol tables: each symtab resolves names through its own sh_link
//     string table. Discover entries with the CUDA STO_ENTRY bit on a
//     local, global or weak STT_FUNC in an executable text section.
//   - .nv.info (device-wide) + .nv.info.<mangled> (per-kernel) EIATTR
//     records -> KernelMetadata.  Unknown EIATTR ids are hard errors in
//     executable mode (kUnsupportedMetadata); a reviewed skippable
//     allowlist warns instead.
//   - Per-kernel section associations: .nv.constant0.<name> /
//     .nv.shared.<name> / .nv.local.<name> via ELF sh_info links, exposed
//     as KernelSectionRef + byte views.
//   - .text.<mangled> pre-decoding through the Phase 1 Decoder with a
//     stable IR entry per 16-byte word (unique / illegal / ambiguous kept).
//   - Relocations (.rela.*): validated against each section's own linked
//     symtab, applied by relocation width with an explicit allowlist on
//     executable/data targets; unknown execution-affecting types fail.

#include <semu/cubin/cubin.hpp>
#include "array_refs.hpp"
#include "../memory/module_storage.hpp"
#include "../memory/array_query.hpp"

#include <algorithm>
#include <bit>
#include <cstring>
#include <limits>
#include <map>
#include <optional>
#include <span>

#include <semu/decoder/decoder.hpp>

namespace semu {
namespace {

constexpr std::uint16_t kMachineCuda = 190;  // EM_CUDA
// See notes/CUBIN_STRUCTURE.md §2.1. CUDA 13 also emits the new layout
// for Hopper, so a constant bank ABI cannot be inferred from OSABI alone.
std::optional<Architecture> cubin_architecture(std::uint32_t flags,
                                              std::uint8_t osabi,
                                              std::uint8_t version) {
    if (osabi == 0x33 && version == 7) {
        if (flags == 0x005a055a || flags == 0x005a0d5a)
            return Architecture::kSm90;
        return std::nullopt;
    }
    if (osabi != 0x41 || version != 8) return std::nullopt;
    // Mercury-bearing images (2) and stand-alone SASS (4) may carry
    // the architecture-specific feature bit (8).
    const unsigned features = flags & 0xff;
    if ((features & ~8u) != 2 && (features & ~8u) != 4)
        return std::nullopt;
    // CUDA 13.1 and Triton 3.7.1 ptxas emit 0x06 and 0x09 respectively.
    const auto format = flags >> 24;
    if (format < 6 || format > 9) return std::nullopt;
    for (const auto& target : kArchitectures) {
        const auto sm = static_cast<std::uint32_t>(target.arch);
        if ((flags & 0x00ffff00u) == (sm << 8))
            return target.arch;
    }
    return std::nullopt;
}

constexpr std::uint32_t kShTypeProgbits = 1;
constexpr std::uint32_t kShTypeSymtab = 2;
constexpr std::uint32_t kShTypeStrtab = 3;
constexpr std::uint32_t kShTypeRela = 4;
constexpr std::uint32_t kShTypeNobits = 8;
constexpr std::uint32_t kShTypeCudaInfo = 0x70000000;

constexpr std::uint64_t kShfAlloc = 0x2;
constexpr std::uint64_t kShfExec = 0x4;

constexpr std::uint8_t kStbLocal = 0;
constexpr std::uint8_t kStbGlobal = 1;
constexpr std::uint8_t kStbWeak = 2;
constexpr std::uint8_t kSttObject = 1;
constexpr std::uint8_t kSttFunc = 2;
constexpr std::uint8_t kStoEntry = 0x10;

// Instruction word size for SASS (128-bit).
constexpr std::uint64_t kInstrSize = 16;
constexpr std::uint64_t kTextAlign = 128;
// PTX ISA §11.3.1, .entry, normal parameters on sm_70 and later.
constexpr std::uint32_t kMaxParameterBytes = 32764;

// EIATTR ids consumed by the loader (verified against nvcc 12.8 + the repo
// assembler's eiattr_* builders).
enum EiaType : std::uint8_t {
    kEiaMaxThreads = 0x05,
    kEiaExterns = 0x0f,
    kEiaReqNtid = 0x10,
    kEiaMercuryVersion = 0x5f,
    kEiaLanguage = 0x66,
    kEiaNvsalSwWar = 0x6b,
    kEiaPreexitUsed = 0x6d,
    kEiaSamplerInit = 0x09,        // device-wide sampler state
    kEiaParamCbank = 0x0a,          // PARAM_CBANK: sym_idx + (base|size)
    kEiaFrameSize = 0x11,           // FRAME_SIZE: func_sym + u32
    kEiaMinStackSize = 0x12,        // MIN_STACK_SIZE
    kEiaSamplerForce = 0x13,       // EIATTR_SAMPLER_FORCE_UNNORMALIZED
    kEiaBindlessTextureBank = 0x15,
    kEiaBindlessSurfaceBank = 0x16,
    kEiaKparamInfo = 0x17,          // KPARAM_INFO: ordinal/offset/size
    kEiaCbankParamSize = 0x19,      // CBANK_PARAM_SIZE: u16
    kEiaMaxregCount = 0x1b,         // MAXREG_COUNT: u16
    kEiaExitInstrOffsets = 0x1c,    // EXIT_INSTR_OFFSETS: u32[]
    kEiaMaxStackSize = 0x23,        // MAX_STACK_SIZE
    kEiaCoopOffsets = 0x28,
    kEiaCoopMaskRegs = 0x29,
    kEiaWmmaUsed = 0x2b,            // WMMA_USED, NVAL on nvcc WMMA kernels
    kEiaAtom16EmulMap = 0x2e,
    kEiaWarpWideOffsets = 0x31,
    kEiaIndirectBranchTargets = 0x34,
    kEiaReservedSmem = 0x41,
    kEiaUnusedLoadByteOffset = 0x44,
    kEiaKparamInfoV2 = 0x45,
    kEiaSyscallOffsets = 0x46,
    kEiaTexmodeIndependent = 0x4d,  // device-wide NVAL
    kEiaEntryFragments = 0x4f,
    kEiaTcgen05Cta1 = 0x51,
    kEiaTcgen05Cta2 = 0x52,
    kEiaRegReconfig = 0x54,
    kEiaAnnotations = 0x55,        // SVAL pairs of annotation kind + SASS byte offset
    kEiaRegcount = 0x2f,            // REGCOUNT: func_sym + u32
    kEiaSwWar = 0x36,               // SW_WAR: u32
    kEiaCudaApiVersion = 0x37,      // CUDA_API_VERSION: u32
    kEiaNumMbarriers = 0x38,        // NUM_MBARRIERS: u16
    kEiaMbarrierOffsets = 0x39,     // MBARRIER_INSTR_OFFSETS: 16B records
    kEiaCtaPerCluster = 0x3d,       // CTA_PER_CLUSTER: 3 x u32
    kEiaExplicitCluster = 0x3e,     // EXPLICIT_CLUSTER: marker (fmt=1)
    kEiaShaderType = 0x49,          // SHADER_TYPE: func_sym + u32
    kEiaVrcCtaInit = 0x4a,          // VRC_CTA_INIT_COUNT: u8
    kEiaNumBarriers = 0x4c,         // NUM_BARRIERS: u8
    kEiaSparseMmaMask = 0x50,       // SPARSE_MMA_MASK: u16
};

// Reviewed EIATTR ids that are known *skippable* (informational; do not
// change execution semantics): warn instead of failing when encountered
// (P2-GAP-08).  Everything else unknown is a kUnsupportedMetadata error in
// executable mode.
bool is_skippable_eiattr(std::uint8_t etype) {
    switch (etype) {
        case 0x1e:   // seen in nvcc 12.8 per-kernel info; 4-byte zero value
            return true;
        default:
            return false;
    }
}

// Relocation types from the CUDA ELF ABI (R_CUDA_*).  The loader applies
// the absolute family and pointer/symbol-offset forms on executable/data
// sections; everything else fails as unsupported.
constexpr std::uint32_t kRcudaNone = 0;
constexpr std::uint32_t kRcudaPtr = 1;
constexpr std::uint32_t kRcuda64 = 2;    // address table in c[4]
constexpr std::uint32_t kRcudaG64 = 4;   // device pointer initializer
constexpr std::uint32_t kRcudaAbs64 = 0x1a;
constexpr std::uint32_t kRcudaAbs32 = 0x1b;
constexpr std::uint32_t kRcudaAbs16 = 0x1c;
constexpr std::uint32_t kRcudaAbs8 = 0x1d;
constexpr std::uint32_t kRcudaAbs32_32 = 0x37;
constexpr std::uint32_t kRcudaAbs32Lo32 = 0x38;
constexpr std::uint32_t kRcudaAbs32Hi32 = 0x39;
constexpr std::uint32_t kRcudaAbs55_16_34 = 0x4b;

// Byte width written by a relocation type (0 = not applicable / none).
std::uint64_t relocation_width(std::uint32_t type) {
    switch (type) {
        case kRcudaAbs64:
        case kRcudaPtr:
        case kRcuda64:
        case kRcudaG64:
            return 8;
        case kRcudaAbs32:
            return 4;
        case kRcudaAbs16:
            return 2;
        case kRcudaAbs8:
            return 1;
        default:
            return 0;
    }
}

// Overflow-safe range check: [off, off+size) must fit within [0, file_size).
bool range_fits(std::uint64_t off, std::uint64_t size,
                std::uint64_t file_size) {
    return off <= file_size && size <= file_size - off;
}

std::uint16_t rd16(const std::vector<std::uint8_t>& d, std::uint64_t off,
                   Error* err) {
    if (!range_fits(off, 2, d.size())) {
        *err = Error::out_of_range(
            "ELF field read past end of file at offset " +
            std::to_string(off));
        return 0;
    }
    std::uint16_t v;
    std::memcpy(&v, d.data() + off, 2);
    return v;
}

std::uint32_t rd32(const std::vector<std::uint8_t>& d, std::uint64_t off,
                   Error* err) {
    if (!range_fits(off, 4, d.size())) {
        *err = Error::out_of_range(
            "ELF field read past end of file at offset " +
            std::to_string(off));
        return 0;
    }
    std::uint32_t v;
    std::memcpy(&v, d.data() + off, 4);
    return v;
}

std::uint64_t rd64(const std::vector<std::uint8_t>& d, std::uint64_t off,
                   Error* err) {
    if (!range_fits(off, 8, d.size())) {
        *err = Error::out_of_range(
            "ELF field read past end of file at offset " +
            std::to_string(off));
        return 0;
    }
    std::uint64_t v;
    std::memcpy(&v, d.data() + off, 8);
    return v;
}

Error bad_cubin(const std::string& msg, Error cause) {
    return Error(ErrorCode::kBadCubin, msg, std::move(cause));
}

// Read a NUL-terminated string from `data` starting at `off` within
// [str_off, str_off+str_size) (bounds checked; empty + *err on failure).
std::string read_cstr(const std::vector<std::uint8_t>& d, std::uint64_t str_off,
                      std::uint64_t str_size, std::uint64_t off, Error* err) {
    if (!range_fits(off, 1, str_size)) {
        *err = Error::out_of_range(
            "string offset 0x" + std::to_string(off) +
            " past end of string table");
        return {};
    }
    const std::uint8_t* base = d.data() + str_off;
    const std::size_t avail = static_cast<std::size_t>(str_size - off);
    const std::uint8_t* p =
        static_cast<const std::uint8_t*>(std::memchr(base + off, 0, avail));
    if (!p) {
        *err = Error::out_of_range("unterminated string at 0x" +
                                   std::to_string(off));
        return {};
    }
    return std::string(reinterpret_cast<const char*>(base + off),
                       static_cast<std::size_t>(p - (base + off)));
}

// ---------------------------------------------------------------------------
// EIATTR record iteration
// ---------------------------------------------------------------------------

struct EiaRecord {
    std::uint8_t fmt = 0;
    std::uint8_t etype = 0;
    std::uint64_t payload_off = 0;  // file offset of payload
    std::uint64_t payload_size = 0;
    std::uint64_t record_size = 0;  // whole record bytes
};

// Iterate the records of an EIATTR section; yields false + *err on malformed
// framing (an overrun is a kBadCubin, not a silent skip).  Trailing zero
// padding (alignment) ends the iteration silently.
bool eia_next(const std::vector<std::uint8_t>& d, std::uint64_t sec_off,
              std::uint64_t sec_size, std::uint64_t* cur, EiaRecord* rec,
              Error* err) {
    if (*cur >= sec_size) return false;
    // All-zero remainder = section alignment padding.
    bool all_zero = true;
    for (std::uint64_t i = *cur; i < sec_size; ++i) {
        if (d[sec_off + i] != 0) {
            all_zero = false;
            break;
        }
    }
    if (all_zero) return false;
    const std::uint64_t rec_off = sec_off + *cur;
    if (!range_fits(rec_off, 4, d.size())) {
        *err = bad_cubin("EIATTR record header past end of file",
                         Error::out_of_range("offset 0x" +
                                             std::to_string(rec_off)));
        return false;
    }
    rec->fmt = d[rec_off];
    rec->etype = d[rec_off + 1];
    std::uint64_t payload = 0;
    switch (rec->fmt) {
        case 1:  // marker: no payload
            payload = 0;
            break;
        case 2:  // bval: 1 byte value
            payload = 1;
            break;
        case 3:  // hval: 2 byte value
            payload = 2;
            break;
        case 4:  // sized payload
            payload = static_cast<std::uint64_t>(rd16(d, rec_off + 2, err));
            if (!err->ok()) return false;
            break;
        default:
            *err = bad_cubin("unknown EIATTR fmt=" + std::to_string(rec->fmt),
                             Error::invalid_argument("record at 0x" +
                                                     std::to_string(rec_off)));
            return false;
    }
    // fmt=1/2/3 records carry their value inline at rec_off+2 (marker /
    // bval / hval); fmt=4 carries a size field and its payload starts at
    // rec_off+4.
    rec->payload_off = (rec->fmt == 4) ? rec_off + 4 : rec_off + 2;
    rec->payload_size = payload;
    // fmt=1/2/3 records are fixed 4 bytes (fmt, etype, value/pad); only
    // fmt=4 carries a size field and a variable-length payload.
    rec->record_size = (rec->fmt == 4) ? 4 + payload : 4;
    if (rec->fmt == 4 &&
        !range_fits(rec->payload_off, payload, d.size())) {
        *err = bad_cubin("EIATTR payload past end of file",
                         Error::out_of_range("record at 0x" +
                                             std::to_string(rec_off)));
        return false;
    }
    if (!range_fits(*cur, rec->record_size, sec_size)) {
        *err = bad_cubin("EIATTR record overruns its section",
                         Error::out_of_range("record at 0x" +
                                             std::to_string(rec_off)));
        return false;
    }
    *cur += rec->record_size;
    return true;
}

// ---------------------------------------------------------------------------
// .nv.info parsing
// ---------------------------------------------------------------------------

struct NvInfoAttrs {
    std::uint32_t regcount = 0;
    bool has_regcount = false;
    std::uint32_t maxreg = 0;
    std::uint32_t num_barriers = 0;
    std::uint32_t num_mbarriers = 0;
    std::uint32_t cuda_api_version = 0;
    std::optional<std::uint32_t> cbank_param_size;
    std::optional<std::uint32_t> cbank_base;
    std::vector<KernelParam> kparams;
    bool kparam_v2 = false;
    std::vector<array_ref::Parameter> array_params;
    std::vector<std::uint32_t> exit_offsets;
    std::vector<std::uint32_t> mbarrier_offsets;
    std::optional<std::array<std::uint32_t, 3>> cluster_dims;
    std::optional<std::array<std::uint32_t, 3>> required_block;
    std::optional<std::array<std::uint32_t, 3>> max_block;
    std::vector<std::uint32_t> coop_offsets;
    std::vector<std::uint32_t> coop_mask_regs;
    std::vector<std::uint32_t> warp_wide_offsets;
    std::vector<std::uint32_t> entry_fragments;
    std::vector<KernelMetadata::IndirectBranch> indirect_branches;
    std::vector<std::pair<std::uint32_t, std::uint32_t>> unused_load_bytes;
    std::vector<std::pair<std::uint32_t, std::uint32_t>> atom16_emul_regs;
    std::vector<std::uint32_t> externs, syscall_offsets;
    bool reserved_smem = false;
    bool tcgen05_cta1 = false;
    bool tcgen05_cta2 = false;
    bool reg_reconfig = false;
    bool explicit_cluster = false;
    std::uint32_t frame_size = 0;
    std::uint32_t min_stack_size = 0;
    std::uint32_t max_stack_size = 0;
    bool has_stack_metadata = false;
    std::vector<LoadWarning> warnings;
};

// Parse one EIATTR record into NvInfoAttrs.  In inspection mode unknown
// (non-allowlisted) ids degrade to warnings instead of failing
// (P2-GAP-08 strict/permissive contract).
void parse_eia_record(const EiaRecord& rec, const std::vector<std::uint8_t>& d,
                      NvInfoAttrs* out, bool inspect_mode, Error* err) {
    const std::uint64_t po = rec.payload_off;
    switch (rec.etype) {
        case kEiaRegcount:
            if (rec.payload_size >= 8) {
                out->regcount = rd32(d, po + 4, err);
                out->has_regcount = err->ok();
            }
            break;
        case kEiaMaxregCount:
            if (rec.payload_size >= 2) out->maxreg = rd16(d, po, err);
            break;
        case kEiaCudaApiVersion:
            if (rec.payload_size >= 4) out->cuda_api_version = rd32(d, po, err);
            break;
        case kEiaCbankParamSize:
        case kEiaParamCbank: {
            // PARAM_CBANK is [sym_idx u32][base u16][size u16].
            // CBANK_PARAM_SIZE repeats the size as an inline HVAL.
            const bool full = rec.etype == kEiaParamCbank;
            if (full ? (rec.fmt != 4 || rec.payload_size != 8) : rec.fmt != 3) {
                *err = bad_cubin("invalid parameter bank record", Error::invalid_argument("format"));
                break;
            }
            const auto size = rd16(d, po + (full ? 6 : 0), err);
            if (out->cbank_param_size && *out->cbank_param_size != size) {
                *err = bad_cubin("inconsistent parameter bank sizes", Error::invalid_argument("size"));
                break;
            }
            out->cbank_param_size = size;
            if (full) {
                const auto base = rd16(d, po + 4, err);
                if (out->cbank_base && *out->cbank_base != base)
                    *err = bad_cubin("inconsistent parameter bank bases", Error::invalid_argument("base"));
                out->cbank_base = base;
            }
            break;
        }
        case kEiaBindlessTextureBank:
        case kEiaBindlessSurfaceBank:
            // The header relocations below target constant bank 0 only.
            if (rec.fmt != 2)
                *err = bad_cubin("invalid bindless array bank", Error::invalid_argument("expected BVAL"));
            else if (d[po] != 0)
                *err = Error(ErrorCode::kUnsupportedMetadata, "unsupported nonzero bindless array bank");
            break;
        case kEiaKparamInfo:
        case kEiaKparamInfoV2: {
            // Both record versions store a symbol index, ordinal and offset.
            // V2 puts the byte count in bits 15:0 of the last word. The
            // upper bytes encode pointer alignment and address space.
            if (rec.fmt != 4 || rec.payload_size != 12) {
                *err = bad_cubin("invalid EIATTR_KPARAM_INFO record",
                                 Error::invalid_argument("expected three words"));
                break;
            }
            const bool v2 = rec.etype == kEiaKparamInfoV2;
            out->kparam_v2 |= v2;
            const std::uint32_t index = rd32(d, po, err);
            const std::uint32_t ord = rd32(d, po + 4, err);
            const std::uint32_t flags = rd32(d, po + 8, err);
            if (!err->ok()) break;
            KernelParam p;
            p.ordinal = ord & 0xFFFF;
            p.offset = ord >> 16;
            // Opaque PTX objects occupy no argument bytes. The first
            // word identifies a symbol with a relocated header slot.
            if (p.offset == 0xffff) {
                for (const auto& kind : array_ref::kKinds) {
                    if ((v2 ? kind.kparam_flags_v2 : kind.kparam_flags) != flags) continue;
                    out->array_params.push_back({p.ordinal, index, kind.symbol_type});
                    return;
                }
                *err = bad_cubin("invalid opaque kernel parameter", Error::invalid_argument("flags"));
                break;
            }
            if (v2) {
                p.size = flags & 0xffff;
                if (index) {
                    *err = bad_cubin("invalid EIATTR_KPARAM_INFO_V2 symbol index",
                                     Error::out_of_range("ordinal " + std::to_string(p.ordinal)));
                    break;
                }
            } else {
                // Original encoding stores (size << 2) | 1 in bits 31:16.
                const std::uint32_t code = flags >> 16;
                if (code >= 5) p.size = (code - 1) >> 2;
            }
            out->kparams.push_back(p);
            break;
        }
        case kEiaExterns:
        case kEiaSyscallOffsets:
        case kEiaCoopOffsets:
        case kEiaCoopMaskRegs:
        case kEiaWarpWideOffsets:
        case kEiaEntryFragments: {
            if (rec.fmt != 4 || rec.payload_size % 4 != 0) {
                *err = bad_cubin("invalid EIATTR word array",
                                 Error::invalid_argument("expected SVAL u32[]"));
                break;
            }
            auto& words = rec.etype == kEiaExterns ? out->externs :
                          rec.etype == kEiaSyscallOffsets ? out->syscall_offsets :
                          rec.etype == kEiaCoopOffsets ? out->coop_offsets :
                          rec.etype == kEiaCoopMaskRegs ? out->coop_mask_regs :
                          rec.etype == kEiaWarpWideOffsets ? out->warp_wide_offsets :
                                                             out->entry_fragments;
            for (std::uint64_t o = 0; o < rec.payload_size; o += 4)
                words.push_back(rd32(d, po + o, err));
            break;
        }
        case kEiaAtom16EmulMap:
        case kEiaUnusedLoadByteOffset: {
            // Triton half atomics use an LDG + ATOMG.CAS retry loop.
            // ptxas annotates both instructions with the register number.
            // As for partially consumed loads, execute the encoded SASS.
            const bool atom = rec.etype == kEiaAtom16EmulMap;
            if (rec.fmt != 4 || rec.payload_size % 8 != 0) {
                *err = bad_cubin(atom ? "invalid EIATTR_ATOM16_EMUL_INSTR_REG_MAP" :
                                        "invalid EIATTR_UNUSED_LOAD_BYTE_OFFSET",
                                 Error::invalid_argument("expected SVAL pairs of words"));
                break;
            }
            auto& entries = atom ? out->atom16_emul_regs : out->unused_load_bytes;
            for (std::uint64_t o = 0; o < rec.payload_size; o += 8)
                entries.emplace_back(rd32(d, po + o, err), rd32(d, po + o + 4, err));
            break;
        }
        case kEiaIndirectBranchTargets: {
            // nvcc jump tables, e.g. tests/tcgen05_ws_behavior.cu on SM100.
            // Each record contains its own target count. Check remaining
            // bytes before reading or allocating the variable-length tail.
            std::uint64_t pos = 0;
            if (rec.fmt != 4 || rec.payload_size % 4 != 0) {
                *err = bad_cubin("invalid EIATTR_INDIRECT_BRANCH_TARGETS",
                                 Error::invalid_argument("expected SVAL u32[]"));
                break;
            }
            while (pos < rec.payload_size) {
                const auto left = rec.payload_size - pos;
                if (left < 12 || rd32(d, po + pos + 8, err) > (left - 12) / 4) {
                    *err = bad_cubin("truncated EIATTR_INDIRECT_BRANCH_TARGETS",
                                     Error::invalid_argument("invalid target count"));
                    break;
                }
                auto& branch = out->indirect_branches.emplace_back();
                branch.offset = rd32(d, po + pos, err);
                branch.reserved = rd32(d, po + pos + 4, err);
                const auto count = rd32(d, po + pos + 8, err);
                pos += 12;
                for (std::uint32_t i = 0; i < count; ++i, pos += 4)
                    branch.targets.push_back(rd32(d, po + pos, err));
            }
            break;
        }
        case kEiaWmmaUsed:
        case kEiaTcgen05Cta1:
        case kEiaTcgen05Cta2:
        case kEiaReservedSmem:
        case kEiaRegReconfig:
            if (rec.fmt != 1) {
                *err = bad_cubin("invalid EIATTR marker",
                                 Error::invalid_argument("expected NVAL"));
                break;
            }
            if (rec.etype == kEiaReservedSmem) out->reserved_smem = true;
            if (rec.etype == kEiaTcgen05Cta1) out->tcgen05_cta1 = true;
            if (rec.etype == kEiaTcgen05Cta2) out->tcgen05_cta2 = true;
            if (rec.etype == kEiaRegReconfig) out->reg_reconfig = true;
            break;
        case kEiaExitInstrOffsets:
            for (std::uint64_t o = 0; o + 4 <= rec.payload_size; o += 4)
                out->exit_offsets.push_back(rd32(d, po + o, err));
            break;
        case kEiaMbarrierOffsets:
            // 16-byte records: {u32 offset, u32 0xff, u32 0, u32 flags}.
            for (std::uint64_t o = 0; o + 16 <= rec.payload_size; o += 16)
                out->mbarrier_offsets.push_back(rd32(d, po + o, err));
            break;
        case kEiaReqNtid:
        case kEiaMaxThreads: {
            if (rec.payload_size != 12) {
                *err = bad_cubin("invalid EIATTR block dimensions",
                                 Error::invalid_argument("expected three words"));
                break;
            }
            std::array<std::uint32_t, 3> block{
                rd32(d, po, err), rd32(d, po + 4, err), rd32(d, po + 8, err)};
            if (rec.etype == kEiaReqNtid) out->required_block = block;
            else out->max_block = block;
            break;
        }
        case kEiaCtaPerCluster:
            if (rec.payload_size >= 12) {
                out->cluster_dims = std::array<std::uint32_t, 3>{
                    rd32(d, po, err), rd32(d, po + 4, err),
                    rd32(d, po + 8, err)};
            }
            break;
        case kEiaExplicitCluster:
            out->explicit_cluster = true;
            break;
        case kEiaNumBarriers:
            if (rec.payload_size >= 1) out->num_barriers = d[po];
            break;
        case kEiaNumMbarriers:
            if (rec.payload_size >= 2) out->num_mbarriers = rd16(d, po, err);
            break;
        case kEiaFrameSize:
            if (rec.payload_size >= 8) {
                out->frame_size = rd32(d, po + 4, err);
                out->has_stack_metadata = err->ok();
            }
            break;
        case kEiaMinStackSize:
            if (rec.payload_size >= 8) {
                out->min_stack_size = rd32(d, po + 4, err);
                out->has_stack_metadata = err->ok();
            }
            break;
        case kEiaMaxStackSize:
            if (rec.payload_size >= 8) {
                out->max_stack_size = rd32(d, po + 4, err);
                out->has_stack_metadata = err->ok();
            }
            break;
        case kEiaShaderType:
            // Recognized; shader-kind tag is informational for the loader
            // (compute kernels default to CS).  Parsed but not exposed.
            break;
        case kEiaAnnotations:
            // ptxas emits one {1, pc} for each spill/refill in the
            // sm120 Triton FP64 matrix kernel. The LDL/STL themselves
            // execute normally. This record only annotates the code.
            if (rec.fmt != 4 || rec.payload_size % 8 != 0)
                *err = bad_cubin("invalid EIATTR_ANNOTATIONS",
                                 Error::invalid_argument("expected SVAL pairs"));
            break;
        // CUDA 13.4 per-kernel attributes. Language and NVSAL workaround
        // metadata describe the compiled code. PREEXIT_USED=0 is the only
        // form observed here without additional execution requirements.
        case kEiaLanguage:
            if (rec.fmt != 4 || rec.payload_size != 4)
                *err = bad_cubin("invalid EIATTR_LANGUAGE",
                                 Error::invalid_argument("expected 4-byte SVAL"));
            break;
        case kEiaNvsalSwWar:
            if (rec.fmt != 3)
                *err = bad_cubin("invalid EIATTR_NVSAL_SW_WAR",
                                 Error::invalid_argument("expected HVAL"));
            break;
        case kEiaPreexitUsed:
            if (rec.fmt != 2) {
                *err = bad_cubin("invalid EIATTR_PREEXIT_USED",
                                 Error::invalid_argument("expected BVAL"));
            } else if (d[po]) {
                constexpr auto reason = "nonzero EIATTR_PREEXIT_USED is not modeled";
                if (inspect_mode) out->warnings.push_back(LoadWarning{reason});
                else *err = Error(ErrorCode::kUnsupportedMetadata, reason);
            }
            break;
        case kEiaMercuryVersion:
        case kEiaSwWar:
        case kEiaVrcCtaInit:
        case kEiaSparseMmaMask:
            // Known informational records; parsed structurally, not exposed.
            break;
        default: {
            // Reviewed skippable ids warn; anything else is unsupported in
            // strict (executable) mode and degrades to a warning in
            // inspection mode.
            char b[8];
            std::snprintf(b, sizeof(b), "%02x", rec.etype);
            if (is_skippable_eiattr(rec.etype) || inspect_mode) {
                out->warnings.push_back(LoadWarning{
                    "unknown EIATTR id 0x" + std::string(b) + " (fmt=" +
                    std::to_string(rec.fmt) + ")" +
                    (inspect_mode && !is_skippable_eiattr(rec.etype)
                         ? " (inspection mode) preserved as skippable "
                           "metadata"
                         : " preserved as skippable metadata")});
                break;
            }
            *err = Error(ErrorCode::kUnsupportedMetadata,
                         "unknown EIATTR id 0x" + std::string(b) +
                             " may affect execution and is not supported",
                         Error::invalid_argument("section record"));
            break;
        }
    }
}

// ---------------------------------------------------------------------------
// KPARAM validation (P2-GAP-02)
// ---------------------------------------------------------------------------

// Validate + normalize a raw KPARAM list: no duplicate ordinals, no zero
// sizes, no overlapping byte ranges, no range past the parameter cbank.
// On success `params` is sorted by ordinal ascending.  `cbank_size` is the
// kernel's declared cbank param size (0 = unknown/not validated).
Status normalize_kparams(std::vector<KernelParam> params,
                         std::uint32_t cbank_size,
                         std::vector<KernelParam>* out) {
    // Overlap detection must be independent of the ordinal<->offset
    // ordering: a legal ABI may place params at non-monotonic offsets.
    // Sort a copy by offset for range checking, then sort the canonical
    // result by ordinal.
    std::vector<KernelParam> by_offset = params;
    std::sort(by_offset.begin(), by_offset.end(),
              [](const KernelParam& a, const KernelParam& b) {
                  return a.offset < b.offset;
              });
    for (std::size_t i = 0; i < by_offset.size(); ++i) {
        const KernelParam& p = by_offset[i];
        if (p.size == 0) {
            return Status::failure(Error(
                ErrorCode::kBadCubin,
                "KPARAM ordinal " + std::to_string(p.ordinal) +
                    " has zero size",
                Error::invalid_argument("")));
        }
        if (p.offset > std::numeric_limits<std::uint32_t>::max() - p.size) {
            return Status::failure(Error(
                ErrorCode::kBadCubin,
                "KPARAM ordinal " + std::to_string(p.ordinal) +
                    " range overflows",
                Error::invalid_argument("")));
        }
        if (cbank_size != 0 && p.offset + p.size > cbank_size) {
            return Status::failure(Error(
                ErrorCode::kBadCubin,
                "KPARAM ordinal " + std::to_string(p.ordinal) +
                    " range @0x" + std::to_string(p.offset) + "+" +
                    std::to_string(p.size) + " exceeds cbank param size " +
                    std::to_string(cbank_size),
                Error::invalid_argument("")));
        }
        if (i > 0) {
            const KernelParam& prev = by_offset[i - 1];
            if (p.offset < prev.offset + prev.size) {
                return Status::failure(Error(
                    ErrorCode::kBadCubin,
                    "overlapping KPARAM ranges: ordinal " +
                        std::to_string(prev.ordinal) + " @0x" +
                        [&]() {
                            char b[16];
                            std::snprintf(b, sizeof(b), "%x", prev.offset);
                            return std::string(b);
                        }() +
                        " size " + std::to_string(prev.size) + " vs ordinal " +
                        std::to_string(p.ordinal) + " @0x" +
                        [&]() {
                            char b[16];
                            std::snprintf(b, sizeof(b), "%x", p.offset);
                            return std::string(b);
                        }(),
                    Error::invalid_argument("")));
            }
        }
    }
    // Duplicate-ordinal detection on the canonical (ordinal-sorted) order.
    std::sort(params.begin(), params.end(),
              [](const KernelParam& a, const KernelParam& b) {
                  return a.ordinal < b.ordinal;
              });
    for (std::size_t i = 1; i < params.size(); ++i) {
        if (params[i - 1].ordinal == params[i].ordinal) {
            return Status::failure(Error(
                ErrorCode::kBadCubin,
                "duplicate KPARAM ordinal " +
                    std::to_string(params[i].ordinal),
                Error::invalid_argument("")));
        }
    }
    *out = std::move(params);
    return Status::success();
}

}  // namespace

// ---------------------------------------------------------------------------
// Module
// ---------------------------------------------------------------------------

namespace {

struct RawSection {
    std::uint32_t name_off;
    std::uint32_t type;
    std::uint64_t flags;
    std::uint64_t offset;
    std::uint64_t size;
    std::uint32_t link;
    std::uint32_t info;
    std::uint64_t align;
    std::uint64_t entsize;
    std::string name;
    bool nobits = false;
    std::uint64_t device_address = 0;
};

// The address table in c[4] references symbols by section and offset.
// Separate .nv.global, .nv.global.init and user constants even when each
// section's first symbol has st_value == 0. Keep a guard page after each.
Status assign_global_addresses(std::vector<RawSection>& sections) {
    using Image = ModuleStorage;
    auto cursor = Image::kBase;
    for (auto& sec : sections) {
        if (!sec.size || !(sec.flags & kShfAlloc) ||
            (sec.name != ".nv.global" && sec.name != ".nv.global.init" &&
             sec.name != ".nv.constant3")) continue;
        if (sec.type != kShTypeProgbits && sec.type != kShTypeNobits)
            return Status::failure(bad_cubin("invalid device data section " + sec.name,
                                            Error::invalid_argument("section type")));
        const auto align = std::max(sec.align, Image::kPage);
        if (!std::has_single_bit(align) || align > Image::kEnd - Image::kBase)
            return Status::failure(bad_cubin("invalid device data alignment for " + sec.name,
                                            Error::invalid_argument("alignment")));
        cursor = (cursor + align - 1) & ~(align - 1);
        if (cursor >= Image::kEnd || sec.size > Image::kEnd - cursor)
            return Status::failure(bad_cubin("device data section too large " + sec.name,
                                            Error::out_of_range("module address space")));
        sec.device_address = cursor;
        cursor += sec.size + Image::kPage;
    }
    return Status::success();
}

struct RawSymbol {
    std::string name;
    std::uint8_t bind = 0;
    std::uint8_t type = 0;
    std::uint8_t other = 0;
    std::uint16_t shndx = 0;
    std::uint64_t value = 0;
    std::uint64_t size = 0;
};

// Per-symtab parsed table: entries + the symtab's own strtab offset/size.
struct ParsedSymtab {
    std::uint32_t section = 0;
    std::uint64_t strtab_off = 0;
    std::uint64_t strtab_size = 0;
    std::vector<RawSymbol> symbols;
};

struct LoadContext {
    bool inspect_mode = false;
    Error err;
    std::vector<LoadWarning> warnings;
    std::shared_ptr<ModuleStorage> globals;
    std::uint32_t primary_symtab = 0;
    std::map<std::uint32_t, array_ref::Headers> headers;
    bool sampler_header = false;
};

// PTX texture mode and sampler initializers apply to the entire module.
// Read these once, including for kernels that issue a TEX without a txq.
Status load_array_metadata(const std::vector<std::uint8_t>& image, const RawSection* info,
                           std::span<const SymbolInfo> symbols, LoadContext& ctx) {
    std::map<std::uint32_t, array_ref::Initializer> samplers;
    bool independent = false;
    if (info) {
        std::uint64_t cursor = 0;
        EiaRecord rec;
        Error err;
        while (eia_next(image, info->offset, info->size, &cursor, &rec, &err)) {
            if (rec.etype == kEiaTexmodeIndependent) {
                if (rec.fmt != 1)
                    return Status::failure(bad_cubin("invalid EIATTR_TEXMODE_INDEPENDENT",
                                                     Error::invalid_argument("expected NVAL")));
                independent = true;
            }
            if (rec.etype != kEiaSamplerInit && rec.etype != kEiaSamplerForce) continue;
            if (rec.fmt != 4 || rec.payload_size != 8 || info->link != ctx.primary_symtab)
                return Status::failure(bad_cubin("invalid sampler record",
                                                 Error::invalid_argument("expected symbol and value")));
            const auto index = rd32(image, rec.payload_off, &err);
            const auto value = rd32(image, rec.payload_off + 4, &err);
            if (!err.ok()) break;
            if (!index || index >= symbols.size() ||
                symbols[index].type != array_ref::kSampler.symbol_type ||
                symbols[index].bind != kStbGlobal || symbols[index].shndx ||
                symbols[index].value || symbols[index].size || symbols[index].name.empty())
                return Status::failure(bad_cubin("invalid sampler symbol", Error::out_of_range("")));
            auto& state = samplers[index];
            auto& field = rec.etype == kEiaSamplerInit ? state.fields : state.force;
            if (field)
                return Status::failure(Error(ErrorCode::kBadCubin, "duplicate sampler attribute"));
            field = value;
        }
        if (!err.ok()) return Status::failure(std::move(err));
    }
    // The unified and independent tables have different field offsets
    // at the same constant-bank slot. Refuse conflicting layouts.
    auto& globals = ctx.globals;
    const unsigned flags = globals ? globals->array_queries : 0;
    const unsigned incompatible = independent ? array_query::kTexture.flag
        : array_query::kIndependentTexture.flag | array_query::kSampler.flag;
    if ((flags & incompatible) || (!independent && (ctx.sampler_header || !samplers.empty())))
        return Status::failure(Error(ErrorCode::kBadCubin,
            "texture query relocation conflicts with module texture mode"));
    if (independent) {
        if (!globals) globals = std::make_shared<ModuleStorage>();
        globals->array_queries |= array_query::kIndependent;
        for (const auto& [index, state] : samplers) {
            auto st = state.install(globals->initialized_samplers, index);
            if (st.failed()) return st;
        }
    }
    return Status::success();
}

// With -pic=false ptxas materializes local return PCs and device pointers
// in MOV/UMOV immediates, and external targets in CALL.ABS.NOINC itself.
// Require the matching empty instruction fields before replacing them.
Status apply_text_address(std::vector<std::uint8_t>& image, const RawSection& target,
                          std::uint32_t target_index, const std::vector<RawSection>& sections,
                          const RawSymbol& symbol, std::uint64_t offset, std::uint32_t type,
                          std::int64_t addend, LoadContext& ctx) {
    if (offset % kInstrSize || !range_fits(offset, kInstrSize, target.size) ||
        !range_fits(target.offset, target.size, image.size()))
        return Status::failure(bad_cubin("invalid text relocation offset in " + target.name,
                                         Error::out_of_range("instruction")));
    const auto unsupported = [&]() {
        const auto message = "unsupported instruction or symbol for relocation type " +
            std::to_string(type) + " in " + target.name + " referencing " + symbol.name;
        if (!ctx.inspect_mode)
            return Status::failure(Error(ErrorCode::kUnsupportedMetadata, message));
        ctx.warnings.push_back({message + " (inspection mode) skipped"});
        return Status::success();
    };
    auto* dst = image.data() + target.offset + offset;
    std::uint64_t lo, hi;
    std::memcpy(&lo, dst, 8);
    std::memcpy(&hi, dst + 8, 8);
    const auto opcode = opcode_of(lo, hi);
    if (type == kRcudaAbs55_16_34) {
        // Sa is a byte VA with its two low zeros omitted. The 55-bit
        // encoded field is split over [80:34] and [23:16].
        constexpr auto low_mask = (0x3fffffffull << 34) | (0xffull << 16);
        if (opcode != 0x943 || !(hi & (1u << 22)) || (lo & low_mask) || (hi & 0x1ffff) ||
            symbol.shndx || symbol.type != kSttFunc || symbol.name.empty() ||
            symbol.size || symbol.value || addend)
            return unsupported();
        if (!ctx.globals) ctx.globals = std::make_shared<ModuleStorage>();
        const auto address = ctx.globals->bind_external(symbol.name);
        if (address % kInstrSize || address >> 57) return unsupported();
        lo |= ((address >> 10) & 0x3fffffffull) << 34;
        lo |= ((address >> 2) & 0xffu) << 16;
        hi |= address >> 40;
        std::memcpy(dst, &lo, 8);
        std::memcpy(dst + 8, &hi, 8);
    } else {
        if ((opcode != 0x802 && opcode != 0x882) || (lo >> 32) || addend < 0 ||
            symbol.shndx >= sections.size())
            return unsupported();
        const auto& source = sections[symbol.shndx];
        if (!range_fits(symbol.value, symbol.size, source.size) ||
            !range_fits(symbol.value, static_cast<std::uint64_t>(addend), source.size))
            return Status::failure(bad_cubin("address relocation outside " + source.name,
                                             Error::out_of_range(symbol.name)));
        auto address = symbol.value + static_cast<std::uint64_t>(addend);
        if (symbol.shndx == target_index && symbol.type == kSttFunc) {
            // Each kernel's executable text starts at simulated offset 0.
            if (address % kInstrSize || address >= source.size) return unsupported();
        } else if (source.device_address && symbol.type == kSttObject) {
            address += source.device_address;
        } else {
            return unsupported();
        }
        const auto value = static_cast<std::uint32_t>(
            type == kRcudaAbs32Hi32 ? address >> 32 : address);
        std::memcpy(dst + 4, &value, sizeof(value));
    }
    ctx.warnings.push_back({"applied relocation type " + std::to_string(type) +
                            " in '" + target.name + "'"});
    return Status::success();
}

// Parse one .rela section using the *linked* symtab (P2-GAP-05/P2-GAP-06).
// Returns an error Status when a relocation cannot be applied or is
// unsupported on an execution-relevant target.
Status apply_relocations(std::vector<std::uint8_t>& d,
                         const RawSection& rela,
                         const std::vector<ParsedSymtab>& symtabs,
                         const std::vector<RawSection>& sections,
                         const std::vector<std::string>& section_names,
                         LoadContext* ctx) {
    // Helper: safe name lookup for messages (rela.info may be garbage).
    auto sec_name = [&](std::uint32_t idx) -> std::string {
        if (idx < section_names.size()) return section_names[idx];
        return "<out-of-range " + std::to_string(idx) + ">";
    };
    // Target section is sh_info; linked symtab is sh_link.  Bounds check
    // MUST happen before any section_names/[...] access (the index is
    // attacker-controlled; the caller's name vector is not index-aligned).
    if (rela.info >= sections.size()) {
        return Status::failure(bad_cubin(
            "relocation section with sh_info=" + std::to_string(rela.info) +
                " targets out-of-range section",
            Error::out_of_range("")));
    }
    // The linked symtab is sh_link *as a section index*; find it among the
    // parsed symtabs (they are compact, not section-indexed).
    const ParsedSymtab* linked = nullptr;
    for (const auto& st : symtabs) {
        if (st.section == rela.link) {
            linked = &st;
            break;
        }
    }
    if (!linked) {
        return Status::failure(bad_cubin(
            "relocation section '" + sec_name(rela.info) +
                "' has invalid sh_link " + std::to_string(rela.link),
            Error::invalid_argument("")));
    }
    const ParsedSymtab& symtab = *linked;
    const RawSection& target = sections[rela.info];
    if (rela.entsize != 0 && rela.entsize < 24) {
        return Status::failure(bad_cubin(
            "relocation section '" + sec_name(rela.info) +
                "' has malformed entsize " + std::to_string(rela.entsize),
            Error::invalid_argument("")));
    }
    const std::uint64_t entsize = rela.entsize ? rela.entsize : 24;
    if (rela.size % entsize != 0) {
        return Status::failure(bad_cubin(
            "relocation section '" + sec_name(rela.info) +
                "' size not a multiple of its entry size",
            Error::invalid_argument("")));
    }
    if (!range_fits(rela.offset, rela.size, d.size())) {
        return Status::failure(bad_cubin(
            "relocation section '" + sec_name(rela.info) +
                "' data past end of file",
            Error::out_of_range("")));
    }
    const bool target_exec = (target.flags & kShfExec) != 0;
    const bool target_data = (target.type == kShTypeProgbits) &&
                             !target_exec && (target.flags & kShfAlloc);
    // Debug-only targets are an *exact name allowlist* (DWARF / debug
    // sections).  Everything else that is neither executable nor alloc
    // data (e.g. CUDA metadata sections) is NOT treated as skippable
    // "debug": unknown targets fail in strict mode, warn in inspection.
    const std::string& tname = sec_name(rela.info);
    const bool target_debug =
        !target_exec && !target_data && target.type != kShTypeNobits &&
        (tname.rfind(".debug_", 0) == 0 || tname.rfind(".zdebug_", 0) == 0 ||
         tname == ".nv_debug_line_sass" || tname.rfind(".eh_frame", 0) == 0);
    // NOBITS targets have no file payload: a relocation would write into
    // whatever section happens to share the file offset.  Reject outright
    // (structured error), never write the raw image.
    if (target.type == kShTypeNobits) {
        return Status::failure(bad_cubin(
            "relocation section '" + sec_name(rela.info) +
                "' targets NOBITS section '" + sec_name(rela.info) +
                "' which has no file payload",
            Error::invalid_argument("")));
    }
    const std::uint64_t nrel = rela.size / entsize;
    for (std::uint64_t r = 0; r < nrel; ++r) {
        const std::uint64_t ro = rela.offset + r * entsize;
        Error err;
        const std::uint64_t r_off = rd64(d, ro, &err);
        const std::uint64_t r_info = rd64(d, ro + 8, &err);
        const std::int64_t r_addend =
            static_cast<std::int64_t>(rd64(d, ro + 16, &err));
        if (!err.ok()) {
            return Status::failure(Error(
                ErrorCode::kBadCubin,
                "relocation entry read failed in '" +
                    sec_name(rela.info) + "'",
                std::move(err)));
        }
        const std::uint64_t sym = r_info >> 32;
        const std::uint32_t type = r_info & 0xffffffff;
        if (sym >= symtab.symbols.size()) {
            return Status::failure(bad_cubin(
                "relocation in '" + sec_name(rela.info) +
                    "' references out-of-range symbol " +
                    std::to_string(sym) + " in linked symtab",
                Error::out_of_range("")));
        }
        const auto& symbol = symtab.symbols[sym];
        // PTX txq/suq may use an externally supplied descriptor stride.
        // R_CUDA_ABS32_32 writes bits 63:32 of the instruction at r_off.
        // Other uses of this otherwise unsupported relocation stay strict.
        const array_query::Table* table = nullptr;
        if (type == kRcudaAbs32_32 && target_exec && tname.starts_with(".text.") &&
            !symbol.shndx && symbol.type == kSttObject && !symbol.value && symbol.size == 4 &&
            r_addend == 0 && r_off % 16 == 0) {
            for (auto* t : array_query::kTables)
                if (symbol.name == t->symbol) table = t;
        }
        const array_ref::Kind* header = nullptr;
        for (const auto& ref : array_ref::kKinds)
            if (type == ref.relocation) header = &ref;
        const std::uint64_t width = table || header ? 4 : relocation_width(type);
        if (type == kRcudaNone) continue;
        if (target_debug) {
            // Debug-only relocation (e.g. .rela.debug_frame): skip with a
            // warning; it never affects execution.
            ctx->warnings.push_back(LoadWarning{
                "relocation type " + std::to_string(type) + " in '" +
                sec_name(rela.info) +
                "' (debug-only target) skipped"});
            continue;
        }
        // Neither executable, nor alloc data, nor an allowlisted debug
        // target: an unknown CUDA/metadata section with a relocation is not
        // provably harmless.  Strict mode fails; inspection mode warns.
        if (!target_exec && !target_data) {
            if (!ctx->inspect_mode) {
                return Status::failure(Error(
                    ErrorCode::kUnsupportedMetadata,
                    "relocation type " + std::to_string(type) + " in '" +
                        sec_name(rela.info) + "' targets non-executable, "
                        "non-data section '" + tname +
                        "' which is not on the debug allowlist",
                    Error::invalid_argument("")));
            }
            ctx->warnings.push_back(LoadWarning{
                "relocation type " + std::to_string(type) + " in '" +
                sec_name(rela.info) + "' targeting section '" + tname +
                "' (inspection mode) skipped"});
            continue;
        }
        if (target_exec && target.type == kShTypeProgbits && tname.starts_with(".text.") &&
            (type == kRcudaAbs32Lo32 || type == kRcudaAbs32Hi32 || type == kRcudaAbs55_16_34)) {
            auto status = apply_text_address(d, target, rela.info, sections, symbol, r_off, type,
                                             r_addend, *ctx);
            if (!status.ok()) return status;
            continue;
        }
        if (width == 0) {
            // Unknown type on an execution-relevant (exec or alloc data)
            // target: hard failure in executable mode; warning in
            // inspection mode.
            if (!ctx->inspect_mode) {
                return Status::failure(Error(
                    ErrorCode::kUnsupportedMetadata,
                    "unsupported relocation type " + std::to_string(type) +
                        " in '" + sec_name(rela.info) + "' targeting " +
                        (target_exec ? "executable" : "data") + " section '" +
                        sec_name(rela.info) + "'",
                    Error::invalid_argument("")));
            }
            ctx->warnings.push_back(LoadWarning{
                "unsupported relocation type " + std::to_string(type) +
                " in '" + sec_name(rela.info) +
                "' (inspection mode) skipped"});
            continue;
        }
        if (!range_fits(r_off, table ? 16 : width, target.size)) {
            return Status::failure(bad_cubin(
                "relocation in '" + sec_name(rela.info) +
                    "' targets offset past end of section",
                Error::out_of_range("")));
        }
        std::uint64_t val = symbol.value + static_cast<std::uint64_t>(r_addend);
        if (header) {
            // Local symbols belong to the entry owning this bank.
            // Global references are undefined ELF objects bound at launch.
            const bool local = !symbol.bind && symbol.shndx == target.info;
            const bool global = symbol.bind == kStbGlobal && !symbol.shndx;
            if (!target_data || !tname.starts_with(".nv.constant0.") || !target.info ||
                target.info >= sections.size() || !(sections[target.info].flags & kShfExec) ||
                !sections[target.info].name.starts_with(".text.") ||
                rela.link != ctx->primary_symtab || !sym || (!global && !local) ||
                symbol.type != header->symbol_type || symbol.value || symbol.size ||
                symbol.name.empty() || r_addend || r_off % 4 || r_off > 65532)
                return Status::failure(bad_cubin("invalid CUDA array header relocation",
                                                 Error::invalid_argument(symbol.name)));
            auto& headers = ctx->headers[target.info];
            if (!headers.slots.insert(static_cast<std::uint32_t>(r_off)).second)
                return Status::failure(bad_cubin("duplicate CUDA array header slot",
                                                 Error::invalid_argument(tname)));
            if (local) headers.local_symbols.insert(static_cast<std::uint32_t>(sym));
            if (header->symbol_type == array_ref::kSampler.symbol_type) ctx->sampler_header = true;
            val = sym;
        } else if (table) {
            if (!ctx->globals) ctx->globals = std::make_shared<ModuleStorage>();
            ctx->globals->array_queries |= table->flag;
            val = table->stride;
        } else if (!symbol.shndx && symbol.type == kSttFunc && !symbol.name.empty() &&
                   (type == kRcuda64 || type == kRcudaG64)) {
            // ptxas puts __assertfail and vprintf in c[4] even if their
            // call sites are never taken. Never treat them as offset zero.
            if (!ctx->globals) ctx->globals = std::make_shared<ModuleStorage>();
            val += ctx->globals->bind_external(symbol.name);
        } else if (symbol.shndx < sections.size() && sections[symbol.shndx].device_address) {
            const auto& source = sections[symbol.shndx];
            if (symbol.value > source.size || symbol.size > source.size - symbol.value)
                return Status::failure(bad_cubin("global symbol outside " + source.name,
                                                 Error::out_of_range(symbol.name)));
            val += source.device_address;
        }
        const std::uint64_t dst = target.offset + r_off + (table ? 4 : 0);
        if (!range_fits(dst, width, d.size())) {
            return Status::failure(bad_cubin(
                "relocation in '" + sec_name(rela.info) +
                    "' writes past end of file",
                Error::out_of_range("")));
        }
        std::memcpy(d.data() + dst, &val, width);
        ctx->warnings.push_back(LoadWarning{
            "applied relocation type " + std::to_string(type) + " in '" +
            sec_name(rela.info) + "'"});
    }
    return Status::success();
}

}  // namespace

StatusOr<Module> Module::load(std::vector<std::uint8_t> data) {
    // Shared implementation: strict executable mode.
    return load_impl(std::move(data), false);
}

StatusOr<Module> Module::load_for_inspection(
    std::vector<std::uint8_t> data) {
    return load_impl(std::move(data), true);
}

StatusOr<Module> Module::load_impl(std::vector<std::uint8_t> data,
                                   bool inspect_mode) {
    Module m;
    m.data_ = std::move(data);
    const auto& d = m.data_;
    LoadContext ctx;
    ctx.inspect_mode = inspect_mode;
    m.executable_ = !inspect_mode;

    // --- ELF header -----------------------------------------------------
    if (d.size() < 64) {
        return Result<Module>::failure(bad_cubin(
            "cubin too small for an ELF64 header",
            Error::invalid_argument(std::to_string(d.size()) + " bytes")));
    }
    if (!(d[0] == 0x7f && d[1] == 'E' && d[2] == 'L' && d[3] == 'F')) {
        return Result<Module>::failure(bad_cubin(
            "not an ELF file",
            Error::invalid_argument("bad magic")));
    }
    if (d[4] != 2 || d[5] != 1) {
        return Result<Module>::failure(bad_cubin(
            "not a 64-bit little-endian ELF",
            Error::invalid_argument("class/data mismatch")));
    }
    const std::uint16_t machine = rd16(d, 18, &ctx.err);
    if (!ctx.err.ok() || machine != kMachineCuda) {
        return Result<Module>::failure(bad_cubin(
            "not a CUDA cubin (e_machine != EM_CUDA)",
            Error::invalid_argument("machine=" + std::to_string(machine))));
    }
    m.osabi_ = d[7];
    m.abi_version_ = d[8];
    m.e_flags_ = rd32(d, 48, &ctx.err);
    if (!ctx.err.ok()) return Result<Module>::failure(ctx.err);
    const auto arch = cubin_architecture(m.e_flags_, m.osabi_, m.abi_version_);
    if (!arch) {
        char detail[72];
        std::snprintf(detail, sizeof(detail),
                      "e_flags=0x%08x OSABI=0x%02x ABI=0x%02x",
                      m.e_flags_, m.osabi_, m.abi_version_);
        return Result<Module>::failure(bad_cubin(
            "unsupported CUDA ELF header (expected sm90, sm100 or sm120)",
            Error::invalid_argument(detail)));
    }
    m.architecture_ = *arch;

    const std::uint64_t shoff = rd64(d, 40, &ctx.err);
    const std::uint16_t shentsize = rd16(d, 58, &ctx.err);
    const std::uint16_t shnum = rd16(d, 60, &ctx.err);
    const std::uint16_t shstrndx = rd16(d, 62, &ctx.err);
    if (!ctx.err.ok()) return Result<Module>::failure(ctx.err);
    if (shnum == 0 || shentsize < 64) {
        return Result<Module>::failure(bad_cubin(
            "empty or malformed section header table",
            Error::invalid_argument("shnum=" + std::to_string(shnum))));
    }
    // Overflow-safe section-header-table bounds.
    if (shnum > (std::numeric_limits<std::uint64_t>::max() - shoff) / shentsize ||
        !range_fits(shoff, static_cast<std::uint64_t>(shnum) * shentsize,
                    d.size())) {
        return Result<Module>::failure(bad_cubin(
            "section header table past end of file",
            Error::out_of_range("shoff=0x" + std::to_string(shoff))));
    }

    // --- Section headers -------------------------------------------------
    std::uint64_t shstr_off = 0, shstr_size = 0;
    std::vector<RawSection> raw(shnum);
    for (std::uint16_t i = 0; i < shnum; ++i) {
        const std::uint64_t sh = shoff + static_cast<std::uint64_t>(i) * shentsize;
        raw[i].name_off = rd32(d, sh, &ctx.err);
        raw[i].type = rd32(d, sh + 4, &ctx.err);
        raw[i].flags = rd64(d, sh + 8, &ctx.err);
        raw[i].offset = rd64(d, sh + 24, &ctx.err);
        raw[i].size = rd64(d, sh + 32, &ctx.err);
        raw[i].link = rd32(d, sh + 40, &ctx.err);
        raw[i].info = rd32(d, sh + 44, &ctx.err);
        raw[i].align = rd64(d, sh + 48, &ctx.err);
        raw[i].entsize = rd64(d, sh + 56, &ctx.err);
        if (!ctx.err.ok()) return Result<Module>::failure(ctx.err);
        raw[i].nobits = raw[i].type == kShTypeNobits;
        if (!raw[i].nobits && !range_fits(raw[i].offset, raw[i].size,
                                          d.size())) {
            return Result<Module>::failure(bad_cubin(
                "section " + std::to_string(i) + " data past end of file",
                Error::out_of_range("offset=0x" +
                                    std::to_string(raw[i].offset) + " size=0x" +
                                    std::to_string(raw[i].size))));
        }
        if (i == shstrndx) {
            shstr_off = raw[i].offset;
            shstr_size = raw[i].size;
        }
    }
    if (shstrndx >= shnum || shstr_size == 0) {
        return Result<Module>::failure(bad_cubin(
            "missing .shstrtab", Error::invalid_argument("shstrndx=" +
                                                         std::to_string(shstrndx))));
    }

    // Section names (invalid sh_name is a hard error, not empty).
    for (std::uint16_t i = 0; i < shnum; ++i) {
        if (raw[i].name_off >= shstr_size) {
            return Result<Module>::failure(bad_cubin(
                "section " + std::to_string(i) + " has invalid sh_name 0x" +
                    std::to_string(raw[i].name_off),
                Error::out_of_range("")));
        }
        raw[i].name = read_cstr(d, shstr_off, shstr_size,
                                raw[i].name_off, &ctx.err);
        if (!ctx.err.ok()) return Result<Module>::failure(ctx.err);
        SectionInfo si;
        si.name = raw[i].name;
        si.type = raw[i].type;
        si.flags = raw[i].flags;
        si.offset = raw[i].offset;
        si.size = raw[i].size;
        si.link = raw[i].link;
        si.info = raw[i].info;
        si.align = raw[i].align;
        si.entsize = raw[i].entsize;
        si.nobits = raw[i].nobits;
        m.sections_.push_back(std::move(si));
    }

    // --- Symbol tables: resolve through each symtab's own sh_link -------
    // (P2-GAP-06: never guess a global .strtab by name.)
    std::vector<ParsedSymtab> symtabs;
    for (std::uint16_t i = 0; i < shnum; ++i) {
        if (raw[i].type != kShTypeSymtab) continue;
        if (raw[i].entsize < 24) {
            return Result<Module>::failure(bad_cubin(
                "malformed .symtab entry size",
                Error::invalid_argument("section " + std::to_string(i) +
                                        " entsize=" +
                                        std::to_string(raw[i].entsize))));
        }
        if (raw[i].size % raw[i].entsize != 0) {
            return Result<Module>::failure(bad_cubin(
                "malformed .symtab size",
                Error::invalid_argument("section " + std::to_string(i) +
                                        " size not a multiple of entsize")));
        }
        if (raw[i].link >= shnum || raw[raw[i].link].type != kShTypeStrtab) {
            return Result<Module>::failure(bad_cubin(
                "symtab " + std::to_string(i) +
                    " has invalid sh_link (not a strtab)",
                Error::invalid_argument("")));
        }
        ParsedSymtab st;
        st.section = i;
        st.strtab_off = raw[raw[i].link].offset;
        st.strtab_size = raw[raw[i].link].size;
        const std::uint64_t nsyms = raw[i].size / raw[i].entsize;
        st.symbols.reserve(nsyms);
        for (std::uint64_t s = 0; s < nsyms; ++s) {
            const std::uint64_t so = raw[i].offset + s * raw[i].entsize;
            const std::uint32_t name_off = rd32(d, so, &ctx.err);
            const std::uint8_t info = d[so + 4];
            const std::uint8_t other = d[so + 5];
            const std::uint16_t shndx = rd16(d, so + 6, &ctx.err);
            const std::uint64_t value = rd64(d, so + 8, &ctx.err);
            const std::uint64_t size = rd64(d, so + 16, &ctx.err);
            if (!ctx.err.ok()) return Result<Module>::failure(ctx.err);
            // Validate st_shndx: must be a valid section index or a
            // special value (SHN_UNDEF=0; SHN_ABS=0xfff1, SHN_COMMON=0xfff2).
            if (shndx >= shnum && shndx != 0xfff1 && shndx != 0xfff2) {
                return Result<Module>::failure(bad_cubin(
                    "symtab " + std::to_string(i) + " entry " +
                        std::to_string(s) + " has invalid st_shndx " +
                        std::to_string(shndx),
                    Error::out_of_range("")));
            }
            RawSymbol sym;
            sym.bind = info >> 4;
            sym.type = info & 0xF;
            sym.other = other;
            sym.shndx = shndx;
            sym.value = value;
            sym.size = size;
            if (name_off < st.strtab_size) {
                sym.name = read_cstr(d, st.strtab_off, st.strtab_size,
                                     name_off, &ctx.err);
                if (!ctx.err.ok()) return Result<Module>::failure(ctx.err);
            }
            st.symbols.push_back(std::move(sym));
        }
        symtabs.push_back(std::move(st));
    }
    // The public symbol list is the first (primary) symtab's entries.
    for (const auto& st : symtabs) {
        if (st.section == 3 || m.symbols_.empty()) {
            ctx.primary_symtab = st.section;
            for (const auto& s : st.symbols) {
                SymbolInfo si;
                si.name = s.name;
                si.bind = s.bind;
                si.type = s.type;
                si.other = s.other;
                si.shndx = s.shndx;
                si.value = s.value;
                si.size = s.size;
                m.symbols_.push_back(si);
            }
            break;
        }
    }
    // Fallback: first symtab in table order when section 3 is absent.
    if (m.symbols_.empty() && !symtabs.empty()) {
        for (const auto& s : symtabs[0].symbols) {
            SymbolInfo si;
            si.name = s.name;
            si.bind = s.bind;
            si.type = s.type;
            si.other = s.other;
            si.shndx = s.shndx;
            si.value = s.value;
            si.size = s.size;
            m.symbols_.push_back(si);
        }
    }

    // --- Relocations ------------------------------------------------------
    if (auto st = assign_global_addresses(raw); !st.ok())
        return Result<Module>::failure(st.take_error());
    for (auto& symbol : m.symbols_) {
        if (symbol.shndx >= raw.size()) continue;
        const auto& sec = raw[symbol.shndx];
        if (sec.device_address && symbol.value < sec.size &&
            symbol.size <= sec.size - symbol.value)
            symbol.device_address = sec.device_address + symbol.value;
    }
    for (std::uint16_t i = 0; i < shnum; ++i) {
        if (raw[i].type != kShTypeRela) continue;
        Status st = apply_relocations(m.data_, raw[i], symtabs, raw,
                                      /*section_names=*/[&]() {
                                          std::vector<std::string> n;
                                          for (const auto& r : raw)
                                              n.push_back(r.name);
                                          return n;
                                      }(),
                                      &ctx);
        if (st.failed()) return Result<Module>::failure(st.take_error());
    }

    // A global initializer can itself hold a relocated pointer. Copy each
    // payload only after applying all relocations, once per loaded module.
    auto& globals = ctx.globals;
    for (std::uint16_t i = 0; i < shnum; ++i) {
        const auto& sec = raw[i];
        if (!sec.device_address) continue;
        if (!globals) globals = std::make_shared<ModuleStorage>();
        globals->add(sec.device_address, sec.size, sec.name == ".nv.constant3", m.section_view(i));
    }

    // --- .nv.info (device-wide) + per-kernel ------------------------------
    struct InfoSection {
        std::uint16_t sec_idx;
        std::uint16_t text_sec;  // 0xffff when device-wide
    };
    std::vector<InfoSection> info_secs;
    std::uint16_t device_info = 0xffff;
    for (std::uint16_t i = 0; i < shnum; ++i) {
        const std::string& n = raw[i].name;
        if (raw[i].type != kShTypeCudaInfo) continue;
        if (n == ".nv.info") {
            device_info = i;
        } else if (n.rfind(".nv.info.", 0) == 0) {
            info_secs.push_back(InfoSection{i, static_cast<std::uint16_t>(
                                                    raw[i].info)});
        }
    }

    auto arrays = load_array_metadata(d, device_info == 0xffff ? nullptr : &raw[device_info],
                                      m.symbols_, ctx);
    if (arrays.failed()) return Result<Module>::failure(arrays.take_error());

    // Local and weak .entry directives use the same STO_ENTRY marker as
    // .visible entries. Keep ordinary local __device__ helpers excluded.
    std::vector<std::uint16_t> text_secs;
    for (std::uint16_t i = 0; i < shnum; ++i) {
        if ((raw[i].flags & (kShfAlloc | kShfExec)) == (kShfAlloc | kShfExec) &&
            raw[i].name.rfind(".text.", 0) == 0) {
            text_secs.push_back(i);
        }
    }

    for (const auto& sym : m.symbols_) {
        if ((sym.bind != kStbLocal && sym.bind != kStbGlobal && sym.bind != kStbWeak) ||
            sym.type != kSttFunc || (sym.other & kStoEntry) == 0)
            continue;
        const auto it = std::find(text_secs.begin(), text_secs.end(),
                                  sym.shndx);
        if (it == text_secs.end()) continue;
        Kernel k;
        std::uint32_t v2_param_end = 0;
        k.globals = globals;
        k.symbol_name = sym.name;
        k.architecture = m.architecture_;
        k.text_section = sym.shndx;
        const RawSection& t = raw[sym.shndx];
        if (sym.bind != kStbGlobal &&
            (sym.name.empty() || sym.value || t.name != ".text." + sym.name))
            return Result<Module>::failure(bad_cubin("invalid CUDA entry symbol",
                                                     Error::invalid_argument(sym.name)));
        k.text_offset = t.offset;
        k.text_size = t.size;

        // P2-GAP-04: executable SASS text must be 16-byte aligned.
        if (k.text_size % kInstrSize != 0) {
            return Result<Module>::failure(bad_cubin(
                "kernel '" + k.symbol_name + "' text size " +
                    std::to_string(k.text_size) +
                    " is not a multiple of 16",
                Error::invalid_argument("")));
        }
        // sh_addralign == 0 is NOT an exemption: a raw cubin must declare
        // the full CUDA text alignment (128), not default to unaligned.
        if (t.align < kTextAlign) {
            return Result<Module>::failure(bad_cubin(
                "kernel '" + k.symbol_name + "' text section alignment " +
                    std::to_string(t.align) + " below " +
                    std::to_string(kTextAlign),
                Error::invalid_argument("")));
        }
        // Function symbol range must lie within the text section.
        if (sym.size > k.text_size ||
            sym.value > k.text_size - sym.size) {
            return Result<Module>::failure(bad_cubin(
                "kernel '" + k.symbol_name + "' symbol range [0x" +
                    std::to_string(sym.value) + ",+0x" +
                    std::to_string(sym.size) + ") outside text section " +
                    std::to_string(k.text_size) + " bytes",
                Error::out_of_range("")));
        }

        // Per-kernel info section: sh_info == this text section index.
        for (const auto& inf : info_secs) {
            if (inf.text_sec != sym.shndx) continue;
            NvInfoAttrs attrs;
            const RawSection& is = raw[inf.sec_idx];
            std::uint64_t cur = 0;
            EiaRecord rec;
            Error perr;
            while (eia_next(d, is.offset, is.size, &cur, &rec, &perr)) {
                parse_eia_record(rec, d, &attrs, ctx.inspect_mode, &perr);
                if (!perr.ok()) {
                    perr.push_context("while parsing EIATTR in section '" +
                                      raw[inf.sec_idx].name + "'");
                    return Result<Module>::failure(std::move(perr));
                }
            }
            if (!perr.ok()) return Result<Module>::failure(std::move(perr));
            if (!attrs.externs.empty()) {
                const auto table = std::find_if(symtabs.begin(), symtabs.end(),
                    [&](const ParsedSymtab& t) { return t.section == is.link; });
                for (auto index : attrs.externs) {
                    if (table == symtabs.end() || !index || index >= table->symbols.size())
                        return Result<Module>::failure(bad_cubin(
                            "invalid EIATTR_EXTERNS symbol", Error::out_of_range(is.name)));
                }
            }
            for (auto pc : attrs.syscall_offsets) {
                if (pc % kInstrSize || pc >= k.text_size)
                    return Result<Module>::failure(bad_cubin(
                        "invalid EIATTR_SYSCALL_OFFSETS PC", Error::out_of_range(is.name)));
            }
            if (attrs.kparam_v2) {
                const auto base = architecture_info(k.architecture).param_base;
                std::uint32_t end = attrs.cbank_param_size.value_or(0);
                for (const auto& p : attrs.kparams) end = std::max(end, p.offset + p.size);
                if (end > kMaxParameterBytes || attrs.cbank_base.value_or(base) != base ||
                    (attrs.cbank_param_size && *attrs.cbank_param_size < end))
                    return Result<Module>::failure(bad_cubin("invalid V2 parameter bank",
                                                             Error::out_of_range(is.name)));
                v2_param_end = base + end;
            }
            k.meta.regcount = attrs.regcount;
            k.meta.maxreg = attrs.maxreg;
            k.meta.num_barriers = attrs.num_barriers;
            k.meta.num_mbarriers = attrs.num_mbarriers;
            k.meta.cuda_api_version = attrs.cuda_api_version;
            k.meta.cbank_param_size = attrs.cbank_param_size.value_or(0);
            k.meta.exit_offsets = std::move(attrs.exit_offsets);
            k.meta.mbarrier_offsets = std::move(attrs.mbarrier_offsets);
            k.meta.cluster_dims = attrs.cluster_dims;
            k.meta.coop_offsets = std::move(attrs.coop_offsets);
            k.meta.coop_mask_regs = std::move(attrs.coop_mask_regs);
            k.meta.warp_wide_offsets = std::move(attrs.warp_wide_offsets);
            k.meta.entry_fragments = std::move(attrs.entry_fragments);
            k.meta.indirect_branches = std::move(attrs.indirect_branches);
            k.meta.unused_load_bytes = std::move(attrs.unused_load_bytes);
            k.meta.atom16_emul_regs = std::move(attrs.atom16_emul_regs);
            k.meta.tcgen05_cta1 = attrs.tcgen05_cta1;
            k.meta.tcgen05_cta2 = attrs.tcgen05_cta2;
            k.meta.reserved_smem = attrs.reserved_smem;
            k.meta.reg_reconfig = attrs.reg_reconfig;
            k.meta.max_block = attrs.max_block;
            k.meta.required_block = attrs.required_block;
            k.meta.explicit_cluster = attrs.explicit_cluster;
            k.meta.frame_size = attrs.frame_size;
            k.meta.min_stack_size = attrs.min_stack_size;
            k.meta.max_stack_size = attrs.max_stack_size;
            k.meta.has_stack_metadata = attrs.has_stack_metadata;
            for (auto& w : attrs.warnings) m.warnings_.push_back(std::move(w));

            // P2-GAP-02: validate + normalize KPARAM order.
            Status kp = normalize_kparams(std::move(attrs.kparams),
                                          k.meta.cbank_param_size,
                                          &k.meta.params);
            if (kp.failed()) {
                // Take the error exactly once (the second take_error on a
                // moved-from Status yields an empty error).
                Error kp_err = kp.take_error();
                kp_err.push_context("in kernel '" + k.symbol_name + "'");
                return Result<Module>::failure(std::move(kp_err));
            }
            if (!attrs.array_params.empty() || ctx.headers.contains(sym.shndx)) {
                if (!attrs.array_params.empty() && is.link != ctx.primary_symtab)
                    return Result<Module>::failure(bad_cubin("invalid array KPARAM table",
                                                             Error::invalid_argument(is.name)));
                auto st = array_ref::validate(k, m.symbols_, attrs.array_params, ctx.headers[sym.shndx],
                    globals && (globals->array_queries & array_query::kIndependent));
                if (st.failed()) return Result<Module>::failure(st.take_error());
                ctx.headers.erase(sym.shndx);
            }
            break;
        }

        // Device-wide .nv.info: REGCOUNT / FRAME_SIZE etc. carry their own
        // func_sym symbol index; match by symbol position in m.symbols_.
        if (device_info != 0xffff) {
            const RawSection& is = raw[device_info];
            std::uint64_t cur = 0;
            EiaRecord rec;
            Error perr;
            const std::uint64_t sym_idx =
                static_cast<std::uint64_t>(&sym - m.symbols_.data());
            while (eia_next(d, is.offset, is.size, &cur, &rec, &perr)) {
                if (rec.etype == kEiaRegcount && rec.payload_size >= 8 &&
                    rd32(d, rec.payload_off, &perr) == sym_idx) {
                    if (perr.ok()) {
                        k.meta.regcount = rd32(d, rec.payload_off + 4, &perr);
                    }
                }
                if (rec.etype == kEiaFrameSize && rec.payload_size >= 8 &&
                    rd32(d, rec.payload_off, &perr) == sym_idx && perr.ok()) {
                    k.meta.frame_size = rd32(d, rec.payload_off + 4, &perr);
                    k.meta.has_stack_metadata = perr.ok();
                }
                if (rec.etype == kEiaMinStackSize && rec.payload_size >= 8 &&
                    rd32(d, rec.payload_off, &perr) == sym_idx && perr.ok()) {
                    k.meta.min_stack_size = rd32(d, rec.payload_off + 4, &perr);
                    k.meta.has_stack_metadata = perr.ok();
                }
                if (rec.etype == kEiaMaxStackSize && rec.payload_size >= 8 &&
                    rd32(d, rec.payload_off, &perr) == sym_idx && perr.ok()) {
                    k.meta.max_stack_size = rd32(d, rec.payload_off + 4, &perr);
                    k.meta.has_stack_metadata = perr.ok();
                }
                if (!perr.ok()) break;
            }
            if (!perr.ok()) return Result<Module>::failure(std::move(perr));
        }

        // Per-kernel section associations via ELF sh_info links (P2-GAP-01):
        // .nv.constant0.<name> / .nv.shared.<name> / .nv.local.<name> all
        // point at this kernel's text section through sh_info.
        for (std::uint16_t i = 0; i < shnum; ++i) {
            if (raw[i].info != sym.shndx) continue;
            const std::string& n = raw[i].name;
            KernelSectionRef ref;
            ref.section_index = i;
            ref.size = raw[i].size;
            ref.align = raw[i].align;
            ref.nobits = raw[i].nobits;
            if (n.rfind(".nv.constant0.", 0) == 0) {
                k.constant0 = ref;
            } else if (n.rfind(".nv.shared.", 0) == 0) {
                k.shared = ref;
                if (ref.nobits) {
                    // nvcc emits a prefix-only section for an extern
                    // __shared__ kernel with no static objects. The first
                    // dynamic byte is 0x400 on all three targets.
                    if (ref.size > UINT32_MAX)
                        return Result<Module>::failure(bad_cubin(
                            "invalid CUDA shared section " + n,
                            Error::out_of_range("shared section size")));
                    k.meta.static_shared = ref.size >= 0x400 ? ref.size - 0x400 : ref.size;
                }
            } else if (n.rfind(".nv.local.", 0) == 0) {
                k.local = ref;
            }
        }

        if (k.constant0 && v2_param_end > k.constant0->size)
            return Result<Module>::failure(bad_cubin("V2 parameters exceed constant section",
                                                     Error::out_of_range(k.symbol_name)));

        // Literals (e.g. c[2]) can be module-wide or linked to one
        // function. Section payloads have already passed the ELF range
        // checks and relocation pass. An empty section has no seed bytes.
        for (std::uint16_t i = 0; i < shnum; ++i) {
            const auto& sec = raw[i];
            constexpr std::string_view prefix = ".nv.constant";
            std::string_view name = sec.name;
            if (sec.nobits || sec.size == 0 || !name.starts_with(prefix) ||
                (sec.info != sym.shndx && sec.info != 0)) continue;
            name.remove_prefix(prefix.size());
            const auto end = name.find('.');
            if (end != name.npos && sec.info != sym.shndx) continue;
            name = name.substr(0, end);
            if (name.empty() || name.size() > 2 ||
                name.find_first_not_of("0123456789") != name.npos) continue;
            const unsigned bank = static_cast<unsigned>(
                name.size() == 1 ? name[0] - '0' :
                10 * (name[0] - '0') + (name[1] - '0'));
            if (bank > 31 || sec.size > 65536)
                return Result<Module>::failure(bad_cubin(
                    "invalid CUDA constant section " + sec.name,
                    Error::out_of_range("constant bank or size")));
            auto bytes = m.section_view(i);
            k.constants.push_back({bank, {bytes.begin(), bytes.end()}});
        }

        // Pre-decode the kernel text: one stable IR entry per word
        // (P2-GAP-03).  Illegal/ambiguous words are kept with a diagnosis.
        k.predecoded.reserve(k.text_size / kInstrSize);
        const Decoder& dec = Decoder::instance(k.architecture);
        for (std::uint64_t off = 0; off + kInstrSize <= k.text_size;
             off += kInstrSize) {
            PredecodedWord w;
            w.pc = off;
            w.file_offset = k.text_offset + off;
            std::memcpy(&w.lo, d.data() + k.text_offset + off, 8);
            std::memcpy(&w.hi, d.data() + k.text_offset + off + 8, 8);
            DecodeResult r = dec.decode(w.lo, w.hi);
            if (r.is_unique()) {
                w.unique = true;
                w.inst = r.instruction().clone();
                // Kernel-relative PC (matching PredecodedWord::pc); the
                // file offset lives in PredecodedWord::file_offset.
                w.inst->pc = off;
            } else if (r.outcome() == DecodeOutcome::kAmbiguous) {
                w.reason = "ambiguous (" + std::to_string(r.candidates().size()) +
                           " candidates)";
                if (!ctx.inspect_mode) {
                    return Result<Module>::failure(Error(
                        ErrorCode::kBadCubin,
                        "kernel '" + k.symbol_name + "' word at +0x" +
                            [&]() {
                                char b[16];
                                std::snprintf(b, sizeof(b), "%llx",
                                              static_cast<unsigned long long>(
                                                  off));
                                return std::string(b);
                            }() + " decodes ambiguously",
                        Error::invalid_argument("")));
                }
            } else {
                w.reason = "illegal (" + std::to_string(r.candidates().size()) +
                           " candidates rejected)";
                if (!ctx.inspect_mode) {
                    return Result<Module>::failure(Error(
                        ErrorCode::kBadCubin,
                        "kernel '" + k.symbol_name + "' word at +0x" +
                            [&]() {
                                char b[16];
                                std::snprintf(b, sizeof(b), "%llx",
                                              static_cast<unsigned long long>(
                                                  off));
                                return std::string(b);
                            }() + " decodes as illegal",
                        Error::invalid_argument("")));
                }
            }
            k.predecoded.push_back(std::move(w));
        }

        m.kernels_.push_back(std::move(k));
    }
    if (!ctx.headers.empty())
        return Result<Module>::failure(bad_cubin("array header has no associated entry metadata",
                                                 Error::invalid_argument("missing .nv.info")));

    for (auto& w : ctx.warnings) m.warnings_.push_back(std::move(w));
    return Result<Module>::success(std::move(m));
}

const Kernel* Module::find_kernel(const std::string& symbol_name) const {
    for (const auto& k : kernels_) {
        if (k.symbol_name == symbol_name) return &k;
    }
    return nullptr;
}

std::span<const std::uint8_t> Module::section_view(
    std::uint32_t section_index) const {
    if (section_index >= sections_.size()) return {};
    const SectionInfo& s = sections_[section_index];
    if (s.nobits) return {};
    if (!range_fits(s.offset, s.size, data_.size())) return {};
    return std::span<const std::uint8_t>(data_.data() + s.offset,
                                         static_cast<std::size_t>(s.size));
}

const PredecodedWord* Module::word_at(const Kernel& kernel,
                                      std::uint64_t kernel_pc) const {
    if (kernel_pc % kInstrSize != 0) return nullptr;
    const std::uint64_t idx = kernel_pc / kInstrSize;
    if (idx >= kernel.predecoded.size()) return nullptr;
    const PredecodedWord& w = kernel.predecoded[idx];
    if (w.pc != kernel_pc) return nullptr;
    return &w;
}

const KernelParam* KernelMetadata::param_by_ordinal(
    std::uint32_t ordinal) const {
    for (const auto& p : params) {
        if (p.ordinal == ordinal) return &p;
    }
    return nullptr;
}

}  // namespace semu
