#include "warp_fixture.hpp"

#include <algorithm>
#include <atomic>
#include <thread>

namespace {
using namespace semu;
using namespace semu_test;
using Bytes = std::vector<std::uint8_t>;
constexpr std::uint64_t remote = 0x8000000000001000ULL;
constexpr FabricEndpoint self{7, 1}, peer{8, 3};

// In-process endpoint. Failing peer operations cannot fall back to a
// successful local access, even if the backing also covers the same VA.
struct Loopback final : IMemoryFabric {
    Bytes bytes = Bytes(64);
    std::vector<FabricRequest> requests;
    std::vector<AccessScope> fences;
    std::mutex mutex;
    bool reject = false;

    std::optional<FabricAddress> route(FabricEndpoint source, std::uint64_t address,
                                       std::uint64_t size) const override {
        if (source != self || address < remote || address - remote > bytes.size() ||
            size > bytes.size() - (address - remote))
            return std::nullopt;
        return FabricAddress{peer, address - remote};
    }
    Status transact(const FabricRequest& request, MemValue& output) override {
        std::lock_guard guard(mutex);
        requests.push_back(request);
        if (reject || request.destination.endpoint != peer)
            return Status::failure(Error(ErrorCode::kBadAddress, "remote access rejected"));
        const auto off = request.destination.address;
        const auto width = request.bytes;
        if (request.kind == AccessKind::kLoad)
            return MemoryService::lds(bytes, off, 0, {width}, output);
        if (request.kind == AccessKind::kStore)
            return MemoryService::sts(bytes, off, 0, {width}, request.value);
        return MemoryService::atomic_shared(bytes, off, width, request.atomic,
                                            request.value, output, &request.compare);
    }
    Status fence(FabricEndpoint source, AccessScope scope) override {
        std::lock_guard guard(mutex);
        fences.push_back(scope);
        if (reject || source != self) return Status::failure(Error::io_error("fence failed"));
        return Status::success();
    }
};

TEST(remote_sass_including_descriptor_scope_and_ordering) {
    // LDG.E.STRONG.SYS R0, desc[UR4][R2.64]
    // STG.E.STRONG.SYS desc[UR4][R2.64+8], R0
    // ATOMG.E.ADD.STRONG.SYS PT, R1, [R2.64+8], R0
    // MEMBAR.SC.SYS / FENCE.VIEW.ASYNC.G
    for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast, ExecutionMode::kMechanism}) {
        Loopback link;
        link.bytes[0] = 21;
        RunOptions opts;
        opts.memory.endpoint = self;
        opts.memory.fabric = &link;
        opts.mode = mode;
        WarpFixture f(Architecture::kSm120,
                      {{0x402007981, 0xfca000c1f5900}, {0x80002007986, 0xfca000c115904},
                       {0x800020173a8, 0xfca00001f4100}, {0x7992, 0xfca0000003000},
                       {0x73c6, 0xfca0000000100}, exit_word}, {}, opts);
        auto& r = f.w.threads[0].gpr;
        r[2] = static_cast<std::uint32_t>(remote);
        r[3] = remote >> 32;
        f.w.ur[4] = 0x1234;
        f.w.ur[5] = 0x5678;
        f.step(5);
        CHECK(r[0] == 21 && r[1] == 21 && link.bytes[8] == 42);
        CHECK(link.requests.size() == 3);
        CHECK(link.requests.at(0).access.descriptor.va == 0x567800001234ULL);
        CHECK(link.requests.at(1).access.descriptor.va == 0x567800001234ULL);
        CHECK(link.requests.at(2).kind == AccessKind::kAtomic);
        for (const auto& request : link.requests) {
            CHECK(request.source == self);
            CHECK(request.destination.endpoint == peer);
            CHECK(request.access.scope == AccessScope::kSystem);
            CHECK(request.access.order == AccessOrder::kStrong);
            CHECK(request.virtual_address == remote + request.destination.address);
        }
        CHECK(link.fences.size() == 2);
        CHECK(link.fences.at(0) == AccessScope::kSystem);
        CHECK(link.fences.at(1) == AccessScope::kGpu);
    }
}

TEST(multicast_load_preserves_reduction_metadata) {
    // LDGMC.E.ADD.F32.RN.STRONG.SYS R6, desc[UR4][R2.64]
    // LDGMC.E.ADD.U32.STRONG.SYS R6, [R2.64+URZ]
    Loopback link;
    link.bytes[0] = 21;
    RunOptions opts;
    opts.memory.endpoint = self;
    opts.memory.fabric = &link;
    WarpFixture f(Architecture::kSm100,
                  {{0x20679a5, 0xfca0008075904}, {0x20679a4, 0xfca00080341ff}, exit_word}, {}, opts);
    auto& r = f.w.threads[0].gpr;
    r[2] = static_cast<std::uint32_t>(remote);
    r[3] = remote >> 32;
    f.w.ur[4] = 123;
    f.step(2);
    CHECK(r[6] == 21 && link.requests.size() == 2);
    for (const auto& request : link.requests) {
        CHECK(request.kind == AccessKind::kLoad && request.bytes == 4);
        CHECK(request.access.multicast);
        CHECK(request.access.reduction == MulticastOp::kAdd);
        CHECK(request.access.scope == AccessScope::kSystem);
    }
    CHECK(link.requests.at(0).access.format == MulticastFormat::kF32);
    CHECK(link.requests.at(0).access.descriptor.va == 123);
    CHECK(link.requests.at(1).access.format == MulticastFormat::kU32);
}

