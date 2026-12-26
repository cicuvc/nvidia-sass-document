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
constexpr Word128 rank{0x0000000000147919, 0x000eca0000008800}; // S2R R20, SR_CgaCtaId
constexpr Word128 rank0_store{0x0000000206000986, 0x000fe4000c101904}; // @P0 STG.E [R6.64],R2
constexpr Word128 rank1_load{0x0000000406028981, 0x000e24000c1e1900}; // @!P0 LDG.E R2,[R6.64]
constexpr Word128 rank0_exit{0x000000000000094d, 0x000fca0003800000}; // @P0 EXIT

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

}  // namespace

int main() { return semu_test::run_all("cluster_ops"); }
