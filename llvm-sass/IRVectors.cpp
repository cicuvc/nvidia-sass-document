// Scalarize shapes that do not fit the native halfword and word tuples.
// Leave the common case to VectorLowering so global and shared memory
// operations can retain their original tuple width.
#include "SASS.h"
#include "llvm/Analysis/TargetTransformInfoImpl.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/IntrinsicInst.h"
#include "llvm/IR/LegacyPassManager.h"
#include "llvm/IR/Verifier.h"
#include "llvm/Transforms/Scalar.h"
#include "llvm/Transforms/Scalar/Scalarizer.h"
#include "llvm/Transforms/Utils/LoopUtils.h"

using namespace llvm;

namespace {
// Keep conditions as individual i1 values. A scalarized masked access
// must not speculatively dereference any inactive address.
class VectorTTI final : public TargetTransformInfoImplCRTPBase<VectorTTI> {
public:
  explicit VectorTTI(const Function &F)
      : TargetTransformInfoImplCRTPBase(F.getDataLayout()) {}
  bool hasBranchDivergence(const Function *) const override { return true; }
};

bool masked(Intrinsic::ID ID) {
  switch (ID) {
  case Intrinsic::masked_load:
  case Intrinsic::masked_store:
  case Intrinsic::masked_gather:
  case Intrinsic::masked_scatter:
  case Intrinsic::masked_expandload:
  case Intrinsic::masked_compressstore:
    return true;
  default:
    return false;
  }
}

bool needsScalarization(Type *T) {
  if (isa<ScalableVectorType>(T))
    SASS::fail("sm_120 requires fixed-length vectors");
  auto *V = dyn_cast<FixedVectorType>(T);
  if (!V)
    return false;
  unsigned N = V->getNumElements(), Bits = V->getScalarSizeInBits();
  return !(N == 2 && Bits == 16) && !((N == 2 || N == 4) && Bits == 32);
}

// Scalarizer leaves reductions intact and would rebuild the entire
// vector with insertelements. Expand these uses first, preserving the
// accumulator and lane order even when reassociation is permitted.
void reduce(IntrinsicInst &I) {
  unsigned Op = 0;
  Intrinsic::ID MinMax = Intrinsic::not_intrinsic;
  switch (I.getIntrinsicID()) {
  case Intrinsic::vector_reduce_add:
  case Intrinsic::vector_reduce_mul:
  case Intrinsic::vector_reduce_and:
  case Intrinsic::vector_reduce_or:
  case Intrinsic::vector_reduce_xor:
  case Intrinsic::vector_reduce_fadd:
  case Intrinsic::vector_reduce_fmul:
    Op = getArithmeticReductionInstruction(I.getIntrinsicID());
    break;
  case Intrinsic::vector_reduce_umin:
  case Intrinsic::vector_reduce_umax:
  case Intrinsic::vector_reduce_smin:
  case Intrinsic::vector_reduce_smax:
  case Intrinsic::vector_reduce_fmin:
  case Intrinsic::vector_reduce_fmax:
  case Intrinsic::vector_reduce_fminimum:
  case Intrinsic::vector_reduce_fmaximum:
    MinMax = getMinMaxReductionIntrinsicOp(I.getIntrinsicID());
    break;
  default:
    return;
  }
  Value *Vec = I.getArgOperand(I.arg_size() - 1);
  auto *Ty = cast<FixedVectorType>(Vec->getType());
  if (!needsScalarization(Ty) && Ty->getScalarSizeInBits() == 32)
    return;
  IRBuilder<> B(&I);
  if (isa<FPMathOperator>(I))
    B.setFastMathFlags(I.getFastMathFlags());
  Value *Acc = I.arg_size() == 2 ? I.getArgOperand(0) : nullptr;
  for (unsigned K = 0; K < Ty->getNumElements(); ++K) {
    auto *Element = B.CreateExtractElement(Vec, K);
    if (!Acc)
      Acc = Element;
    else if (Op)
      Acc = B.CreateBinOp(Instruction::BinaryOps(Op), Acc, Element);
    else
      Acc = B.CreateBinaryIntrinsic(MinMax, Acc, Element);
  }
  I.replaceAllUsesWith(Acc);
  I.eraseFromParent();
}
} // namespace

void SASS::lowerVectors(Function &F) {
  bool Needed = false, Masked = false;
  ScalarizerPassOptions Options;
  SmallVector<IntrinsicInst *> Calls;
  for (auto &I : instructions(F)) {
    bool SplitResult = needsScalarization(I.getType());
    Needed |= SplitResult;
    for (auto &Use : I.operands())
      Needed |= needsScalarization(Use->getType());
    if (auto *S = dyn_cast<StoreInst>(&I)) {
      bool SplitValue = needsScalarization(S->getValueOperand()->getType());
      Options.ScalarizeLoadStore |= SplitValue;
    }
    if (isa<LoadInst>(I))
      Options.ScalarizeLoadStore |= SplitResult;
    if (auto *Call = dyn_cast<IntrinsicInst>(&I))
      Calls.push_back(Call);
  }
  for (auto *Call : Calls) {
    if (masked(Call->getIntrinsicID())) {
      Masked = true;
      // An all-true mask can turn into a single vector access.
      Type *Ty = Call->getType()->isVoidTy() ? Call->getArgOperand(0)->getType()
                                             : Call->getType();
      Options.ScalarizeLoadStore |= needsScalarization(Ty);
    }
    reduce(*Call);
  }
  if (!Needed && !Masked)
    return;

  // This step legalizes the IR, even on an optnone kernel.
  bool OptNone = F.hasOptNone();
  if (OptNone)
    F.removeFnAttr(Attribute::OptimizeNone);
  legacy::FunctionPassManager PM(F.getParent());
  if (Masked) {
    PM.add(createTargetTransformInfoWrapperPass(
        TargetIRAnalysis([](const Function &F) {
          return TargetTransformInfo(std::make_unique<VectorTTI>(F));
        })));
    PM.add(createScalarizeMaskedMemIntrinLegacyPass());
  }
  PM.add(createScalarizerPass(Options));
  PM.doInitialization();
  PM.run(F);
  PM.doFinalization();
  if (OptNone)
    F.addFnAttr(Attribute::OptimizeNone);
  if (verifyFunction(F, &errs()))
    fail("invalid scalarized vectors");
}
