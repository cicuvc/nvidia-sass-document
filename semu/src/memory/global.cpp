// Routed global memory. Local stripes share one lock domain across scalar,
// coalesced, host and atomic accesses, including mixed-width overlaps.
#include "values.hpp"
#include "module_storage.hpp"
#include "array_query.hpp"

#include <algorithm>

namespace semu {

void MemoryService::set_fabric(FabricEndpoint endpoint, IMemoryFabric* fabric) {
    endpoint_ = endpoint;
    fabric_ = fabric;
}

bool MemoryService::parameter_range(std::uint64_t address, std::uint64_t length) const {
    const auto offset = address - kGridConstantWindow - param_offset_;
    return offset <= param_size_ && length <= param_size_ - offset;
}

ModuleStorage* MemoryService::private_storage(std::uint64_t addr) const {
    if (ModuleStorage::owns(addr)) return module_.get();
    if (addr - kGridBarrierWindow < ModuleStorage::kPage || array_query::owns(addr))
        return launch_storage_.get();
    return nullptr;
}

bool MemoryService::mapped(std::uint64_t addr, std::uint64_t bytes, AccessKind kind,
                           bool allow_fabric) const {
    const auto window = global_window();
    if (bytes && addr > UINT64_MAX - (bytes - 1)) return false;
    if (addr - kGridConstantWindow < constant_.size())
        return kind == AccessKind::kLoad && parameter_range(addr, bytes);
    if (auto* region = private_storage(addr))
        return region->mapped(addr, bytes, kind != AccessKind::kLoad);
    if (allow_fabric && fabric_ && fabric_->route(endpoint_, addr, bytes)) return true;
    return window && addr <= window->size() && bytes <= window->size() - addr;
}

bool MemoryService::host_mapped(std::uint64_t addr, std::uint64_t bytes) const {
    return mapped(addr, bytes, AccessKind::kLoad, false);
}

bool MemoryService::global_mapped(std::uint64_t addr, std::uint64_t bytes) const {
    return mapped(addr, bytes, AccessKind::kLoad, true);
}

bool MemoryService::global_writable(std::uint64_t addr, std::uint64_t bytes) const {
    return mapped(addr, bytes, AccessKind::kStore, true);
}

Status MemoryService::order_global(AccessScope scope) {
    return fabric_ ? fabric_->fence(endpoint_, scope) : Status::success();
}

std::uint64_t MemoryService::total_global_reads() const {
    std::uint64_t count = 0;
    for (const auto& b : banks_) count += b.reads.load(std::memory_order_relaxed);
    return count;
}

std::uint64_t MemoryService::total_global_writes() const {
    std::uint64_t count = 0;
    for (const auto& b : banks_) count += b.writes.load(std::memory_order_relaxed);
    return count;
}

// Exactly one of src and dst names host bytes. Validate the full interval
// before starting a transfer. Never hold two locks or a lock across a callback.
Status MemoryService::copy_bytes(std::uint64_t off, void* dst, const void* src,
                                 std::uint64_t len, bool account) {
    const auto window = global_window();
    if (len && !src && !dst)
        return Status::failure(Error::invalid_argument("null transfer buffer"));
    if (const auto offset = off - kGridConstantWindow; offset < constant_.size()) {
        if (src)
            return Status::failure(Error(ErrorCode::kBadAddress, "grid constants are read-only"));
        if (!parameter_range(off, len))
            return Status::failure(Error(ErrorCode::kOob, "grid parameter read out of bounds"));
        if (len) std::memcpy(dst, constant_.data() + offset, len);
        if (account && len) bank(off).reads.fetch_add(1, std::memory_order_relaxed);
        return Status::success();
    }
    if (auto* region = private_storage(off)) {
        auto status = region->copy(off, dst, src, len);
        if (status.ok() && account && len) {
            auto& b = bank(off);
            (src ? b.writes : b.reads).fetch_add(1, std::memory_order_relaxed);
        }
        return status;
    }
    if (!window || off > window->size() || len > window->size() - off)
        return Status::failure(Error(ErrorCode::kOob, "global transfer outside backing"));
    for (std::uint64_t i = 0; i < len;) {
        const auto at = off + i;
        const auto n = std::min(len - i, kStripe - at % kStripe);
        auto& b = bank(at);
        std::lock_guard lock(b.lock);
        if (src) {
            std::memcpy(window->data() + at, static_cast<const std::uint8_t*>(src) + i, n);
            if (account && !i) b.writes.fetch_add(1, std::memory_order_relaxed);
        } else {
            std::memcpy(static_cast<std::uint8_t*>(dst) + i, window->data() + at, n);
            if (account && !i) b.reads.fetch_add(1, std::memory_order_relaxed);
        }
        i += n;
    }
    return Status::success();
}

Status MemoryService::write_host(std::uint64_t off, const void* src, std::uint64_t len) {
    return copy_bytes(off, nullptr, src, len, false);
}

Status MemoryService::read_host(std::uint64_t off, void* dst, std::uint64_t len) {
    return copy_bytes(off, dst, nullptr, len, false);
}

Status MemoryService::global_transfer(std::uint64_t address, std::span<std::uint8_t> bytes,
                                      bool write) {
    if (bytes.empty()) return Status::success();
    // A warp can address more than one device. Retry each lane separately.
    if (fabric_ || global_base_.is_null())
        return Status::failure(Error(ErrorCode::kNotSupported, "scalar routing required"));
    return copy_bytes(address, write ? nullptr : bytes.data(), write ? bytes.data() : nullptr,
                      bytes.size(), true);
}

Status MemoryService::global_strided_transfer(std::uint64_t address,
                                              std::span<std::uint8_t> packed,
                                              std::uint32_t width, std::uint32_t stride,
                                              bool write) {
    const auto window = global_window();
    if (packed.empty()) return Status::success();
    if (fabric_ || global_base_.is_null())
        return Status::failure(Error(ErrorCode::kNotSupported, "scalar routing required"));
    if (!mem::valid_width(width) || stride < width || stride % width || address % width ||
        packed.size() % width)
        return Status::failure(Error::invalid_argument("invalid strided transfer"));
    const auto lanes = packed.size() / width;
    if (!window || address > window->size() || width > window->size() - address ||
        lanes - 1 > (window->size() - address - width) / stride)
        return Status::failure(Error(ErrorCode::kOob, "strided transfer outside backing"));
    // An aligned element never crosses a stripe. Validate all lanes before
    // taking a lock, then amortize lock acquisition over one stripe at a time.
    for (std::size_t lane = 0; lane < lanes;) {
        const auto at = address + lane * stride;
        const auto end = std::min(lanes, lane + 1 + (kStripe - 1 - at % kStripe) / stride);
        auto& b = bank(at);
        std::lock_guard lock(b.lock);
        if (!lane) (write ? b.writes : b.reads).fetch_add(1, std::memory_order_relaxed);
        for (; lane < end; ++lane) {
            auto* device = window->data() + address + lane * stride;
            auto* host = packed.data() + lane * width;
            if (write) std::memcpy(device, host, width);
            else std::memcpy(host, device, width);
        }
    }
    return Status::success();
}

Status MemoryService::global_indexed_transfer(std::span<const std::uint64_t> addresses,
                                              std::span<std::uint8_t> packed,
                                              std::uint32_t width, bool write) {
    const auto window = global_window();
    if (addresses.empty() && packed.empty()) return Status::success();
    if (fabric_ || global_base_.is_null())
        return Status::failure(Error(ErrorCode::kNotSupported, "scalar routing required"));
    if (!mem::valid_width(width) || packed.size() % width ||
        addresses.size() != packed.size() / width)
        return Status::failure(Error::invalid_argument("invalid indexed transfer"));
    // A later bad lane must leave earlier stores untouched for scalar retry.
    // Grid parameters and module storage also use the ordinary routed path.
    if (!window || window->size() < width)
        return Status::failure(Error(ErrorCode::kOob, "indexed transfer outside backing"));
    const auto last = window->size() - width;
    for (const auto addr : addresses) {
        if (addr > last)
            return Status::failure(Error(ErrorCode::kOob, "indexed transfer outside backing"));
        if (addr & (width - 1))
            return Status::failure(Error(ErrorCode::kAlignmentViolation, "unaligned indexed element"));
    }
    // Keep issue order and hold a single lock at a time. Adjacent lanes
    // within one stripe share the lock even when the addresses run backwards.
    for (std::size_t lane = 0; lane < addresses.size();) {
        const auto stripe = addresses[lane] / kStripe;
        auto& b = bank(addresses[lane]);
        std::lock_guard lock(b.lock);
        if (!lane) (write ? b.writes : b.reads).fetch_add(1, std::memory_order_relaxed);
        do {
            auto* device = window->data() + addresses[lane];
            auto* host = packed.data() + lane * width;
            if (write) std::memcpy(device, host, width);
            else std::memcpy(host, device, width);
            ++lane;
        } while (lane < addresses.size() && addresses[lane] / kStripe == stripe);
    }
    return Status::success();
}

Status MemoryService::transact(std::uint64_t addr, MemWidthInfo width, AccessKind kind,
                               GlobalAccess access, MemValue& data, AtomicOperation op,
                               const MemValue* compare) {
    const auto window = global_window();
    const auto bytes = width.bytes;
    if (!width.valid || !mem::valid_width(bytes))
        return Status::failure(Error::invalid_argument("invalid global transfer width"));
    if (kind == AccessKind::kAtomic) {
        if (auto st = mem::validate(op, bytes, compare); !st.ok()) return st;
    } else if (!window && !fabric_ && global_base_.is_null() && !private_storage(addr) &&
               addr - kGridConstantWindow >= constant_.size()) {
        // Preserve the compute-only execution contract for register probes.
        data = {};
        return Status::success();
    }
    if (addr > UINT64_MAX - (bytes - 1))
        return Status::failure(Error(ErrorCode::kOob, "global address overflow"));
    if (addr % bytes)
        return Status::failure(Error(ErrorCode::kAlignmentViolation, "misaligned global access"));

    auto& b = bank(addr);
    // This window is local to the launch and cannot alias a fabric or a
    // user allocation. Reject writes before invoking any external callback.
    if (const auto offset = addr - kGridConstantWindow; offset < constant_.size()) {
        if (kind != AccessKind::kLoad)
            return Status::failure(Error(ErrorCode::kBadAddress, "grid constants are read-only"));
        if (!parameter_range(addr, bytes))
            return Status::failure(Error(ErrorCode::kOob, "grid parameter read out of bounds"));
        data = mem::load(constant_.data() + offset, bytes);
        b.reads.fetch_add(1, std::memory_order_relaxed);
        return Status::success();
    }
    if (auto* region = private_storage(addr)) {
        auto status = region->transact(addr, static_cast<unsigned>(bytes), kind, data, op, compare);
        if (!status.ok()) return status;
    } else if (auto route = fabric_ ? fabric_->route(endpoint_, addr, bytes) : std::nullopt) {
        FabricRequest request{endpoint_, *route, addr, static_cast<std::uint32_t>(bytes),
                              kind, access, op, data};
        if (compare) request.compare = *compare;
        MemValue result{};
        if (auto st = fabric_->transact(request, result); !st.ok()) return st;
        if (kind != AccessKind::kStore) data = result;
    } else {
        if (!window || global_base_.is_null())
            return Status::failure(Error(ErrorCode::kBadAddress, "unmapped global memory"));
        if (addr > window->size() || bytes > window->size() - addr)
            return Status::failure(Error(ErrorCode::kOob, "global access out of bounds"));
        auto* location = window->data() + addr;
        std::lock_guard lock(b.lock);
        if (kind == AccessKind::kAtomic) {
            const auto old = mem::load(location, bytes);
            mem::store(location, mem::reduce(op, bytes, old, data, compare), bytes);
            data = old;
        } else if (kind == AccessKind::kStore) {
            mem::store(location, data, bytes);
        } else {
            data = mem::load(location, bytes);
        }
    }
    if (kind != AccessKind::kStore) b.reads.fetch_add(1, std::memory_order_relaxed);
    if (kind != AccessKind::kLoad) b.writes.fetch_add(1, std::memory_order_relaxed);
    return Status::success();
}

Status MemoryService::load_global(std::uint64_t addr, MemWidthInfo width, MemValue& out,
                                  GlobalAccess access) {
    MemValue data{};
    auto st = transact(addr, width, AccessKind::kLoad, access, data);
    if (st.ok()) {
        mem::extend(data, width);
        out = data;
    }
    return st;
}

Status MemoryService::store_global(std::uint64_t addr, MemWidthInfo width, const MemValue& in,
                                   GlobalAccess access) {
    auto data = in;
    return transact(addr, width, AccessKind::kStore, access, data);
}

Status MemoryService::ldg(DevicePtr desc, std::uint64_t addr, std::int64_t offset,
                          MemWidthInfo width, MemValue& out) {
    const auto ptr = DevicePtr{addr}.add(offset);
    if (!ptr.ok()) return Status::failure(Error(ErrorCode::kOob, "global load address overflow"));
    return load_global(ptr.value().va, width, out, {desc});
}

Status MemoryService::stg(DevicePtr desc, std::uint64_t addr, std::int64_t offset,
                          MemWidthInfo width, const MemValue& in) {
    const auto ptr = DevicePtr{addr}.add(offset);
    if (!ptr.ok()) return Status::failure(Error(ErrorCode::kOob, "global store address overflow"));
    return store_global(ptr.value().va, width, in, {desc});
}

Status MemoryService::atomic_global(std::uint64_t addr, std::uint64_t width, AtomicOperation op,
                                    const MemValue& operands, MemValue& old,
                                    const MemValue* cmp, GlobalAccess access) {
    auto data = operands;
    auto st = transact(addr, {width}, AccessKind::kAtomic, access, data, op, cmp);
    if (st.ok()) old = data;
    return st;
}

Status MemoryService::atom_global(std::uint64_t addr, std::uint64_t width, AtomicOp op,
                                  const MemValue& operands, MemValue& old,
                                  const MemValue* cmp) {
    return atomic_global(addr, width, {op}, operands, old, cmp);
}

}  // namespace semu
