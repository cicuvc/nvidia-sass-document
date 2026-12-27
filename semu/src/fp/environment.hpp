#pragma once

#include <cfenv>
#include <cstdio>

namespace semu::fp {

// The host may enable FTZ, DAZ, nondefault rounding or floating-point
// exceptions. Start with the platform's default environment on each
// executing thread. Restore the complete environment, including flags,
// even after a fault or a failed attempt to set the default.
class HostEnvironment {
public:
    HostEnvironment() {
        saved_ = std::fegetenv(&original_) == 0;
        ready_ = saved_ && std::fesetenv(FE_DFL_ENV) == 0;
    }
    HostEnvironment(const HostEnvironment&) = delete;
    HostEnvironment& operator=(const HostEnvironment&) = delete;

    ~HostEnvironment() {
        if (saved_ && std::fesetenv(&original_) != 0)
            std::fputs("semu: failed to restore host floating-point environment\n", stderr);
    }

    bool ready() const { return ready_; }
    static constexpr auto error = "cannot initialize host floating-point environment";

private:
    std::fenv_t original_{};
    bool saved_ = false;
    bool ready_ = false;
};

}  // namespace semu::fp
