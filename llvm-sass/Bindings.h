#pragma once
#include "llvm/ADT/DenseMap.h"
#include "llvm/ADT/SmallVector.h"
#include "llvm/ADT/StringRef.h"

namespace llvm {
class BasicBlock;
class Function;

namespace SASS {
// A marker is an IR use, never an issue slot. Real SSA operands survive GISel
// copy folding; diagnostic names and source line numbers need not be unique.
struct Binding {
  StringRef Name;
  StringRef Physical;
};
using BindingMap = DenseMap<const BasicBlock *, SmallVector<Binding>>;
void insertBindingUses(Function &F);
BindingMap collectBindings(Function &F);
} // namespace SASS
} // namespace llvm
