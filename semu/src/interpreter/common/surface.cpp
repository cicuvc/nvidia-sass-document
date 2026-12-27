#include "array_op.hpp"

#include <algorithm>
#include <bit>

namespace semu::array {
namespace {

std::optional<AtomicOperation> surface_op(const Operands& ops, const ArrayView& view,
                                          MemWidthInfo& width) {
    const auto sz = ops.value("sz");
    const auto op = ops.value("op");
    width = {(sz == 2 || sz == 5 || sz == 7) ? 8u : 4u};
    // CAS uses a separate variant. Its replacement operand layout is not
    // exposed by CUDA sured and has no hardware evidence yet.
    if (ops.modifier_type("op") == "CAS") return std::nullopt;
    if (sz == 3 || sz == 4) {
        if (op > 2) return std::nullopt;
        return AtomicOperation{static_cast<AtomicOp>(op),
                               sz == 3 ? AtomicFormat::kF32 : AtomicFormat::kF16, sz == 3};
    }
    const bool signed_op = sz == 1 || sz == 5 || (sz >= 6 && view.kind == ChannelKind::kSint);
    return integer_atomic(op, signed_op, sz == 0);
}

std::int64_t signed_coord(std::uint32_t x) {
    return std::bit_cast<std::int32_t>(x);
}

}  // namespace

bool Surface::decode(const DecodedInstruction& inst, const Operands& ops, const ArrayView& view) {
    using enum isa::Mnemonic;
    dim = ops.value("dim");
    clamp = ops.value("clamp");
    load = inst.mnemonic == kSULD;
    byte_addressed = ops.value("ba") != 0;
    formatted = ops.has("p");
    if (dim > 5 || clamp > 2) return false;
    if (inst.mnemonic == kSURED || inst.mnemonic == kSUATOM) {
        atomic = surface_op(ops, view, width);
        if (!atomic) return false;
    } else if (formatted) {
        mask = ops.value("rgba");
        if (mask != 1 && mask != 3 && mask != 15) return false;
        width = {view.texel_bytes()};
    } else {
        width = mem_width_info(ops.value("sz"));
    }
    return width.valid;
}

Status Surface::execute(MemoryService& memory, const GlobalAccess& access,
                        const ArrayView& view, const MemValue& coords,
                        const MemValue& data, Result& out) const {
    const auto& level = view.levels.front();
    const auto texel = view.texel_bytes();
    const auto bytes = width.bytes;
    const auto row_bytes = std::uint64_t(level.width) * texel;
    const auto scale = byte_addressed ? 1u : atomic ? bytes : texel;
    std::int64_t x = signed_coord(coords[0]) * static_cast<std::int64_t>(scale);
    std::int64_t y = dim >= 3 ? signed_coord(coords[1]) : 0;
    std::int64_t z = dim == 5 ? signed_coord(coords[2]) : 0;
    // SASS places the array index after x/y. PTX places it first.
    auto layer = dim == 2 ? coords[1] : dim == 4 ? coords[2] : 0u;
    if (x < 0 || std::uint64_t(x) + bytes > row_bytes || y < 0 || y >= level.height ||
        z < 0 || z >= level.depth || layer >= view.layers) {
        if (!clamp) return Status::success();  // IGN reads zero or drops a write
        if (clamp == 2 || row_bytes < bytes)
            return Status::failure(Error(ErrorCode::kOob, "surface coordinate out of bounds"));
        x = std::clamp<std::int64_t>(x, 0, (row_bytes / bytes - 1) * bytes);
        y = std::clamp<std::int64_t>(y, 0, level.height - 1);
        z = std::clamp<std::int64_t>(z, 0, level.depth - 1);
        layer = std::min(layer, view.layers - 1);
    }
    const auto slice = std::uint64_t(layer) * level.depth + z;
    for (auto i = std::uint64_t(x) / texel; i <= (x + bytes - 1) / texel; ++i) {
        if (!resident(level, i, y, slice)) {
            out.resident = false;
            return Status::success();
        }
    }
    const auto addr = level.base + slice * level.slice_bytes(texel) + y * level.row_bytes(texel) + x;
    out.addresses[out.count++] = addr;
    if (atomic)
        return memory.atomic_global(addr, bytes, *atomic, data, out.value, nullptr, access);
    if (load) {
        auto status = memory.load_global(addr, width, out.value, access);
        if (formatted && status.ok()) out.value = unpack(view, out.value);
        return status;
    }
    return memory.store_global(addr, width, formatted ? pack(view, data) : data, access);
}

}  // namespace semu::array
