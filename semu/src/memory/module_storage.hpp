#pragma once

#include <array>
#include <cstdint>
#include <map>
#include <memory>
#include <shared_mutex>
#include <span>
#include <string>
#include <string_view>
#include <vector>

#include <semu/memory/array.hpp>
#include <semu/memory/fabric.hpp>

namespace semu {

// Each loaded module has a private VA interval. Loader and memory routing
// agree on these simulated addresses without exposing host pointers.
class ModuleStorage {
public:
    static constexpr std::uint64_t kBase = 0x710000000000ull;
    static constexpr std::uint64_t kEnd  = 0x720000000000ull;
    static constexpr std::uint64_t kPage = 4096;

    static constexpr bool owns(std::uint64_t address) {
        return address >= kBase && address < kEnd;
    }

    // Loader marks query tables needed by relocated txq/suq kernels.
    // Their contents live in launch storage, outside shared module state.
    unsigned array_queries = 0;
    // PTX .global .samplerref initializers, keyed by ELF symbol index.
    ArrayBindings initialized_samplers;

    // Called before execution, after relocation. Payload is empty for BSS.
    void add(std::uint64_t address, std::uint64_t size, bool read_only,
             std::span<const std::uint8_t> payload);
    std::uint64_t bind_external(const std::string& name);
    std::string_view external(std::uint64_t address) const;
    bool imports(const std::string& name) const { return addresses_.contains(name); }
    bool mapped(std::uint64_t address, std::uint64_t bytes, bool write) const;
    Status copy(std::uint64_t address, void* dst, const void* src, std::uint64_t bytes);
    Status transact(std::uint64_t address, unsigned bytes, AccessKind kind,
                    MemValue& data, AtomicOperation op, const MemValue* compare);

    // Debug replay keeps the same device VAs and copies only materialized
    // pages of sparse storage. The comparison assumes a common initial image.
    std::shared_ptr<ModuleStorage> snapshot() const;
    bool same_writes(const ModuleStorage& replay) const;

private:
    struct Region {
        std::uint64_t address;
        std::uint64_t size;
        bool read_only;
        std::vector<std::uint8_t> seed;
    };
    using Page = std::array<std::uint8_t, kPage>;
    static constexpr std::uint64_t kFunctions = 0x730000000000ull;
    std::vector<std::string> functions_;
    std::map<std::string, std::uint64_t> addresses_;
    std::vector<Region> regions_;
    // A NOBITS section may be very large. Never allocate its declared size.
    // Only writes materialize pages. Share their lock across all launches.
    std::map<std::uint64_t, Page> dirty_;
    mutable std::shared_mutex lock_;

    const Region* find(std::uint64_t address, std::uint64_t bytes) const;
    const std::uint8_t* read(const Region& region, std::uint64_t address) const;
    std::uint8_t* write(const Region& region, std::uint64_t address);
};

}  // namespace semu
