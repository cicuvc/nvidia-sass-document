#pragma once

#include <semu/context/context.hpp>

namespace semu {

// Optional extension to the v1 backend. Existing backends continue to use
// Context's allocation base and one shared window per CTA.
struct BackendResources {
    // Zero keeps the allocator default. This value is fixed at Context::create.
    std::uint64_t global_base = 0;
    std::uint32_t sm_count = 1;

    // An engine that simulates CTA storage internally can recycle it as
    // blocks retire. In that case Context provisions no shared windows,
    // shared_views is empty, and translate_shared cannot be used. The
    // engine owns all shared and distributed shared accesses in its model.
    // This never grants access to another backend's runtime allocations.
    bool private_cta_storage = false;
};

class IBackendWithResources : public IBackend {
public:
    static constexpr int kVersion = 1;
    virtual BackendResources resources() const = 0;
};

}  // namespace semu
