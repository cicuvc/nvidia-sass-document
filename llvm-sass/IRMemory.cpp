// Form naturally aligned 1/2/4/8/16-byte operations for short transfers.
// Keep LLVM's loop expansion for larger and variable-sized intrinsics.
#include "SASS.h"
#include "llvm/ADT/SmallPtrSet.h"
#include "llvm/ADT/bit.h"
#include "llvm/Analysis/TargetTransformInfoImpl.h"
#include "llvm/Analysis/ValueTracking.h"
#include "llvm/Analysis/VectorUtils.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/IntrinsicInst.h"
#include "llvm/IR/Verifier.h"
#include "llvm/Transforms/Utils/Local.h"
#include "llvm/Transforms/Utils/LowerMemIntrinsics.h"

using namespace llvm;

namespace {
struct Chunk {
  unsigned Offset, Bytes;
  Value *Data;
};

unsigned accessWidth(MemIntrinsic &MI) {
  if (MI.isVolatile())
    return 1;
  uint64_t Limit =
      std::min<uint64_t>(MI.getDestAlign().valueOrOne().value(), 16);
  if (auto *Transfer = dyn_cast<MemTransferInst>(&MI))
    Limit = std::min(Limit, Transfer->getSourceAlign().valueOrOne().value());
  return Limit;
}

Type *accessType(LLVMContext &C, unsigned Bytes) {
  if (Bytes > 4)
    return FixedVectorType::get(Type::getInt32Ty(C), Bytes / 4);
  return Type::getIntNTy(C, Bytes * 8);
}

// Tell LLVM's loop builders the same alignment and address-space facts
// as straight-line expansion. Space 0 may name global, shared or private
// objects. Only a global address has a generic representation by default.
class MemoryTTI final : public TargetTransformInfoImplCRTPBase<MemoryTTI> {
  unsigned Width;

public:
  explicit MemoryTTI(MemIntrinsic &MI)
      : TargetTransformInfoImplCRTPBase(MI.getDataLayout()),
        Width(accessWidth(MI)) {}
  bool addrspacesMayAlias(unsigned A, unsigned B) const override {
    // A valid destination is writable. It cannot overlap our immutable
    // bank 3 image, whose offsets are incomparable with device addresses.
    if (A != B && (A == 4 || B == 4))
      return false;
    if (A != B && (A == 5 || B == 5))
      return A == 0 || B == 0;
    return !(std::min(A, B) == 1 && std::max(A, B) == 3);
  }
  bool isValidAddrSpaceCast(unsigned A, unsigned B) const override {
    return A == B || (A == 1 && B == 0);
  }
  Type *getMemcpyLoopLoweringType(LLVMContext &C, Value *, unsigned, unsigned,
                                  Align, Align,
                                  std::optional<uint32_t>) const override {
    return accessType(C, Width);
  }
  void getMemcpyLoopResidualLoweringType(
      SmallVectorImpl<Type *> &Out, LLVMContext &C, unsigned Left, unsigned,
      unsigned, Align, Align, std::optional<uint32_t>) const override {
    while (Left) {
      unsigned Bytes = llvm::bit_floor(std::min(Width, Left));
      Out.push_back(accessType(C, Bytes));
      Left -= Bytes;
    }
  }
};

Value *fillValue(IRBuilder<> &B, Value *Byte, Type *Ty) {
  if (Ty->isIntegerTy(8))
    return Byte;
  Value *Pattern =
      B.CreateMul(B.CreateZExt(Byte, B.getInt32Ty()), B.getInt32(0x01010101));
  if (auto *Vec = dyn_cast<FixedVectorType>(Ty))
    return B.CreateVectorSplat(Vec->getNumElements(), Pattern);
  return B.CreateTruncOrBitCast(Pattern, Ty);
}

// Loop expansion builds <N x i8> splats and bitcasts them to the access
// type. Use a single repeated 32-bit word, as in the short-transfer path.
void replaceByteSplats(Function &F, const SmallPtrSetImpl<Value *> &Bytes) {
  SmallVector<BitCastInst *> Casts;
  for (auto &I : instructions(F))
    if (auto *Cast = dyn_cast<BitCastInst>(&I))
      if (Cast->getSrcTy()->isVectorTy() &&
          Cast->getSrcTy()->getScalarType()->isIntegerTy(8))
        Casts.push_back(Cast);
  for (auto *Cast : Casts)
    if (Value *V = getSplatValue(Cast->getOperand(0)); V && Bytes.contains(V)) {
      IRBuilder<> B(Cast);
      Cast->replaceAllUsesWith(fillValue(B, V, Cast->getType()));
      RecursivelyDeleteTriviallyDeadInstructions(Cast);
    }
}

bool straightLine(MemIntrinsic &MI) {
  auto *Size = dyn_cast<ConstantInt>(MI.getLength());
  if (!Size)
    return false;
  if (Size->isZero())
    return true;
  auto *Transfer = dyn_cast<MemTransferInst>(&MI);
  auto *Set = dyn_cast<MemSetInst>(&MI);
  if (!Transfer && !Set)
    return false;
  uint64_t Limit = accessWidth(MI);
  // Bound the number of live input words before the first store.
  uint64_t Length = Size->getLimitedValue();
  if (Length > 8 * Limit)
    return false;

  IRBuilder<> B(&MI);
  B.SetCurrentDebugLocation(MI.getDebugLoc());
  auto ptr = [&](Value *V, unsigned Offset) {
    return Offset ? B.CreateConstGEP1_32(B.getInt8Ty(), V, Offset) : V;
  };
  Value *Byte = Set ? B.CreateFreeze(Set->getValue()) : nullptr;
  SmallVector<Chunk, 8> Chunks;
  for (unsigned Offset = 0; Offset < Length;) {
    unsigned Bytes = llvm::bit_floor(std::min(Limit, Length - Offset));
    Type *Ty = accessType(MI.getContext(), Bytes);
    Value *Data;
    if (Transfer)
      Data = B.CreateAlignedLoad(Ty, ptr(Transfer->getRawSource(), Offset),
                                 Align(Bytes), MI.isVolatile());
    else
      Data = fillValue(B, Byte, Ty);
    Chunks.push_back({Offset, Bytes, Data});
    Offset += Bytes;
  }
  // Snapshot the source before writing any bytes. This is also correct
  // for memmove with either direction of overlap, including its tail.
  for (const auto &C : Chunks)
    B.CreateAlignedStore(C.Data, ptr(MI.getRawDest(), C.Offset), Align(C.Bytes),
                         MI.isVolatile());
  return true;
}

// An entry argument or a global cannot name storage allocated by this
// invocation. In particular, two generic (AS0) pointers may represent a
// local frame offset and a global address that we cannot compare directly.
// Leave any uncertain pair to the overlap-preserving expansion.
bool disjointPrivateMove(MemMoveInst &Move) {
  const Value *A = getUnderlyingObject(Move.getRawSource());
  const Value *B = getUnderlyingObject(Move.getRawDest());
  if (!isa<AllocaInst>(A))
    std::swap(A, B);
  return A != B && isa<AllocaInst>(A) &&
         isa<AllocaInst, Argument, GlobalVariable>(B);
}

// LLVM's generic expansion indexes a byte GEP with the length type.
// Lengths are unsigned, but GEP sign extends a narrower index.
MemIntrinsic *prepareLoop(MemIntrinsic *MI) {
  unsigned Bits = MI->getLength()->getType()->getIntegerBitWidth();
  if (Bits > 64)
    SASS::fail("memory intrinsic length wider than 64 bits");
  auto *Move = dyn_cast<MemMoveInst>(MI);
  bool UseCopy = Move && disjointPrivateMove(*Move);
  auto *C = dyn_cast<ConstantInt>(MI->getLength());
  if (!UseCopy && (Bits == 64 || (Bits == 32 && C && !C->isNegative())))
    return MI;
  IRBuilder<> B(MI);
  Value *N = B.CreateZExtOrBitCast(MI->getLength(), B.getInt64Ty());
  Value *Dst = MI->getRawDest();
  MaybeAlign DA = MI->getDestAlign();
  bool V = MI->isVolatile();
  CallInst *New;
  if (auto *T = dyn_cast<MemTransferInst>(MI)) {
    Value *Src = T->getRawSource();
    MaybeAlign SA = T->getSourceAlign();
    New = !Move || UseCopy ? B.CreateMemCpy(Dst, DA, Src, SA, N, V)
                           : B.CreateMemMove(Dst, DA, Src, SA, N, V);
  } else if (auto *S = dyn_cast<MemSetInst>(MI)) {
    New = B.CreateMemSet(Dst, S->getValue(), N, DA, V);
  } else {
    SASS::fail("unsupported memory intrinsic");
  }
  MI->eraseFromParent();
  return cast<MemIntrinsic>(New);
}
} // namespace

