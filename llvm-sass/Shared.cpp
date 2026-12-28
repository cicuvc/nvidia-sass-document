// Layout the shared objects referenced by this entry only. The first KiB is
// reserved by the driver. The ELF emitter separately adds it to .nv.shared.
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/IR/GlobalVariable.h"

using namespace llvm;

namespace {
class SharedLayout final : public MachineFunctionPass {
  unsigned &Bytes;
  static constexpr unsigned Base = 0x400;
  static constexpr unsigned Limit = 48 * 1024;

public:
  static char ID;
  SharedLayout(unsigned &Bytes) : MachineFunctionPass(ID), Bytes(Bytes) {}
  StringRef getPassName() const override {
    return "Layout sm_120 shared memory";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    const auto &DL = MF.getDataLayout();
    DenseMap<const GlobalVariable *, unsigned> Offsets;
    SmallVector<std::pair<MachineInstr *, const GlobalVariable *>> Work;
    unsigned DynamicAlign = 1;
    Bytes = 0;
    for (auto &B : MF) {
      for (auto &I : B) {
        if (I.getOpcode() != TargetOpcode::G_GLOBAL_VALUE)
          continue;
        const auto &Symbol = I.getOperand(1);
        auto *GV = dyn_cast<GlobalVariable>(Symbol.getGlobal());
        if (!GV || GV->getAddressSpace() != 3 || Symbol.getOffset())
          SASS::fail(I, "expected an uninitialized addrspace(3) object or "
                        "initialized addrspace(4) constant");
        Work.emplace_back(&I, GV);
        if (Offsets.contains(GV))
          continue;
        auto *Ty = GV->getValueType();
        if (!Ty->isSized() || Ty->isScalableTy() || GV->isThreadLocal())
          SASS::fail(I, "expected a fixed-size shared array");
        const auto Size = DL.getTypeAllocSize(Ty).getFixedValue();
        const auto Align =
            GV->getAlign().value_or(DL.getABITypeAlign(Ty)).value();
        if (Align > Base)
          SASS::fail(I, "shared alignment exceeds the base alignment");
        if (GV->isDeclaration()) {
          if (Size)
            SASS::fail(
                I, "dynamic shared memory must be a zero-length extern array");
          DynamicAlign = std::max(DynamicAlign, unsigned(Align));
          continue;
        }
        if (!isa<UndefValue>(GV->getInitializer()) || !Size)
          SASS::fail(I, "expected nonempty uninitialized static shared memory");
        Bytes = alignTo(Bytes, Align);
        if (Size > Limit - Bytes)
          SASS::fail(I, "static shared memory exceeds 48 KiB");
        Offsets[GV] = Base + Bytes;
        Bytes += Size;
      }
    }
    Bytes = alignTo(Bytes, DynamicAlign);
    for (auto [I, GV] : Work) {
      auto Offset = GV->isDeclaration() ? Base + Bytes : Offsets.lookup(GV);
      MachineIRBuilder(*I).buildConstant(I->getOperand(0).getReg(), Offset);
      I->eraseFromParent();
    }
    return !Work.empty();
  }
};
char SharedLayout::ID;
} // namespace

MachineFunctionPass *SASS::createSharedPass(unsigned &Bytes) {
  return new SharedLayout(Bytes);
}
