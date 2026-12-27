// Static instruction census. Read only little-endian SASS slots. Keep a
// count and one reproducible example per variant, even for very large DSOs.
#include <semu/core/capability.hpp>
#include <semu/decoder/decoder.hpp>
#include <semu/interpreter/interpreter.hpp>

#include <isa_data.hpp>

#include <array>
#include <cinttypes>
#include <cstdio>
#include <vector>

namespace {

struct Count {
    std::uint64_t total = 0;
    std::uint64_t first = 0;
    semu::Word128 word;
    bool handler = false;
};

std::uint64_t read_le64(const unsigned char* p) {
    std::uint64_t v = 0;
    for (unsigned i = 0; i < 8; ++i) v |= std::uint64_t{p[i]} << (8 * i);
    return v;
}

}  // namespace

int count_variants(semu::Architecture arch) {
    const auto& decoder = semu::Decoder::instance(arch);
    const auto variants = decoder.variants();
    const auto start = variants.data() - semu::isa::kVariants;
    // Keep padding separate. Failing to decode an all-zero slot has a
    // different interpretation from an unrecognized nonzero opcode.
    constexpr std::array extras{"zero", "illegal", "ambiguous"};
    std::vector<Count> counts(variants.size() + extras.size());
    std::uint64_t total = 0;
    std::array<unsigned char, 64 * 1024> buffer;
    while (auto n = std::fread(buffer.data(), 1, buffer.size(), stdin)) {
        if (n % 16 != 0) {
            std::fprintf(stderr, "semu_probe: truncated 16-byte instruction at slot %" PRIu64 "\n",
                         total + n / 16);
            return 2;
        }
        for (std::size_t pos = 0; pos < n; pos += 16, ++total) {
            auto p = buffer.data() + pos;
            semu::Word128 word{read_le64(p), read_le64(p + 8)};
            auto index = variants.size();
            if (word.lo || word.hi) {
                auto result = decoder.decode(word);
                if (result.is_unique()) {
                    const auto& inst = result.instruction();
                    index = inst.shape_variant - start;
                    if (!counts[index].total) counts[index].handler = semu::interpreter_handles(inst);
                } else {
                    index += result.outcome() == semu::DecodeOutcome::kIllegal ? 1 : 2;
                }
            }
            auto& row = counts[index];
            if (row.total++ == 0) {
                row.first = total;
                row.word = word;
            }
        }
    }
    if (std::ferror(stdin)) {
        std::perror("semu_probe: reading instructions");
        return 1;
    }

    const auto& entries = semu::CapabilityManifest::current(arch).entries();
    std::printf("{\"arch\":\"%s\",\"slots\":%" PRIu64 ",\"rows\":[",
                semu::architecture_info(arch).name.data(), total);
    bool first = true;
    for (std::size_t i = 0; i < counts.size(); ++i) {
        const auto& row = counts[i];
        if (!row.total) continue;
        const bool decoded = i < variants.size();
        std::printf("%s{\"kind\":\"%s\",\"count\":%" PRIu64 ",\"first\":%" PRIu64
                    ",\"lo\":\"0x%016" PRIx64 "\",\"hi\":\"0x%016" PRIx64 "\"",
                    first ? "" : ",", decoded ? "decoded" : extras[i - variants.size()],
                    row.total, row.first, row.word.lo, row.word.hi);
        first = false;
        if (decoded) {
            // Generated identifiers and enum spellings only. Dispatch and
            // the public capability can differ for experimental variants.
            const auto& entry = entries[i];
            std::printf(",\"mnemonic\":\"%s\",\"variant_class\":\"%s\","
                        "\"handler\":%s,\"state\":\"%s\"",
                        entry.mnemonic.c_str(), entry.variant_class.c_str(),
                        row.handler ? "true" : "false", semu::to_string(entry.state));
        }
        std::putchar('}');
    }
    std::puts("]}");
    return std::fflush(stdout) == 0 && !std::ferror(stdout) ? 0 : 1;
}
