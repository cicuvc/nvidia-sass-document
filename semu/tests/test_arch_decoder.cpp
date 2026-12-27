// CPU-only. Test the three native opcode spaces and their shared typed IR.
#include <semu/decoder/decoder.hpp>
#include <cmath>  // May define NAN after isa_shapes.hpp was included.
#include <semu/decoder/decoded_access.hpp>

#include <isa_corpus.hpp>
#include <isa_corpus_sm90.hpp>
#include <isa_corpus_sm100.hpp>

#include <algorithm>
#include <array>
#include <cstdint>
#include <future>
#include <string_view>
#include <unordered_map>

#include "test_framework.hpp"

using namespace semu;

namespace {

using enum Architecture;

constexpr Word128 kUldc{0x00008a0000047ab9ULL, 0x000fc80000000800ULL};
constexpr Word128 kLdcu{0x00007300ff0577acULL, 0x000e6e0008000800ULL};
constexpr Word128 kLdtm{0x000000ff000079eeULL, 0x000fe20008040000ULL};
constexpr Word128 kHgmma{0x00000000000079f0ULL, 0x000fe20008700000ULL};

template <typename Word, std::size_t N>
void check_corpus(Architecture arch, const Word (&corpus)[N]) {
    const auto& decoder = Decoder::instance(arch);
    const auto variants = decoder.variants();
    CHECK(decoder.architecture() == arch);
    CHECK_EQ(variants.size(), N);
    std::unordered_map<std::string_view, const isa::Variant*> remaining;
    for (const auto& v : variants) {
        CHECK(remaining.emplace(isa::variant_class_name(v.variant_class), &v).second);
        const auto candidates = decoder.candidates(v.opcode);
        CHECK(std::find(candidates.begin(), candidates.end(), &v) != candidates.end());
        for (const auto* c : candidates) {
            CHECK(c >= variants.data() && c < variants.data() + variants.size());
            CHECK(c->opcode == v.opcode);
        }
    }
    for (const auto& w : corpus) {
        auto entry = remaining.find(w.cls);
        CHECK(entry != remaining.end());
        if (entry == remaining.end()) continue;
        auto result = decoder.decode(w.lo, w.hi);
        CHECK(result.is_unique());
        if (!result.is_unique()) {
            std::fprintf(stderr, "%s failed to decode\n", w.cls);
            continue;
        }
        const auto& inst = result.instruction();
        CHECK(inst.architecture == arch);
        CHECK(inst.shape_variant < isa::kNumVariants);
        const auto* actual = &isa::kVariants[inst.shape_variant];
        CHECK(actual >= variants.data() && actual < variants.data() + variants.size());
        CHECK(!actual->alternate);
        CHECK(entry->second->alternate || actual == entry->second);
        CHECK(inst.mnemonic == actual->mnemonic);
        CHECK(inst.variant_class == actual->variant_class);
        CHECK(inst.pipe == actual->pipe);
        CHECK(!decoder.disassemble(inst.word, true).empty());
        const auto& mf = shape::kShapeManifests[inst.shape_variant];
        CHECK(inst.n_ops == mf.n_ops);
        const auto copy = inst.clone();
        for (std::uint16_t i = 0; i < mf.n_ops; ++i) {
            const auto* op = shape::operand_field(inst.shape_variant, &inst, i);
            CHECK(op && static_cast<shape::OperandKind>(op->kind) == mf.ops[i].kind);
            const auto* slot = mf.ops[i].slot;
            CHECK(shape::op_lookup(inst, slot) == op);
            CHECK(shape::op_value(inst, slot) == shape::op_value(*copy, slot));
        }
        remaining.erase(entry);
    }
    CHECK(remaining.empty());
}

}  // namespace

