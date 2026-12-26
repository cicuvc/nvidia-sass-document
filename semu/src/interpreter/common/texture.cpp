#include "array_op.hpp"

#include <algorithm>
#include <bit>
#include <cmath>

#include <semu/fp/fp.hpp>

namespace semu::array {
namespace {

float as_float(std::uint32_t bits) { return std::bit_cast<float>(bits); }
int as_signed(std::uint32_t bits) { return std::bit_cast<std::int32_t>(bits); }

// TXD.2D uses {dx.x, dy.x, dx.y, dy.y} (see cuda_arrays.cu).
double gradient_lod(const ArrayView& view, const MemValue& b, unsigned dimensions) {
    const auto& level = view.levels.front();
    const unsigned scale[]{level.width, level.height};
    double norm[2]{};
    for (unsigned axis = 0; axis < dimensions; ++axis) {
        for (unsigned dir = 0; dir < 2; ++dir) {
            double derivative = as_float(b[2 * axis + dir]);
            if (view.normalized_coordinates) derivative *= scale[axis];
            norm[dir] += derivative * derivative;
        }
    }
    const double rho2 = std::max(norm[0], norm[1]);
    return rho2 > 0 ? 0.5 * std::log2(rho2) : 0;
}

}  // namespace

bool Texture::decode(const DecodedInstruction& inst, const Operands& ops) {
    using enum isa::Mnemonic;
    mask = ops.value("wmsk");
    if (!mask || mask > 15) return false;
    query = inst.mnemonic == kTXQ;
    if (query) return ops.value("query") == 0;
    integer = inst.mnemonic == kTLD;
    gradient = inst.mnemonic == kTXD;
    geometry = ops.value("paramA");
    rounding = ops.value("rm16", ops.value("f16rm"));
    offset = ops.value("aoffi", ops.value("toff"));
    lod = ops.value("lodlc");
    if (inst.mnemonic == kTLD4) {
        gather = ops.value("comp");
        if ((geometry & 3) != 1 && (geometry & 3) != 3) return false;
    }
    if (integer) {
        if (lod > 1 || (geometry & 3) == 3) return false;
        // Hopper encodes .LZ as 1. Both Blackwell ISAs use 0.
        if (inst.architecture == Architecture::kSm90) lod ^= 1;
    } else if (lod > 3) return false;
    if (gradient && ((geometry & 3) >= 2 || offset)) return false;
    return geometry < 8 && geometry != 6 && rounding <= 2 && offset <= 1 &&
           !ops.value("ms") && !ops.value("cl") && !ops.value("lc") && !ops.value("dc");
}

Status Texture::execute(MemoryService& memory, const GlobalAccess& access,
                        const ArrayView& view, const MemValue& a, const MemValue& b,
                        Result& out) const {
    if (query) {
        if (a[0] < view.levels.size()) {
            const auto& level = view.levels[a[0]];
            out.value = {level.width, level.height, level.depth, view.layers};
        }
        return Status::success();
    }
    Request req;
    req.cube = (geometry & 3) == 3;
    req.dimensions = req.cube ? 3 : (geometry & 3) + 1;
    req.integer = integer;
    req.gather = gather;
    const unsigned layered = geometry >> 2;
    if (layered) req.layer = a[0] & 0xffff;
    for (unsigned i = 0; i < req.dimensions; ++i) {
        const auto x = a[layered + i];
        req.coordinates[i] = integer ? static_cast<double>(as_signed(x)) : as_float(x);
    }
    const bool level = integer ? lod != 0 : lod >= 2;
    if (level) req.lod = integer ? static_cast<double>(as_signed(b[0])) : as_float(b[0]);
    if (gradient) req.lod = gradient_lod(view, b, req.dimensions);
    if (offset) {
        const auto packed = b[level];
        for (unsigned i = 0; i < req.dimensions; ++i)
            req.offset[i] = static_cast<int>(((packed >> (4 * i)) & 15) ^ 8) - 8;
    }
    return sample(memory, access, view, req, out);
}

void Texture::write(Operands& ops, unsigned lane, const ArrayView& view,
                    const MemValue& value) const {
    const auto rd = ops.find({"Rd"});
    const auto rd2 = ops.find({"Rd2"});
    unsigned n = 0;
    MemValue words{};
    for (unsigned i = 0; i < value.size(); ++i) {
        if (!(mask & (1u << i))) continue;
        if (rounding) {
            const auto f = rounding == 1 ? fp::Rnd::kRn : fp::Rnd::kRz;
            const auto half = view.floating_result() ? fp::f32_to_f16(value[i], f, false)
                                                     : value[i] & 0xffff;
            words[n / 2] |= half << (16 * (n % 2));
        } else {
            words[n] = value[i];
        }
        ++n;
    }
    if (rounding) n = (n + 1) / 2;
    // IDEST_SIZE and IDEST2_SIZE both shrink in packed modes. Rd2
    // remains an independent register, even when there are only two words.
    const unsigned span = rounding ? 1 : 2;
    for (unsigned i = 0; i < n; ++i)
        ops.write(i < span ? rd : rd2, lane, words[i], i % span);
}

}  // namespace semu::array
