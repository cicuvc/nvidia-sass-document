#pragma once
#include "llvm/CodeGen/Register.h"

namespace llvm {
class Function;
class MachineIRBuilder;
class MachineInstr;
namespace SASS {
void lowerFP32Division(Function &F);
void buildSquareRoot32(MachineIRBuilder &B, Register Dst, Register X);
void buildDoubleMath(MachineIRBuilder &B, MachineInstr &I);
} // namespace SASS
} // namespace llvm
