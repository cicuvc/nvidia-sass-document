#include "async_fixture.hpp"
#include "test_framework.hpp"

namespace {

using namespace semu;
using namespace semu::async_fixture;

constexpr Word128 release{0x00000000000075ab, 0x000ff00000000000}; // CGAERRBAR
constexpr Word128 arv{0x00000000000079c7, 0x000fe20008000000}; // UCGABAR_ARV
constexpr Word128 wait_cluster{0x0000000000007dc7, 0x000fe20008000000}; // UCGABAR_WAIT
constexpr Word128 get_token{0x00000000000575c7, 0x000fe20008000000}; // UCGABAR_GET UR5
constexpr Word128 set_token{0x00000004000073c7, 0x000fe20008000000}; // UCGABAR_SET UR4
constexpr Word128 rank{0x0000000000147919, 0x000e2a0000008800}; // S2R R20, SR_CgaCtaId
constexpr auto peer = 1u << 24;
constexpr Word128 stas{0x0000000402000dbd, 0x000fca000c0008ff}; // @P0 STAS [R2.64],R4
constexpr Word128 narrow{0x0000040402000dbd, 0x000fca0008000806}; // @P0 STAS [R2+UR6+4],R4
constexpr Word128 redas{0x0000000402008dbe, 0x000fca00080001ff}; // @!P0 REDAS.ADD [R2.64],R4
constexpr Word128 skip_peer{0x0000000000048947, 0x000fea0003800000}; // @!P0 BRA +16
constexpr Word128 tile_multi{0x00000008100073b4, 0x0003d8000800880c}; // UTMALDG.2D.MULTICAST [UR8],[UR16],UR12
constexpr Word128 reduce_ss{0x0000000a080073bb, 0x0003d8000800060c}; // UBLKRED.S.S.ADD [UR10],[UR8],UR12
constexpr Word128 copy_ss{0x0000000a080073ba, 0x0003d8000800060c}; // UBLKCP.S.S [UR10],[UR8],UR12
constexpr Word128 rank0_store{0x0000000206000986, 0x000fe4000c101904}; // @P0 STG.E [R6.64],R2
constexpr Word128 rank1_load{0x0000000406028981, 0x000e24000c1e1900}; // @!P0 LDG.E R2,[R6.64]
constexpr Word128 rank0_exit{0x000000000000094d, 0x000fca0003800000}; // @P0 EXIT

TEST(cluster_ldgsts_cta_pointer) {
    // The second CTA of a two-CTA Triton matmul receives a shared base
    // tagged with rank one. The tag does not count toward the window size.
    for (auto arch : {sm90, sm100, sm120}) {
        const Word128 copy{0x0000000006047fae,
                           arch == sm90 ? 0x000fca000b92087full : 0x000fca000b9a00ffull};
        Bytes src{1, 2, 3, 4};
        const auto launch = [&](unsigned address) {
            return run({rank, lane0, rank0_exit, r(4, address), r(6, 0), r(7, 0), copy},
                       arch, 1, &src, false, RaceMode::kOff, 4, 2);
        };
        for (auto address : {64u, peer + 64}) {
            auto result = launch(address);
            ok(result);
            for (const auto& cta : result.ctas)
                CHECK_EQ(word(cta.shared, 64, 4), cta.cta_id % 2 ? 0x04030201u : 0u);
        }
        for (auto address : {peer + 1024, 2 * peer + 64}) {
            auto result = launch(address);
            CHECK(result.fault);
            CHECK(result.fault->kind() == FaultKind::kIllegalMemoryAccess);
        }
    }
}

TEST(cluster_barrier_reuse_and_partial_warps) {
    for (auto arch : {sm90, sm100, sm120}) {
        Program p{u(4, 15), set_token, arv, wait_cluster, arv, wait_cluster, get_token};
        auto result = run(p, arch, 35, nullptr, true, RaceMode::kReport, 4, 2);
        ok(result);
        CHECK_EQ(result.ctas.size(), 4u);
        for (const auto& cta : result.ctas)
            for (const auto& w : cta.warps) {
                CHECK_EQ(w.ur[5], 17u);
                CHECK_EQ(w.cluster_barrier.arrived, 0u);
                CHECK_EQ(w.waiting_barrier, -1);
            }
    }
}

TEST(cluster_barrier_exit_and_invalid_use) {
    auto result = run({rank, lane0, rank0_exit, arv, wait_cluster, get_token},
                      sm90, 1, nullptr, false, RaceMode::kOff, 2, 2);
    ok(result);
    CHECK_EQ(result.ctas.at(0).warps.at(0).ur[5], 0u);
    CHECK_EQ(result.ctas.at(1).warps.at(0).ur[5], 1u);
    CHECK(run({wait_cluster}).fault.has_value());
    CHECK(run({arv, arv}).fault.has_value());
}

TEST(mapped_mbarrier_arrival_to_rank_zero) {
    constexpr Word128 signal{0x000000ffffff89a7, 0x000fe20008100406}; // @!P0 SYNCS.ARRIVE.RED.A1T0 RZ,[UR6],RZ
    for (auto arch : {sm90, sm100, sm120}) {
        auto p = init(1);
        append(p, {rank, lane0, release, arv, wait_cluster, signal});
        auto result = run(p, arch, 1, nullptr, false, RaceMode::kReport, 2, 2);
        ok(result);
        CHECK_EQ(result.ctas.at(0).mbarriers.at(0).phase, 1u);
        CHECK_EQ(result.ctas.at(1).mbarriers.at(0).phase, 0u);
    }
}

TEST(cluster_barrier_orders_pre_arrival_only) {
    for (auto arch : {sm90, sm100, sm120}) {
        for (unsigned scenario = 0; scenario < 3; ++scenario) {
            Bytes bytes(16);
            Program p{rank, lane0, r(2, 45)};
            if (scenario != 2) p.push_back(rank0_store);
            if (scenario != 1) p.push_back(release);
            p.push_back(arv);
            if (scenario == 2) p.push_back(rank0_store);
            append(p, {wait_cluster, rank1_load});
            auto result = run(p, arch, 1, &bytes, false, RaceMode::kReport, 2, 2);
            ok(result);
            CHECK_EQ(result.race_reports.empty(), scenario == 0);
            CHECK_EQ(result.ctas.at(1).warps.at(0).threads[0].gpr[2], 45u);
        }
    }
}

Program prepare(unsigned bytes) {
    auto p = init(1);
    append(p, {r(2, bytes), expect_arrive, rank, with(lane0, 1ull << 52),
               release, arv, wait_cluster});
    return p;
}

TEST(work_response_cast_and_transaction_target) {
    for (auto arch : {sm100, sm120}) {
        for (bool all : {false, true}) {
            auto p = prepare(16);
            const auto query = with(workid, all ? 1u << 8 : 0);
            append(p, {u(4, 64), u(5, 0), skip_peer, query, nop15, nop15, nop15});
            for (bool timed : {false, true}) {
                auto r = run(p, arch, 1, nullptr, timed, RaceMode::kReport, 2, 2);
                ok(r);
                for (unsigned i = 0; i < 2; ++i) {
                    const auto& c = r.ctas.at(i);
                    const bool target = all || !i;
                    CHECK_EQ(word(c.shared, 64), target ? 2u : 0u);
                    CHECK_EQ(c.mbarriers.at(0).phase, target ? 1u : 0u);
                }
            }
        }
    }
}

TEST(parallel_cluster_ownership_and_retained_grid_order) {
    // A pair spans the Z dimension. The two peers are nine grid IDs
    // apart. Each rank-zero store leaves a different identifier behind.
    constexpr Word128 cluster_id{0x0000000000047919, 0x000e2a0000008900}; // S2R R4, SR_CgaId
    auto p = prepare(4);
    append(p, {r(2, peer | 64), r(3, peer), cluster_id, stas, arv, wait_cluster});
    LaunchEnv env;
    env.block = {1,1,1};
    env.grid = {3,3,2};
    env.cluster = {1,1,2};
    for (auto arch : {sm90, sm100, sm120}) {
        const auto k = kernel(p, arch);
        for (auto mode : {ExecutionMode::kPrecise, ExecutionMode::kFast}) {
            RunOptions opts;
            opts.mode = mode;
            opts.memory.shared_size = 1024;
            opts.worker_count = 4;
            auto retained = Interpreter::run_result(k, env, opts);
            ok(retained);
            CHECK_EQ(retained.workers, 4u);
            CHECK_EQ(retained.ctas.size(), 18u);
            for (int id = 0; id < 18; ++id) {
                auto& cta = retained.ctas.at(id);
                CHECK_EQ(cta.cta_id, id);
                CHECK_EQ(word(cta.shared, 64), id < 9 ? 0u : static_cast<unsigned>(id - 9));
                CHECK_EQ(cta.mbarriers.at(0).phase, id < 9 ? 0u : 1u);
            }
            opts.retain_cta_state = false;
            for (auto workers : {1, 4, 32}) {
                opts.worker_count = workers;
                auto summary = Interpreter::run_result(k, env, opts);
                CHECK(!summary.fault);
                CHECK(summary.ctas.empty());
                CHECK_EQ(summary.workers, static_cast<unsigned>(std::min(workers, 9)));
                CHECK_EQ(summary.dynamic_instructions, retained.dynamic_instructions);
            }
            opts.worker_count = 4;
            opts.instruction_limit = 123;
            auto limited = Interpreter::run_result(k, env, opts);
            CHECK(limited.limit_reached);
            CHECK_EQ(limited.dynamic_instructions, 123u);
        }
    }
}

TEST(cluster_cancellation_claims_whole_pairs) {
    auto p = prepare(16);
    append(p, {u(4, 64), u(5, 0), skip_peer, with(workid, 1u << 8), arv, wait_cluster});
    LaunchEnv env;
    env.grid = {3, 4, 2};
    env.block = {1, 1, 1};
    env.cluster = {1, 2, 1};
    RunOptions opts;
    opts.memory.shared_size = 1024;
    opts.retain_cta_state = false;
    opts.worker_count = 1;
    for (auto arch : {sm100, sm120}) {
        const auto k = kernel(p, arch);
        auto result = Interpreter::run_result(k, env, opts);
        CHECK(!result.fault);
        // A single worker executes six pairs and cancels six others.
        // Rank one skips the multicast instruction in every pair.
        CHECK_EQ(result.dynamic_instructions, 6 * (2 * (p.size() + 1) - 1));
    }
}

TEST(stas_peer_store_both_directions) {
    for (auto arch : {sm90, sm100, sm120}) {
        for (unsigned n = 0; n < 3; ++n) {
            const auto bytes = 4u << n;
            const auto store = with(stas, std::uint64_t{n} << 9);
            auto reverse = store;
            reverse.lo |= 1ull << 15;  // @!P0 issues from rank one to rank zero
            auto p = prepare(bytes);
            append(p, {r(2, peer | 64), r(3, peer), r(4, 11), r(5, 12), r(6, 13), r(7, 14),
                       store, nop15, r(2, 64), r(3, 0), r(4, 21), reverse});
            auto result = run(p, arch, 1, nullptr, true, RaceMode::kReport, 2, 2);
            ok(result);
            for (const auto& cta : result.ctas) {
                CHECK_EQ(cta.mbarriers.at(0).phase, 1u);
                CHECK_EQ(word(cta.shared, 64, 4), cta.cta_id ? 11u : 21u);
                for (unsigned i = 1; i < 4; ++i)
                    CHECK_EQ(word(cta.shared, 64 + i * 4, 4), i * 4 < bytes ? 11 + i : 0u);
            }
            CHECK(result.race_reports.empty());
        }
    }
}

TEST(stas_uniform_pair_and_invalid_rank) {
    auto p = prepare(4);
    append(p, {r(2, 4), u(6, peer | 56), u(7, peer), r(4, 77), narrow});
    auto result = run(p, sm100, 1, nullptr, false, RaceMode::kReport, 2, 2);
    ok(result);
    CHECK_EQ(word(result.ctas.at(1).shared, 64, 4), 77u);
    CHECK_EQ(result.ctas.at(1).mbarriers.at(0).phase, 1u);
    p = prepare(4);
    append(p, {r(2, peer | 64), r(3, 0), r(4, 77), stas});
    CHECK(run(p, sm100, 1, nullptr, false, RaceMode::kReport, 2, 2).fault.has_value());
}

TEST(redas_atomic_completion) {
    for (auto arch : {sm90, sm100, sm120}) {
        for (bool delayed : {false, true}) {
            auto p = prepare(16);
            append(p, {r(2, 64), r(3, 0), r(4, ~0u), r(5, 2),
                       with(redas, 2ull << 9), with(redas, 2ull << 9)});
            auto result = run(p, arch, 1, nullptr, delayed, RaceMode::kReport, 2, 2);
            const auto& c = ok(result);
            CHECK_EQ(c.mbarriers.at(0).phase, 1u);
            CHECK_EQ(word(c.shared, 64), 0x5fffffffeull);
            CHECK(result.race_reports.empty());
            p = prepare(4);
            append(p, {r(2, 64), r(3, 0), r(4, ~5u), with(redas, (1ull << 9) | (1ull << 23))});
            auto signed_min = run(p, arch, 1, nullptr, delayed, RaceMode::kReport, 2, 2);
            CHECK_EQ(word(ok(signed_min).shared, 64, 4), ~5u);
        }
    }
}

TEST(sm120_multicast_uses_the_runtime_helper_only) {
    // The SM100 ptxas words decode on SM120, but the native MULTICAST
    // modifier is not how CUDA compilers lower this PTX on SM120.
    constexpr Word128 linear{0x000000060a0073ba, 0x0045d80008000a04};
    for (const auto op : {linear, tile_multi}) {
        auto data = map2d(4, 1, 4, 1);
        auto p = prepare(16);
        append(p, {u(4, 0x00030001), u(6, 128), u(7, 0),
                   u(8, 128), u(9, 0), u(10, 0), u(11, 0), u(12, 0x00030000),
                   u(16, 0), u(17, 0), skip_peer, op});
        const auto result = run(p, sm120, 1, &data, false, RaceMode::kReport, 2, 2);
        CHECK(result.fault);
        if (result.fault) CHECK(result.fault->kind() == FaultKind::kUnsupportedInstruction);
        for (const auto& target : result.ctas) {
            CHECK_EQ(word(target.shared, 128, 4), 0u);
            CHECK_EQ(target.mbarriers.at(0).phase, 0u);
        }
    }
}

TEST(tensor_multicast_targets_and_pair_parity) {
    // Only rank zero issues. A copy to each odd rank signals its own
    // barrier for 1CTA or the corresponding even CTA's barrier for 2CTA.
    for (auto arch : {sm90, sm100}) {
        for (bool pair : {false, true}) {
            if (pair && arch == sm90) continue;
            auto data = map2d(4, 1, 4, 1);
            auto p = prepare(16);
            auto op = pair ? with(tile_multi, 1ull << 21) : tile_multi;
            append(p, {u(8, 128), u(9, 0), u(10, 0), u(11, 0), u(12, 0x000a0000),
                       u(16, 0), u(17, 0), skip_peer, op});
            auto result = run(p, arch, 1, &data, true, RaceMode::kReport, 4, 4);
            ok(result);
            for (const auto& target : result.ctas) {
                const bool odd = (target.cta_id & 1) != 0;
                CHECK_EQ(word(target.shared, 128, 4), odd ? 1u : 0u);
                CHECK_EQ(target.mbarriers.at(0).phase, odd != pair ? 1u : 0u);
            }
            CHECK(result.race_reports.empty());
        }
    }
}

TEST(multicast_can_finish_before_receivers_expect_bytes) {
    // Gluon emits a cluster barrier for initialization. Each destination
    // CTA can still reach its A1TR after a peer has finished multicasting.
    constexpr Word128 load{0x00008000ff087984, 0x000fca0000000a00}; // LDS.64 R8,[128]
    for (auto arch : {sm90, sm100}) {
        const Word128 poll{0x000000ffff0075a7,
                           arch == sm90 ? 0x001e0a0008000146ull : 0x001e0a0008001106ull};
        auto data = map2d(4, 1, 4, 1);
        auto p = init(1);
        append(p, {rank, with(lane0, 1ull << 52), release, arv, wait_cluster,
                   u(8, 128), u(9, 0), u(10, 0), u(11, 0), u(12, 0x000f0000),
                   u(16, 0), u(17, 0), skip_peer, tile_multi});
        p.insert(p.end(), 28, nop15);
        append(p, {r(2, 16), expect_arrive, poll, load});
        for (bool timed : {false, true}) {
            const auto result = run(p, arch, 1, &data, timed, RaceMode::kReport, 4, 4);
            ok(result);
            CHECK(result.race_reports.empty());
            for (const auto& target : result.ctas) {
                const auto& t = target.warps[0].threads[0];
                CHECK(t.pred[0]);
                CHECK_EQ(t.gpr[8], 1u);
                CHECK_EQ(target.mbarriers.at(0).phase, 1u);
                CHECK_EQ(target.mbarriers.at(0).pending_tx, 0);
            }
        }
    }
}

TEST(tensor_peer_barrier_has_independent_data_owner) {
    auto data = map2d(4, 1, 4, 1);
    auto p = prepare(16);
    append(p, {u(8, peer | 128), u(9, 0), u(10, 0), u(11, 0), u(16, 0), u(17, 0),
               skip_peer, with(load_tile, 1ull << 21)});
    auto result = run(p, sm100, 1, &data, true, RaceMode::kReport, 2, 2);
    ok(result);
    CHECK_EQ(word(result.ctas.at(0).shared, 128), 0u);
    CHECK_EQ(word(result.ctas.at(1).shared, 128, 4), 1u);
    CHECK_EQ(result.ctas.at(0).mbarriers.at(0).phase, 1u);
    CHECK_EQ(result.ctas.at(1).mbarriers.at(0).phase, 0u);
    p.back() = load_tile;  // 1CTA destination and barrier must agree
    CHECK(run(p, sm100, 1, &data, false, RaceMode::kOff, 2, 2).fault.has_value());
}

Program shared_copy(unsigned dst, unsigned signal) {
    auto p = prepare(16);
    append(p, {r(8, 11), r(9, 12), store0, u(8, 64), u(10, dst),
               u(11, signal), u(12, 1), skip_peer, copy_ss});
    return p;
}

TEST(remote_bulk_copy_completes_only_the_destination_and_profiles_both_ranges) {
    for (auto arch : {sm90, sm100, sm120}) {
        const auto k = kernel(shared_copy(peer | 128, peer), arch);
        LaunchEnv env;
        env.grid = env.cluster = {2, 1, 1};
        for (auto mode : {ExecutionMode::kFast, ExecutionMode::kPrecise, ExecutionMode::kMechanism}) {
            RunOptions options;
            options.mode = mode;
            options.model.l1tex = L1TexMode::kTraceOnly;
            auto result = Interpreter::run_result(k, env, options);
            ok(result);
            const auto& src = result.ctas.at(0);
            const auto& dst = result.ctas.at(1);
            CHECK_EQ(word(src.shared, 128), 0u);
            CHECK_EQ(word(dst.shared, 128), word(src.shared, 64));
            CHECK_EQ(word(dst.shared, 132, 4), 12u);
            CHECK_EQ(dst.mbarriers.at(0).phase, 1u);
            CHECK_EQ(src.mbarriers.at(0).phase, 0u);
            unsigned reads = 0, writes = 0;
            for (const auto& event : result.memory_events) {
                if (event.mnemonic != "UBLKCP") continue;
                CHECK(event.address_space == EventAddressSpace::kShared);
                CHECK_EQ(event.lane_ranges.size(), 1u);
                if (event.lane_ranges.empty()) continue;
                const auto& range = event.lane_ranges.front();
                CHECK_EQ(range.base, event.is_write ? 128u : 64u);
                CHECK_EQ(range.len, 16u);
                ++(event.is_write ? writes : reads);
            }
            CHECK_EQ(reads, 1u);
            CHECK_EQ(writes, 1u);
        }
    }
}

TEST(remote_bulk_copy_rejects_local_misaligned_and_mismatched_targets) {
    for (auto arch : {sm90, sm100, sm120}) {
        for (auto [dst, signal] : {std::pair{128u, 0u}, std::pair{peer | 128, 0u},
                                   std::pair{peer | 132, peer}, std::pair{peer | 1024, peer}}) {
            auto result = run(shared_copy(dst, signal), arch, 1, nullptr, true,
                              RaceMode::kReport, 2, 2);
            CHECK(result.fault);
            CHECK(result.race_reports.empty());
        }
    }
}

TEST(remote_bulk_reduce_updates_at_completion) {
    for (auto arch : {sm90, sm100}) {
        auto p = prepare(32);
        append(p, {r(8, 11), r(9, 12), store0, u(8, 64), u(10, peer | 128),
                   u(11, peer), u(12, 1), skip_peer, reduce_ss, skip_peer, reduce_ss});
        auto result = run(p, arch, 1, nullptr, true, RaceMode::kReport, 2, 2);
        ok(result);
        const auto& dst = result.ctas.at(1);
        CHECK_EQ(word(dst.shared, 128, 4), 22u);
        CHECK_EQ(word(dst.shared, 132, 4), 24u);
        CHECK_EQ(dst.mbarriers.at(0).phase, 1u);
    }
}

}  // namespace

int main() { return semu_test::run_all("cluster_ops"); }
