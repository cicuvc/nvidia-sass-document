#pragma once

#include <array>
#include <cstdint>
#include <unordered_map>
#include <vector>

#include <semu/exec/mechanism.hpp>

namespace semu::mechanism_detail {

// Per-warp instruction window and a side-effect-free candidate lookup.
// A ready_cycle preview must never warm a cache or consume a victim.
struct FetchCursor {
    std::uint64_t address = 0;
    std::uint64_t generation = 0;
    bool valid = false;
};

struct Fetch {
    std::uint64_t address;
    InstructionSource source;
    bool target = false;
    bool late_jump = false;
};

class InstructionFrontend {
    using Tag = std::uint64_t;
    struct Set {
        std::array<Tag, 16> tags{};
        unsigned size = 0;
        bool contains(Tag line) const;
        bool touch(Tag line, unsigned capacity = 16);
    };
    // H100 and B200 target streams have an equal-index period of 2 KiB.
    // GB202's small target store is modeled as one set per stream.
    struct Local {
        std::uint64_t generation = 0;
        std::array<std::vector<Set>, 4> targets;
    };

public:
    InstructionFrontend(Architecture arch, Tag base, InstructionFetchReport& report);
    Fetch preview(const FetchCursor& cursor, unsigned sm, unsigned subcore, Tag pc) const;
    void commit(FetchCursor& cursor, const Fetch& fetch, const MechanismIssue& event,
                const DecodedInstruction& inst);

private:
    const Tag base_;
    const bool gb202_;
    InstructionFetchReport& report_;
    std::unordered_map<unsigned, Local> local_;
    std::unordered_map<unsigned, std::vector<Set>> caches_;
};

}  // namespace semu::mechanism_detail
