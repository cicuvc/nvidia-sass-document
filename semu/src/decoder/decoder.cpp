#include <semu/decoder/decoder.hpp>

#include <algorithm>
#include <cinttypes>
#include <cstdio>
#include <stdexcept>
#include <string>
#include <vector>

#include "internal.hpp"
#include "isa_data.hpp"

namespace semu {

using decoder::IsaData;

// ---------------------------------------------------------------------------
// Compiled-in ISA lookup tables (built once from the generated data).
// ---------------------------------------------------------------------------
static IsaData build_isa_data(Architecture arch) {
    const auto tables = isa::target_data(arch);
    IsaData data;
    data.arch = arch;
    data.opcode_start = tables.opcode_start;
    for (std::uint32_t i = 0; i < tables.num_enums; ++i) {
        data.enums.emplace(tables.enums[i].name, &tables.enums[i]);
    }
    for (std::uint32_t i = 0; i < tables.num_tables; ++i) {
        data.tables.emplace(tables.tables[i].name, &tables.tables[i]);
    }
    return data;
}

static std::uint64_t extract_field(const isa::Field& f, Word128 w) {
    std::uint64_t val = 0;
    for (std::uint8_t i = 0; i < f.nranges; ++i) {
        const int hi = f.ranges[2 * i];
        const int lo = f.ranges[2 * i + 1];
        const int width = hi - lo + 1;
        const std::uint64_t mask = (width == 64)
                                       ? ~std::uint64_t{0}
                                       : ((std::uint64_t{1} << width) - 1);
        std::uint64_t part;
        if (lo >= 64) {
            part = (w.hi >> (lo - 64)) & mask;
        } else if (hi < 64) {
            part = (w.lo >> lo) & mask;
        } else {
            const int lo_w = 64 - lo;
            const std::uint64_t lo_mask = (lo_w == 64)
                                              ? ~std::uint64_t{0}
                                              : ((std::uint64_t{1} << lo_w) - 1);
            // hi_part << lo_w is UB when lo_w == 64 (lo == 0); in that case
            // width - lo_w <= 0 so the hi contribution is empty.
            std::uint64_t hi_part = 0;
            if (width - lo_w > 0 && width - lo_w < 64) {
                hi_part = w.hi & ((std::uint64_t{1} << (width - lo_w)) - 1);
            } else if (width - lo_w >= 64) {
                hi_part = w.hi;
            }
            part = ((w.lo >> lo) & lo_mask);
            if (lo_w < 64) {
                part |= hi_part << lo_w;
            }
        }
        // width == 64: the range is the whole field, so val must be 0;
        // shifting 0 by 64 is still UB, so assign instead.
        if (width >= 64) {
            val = part;
        } else {
            val = (val << width) | part;
        }
    }
    return val;
}

namespace {

bool build_decode_ctx(const isa::Variant& v, DecodeCtx& ctx, std::string& reject) {
    using Kind = decoder::FieldAction::Kind;
    const auto& plan = ctx.plan;
    for (std::uint16_t fi = 0; fi < v.nfields; ++fi) {
        const auto& f = v.fields[fi];
        auto raw = extract_field(f, ctx.word);
        auto val = static_cast<std::int64_t>(raw);
        ctx.values[fi + 1] = val;
        const auto& op = plan.fields[fi];
        char buf[160];
        switch (op.kind) {
            case Kind::kIgnore:
                break;
            case Kind::kLiteral:
                if (val != op.literal) {
                    const char* label = f.rhs_kind == 3 ? "fixed bit" :
                                        f.rhs_kind == 4 ? "reserved scoreboard" : "pinned";
                    std::snprintf(buf, sizeof(buf),
                                  "%s field %s = 0x%" PRIx64 " (expected 0x%" PRIx64 ")",
                                  label, f.name, raw, static_cast<std::uint64_t>(op.literal));
                    reject = buf;
                    return false;
                }
                break;
            case Kind::kCopy:
                if (const auto* e = op.discriminator) {
                    if (std::none_of(e->entries, e->entries + e->n,
                                     [val](const auto& item) { return item.value == val; })) {
                        std::snprintf(buf, sizeof(buf),
                                      "discriminator %s = 0x%" PRIx64 " not a valid %s value",
                                      op.name.data(), raw, e->name);
                        reject = buf;
                        return false;
                    }
                }
                if (f.rhs_kind == 0 && f.scale) val *= f.scale;
                ctx.values[op.dest] = val;
                break;
            case Kind::kWordOffset: {
                // ConstBankAddress2 encodes a signed displacement in words.
                auto sign = std::int64_t{1} << (f.width - 1);
                ctx.values[op.dest] = ((val ^ sign) - sign) * 4;
                break;
            }
            case Kind::kIdentical:
                for (auto id : plan.identical[op.index]) ctx.values[id] = val;
                break;
            case Kind::kTable: {
                const auto& table = plan.tables[op.index];
                auto row = std::lower_bound(table.rows.begin(), table.rows.end(), raw,
                    [](const auto& item, auto value) { return item.encoded < value; });
                if (row == table.rows.end() || row->encoded != raw) {
                    std::snprintf(buf, f.rhs_kind == 5 ? 128 : sizeof(buf),
                                  "no %s row for value 0x%" PRIx64, table.name.c_str(), raw);
                    reject = table.error.empty() ? buf : table.error;
                    return false;
                }
                for (const auto& a : row->assignments) ctx.values[a.dest] = a.value;
                break;
            }
        }
    }

    // Generated legality predicates use packed logical slots. Missing slots
    // are zero here, even if the corresponding physical field is present.
    if (v.check) {
        std::int64_t slots[isa::kMaxCondSlots];
        for (std::uint16_t k = 0; k < v.ncondslots; ++k) {
            slots[k] = ctx.read(plan.conditions[k]);
        }
        if (auto err = v.check(ctx.word, slots)) {
            reject = err->error_type;
            if (err->message && *err->message) {
                reject += ": ";
                reject += err->message;
            }
            return false;
        }
    }
    return true;
}

}  // namespace

std::string Decoder::disassemble(Word128 word, bool full) const {
    // A text request uses exactly the same uniqueness policy as execution.
    const auto result = decode(word);
    if (!result.is_unique()) return {};
    const auto& inst = result.instruction();
    const auto* v = &isa::kVariants[inst.shape_variant];
    DecodeCtx ctx(*data_, *v, word);
    std::string reason;
    if (!build_decode_ctx(*v, ctx, reason)) return {};
    return render_disasm_text(v, ctx, inst, full);
}

DecodeResult::DecodeResult(const DecodeResult& o)
    : outcome_(o.outcome_),
      instruction_(o.instruction_ ? o.instruction_->clone() : nullptr),
      candidates_(o.candidates_) {}

DecodeResult& DecodeResult::operator=(const DecodeResult& o) {
    if (this == &o) return *this;
    outcome_ = o.outcome_;
    instruction_ = o.instruction_ ? o.instruction_->clone() : nullptr;
    candidates_ = o.candidates_;
    return *this;
}

DecodeResult Decoder::decode(Word128 word) const {
    DecodeResult res;
    const std::uint16_t opc = opcode_of(word.lo, word.hi);
    const std::uint32_t start = data_->opcode_start[opc];
    const std::uint32_t end = data_->opcode_start[opc + 1];
    if (start == end) {
        res.outcome_ = DecodeOutcome::kIllegal;
        char buf[96];
        std::snprintf(buf, sizeof(buf),
                      "no variant for opcode 0x%X (bits [91]|[11:0])", opc);
        res.candidates_.push_back({"", buf});
        return res;
    }

    // The overwhelmingly common case is a single match. Only allocate a
    // list of matching names if a second variant also passes all checks.
    std::vector<CandidateRejection> matches;
    for (std::uint32_t i = start; i < end; ++i) {
        const auto& v = isa::kVariants[i];
        const char* name = isa::variant_class_name(v.variant_class);
        if (v.alternate) {
            res.candidates_.push_back({name, "alternate class (not a decode candidate)"});
            continue;
        }
        std::string reason;
        DecodeCtx ctx(*data_, v, word);
        auto inst = build_decode_ctx(v, ctx, reason)
                        ? render_instruction(&v, word, ctx) : nullptr;
        if (!inst) {
            res.candidates_.push_back({name, std::move(reason)});
        } else if (!res.instruction_) {
            res.instruction_ = std::move(inst);
        } else {
            if (matches.empty()) {
                matches.push_back({isa::variant_class_name(res.instruction_->variant_class), ""});
            }
            matches.push_back({name, ""});
        }
    }
    if (!matches.empty()) {
        res.outcome_ = DecodeOutcome::kAmbiguous;
        res.instruction_.reset();
        for (auto& r : res.candidates_) matches.push_back(std::move(r));
        res.candidates_ = std::move(matches);
    } else {
        res.outcome_ = res.instruction_ ? DecodeOutcome::kUnique : DecodeOutcome::kIllegal;
    }
    return res;
}

DecodeResult Decoder::decode(std::uint64_t lo, std::uint64_t hi) const {
    return decode(Word128{lo, hi});
}

std::vector<const isa::Variant*> Decoder::candidates(
    std::uint16_t opcode) const {
    std::vector<const isa::Variant*> out;
    if (opcode >= 8192) return out;
    const std::uint32_t start = data_->opcode_start[opcode];
    const std::uint32_t end = data_->opcode_start[opcode + 1];
    for (std::uint32_t i = start; i < end; ++i) {
        out.push_back(&isa::kVariants[i]);
    }
    return out;
}

std::span<const isa::Variant> Decoder::variants() const {
    const auto* index = data_->opcode_start;
    return {isa::kVariants + index[0], index[8192] - index[0]};
}

const Decoder& Decoder::instance() {
    return instance(Architecture::kSm120);
}

const Decoder& Decoder::instance(Architecture arch) {
    // Each immutable table is initialized lazily. No global target switch,
    // including when different hosts decode on concurrent worker threads.
    switch (arch) {
        case Architecture::kSm90: {
            static const IsaData data = build_isa_data(arch);
            static const Decoder decoder(arch, data);
            return decoder;
        }
        case Architecture::kSm100: {
            static const IsaData data = build_isa_data(arch);
            static const Decoder decoder(arch, data);
            return decoder;
        }
        case Architecture::kSm120: {
            static const IsaData data = build_isa_data(arch);
            static const Decoder decoder(arch, data);
            return decoder;
        }
    }
    throw std::invalid_argument("unsupported SASS architecture");
}

}  // namespace semu
