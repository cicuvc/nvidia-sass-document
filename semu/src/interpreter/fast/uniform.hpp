#pragma once

#include <array>
#include <cstdint>
#include <optional>

namespace semu {
class DecodedInstruction;
struct WarpState;

namespace fast {

// One unguarded operation with a uniform destination. Only read-first
// and reduction operations depend on the active lanes.
struct UniformOp {
    enum class Code : std::uint8_t {
        kMove, kAdd, kAdd64, kMad, kMadSigned64, kMadUnsigned64,
        kLea, kLeaHigh, kLeaSignedHigh, kShiftRight, kShiftSigned,
        kLut, kExtend, kExtendSigned, kReadFirst, kReduceSum,
    };
    static constexpr std::uint8_t kImmediate = 254;
    static constexpr std::uint8_t kZero = 255;
    std::uint64_t literal = 0;
    std::array<std::uint8_t, 3> src{kZero, kZero, kZero};
    std::uint8_t dst = kZero, aux = 0;  // shift, LUT, wrap flag or lane GPR
    Code code = Code::kMove;
    std::uint8_t carry_in = 7, carry_out = 7;  // UPT, input bit 3 encodes inversion

    static std::optional<UniformOp> lower(const DecodedInstruction&);
    bool reads_lanes() const { return code == Code::kReadFirst || code == Code::kReduceSum; }
    void execute(WarpState&, std::uint32_t mask) const;
};

}  // namespace fast
}  // namespace semu
