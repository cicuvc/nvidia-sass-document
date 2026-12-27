#pragma once
#include "llvm/CodeGen/Register.h"

namespace llvm {
class Function;
class MachineIRBuilder;
namespace SASS {
void lowerFP32Division(Function &F);
void buildSquareRoot32(MachineIRBuilder &B, Register Dst, Register X);
} // namespace SASS
} // namespace llvm
