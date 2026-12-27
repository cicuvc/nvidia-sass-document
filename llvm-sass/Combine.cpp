// Target-specific combines on legalized generic MIR. Only contract when both
// operations explicitly allow it. The multiply must not have a second user
// which needs its separately rounded result.
#include "SASS.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
class SASSCombine final : public MachineFunctionPass {
public:
  static char ID;
  SASSCombine() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Combine sm_120 generic operations";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    auto &MRI = MF.getRegInfo();
    auto &TII = *MF.getSubtarget().getInstrInfo();
    bool Changed = false;
    for (MachineBasicBlock &MBB : MF) {
      for (MachineInstr &I : MBB) {
        if (I.getOpcode() != G_FADD || !I.getFlag(MachineInstr::FmContract))
          continue;
        for (unsigned N : {1u, 2u}) {
          Register Prod = I.getOperand(N).getReg();
          auto *Mul = MRI.getVRegDef(Prod);
          if (Mul->getOpcode() != G_FMUL ||
              !Mul->getFlag(MachineInstr::FmContract) ||
              !MRI.hasOneNonDBGUse(Prod))
            continue;
          Register C = I.getOperand(3 - N).getReg();
          I.setDesc(TII.get(G_FMA));
          I.setFlags(I.getFlags() & Mul->getFlags());
          I.getOperand(1).setReg(Mul->getOperand(1).getReg());
          I.getOperand(2).setReg(Mul->getOperand(2).getReg());
          I.addOperand(MachineOperand::CreateReg(C, false));
          // InstructionSelect removes dead generic operations with debug
          // salvage.
          Changed = true;
          break;
        }
      }
    }
    return Changed;
  }
};
char SASSCombine::ID;
} // namespace

MachineFunctionPass *SASS::createCombinePass() { return new SASSCombine(); }
