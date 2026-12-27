// Combine consecutive 32-bit shared reads after factoring their byte
// addresses. Keep an extraction at each original definition so later
// allocation can coalesce each scalar independently.
#include "Address.h"
#include "SASS.h"
#include "llvm/Analysis/ValueTracking.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
struct Read {
  MachineInstr *I;
  const Value *Object;
  Register Base;
  uint32_t Bias = 0;
  uint32_t Stride = 0;

  bool aligned(unsigned Bytes) const {
    auto *Mem = *I->memoperands_begin();
    return Mem->getAlign().value() >= Bytes || !((Bias | Stride) & (Bytes - 1));
  }

  bool decode(const MachineRegisterInfo &MRI) {
    Register R = I->getOperand(1).getReg();
    while (!SASS::hasBinding(R, MRI)) {
      auto *D = MRI.getVRegDef(R);
      if (D->isCopy() || D->getOpcode() == G_ZEXT) {
        R = D->getOperand(1).getReg();
        continue;
      }
      if (D->getOpcode() == G_CONSTANT) {
        Bias += D->getOperand(1).getCImm()->getZExtValue();
        return true;
      }
      if (D->getOpcode() != G_PTR_ADD) {
        Base = R;
        Stride =
            D->getOpcode() == SASS::IMUL_IMM ? D->getOperand(2).getImm() : 1;
        return true;
      }
      Register X = D->getOperand(1).getReg(), Y = D->getOperand(2).getReg();
      if (MRI.getVRegDef(Y)->getOpcode() != G_CONSTANT)
        std::swap(X, Y);
      auto *C = MRI.getVRegDef(Y);
      if (C->getOpcode() != G_CONSTANT || SASS::hasBinding(Y, MRI))
        return false;
      Bias += C->getOperand(1).getCImm()->getZExtValue();
      R = X;
    }
    return false;
  }
};

static bool combine(MutableArrayRef<Read> Reads) {
  bool Changed = false;
  for (unsigned J = 0; J < Reads.size(); ++J) {
    Read &First = Reads[J];
    if (!First.I || !First.aligned(8))
      continue;
    std::array<Read *, 4> Group = {&First};
    unsigned Limit = First.aligned(16) ? 4 : 2;
    // Limit compile time and the live-range extension when other streams
    // of loads are interleaved with the contiguous words.
    for (auto &R : Reads.drop_front(J + 1).take_front(32)) {
      if (!R.I || R.Base != First.Base || R.Object != First.Object)
        continue;
      uint32_t Delta = R.Bias - First.Bias;
      if (Delta < 4 * Limit && Delta % 4 == 0 && !Group[Delta / 4])
        Group[Delta / 4] = &R;
    }
    if (!Group[1])
      continue;
    unsigned Count = Group[2] && Group[3] ? 4 : 2;
    auto &MF = *First.I->getMF();
    MachineIRBuilder B(*First.I);
    LLT V = LLT::fixed_vector(Count, 32);
    auto *Mem = *First.I->memoperands_begin();
    // Scalar TBAA and range metadata need not cover the wider access.
    auto Info = Mem->getPointerInfo();
    if (Info.Offset % int(Count * 4))
      Info = MachinePointerInfo(3);
    auto *Wide = MF.getMachineMemOperand(Info, MachineMemOperand::MOLoad, V,
                                         Align(Count * 4));
    auto Vec = B.buildLoad(V, First.I->getOperand(1).getReg(), *Wide);
    for (unsigned N = 0; N < Count; ++N) {
      auto &I = Group[N]->I;
      MachineIRBuilder(*I)
          .buildInstr(Count == 4 ? SASS::WORD4 : SASS::WORD2)
          .addDef(I->getOperand(0).getReg())
          .addUse(Vec.getReg(0))
          .addImm(N);
      I->eraseFromParent();
      I = nullptr;
    }
    Changed = true;
  }
  return Changed;
}

class SharedLoads final : public MachineFunctionPass {
public:
  static char ID;
  SharedLoads() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Combine aligned sm_120 shared loads";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    bool Changed = false;
    auto &MRI = MF.getRegInfo();
    for (auto &BB : MF) {
      SmallVector<Read> Reads;
      for (auto &I : BB) {
        if (I.mayStore() || I.isInlineAsm() || I.isConvergent() ||
            I.hasUnmodeledSideEffects() || I.getOpcode() == G_FENCE ||
            llvm::any_of(I.memoperands(), [](auto *M) {
              return M->isVolatile() || M->isAtomic();
            })) {
          Changed |= combine(Reads);
          Reads.clear();
          continue;
        }
        if (I.getOpcode() != G_LOAD)
          continue;
        auto *Mem = *I.memoperands_begin();
        Register Dst = I.getOperand(0).getReg();
        if (Mem->getAddrSpace() != 3 || !Mem->getValue() ||
            Mem->getAlign().value() < 4 || Mem->getSize() != 4 ||
            MRI.getType(Dst) != LLT::scalar(32) || SASS::hasBinding(Dst, MRI))
          continue;
        Read R{&I, getUnderlyingObject(Mem->getValue()), Register()};
        if (R.decode(MRI))
          Reads.push_back(R);
      }
      Changed |= combine(Reads);
    }
    return Changed;
  }
};
char SharedLoads::ID;
} // namespace

MachineFunctionPass *SASS::createSharedLoadsPass() { return new SharedLoads(); }
