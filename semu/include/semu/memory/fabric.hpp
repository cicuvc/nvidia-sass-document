#pragma once

#include <array>
#include <cstdint>
#include <optional>

#include <semu/memory/memory.hpp>

namespace semu {

// Words in increasing address order, least significant byte first.
using MemValue = std::array<std::uint32_t, 4>;

struct FabricEndpoint {
    std::uint32_t node = 0;
    std::uint32_t device = 0;
    bool operator==(const FabricEndpoint&) const = default;
};

struct FabricAddress {
    FabricEndpoint endpoint;
    std::uint64_t address = 0;
};

enum class AccessScope : std::uint8_t {
    kDefault, kCta, kSm, kVirtualCluster, kGpu, kSystem,
};
enum class AccessOrder : std::uint8_t { kConstant, kWeak, kStrong, kMmio };

// LDGMC combines a packed value across all replicas. A single local
// replica is the identity. A fabric resolving the address receives the
// reduction and the full access width so it can combine elements in place.
enum class MulticastOp : std::uint8_t { kNone, kAdd, kMin, kMax, kAnd, kOr, kXor, kF32Add };
enum class MulticastFormat : std::uint8_t {
    kU32, kS32, kU64, kS64, kF16, kBF16, kF32, kF64, kE3M4, kE4M3, kE5M2
};

struct GlobalAccess {
    DevicePtr descriptor{};
    AccessScope scope = AccessScope::kDefault;
    AccessOrder order = AccessOrder::kWeak;
    bool multicast = false;
    MulticastOp reduction = MulticastOp::kNone;
    MulticastFormat format = MulticastFormat::kU32;
};

enum class AtomicFormat : std::uint8_t { kInteger, kF16, kBF16, kF32, kF64 };

struct AtomicOperation {
    AtomicOp op = AtomicOp::kAdd;
    AtomicFormat format = AtomicFormat::kInteger;
    bool flush = false;
};

struct FabricRequest {
    FabricEndpoint source;
    FabricAddress destination;
    std::uint64_t virtual_address = 0;
    std::uint32_t bytes = 0;
    AccessKind kind = AccessKind::kLoad;
    GlobalAccess access{};
    AtomicOperation atomic{};
    MemValue value{};
    MemValue compare{};
};

// Optional synchronous integration point for peer devices and remote nodes.
// The launch borrows the fabric. Calls from different CTA workers may overlap.
// Callbacks run outside local memory locks. A route is stable for one launch.
// A null route selects local backing. A routed request must cover every byte
// or fail as a whole. Return raw bytes for loads, the previous value for RMW,
// and implement each atomic at its destination. There is no local retry on
// failure. Fence completion orders earlier transactions by the given scope.
class IMemoryFabric {
public:
    virtual ~IMemoryFabric() = default;
    virtual std::optional<FabricAddress> route(FabricEndpoint source,
                                               std::uint64_t address,
                                               std::uint64_t bytes) const = 0;
    virtual Status transact(const FabricRequest& request, MemValue& result) = 0;
    virtual Status fence(FabricEndpoint source, AccessScope scope) = 0;
};

}  // namespace semu
