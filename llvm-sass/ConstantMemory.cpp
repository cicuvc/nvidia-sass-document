// Read-only objects in module-wide bank 3. Pointers in address space 4 are
// offsets into this image. They do not carry a generic device address.
#include "SASS.h"
#include "llvm/ADT/StringExtras.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/GlobalVariable.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
class ConstantImage {
  const DataLayout &DL;
  SmallVector<uint8_t> Bytes;
  DenseMap<const GlobalVariable *, unsigned> Offsets;
  static constexpr unsigned Limit = 64 * 1024;

  // The image starts zeroed, including structure padding, trailing vector
  // padding and bytes whose LLVM value is unspecified.
  void write(const Constant *C, uint64_t Offset) {
    if (!C)
      SASS::fail("unsupported constant memory initializer");
    if (isa<ConstantAggregateZero, UndefValue>(C))
      return;
    Type *T = C->getType();
    if (auto *S = dyn_cast<StructType>(T)) {
      const auto *Layout = DL.getStructLayout(S);
      for (unsigned N = 0; N < S->getNumElements(); ++N)
        write(C->getAggregateElement(N), Offset + Layout->getElementOffset(N));
      return;
    }
    if (T->isArrayTy() || isa<FixedVectorType>(T)) {
      auto *Elt = T->isArrayTy() ? T->getArrayElementType()
                                 : cast<VectorType>(T)->getElementType();
      uint64_t N = T->isArrayTy() ? T->getArrayNumElements()
                                  : cast<FixedVectorType>(T)->getNumElements();
      // Arrays use allocation stride. Vector components are packed.
      uint64_t Stride =
          T->isArrayTy() ? DL.getTypeAllocSize(Elt) : DL.getTypeStoreSize(Elt);
      if (!Stride)
        return;
      if (T->isVectorTy() && !DL.typeSizeEqualsStoreSize(Elt))
        SASS::fail("packed bit vectors in constant memory are unsupported");
      for (unsigned K = 0; K != N; ++K)
        write(C->getAggregateElement(K), Offset + K * Stride);
      return;
    }
    if (!isa<ConstantInt, ConstantFP>(C))
      SASS::fail("constant memory requires integer or floating data without "
                 "relocations");
    APInt V = isa<ConstantInt>(C)
                  ? cast<ConstantInt>(C)->getValue()
                  : cast<ConstantFP>(C)->getValueAPF().bitcastToAPInt();
    for (unsigned B = 0; B < V.getBitWidth(); B += 8)
      Bytes[Offset + B / 8] =
          V.extractBitsAsZExtValue(std::min(8u, V.getBitWidth() - B), B);
  }

public:
  explicit ConstantImage(const DataLayout &DL) : DL(DL) {}

  unsigned place(const GlobalVariable &GV) {
    if (auto I = Offsets.find(&GV); I != Offsets.end())
      return I->second;
    Type *Ty = GV.getValueType();
    if (!GV.isConstant() || !GV.hasInitializer() || GV.isThreadLocal() ||
        GV.isExternallyInitialized() || !Ty->isSized() || Ty->isScalableTy())
      SASS::fail(GV.getName() +
                 ": expected a fixed initialized addrspace(4) constant");
    uint64_t Size = DL.getTypeAllocSize(Ty);
    uint64_t Align = GV.getAlign().value_or(DL.getABITypeAlign(Ty)).value();
    if (!Size || Align > Limit)
      SASS::fail(GV.getName() + ": invalid constant memory size or alignment");
    unsigned Base = alignTo(Bytes.size(), Align);
    if (Base > Limit || Size > Limit - Base)
      SASS::fail(GV.getName() + ": constant memory exceeds 64 KiB");
    Bytes.resize(Base + Size, 0);
    write(GV.getInitializer(), Base);
    Offsets[&GV] = Base;
    return Base;
  }

  std::string hex() const { return toHex(Bytes, /*LowerCase=*/true); }
};

class ConstantLayout final : public MachineFunctionPass {
  std::string &Image;

  // Reject an escaping or fabricated pointer before offsets can be confused
  // with a generic address. InferAddressSpaces already recovered simple
  // generic casts used by Clang to form loads from constant arrays.
  static void checkPointer(const MachineInstr &I, MachineRegisterInfo &MRI) {
    for (const auto &Op : I.operands()) {
      if (!Op.isReg() || !Op.getReg().isVirtual())
        continue;
      auto Ty = MRI.getType(Op.getReg());
      if (!Ty.isPointer() || Ty.getAddressSpace() != 4)
        continue;
      switch (I.getOpcode()) {
      case G_LOAD:
        if (!Op.isDef() && !(*I.memoperands_begin())->isAtomic())
          return;
        break;
      case COPY:
      case G_GLOBAL_VALUE:
      case G_PTR_ADD:
      case G_PHI:
      case G_SELECT:
      case G_FREEZE:
        return;
      default:
        break;
      }
      SASS::fail(I, "addrspace(4) requires a non-atomic read from an "
                    "initialized constant");
    }
  }

public:
  static char ID;
  ConstantLayout(std::string &Image) : MachineFunctionPass(ID), Image(Image) {}
  StringRef getPassName() const override {
    return "Layout sm_120 constant memory";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    ConstantImage Data(MF.getDataLayout());
    for (auto &Block : MF)
      for (auto &I : make_early_inc_range(Block)) {
        checkPointer(I, MF.getRegInfo());
        if (I.getOpcode() != G_GLOBAL_VALUE)
          continue;
        const auto &Symbol = I.getOperand(1);
        auto *GV = dyn_cast<GlobalVariable>(Symbol.getGlobal());
        if (!GV || GV->getAddressSpace() != 4)
          continue;
        if (Symbol.getOffset())
          SASS::fail(I, "unexpected offset on a constant symbol");
        MachineIRBuilder(I).buildConstant(I.getOperand(0).getReg(),
                                          Data.place(*GV));
        I.eraseFromParent();
      }
    Image = Data.hex();
    return !Image.empty();
  }
};
char ConstantLayout::ID;
} // namespace

MachineFunctionPass *SASS::createConstantLayoutPass(std::string &Image) {
  return new ConstantLayout(Image);
}