void SASS::lowerMemoryIntrinsics(Function &F) {
  SmallVector<MemIntrinsic *> Work;
  for (auto &I : instructions(F))
    if (auto *MI = dyn_cast<MemIntrinsic>(&I))
      Work.push_back(MI);
  if (Work.empty())
    return;
  SmallPtrSet<Value *, 4> FillBytes;
  for (auto *MI : Work) {
    if (!straightLine(*MI)) {
      MI = prepareLoop(MI);
      TargetTransformInfo TTI(std::make_unique<MemoryTTI>(*MI));
      if (auto *Copy = dyn_cast<MemCpyInst>(MI))
        expandMemCpyAsLoop(Copy, TTI);
      else if (auto *Move = dyn_cast<MemMoveInst>(MI)) {
        if (!expandMemMoveAsLoop(Move, TTI))
          fail("cannot compare memmove pointers across address spaces");
      } else if (auto *Set = dyn_cast<MemSetInst>(MI)) {
        IRBuilder<> B(Set);
        Set->setValue(B.CreateFreeze(Set->getValue()));
        FillBytes.insert(Set->getValue());
        expandMemSetAsLoop(Set, TTI);
      } else
        fail("unsupported memory intrinsic");
    }
    MI->eraseFromParent();
  }
  if (!FillBytes.empty())
    replaceByteSplats(F, FillBytes);
  if (verifyFunction(F, &errs()))
    fail("invalid memory intrinsic expansion");
}
