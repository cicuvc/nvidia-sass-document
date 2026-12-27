#include "plan.hpp"

#include <algorithm>
#include <cstdlib>
#include <memory>
#include <mutex>
#include <optional>
#include <unordered_set>
#include <utility>

#include <isa_manifest.hpp>

namespace semu::decoder {
namespace {

// Keep the encoding reader's base-0 literal rules. A partial parse is not
// enough to identify a pinned table argument or numeric star slot.
std::optional<std::int64_t> number(const std::string& s) {
    char* end = nullptr;
    auto result = std::strtoll(s.c_str(), &end, 0);
    if (end == s.c_str() || *end) return std::nullopt;
    return result;
}

constexpr std::array<std::string_view, 4> kAttributes{"negate", "absolute", "not", "invert"};
constexpr std::array<const char*, 4> kSuffixes{"_negated", "_abs", "_not", "_invert"};

std::string slot_key(const std::string& arg) {
    auto at = arg.find('@');
    if (at == std::string::npos) return arg;
    for (unsigned i = 0; i < kAttributes.size(); ++i) {
        if (arg.substr(at + 1) == kAttributes[i]) return arg.substr(0, at) + kSuffixes[i];
    }
    return arg.substr(0, at);
}

// The symbol table is needed only during binding. Every string_view stored
// in the final plan refers to the generated ISA or shape tables.
struct Builder {
    const IsaData& data;
    const isa::Variant& v;
    DecodePlan plan;
    std::unordered_map<std::string, ValueId> ids;
    std::unordered_set<std::string> table_args;

    Builder(const IsaData& data, const isa::Variant& v) : data(data), v(v) {
        plan.size = v.nfields + 1;
    }

    ValueId assign(const std::string& key) {
        auto [it, created] = ids.try_emplace(key, plan.size);
        if (created) ++plan.size;
        return it->second;
    }

    ValueId lookup(const std::string& key) const {
        auto it = ids.find(key);
        return it == ids.end() ? 0 : it->second;
    }

    ValueId physical(std::string_view name, bool skip_table = false) const {
        for (ValueId i = 0; i < v.nfields; ++i) {
            if (skip_table && v.fields[i].rhs_kind == 6) continue;
            if (name == v.fields[i].name) return i + 1;
        }
        return 0;
    }

