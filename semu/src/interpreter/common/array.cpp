#include "array_op.hpp"
#include "coverage.hpp"
#include "windows.hpp"
#include "../../memory/array_query.hpp"
#include "../../memory/module_storage.hpp"

#include <bit>

namespace semu {

namespace {

StatusOr<const ArrayView*> bound_array(const ArrayBindings* views, std::uint32_t handle) {
    using Binding = StatusOr<const ArrayView*>;
    if (!views || !views->contains(handle))
        return Binding::failure(Error(ErrorCode::kBadAddress,
            "no CUDA array binding for handle " + std::to_string(handle)));
    const auto& view = views->at(handle);
    // The debugger can also step a kernel without run_result's preflight.
    if (auto error = view.validation_error(); !error.empty())
        return Binding::failure(Error(ErrorCode::kBadAddress, std::move(error)));
    return Binding::success(&view);
}

bool independent_textures(const Kernel& kernel) {
    return kernel.globals && (kernel.globals->array_queries & array_query::kIndependent);
}

StatusOr<const ArrayView*> sampler_view(const Kernel& kernel, const ArrayBindings* views,
                                        const ArrayView& image, bool separate, std::uint32_t handle) {
    using Binding = StatusOr<const ArrayView*>;
    if (!separate) return Binding::success(nullptr);
    if (kernel.globals && kernel.globals->initialized_samplers.contains(handle))
        views = &kernel.globals->initialized_samplers;
    auto sampler = bound_array(views, handle);
    if (!sampler.ok()) return sampler;
    const auto& state = *sampler.value();
    if (!image.floating_result() && (state.filter == FilterMode::kLinear ||
                                     state.mip_filter == FilterMode::kLinear))
        return Binding::failure(Error(ErrorCode::kBadAddress,
            "linear filtering requires float or normalized channels"));
    return sampler;
}

}  // namespace

std::optional<Status> Interpreter::do_texture_call(WarpState& w, unsigned lane, std::string_view name,
                                                   const DecodedInstruction& inst, std::uint64_t pc,
                                                   std::optional<Fault>* fault) {
    array::GradientCall call;
    if (!call.decode(name) || call.independent != independent_textures(kernel_))
        return std::nullopt;
    if (mechanism_) {
        // The call is resolved per lane. R1 points to the outgoing
        // stack frame. Handle arguments occupy pairs, but the float3
        // arguments in R8 and R12 leave padding unconsumed.
        const auto handles = (call.independent ? 15u : 3u) << 4;
        const auto coords = (call.layered ? 15u : 7u) << 8;
        const auto inputs = (1u << 1) | handles | coords | (7u << 12);
        const auto outputs = (unsigned(call.predicate) << 4) | ((call.half ? 3u : 15u) << 5);
        if (auto hazard = mechanism_->external_gprs(w, 1u << lane, inputs, outputs)) {
            if (fault) *fault = std::move(hazard);
            return Status::failure(Error::internal("texture call argument or result hazard"));
        }
    }
    auto& t = w.threads[lane];
    auto binding = bound_array(options_.memory.arrays, t.gpr[4]);
    if (!binding.ok()) return binding.status();
    const auto& view = *binding.value();
    auto sampler = sampler_view(kernel_, options_.memory.arrays, view, call.independent, t.gpr[6]);
    if (!sampler.ok()) return sampler.status();
    const array::TextureView texture(view, sampler.value());
    const GlobalAccess access;
    auto backing = w.local_backing;
    if (mechanism_) {
        if (auto hazard = mechanism_->local_access(lane, backing)) {
            if (fault) *fault = std::move(hazard);
            return Status::failure(Error::internal("local base hazard"));
        }
    }

    // nvcc emits STL.128 [R1] for dPdy, and [R1+16] for optional offsets.
    // Access the caller's lane-local frame or its SETLMEMBASE backing.
    const window::LocalFrame frame(kernel_.meta);
    std::array<MemValue, 2> args{};
    for (unsigned i = 0; i < (call.offset ? 2u : 1u); ++i) {
        std::uint64_t addr = std::uint64_t{t.gpr[1]} + i * 16;
        if (addr < frame.lower || addr > kWindowBytes - 16 || addr % 16)
            return Status::failure(Error(ErrorCode::kBadAddress, "invalid texture call frame"));
        auto status = Status::success();
        if (backing) {
            status = window::local_transfer(*memory_, *backing, frame, lane, addr, {16}, true,
                                            args[i], access);
        } else {
            auto& local = w.local_for(lane);
            if (local.size() <= kWindowBytes) {
                const auto begin = kWindowBytes - local.size();
                if (addr < begin)
                    return Status::failure(Error(ErrorCode::kBadAddress, "texture frame not allocated"));
                addr -= begin;
            }
            status = MemoryService::lds(local, addr, 0, {16}, args[i]);
        }
        if (!status.ok()) return status;
        record_debug_access(w, lane, AddressSpace::kLocal, addr, 16, false, false);
    }

    array::Result result;
    auto status = call.execute(*memory_, access, texture, t, args[0], args[1], result);
    if (!status.ok()) return status;
    const unsigned mask = 1u << lane;
    const auto bytes = view.texel_bytes();
    constexpr auto space = AddressSpace::kGlobal;
    for (unsigned i = 0; i < result.count; ++i) {
        const auto addr = result.addresses[i];
        record_race_access(w, inst, pc, lane, space, addr, bytes, false, false, "",
                           race_scope(access.scope));
        record_l2_access(w, inst, pc, mask, "load", space, addr, bytes, lane);
        record_debug_access(w, lane, space, addr, bytes, false, false);
        if (options_.model.l1tex != L1TexMode::kOff) {
            std::vector<LaneByteRange> ranges(kLanesPerWarp);
            ranges[lane] = {addr, bytes, true};
            record_memory_event(w, inst, pc, mask, "load", bytes, space, false, ranges, mask);
        }
    }
    return Status::success();
}

Status Interpreter::do_array(WarpState& w, std::uint32_t mask, const DecodedInstruction& inst,
                             std::uint64_t pc, std::optional<Fault>* fault) {
    using enum isa::Mnemonic;
    Operands ops(inst, w, *memory_);
    if (!interpreter_handles(inst) || ops.value("tid8") || ops.value("uai"))
        return do_unsupported(w, inst, pc, mask, fault);

    const auto source = ops.find({"URc"});
    const auto handle = ops.u32(source, 0);
    auto binding = bound_array(options_.memory.arrays, handle);
    if (!binding.ok()) return binding.status();
    const auto& view = *binding.value();

    const auto m = inst.mnemonic;
    const bool image = m == kTEX || m == kTLD || m == kTLD4 || m == kTXD || m == kTXQ;
    array::Surface surf;
    array::Texture tex;
    if (!(image ? tex.decode(inst, ops) : surf.decode(inst, ops, view)))
        return do_unsupported(w, inst, pc, mask, fault);

    // In independent texture mode ptxas places the low halves of the
    // two PTX handles into an adjacent UR pair. TXQ only needs the image.
    // SM120 TLD has a single 32-bit URc in the ISA operand-size table.
    const bool separate = image && !tex.query && independent_textures(kernel_) &&
        !(m == kTLD && inst.architecture == Architecture::kSm120);
    const auto high = separate ? static_cast<std::uint32_t>(ops.u64(source, 0) >> 32) : 0;
    auto sampler = sampler_view(kernel_, options_.memory.arrays, view, separate, high);
    if (!sampler.ok()) return sampler.status();
    const array::TextureView texture(view, sampler.value());

    const bool write = !image && !surf.load;
    const std::string kind = surf.atomic ? "atomic" : write ? "store" : "load";
    const auto access = global_access(ops);
    const std::string scope = race_scope(access.scope);
    const std::string order = race_order(access.order, surf.atomic.has_value());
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
        auto st = image ? tex.execute(*memory_, access, texture, a, b, result)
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
