#include "Bindings.h"
#include "SASS.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"

using namespace llvm;

SASS::BindingMap SASS::markBindings(Function &F) {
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
  BindingMap Bindings;
  if (Work.empty())
    return Bindings;
  auto *Use =
      Intrinsic::getOrInsertDeclaration(F.getParent(), Intrinsic::fake_use);
  DenseMap<const Instruction *, Binding> Markers;
  for (auto [V, Name] : Work) {
    if (Name.empty())
      fail("empty sass.bind register name");
    auto *I = dyn_cast<Instruction>(V);
    auto *BB = I ? I->getParent() : &F.getEntryBlock();
    auto At = I && !isa<PHINode>(I) ? std::next(I->getIterator())
                                    : BB->getFirstInsertionPt();
    IRBuilder<> B(BB, At);
    Markers[B.CreateCall(Use, {V})] = {V->getName(), Name};
  }
  // Include any pre-existing fake uses to preserve their positions. The
  // exporter checks marker counts per IR block and rejects dropped bindings.
  for (const auto &I : instructions(F))
    if (auto *Call = dyn_cast<CallInst>(&I);
        Call && Call->getIntrinsicID() == Intrinsic::fake_use)
      Bindings[I.getParent()].push_back(Markers.lookup(&I));
  return Bindings;
}
