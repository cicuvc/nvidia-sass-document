#include "array_op.hpp"
#include "coverage.hpp"

#include <bit>

namespace semu {

Status Interpreter::do_array(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                             std::uint64_t pc, std::optional<Fault>* fault) {
    using enum isa::Mnemonic;
    Operands ops(inst, w, *memory_);
    if (!interpreter_handles(inst) || ops.value("tid8") || ops.value("uai"))
        return do_unsupported(w, inst, pc, mask, fault);

    const auto handle = ops.u32(ops.find({"URc"}), 0);
    const auto* views = options_.memory.arrays;
    if (!views || !views->contains(handle))
        return Status::failure(Error(ErrorCode::kBadAddress,
            "no CUDA array binding for handle " + std::to_string(handle)));
    const auto& view = views->at(handle);
    // The debugger can also step a kernel without run_result's preflight.
    if (auto error = view.validation_error(); !error.empty())
        return Status::failure(Error(ErrorCode::kBadAddress, std::move(error)));

    const auto m = inst.mnemonic;
    const bool image = m == kTEX || m == kTLD || m == kTLD4 || m == kTXD || m == kTXQ;
    array::Surface surf;
    array::Texture tex;
    if (!(image ? tex.decode(inst, ops) : surf.decode(inst, ops, view)))
        return do_unsupported(w, inst, pc, mask, fault);

    const bool write = !image && !surf.load;
    const std::string kind = surf.atomic ? "atomic" : write ? "store" : "load";
    const auto access = global_access(ops);
    constexpr const char* scopes[]{"nosco", "cta", "sm", "vc", "gpu", "sys"};
    const auto scope = scopes[static_cast<unsigned>(access.scope)];
    const auto order = access.order == AccessOrder::kStrong ? "acq_rel" : "relaxed";
    const auto ra = ops.find({"Ra"});
    const auto rb = ops.find({"Rb"});
    const auto rd = ops.find({"Rd"});
    const auto pu = ops.find({"Pu"});
    const unsigned bytes = image ? view.texel_bytes() : static_cast<unsigned>(surf.width.bytes);
    const unsigned words = surf.formatted ? std::popcount(surf.mask) : (bytes + 3) / 4;
    constexpr auto space = AddressSpace::kGlobal;
    // The event ABI describes one contiguous range per lane. Emit a
    // separate event for each tap of a filtered sample.
    std::vector<std::vector<LaneByteRange>> ranges;
    std::array<std::uint32_t, 16> committed{};
    for (auto bits = mask; bits; bits &= bits - 1) {
        const unsigned lane = std::countr_zero(bits);
        const auto a = read_words(w, lane, ra, 4);
        const auto b = read_words(w, lane, rb, image ? 4 : words);
        array::Result result;
        auto st = image ? tex.execute(*memory_, access, view, a, b, result)
                        : surf.execute(*memory_, access, view, a, b, result);
        if (!st.ok()) return st;
        if (image) {
            tex.write(ops, lane, view, result.value);
        } else if (surf.load || surf.atomic) {
            for (unsigned i = 0; i < words; ++i) ops.write(rd, lane, result.value[i], i);
        }
        // nvcc lowers isResident to SEL Rd, RZ, 1, Pu on all three
        // targets. The SASS result bit flags non-residency.
        ops.write_pred(pu, lane, !result.resident);
        for (unsigned i = 0; i < result.count; ++i) {
            const auto addr = result.addresses[i];
            record_race_access(w, inst, pc, lane, space, addr, bytes, write,
                               surf.atomic.has_value(), order, scope);
            record_l2_access(w, inst, pc, mask, kind, space, addr, bytes, lane);
            record_debug_access(w, lane, space, addr, bytes, write, surf.atomic.has_value());
            if (options_.model.l1tex == L1TexMode::kOff) continue;
            if (ranges.size() <= i) ranges.emplace_back(kLanesPerWarp);
            ranges[i][lane] = {addr, bytes, true};
            committed[i] |= 1u << lane;
        }
    }
    for (unsigned i = 0; i < ranges.size(); ++i)
        record_memory_event(w, inst, pc, mask, kind, bytes, space, write, ranges[i], committed[i]);
    return Status::success();
}

}  // namespace semu
