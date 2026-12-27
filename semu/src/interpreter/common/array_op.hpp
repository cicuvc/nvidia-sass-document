#pragma once

#include "access.hpp"
#include "array_sampler.hpp"

#include <string_view>

namespace semu::array {

// Per-issue SASS operands. Each lane snapshots all sources before writing
// its packed destinations (TEX and SULD routinely reuse Ra as Rd).
struct Texture {
    unsigned geometry{}, mask{}, rounding{}, lod{}, offset{};
    int gather = -1;
    bool integer{}, gradient{}, query{};

    bool decode(const DecodedInstruction& inst, const Operands& ops);
    Status execute(MemoryService& memory, const GlobalAccess& access,
                   const TextureView& texture, const MemValue& a, const MemValue& b,
                   Result& out) const;
    void write(Operands& ops, unsigned lane, const ArrayView& view, const MemValue& value) const;
};

struct GradientCall {
    bool cube{}, layered{}, offset{}, half{}, predicate{}, independent{};

    bool decode(std::string_view name);
    Status execute(MemoryService& memory, const GlobalAccess& access, const TextureView& texture,
                   ThreadState& t, const MemValue& dy, const MemValue& delta,
                   Result& result) const;
};

struct Surface {
    unsigned dim{}, clamp{}, mask{};
    MemWidthInfo width{};
    std::optional<AtomicOperation> atomic;
    bool load{}, formatted{}, byte_addressed{};

    bool decode(const DecodedInstruction& inst, const Operands& ops, const ArrayView& view);
    Status execute(MemoryService& memory, const GlobalAccess& access,
                   const ArrayView& view, const MemValue& coords, const MemValue& data,
                   Result& out) const;
};

}  // namespace semu::array
