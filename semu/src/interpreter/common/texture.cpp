#include "array_op.hpp"

#include <algorithm>
#include <bit>
#include <cmath>

#include <semu/fp/fp.hpp>

namespace semu::array {
namespace {

float as_float(std::uint32_t bits) { return std::bit_cast<float>(bits); }
int as_signed(std::uint32_t bits) { return std::bit_cast<std::int32_t>(bits); }

using Derivatives = std::array<std::array<double, 3>, 2>;

double gradient_lod(const TextureView& texture, const Request& req, const Derivatives& gradients) {
    const auto& level = texture.image.levels.front();
    const unsigned scale[]{level.width, level.height, level.depth};
    const auto& p = req.coordinates;
    unsigned major = 0;
    if (req.cube) {
        // Differentiate the face projection 0.5*(p[i]/abs(p[major])+1).
        // Orientation signs cancel in the squared lengths. Follow the
        // same tie break as project_cube(), including at face edges.
        for (unsigned axis = 1; axis < 3; ++axis)
            if (std::abs(p[axis]) > std::abs(p[major])) major = axis;
        if (!p[major] || !std::isfinite(p[major])) return 0;
    }
    double rho2 = 0;
    for (const auto& gradient : gradients) {
        double norm = 0;
        for (unsigned axis = 0; axis < req.dimensions; ++axis) {
            double derivative = gradient[axis];
            if (req.cube) {
                if (axis == major) continue;
                derivative -= p[axis] / p[major] * gradient[major];
                derivative *= 0.5 * level.width / std::abs(p[major]);
            } else if (texture.normalized) {
                derivative *= scale[axis];
            }
            norm += derivative * derivative;
        }
        rho2 = std::max(rho2, norm);
    }
    return rho2 > 0 ? 0.5 * std::log2(rho2) : 0;
}

}  // namespace

// CUDA 13.1 and 13.4 lower 3D and cubemap gradients to external calls.
// The independent PTX variants pass the extra handle in R6:R7.
bool GradientCall::decode(std::string_view name) {
    constexpr std::string_view prefix = "__cuda_syscall_tex_grad_";
    if (!name.starts_with(prefix)) return false;
    name.remove_prefix(prefix.size());
    predicate = name.starts_with("pred_");
    if (predicate) name.remove_prefix(5);
    if (name.starts_with("3d_")) {
        name.remove_prefix(3);
    } else if (name.starts_with("cube_")) {
        cube = true;
        name.remove_prefix(5);
    } else if (name.starts_with("acube_")) {
        cube = layered = true;
        name.remove_prefix(6);
    } else {
        return false;
    }
    offset = !cube && name.ends_with("_offset");
    if (offset) name.remove_suffix(7);
    constexpr std::string_view suffix = "_texmode_independent";
    independent = name.ends_with(suffix);
    if (independent) name.remove_suffix(suffix.size());
    // The 3D _s32 and _f32 entries in both checked CUDA drivers
    // have identical code. Each consumes the same coordinate bits.
    if (!name.ends_with("_f32") && (cube || !name.ends_with("_s32"))) return false;
    name.remove_suffix(4);
    half = name == "v4_f16";
    return half || name == "v4_f32" || name == "v4_u32" || name == "v4_s32";
}

Status GradientCall::execute(MemoryService& memory, const GlobalAccess& access, const TextureView& texture,
                             ThreadState& t, const MemValue& dy, const MemValue& delta,
                             Result& result) const {
    Request req;
    req.cube = cube;
    req.dimensions = 3;
    if (layered) req.layer = t.gpr[8];
    Derivatives gradients{};
    for (unsigned i = 0; i < 3; ++i) {
        req.coordinates[i] = as_float(t.gpr[8 + layered + i]);
        gradients[0][i] = as_float(t.gpr[12 + i]);
        gradients[1][i] = as_float(dy[i]);
        if (offset) {
            const int d = as_signed(delta[i]);
            if (d < -8 || d > 7)
                return Status::failure(Error(ErrorCode::kBadAddress, "invalid texture offset"));
            req.offset[i] = d;
        }
    }
    req.lod = gradient_lod(texture, req, gradients);
    auto status = sample(memory, access, texture, req, result);
    if (!status.ok()) return status;
    // Predicate calls return success in R4. The four channels start at
    // R5 in both forms. PTX v2.f16x2 returns two packed words, R5:R6.
    if (predicate) t.gpr[4] = result.resident;
    if (half) {
        for (unsigned i = 0; i < 2; ++i) {
            const auto lo = fp::f32_to_f16(result.value[i * 2], fp::Rnd::kRn, false);
            const auto hi = fp::f32_to_f16(result.value[i * 2 + 1], fp::Rnd::kRn, false);
            t.gpr[5 + i] = lo | (std::uint32_t{hi} << 16);
        }
    } else {
        for (unsigned i = 0; i < 4; ++i) t.gpr[5 + i] = result.value[i];
    }
    return Status::success();
}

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
        // TLD uses Hopper LODLC_LL_LZ {LZ=1, LL=3}, Blackwell
        // {LZ=0, LL=1}. CUDA tex.level.*.s32 adds .CL to .LL.
        if (inst.architecture == Architecture::kSm90) {
            if (lod != 1 && lod != 3) return false;
            lod >>= 1;
        }
        if (lod > 1 || (geometry & 3) == 3) return false;
    } else if (lod > 3) return false;
    if (gradient && (geometry & 3) >= 2) return false;
    return geometry < 8 && geometry != 6 && rounding <= 2 && offset <= 1 &&
           (!ops.value("cl") || (integer && lod == 1)) &&
           !ops.value("ms") && !ops.value("lc") && !ops.value("dc");
}

