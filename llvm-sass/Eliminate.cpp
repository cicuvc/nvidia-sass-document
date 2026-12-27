// Reuse pure expressions exposed by target lowering. Generic MachineCSE
// does not know about source bindings kept alive by FAKE_USE. Avoid
// folding either side of a binding, including values needed by inline asm.
#include "Address.h"
#include "SASS.h"
#include "llvm/ADT/DepthFirstIterator.h"
#include "llvm/CodeGen/MachineDominators.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"

using namespace llvm;

namespace {
bool candidate(MachineInstr &I, const MachineRegisterInfo &MRI) {
  if (I.getNumExplicitDefs() != 1 || I.isCopyLike() || I.isPHI() ||
      I.isImplicitDef() || I.isInlineAsm() || I.isDebugInstr() ||
      I.isConvergent() || I.hasUnmodeledSideEffects() || I.mayLoadOrStore() ||
      I.isTerminator() || I.isCall() || I.mayRaiseFPException() ||
      I.getOpcode() == SASS::S2R)
    return false;
  // Only compare complete virtual operands. This excludes implicit
  // hardware state and copies to a physical inline-assembly constraint.
  for (const auto &Op : I.operands())
    if (!Op.isImm() &&
        (!Op.isReg() || Op.isImplicit() || !Op.getReg().isVirtual() ||
         Op.getSubReg() || Op.isTied() || Op.isUndef()))
      return false;
  Register R = I.getOperand(0).getReg();
  return !SASS::hasBinding(R, MRI) &&
         llvm::none_of(MRI.use_nodbg_instructions(R), [](const auto &Use) {
           return Use.isInlineAsm() ||
                  (Use.isCopy() && Use.getOperand(0).getReg().isPhysical());
         });
}

class Eliminate final : public MachineFunctionPass {
public:
  static char ID;
  Eliminate() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Eliminate dominated sm_120 expressions";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel() || MF.empty())
      return false;
    auto &MRI = MF.getRegInfo();
    MachineDominatorTree DT(MF);
    DenseMap<MachineInstr *, MachineInstr *, MachineInstrExpressionTrait> Seen;
    bool Changed = false;
    // A DFS visits the full subtree of an available definition before a
    // sibling can replace it. PHI backedge users never enter the hash table.
    for (auto *Node : depth_first(DT.getRootNode())) {
      auto *Block = Node->getBlock();
      for (auto &I : make_early_inc_range(*Block)) {
        if (!candidate(I, MRI))
          continue;
        auto &Leader = Seen[&I];
        Register D = I.getOperand(0).getReg();
        if (!Leader || !DT.dominates(Leader->getParent(), Block) ||
            Leader->getFlags() != I.getFlags() ||
            MRI.getRegClass(Leader->getOperand(0).getReg()) !=
                MRI.getRegClass(D)) {
          Leader = &I;
          continue;
        }
        MRI.replaceRegWith(D, Leader->getOperand(0).getReg());
        I.eraseFromParent();
        Changed = true;
      }
    }
    return Changed;
  }
};
char Eliminate::ID;
} // namespace

MachineFunctionPass *SASS::createEliminatePass() { return new Eliminate(); }
