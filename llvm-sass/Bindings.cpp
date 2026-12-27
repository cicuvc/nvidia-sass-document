#include "Bindings.h"
#include "SASS.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"

using namespace llvm;

void SASS::insertBindingUses(Function &F) {
  // Gather first: inserting fake uses must not invalidate the instruction walk.
  SmallVector<std::pair<Value *, StringRef>> Work;
  for (Argument &Arg : F.args()) {
    auto Attr = F.getAttributes().getParamAttr(Arg.getArgNo(), "sass.bind");
    if (Attr.isValid())
      Work.emplace_back(&Arg, Attr.getValueAsString());
  }
  for (auto &I : instructions(F)) {
    auto *MD = I.getMetadata("sass.bind");
    if (!MD)
      continue;
    if (I.isTerminator() || !I.getType()->isSingleValueType() ||
        MD->getNumOperands() != 1 ||
        !isa_and_nonnull<MDString>(MD->getOperand(0)))
      fail("!sass.bind requires a single-result value and one register name");
    Work.emplace_back(&I, cast<MDString>(MD->getOperand(0))->getString());
  }
  if (Work.empty())
    return;
  auto *Use =
      Intrinsic::getOrInsertDeclaration(F.getParent(), Intrinsic::sideeffect);
  for (auto [V, Name] : Work) {
    if (Name.empty())
      fail("empty sass.bind register name");
    auto *I = dyn_cast<Instruction>(V);
    auto *BB = I ? I->getParent() : &F.getEntryBlock();
    auto At = I && !isa<PHINode>(I) ? std::next(I->getIterator())
                                    : BB->getFirstInsertionPt();
    IRBuilder<> B(BB, At);
    // Keep the value live across inlining and SROA. The operand bundle
    // follows any RAUW even when the bound call or load itself disappears.
    auto *Marker = B.CreateCall(
        Use, {}, {OperandBundleDef("sass.bind", ArrayRef<Value *>(V))});
    auto &Ctx = F.getContext();
    Marker->setMetadata("sass.binding",
                        MDNode::get(Ctx, {MDString::get(Ctx, V->getName()),
                                          MDString::get(Ctx, Name)}));
  }
}

SASS::BindingMap SASS::collectBindings(Function &F) {
  BindingMap Bindings;
  Function *Use = nullptr;
  // Record pre-existing fake uses as empty slots in the same IR block.
  for (auto &BB : F) {
    for (auto &I : make_early_inc_range(BB)) {
      auto *Call = dyn_cast<CallInst>(&I);
      if (!Call)
        continue;
      if (Call->getIntrinsicID() == Intrinsic::fake_use) {
        Bindings[&BB].push_back({});
        continue;
      }
      if (Call->getIntrinsicID() != Intrinsic::sideeffect)
        continue;
      auto Bundle = Call->getOperandBundle("sass.bind");
      if (!Bundle)
        continue;
      auto *MD = Call->getMetadata("sass.binding");
      if (Bundle->Inputs.size() != 1 || !MD || MD->getNumOperands() != 2 ||
          !isa_and_nonnull<MDString>(MD->getOperand(0)) ||
          !isa_and_nonnull<MDString>(MD->getOperand(1)))
        fail("invalid or lost sass.bind marker");
      Bindings[&BB].push_back({cast<MDString>(MD->getOperand(0))->getString(),
                               cast<MDString>(MD->getOperand(1))->getString()});
      if (!Use)
        Use = Intrinsic::getOrInsertDeclaration(F.getParent(),
                                                Intrinsic::fake_use);
      IRBuilder<> B(Call);
      B.CreateCall(Use, {Bundle->Inputs.front().get()});
      Call->eraseFromParent();
    }
  }
  return Bindings;
}
