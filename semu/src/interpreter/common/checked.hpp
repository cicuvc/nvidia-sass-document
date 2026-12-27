#pragma once

#include <cstdint>

namespace semu {

inline bool checked_mul4(std::int64_t a, std::int64_t* out) {
    // a * 4 with overflow check.
    if (a > INT64_MAX / 4 || a < INT64_MIN / 4) return false;
    *out = a * 4;
    return true;
}
inline bool checked_add(std::int64_t a, std::int64_t b, std::int64_t* out) {
    if ((b > 0 && a > INT64_MAX - b) || (b < 0 && a < INT64_MIN - b))
        return false;
    *out = a + b;
    return true;
}
// Checked `unsigned base + signed offset` (memory addresses; never wraps).
inline bool checked_add(std::uint64_t base, std::int64_t offset,
                 std::uint64_t* out) {
    if (offset >= 0) {
        const std::uint64_t d = static_cast<std::uint64_t>(offset);
        if (base > UINT64_MAX - d) return false;
        *out = base + d;
    } else {
        const std::uint64_t mag =
            static_cast<std::uint64_t>(-(offset + 1)) + 1;
        if (base < mag) return false;
        *out = base - mag;
    }
    return true;
}
// Checked unsigned + unsigned (never wraps).  Used to combine a GPR base with
// a uniform base where the sum could exceed 2^64 (High-2); silent wrap would
// fabricate a wrong (usually low) address.
inline bool checked_uadd(std::uint64_t a, std::uint64_t b, std::uint64_t* out) {
    if (a > UINT64_MAX - b) return false;
    *out = a + b;
    return true;
}

}  // namespace semu
