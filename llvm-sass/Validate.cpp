// Reject unsupported ABI and constraint combinations before generic GISel
// can legalize a value to a different type or treat a clobber as a no-op.
#include "SASS.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/DataLayout.h"
#include "llvm/IR/InlineAsm.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/Instructions.h"

using namespace llvm;

static void validateAsm(const CallBase &CB, const InlineAsm &Asm) {
  if (Asm.canThrow() || Asm.isAlignStack() || !isa<CallInst>(CB))
    SASS::fail("inline asm must be straight-line and non-throwing");
  if (Asm.getAsmString().contains('\0'))
    SASS::fail("embedded NUL in inline SASS");
  unsigned Input = 0;
  SmallVector<unsigned> Outputs;
  auto *Results = dyn_cast<StructType>(CB.getType());
  for (auto &C : Asm.ParseConstraints()) {
    if (C.isIndirect || C.isMultipleAlternative || C.Codes.size() != 1)
      SASS::fail("expected one direct constraint per SASS operand");
    StringRef Code = C.Codes.front();
    bool Fixed = Code.starts_with("{R") || Code.starts_with("{P") ||
                 Code.starts_with("{UR");
    if (C.Type == InlineAsm::isClobber && (Code == "{memory}" || Fixed))
      continue;
    bool Out = C.Type == InlineAsm::isOutput;
    if (!Out && C.Type != InlineAsm::isInput)
      SASS::fail("unsupported SASS clobber or label: " + Code);
    Type *Ty =
        Out ? (Results ? Results->getElementType(Outputs.size()) : CB.getType())
            : CB.getArgOperand(Input++)->getType();
    if (!Ty->isSingleValueType() || !Ty->isSized() || Ty->isScalableTy())
      SASS::fail("expected a fixed-size SASS register operand");
    unsigned Bits = CB.getDataLayout().getTypeSizeInBits(Ty).getFixedValue();
    unsigned Tied;
    if (Code == "n" || Code == "i") {
      if (Out || !isa<ConstantInt>(CB.getArgOperand(Input - 1)) || Bits > 64)
        SASS::fail("inline SASS immediate requires a constant integer of at "
                   "most 64 bits");
      continue;
    }
    unsigned Width = StringSwitch<unsigned>(Code)
                         .Case("b", 1)
                         .Case("h", 16)
                         .Case("r", 32)
                         .Case("f", 32)
                         .Case("l", 64)
                         .Case("q", 128)
                         .Default(0);
    if (Code == "u" || Code.starts_with("{UR")) {
      if (Bits != 32 && Bits != 64)
        SASS::fail("uniform inline operands require 32 or 64 bits");
      Width = Bits;
    } else if (Fixed)
      Width = Bits;
    if (!Out && !Code.getAsInteger(10, Tied) && Tied < Outputs.size())
      Width = Outputs[Tied];
    if (!Width || Width != Bits)
      SASS::fail("invalid inline SASS constraint '" + Code + "' for " +
                 Twine(Bits) + "-bit operand");
    if (Out)
      Outputs.push_back(Width);
  }
}

void SASS::validateKernel(const Function &F) {
  for (const auto &I : instructions(F)) {
    if (const auto *CB = dyn_cast<CallBase>(&I)) {
      if (auto *Asm = dyn_cast<InlineAsm>(CB->getCalledOperand()))
        validateAsm(*CB, *Asm);
      else if (!CB->getCalledFunction() ||
               !CB->getCalledFunction()->isIntrinsic())
        fail(F.getName() +
             ": device calls must be inlined before SASS selection");
    }
    if (auto *AI = dyn_cast<AllocaInst>(&I)) {
      if (!AI->isStaticAlloca() || AI->isUsedWithInAlloca() ||
          AI->isSwiftError() ||
          (AI->getAddressSpace() != 0 && AI->getAddressSpace() != 5))
        fail(F.getName() +
             ": expected a fixed entry alloca in address space 0 or 5");
      auto Size = AI->getAllocationSize(F.getDataLayout());
      if (!Size || Size->isScalable() ||
          Size->getFixedValue() > MaxPrivateBytes)
        fail(F.getName() + ": alloca must fit in 512 KiB of private memory");
      if (AI->getAlign() > Align(16))
        fail(F.getName() +
             ": alloca alignment exceeds the 16-byte stack alignment");
    }
  }
}
