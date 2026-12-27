#pragma once

#include <semu/interpreter/interpreter.hpp>
#include <stdexcept>

#include "test_framework.hpp"

namespace semu_test {

inline constexpr std::array targets{semu::Architecture::kSm90, semu::Architecture::kSm100,
                                    semu::Architecture::kSm120};
inline constexpr semu::Word128 exit_word{0x794d, 0x000fea0003800000};
inline constexpr semu::Word128 mov(unsigned reg, std::uint32_t value) {
    return {0x7802 | (std::uint64_t{reg} << 16) | (std::uint64_t{value} << 32),
            0x000fca0000000f00};
}

// Use real ISA words in CPU tests so failures in shape selection, operand
// modifiers, guard bits or destination groups are visible in execution.
inline semu::Kernel program(semu::Architecture arch, std::initializer_list<semu::Word128> words) {
    semu::Kernel k;
    k.architecture = arch;
    k.symbol_name = "fixture";
    for (const auto& word : words) {
        const auto result = semu::Decoder::instance(arch).decode(word);
        if (!result.is_unique())
            throw std::runtime_error("fixture decode failed in sm" +
                std::to_string(unsigned(arch)) + " at byte " + std::to_string(k.text_size));
        auto& w = k.predecoded.emplace_back();
        w.lo = word.lo;
        w.hi = word.hi;
        w.inst = result.instruction().clone();
        w.pc = w.inst->pc = k.text_size;
        w.unique = true;
        k.text_size += 16;
    }
    return k;
}

struct WarpFixture {
    semu::Kernel kernel;
    semu::Interpreter engine;
    semu::WarpState& w;

    WarpFixture(semu::Architecture arch, std::initializer_list<semu::Word128> words,
                semu::LaunchEnv env = {}, semu::RunOptions options = {})
        : kernel(program(arch, words)), engine(kernel, env, 1024, options),
          w(engine.ctas().at(0).warps.at(0)) {}

    void step(unsigned count = 1) {
        for (unsigned i = 0; i < count; ++i) {
            semu::StepGroupFrame frame;
            if (!engine.step_group(&frame, nullptr, nullptr) || frame.fault)
                throw std::runtime_error(frame.fault ? frame.fault->describe() : "no runnable warp");
        }
    }
};

}  // namespace semu_test