TEST(target_decoders_are_isolated) {
    // Exercise initialization from multiple threads before touching any
    // instance on the main thread. No cross-architecture decode fallback.
    auto run = [](Architecture arch) {
        const auto& dec = Decoder::instance(arch);
        for (unsigned i = 0; i < 16; ++i) {
            if (dec.decode(kUldc).is_unique() != (arch == kSm90) ||
                dec.decode(kLdcu).is_unique() != (arch != kSm90) ||
                dec.decode(kHgmma).is_unique() != (arch == kSm90) ||
                dec.decode(kLdtm).is_unique() != (arch == kSm100)) return false;
        }
        return dec.candidates(8192).empty() && dec.candidates(65535).empty();
    };
    // Two first users of the same variant can arrive concurrently.
    auto h = std::async(std::launch::async, run, kSm90);
    auto h2 = std::async(std::launch::async, run, kSm90);
    auto b = std::async(std::launch::async, run, kSm100);
    auto g = std::async(std::launch::async, run, kSm120);
    CHECK(h.get());
    CHECK(h2.get());
    CHECK(b.get());
    CHECK(g.get());
    CHECK(&Decoder::instance() == &Decoder::instance(kSm120));
}

TEST(decode_plan_preserves_rejections_and_per_word_state) {
    // Both BMOV candidates fail, at distinct checks. A valid adjacent
    // spelling must remain valid when requests alternate on the same plan.
    constexpr Word128 invalid{0x0000000010007f55ULL, 0x000fe00000000000ULL};
    constexpr Word128 valid{0x0000000010007f55ULL, 0x000fe20000000000ULL};
    for (auto arch : {kSm90, kSm100, kSm120}) {
        const auto& dec = Decoder::instance(arch);
        for (int i = 0; i < 2; ++i) {
            auto bad = dec.decode(invalid);
            CHECK(bad.outcome() == DecodeOutcome::kIllegal);
            CHECK_EQ(bad.candidates().size(), 2u);
            if (bad.candidates().size() != 2) continue;
            CHECK(bad.candidates()[0].variant_class == "bmov_clear_barrier_");
            CHECK(bad.candidates()[0].reason ==
                  "discriminator clear = 0x0 not a valid CLEARONLY value");
            CHECK(bad.candidates()[1].variant_class == "bmov_clear_bd__Bd");
            CHECK(bad.candidates()[1].reason == "no TABLES_opex_0 row for value 0x10");
            auto good = dec.decode(valid);
            CHECK(good.is_unique());
            CHECK_EQ(good.candidates().size(), 1u);
            CHECK(!dec.disassemble(valid).empty());
        }
    }
}

TEST(all_native_classes_decode) {
    check_corpus(kSm90, corpus::sm90::kWords);
    check_corpus(kSm100, corpus::sm100::kWords);
    check_corpus(kSm120, corpus::kWords);
    CHECK_EQ(isa::kNumVariants, corpus::sm90::kNumCorpus + corpus::sm100::kNumCorpus +
                                  corpus::kNumCorpus);
    CHECK(Decoder::instance().variants().data() == isa::kVariants);
}

TEST(real_constant_loads) {
    // nvcc saxpy for sm_90/sm_100/sm_120. Bank and offset share the
    // ConstBankAddress0 expression, but the bank is only five bits wide.
    auto hopper = Decoder::instance(kSm90).decode(kUldc);
    CHECK(hopper.is_unique());
    if (hopper.is_unique()) {
        const auto& inst = hopper.instruction();
        CHECK(inst.mnemonic == isa::Mnemonic::kULDC);
        CHECK(shape::op_value(inst, "Sa_addr") == 0x228);
        CHECK(shape::op_value(inst, "URd") == 4);
    }
    for (auto arch : {kSm100, kSm120}) {
        const auto& dec = Decoder::instance(arch);
        const auto ld = dec.decode(kLdcu);
        CHECK(ld.is_unique() && ld.instruction().mnemonic == isa::Mnemonic::kLDCU);
        CHECK(ld.is_unique() && shape::op_value(ld.instruction(), "Sa_offset") == 0x398);
        const auto desc = dec.decode(0x00006b00ff0477acULL, 0x000e620008000a00ULL);
        CHECK(desc.is_unique() && shape::op_value(desc.instruction(), "Sa_offset") == 0x358);
    }
}

