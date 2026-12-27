// Non-native floating-point operations. Keep comparisons and selections
// separate so register allocation sees the true predicate live ranges.
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
void doubleMinMax(MachineInstr &I) {
  MachineIRBuilder B(I);
  auto [Dst, A, C] = I.getFirst3Regs();
  unsigned Op = I.getOpcode();
  bool Min = Op == G_FMINNUM || Op == G_FMINIMUM || Op == G_FMINIMUMNUM;
  bool Propagate = Op == G_FMINIMUM || Op == G_FMAXIMUM;
  const LLT S1 = LLT::scalar(1), S64 = LLT::scalar(64);
  // For numerically equal inputs the only differing representations
  // are signed zeros. OR preserves the negative zero for min, AND the
  // positive zero for max. The unordered case is resolved below.
  auto Tie = B.buildInstr(Min ? G_OR : G_AND, {S64}, {A, C});
  auto Eq = B.buildFCmp(CmpInst::FCMP_OEQ, S1, A, C);
  auto UseA =
      B.buildFCmp(Min ? CmpInst::FCMP_ULT : CmpInst::FCMP_UGT, S1, A, C);
  auto Value = B.buildSelect(S64, Eq, Tie, B.buildSelect(S64, UseA, A, C));
  auto NaN = B.buildConstant(S64, 0x7ff8000000000000LL);
  if (Propagate) {
    auto Uno = B.buildFCmp(CmpInst::FCMP_UNO, S1, A, C);
    B.buildSelect(Dst, Uno, NaN, Value);
  } else {
    // If C alone is NaN the unordered comparison already picked A.
    auto BadA = B.buildFCmp(CmpInst::FCMP_UNO, S1, A, A);
    auto BadC = B.buildFCmp(CmpInst::FCMP_UNO, S1, C, C);
    B.buildSelect(Dst, BadA, B.buildSelect(S64, BadC, NaN, C), Value);
  }
}

void roundAway(MachineInstr &I, LLT Ty) {
  // Adding 0.5 before truncation would round values just below a tie
  // to the wrong integer. Subtract the integer part first.
  MachineIRBuilder B(I);
  auto [Dst, X] = I.getFirst2Regs();
  auto Abs = B.buildFAbs(Ty, X);
  auto Whole = B.buildInstr(G_INTRINSIC_TRUNC, {Ty}, {Abs});
  auto Frac = B.buildFSub(Ty, Abs, Whole);
  auto Up = B.buildFCmp(CmpInst::FCMP_OGE, LLT::scalar(1), Frac,
                        B.buildFConstant(Ty, 0.5));
  auto Rounded = B.buildSelect(
      Ty, Up, B.buildFAdd(Ty, Whole, B.buildFConstant(Ty, 1.0)), Whole);
  B.buildInstr(G_FCOPYSIGN, {Dst}, {Rounded, X});
}

class FloatLowering final : public MachineFunctionPass {
public:
  static char ID;
  FloatLowering() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Expand sm_120 floating operations";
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
        auto type = [&]() {
          return MF.getRegInfo().getType(I.getOperand(0).getReg());
        };
        switch (I.getOpcode()) {
        case G_FMINNUM:
        case G_FMAXNUM:
        case G_FMINIMUM:
        case G_FMAXIMUM:
        case G_FMINIMUMNUM:
        case G_FMAXIMUMNUM:
          if (type() != LLT::scalar(64))
            continue;
          doubleMinMax(I);
          break;
        case G_INTRINSIC_ROUND:
          if (type() != LLT::scalar(16) && type() != LLT::scalar(32) &&
              type() != LLT::scalar(64))
            SASS::fail(I, "round expects a scalar floating type");
          roundAway(I, type());
          break;
        default:
          continue;
        }
        I.eraseFromParent();
        Changed = true;
      }
    return Changed;
  }
};
char FloatLowering::ID;
} // namespace

MachineFunctionPass *SASS::createFloatPass() { return new FloatLowering(); }
