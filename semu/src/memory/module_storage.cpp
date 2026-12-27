#include "module_storage.hpp"
#include "values.hpp"

#include <algorithm>
#include <cstring>
#include <mutex>

namespace semu {

std::shared_ptr<ModuleStorage> ModuleStorage::snapshot() const {
    auto copy = std::make_shared<ModuleStorage>();
    copy->array_queries = array_queries;
    copy->initialized_samplers = initialized_samplers;
    copy->functions_ = functions_;
    copy->addresses_ = addresses_;
    copy->regions_ = regions_;
    std::shared_lock lock(lock_);
    copy->dirty_ = dirty_;
    return copy;
}

bool ModuleStorage::same_writes(const ModuleStorage& replay) const {
    if (this == &replay) return true;
    std::shared_lock baseline(lock_, std::defer_lock);
    std::shared_lock other(replay.lock_, std::defer_lock);
    std::lock(baseline, other);
    return dirty_ == replay.dirty_;
}

// Unresolved device calls need stable, non-zero addresses. Keep the names
// so that a call which actually executes produces a diagnostic at the site.
std::uint64_t ModuleStorage::bind_external(const std::string& name) {
    auto [it, added] = addresses_.try_emplace(name, kFunctions + 16 * functions_.size());
    if (added) functions_.push_back(name);
    return it->second;
}

std::string_view ModuleStorage::external(std::uint64_t address) const {
    const auto index = (address - kFunctions) / 16;
    if (address % 16 || index >= functions_.size()) return {};
    return functions_[index];
}

void ModuleStorage::add(std::uint64_t address, std::uint64_t size, bool read_only,
                        std::span<const std::uint8_t> payload) {
    regions_.push_back({address, size, read_only, {payload.begin(), payload.end()}});
}

const ModuleStorage::Region* ModuleStorage::find(std::uint64_t address, std::uint64_t bytes) const {
    for (const auto& region : regions_) {
        const auto offset = address - region.address;
        if (offset < region.size && bytes <= region.size - offset) return &region;
    }
    return nullptr;
}

bool ModuleStorage::mapped(std::uint64_t address, std::uint64_t bytes, bool write) const {
    const auto* region = find(address, bytes);
    return region && (!write || !region->read_only);
}

// Caller holds the shared or exclusive lock and has checked that the access
// lies in a single page of the region.
const std::uint8_t* ModuleStorage::read(const Region& region, std::uint64_t address) const {
    static constexpr Page zero{};
    auto it = dirty_.find(address / kPage);
    if (it != dirty_.end()) return it->second.data() + address % kPage;
    if (region.seed.empty()) return zero.data();
    return region.seed.data() + (address - region.address);
}

std::uint8_t* ModuleStorage::write(const Region& region, std::uint64_t address) {
    auto [it, fresh] = dirty_.try_emplace(address / kPage);
    if (fresh && !region.seed.empty()) {
        const auto start = address - address % kPage - region.address;
        std::memcpy(it->second.data(), region.seed.data() + start,
                    std::min(region.size - start, kPage));
    }
    return it->second.data() + address % kPage;
}

Status ModuleStorage::copy(std::uint64_t address, void* dst, const void* src, std::uint64_t bytes) {
    const auto* region = find(address, bytes);
    if (!region) return Status::failure(Error(ErrorCode::kOob, "module transfer outside section"));
    if (src && region->read_only)
        return Status::failure(Error(ErrorCode::kBadAddress, "module constant is read-only"));
    std::unique_lock guard(lock_);
    for (std::uint64_t i = 0; i < bytes;) {
        const auto block = std::min(kPage - (address + i) % kPage, bytes - i);
        if (src)
            std::memcpy(write(*region, address + i), static_cast<const std::uint8_t*>(src) + i, block);
        else
            std::memcpy(static_cast<std::uint8_t*>(dst) + i, read(*region, address + i), block);
        i += block;
    }
    return Status::success();
}

// MemoryService has already checked natural alignment and the operation
// width. Each scalar transaction fits in one page, including atomics.
Status ModuleStorage::transact(std::uint64_t address, unsigned bytes, AccessKind kind,
                               MemValue& data, AtomicOperation op, const MemValue* compare) {
    const auto* region = find(address, bytes);
    if (!region) return Status::failure(Error(ErrorCode::kOob, "module access outside section"));
    if (kind == AccessKind::kLoad) {
        std::shared_lock guard(lock_);
        data = mem::load(read(*region, address), bytes);
        return Status::success();
    }
    if (region->read_only)
        return Status::failure(Error(ErrorCode::kBadAddress, "module constant is read-only"));
    std::unique_lock guard(lock_);
    auto* p = write(*region, address);
    if (kind == AccessKind::kAtomic) {
        const auto old = mem::load(p, bytes);
        mem::store(p, mem::reduce(op, bytes, old, data, compare), bytes);
        data = old;
    } else {
        mem::store(p, data, bytes);
    }
    return Status::success();
}

}  // namespace semu
