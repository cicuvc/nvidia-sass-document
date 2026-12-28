// Fast common case for binary32 division. The slow edge retains the general
// G_FDIV, handled by Refine.cpp, for exceptional values and extreme scales.
#include "Refine.h"
#include "SASS.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/IntrinsicsNVPTX.h"
#include "llvm/IR/Verifier.h"

using namespace llvm;

namespace {
void expand(Instruction &I) {
  auto *Head = I.getParent();
  auto *End = Head->splitBasicBlock(I.getIterator(), "quotient");
  auto *Slow = BasicBlock::Create(Head->getContext(), "div.extreme",
                                  Head->getParent(), End);
  Head->getTerminator()->eraseFromParent();
  IRBuilder<> B(Head);
  B.SetCurrentDebugLocation(I.getDebugLoc());
  // Freeze at the original use. An unused poison result must never turn
  // into a poisoned branch condition.
  Value *X = B.CreateFreeze(I.getOperand(0));
  Value *Y = B.CreateFreeze(I.getOperand(1));
  auto bits = [&](Value *V) { return B.CreateBitCast(V, B.getInt32Ty()); };

  // Restrict magnitudes to [2^-62, 2^62). The quotient and reciprocal
  // are normal and the smallest nonzero residual fits normal FP32,
  // even with FTZ. Doubling the bit pattern discards the sign bit.
  auto distance = [&](Value *V) {
    auto *Twice = B.CreateMul(bits(V), B.getInt32(2));
    return B.CreateAdd(Twice, B.getInt32(0xbf000000));
  };
  // Keep one conditional branch. A bitwise OR overestimates the
  // bound when the two values are on opposite sides of 4.0.
  // Emit in a fixed order. The host compiler may evaluate call arguments
  // in either order, changing source IDs and subsequent schedules.
  auto *XDistance = distance(X);
  auto *Bound =
      B.CreateBinaryIntrinsic(Intrinsic::umax, XDistance, distance(Y));
  Value *Normal = B.CreateICmpULT(Bound, B.getInt32(0x7c000000));
  Value *R = B.CreateIntrinsic(Intrinsic::nvvm_rcp_approx_ftz_f, {Y});
  Value *Q0 = B.CreateFMul(X, R);
  Value *NegY = B.CreateFNeg(Y);
  Value *Error = B.CreateFMA(NegY, Q0, X);
  Value *Q = B.CreateFMA(Error, R, Q0);

  // The correction squares the seed error. Q can at worst be the
  // neighboring float across a midpoint. Determine which neighbor by
  // checking if the residual has the same sign as the numerator.
  Value *E = B.CreateFMA(NegY, Q, X);
  auto *Sign = B.CreateAShr(B.CreateXor(bits(X), bits(E)), B.getInt32(31));
  auto *Step = B.CreateOr(Sign, B.getInt32(1));
  auto *Next = B.CreateBitCast(B.CreateAdd(bits(Q), Step), B.getFloatTy());

  // A normal quotient of two binary32 values cannot be a midpoint:
  // after removing powers of two the denominator is odd. At the
  // threshold E is exact by cancellation. Step if 2E - Y*(Next-Q)
  // has the same sign as E. A zero residual always keeps Q.
  auto *Gap = B.CreateFSub(Next, Q);
  auto *D = B.CreateFMA(NegY, Gap, B.CreateFAdd(E, E));
  auto *Adjust = B.CreateICmpSGE(B.CreateXor(bits(E), bits(D)), B.getInt32(0));
  auto *Fast = B.CreateSelect(Adjust, Next, Q);
  B.CreateCondBr(Normal, End, Slow);

  B.SetInsertPoint(Slow);
  Value *Fallback = B.CreateFDiv(X, Y);
  B.CreateBr(End);
  B.SetInsertPoint(&I);
  auto *Result = B.CreatePHI(B.getFloatTy(), 2);
  Result->addIncoming(Fast, Head);
  Result->addIncoming(Fallback, Slow);
  Result->takeName(&I);
  I.replaceAllUsesWith(Result);
  I.eraseFromParent();
}
} // namespace

void SASS::lowerFP32Division(Function &F) {
  SmallVector<Instruction *> Work;
  for (Instruction &I : instructions(F))
    if (I.getOpcode() == Instruction::FDiv && I.getType()->isFloatTy())
      Work.push_back(&I);
  for (auto *I : Work)
    expand(*I);
  if (!Work.empty() && verifyFunction(F, &errs()))
    fail("invalid guarded binary32 division");
}
