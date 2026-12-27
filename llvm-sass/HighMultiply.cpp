// Expand non-native multiply-high widths after generic legalization has
// introduced G_[SU]MULH for overflow checks and division.
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
class Product {
  MachineIRBuilder B;
  MachineRegisterInfo &MRI;
  const LLT S32 = LLT::scalar(32), S64 = LLT::scalar(64);

  Register word(Register Pair, unsigned N) {
    Register R = MRI.createGenericVirtualRegister(S32);
    B.buildInstr(SASS::WORD2).addDef(R).addUse(Pair).addImm(N);
    return R;
  }
  Register wide(Register A, Register C, Register Add) {
    Register R = MRI.createGenericVirtualRegister(S64);
    auto Ext = B.buildZExt(S64, Add);
    B.buildInstr(SASS::IMAD_WIDE_REG)
        .addDef(R)
        .addUse(A)
        .addUse(C)
        .addUse(Ext.getReg(0));
    return R;
  }

  Register high64(Register A, Register C) {
    Register A0 = word(A, 0), A1 = word(A, 1);
    Register C0 = A == C ? A0 : word(C, 0), C1 = A == C ? A1 : word(C, 1);
    // The low product contributes only its carry. Each subsequent
    // multiply-add adds at most one word and therefore fits in 64 bits.
    auto Carry = B.buildInstr(G_UMULH, {S32}, {A0, C0});
    Register P = wide(A1, C0, Carry.getReg(0));
    Register Q = wide(A0, C1, word(P, 0));
    Register R = wide(A1, C1, word(P, 1));
    return B.buildAdd(S64, R, B.buildZExt(S64, word(Q, 1))).getReg(0);
  }

public:
  explicit Product(MachineInstr &I) : B(I), MRI(I.getMF()->getRegInfo()) {}
  void expand(MachineInstr &I) {
    auto [Dst, A, C] = I.getFirst3Regs();
    LLT Ty = MRI.getType(Dst);
    bool Signed = I.getOpcode() == G_SMULH;
    if (Ty == S64) {
      Register High = high64(A, C);
      if (Signed) {
        // Sign extension above bit 63 subtracts the other operand from
        // the high half for each negative factor.
        auto Sign = B.buildConstant(S64, 63);
        auto AdjA = B.buildAnd(S64, C, B.buildAShr(S64, A, Sign));
        auto AdjC = B.buildAnd(S64, A, B.buildAShr(S64, C, Sign));
        B.buildSub(Dst, B.buildSub(S64, High, AdjA), AdjC);
      } else {
        B.buildCopy(Dst, High);
      }
    } else {
      auto X = B.buildInstr(Signed ? G_SEXT : G_ZEXT, {S32}, {A});
      auto Y = B.buildInstr(Signed ? G_SEXT : G_ZEXT, {S32}, {C});
      auto N = B.buildConstant(S32, Ty.getScalarSizeInBits());
      B.buildTrunc(Dst, B.buildLShr(S32, B.buildMul(S32, X, Y), N));
    }
    I.eraseFromParent();
  }
};

class HighMultiply final : public MachineFunctionPass {
public:
  static char ID;
  HighMultiply() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Lower sm_120 multiply-high";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    bool Changed = false;
    for (auto &BB : MF)
      for (auto &I : make_early_inc_range(BB)) {
        if (I.getOpcode() != G_UMULH && I.getOpcode() != G_SMULH)
          continue;
        if (MF.getRegInfo().getType(I.getOperand(0).getReg()) ==
            LLT::scalar(32))
          continue;
        Product(I).expand(I);
        Changed = true;
      }
    return Changed;
  }
};
char HighMultiply::ID;
} // namespace

MachineFunctionPass *SASS::createHighMultiplyPass() {
  return new HighMultiply();
}
