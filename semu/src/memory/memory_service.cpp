// MemoryService — Phase 6 memory model (functional step 1).
//
// Functional semantics only: loads/stores/atomics resolve addresses, enforce
// width/alignment/bounds/space via the allocator, and convert errors into
// structured Faults.  Address arithmetic is CHECKED (a signed displacement or
// base+addr+offset never wraps silently), per-width natural alignment is
// enforced, and every access is bounds-validated with `off <= size &&
// len <= size - off`.  Memory is synchronous (op completes on issue), so a
// correct program's wait/DEPBAR observes all data; control-word dependencies
// are recorded for diagnostics but stale values from missing waits are not
// reproduced (per SIM_PLAN).

#include "values.hpp"
#include "module_storage.hpp"
#include "parameter_image.hpp"

#include <algorithm>
#include <cstring>
#include <mutex>

namespace semu {

namespace {

// Checked `base + signed offset` (High-1): never wraps.  Returns false on
// overflow/underflow.
bool checked_add(std::uint64_t base, std::int64_t offset,
                 std::uint64_t* out) {
    if (offset >= 0) {
        const std::uint64_t d = static_cast<std::uint64_t>(offset);
        if (base > UINT64_MAX - d) return false;
        *out = base + d;
    } else {
        const std::uint64_t mag =
            static_cast<std::uint64_t>(-(offset + 1)) + 1;
        if (base < mag) return false;
        *out = base - mag;
    }
    return true;
}

// Natural alignment for a byte width (1/2/4/8/16).
std::uint64_t natural_alignment(std::uint64_t bytes) {
    if (bytes >= 16) return 16;
    if (bytes >= 8) return 8;
    if (bytes >= 4) return 4;
    if (bytes >= 2) return 2;
    return 1;
}

// True when `addr` is aligned to the width's natural alignment.
bool width_aligned(std::uint64_t addr, std::uint64_t bytes) {
    return (addr % natural_alignment(bytes)) == 0;
}

}  // namespace

MemWidthInfo mem_width_info(std::uint64_t sz_slot) {
    // SZ_U8_S8_U16_S16_32_64_128: 0..6 as in sm120.json.  Values >= 7 are
    // reserved/invalid and are rejected (Medium fix) rather than silently
    // decoded as 4 bytes.
    switch (sz_slot) {
        case 0: return {1, false, true};
        case 1: return {1, true, true};
        case 2: return {2, false, true};
        case 3: return {2, true, true};
        case 5: return {8, false, true};
        case 6: return {16, false, true};
        case 4: return {4, false, true};
        default: return {0, false, false};
    }
}

std::uint64_t ResolvedAddress::final_address() const {
    // Checked: base + signed offset (never wraps).
    std::uint64_t out = 0;
    if (!checked_add(base, offset, &out)) return 0;
    return out;
}

MemoryService::MemoryService(const std::vector<std::uint8_t>& params,
                             std::uint64_t /*global_size*/,
                             std::uint64_t /*shared_size*/)
    : constant_(0x10000, 0) {
    install_params(Architecture::kSm120, params, 0);
}

MemoryService::MemoryService(const Kernel& kernel, const LaunchConstants& launch,
                             std::span<const std::uint8_t> params)
    : module_(kernel.globals), constant_(0x10000, 0) {
    for (const auto& section : kernel.constants) {
        if (section.bank == 0) {
            std::copy_n(section.bytes.begin(),
                        std::min(section.bytes.size(), constant_.size()),
                        constant_.begin());
        } else {
            literals_[section.bank] = section.bytes;
        }
    }
    launch.write_to(kernel.architecture, constant_);
    if (launch.cooperative_grid) {
        launch_storage_ = std::make_shared<ModuleStorage>();
        launch_storage_->add(kGridBarrierWindow, kGridBarrierBytes, false, {});
    }
    install_params(kernel.architecture, params, mem::parameter_bytes(kernel));
}

void MemoryService::install_params(Architecture arch, std::span<const std::uint8_t> params,
                                   std::uint32_t declared_bytes) {
    // __grid_constant__ and tensor maps passed by value use global addresses.
    // Hopper offsets include the 0x210 bank prefix when computing alignment.
    const auto& abi = architecture_info(arch);
    param_offset_ = abi.param_base;
    const auto limit = constant_.size() - param_offset_;
    param_size_ = static_cast<std::uint32_t>(
        std::min(limit, std::max<std::size_t>(params.size(), declared_bytes)));
    std::copy_n(params.begin(), std::min(params.size(), limit), constant_.begin() + param_offset_);
    const auto pointers = mem::parameter_pointers(arch, param_size_);
    std::memcpy(constant_.data() + abi.param_pointer_slot(), pointers.data(), sizeof(pointers));
}

StatusOr<DevicePtr> MemoryService::setup_global(
    std::uint64_t size, const std::string& label) {
    std::lock_guard<std::mutex> lk(setup_mutex_);
    auto r = alloc_.allocate_impl(AddressSpace::kGlobal, size, 16, label, false);
    if (r.failed()) return r;
    global_base_ = r.value();
    global_id_ = alloc_.allocations().back().id;
    return r;
}

StatusOr<DevicePtr> MemoryService::register_cta_shared(std::uint64_t size,
                                                       std::uint64_t cta_id) {
    std::lock_guard<std::mutex> lk(setup_mutex_);
    auto r = alloc_.allocate_impl(AddressSpace::kShared, size, 16,
                                  "cta:" + std::to_string(cta_id), false);
    if (r.failed()) return r;
    SharedWindow w;
    w.id = alloc_.allocations().back().id;
    w.base = r.value();
    w.size = size;
    while (shared_.size() <= cta_id) shared_.push_back({});
    shared_[cta_id] = w;
    return r;
}

StatusOr<DevicePtr> MemoryService::register_warp_local(
    std::uint64_t size, std::uint64_t cta_id, std::uint64_t warp_id) {
    // Local space is per-warp; owner domain is "warp:<cta>:<warp>".
    std::lock_guard<std::mutex> lk(setup_mutex_);
    return alloc_.allocate_impl(
        AddressSpace::kLocal, size, 16,
        "warp:" + std::to_string(cta_id) + ":" + std::to_string(warp_id), false);
}

void MemoryService::set_global_backing(std::vector<std::uint8_t>* backing) {
    global_vector_ = backing;
    global_view_.reset();
}

DevicePtr MemoryService::global_base() const { return global_base_; }

std::uint64_t MemoryService::global_size() const {
    // The host-visible backing (set via set_global_backing) is the buffer the
    // debugger/launcher reads; its size is the global window size.
    const auto window = global_window();
    return window ? window->size() : 0;
}

std::uint64_t MemoryService::constant_size() const {
    return constant_.size();
}

AllocationId MemoryService::global_allocation_id() const {
    return global_id_;
}

Status MemoryService::read_constant(std::uint64_t off, void* dst,
                                    std::uint64_t len) const {
    if (off > constant_.size() || len > constant_.size() - off) {
        return Status::failure(Error(ErrorCode::kOob,
                                     "constant window read out of bounds"));
    }
    std::memcpy(dst, constant_.data() + off, len);
    return Status::success();
}

Status MemoryService::write_constant(std::uint64_t off, const void* src,
                                     std::uint64_t len) {
    if (off > constant_.size() || len > constant_.size() - off) {
        return Status::failure(Error(ErrorCode::kOob,
                                     "constant window write out of bounds"));
    }
    std::memcpy(constant_.data() + off, src, len);
    return Status::success();
}

DevicePtr MemoryService::cta_shared_base(std::uint64_t cta_id) const {
    std::lock_guard lock(setup_mutex_);
    if (cta_id < shared_.size()) return shared_[cta_id].base;
    return DevicePtr{0};
}

Status MemoryService::lds(const std::vector<std::uint8_t>& shared,
                          std::uint64_t off, std::int64_t disp, MemWidthInfo w,
                          MemValue& out) {
    if (!w.valid || !mem::valid_width(w.bytes)) {
        return Status::failure(Error(ErrorCode::kInvalidArgument,
                                     "invalid shared load size slot"));
    }
    const std::uint64_t len = w.bytes;
    std::uint64_t abs_off = 0;
    if (!checked_add(off, disp, &abs_off)) {
        return Status::failure(Error(ErrorCode::kOob,
                                     "shared load address underflow"));
    }
    if (abs_off > shared.size() || len > shared.size() - abs_off) {
        return Status::failure(Error(ErrorCode::kOob,
                                     "shared load out of bounds"));
    }
    if (!width_aligned(abs_off, w.bytes)) {
        return Status::failure(Error(ErrorCode::kAlignmentViolation,
                                     "shared load misaligned for width"));
    }
    out = mem::load(shared.data() + abs_off, len);
    mem::extend(out, w);
    return Status::success();
}

Status MemoryService::ldcx(std::uint64_t handle, std::uint64_t off,
                           MemWidthInfo w, MemValue& out) {
    // Descriptor address in 64B units and size in 16B units.
    const auto size = (handle >> 51) << 4;
    const auto base = (handle & ((std::uint64_t{1} << 51) - 1)) << 6;
    if (off > size || w.bytes > size - off)
        return Status::failure(Error(ErrorCode::kOob, "bindless constant read out of bounds"));
    return ldg(DevicePtr{0}, base + off, 0, w, out);
}

Status MemoryService::ldc(std::uint64_t bank, std::uint64_t off,
                          MemWidthInfo w, MemValue& out) {
    const auto* bytes = &constant_;
    if (bank != 0) {
        auto found = literals_.find(static_cast<unsigned>(bank));
        if (bank > 31 || found == literals_.end())
            return Status::failure(Error(ErrorCode::kBadAddress,
                "unmapped constant bank " + std::to_string(bank)));
        bytes = &found->second;
    }
    if (!w.valid || !mem::valid_width(w.bytes)) {
        return Status::failure(Error(ErrorCode::kInvalidArgument,
                                     "invalid constant load size slot"));
    }
    const std::uint64_t len = w.bytes;
    if (off > bytes->size() || len > bytes->size() - off) {
        return Status::failure(Error(ErrorCode::kOob,
                                     "constant read out of bounds"));
    }
    if (!width_aligned(off, w.bytes)) {
        return Status::failure(Error(ErrorCode::kAlignmentViolation,
                                     "constant load misaligned for width"));
    }
    out = mem::load(bytes->data() + off, len);
    mem::extend(out, w);
    return Status::success();
}

Status MemoryService::sts(std::vector<std::uint8_t>& shared, std::uint64_t off,
                          std::int64_t disp, MemWidthInfo w,
                          const MemValue& in) {
    if (!w.valid || !mem::valid_width(w.bytes)) {
        return Status::failure(Error(ErrorCode::kInvalidArgument,
                                     "invalid shared store size slot"));
    }
    const std::uint64_t len = w.bytes;
    std::uint64_t abs_off = 0;
    if (!checked_add(off, disp, &abs_off)) {
        return Status::failure(Error(ErrorCode::kOob,
                                     "shared store address underflow"));
    }
    if (abs_off > shared.size() || len > shared.size() - abs_off) {
        return Status::failure(Error(ErrorCode::kOob,
                                     "shared store out of bounds"));
    }
    if (!width_aligned(abs_off, w.bytes)) {
        return Status::failure(Error(ErrorCode::kAlignmentViolation,
                                     "shared store misaligned for width"));
    }
    mem::store(shared.data() + abs_off, in, len);
    return Status::success();
}

void MemoryService::membar() {}
void MemoryService::fence() {}

void MemoryService::commit_group() { groups_.emplace_back(); }
void MemoryService::drain() { groups_.clear(); }
std::size_t MemoryService::pending_ops(std::uint64_t group) const {
    if (group >= groups_.size()) return 0;
    std::size_t n = 0;
    for (const auto& op : groups_[group]) {
        if (!op.completed) ++n;
    }
    return n;
}

Fault memory_error_to_fault(const Error& e, std::uint64_t pc,
                            std::uint32_t warp) {
    switch (e.code()) {
        case ErrorCode::kAlignmentViolation:
            return Fault(FaultKind::kAlignmentFault, e.message())
                .set_pc(pc)
                .set_warp(warp);
        case ErrorCode::kLifecycle:
            return Fault(FaultKind::kLifecycleFault, e.message())
                .set_pc(pc)
                .set_warp(warp);
        case ErrorCode::kNotSupported:
        case ErrorCode::kUnimplemented:
        case ErrorCode::kInvalidArgument:
            return Fault(FaultKind::kIllegalMemoryAccess, e.message())
                .set_pc(pc)
                .set_warp(warp);
        default:
            return Fault(FaultKind::kIllegalMemoryAccess, e.message())
                .set_pc(pc)
                .set_warp(warp);
    }
}

}  // namespace semu
