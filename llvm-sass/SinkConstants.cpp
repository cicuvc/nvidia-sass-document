// LLVM materializes literals in the entry block. Keep literals local to
// the path that needs them, especially PHI inputs of many-way switches.
#include "Address.h"
#include "SASS.h"
#include "llvm/CodeGen/MachineCycleAnalysis.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"

using namespace llvm;

namespace {
// PHI operands are read on the incoming edge, before control reaches the
// join. Never move an instruction to the join for such a use.
MachineBasicBlock *useBlock(Register R, MachineRegisterInfo &MRI) {
  MachineBasicBlock *Only = nullptr;
  for (auto &Use : MRI.use_nodbg_operands(R)) {
    auto *User = Use.getParent();
    auto *Block = User->isPHI()
                      ? User->getOperand(Use.getOperandNo() + 1).getMBB()
                      : User->getParent();
    if (Only && Block != Only)
      return nullptr;
    Only = Block;
  }
  return Only;
}

class SinkConstants final : public MachineFunctionPass {
public:
  static char ID;
  SinkConstants() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Sink sm_120 literals to their user block";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel() || MF.size() < 2)
      return false;
    auto &MRI = MF.getRegInfo();
    MachineCycleInfo Cycles;
    Cycles.compute(MF);
    bool Changed = false;
    for (auto &BB : MF) {
      for (auto &I : make_early_inc_range(BB)) {
        if (I.getOpcode() != SASS::MOV32I && I.getOpcode() != SASS::MOV64I)
          continue;
        Register R = I.getOperand(0).getReg();
        if (SASS::hasBinding(R, MRI))
          continue;
        auto *Dest = useBlock(R, MRI);
        if (!Dest || Dest == &BB)
          continue;
        // Avoid executing a loop-invariant materialization each iteration,
        // even for irreducible loops with more than one entry.
        auto *Cycle = Cycles.getCycle(Dest);
        if (Cycle && !Cycle->contains(&BB))
          continue;
        Dest->splice(Dest->getFirstNonPHI(), &BB, I);
        Changed = true;
      }
    }
    return Changed;
  }
};
char SinkConstants::ID;
} // namespace

MachineFunctionPass *SASS::createSinkConstantsPass() {
  return new SinkConstants();
}
