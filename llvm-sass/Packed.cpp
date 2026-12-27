// Halfword vectors occupy a single register. Keep that representation
// across arithmetic, shuffles, and conversion to/from whole-word vectors.
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
bool lowerHalfwords(MachineInstr &I) {
  if (I.getNumExplicitDefs() != 1 || !isPreISelGenericOpcode(I.getOpcode()))
    return false;
  auto &MRI = I.getMF()->getRegInfo();
  auto reg = [&](unsigned N) { return I.getOperand(N).getReg(); };
  Register Dst = reg(0);
  const LLT Half2 = LLT::fixed_vector(2, 16), Float2 = LLT::fixed_vector(2, 32);
  const LLT S32 = LLT::scalar(32);
  LLT Ty = MRI.getType(Dst);
  auto Op = I.getOpcode();
  if (Ty != Half2 && !((Op == G_EXTRACT_VECTOR_ELT || Op == G_FPEXT) &&
                       MRI.getType(reg(1)) == Half2))
    return false;

  MachineIRBuilder B(I);
  auto lane = [&](Register R) {
    auto *C = MRI.getVRegDef(R);
    if (C->getOpcode() != G_CONSTANT ||
        C->getOperand(1).getCImm()->getValue().uge(2))
      SASS::fail(I, "expected constant halfword index in range");
    return unsigned(C->getOperand(1).getCImm()->getZExtValue());
  };
  auto permute = [&](Register A, Register C, unsigned Lo, unsigned Hi) {
    // PRMT indexes the eight bytes of A,C with one nibble per output byte.
    unsigned Mask = (0x10 + 0x22 * Lo) | ((0x10 + 0x22 * Hi) << 8);
    B.buildInstr(SASS::PRMT).addDef(Dst).addUse(A).addUse(C).addImm(Mask);
  };
  switch (Op) {
  case G_IMPLICIT_DEF:
    B.buildInstr(SASS::MOV32I).addDef(Dst).addImm(0);
    break;
  case G_BUILD_VECTOR:
    permute(reg(1), reg(2), 0, 2);
    break;
  case G_SPLAT_VECTOR:
    permute(reg(1), reg(1), 0, 0);
    break;
  case G_EXTRACT_VECTOR_ELT:
    if (lane(reg(2)))
      permute(reg(1), reg(1), 1, 1);
    else
      B.buildCopy(Dst, reg(1));
    break;
  case G_INSERT_VECTOR_ELT:
    if (lane(reg(3)))
      permute(reg(1), reg(2), 0, 2);
    else
      permute(reg(1), reg(2), 2, 1);
    break;
  case G_SHUFFLE_VECTOR: {
    if (MRI.getType(reg(1)) != Half2)
      return false;
    auto Mask = I.getOperand(3).getShuffleMask();
    permute(reg(1), reg(2), std::max(0, Mask[0]), std::max(0, Mask[1]));
    break;
  }
  case G_FPEXT: {
    if (Ty != Float2)
      return false;
    SmallVector<Register, 2> Words;
    for (int J : {0, 1}) {
      Register V = MRI.createGenericVirtualRegister(S32);
      B.buildInstr(SASS::H2F).addDef(V).addUse(reg(1)).addImm(J);
      Words.push_back(V);
    }
    B.buildBuildVector(Dst, Words);
    break;
  }
  case G_FPTRUNC: {
    if (MRI.getType(reg(1)) != Float2)
      return false;
    Register A = B.buildExtractVectorElementConstant(S32, reg(1), 0).getReg(0);
    Register C = B.buildExtractVectorElementConstant(S32, reg(1), 1).getReg(0);
    B.buildInstr(SASS::F2H2).addDef(Dst).addUse(A).addUse(C);
    break;
  }
  default:
    return false;
  }
  I.eraseFromParent();
  return true;
}

class PackedLowering final : public MachineFunctionPass {
public:
  static char ID;
  PackedLowering() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Select sm_120 packed halfwords";
  }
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
        Changed |= lowerHalfwords(I);
    return Changed;
  }
};
char PackedLowering::ID;
} // namespace

MachineFunctionPass *SASS::createPackedPass() { return new PackedLowering(); }
