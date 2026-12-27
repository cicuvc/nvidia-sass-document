// NVVM declares each register of an MMA fragment as a separate operand.
// Recover the aligned groups before scalarization and physical assignment.
#include "Address.h"
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/GenericMachineInstrs.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/IntrinsicsNVPTX.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
bool isMMA(Intrinsic::ID ID) {
  switch (ID) {
  case Intrinsic::nvvm_mma_m16n8k16_row_col_bf16:
  case Intrinsic::nvvm_mma_m16n8k16_row_col_f32_f32:
  case Intrinsic::nvvm_mma_m16n8k32_row_col_f32_e4m3_e4m3_f32:
  case Intrinsic::nvvm_mma_m16n8k32_row_col_f32_e4m3_e5m2_f32:
  case Intrinsic::nvvm_mma_m16n8k32_row_col_f32_e5m2_e4m3_f32:
  case Intrinsic::nvvm_mma_m16n8k32_row_col_f32_e5m2_e5m2_f32:
  case Intrinsic::nvvm_mma_m16n8k32_row_col_u8:
  case Intrinsic::nvvm_mma_m16n8k32_row_col_s8:
  case Intrinsic::nvvm_mma_m16n8k32_row_col_u8_s8:
  case Intrinsic::nvvm_mma_m16n8k32_row_col_s8_u8:
    return true;
  default:
    return false;
  }
}

bool formFragments(MachineInstr &I, MachineRegisterInfo &MRI) {
  auto *GI = dyn_cast<GIntrinsic>(&I);
  if (!GI)
    return false;
  const auto ID = GI->getIntrinsicID();
  if (!isMMA(ID))
    return false;
  if (I.getNumExplicitDefs() != 4 || I.getNumExplicitOperands() != 15)
    SASS::fail(I, "expected a 4/4/2/4 matrix fragment ABI");
  MachineIRBuilder B(I);
  auto build = [&](unsigned Start, unsigned Size) {
    SmallVector<Register, 4> Group;
    for (unsigned J = Start; J < Start + Size; ++J) {
      Register R = I.getOperand(J).getReg();
      if (MRI.getType(R) == LLT::fixed_vector(2, 16)) {
        auto *Def = MRI.getVRegDef(R);
        if (Def->getOpcode() == G_BITCAST &&
            MRI.getType(Def->getOperand(1).getReg()) == LLT::scalar(32) &&
            MRI.hasOneNonDBGUse(R))
          R = Def->getOperand(1).getReg();
        else
          R = B.buildBitcast(LLT::scalar(32), R).getReg(0);
      }
      if (MRI.getType(R) != LLT::scalar(32))
        SASS::fail(I, "expected packed 32-bit MMA operands");
      Group.push_back(R);
    }
    return B.buildBuildVector(LLT::fixed_vector(Size, 32), Group).getReg(0);
  };
  Register A = build(5, 4);
  Register Rhs = build(9, 2);
  Register D = MRI.createGenericVirtualRegister(LLT::fixed_vector(4, 32));
  auto zeroWord = [&](unsigned N) {
    Register R = I.getOperand(N).getReg();
    if (SASS::hasBinding(R, MRI))
      return false;
    auto *Def = MRI.getVRegDef(R);
    if (Def->getOpcode() == G_CONSTANT)
      return Def->getOperand(1).getCImm()->isZero();
    if (Def->getOpcode() == G_FCONSTANT)
      return Def->getOperand(1)
          .getFPImm()
          ->getValueAPF()
          .bitcastToAPInt()
          .isZero();
    return false;
  };
  if (llvm::all_of(seq(11u, 15u), zeroWord)) {
    B.buildInstr(SASS::MMA_ZERO).addDef(D).addImm(ID).addUse(A).addUse(Rhs);
  } else {
    Register C = build(11, 4);
    B.buildInstr(SASS::MMA).addDef(D).addImm(ID).addUse(A).addUse(Rhs).addUse(
        C);
  }
  for (unsigned J = 0; J < 4; ++J)
    B.buildExtractVectorElementConstant(I.getOperand(J).getReg(), D, J);
  I.eraseFromParent();
  return true;
}

class TensorLowering final : public MachineFunctionPass {
public:
  static char ID;
  TensorLowering() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override { return "Form sm_120 MMA fragments"; }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    bool Changed = false;
    for (auto &B : MF)
      for (auto &I : make_early_inc_range(B))
        Changed |= formFragments(I, MF.getRegInfo());
    return Changed;
  }
};
char TensorLowering::ID;
} // namespace

MachineFunctionPass *SASS::createTensorPass() { return new TensorLowering(); }
