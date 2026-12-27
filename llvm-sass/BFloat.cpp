// The LLVM 23 IRTranslator in the supported SDK refuses bfloat operands.
// Preserve their exact bits in half-typed storage and use target-specific
// calls for all format-sensitive operations. CallLowering consumes these
// before the MIR legalizer. User device calls have already been rejected.
#include "SASS.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/IntrinsicsNVPTX.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Verifier.h"
#include "llvm/Transforms/Utils/Cloning.h"

using namespace llvm;

namespace {
bool bf(Type *T) { return T->getScalarType()->isBFloatTy(); }
bool hasBF(const Instruction &I) {
  return bf(I.getType()) ||
         llvm::any_of(I.operands(), [](Value *V) { return bf(V->getType()); });
}

struct StorageTypes : ValueMapTypeRemapper {
  Type *remapType(Type *T) override {
    if (auto *F = dyn_cast<FunctionType>(T)) {
      SmallVector<Type *> Args;
      for (auto *Arg : F->params())
        Args.push_back(remapType(Arg));
      return FunctionType::get(remapType(F->getReturnType()), Args,
                               F->isVarArg());
    }
    if (!bf(T))
      return T;
    Type *Half = Type::getHalfTy(T->getContext());
    if (T->isVectorTy()) {
      if (T->isScalableTy() || cast<FixedVectorType>(T)->getNumElements() != 2)
        SASS::fail("expected scalar or two-element bfloat");
      return FixedVectorType::get(Half, 2);
    }
    return Half;
  }

