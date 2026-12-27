#pragma once

#include <semu/context/backend_resources.hpp>
#include <semu/interpreter/interpreter.hpp>

namespace semu {

// Synchronous Context adapter. Use a separate instance for each independently
// launching host thread. Context supplies the global allocations, parameter
// bank and shared size. Other borrowed RunOptions resources (fabric, arrays,
// timing overrides) must be alive whenever the backend is used.
class InterpreterBackend final : public IBackendWithResources {
public:
    explicit InterpreterBackend(RunOptions options = {});

    const char* name() const override { return "interpreter"; }
    BackendResources resources() const override;
    void bind_runtime(IRuntimeServices* services) override { runtime_ = services; }
    Status launch(const BackendLaunchRequest& request) override;

    // Valid until the next call into this backend. Failed execution still
    // records a detailed fault. Errors caught by Context before dispatch
    // leave the previous result untouched.
    const InterpreterResult* last_result() const {
        return previous_ ? &*previous_ : nullptr;
    }

private:
    RunOptions options_;
    IRuntimeServices* runtime_ = nullptr;
    std::optional<InterpreterResult> previous_;
};

}  // namespace semu
