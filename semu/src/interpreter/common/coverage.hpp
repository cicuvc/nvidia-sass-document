#pragma once

#include "isa_data.hpp"

namespace semu {

// Shared by the manifest and interpreter. Decoder alternatives may resolve
// to a different canonical mnemonic and are annotated separately.
constexpr bool has_handler(isa::Mnemonic mnemonic) {
    switch (mnemonic) {
#define SEMU_OP(name, call) case isa::Mnemonic::k##name: return true;
#include "ops.inc"
#undef SEMU_OP
        default: return false;
    }
}

}  // namespace semu
