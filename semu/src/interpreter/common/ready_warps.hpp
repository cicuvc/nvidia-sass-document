#pragma once

#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

namespace semu {

struct CtaState;

namespace launch {

// Ordinary functional execution chooses by rank among *runnable* warps.
// Keep that order as warps suspend, exit or release a CTA rendezvous.
// The debugger and the timing scheduler still enumerate their candidates.
class ReadyWarps {
public:
    explicit ReadyWarps(std::span<CtaState> ctas);
    void reset();
    bool next(std::uint64_t& cursor, int& cta, int& warp,
              std::uint64_t& pc, std::uint32_t& mask);

private:
    struct Row {
        std::uint32_t ready;
        std::uint32_t suspended;
        std::size_t count;  // Fenwick tree of runnable warp counts by CTA
    };
    void update();

    std::span<CtaState> ctas_;
    std::vector<Row> rows_;
    const unsigned warps_;
    std::size_t count_;
    std::size_t previous_;
    unsigned previous_warp_, witness_;
};

}  // namespace launch
}  // namespace semu