TEST(hopper_fused_constants) {
    // Checked against cuobjdump. Bound offsets are signed, bindless are
    // unsigned. Both have an implicit factor of four.
    struct Vec {
        Word128 word;
        shape::OperandKind kind;
        std::uint32_t bank;
        std::int32_t offset;
        const char* text;
    };
    using enum shape::OperandKind;
    constexpr Vec cases[] = {
        {{0x00c0840000027a02ULL, 0x000fc80000000f00ULL}, kConstant, 3, 0x210, "c[0x3][0x210]"},
        {{0x00ffff0000027a02ULL, 0x000fc80000000f00ULL}, kConstant, 3, -4, "c[0x3][-0x4]"},
        {{0x003fff0400027a02ULL, 0x000fc80008000f00ULL}, kBindlessConstant, 4, 65532, "cx[UR4][0xFFFC]"},
    };
    const auto& dec = Decoder::instance(kSm90);
    for (const auto& v : cases) {
        const auto r = dec.decode(v.word);
        CHECK(r.is_unique());
        if (!r.is_unique()) continue;
        const auto& d = r.instruction();
        CHECK(dynamic_cast<const shape::DecodedMOV3*>(&d) != nullptr);
        const auto* op = shape::op_lookup(d, "Sb");
        CHECK(op && shape::is_constant(*op));
        if (!op) continue;
        CHECK(static_cast<shape::OperandKind>(op->kind) == v.kind);
        CHECK_EQ(shape::constant_bank(*op), v.bank);
        CHECK_EQ(shape::constant_offset(*op), v.offset);
        CHECK(dec.disassemble(v.word).find(v.text) != std::string::npos);
    }
}

TEST(indexed_rf_is_distinct_from_a_direct_uniform_read) {
    for (auto arch : {kSm90, kSm100, kSm120}) {
        const auto& decoder = Decoder::instance(arch);
        auto read = decoder.disassemble({0x400327c78, 0xfca0008000f00});
        auto write = decoder.disassemble({0x1000057478, 0xfca0008000f00});
        CHECK(read.starts_with("MOV R50, R[UR4]"));
        CHECK(write.starts_with("MOV R[UR5], R16"));

        // Even when D/C are a four-word accumulator, each uses only one UR.
        auto mma = decoder.disassemble({0xc08067e79, 0xfca0008001800});
        CHECK(mma.starts_with("HMMA.16816.F32 R[UR6], {R8,R9,R10,R11}, {R12,R13}, R[UR6]"));
    }
}

TEST(uniform_guard_and_register) {
    const auto& hopper = Decoder::instance(kSm90);
    const Word128 word{0x00c0840000029ab9ULL, 0x000fc80000000800ULL};
    const auto r = hopper.decode(word);
    CHECK(r.is_unique());
    if (r.is_unique()) {
        const auto& d = r.instruction();
        CHECK(d.guard_uniform && d.guard_pred == 1 && d.guard_not);
        const auto text = hopper.disassemble(word, true);
        CHECK(text.starts_with("@!UP1 ULDC"));
        CHECK(text.find("UP1", 5) == std::string::npos);
    }

    // Identical IMAD encoding. UR63 is URZ on Hopper but a real UR on
    // Blackwell. Surface a single URZ sentinel in the typed IR.
    const Word128 imad{0x0000003f09097c24ULL, 0x001fe2000f8e0200ULL};
    for (auto arch : {kSm90, kSm100, kSm120}) {
        const auto result = Decoder::instance(arch).decode(imad);
        CHECK(result.is_unique());
        if (!result.is_unique()) continue;
        CHECK(!result.instruction().guard_uniform);
        CHECK(shape::op_value(result.instruction(), "URb") == (arch == kSm90 ? 255 : 63));
    }
}

int main() {
    return semu_test::run_all("arch-decoder");
}
