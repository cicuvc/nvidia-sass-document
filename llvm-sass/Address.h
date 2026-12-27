#pragma once
#include "llvm/CodeGen/Register.h"
#include <optional>

namespace llvm {
class MachineRegisterInfo;
namespace SASS {
bool hasBinding(Register R, const MachineRegisterInfo &MRI);

struct ScaledIndex {
  Register Idx;
  int64_t Scale;
  bool Signed;
  int64_t Offset;
};

std::optional<ScaledIndex> matchScaledIndex(Register Index,
                                            MachineRegisterInfo &MRI);
} // namespace SASS
} // namespace llvm
