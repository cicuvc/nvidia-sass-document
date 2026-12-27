// Collective shared-memory and register matrix instructions.
#include "matrix.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cstring>

#include <semu/exec/mechanism.hpp>

namespace semu {
namespace {

using enum isa::Mnemonic;

// Expand one full 16-byte shared line into a non-transposed tile.
// memcpy keeps the source independent of host alignment and aliasing.
template<class Element>
void expand_line(const std::uint8_t* bytes, std::uint32_t* out) {
    std::array<Element, 16 / sizeof(Element)> values;
    std::memcpy(values.data(), bytes, 16);
    std::copy(values.begin(), values.end(), out);
}

// Read a packed 2/4/6/8/16-bit value. Six-bit inputs can span two bytes.
std::uint32_t packed(const std::uint8_t* row, unsigned index, unsigned bits,
                     unsigned output_bits, bool sign) {
    const unsigned pos = index * bits;
    std::uint32_t word = row[pos / 8];
    if (pos % 8 + bits > 8) word |= std::uint32_t{row[pos / 8 + 1]} << 8;
    const auto x = (word >> (pos % 8)) & ((1u << bits) - 1);
    const auto sign_bit = sign ? 1u << (bits - 1) : 0;
    return ((x ^ sign_bit) - sign_bit) & ((1u << output_bits) - 1);
}

}  // namespace

MatrixState& MatrixExecutor::state() {
    if (!cta.matrix) cta.matrix = std::make_shared<MatrixState>();
    return *cta.matrix;
}

Status MatrixExecutor::fail(FaultKind kind, const std::string& why) {
    if (fault) {
        *fault = Fault(kind, std::string(isa::mnemonic_name(inst.mnemonic)) + " " + why)
            .set_warp(warp.warp_id).set_pc(pc).set_active_mask(mask)
            .set_instruction(inst.word);
    }
    return Status::failure(Error::internal("matrix instruction fault"));
}

Status MatrixExecutor::shared_check(unsigned lane, std::uint32_t address,
                                    unsigned width, bool store) {
    const auto limit = warp.shared_limit(cta.shared.size());
    if (address > limit || width > limit - address)
        return fail(FaultKind::kIllegalMemoryAccess,
                    "shared address out of range at byte " + std::to_string(address));
    if (sim.mechanism_) {
        if (auto hazard = sim.mechanism_->shared_access(cta, lane, address, width, store)) {
            if (fault) *fault = std::move(hazard);
            return Status::failure(Error::internal("asynchronous copy hazard"));
        }
    }
    return Status::success();
}

void MatrixExecutor::shared_commit(unsigned lane, std::uint32_t address,
                                   unsigned width, bool store) {
    sim.record_race_access(issuer, inst, pc, lane, AddressSpace::kShared,
                           address, width, store, false, "", "", &cta);
    sim.record_debug_access(issuer, lane, AddressSpace::kShared,
                            address, width, store, false);
}

Status MatrixExecutor::load_tile(MatrixTile& tile, const tensor::SharedLayout& layout,
                                 unsigned mn, unsigned count, unsigned bits,
                                 bool transpose, unsigned stored_bits) {
    if (!layout.valid())
        return fail(FaultKind::kIllegalState, "invalid shared matrix swizzle");
    const auto rows = transpose ? count : mn;
    const auto cols = transpose ? mn : count;
    if (!stored_bits) stored_bits = bits;
    const unsigned per_line = 128 / bits;
    tile.resize(mn, count);
    for (unsigned row = 0; row < rows; ++row) {
        for (unsigned start = 0; start < cols; start += per_line) {
            const auto address = layout.address(row, start * bits / 8, transpose);
            const unsigned lane = row % 32;
            auto st = shared_check(lane, address, 16, false);
            if (st.failed()) return st;
            const auto* bytes = cta.shared.data() + address;
            const bool contiguous = !transpose && stored_bits == bits &&
                                    per_line <= cols - start;
            if (contiguous && bits == 16 && std::endian::native == std::endian::little) {
                expand_line<std::uint16_t>(bytes, &tile(row, start));
            } else if (contiguous && bits == 8) {
                expand_line<std::uint8_t>(bytes, &tile(row, start));
            } else if (contiguous && bits == 32) {
                std::memcpy(&tile(row, start), bytes, 16);
            } else {
                for (unsigned i = 0; i < per_line && start + i < cols; ++i) {
                    const auto col = start + i;
                    std::uint32_t data;
                    if (stored_bits == 32)
                        std::memcpy(&data, bytes + 4 * i, sizeof(data));
                    else {
                        data = packed(bytes, i, stored_bits, bits, false);
                        if (stored_bits == 4 && bits == 8) data <<= 2;
                    }
                    if (transpose)
                        tile(col, row) = data;
                    else
                        tile(row, col) = data;
                }
            }
            shared_commit(lane, address, 16, false);
            if (sim.mechanism_) sim.mechanism_->stage_matrix_source(cta, address, row, start);
        }
    }
    return Status::success();
}

Status MatrixExecutor::move_matrix() {
    const auto ra = ops.find({"Ra"}), rd = ops.find({"Rd"});
    const unsigned mode = ops.value("mode"), sz = ops.value("sz");
    std::array<std::uint32_t, 32> source{};
    for (unsigned lane = 0; lane < 32; ++lane) source[lane] = ops.u32(ra, lane);
    for (unsigned lane = 0; lane < 32; ++lane) {
        if (!(mask & (1u << lane))) continue;
        if (mode == 0) {
            // Transpose an 8x8 matrix distributed as two b16 per lane.
            const unsigned origin = lane % 4 * 8 + lane / 8;
            const unsigned shift = lane / 4 % 2 * 16;
            const auto lo = (source[origin] >> shift) & 0xffff;
            const auto hi = source[origin + 4] >> shift;
            ops.write(rd, lane, lo | (hi << 16));
        } else {
            const unsigned bits = mode == 1 ? 4 : 2;
            for (unsigned g = 0; g < 2; ++g) {
                const auto origin = lane / 4 * 4 + lane % 4 / 2 + 2 * g;
                const auto half = source[origin] >> (16 * (lane & 1));
                std::uint32_t result = 0;
                for (unsigned i = 0; i < 16 / bits; ++i) {
                    const auto x = (half >> (i * bits)) & ((1u << bits) - 1);
                    const auto sign_bit = (sz % 2) ? 0u : 1u << (bits - 1);
                    const auto extended = ((x ^ sign_bit) - sign_bit) & ((1u << (2 * bits)) - 1);
                    result |= extended << (2 * bits * i);
                }
                ops.write(rd, lane, result, g);
            }
        }
    }
    return Status::success();
}

Status MatrixExecutor::shared_matrix() {
    const bool store = inst.mnemonic == kSTSM;
    const unsigned mode = ops.value("mode"), sz = ops.value("sz");
    const bool transpose_bytes = store ? mode == 2 : mode == 4;
    const bool valid = mode <= 1 ? sz == 0 : store ? (mode == 2 && sz == 1)
                         : mode == 2 ? (sz == 1 || sz == 2 || sz == 5 || sz == 6)
                         : mode == 3 ? (sz == 3 || sz == 4)
                         : mode == 4 && sz >= 5 && sz <= 7;
    if (!valid) return fail(FaultKind::kIllegalState, "invalid matrix element width");
    const unsigned num = 1u << ops.value("num");
    const unsigned height = !store && transpose_bytes ? 16 : 8;
    const unsigned address_count = num * height;
    if (mask != 0xffffffffu || address_count > 32)
        return fail(FaultKind::kIllegalState, "invalid matrix shape or partial warp");
    const auto ra = ops.find({"Ra"});
    const auto add = ops.u32(ops.find({"Ra_URb", "Ra_URc"}), 0);
    const auto bias = add + static_cast<unsigned>(ops.value("Ra_offset"));
    const unsigned width = !store && sz >= 1 && sz <= 4 ? 8 : 16;
    std::array<std::uint32_t, 32> address{};
    for (unsigned lane = 0; lane < address_count; ++lane) {
        auto start = ops.u32(ra, lane) + bias;
        // PTX ldmatrix and stmatrix use shared::cta. A local pointer
        // can retain the rank byte in a multi-CTA cluster. Strip it after
        // checking ownership so a remote address cannot alias this CTA.
        if (start >> 24) {
            const auto target = sim.resolve_shared_target(warp, start, fault);
            if (!target)
                return Status::failure(Error::internal("invalid shared matrix address"));
            if (&sim.ctas_[target->cta_local_idx] != &cta)
                return fail(FaultKind::kIllegalMemoryAccess, "matrix row belongs to another CTA");
            start = target->offset;
        }
        if (start % width)
            return fail(FaultKind::kAlignmentFault, "misaligned shared matrix row");
        auto st = shared_check(lane, start, width, store);
        if (st.failed()) return st;
        address[lane] = start;
    }

    const auto rd = ops.find({"Rd"});
    const unsigned rb = ops.value("Rb");
    for (unsigned g = 0; g < num; ++g) {
        for (unsigned lane = 0; lane < 32; ++lane) {
            const unsigned q = lane / 4, p = lane % 4;
            if (store) {
                const auto word = gpr(warp, lane, rb + g);
                if (transpose_bytes) {
                    // PTX stmatrix.m16n8.trans.b8: the upper two bytes of
                    // a register cover the same columns eight rows down.
                    for (unsigned i = 0; i < 4; ++i) {
                        const auto row = p * 2 + i % 2;
                        const auto col = q + (i / 2) * 8;
                        cta.shared[address[8 * g + row] + col] =
                            static_cast<std::uint8_t>(word >> (8 * i));
                    }
                } else {
                    for (unsigned i = 0; i < 2; ++i) {
                        const auto row = mode ? p * 2 + i : q;
                        const auto col = mode ? q : p * 2 + i;
                        auto* out = cta.shared.data() + address[8 * g + row] + col * 2;
                        out[0] = static_cast<std::uint8_t>(word >> (16 * i));
                        out[1] = static_cast<std::uint8_t>(word >> (16 * i + 8));
                    }
                }
                continue;
            }
            constexpr unsigned in_bits[] = {16, 4, 4, 2, 2, 4, 6, 8};
            const unsigned bits = in_bits[sz];
            const unsigned dest = mode < 2 ? 16 : mode == 3 ? 4 : 8;
            for (unsigned h = 0; h < height / 8; ++h) {
                std::uint32_t result = 0;
                for (unsigned i = 0; i < 32 / dest; ++i) {
                    const auto x = p * (32 / dest) + i;
                    const bool transpose = mode == 1 || transpose_bytes;
                    const unsigned row = transpose ? x : q;
                    const unsigned col = transpose ? q + 8 * h : x;
                    const auto* in = cta.shared.data() + address[height * g + row];
                    const auto value = packed(in, col, bits, dest, sz == 2 || sz == 4);
                    // GB202 U4x16P64TO8 unpacks each nibble into bits 3:0.
                    // The byte alignment of a QMMA E2M1 operand is separate.
                    result |= value << (i * dest);
                }
                ops.write(rd, lane, result, g * (height / 8) + h);
            }
        }
    }
    std::vector<LaneByteRange> lanes(32);
    for (unsigned lane = 0; lane < address_count; ++lane) {
        shared_commit(lane, address[lane], width, store);
        lanes[lane] = {address[lane], width, true};
    }
    sim.record_memory_event(warp, inst, pc, mask, store ? "store" : "load",
                            width, AddressSpace::kShared, store, lanes,
                            0xffffffffu >> (32 - address_count));
    return Status::success();
}

Status Interpreter::do_matrix(WarpState& w, std::uint32_t mask,
                              const DecodedInstruction& inst, std::uint64_t pc,
                              std::optional<Fault>* fault) {
    MatrixExecutor exec(*this, w, mask, inst, pc, fault);
    switch (inst.mnemonic) {
        case kLDSM:
        case kSTSM: return exec.shared_matrix();
        case kMOVM: return exec.move_matrix();
        case kUTCHMMA:
        case kUTCIMMA:
        case kUTCQMMA:
        case kUTCMXQMMA:
        case kUTCOMMA: return exec.umma();
        case kLDTM:
        case kSTTM: return exec.tmem_transfer();
        case kUTCLDSWS:
        case kUTCSTSWS:
        case kUTCATOMSWS: return exec.tmem_allocate();
        case kUTCBAR: return exec.tmem_commit();
        case kUTCCP:
        case kUTCSHIFT: return exec.tmem_copy_or_shift();
        case kWARPGROUP:
        case kWARPGROUPSET:
        case kHGMMA:
        case kIGMMA:
        case kBGMMA:
        case kQGMMA: return exec.warpgroup();
        case kIMMA:
        case kDMMA:
        case kBMMA:
        case kHMMA:
        case kQMMA:
        case kMXQMMA:
        case kOMMA: return exec.warp_mma();
        default: return do_unsupported(w, inst, pc, mask, fault);
    }
}

}  // namespace semu
