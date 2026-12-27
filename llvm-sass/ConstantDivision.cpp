// Apply LLVM's division-by-constant recipes using generic MIR operations.
// Multiplication of the high half is legalized alongside checked arithmetic.
#include "SASS.h"
#include "llvm/ADT/DenseMap.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/GlobalISel/Utils.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/Support/DivisionByConstantInfo.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
// The first division or remainder in a block defines the numerator
// extension and quotient. Keep separate result copies for pinned IR values.
using Quotients = DenseMap<std::tuple<Register, uint64_t, unsigned>,
                           std::pair<Register, Register>>;

class Divide {
  MachineIRBuilder B;
  MachineRegisterInfo &MRI;
  LLT Ty;

  Register imm(const APInt &Value) {
    return B.buildConstant(Ty, Value).getReg(0);
  }
  Register shift(Register X, unsigned N, bool Signed = false) {
    if (!N)
      return X;
    return B
        .buildInstr(Signed ? G_ASHR : G_LSHR, {Ty}, {X, B.buildConstant(Ty, N)})
        .getReg(0);
  }
  Register unsignedQuotient(Register A, const APInt &D) {
    if (D.isPowerOf2())
      return shift(A, D.logBase2());
    auto M = UnsignedDivisionByConstantInfo::get(D);
    auto X = shift(A, M.PreShift);
    Register Q = B.buildUMulH(Ty, X, imm(M.Magic)).getReg(0);
    if (M.IsAdd) {
      auto Diff = B.buildSub(Ty, A, Q);
      Q = B.buildAdd(Ty, Q, shift(Diff.getReg(0), 1)).getReg(0);
    }
    return shift(Q, M.PostShift);
  }
  Register signedQuotient(Register A, const APInt &D) {
    unsigned W = D.getBitWidth();
    if (D.abs().isPowerOf2()) {
      unsigned N = D.abs().logBase2();
      if (N) {
        auto Bias = shift(shift(A, W - 1, true), W - N);
        A = shift(B.buildAdd(Ty, A, Bias).getReg(0), N, true);
      }
      return D.isNegative() ? B.buildNeg(Ty, A).getReg(0) : A;
    }
    auto M = SignedDivisionByConstantInfo::get(D);
    Register Q = B.buildSMulH(Ty, A, imm(M.Magic)).getReg(0);
    if (D.isStrictlyPositive() && M.Magic.isNegative())
      Q = B.buildAdd(Ty, Q, A).getReg(0);
    if (D.isNegative() && M.Magic.isStrictlyPositive())
      Q = B.buildSub(Ty, Q, A).getReg(0);
    Q = shift(Q, M.ShiftAmount, true);
    // Arithmetic right shift rounds down. Adjust negative quotients to zero.
    return B.buildAdd(Ty, Q, shift(Q, W - 1)).getReg(0);
  }

public:
  explicit Divide(MachineInstr &I) : B(I), MRI(I.getMF()->getRegInfo()) {}
  void expand(MachineInstr &I, Quotients &Cache) {
    auto [Dst, A, Divisor] = I.getFirst3Regs();
    LLT Src = MRI.getType(Dst);
    if (!(Src == LLT::scalar(8) || Src == LLT::scalar(16) ||
          Src == LLT::scalar(32) || Src == LLT::scalar(64)))
      SASS::fail(I, "expected i8, i16, i32 or i64 division");
    bool Signed = I.getOpcode() == G_SDIV || I.getOpcode() == G_SREM;
    bool Rem = I.getOpcode() == G_UREM || I.getOpcode() == G_SREM;
    auto Value = getIConstantVRegValWithLookThrough(Divisor, MRI);
    if (!Value)
      SASS::fail(I, "variable divisor was not expanded");
    Ty = LLT::scalar(std::max(Src.getScalarSizeInBits(), 32u));
    APInt D = Signed ? Value->Value.sextOrTrunc(Ty.getScalarSizeInBits())
                     : Value->Value.zextOrTrunc(Ty.getScalarSizeInBits());
    auto &Cached = Cache[{A, D.getZExtValue(), Signed}];
    if (!Cached.first) {
      if (Ty != Src)
        A = B.buildInstr(Signed ? G_SEXT : G_ZEXT, {Ty}, {A}).getReg(0);
      Cached.first = A;
    } else {
      A = Cached.first;
    }
    Register Result;
    if (D.isZero()) {
      // LLVM leaves division by zero undefined. Do not call the recipe
      // generators on zero even for instructions in a dead block.
      Result = B.buildConstant(Ty, 0).getReg(0);
    } else if (Rem && D.isPowerOf2() && !Signed) {
      Result = B.buildAnd(Ty, A, imm(D - 1)).getReg(0);
    } else {
      if (!Cached.second)
        Cached.second = Signed ? signedQuotient(A, D) : unsignedQuotient(A, D);
      Result = Cached.second;
      if (Rem) {
        auto Product = B.buildMul(Ty, Result, imm(-D));
        Result = B.buildAdd(Ty, A, Product).getReg(0);
      }
    }
    if (Ty != Src)
      B.buildTrunc(Dst, Result);
    else
      B.buildCopy(Dst, Result);
    I.eraseFromParent();
  }
};

class ConstantDivision final : public MachineFunctionPass {
public:
  static char ID;
  ConstantDivision() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Lower sm_120 integer division by a constant";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    bool Changed = false;
    for (auto &BB : MF) {
      Quotients Cache;
      for (auto &I : make_early_inc_range(BB)) {
        unsigned Op = I.getOpcode();
        if (Op == G_UDIV || Op == G_SDIV || Op == G_UREM || Op == G_SREM) {
          Divide(I).expand(I, Cache);
          Changed = true;
        }
      }
    }
    return Changed;
  }
};
char ConstantDivision::ID;
} // namespace

MachineFunctionPass *SASS::createConstantDivisionPass() {
  return new ConstantDivision();
}