TEST(local_and_peer_backings_coexist) {
    Loopback link;
    Bytes local(64);
    MemoryService service({});
    CHECK(service.setup_global(local.size()).ok());
    service.set_global_backing(&local);
    service.set_fabric(self, &link);
    CHECK(service.global_mapped(16, 48));
    CHECK(service.global_mapped(remote, 64));
    CHECK(!service.host_mapped(remote, 64));
    CHECK(service.host_mapped(16, 48));
    CHECK(!service.global_mapped(remote + 1, 64));
    CHECK(!service.global_mapped(UINT64_MAX, 2));
    CHECK(service.stg({}, 8, 0, {4}, {11}).ok());
    CHECK(service.stg({}, remote + 16, -8, {4}, {0xf3}).ok());
    MemValue raw{};
    CHECK(service.ldg({}, remote + 8, 0, {1, true}, raw).ok());
    CHECK(raw[0] == 0xfffffff3u && local[8] == 11);
    CHECK(service.atom_global(remote + 8, 4, AtomicOp::kCas, {12}, raw, &raw).ok());
    CHECK(raw[0] == 0xf3 && link.bytes[8] == 0xf3);
    link.reject = true;
    CHECK(service.stg({}, remote, 0, {4}, {55}).failed());
    CHECK(service.order_global(AccessScope::kSystem).failed());
    CHECK(link.bytes[0] == 0 && local[0] == 0);
    CHECK(service.global_transfer(0, local, true).failed());
    CHECK(service.total_global_writes() == 3);
    CHECK(service.total_global_reads() == 2);
}

TEST(strided_transfers_preserve_skipped_bytes_across_stripes) {
    Bytes backing(640, 0xcc);
    MemoryService service({});
    CHECK(service.setup_global(backing.size()).ok());
    service.set_global_backing(&backing);
    Bytes input(64, 0xa3), output(64);
    CHECK(service.global_strided_transfer(482, input, 2, 4, true).ok());
    for (unsigned i = 0; i < backing.size(); ++i) {
        const bool selected = i >= 482 && i < 608 && i % 4 >= 2;
        CHECK(backing[i] == (selected ? 0xa3 : 0xcc));
    }
    CHECK(service.global_strided_transfer(482, output, 2, 4, false).ok());
    CHECK(input == output);
    const auto before = backing;
    CHECK(service.global_strided_transfer(516, input, 2, 4, true).failed());
    CHECK(service.global_strided_transfer(1, input, 2, 4, true).failed());
    CHECK(service.global_strided_transfer(UINT64_MAX - 1, input, 2, 4, true).failed());
    Loopback link;
    service.set_fabric(self, &link);
    CHECK(service.global_strided_transfer(0, input, 2, 4, true).failed());
    CHECK(backing == before);
}

TEST(overlapping_coalesced_scalar_and_atomic_accesses) {
    Bytes backing(4096);
    MemoryService service({});
    CHECK(service.setup_global(backing.size()).ok());
    service.set_global_backing(&backing);
    std::atomic<bool> bad{};
    std::vector<std::thread> threads;
    for (unsigned i = 0; i < 8; ++i) {
        threads.emplace_back([&, i] {
            Bytes payload(96, static_cast<std::uint8_t>(i + 1));
            for (unsigned it = 0; it < 500; ++it) {
                MemValue out{};
                if (!service.global_transfer(480, payload, true).ok()) bad = true;
                if (!service.ldg({}, 512, 0, {16}, out).ok() ||
                    !std::all_of(out.begin(), out.end(), [&](auto x) { return x == out[0]; }))
                    bad = true;
                if (!service.atom_global(1024, 4, AtomicOp::kAdd, {1}, out).ok()) bad = true;
                if (!service.stg({}, 2048 + i * 4, 0, {4}, {i}).ok()) bad = true;
            }
        });
    }
    for (auto& t : threads) t.join();
    CHECK(!bad);
    MemValue out{};
    CHECK(service.ldg({}, 1024, 0, {4}, out).ok());
    CHECK(out[0] == 8 * 500);
    CHECK(service.total_global_reads() == 8 * 500 * 2 + 1);
    CHECK(service.total_global_writes() == 8 * 500 * 3);
}

}  // namespace

int main() { return semu_test::run_all("semu-fabric"); }
