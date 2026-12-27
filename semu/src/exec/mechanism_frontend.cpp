// Demand instruction fetch model. Measured capacities, sharing assumptions
// and replacement-policy limits are documented in docs/INSTRUCTION_FETCH.md.
#include "mechanism_frontend.hpp"

#include <algorithm>

#include <semu/decoder/decoded_access.hpp>
#include <semu/decoder/shape_in.hpp>

namespace semu::mechanism_detail {

bool InstructionFrontend::Set::contains(Tag line) const {
    return std::find(tags.begin(), tags.begin() + size, line) != tags.begin() + size;
}

// Most recently used first. Hardware victim selection is unresolved.
// Return whether inserting a distinct line displaced a resident line.
bool InstructionFrontend::Set::touch(Tag line, unsigned capacity) {
    const auto end = tags.begin() + size;
    auto pos = std::find(tags.begin(), end, line);
    const bool insert = pos == end;
    const bool replaced = insert && size >= capacity;
    size = std::min(size + insert, capacity);
    pos = std::min(pos, tags.begin() + size - 1);
    std::move_backward(tags.begin(), pos, pos + 1);
    tags[0] = line;
    return replaced;
}

InstructionFrontend::InstructionFrontend(Architecture arch, Tag base,
                                         InstructionFetchReport& report)
    : base_(base), gb202_(arch == Architecture::kSm120), report_(report) {
    report_.sets = gb202_ ? 32 : arch == Architecture::kSm90 ? 64 : 16;
    report_.sms_per_cache = gb202_ ? 2 : 1;
}

Fetch InstructionFrontend::preview(const FetchCursor& cursor, unsigned sm,
                                   unsigned subcore, Tag pc) const {
    using enum InstructionSource;
    const Tag address = base_ + pc;
    const Tag line = address >> 7;
    const auto owner = local_.find(sm);
    const bool active = cursor.valid && owner != local_.end() &&
                        cursor.generation == owner->second.generation;
    const bool straight = active && address == cursor.address + 16;
    if (straight && line == (cursor.address >> 7)) return {address, kSequential};
    Fetch f{address, kMiss, active && !straight, (cursor.address & 127) == 112};
    if (f.target) {
        const auto& stream = owner->second.targets[subcore];
        if (!stream.empty() && stream[line % stream.size()].contains(line)) {
            f.source = kTarget;
            return f;
        }
    }
    const auto cache = caches_.find(sm / report_.sms_per_cache);
    if (cache != caches_.end() && cache->second[line % report_.sets].contains(line))
        f.source = kIcc;
    return f;
}

void InstructionFrontend::commit(FetchCursor& cursor, const Fetch& f,
                                 const MechanismIssue& event, const DecodedInstruction& inst) {
    using enum InstructionSource;
    const unsigned domain = event.sm / report_.sms_per_cache;
    const auto line = f.address >> 7;
    auto& local = local_[event.sm];
    cursor = {f.address, local.generation, true};
    report_.wait_cycles += event.fetch_wait;
    if (f.target) {
        auto& stream = local.targets[event.subcore];
        if (stream.empty()) stream.resize(gb202_ ? 1 : 16);
        // Rings that jump from the last instruction slot show a smaller
        // effective window on GB202. Mixed layouts are an estimate.
        stream[line % stream.size()].touch(line, gb202_ ? (f.late_jump ? 9 : 12) : 16);
        ++report_.target_probes;
    }
    if (f.source == kSequential) ++report_.sequential;
    else if (f.source == kTarget) ++report_.target_hits;
    else {
        auto& cache = caches_[domain];
        if (cache.empty()) cache.resize(report_.sets);
        report_.evictions += cache[line % report_.sets].touch(line);
        if (f.source == kIcc) ++report_.hits;
        else ++report_.misses;
    }

    if (!event.mask || inst.mnemonic != isa::Mnemonic::kCCTL ||
        shape::slot_value(inst, "cache") != 3) return;
    const auto op = shape::slot_value(inst, "cop");
    if (op != 4 && op != 6) return;  // CCTL.I.IVALL and IVALLP
    // Invalidate the local target streams and warp windows. Remove the
    // backing domain's tags, leaving any other SM's private windows intact.
    for (auto& stream : local.targets) stream.clear();
    ++local.generation;
    caches_.erase(domain);
    ++report_.invalidations;
}

}  // namespace semu::mechanism_detail