Status Texture::execute(MemoryService& memory, const GlobalAccess& access,
                        const TextureView& texture, const MemValue& a, const MemValue& b,
                        Result& out) const {
    if (query) {
        const auto& view = texture.image;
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
    // TXD packs the layer below AOFFI in the word after its coordinates.
    // TEX/TLD put the layer before them, with offsets in the B group.
    const unsigned first = gradient ? 0 : layered;
    if (layered) req.layer = a[gradient ? req.dimensions : 0] & 0xffff;
    for (unsigned i = 0; i < req.dimensions; ++i) {
        const auto x = a[first + i];
        req.coordinates[i] = integer ? static_cast<double>(as_signed(x)) : as_float(x);
    }
    const bool level = integer ? lod != 0 : lod >= 2;
    if (level) req.lod = integer ? static_cast<double>(as_signed(b[0])) : as_float(b[0]);
    if (gradient) {
        // TXD.2D uses {dx.x, dy.x, dx.y, dy.y} (see cuda_arrays.cu).
        Derivatives gradients{};
        for (unsigned i = 0; i < req.dimensions; ++i)
            for (unsigned j = 0; j < 2; ++j) gradients[j][i] = as_float(b[2 * i + j]);
        req.lod = gradient_lod(texture, req, gradients);
    }
    if (offset) {
        const auto packed = gradient ? a[req.dimensions] >> 16 : b[level];
        // TLD4 packs signed six-bit values one per byte. For dynamic
        // offsets ptxas inserts dy << 8 under mask 0x3f00 into dx.
        // The other CUDA forms use four-bit fields without padding.
        const unsigned stride = gather >= 0 ? 8 : 4;
        const unsigned sign = gather >= 0 ? 32 : 8;
        for (unsigned i = 0; i < req.dimensions; ++i) {
            const auto field = (packed >> (stride * i)) & (2 * sign - 1);
            req.offset[i] = static_cast<int>(field ^ sign) - static_cast<int>(sign);
        }
    }
    return sample(memory, access, texture, req, out);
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
