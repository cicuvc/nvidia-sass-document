#pragma once

#include <optional>
#include <vector>

#include <semu/interpreter/fast.hpp>

#include "global.hpp"

namespace semu::fast {

// A straight-line program whose full warps compute identical values and
// then elect exactly one thread to perform the only store. The caller must
// own a fresh, independent CTA with no observers and no retained snapshot.
class CtaBroadcast {
public:
    static std::optional<CtaBroadcast> lower(const Kernel&, const LaunchEnv&, const RunOptions&,
                                              MemoryService* = nullptr);
    // Initial and partial-tile assignments use their original grid ID.
    unsigned grid_id(unsigned ticket) const;
    unsigned issues() const { return issues_; }

    // On decline, no store, register change or issue count is committed.
    bool execute(CtaState&, const Program&, const LaunchEnv&, MemoryService&,
                 FastExecutionStats&) const;

private:
    // Pure uniform integer instructions run through the common scalar
    // handlers. Other spans reuse the ordinary vector plan and its JIT.
    struct Step {
        unsigned pc, words;
        const DecodedInstruction* uniform;
    };
    std::vector<Step> steps_;
    unsigned workers_ = 0, end_ = 0;
    unsigned issues_ = 0;
    unsigned survivor_ = 0;
    unsigned predicate_ = 0;
    bool keep_set_ = false;
    GlobalOp store_{};
};

}  // namespace semu::fast
