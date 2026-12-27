// Warp operand handling for MUFU and the FCHK division guard.
#include "sfu.hpp"
#include "../../fp/mufu.hpp"

#include <bit>

namespace semu {
namespace {

using U32 = std::uint32_t;

bool unsafe_division(U32 a, U32 b) {
    // The hardware compares biased exponents. A GB202 sweep with six
    // mantissa pairs per boundary confirms both inclusive thresholds.
    const int ea = (a >> 23) & 255;
    const int eb = (b >> 23) & 255;
    return ea < 25 || ea == 255 || eb < 2 || eb > 251 ||
           ea - eb <= -125 || ea - eb >= 127;
}

}  // namespace

Status execute_sfu(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                   MemoryService& memory) {
    Operands ops(inst, w, memory);
    if (auto st = ops.resolve(); !st.ok()) return st;
    const auto src = ops.find({"Rb", "URb", "Sb"});
    if (inst.mnemonic == isa::Mnemonic::kFCHK) {
        auto a = ops.find({"Ra"});
        auto p = ops.find({"Pu"});
        for (auto bits = mask; bits; bits &= bits - 1) {
            const unsigned lane = std::countr_zero(bits);
            ops.write_pred(p, lane, unsafe_division(ops.u32(a, lane), ops.u32(src, lane)));
        }
        return Status::success();
    }
    const auto dst = ops.find({"Rd"});
    const auto op = static_cast<fp::MufuOp>(ops.value("mufuop"));
    const auto format = static_cast<fp::MufuFormat>(ops.value("fmt"));
    const bool narrow = format != fp::MufuFormat::F32;
    const auto shift = ops.value("extract") ? 16 : 0;
    if (op > fp::MufuOp::Tanh || format > fp::MufuFormat::BF16 ||
        (narrow && (op == fp::MufuOp::Reciprocal64H || op == fp::MufuOp::Rsqrt64H)))
        return Status::failure(Error::invalid_argument("reserved MUFU operation"));
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        U32 arg;
        if (narrow) {
            arg = (ops.u32(src, lane) >> shift) & 0xffffu;
            if (src && (src->flags & 2)) arg &= 0x7fffu;
            if (Operands::negate(src)) arg ^= 0x8000u;
        } else {
            arg = ops.f32(src, lane);
        }
        ops.write(dst, lane, fp::mufu(op, arg, format));
    }
    return Status::success();
}

}  // namespace semu
