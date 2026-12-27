// Full-mask collectives must execute together. Merely placing BAR.SYNC at
// a common PC does not reunite execution groups after lane-dependent BRA.
#include "SASS.h"
#include "llvm/ADT/SCCIterator.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/CodeGen/MachinePostDominators.h"

using namespace llvm;

namespace {
bool fullMask(const MachineInstr &I) {
  // The active mask intrinsic deliberately observes the current group.
  // An inline SASS template supplies its own synchronization, if any.
  return !I.isInlineAsm() && I.getOpcode() != SASS::ACTIVE_MASK &&
         I.isConvergent();
}

class Convergence final : public MachineFunctionPass {
public:
  static char ID;
  Convergence() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Reconverge sm_120 collectives";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel() || MF.empty())
      return false;
    SmallVector<MachineInstr *> Sites;
    for (auto &B : MF) {
      auto First = llvm::find_if(B, fullMask);
      if (First != B.end() && (&B != &MF.front() || !B.pred_empty()))
        Sites.push_back(&*First);
    }
    if (Sites.empty())
      return false;
    MachinePostDominatorTree Post(MF);
    SmallPtrSet<MachineBasicBlock *, 16> Repeated;
    for (auto I = scc_begin(&MF); !I.isAtEnd(); ++I)
      if (I.hasCycle())
        Repeated.insert(I->begin(), I->end());

    auto &TII = *MF.getSubtarget().getInstrInfo();
    bool Changed = false;
    for (auto *First : Sites) {
      auto *B = First->getParent();
      // A postdominator outside any cycle is encountered exactly once
      // by every terminating lane. Divergent exits or multiple visits
      // could leave a full-mask rendezvous permanently incomplete.
      if (Repeated.contains(B) || !Post.dominates(B, &MF.front()))
        SASS::fail(*First, "full-mask collective requires a reconverged block "
                           "reached once by all lanes");
      if (First->getOpcode() == SASS::WARPSYNC)
        continue;
      BuildMI(*B, *First, First->getDebugLoc(), TII.get(SASS::WARPSYNC));
      Changed = true;
    }
    return Changed;
  }
};
char Convergence::ID;
} // namespace

MachineFunctionPass *SASS::createConvergencePass() { return new Convergence(); }
