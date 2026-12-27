// Full-mask collectives must execute together. Merely placing BAR.SYNC at
// a common PC does not reunite execution groups after lane-dependent BRA.
#include "SASS.h"
#include "llvm/CodeGen/MachineCycleAnalysis.h"
#include "llvm/CodeGen/MachineDominators.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/CodeGen/MachinePostDominators.h"
#include "llvm/CodeGen/MachineUniformityAnalysis.h"

using namespace llvm;

namespace {
bool fullMask(const MachineInstr &I) {
  // The active mask intrinsic deliberately observes the current group.
  // An inline SASS template supplies its own synchronization, if any.
  return !I.isInlineAsm() && I.getOpcode() != SASS::ACTIVE_MASK &&
         I.isConvergent();
}

// A divergent branch can partition a CTA up to its immediate postdominator.
// Include the branch itself if some paths can revisit it before that point,
// since this gives different lanes different dynamic iteration counts.
using Blocks = SmallPtrSet<MachineBasicBlock *, 16>;
Blocks splitRegions(MachineFunction &MF) {
  MachinePostDominatorTree Post(MF);
  MachineDominatorTree Dom(MF);
  MachineCycleInfo Cycles;
  Cycles.compute(MF);
  auto UI = computeMachineUniformityInfo(MF, Cycles, Dom, true);
  Blocks Partial;
  for (auto &B : MF) {
    if (B.succ_size() <= 1 || !UI.hasDivergentTerminator(B))
      continue;
    auto *Node = Post.getNode(&B);
    auto *Join =
        Node && Node->getIDom() ? Node->getIDom()->getBlock() : nullptr;
    Blocks Seen;
    SmallVector<MachineBasicBlock *> Work(B.successors());
    while (!Work.empty()) {
      auto *Next = Work.pop_back_val();
      if (Next == Join || !Seen.insert(Next).second)
        continue;
      Partial.insert(Next);
      Work.append(Next->succ_begin(), Next->succ_end());
    }
  }
  return Partial;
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
    auto Partial = splitRegions(MF);
    if (Partial.empty())
      return false;
    auto &TII = *MF.getSubtarget().getInstrInfo();
    bool Changed = false;
    for (auto *First : Sites) {
      auto *B = First->getParent();
      if (Partial.contains(B))
        SASS::fail(*First, "full-mask collective requires a reconverged block "
                           "reached by all lanes on the same iterations");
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