    void bind_table(FieldAction& op, const std::string& body, bool star);
    FieldAction action(const isa::Field& f);
    void bind_slot(const char* name, std::string_view type = {});
    DecodePlan build();
};

void Builder::bind_table(FieldAction& op, const std::string& body, bool star) {
    auto open = body.find('(');
    if (open == std::string::npos) return;
    auto name = body.substr(0, open);
    const auto* table = data.table(name);
    if (!table && !star) return;

    op.kind = FieldAction::Kind::kTable;
    op.index = plan.tables.size();
    auto& result = plan.tables.emplace_back();
    result.name = name;
    if (star && body.back() != ')') {
        result.error = "malformed star table fn " + body;
        return;
    }
    if (!table) {
        result.error = "no table " + name;
        return;
    }

    auto args = body.substr(open + 1);
    if (!args.empty() && args.back() == ')') args.pop_back();
    auto keys = split_row_args(args);
    if (!star) table_args.insert(keys.begin(), keys.end());
    for (std::uint32_t r = 0; r < table->n; ++r) {
        const auto encoded = number(table->out[r]);
        if (!encoded) continue;
        auto values = split_row_args(table->in[r]);
        // LDGMC and UBLKCP pin literal arguments in *TABLES_... . Filter
        // before indexing, as distinct rows can share the encoded value.
        if (star) {
            if (values.size() != keys.size()) continue;
            bool match = true;
            for (std::size_t a = 0; a < keys.size(); ++a) {
                auto literal = number(keys[a]);
                if (literal && number(values[a]) != literal) match = false;
            }
            if (!match) continue;
        }
        ReverseTable::Row row{static_cast<std::uint64_t>(*encoded), {}};
        for (std::size_t a = 0; a < std::min(keys.size(), values.size()); ++a) {
            if (star && number(keys[a])) continue;
            if (auto value = number(values[a])) {
                row.assignments.push_back({assign(slot_key(keys[a])), *value});
            }
        }
        result.rows.push_back(std::move(row));
    }
    // The first eligible row wins in the reference assembler.
    std::stable_sort(result.rows.begin(), result.rows.end(),
                     [](const auto& a, const auto& b) { return a.encoded < b.encoded; });
}

FieldAction Builder::action(const isa::Field& f) {
    using Kind = FieldAction::Kind;
    FieldAction op;
    std::string rhs(f.rhs);
    switch (f.rhs_kind) {
        case 0:  // scaled logical slot
        case 1:  // slot@attribute
            op.kind = Kind::kCopy;
            op.dest = assign(f.rhs_kind == 1 ? slot_key(rhs) : rhs);
            break;
        case 3:  // fixed literal
        case 4:  // reserved scoreboard field
            op.kind = Kind::kLiteral;
            op.literal = std::strtoll(f.rhs_kind == 4 && !rhs.empty() ? f.rhs + 1 : f.rhs,
                                      nullptr, 0);
            break;
        case 5: {  // *slot, pinned literal or reverse table
            std::string_view key(f.rhs);
            if (key.size() > 1) key.remove_prefix(1);
            if (key.starts_with('*')) key.remove_prefix(1);
            if (key.find('(') != std::string_view::npos) {
                bind_table(op, rhs.substr(1), true);
            } else if (auto literal = number(std::string(key))) {
                op.kind = Kind::kLiteral;
                op.literal = *literal;
            } else {
                op.kind = Kind::kCopy;
                op.dest = assign(std::string(key));
                op.name = key;
                // Only slots with a registered enum constrain a discriminator.
                for (std::uint16_t i = 0; i < v.nslots; ++i) {
                    if (key != v.slots[i].name) continue;
                    auto it = data.enums.find(v.slots[i].type);
                    if (it != data.enums.end()) op.discriminator = it->second;
                    break;
                }
            }
            break;
        }
        case 6:
            bind_table(op, rhs, false);
            break;
        case 7: {
            auto open = rhs.find('(');
            if (open == std::string::npos) break;
            auto fn = rhs.substr(0, open);
            auto body = rhs.substr(open + 1);
            if (!body.empty() && body.back() == ')') body.pop_back();
            auto args = split_row_args(body);
            if (fn == "VarLatOperandEnc" && !args.empty()) {
                op.kind = Kind::kCopy;
                op.dest = assign(args.front());
            } else if (fn == "IDENTICAL") {
                op.kind = Kind::kIdentical;
                op.index = plan.identical.size();
                auto& dests = plan.identical.emplace_back();
                for (const auto& key : args) dests.push_back(assign(key));
            } else if ((fn == "ConstBankAddress0" || fn == "ConstBankAddress2") &&
                       args.size() == 2) {
                // E.g. FFMA.RRC's physical Sb fields actually feed Sc.
                bool bank = std::string_view(f.name).ends_with("_bank");
                op.kind = !bank && fn == "ConstBankAddress2" ? Kind::kWordOffset : Kind::kCopy;
                op.dest = assign(args[bank ? 0 : 1]);
            }
            break;
        }
    }
    return op;
}

void Builder::bind_slot(const char* spelling, std::string_view type) {
    auto [it, fresh] = plan.slots.try_emplace(spelling);
    if (!fresh) return;
    auto& slot = it->second;
    const std::string name(spelling);
    for (std::size_t i = 0; i < slot.flags.size(); ++i) {
        slot.flags[i] = lookup(name + kSuffixes[i]);
    }

    // A FORMAT slot can live in a differently named field (e.g. NANOSLEEP
    // encodes *clear in nottid0). Prefer the RHS over a pinned namesake.
    // The immediate's width and scale follow the encoder's field_for rule.
    for (ValueId i = 0; i < v.nfields; ++i) {
        const auto& f = v.fields[i];
        std::string_view rhs(f.rhs);
        auto token = rhs.substr(0, rhs.find(' '));
        if (!slot.field && (name == f.name || token == name)) slot.field = &f;
        if (!slot.source && (rhs == name || token == name ||
            (f.rhs_kind == 5 && token.starts_with('*') && token.substr(1) == name))) {
            slot.source = i + 1;
        }
    }
    if (!slot.source) {
        slot.source = lookup(name);
        slot.fallback = physical(name, true);
        if (!slot.fallback) {
            slot.table_default = table_args.contains(name);
            if (!slot.table_default) slot.fallback = physical(name);
        }
    }
    if (!slot.field) {
        for (ValueId i = 0; i < v.nfields; ++i) {
            const auto& f = v.fields[i];
            std::string_view rhs(f.rhs);
            if (rhs.starts_with("ConstBankAddress") &&
                name.ends_with("_bank") != std::string_view(f.name).ends_with("_bank")) continue;
            if (rhs.find(name) != std::string_view::npos) {
                slot.field = &f;
                break;
            }
        }
    }
    using Kind = SlotBinding::Kind;
    if ((type == "C" || type == "CX") && name != "Sa") {
        // Hopper ALU constants occupy one typed position. Loads have
        // separate Sa components and do not pass through this packing.
        bool bound = type == "C";
        slot.kind = bound ? Kind::kBound : Kind::kBindless;
        slot.bank = lookup(bound ? name + "_bank" : "UR" + name.substr(1));
        slot.offset = lookup(name + (bound ? "_addr" : "_offset"));
    } else if (type == "SImm" || type == "RSImm") {
        slot.kind = Kind::kSigned;
    } else if (type == "UniformRegister" || type == "ZeroUniformRegister") {
        slot.kind = Kind::kUniform;
    }
}

DecodePlan Builder::build() {
    plan.fields.reserve(v.nfields);
    for (ValueId i = 0; i < v.nfields; ++i) plan.fields.push_back(action(v.fields[i]));
    plan.conditions.reserve(v.ncondslots);
    for (ValueId i = 0; i < v.ncondslots; ++i) plan.conditions.push_back(lookup(v.condslots[i]));
    plan.dst_wr_sb = physical("dst_wr_sb");
    plan.src_rel_sb = physical("src_rel_sb");
    plan.req_bit_set = physical("req_bit_set");
    plan.opex = physical("opex");
    plan.uniform_guard = lookup("UPg");
    plan.slots.reserve(v.nslots + 3);
    for (ValueId i = 0; i < v.nslots; ++i) bind_slot(v.slots[i].name, v.slots[i].type);
    const auto& manifest = shape::kShapeManifests[&v - isa::kVariants];
    for (ValueId i = 0; i < manifest.n_ops; ++i) bind_slot(manifest.ops[i].slot);
    if (v.mnemonic == isa::Mnemonic::kBAR) bind_slot("barname");
    bind_slot("Pg");
    bind_slot("UPg");
    return std::move(plan);
}

}  // namespace

const DecodePlan& plan_for(const IsaData& data, const isa::Variant& variant) {
    struct Entry {
        std::once_flag once;
        std::unique_ptr<const DecodePlan> plan;
    };
    static auto entries = std::make_unique<Entry[]>(isa::kNumVariants);
    auto& entry = entries[&variant - isa::kVariants];
    std::call_once(entry.once, [&] {
        entry.plan = std::make_unique<const DecodePlan>(Builder(data, variant).build());
    });
    return *entry.plan;
}

}  // namespace semu::decoder
