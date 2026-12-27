// Preserve floating-point formats before bfloat is remapped to half storage.
#include "SASS.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/IntrinsicInst.h"

using namespace llvm;

void SASS::prepareFPIntrinsics(Function &F) {
  SmallVector<IntrinsicInst *> Work;
  SmallVector<Instruction *> HalfPairs;
  for (auto &I : instructions(F)) {
    auto *Call = dyn_cast<IntrinsicInst>(&I);
    if (auto *Ty = dyn_cast<FixedVectorType>(I.getType());
        Ty && Ty->getNumElements() == 2 && Ty->getScalarSizeInBits() == 16 &&
        (I.getOpcode() == Instruction::FDiv ||
         (Call && Call->getIntrinsicID() == Intrinsic::sqrt)))
      HalfPairs.push_back(&I);
    if (!Call)
      continue;
    switch (Call->getIntrinsicID()) {
    case Intrinsic::round:
    case Intrinsic::is_fpclass:
      Work.push_back(Call);
      break;
    default:
      break;
    }
  }
  for (auto *I : HalfPairs) {
    IRBuilder<> B(I);
    Value *Pair = PoisonValue::get(I->getType());
    for (unsigned Lane = 0; Lane < 2; ++Lane) {
      Value *X = B.CreateExtractElement(I->getOperand(0), Lane);
      Value *Y =
          I->getOpcode() == Instruction::FDiv
              ? B.CreateFDiv(X, B.CreateExtractElement(I->getOperand(1), Lane))
              : B.CreateUnaryIntrinsic(Intrinsic::sqrt, X);
      Pair = B.CreateInsertElement(Pair, Y, Lane);
    }
    Pair->takeName(I);
    I->replaceAllUsesWith(Pair);
    I->eraseFromParent();
  }
  for (auto *Call : Work) {
    IRBuilder<> B(Call);
    Value *X = Call->getArgOperand(0);
    Type *Ty = X->getType();
    Value *R;
    if (Call->getIntrinsicID() == Intrinsic::is_fpclass) {
      if (!Ty->isBFloatTy())
        continue;
      // FP32 has the same exponent layout. Shift the bits instead of
      // widening through FP arithmetic, which could quiet an sNaN or FTZ.
      auto *Bits =
          B.CreateZExt(B.CreateBitCast(X, B.getInt16Ty()), B.getInt32Ty());
      auto *Wide = B.CreateBitCast(B.CreateShl(Bits, 16), B.getFloatTy());
      R = B.CreateIntrinsic(Intrinsic::is_fpclass, {B.getFloatTy()},
                            {Wide, Call->getArgOperand(1)});
    } else {
      if (!Ty->getScalarType()->isBFloatTy() &&
          !(Ty->isVectorTy() && Ty->getScalarType()->isHalfTy()))
        continue;
      // An integral result of rounding a finite 16-bit input fits its
      // source format exactly. Every non-integral input fits in FP32.
      Type *Wide = B.getFloatTy();
      if (Ty->isVectorTy())
        Wide = VectorType::get(Wide, cast<VectorType>(Ty)->getElementCount());
      auto *V =
          B.CreateUnaryIntrinsic(Intrinsic::round, B.CreateFPExt(X, Wide));
      R = B.CreateFPTrunc(V, Ty);
    }
    R->takeName(Call);
    Call->replaceAllUsesWith(R);
    Call->eraseFromParent();
  }
}
