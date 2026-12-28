// A fixed-trip restoring divide for targets without integer division.
// Run before IRTranslator so that LLVM maintains successor PHIs, and the
// machine uniformity analysis sees a uniform loop even for lane-varying data.
#include "SASS.h"
#include "llvm/ADT/DenseMap.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/Verifier.h"

using namespace llvm;

namespace {
using Group = SmallVector<BinaryOperator *, 2>;

void expand(Group &Ops) {
  auto *I = Ops.front();
  auto *Original = I->getType();
  unsigned Width = Original->getIntegerBitWidth();
  auto *Head = I->getParent();
  auto *End = Head->splitBasicBlock(I->getIterator(), "div.end");
  auto *Loop = BasicBlock::Create(Head->getContext(), "div.step",
                                  Head->getParent(), End);
  Head->getTerminator()->setSuccessor(0, Loop);
  IRBuilder<> B(Head->getTerminator());
  B.SetCurrentDebugLocation(I->getDebugLoc());
  bool Signed = I->getOpcode() == Instruction::SDiv ||
                I->getOpcode() == Instruction::SRem;
  auto *Ty = B.getIntNTy(std::max(Width, 32u));
  auto *Zero = ConstantInt::get(Ty, 0);
  auto input = [&](unsigned N) {
    auto *V = B.CreateFreeze(I->getOperand(N));
    return B.CreateIntCast(V, Ty, Signed);
  };
  auto *A = input(0);
  auto *D = input(1);
  Value *NegA = nullptr, *NegD = nullptr;
  if (Signed) {
    NegA = B.CreateICmpSLT(A, Zero);
    NegD = B.CreateICmpSLT(D, Zero);
    A = B.CreateSelect(NegA, B.CreateNeg(A), A);
    D = B.CreateSelect(NegD, B.CreateNeg(D), D);
  }
  unsigned Bits = Ty->getIntegerBitWidth();
  if (Width < Bits)
    A = B.CreateShl(A, Bits - Width);

  B.SetInsertPoint(Loop);
  auto *Q = B.CreatePHI(Ty, 2, "div.q");
  auto *R = B.CreatePHI(Ty, 2, "div.r");
  auto *N = B.CreatePHI(B.getInt32Ty(), 2, "div.count");
  Q->addIncoming(A, Head);
  R->addIncoming(Zero, Head);
  N->addIncoming(B.getInt32(Width), Head);
  // R is at most the already-consumed prefix. The next shift fits in Ty
  // on every step, including when D has its most significant bit set.
  auto *TwiceR = B.CreateShl(R, 1);
  auto *Trial = B.CreateOr(TwiceR, B.CreateLShr(Q, Bits - 1));
  auto *Fits = B.CreateICmpUGE(Trial, D);
  auto *NextR = B.CreateSelect(Fits, B.CreateSub(Trial, D), Trial);
  auto *TwiceQ = B.CreateShl(Q, 1);
  auto *NextQ = B.CreateOr(TwiceQ, B.CreateZExt(Fits, Ty));
  auto *NextN = B.CreateSub(N, B.getInt32(1));
  Q->addIncoming(NextQ, Loop);
  R->addIncoming(NextR, Loop);
  N->addIncoming(NextN, Loop);
  B.CreateCondBr(B.CreateICmpNE(NextN, B.getInt32(0)), Loop, End);

  B.SetInsertPoint(I);
  if (Signed) {
    auto *NegQ = B.CreateXor(NegA, NegD);
    NextQ = B.CreateSelect(NegQ, B.CreateNeg(NextQ), NextQ);
    NextR = B.CreateSelect(NegA, B.CreateNeg(NextR), NextR);
  }
  NextQ = B.CreateTruncOrBitCast(NextQ, Original);
  NextR = B.CreateTruncOrBitCast(NextR, Original);
  for (auto *Op : Ops) {
    bool Rem = Op->getOpcode() == Instruction::SRem ||
               Op->getOpcode() == Instruction::URem;
    Op->replaceAllUsesWith(Rem ? NextR : NextQ);
    Op->eraseFromParent();
  }
}
} // namespace

void SASS::lowerVariableDivision(Function &F) {
  // A quotient/remainder pair in one block uses a single loop.
  using Key = std::tuple<BasicBlock *, Value *, Value *, unsigned>;
  DenseMap<Key, unsigned> Seen;
  SmallVector<Group> Work;
  for (auto &I : instructions(F)) {
    auto *Op = dyn_cast<BinaryOperator>(&I);
    if (!Op || !Op->getType()->isIntegerTy() ||
        isa<ConstantInt>(Op->getOperand(1)))
      continue;
    unsigned Code = Op->getOpcode();
    bool Signed = Code == Instruction::SDiv || Code == Instruction::SRem;
    if (!Signed && Code != Instruction::UDiv && Code != Instruction::URem)
      continue;
    unsigned Width = Op->getType()->getIntegerBitWidth();
    if (Width != 8 && Width != 16 && Width != 32 && Width != 64)
      fail("expected i8, i16, i32 or i64 integer division");
    Key K{Op->getParent(), Op->getOperand(0), Op->getOperand(1), Signed};
    auto [It, New] = Seen.try_emplace(K, Work.size());
    if (New)
      Work.emplace_back();
    Work[It->second].push_back(Op);
  }
  for (auto &Ops : Work)
    expand(Ops);
  if (!Work.empty() && verifyFunction(F, &errs()))
    fail("invalid division expansion");
}
