#pragma once

#include <string_view>

#include "isa_data.hpp"

namespace semu {

// Shared by the manifest and interpreter. Decoder alternatives may resolve
// to a different canonical mnemonic and are annotated separately.
constexpr bool has_handler(isa::Mnemonic mnemonic, Architecture arch) {
    switch (mnemonic) {
#define SEMU_OP(name, call) case isa::Mnemonic::k##name: return true;
#define SEMU_ARCH_OP(name, target, call) case isa::Mnemonic::k##name: return arch == Architecture::target;
#include "ops.inc"
#undef SEMU_ARCH_OP
#undef SEMU_OP
        default: return false;
    }
}

constexpr bool cuda_array_op(isa::Mnemonic m) {
    using enum isa::Mnemonic;
    return m == kTEX || m == kTLD || m == kTLD4 || m == kTXD || m == kTXQ ||
           m == kSULD || m == kSUST || m == kSURED || m == kSUATOM;
}

constexpr bool cuda_array_variant(std::string_view name) {
    return name == "tex_urc_" || name == "tld_urc_" || name == "tld4_urc_" ||
           name == "txd_urc_" || name == "txq_urc_" || name == "suld_d_urc_" ||
           name == "suld_p_urc_" || name == "sust_d_urc_" || name == "sust_p_urc_" ||
           name == "sured_urc_" || name == "suatom_urc_";
}

}  // namespace semu
