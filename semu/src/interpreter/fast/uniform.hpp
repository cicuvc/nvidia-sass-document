#pragma once

#include <array>
#include <cstdint>
#include <optional>

namespace semu {
class DecodedInstruction;
struct WarpState;

namespace fast {

// One unguarded scalar operation on uniform registers. A low ULEA can
// publish UP for a subsequent high word. Implicit constants stay scalar.
struct UniformOp {
    enum class Code : std::uint8_t {
        kMove, kAdd, kAdd64, kMad, kMadSigned64, kMadUnsigned64,
        kLea, kLeaHigh, kLeaSignedHigh, kShiftRight, kShiftSigned,
    };
    static constexpr std::uint8_t kImmediate = 254;
    static constexpr std::uint8_t kZero = 255;
    std::uint64_t literal = 0;
    std::array<std::uint8_t, 3> src{kZero, kZero, kZero};
    std::uint8_t dst = kZero, shift = 0;
    Code code = Code::kMove;
    std::uint8_t carry_in = 7, carry_out = 7;  // UPT, input bit 3 encodes inversion

    static std::optional<UniformOp> lower(const DecodedInstruction&);
    void execute(WarpState&) const;
};

}  // namespace fast
}  // namespace semu
