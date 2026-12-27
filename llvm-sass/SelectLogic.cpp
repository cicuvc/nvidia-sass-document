// Enumerate three-input cuts through a bounded tree of generic MIR logic.
// A cut stores its value on all eight combinations of its inputs, ordered
// like LOP3 (A = 0xf0, B = 0xcc, C = 0xaa).
#include "SASS.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
struct Truth {
  SmallVector<Register, 3> Inputs;
  unsigned Table;
  unsigned Folded;

  unsigned remap(const SmallVectorImpl<Register> &New) const {
    unsigned Result = 0;
    for (unsigned Row = 0; Row < 8; ++Row) {
      unsigned Old = 0;
      for (auto [Index, R] : enumerate(Inputs)) {
        unsigned Pos = llvm::find(New, R) - New.begin();
        Old |= ((Row >> (2 - Pos)) & 1) << (2 - Index);
      }
      Result |= ((Table >> Old) & 1) << Row;
    }
    return Result;
  }
};

using Cuts = SmallVector<Truth, 4>;

void join(Cuts &Out, unsigned Op, const Truth &A, const Truth &B) {
  Truth T{A.Inputs, 0, A.Folded + B.Folded + 1};
  for (Register R : B.Inputs) {
    if (llvm::is_contained(T.Inputs, R))
      continue;
    if (T.Inputs.size() == 3)
      return;
    T.Inputs.push_back(R);
  }
  unsigned X = A.Table, Y = B.remap(T.Inputs);
  T.Table = Op == G_AND ? X & Y : Op == G_OR ? X | Y : X ^ Y;
  Out.push_back(std::move(T));
}

Cuts cuts(Register R, const MachineRegisterInfo &MRI, unsigned Depth) {
  auto *Def = MRI.getVRegDef(R);
  unsigned Op = Def->getOpcode();
  if (Op == G_CONSTANT) {
    auto &V = Def->getOperand(1).getCImm()->getValue();
    if (V.isZero() || V.isAllOnes())
      return {{{}, V.isZero() ? 0u : 255u, 1}};
  }
  Cuts Out = {{{R}, 0xf0, 0}};
  // This also makes a register binding (FAKE_USE) a folding boundary.
  if (!Depth || (Op != G_AND && Op != G_OR && Op != G_XOR) ||
      !MRI.hasOneNonDBGUse(R))
    return Out;
  auto Left = cuts(Def->getOperand(1).getReg(), MRI, Depth - 1);
  auto Right = cuts(Def->getOperand(2).getReg(), MRI, Depth - 1);
  for (auto &A : Left)
    for (auto &B : Right)
      join(Out, Op, A, B);
  return Out;
}
} // namespace

unsigned SASS::selectLogic(MachineInstr &I, MachineRegisterInfo &MRI,
                           const TargetInstrInfo &TII) {
  unsigned Bits = MRI.getType(I.getOperand(0).getReg()).getSizeInBits();
  auto Left = cuts(I.getOperand(1).getReg(), MRI, 3);
  auto Right = cuts(I.getOperand(2).getReg(), MRI, 3);
  Cuts Options;
  for (auto &A : Left)
    for (auto &B : Right)
      join(Options, I.getOpcode(), A, B);
  const Truth *Best = nullptr;
  for (auto &T : Options) {
    if (!T.Inputs.empty() && T.Folded > (Best ? Best->Folded : 1))
      Best = &T;
  }
  if (!Best) {
    unsigned Op = I.getOpcode();
    I.addOperand(MachineOperand::CreateImm(Op == G_AND  ? 0xc0
                                           : Op == G_OR ? 0xfc
                                                        : 0x3c));
    return Bits == 1 ? SASS::PLOP3 : Bits == 64 ? SASS::LOP64 : SASS::LOP3;
  }

  auto Inputs = Best->Inputs;
  // B accepts a literal. A and C require registers.
  if (Inputs.size() > 1 && Bits <= 32) {
    for (auto &R : Inputs)
      if (MRI.getVRegDef(R)->getOpcode() == G_CONSTANT) {
        std::swap(R, Inputs[1]);
        break;
      }
  }
  unsigned Table = Best->remap(Inputs);
  unsigned Op = Bits == 1    ? SASS::PLUT3
                : Bits == 64 ? SASS::LUT3_64
                             : SASS::LUT3;
  I.setDesc(TII.get(Op));
  // Every operand of the typed MIR instruction is a virtual register.
  // Repeated trailing inputs become RZ/PT in the assembly template.
  while (Inputs.size() < 3)
    Inputs.push_back(Inputs.front());
  for (unsigned J = 0; J < 2; ++J)
    I.getOperand(J + 1).setReg(Inputs[J]);
  I.addOperand(MachineOperand::CreateReg(Inputs[2], false));
  I.addOperand(MachineOperand::CreateImm(Table));
  return Op;
}
