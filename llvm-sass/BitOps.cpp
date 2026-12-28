// Lower cross-word bit operations before legalizing their scalar pieces.
// The individual operations remain visible to combining and ordering.
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
class WordOps {
  MachineInstr &I;
  MachineIRBuilder B;
  MachineRegisterInfo &MRI;
  const LLT S1 = LLT::scalar(1), S32 = LLT::scalar(32), S64 = LLT::scalar(64);

  Register reg(unsigned N) { return I.getOperand(N).getReg(); }
  Register word(Register R, unsigned J) {
    Register Result = MRI.createGenericVirtualRegister(S32);
    B.buildInstr(SASS::WORD2).addDef(Result).addUse(R).addImm(J);
    return Result;
  }
  void pack(Register Lo, Register Hi) {
    B.buildInstr(SASS::PACK2).addDef(reg(0)).addUse(Lo).addUse(Hi);
  }

  void count(unsigned Op) {
    bool Trailing = Op == G_CTTZ || Op == G_CTTZ_ZERO_UNDEF;
    Register A = word(reg(1), Trailing ? 0 : 1),
             C = word(reg(1), Trailing ? 1 : 0);
    if (Op == G_CTPOP) {
      auto Hi = B.buildInstr(Op, {S32}, {A});
      auto Lo = B.buildInstr(Op, {S32}, {C});
      B.buildZExt(reg(0), B.buildAdd(S32, Hi, Lo));
      return;
    }
    // If the first word is nonzero, the shorter FLO.SH form suffices.
    // The second word still has to account for a completely zero input.
    unsigned NonZeroOp = Trailing ? G_CTTZ_ZERO_UNDEF : G_CTLZ_ZERO_UNDEF;
    auto First = B.buildInstr(NonZeroOp, {S32}, {A});
    auto Next = B.buildInstr(Op, {S32}, {C});
    auto Rest = B.buildAdd(S32, Next, B.buildConstant(S32, 32));
    auto Empty = B.buildICmp(CmpInst::ICMP_EQ, S1, A, B.buildConstant(S32, 0));
    B.buildZExt(reg(0), B.buildSelect(S32, Empty, Rest, First));
  }

  void narrowFunnel(unsigned Width, Register A, Register C, Register N,
                    bool Left) {
    // Both inputs fit in one register. An unsigned shift of the concatenation
    // yields the requested bits even at k=0 (left shift amount = Width).
    auto W = B.buildConstant(S32, Width);
    auto Hi = B.buildShl(S32, B.buildAnyExt(S32, A), W);
    auto Both = B.buildOr(S32, Hi, B.buildZExt(S32, C));
    auto Count = B.buildAnyExt(S32, N);
    auto K = B.buildAnd(S32, Count, B.buildConstant(S32, Width - 1));
    auto Shift = Left ? B.buildSub(S32, W, K) : K;
    B.buildTrunc(reg(0), B.buildLShr(S32, Both, Shift));
  }

  void wideFunnel(Register A, Register C, Register N, bool Left) {
    // A:C is a 128-bit window, with A in the high half. Shift bit 5
    // chooses two adjacent outputs from its three 32-bit funnels.
    Register A0 = word(A, 0), A1 = word(A, 1);
    Register C0 = C == A ? A0 : word(C, 0), C1 = C == A ? A1 : word(C, 1);
    auto *Amount = MRI.getVRegDef(N);
    Register Shift, Upper;
    bool Swap = false;
    if (Amount->getOpcode() == G_CONSTANT) {
      auto K = Amount->getOperand(1).getCImm()->getZExtValue();
      Swap = K & 32;
      Shift = B.buildConstant(S32, K & 31).getReg(0);
    } else {
      Shift = word(N, 0);
      auto Bit = B.buildAnd(S32, Shift, B.buildConstant(S32, 32));
      Upper = B.buildICmp(CmpInst::ICMP_NE, S1, Bit, B.buildConstant(S32, 0))
                  .getReg(0);
    }
    auto part = [&](Register Hi, Register Lo) {
      return B.buildInstr(Left ? G_FSHL : G_FSHR, {S32}, {Hi, Lo, Shift})
          .getReg(0);
    };
    auto choose = [&](Register X, Register Y) -> Register {
      if (!Upper)
        return Swap ? Y : X;
      return B.buildSelect(S32, Upper, Y, X).getReg(0);
    };
    Register Low = part(C1, C0), Mid = part(A0, C1),
             High = A == C ? Low : part(A1, A0);
    auto Lo = Left ? choose(Mid, Low) : choose(Low, Mid);
    auto Hi = Left ? choose(High, Mid) : choose(Mid, High);
    pack(Lo, Hi);
  }

  bool lower() {
    if (I.getNumExplicitDefs() != 1 || !isPreISelGenericOpcode(I.getOpcode()))
      return false;
    LLT Ty = MRI.getType(reg(0));
    if (!Ty.isScalar())
      return false;
    unsigned Op = I.getOpcode();
    if (Op == G_FSHL || Op == G_FSHR || Op == G_ROTL || Op == G_ROTR) {
      unsigned Width = Ty.getScalarSizeInBits();
      if (Width != 8 && Width != 16 && Width != 64)
        return false;
      bool Rot = Op == G_ROTL || Op == G_ROTR;
      bool Left = Op == G_FSHL || Op == G_ROTL;
      Register A = reg(1), C = Rot ? A : reg(2), N = reg(Rot ? 2 : 3);
      if (MRI.getType(N) != Ty)
        return false;
      if (Width == 64)
        wideFunnel(A, C, N, Left);
      else
        narrowFunnel(Width, A, C, N, Left);
      return true;
    }
    if (Ty != S64)
      return false;
    switch (Op) {
    case G_CTPOP:
    case G_CTLZ:
    case G_CTTZ:
    case G_CTLZ_ZERO_UNDEF:
    case G_CTTZ_ZERO_UNDEF:
      count(Op);
      return true;
    case G_BITREVERSE:
    case G_BSWAP: {
      auto Lo = B.buildInstr(Op, {S32}, {word(reg(1), 1)});
      auto Hi = B.buildInstr(Op, {S32}, {word(reg(1), 0)});
      pack(Lo.getReg(0), Hi.getReg(0));
      return true;
    }
    case G_ABS: {
      auto Neg = B.buildSub(S64, B.buildConstant(S64, 0), reg(1));
      B.buildSMax(reg(0), reg(1), Neg);
      return true;
    }
    default:
      return false;
    }
  }

public:
  WordOps(MachineInstr &I) : I(I), B(I), MRI(I.getMF()->getRegInfo()) {}
  bool run() {
    if (!lower())
      return false;
    I.eraseFromParent();
    return true;
  }
};

class BitOps final : public MachineFunctionPass {
public:
  static char ID;
  BitOps() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Lower sm_120 bit operations";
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
        Changed |= WordOps(I).run();
    return Changed;
  }
};
char BitOps::ID;
} // namespace

MachineFunctionPass *SASS::createBitOpsPass() { return new BitOps(); }
