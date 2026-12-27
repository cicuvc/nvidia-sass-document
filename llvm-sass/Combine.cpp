// Target-specific combines on legalized generic MIR. Only contract when both
// operations explicitly allow it. The multiply must not have a second user
// which needs its separately rounded result.
#include "SASS.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
// A single-use byte or halfword load can choose the desired sign
// extension at the original memory position. Keep the original MMO.
bool foldExtLoad(MachineInstr &I, MachineRegisterInfo &MRI,
                 const TargetInstrInfo &TII) {
  if ((I.getOpcode() != G_SEXT && I.getOpcode() != G_ZEXT) ||
      MRI.getType(I.getOperand(0).getReg()) != LLT::scalar(32))
    return false;
  Register V = I.getOperand(1).getReg();
  LLT Ty = MRI.getType(V);
  if ((Ty != LLT::scalar(8) && Ty != LLT::scalar(16)) ||
      !MRI.hasOneNonDBGUse(V))
    return false;
  auto *Load = MRI.getVRegDef(V);
  if (Load->getOpcode() != G_LOAD)
    return false;
  Load->setDesc(TII.get(I.getOpcode() == G_SEXT ? G_SEXTLOAD : G_ZEXTLOAD));
  MRI.setType(V, LLT::scalar(32));
  I.setDesc(TII.get(COPY));
  return true;
}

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
        Changed |= foldExtLoad(I, MRI, TII);
        bool BF = I.getOpcode() == SASS::HADD2_BF16;
        if ((!BF && I.getOpcode() != G_FADD) ||
            !I.getFlag(MachineInstr::FmContract))
          continue;
        for (unsigned N : {1u, 2u}) {
          Register Prod = I.getOperand(N).getReg();
          auto *Mul = MRI.getVRegDef(Prod);
          if (Mul->getOpcode() !=
                  (BF ? unsigned(SASS::HMUL2_BF16) : unsigned(G_FMUL)) ||
              !Mul->getFlag(MachineInstr::FmContract) ||
              !MRI.hasOneNonDBGUse(Prod))
            continue;
          Register C = I.getOperand(3 - N).getReg();
          I.setDesc(TII.get(BF ? unsigned(SASS::HFMA2_BF16) : unsigned(G_FMA)));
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