  Constant *bits(Constant *C) {
    Type *Ty = remapType(C->getType());
    if (isa<PoisonValue>(C))
      return PoisonValue::get(Ty);
    if (isa<UndefValue>(C))
      return UndefValue::get(Ty);
    if (auto *FP = dyn_cast<ConstantFP>(C))
      return ConstantFP::get(
          Ty->getContext(),
          APFloat(APFloat::IEEEhalf(), FP->getValueAPF().bitcastToAPInt()));
    if (Ty->isVectorTy()) {
      SmallVector<Constant *, 2> V;
      for (unsigned J : {0u, 1u}) {
        auto *Elt = C->getAggregateElement(J);
        if (!Elt)
          SASS::fail("unsupported bfloat vector constant");
        V.push_back(bits(Elt));
      }
      return ConstantVector::get(V);
    }
    SASS::fail("unsupported bfloat constant");
  }
};

// These private markers are created only after validating the input function.
// Keep them separate from unknown declarations already present in the module.
class Markers {
  DenseMap<std::pair<unsigned, FunctionType *>, Function *> Decls;
  Module &M;
  CallInst *emit(Instruction &At, unsigned Code, Type *Ty,
                 ArrayRef<Value *> Args) {
    SmallVector<Type *> Types;
    for (auto *V : Args)
      Types.push_back(V->getType());
    auto *FT = FunctionType::get(Ty, Types, false);
    auto *&F = Decls[{Code, FT}];
    if (!F) {
      F = Function::Create(FT, GlobalValue::ExternalLinkage, "__sass_bfloat",
                           M);
      F->setDoesNotAccessMemory();
      F->setDoesNotThrow();
      F->addFnAttr(Attribute::WillReturn);
      F->addFnAttr("sass.bfloat", std::to_string(Code));
    }
    return IRBuilder<>(&At).CreateCall(F, Args);
  }

public:
  explicit Markers(Module &M) : M(M) {}
  void rewrite(const Instruction &Orig, Instruction &I) {
    unsigned Code;
    std::optional<unsigned> Mode;
    SmallVector<Value *, 3> Args;
    if (auto *CB = dyn_cast<CallBase>(&I)) {
      if (CB->isInlineAsm() || CB->getIntrinsicID() == Intrinsic::sideeffect)
        return;
      Args.append(CB->arg_begin(), CB->arg_end());
    } else {
      Args.append(I.op_begin(), I.op_end());
    }
    if (Args.empty())
      SASS::fail("unsupported bfloat operation without inputs");
    auto *TypeOut = I.getType();
    auto *TypeIn = Args.front()->getType();
    bool WideOut = TypeOut->getScalarSizeInBits() == 64;
    bool WideIn = TypeIn->getScalarSizeInBits() == 64;
    auto isInteger = [](Type *T) {
      return T->isIntegerTy(8) || T->isIntegerTy(16) || T->isIntegerTy(32) ||
             T->isIntegerTy(64);
    };
    switch (I.getOpcode()) {
    case Instruction::Load:
    case Instruction::Store:
    case Instruction::PHI:
    case Instruction::BitCast:
    case Instruction::Select:
    case Instruction::Freeze:
    case Instruction::ExtractElement:
    case Instruction::InsertElement:
    case Instruction::ShuffleVector:
    case Instruction::FNeg:
      return;
    case Instruction::FAdd:
      Code = SASS::HADD2_BF16;
      break;
    case Instruction::FSub:
      Code = SASS::HSUB2_BF16;
      break;
    case Instruction::FDiv:
      Code = SASS::BF16_DIV;
      break;
    case Instruction::FMul:
      Code = SASS::HMUL2_BF16;
      break;
    case Instruction::FCmp:
      if (TypeIn->isVectorTy())
        SASS::fail("vector bfloat comparison unsupported");
      Code = SASS::HSETP2_BF16;
      break;
    case Instruction::FPExt:
      if (!(TypeOut->getScalarType()->isFloatTy() ||
            (WideOut && TypeOut->isDoubleTy())))
        SASS::fail("bfloat2 conversion expects float2");
      Code = TypeIn->isVectorTy() ? SASS::BF2F_PAIR
             : WideOut            ? SASS::BF2F_DW
                                  : SASS::BF2F_WW;
      break;
    case Instruction::FPTrunc:
      if (!(TypeIn->getScalarType()->isFloatTy() ||
            (WideIn && TypeIn->isDoubleTy())))
        SASS::fail("bfloat2 conversion expects float2");
      Code = TypeOut->isVectorTy() ? SASS::F2BF_PAIR
             : WideIn              ? SASS::F2BF_WD
                                   : SASS::F2BF_WW;
      break;
    case Instruction::SIToFP:
    case Instruction::UIToFP:
      if (!isInteger(TypeIn))
        SASS::fail("expected a scalar integer for bfloat conversion");
      Code = WideIn ? SASS::I2BF_WD : SASS::I2BF_WW;
      break;
    case Instruction::FPToSI:
    case Instruction::FPToUI:
      if (!isInteger(TypeOut))
        SASS::fail("expected a scalar integer for bfloat conversion");
      Code = WideOut ? SASS::BF2I_DW : SASS::BF2I_WW;
      break;
    case Instruction::Call: {
      switch (cast<CallInst>(Orig).getIntrinsicID()) {
      case Intrinsic::sqrt:
        Code = SASS::BF16_SQRT;
        break;
      case Intrinsic::copysign:
        Code = SASS::COPYSIGN16;
        break;
      case Intrinsic::minnum:
      case Intrinsic::minimum:
      case Intrinsic::minimumnum:
      case Intrinsic::maxnum:
      case Intrinsic::maximum:
      case Intrinsic::maximumnum: {
        auto ID = cast<CallInst>(Orig).getIntrinsicID();
        bool Max = ID == Intrinsic::maxnum || ID == Intrinsic::maximum ||
                   ID == Intrinsic::maximumnum;
        bool NaN = ID == Intrinsic::minimum || ID == Intrinsic::maximum;
        Mode = Max + 2 * NaN;
        Code = SASS::HMNMX2_BF16;
        break;
      }
      case Intrinsic::floor:
      case Intrinsic::ceil:
      case Intrinsic::trunc:
      case Intrinsic::rint:
      case Intrinsic::nearbyint:
      case Intrinsic::roundeven: {
        auto ID = cast<CallInst>(Orig).getIntrinsicID();
        Mode = ID == Intrinsic::floor   ? 1
               : ID == Intrinsic::ceil  ? 2
               : ID == Intrinsic::trunc ? 3
                                        : 0;
        Code = TypeOut->isVectorTy() ? SASS::FRND_BF16X2 : SASS::FRND_BF16;
        break;
      }
      case Intrinsic::fma:
        Code = SASS::HFMA2_BF16;
        break;
      case Intrinsic::fabs:
        Code = SASS::HABS2;
        break;
      case Intrinsic::nvvm_f2bf16_rn:
        Code = SASS::F2BF_WW;
        break;
      case Intrinsic::nvvm_ff2bf16x2_rn:
        Code = SASS::F2BF_TWO;
        break;
      default:
        SASS::fail("unsupported bfloat intrinsic");
      }
      break;
    }
    default:
      SASS::fail(Twine("unsupported bfloat operation: ") +
                 Orig.getOpcodeName());
    }
    auto *C = emit(I, Code, TypeOut, Args);
    C->takeName(&I);
    C->copyMetadata(I, {I.getContext().getMDKindID("sass.bind")});
    C->setDebugLoc(I.getDebugLoc());
    if (isa<FPMathOperator>(I) && isa<FPMathOperator>(C))
      C->copyFastMathFlags(&I);
    if (Mode)
      C->addFnAttr(
          Attribute::get(I.getContext(), "sass.mode", std::to_string(*Mode)));
    if (auto *Cmp = dyn_cast<FCmpInst>(&I))
      C->addFnAttr(Attribute::get(I.getContext(), "sass.condition",
                                  std::to_string(Cmp->getPredicate())));
    if (isa<SIToFPInst, FPToSIInst>(I))
      C->addFnAttr(Attribute::get(I.getContext(), "sass.signed"));
    I.replaceAllUsesWith(C);
    I.eraseFromParent();
  }
};
} // namespace

Function &SASS::prepareBFloat(Function &F) {
  if (!llvm::any_of(F.args(),
                    [](const Argument &A) { return bf(A.getType()); }) &&
      !llvm::any_of(instructions(F), hasBF))
    return F;
  StorageTypes Types;
  ValueToValueMapTy Map;
  auto *FT = cast<FunctionType>(Types.remapType(F.getFunctionType()));
  auto *New = Function::Create(FT, F.getLinkage(), "", F.getParent());
  for (auto &A : F.args()) {
    auto *Replacement = New->getArg(A.getArgNo());
    Replacement->setName(A.getName());
    Map[&A] = Replacement;
  }
  for (auto &I : instructions(F))
    for (auto &Op : I.operands())
      if (auto *C = dyn_cast<Constant>(Op); C && bf(C->getType()))
        Map[C] = Types.bits(C);
  SmallVector<ReturnInst *> Returns;
  CloneFunctionInto(New, &F, Map, CloneFunctionChangeType::LocalChangesOnly,
                    Returns, "", nullptr, &Types);
  Markers M(*F.getParent());
  for (auto &I : instructions(F))
    if (hasBF(I))
      M.rewrite(I, *cast<Instruction>(Map.lookup(&I)));
  New->takeName(&F);
  F.replaceAllUsesWith(New);
  F.eraseFromParent();
  if (verifyFunction(*New, &errs()))
    SASS::fail("invalid bfloat lowering");
  return *New;
}
