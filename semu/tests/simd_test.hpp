#pragma once

#include <semu/interpreter/fast.hpp>

#include "simd_fixture.hpp"
#include "test_framework.hpp"

namespace semu_test::simd {

inline constexpr semu::FastBackend backends[] = {semu::FastBackend::kSimd, semu::FastBackend::kLlvm};

inline void check_issues(const semu::FastExecutionStats& stats, semu::FastBackend backend,
                         std::uint64_t expected, std::uint64_t always_simd = 0) {
    const bool jit = backend == semu::FastBackend::kLlvm && semu::fast::llvm_available();
    CHECK_EQ(stats.jit_instructions, jit ? expected : 0);
    CHECK_EQ(stats.simd_instructions, always_simd + (jit ? 0 : expected));
}

}  // namespace semu_test::simd
