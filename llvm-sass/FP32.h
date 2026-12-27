#pragma once
#include "llvm/CodeGen/Register.h"

namespace llvm {
class MachineIRBuilder;
namespace SASS {
void buildSquareRoot32(MachineIRBuilder &B, Register Dst, Register X);
} // namespace SASS
} // namespace llvm
