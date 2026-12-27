#pragma once

#include <semu/interpreter/interpreter.hpp>

namespace semu {

inline std::uint32_t resolve_sr(SpecialReg sr, int lane, int warp_id, int cta_id,
                         const LaunchEnv& env) {
    const int tid = warp_id * kLanesPerWarp + lane;
    switch (sr) {
        case SpecialReg::kLaneid: return static_cast<std::uint32_t>(lane);
        case SpecialReg::kTidX:
            return static_cast<std::uint32_t>(tid % env.block[0]);
        case SpecialReg::kTidY:
            return static_cast<std::uint32_t>((tid / env.block[0]) %
                                              env.block[1]);
        case SpecialReg::kTidZ:
            return static_cast<std::uint32_t>(tid / (env.block[0] *
                                                     env.block[1]));
        case SpecialReg::kCtaidX: return static_cast<std::uint32_t>(cta_id % env.grid[0]);
        case SpecialReg::kCtaidY: return static_cast<std::uint32_t>((cta_id / env.grid[0]) % env.grid[1]);
        case SpecialReg::kCtaidZ: return static_cast<std::uint32_t>(cta_id / (std::uint64_t{env.grid[0]} * env.grid[1]));
        case SpecialReg::kNtidX: return env.block[0];
        case SpecialReg::kNtidY: return env.block[1];
        case SpecialReg::kNtidZ: return env.block[2];
        case SpecialReg::kNctaidX: return env.grid[0];
        case SpecialReg::kNctaidY: return env.grid[1];
        case SpecialReg::kNctaidZ: return env.grid[2];
        case SpecialReg::kLaneMaskEq: return 1u << lane;
        case SpecialReg::kLaneMaskLt: return (1u << lane) - 1;
        case SpecialReg::kLaneMaskLe: return (2u << lane) - 1;
        case SpecialReg::kLaneMaskGt: return ~((2u << lane) - 1);
        case SpecialReg::kLaneMaskGe: return ~((1u << lane) - 1);
        case SpecialReg::kClock: return 0;
        case SpecialReg::kWarpId: return static_cast<std::uint32_t>(warp_id);
        case SpecialReg::kWarpSize: return kLanesPerWarp;
        case SpecialReg::kSmemBase: return 0;
        case SpecialReg::kSmId: return static_cast<std::uint32_t>(env.sm_id);
        default: return 0;
    }
}

}  // namespace semu
