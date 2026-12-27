// Finite FP16, BF16 and FP32 inputs widen exactly to FP64. Their possible
// nonzero quotients, reciprocal seeds and square roots stay in the normal
// FP64 exponent range. Refine there before rounding once to the output type.
#include "Refine.h"
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
class Refine {
  MachineIRBuilder B;
  MachineRegisterInfo &MRI;
  bool BF;
  const LLT S1 = LLT::scalar(1), D = LLT::scalar(64);

  Register widen(Register X) {
    if (!BF)
      return B.buildFPExt(D, X).getReg(0);
    Register Wide = MRI.createGenericVirtualRegister(D);
    B.buildInstr(SASS::BF2F_DW)
        .addDef(Wide)
        .addUse(X)
        .addImm(64)
        .addImm(16)
        .addImm(0);
    return Wide;
  }

  Register seed(Register X, unsigned Opc) {
    Register R = MRI.createGenericVirtualRegister(D);
    B.buildInstr(Opc).addDef(R).addUse(X);
    return R;
  }

  Register divide(Register X, Register Y) {
    Register R = seed(Y, SASS::RCP64H);
    // One Newton step on the reciprocal squares the seed error. A
    // quotient residual computed with DFMA squares that error again.
    auto MinusY = B.buildFNeg(D, Y);
    auto Error = B.buildFMA(D, MinusY, R, B.buildFConstant(D, 1.0));
    auto Recip = B.buildFMA(D, Error, R, R);
    auto Q = B.buildFMul(D, X, Recip);
    auto Remainder = B.buildFMA(D, MinusY, Q, X);
    auto Corrected = B.buildFMA(D, Remainder, Recip, Q);
    // Correction can turn signed zero into +0 and infinity into NaN.
    // The initial product already has the required special-value behavior.
    auto Normal =
        B.buildFCmp(CmpInst::FCMP_ONE, S1, Corrected, B.buildFConstant(D, 0.0));
    return B.buildSelect(D, Normal, Corrected, B.buildFMul(D, X, R)).getReg(0);
  }

  Register squareRoot(Register X) {
    Register R = seed(X, SASS::RSQ64H);
    auto Half = B.buildFConstant(D, 0.5);
    auto Q = B.buildFMul(D, X, R);
    auto H = B.buildFMul(D, Half, R);
    auto MinusQ = B.buildFNeg(D, Q);
    auto Error = B.buildFMA(D, MinusQ, H, Half);
    auto H1 = B.buildFMA(D, H, Error, H);
    auto Q1 = B.buildFMA(D, H, B.buildFMA(D, MinusQ, Q, X), Q);
    auto Delta = B.buildFMA(D, B.buildFNeg(D, Q1), Q1, X);
    auto Corrected = B.buildFMA(D, H1, Delta, Q1);
    auto Zero = B.buildFCmp(CmpInst::FCMP_OEQ, S1, X, B.buildFConstant(D, 0.0));
    auto Inf = B.buildFCmp(CmpInst::FCMP_OEQ, S1, X,
                           B.buildConstant(D, 0x7ff0000000000000LL));
    return B.buildSelect(D, B.buildOr(S1, Zero, Inf), X, Corrected).getReg(0);
  }

public:
  explicit Refine(MachineInstr &I)
      : B(I), MRI(I.getMF()->getRegInfo()),
        BF(I.getOpcode() == SASS::BF16_DIV ||
           I.getOpcode() == SASS::BF16_SQRT) {}

  void expand(MachineInstr &I) {
    Register Dst = I.getOperand(0).getReg();
    LLT Ty = MRI.getType(Dst);
    if (Ty == D) {
      SASS::buildDoubleMath(B, I);
      I.eraseFromParent();
      return;
    }
    if (Ty != LLT::scalar(16) && Ty != LLT::scalar(32))
      SASS::fail(I,
                 "expected scalar 16-bit or 32-bit floating-point operation");
    bool Sqrt = I.getOpcode() == G_FSQRT || I.getOpcode() == SASS::BF16_SQRT;
    if (Ty == LLT::scalar(32) && Sqrt) {
      SASS::buildSquareRoot32(B, Dst, I.getOperand(1).getReg());
      I.eraseFromParent();
      return;
    }
    Register X = widen(I.getOperand(1).getReg());
    Register Result =
        Sqrt ? squareRoot(X) : divide(X, widen(I.getOperand(2).getReg()));
    if (BF)
      B.buildInstr(SASS::F2BF_WD)
          .addDef(Dst)
          .addUse(Result)
          .addImm(16)
          .addImm(64)
          .addImm(0);
    else
      B.buildFPTrunc(Dst, Result);
    I.eraseFromParent();
  }
};

class RefinePass final : public MachineFunctionPass {
public:
  static char ID;
  RefinePass() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Refine sm_120 reciprocal and square root";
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
        switch (I.getOpcode()) {
        case G_FDIV:
        case G_FSQRT:
        case SASS::BF16_DIV:
        case SASS::BF16_SQRT:
          Refine(I).expand(I);
          Changed = true;
          break;
        default:
          break;
        }
      }
    return Changed;
  }
};
char RefinePass::ID;
} // namespace

MachineFunctionPass *SASS::createRefinePass() { return new RefinePass(); }
