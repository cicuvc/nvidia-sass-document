#include "test_mechanism_fixture.hpp"

namespace mechanism_test {
namespace {

constexpr Word128 invalidate_i{0xff00798f, 0x000fca000200c000};   // CCTL.I.IVALL
constexpr Word128 invalidate_ip{0xff00798f, 0x000fca000300c000};  // CCTL.I.IVALLP
constexpr Word128 invalidate_d{0xff00798f, 0x000fca0002000000};   // CCTL.IVALL
constexpr Word128 writeback_i{0xff00798f, 0x000fca000380c000};    // CCTL.I.WBALL

void step(Mechanism& model, WarpState& warp, unsigned sm, unsigned stream,
          DecodedInstruction& inst, std::uint64_t pc, bool success = true) {
    inst.pc = pc;
    const auto preview = model.ready_cycle(warp, sm, stream, inst);
    CHECK_EQ(model.ready_cycle(warp, sm, stream, inst), preview);
    model.begin(warp, sm, stream, pc, ~0u, inst);
    CHECK_EQ(model.current_cycle(), preview);
    if (auto f = model.issue(warp, ~0u)) throw std::runtime_error(f->to_report());
    model.finish(warp, success);
}

TEST(frontend_preview_abort_and_code_alignment) {
    for (auto arch : {sm90, sm100, sm120}) {
        auto opts = trace();
        opts.icache_miss_cycles = 11;
        Mechanism model(arch, opts, 112);  // first transfer straddles a line
        WarpState w;
        auto inst = decode(arch, nop);
        for (int i = 0; i < 4; ++i) CHECK_EQ(model.ready_cycle(w, 0, 0, *inst), 11u);
        CHECK_EQ(model.report().instruction_cache.misses, 0u);
        step(model, w, 0, 0, *inst, 0);
        step(model, w, 0, 0, *inst, 16);
        step(model, w, 0, 0, *inst, 32);
        step(model, w, 0, 0, *inst, 256, false);
        const auto& r = model.report();
        CHECK_EQ(r.issued, 3u);
        CHECK_EQ(r.instruction_cache.misses, 2u);
        CHECK_EQ(r.instruction_cache.sequential, 1u);
        CHECK_EQ(r.instruction_cache.wait_cycles, 22u);
        CHECK_EQ(r.issues.at(0).fetch_wait, 11u);
        CHECK_EQ(r.issues.at(2).fetch_wait, 0u);
        CHECK(r.issues.at(2).fetch == InstructionSource::kSequential);
        CHECK(r.to_json().find("\"fetch\":\"miss\"") != std::string::npos);
    }
}

TEST(frontend_icc_virtual_sets_and_sharing) {
    for (auto arch : {sm90, sm100, sm120}) {
        Mechanism model(arch, trace());
        auto inst = decode(arch, nop);
        const unsigned sets = arch == sm90 ? 64 : arch == sm100 ? 16 : 32;
        const auto& ic = model.report().instruction_cache;
        CHECK_EQ(ic.sets, sets);
        CHECK_EQ(ic.ways, 16u);
        CHECK_EQ(ic.line_bytes, 128u);
        // New actors force an ICC lookup, independent of target hits.
        unsigned stream = 0;
        auto fetch = [&](unsigned sm, std::uint64_t pc) {
            WarpState w;
            w.warp_id = stream++;
            step(model, w, sm, w.warp_id, *inst, pc);
        };
        for (unsigned i = 0; i < 16; ++i) fetch(0, i * sets * 128);
        fetch(0, 128);  // neighboring set
        CHECK_EQ(ic.evictions, 0u);
        fetch(0, 112);  // same 128-byte line as tag 0
        CHECK_EQ(ic.hits, 1u);
        fetch(0, 16 * sets * 128);
        CHECK_EQ(ic.evictions, 1u);
        fetch(0, 0);
        CHECK_EQ(ic.hits, 2u);  // replacement policy retains the MRU tag
        fetch(1, 0);
        fetch(2, 0);
        CHECK_EQ(ic.hits, arch == sm120 ? 3u : 2u);
        CHECK_EQ(ic.hits + ic.misses, model.report().issued);
        CHECK_EQ(ic.wait_cycles, 0u);
    }
}

// Address-controlled branch rings, with the jump at slot zero or seven.
InstructionFetchReport ring(Architecture arch, unsigned count, unsigned slot) {
    Mechanism model(arch, {});
    WarpState w;
    auto inst = decode(arch, nop);
    const unsigned stride = arch == sm120 ? 4096 : 2048;
    for (unsigned pass = 0; pass < 3; ++pass)
        for (unsigned line = 0; line < count; ++line)
            for (unsigned i = 0; i <= slot; ++i)
                step(model, w, 0, 0, *inst, line * stride + i * 16);
    const auto& ic = model.report().instruction_cache;
    CHECK_EQ(ic.target_probes, 3u * count - 1);
    CHECK_EQ(ic.hits + ic.misses + ic.target_hits + ic.sequential, model.report().issued);
    return ic;
}

TEST(frontend_branch_stream_capacity) {
    for (auto arch : {sm90, sm100}) {
        CHECK_EQ(ring(arch, 16, 0).target_hits, 31u);
        CHECK_EQ(ring(arch, 17, 0).target_hits, 0u);
    }
    CHECK_EQ(ring(sm120, 12, 0).target_hits, 23u);
    CHECK_EQ(ring(sm120, 13, 0).target_hits, 0u);
    CHECK_EQ(ring(sm120, 9, 7).target_hits, 17u);
    CHECK_EQ(ring(sm120, 10, 7).target_hits, 0u);
}

TEST(frontend_partition_and_invalidation_domains) {
    for (auto arch : {sm90, sm100, sm120}) {
        Mechanism model(arch, trace());
        auto inst = decode(arch, nop);
        auto clear = decode(arch, invalidate_i);
        WarpState a, b, sibling, peer;
        b.warp_id = 1;
        sibling.warp_id = 4;
        peer.warp_id = 8;
        auto jump = [&](WarpState& w, unsigned sm) {
            step(model, w, sm, w.warp_id, *inst, 0);
            step(model, w, sm, w.warp_id, *inst, 256);
            return model.report().issues.back().fetch;
        };
        using enum InstructionSource;
        CHECK(jump(a, 0) == kMiss);
        CHECK(jump(b, 0) == kIcc);       // different subcore
        CHECK(jump(sibling, 0) == kTarget);
        CHECK(jump(peer, 1) == (arch == sm120 ? kIcc : kMiss));
        step(model, a, 0, a.warp_id, *clear, 272);
        step(model, b, 0, b.warp_id, *inst, 272);
        CHECK(model.report().issues.back().fetch == kMiss);
        step(model, peer, 1, peer.warp_id, *inst, 272);
        CHECK(model.report().issues.back().fetch == kSequential);
        CHECK(jump(peer, 1) == kTarget);
        CHECK(jump(sibling, 0) == kIcc);
    }
}

TEST(frontend_predication_and_instruction_invalidation) {
    for (auto arch : {sm90, sm100, sm120}) {
        Fixture f(arch);
        f.issue(nop);
        f.issue(invalidate_i, 0);
        f.issue(invalidate_d);
        f.issue(writeback_i);
        const auto& ic = f.report().instruction_cache;
        CHECK_EQ(ic.invalidations, 0u);
        CHECK_EQ(ic.sequential, 3u);
        f.pc = 0;
        f.issue(nop);
        f.pc = 0;
        f.issue(nop);
        CHECK_EQ(ic.target_hits, 1u);
        f.issue(invalidate_i);
        f.pc = 0;
        f.issue(nop);
        CHECK_EQ(ic.target_hits, 1u);
        CHECK_EQ(ic.misses, 2u);
        f.issue(invalidate_ip);
        f.issue(nop);
        CHECK_EQ(ic.invalidations, 2u);
        CHECK_EQ(ic.misses, 3u);
    }
}

}  // namespace
}  // namespace mechanism_test
