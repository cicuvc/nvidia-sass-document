// The scalar NVVM ABI can hide a whole register group on an SSA edge.
// Recover PACK(PHI(...), ...) while the incoming values still name edges.
#include "Address.h"
#include "SASS.h"
#include "llvm/ADT/MapVector.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineCycleAnalysis.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
struct Incoming {
  SmallVector<Register, 4> Parts;
  Register Tuple;
};

bool recover(MachineInstr &Pack, MachineRegisterInfo &MRI,
             MachineCycleInfo &Cycles) {
  if (Pack.getOpcode() != SASS::PACK2 && Pack.getOpcode() != SASS::PACK4)
    return false;
  unsigned Width = Pack.getOpcode() == SASS::PACK2 ? 2 : 4;
  Register Dst = Pack.getOperand(0).getReg();
  LLT Ty = LLT::fixed_vector(Width, 32);
  if (MRI.getType(Dst) != Ty || SASS::hasBinding(Dst, MRI))
    return false;

  auto *Block = Pack.getParent();
  SmallVector<MachineInstr *, 4> Phis;
  SmallMapVector<MachineBasicBlock *, Incoming, 4> Edges;
  for (unsigned Lane = 0; Lane < Width; ++Lane) {
    Register R = Pack.getOperand(Lane + 1).getReg();
    // Includes binding markers, duplicate lanes and independent scalar uses.
    if (MRI.getType(R) != LLT::scalar(32) || !MRI.hasOneUse(R))
      return false;
    auto *Phi = MRI.getVRegDef(R);
    if (Phi->getOpcode() != G_PHI || Phi->getParent() != Block)
      return false;
    Phis.push_back(Phi);
    // LLVM does not require the PHIs to enumerate predecessors in order.
    for (unsigned J = 1; J < Phi->getNumExplicitOperands(); J += 2) {
      Register Src = Phi->getOperand(J).getReg();
      auto &Parts = Edges[Phi->getOperand(J + 1).getMBB()].Parts;
      if (Parts.size() != Lane || SASS::hasBinding(Src, MRI))
        return false;
      Parts.push_back(Src);
    }
  }

  // Require an ordered, complete tuple on every backedge. A scalar seed
  // can be packed once on entry without adding work to the recurrence.
  auto *Cycle = Cycles.getCycle(Block);
  bool Seed = false;
  for (auto &[Pred, Edge] : Edges) {
    if (Edge.Parts.size() != Width)
      return false;
    Edge.Tuple = SASS::originalTuple(Edge.Parts, MRI);
    if (Edge.Tuple) {
      if (MRI.getType(Edge.Tuple) != Ty || SASS::hasBinding(Edge.Tuple, MRI))
        return false;
    } else {
      if (Seed || !Cycle || Cycle->contains(Pred) || Pred->succ_size() != 1)
        return false;
      Seed = true;
    }
  }
  if (Edges.size() < 2 || Edges.size() != Block->pred_size())
    return false;

  MachineIRBuilder B(*Phis.front());
  auto Group = B.buildInstr(G_PHI).addDef(Dst);
  for (auto &[Pred, Edge] : Edges) {
    if (!Edge.Tuple) {
      B.setInsertPt(*Pred, Pred->getFirstTerminator());
      Edge.Tuple = MRI.createGenericVirtualRegister(Ty);
      auto Init = B.buildInstr(Pack.getOpcode()).addDef(Edge.Tuple);
      for (Register Part : Edge.Parts)
        Init.addUse(Part);
    }
    Group.addUse(Edge.Tuple).addMBB(Pred);
  }
  Pack.eraseFromParent();
  for (auto *Phi : Phis)
    Phi->eraseFromParent();
  return true;
}

class TuplePHI final : public MachineFunctionPass {
public:
  static char ID;
  TuplePHI() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Recover sm_120 register tuples across PHIs";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel() || MF.size() < 2)
      return false;
    MachineCycleInfo Cycles;
    Cycles.compute(MF);
    bool Changed = false;
    for (auto &BB : MF)
      if (BB.pred_size() >= 2)
        for (auto &I : make_early_inc_range(BB))
          Changed |= recover(I, MF.getRegInfo(), Cycles);
    return Changed;
  }
};
char TuplePHI::ID;
} // namespace

MachineFunctionPass *SASS::createTuplePHIPass() { return new TuplePHI(); }
