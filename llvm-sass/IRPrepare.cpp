// Optional IR preparation for unoptimized Clang device bitcode. Inline
// reachable helpers in postorder, then promote non-escaping private storage.
#include "SASS.h"
#include "llvm/ADT/SmallPtrSet.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/LegacyPassManager.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Verifier.h"
#include "llvm/Transforms/InstCombine/InstCombine.h"
#include "llvm/Transforms/Scalar.h"
#include "llvm/Transforms/Utils.h"
#include "llvm/Transforms/Utils/Cloning.h"

using namespace llvm;

namespace {
struct DeviceCalls {
  SmallPtrSet<Function *, 8> Active, Done;
  SmallVector<Function *, 8> Order;

  void visit(Function &F) {
    if (Done.count(&F))
      return;
    if (!Active.insert(&F).second)
      SASS::fail("recursive device function: " + F.getName());
    for (auto &I : instructions(F)) {
      auto *CB = dyn_cast<CallBase>(&I);
      if (!CB || CB->isInlineAsm() ||
          CB->getIntrinsicID() != Intrinsic::not_intrinsic)
        continue;
      auto *Callee = CB->getCalledFunction();
      if (!Callee || !isa<CallInst>(CB))
        SASS::fail("expected a direct device call in " + F.getName());
      if (Callee->isDeclaration() || Callee->isVarArg())
        SASS::fail("need a non-variadic definition for device function " +
                   Callee->getName());
      if (Callee->getDenormalMode(APFloat::IEEEsingle()) !=
              F.getDenormalMode(APFloat::IEEEsingle()) ||
          Callee->getDenormalMode(APFloat::IEEEdouble()) !=
              F.getDenormalMode(APFloat::IEEEdouble()))
        SASS::fail("incompatible denormal modes in device function " +
                   Callee->getName());
      visit(*Callee);
    }
    Active.erase(&F);
    Done.insert(&F);
    Order.push_back(&F);
  }
};

void inlineCalls(Function &F) {
  SmallVector<CallInst *> Calls;
  for (auto &I : instructions(F)) {
    auto *CI = dyn_cast<CallInst>(&I);
    if (CI && !CI->isInlineAsm() &&
        CI->getIntrinsicID() == Intrinsic::not_intrinsic)
      Calls.push_back(CI);
  }
  for (auto *CI : Calls) {
    InlineFunctionInfo Info;
    auto Result = InlineFunction(*CI, Info);
    if (!Result.isSuccess())
      SASS::fail("cannot inline " + CI->getCalledFunction()->getName() + ": " +
                 Result.getFailureReason());
  }
}
} // namespace

void SASS::prepareIR(Function &Entry) {
  DeviceCalls Graph;
  Graph.visit(Entry);
  std::string Reservations;
  for (auto *F : Graph.Order) {
    // Unoptimized Clang emits both attributes even for small leaf helpers.
    F->removeFnAttr(Attribute::OptimizeNone);
    F->removeFnAttr(Attribute::NoInline);
    if (auto A = F->getFnAttribute("sass.reserve"); A.isValid()) {
      if (!Reservations.empty())
        Reservations += ',';
      Reservations += A.getValueAsString().str();
    }
    insertBindingUses(*F);
    inlineCalls(*F);
  }
  if (!Reservations.empty())
    Entry.addFnAttr("sass.reserve", Reservations);
  legacy::FunctionPassManager PM(Entry.getParent());
  PM.add(createSROAPass(false));
  PM.add(createPromoteMemoryToRegisterPass());
  PM.add(createInstructionCombiningPass());
  PM.add(createCFGSimplificationPass());
  // Balance residual switches before IRTranslator emits compare chains.
  PM.add(createLowerSwitchPass());
  PM.doInitialization();
  PM.run(Entry);
  PM.doFinalization();
  if (verifyFunction(Entry, &errs()))
    fail("invalid prepared IR");
}
