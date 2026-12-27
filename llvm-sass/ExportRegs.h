#pragma once

#include "SASS.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/Support/JSON.h"

namespace llvm::SASS {
// LLVM materializes fixed inline asm operands with COPYs on both sides.
// Make the intervals between each copy and the asm real pinned values, so
// coloring can reuse the same physical words elsewhere in the kernel.
class ExportRegs {
  const TargetRegisterInfo &TRI;
  const MachineRegisterInfo &MRI;
  json::Array &Pins;
  DenseMap<Register, std::string> Current;
  DenseMap<const MachineOperand *, std::string> Names;
  unsigned Next = 0;

public:
  json::Object Widths, Files;
  ExportRegs(const MachineFunction &MF, json::Array &Pins)
      : TRI(*MF.getSubtarget().getRegisterInfo()), MRI(MF.getRegInfo()),
        Pins(Pins) {}

  std::string physical(Register R) const {
    return std::string(isUniformRegister(R, MRI)  ? "UR"
                       : PredRegClass.contains(R) ? "P"
                                                  : "R") +
           std::to_string(TRI.getEncodingValue(R.asMCReg()));
  }
  void beginBlock() { Current.clear(); }
  void visit(const MachineInstr &MI) {
    if (!MI.isCopy() && !MI.isInlineAsm())
      return;
    // Read the incoming values before installing the definitions.
    DenseSet<Register> Inputs;
    for (const auto &MO : MI.operands()) {
      if (!MO.isReg() || !MO.getReg().isPhysical() || !MO.isUse())
        continue;
      Register R = MO.getReg();
      if (!Current.contains(R) || !Inputs.insert(R).second)
        fail(MI, "missing or repeated fixed inline SASS input");
      Names[&MO] = Current.lookup(R);
    }
    for (const auto &MO : MI.operands()) {
      if (!MO.isReg() || !MO.getReg().isPhysical() || !MO.isDef())
        continue;
      Register R = MO.getReg();
      std::string Name = "fixed" + std::to_string(Next++);
      Current[R] = Names[&MO] = Name;
      Pins.push_back(json::Object{{"reg", Name}, {"physical", physical(R)}});
    }
  }
  std::string name(const MachineOperand &MO) {
    Register R = MO.getReg();
    auto Name = R.isVirtual() ? "v" + std::to_string(R.virtRegIndex())
                              : Names.lookup(&MO);
    if (Name.empty())
      fail(*MO.getParent(), "unexpected physical register outside inline asm");
    if (isUniformRegister(R, MRI))
      Files[Name] = "UR";
    Widths[Name] = TRI.getRegSizeInBits(R, MRI).getFixedValue();
    return Name;
  }
};
} // namespace llvm::SASS
