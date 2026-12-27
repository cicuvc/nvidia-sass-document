// Widen naturally aligned runs of 32-bit global and shared accesses.
// Loads can span unrelated reads. Stores form consecutive runs only.
#include "Address.h"
#include "SASS.h"
#include "llvm/Analysis/ValueTracking.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"
#include "llvm/Support/KnownBits.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
struct Access {
  MachineInstr *I;
  const Value *Object;
  Register Base;
  unsigned Space;
  uint64_t Bias = 0;
  uint32_t Stride = 0;

  bool aligned(unsigned Bytes) const {
    auto *Mem = *I->memoperands_begin();
    if (Mem->getAlign().value() >= Bytes)
      return true;
    if (Space == 3)
      return !((Bias | Stride) & (Bytes - 1));
    // Global offsets alone prove nothing about a kernel pointer. Use the
    // original LLVM address (including the MMO offset) so align attributes
    // and scaled indices can independently establish the required low bits.
    if (Mem->getOffset() % int(Bytes))
      return false;
    const auto &DL = I->getMF()->getDataLayout();
    auto Known = computeKnownBits(Mem->getValue(), DL);
    return Known.countMinTrailingZeros() >= Log2_32(Bytes);
  }

  bool decode(const MachineRegisterInfo &MRI) {
    Register R = I->getOperand(1).getReg();
    while (!SASS::hasBinding(R, MRI)) {
      auto *D = MRI.getVRegDef(R);
      if (D->isCopy() || (Space == 3 && D->getOpcode() == G_ZEXT)) {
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
      if (MRI.getVRegDef(Y)->getOpcode() != G_CONSTANT) {
        if (Space != 3) {
          Base = R;
          return true;
        }
        std::swap(X, Y);
      }
      auto *C = MRI.getVRegDef(Y);
      if (C->getOpcode() != G_CONSTANT || SASS::hasBinding(Y, MRI))
        return false;
      Bias += C->getOperand(1).getCImm()->getZExtValue();
      R = X;
    }
    return false;
  }
};

static std::optional<Access> decode(MachineInstr &I,
                                    const MachineRegisterInfo &MRI) {
  auto *Mem = *I.memoperands_begin();
  Register Value = I.getOperand(0).getReg();
  unsigned AS = Mem->getAddrSpace();
  if ((AS > 1 && AS != 3) || !Mem->getValue() ||
      !Mem->getValue()->getType()->isPointerTy() ||
      Mem->getAlign().value() < 4 || Mem->getSize() != 4 ||
      MRI.getType(Value) != LLT::scalar(32) || SASS::hasBinding(Value, MRI))
    return std::nullopt;
  Access A{&I, getUnderlyingObject(Mem->getValue()), Register(), AS};
  if (!A.decode(MRI))
    return std::nullopt;
  return A;
}

static bool adjacent(const Access &First, const Access &Next, unsigned Limit,
                     unsigned &Index) {
  if (Next.Space != First.Space || Next.Base != First.Base ||
      Next.Object != First.Object)
    return false;
  uint64_t Delta = Next.Bias - First.Bias;
  if (First.Space == 3)
    Delta = uint32_t(Delta);
  if (Delta >= 4 * Limit || Delta % 4)
    return false;
  Index = Delta / 4;
  return true;
}

static MachineMemOperand *widen(const Access &First, unsigned Count) {
  auto &MF = *First.I->getMF();
  auto *Mem = *First.I->memoperands_begin();
  // Scalar TBAA and range metadata need not cover the wider access.
  auto Info = Mem->getPointerInfo();
  if (Info.Offset % int(Count * 4))
    Info = MachinePointerInfo(First.Space);
  auto Flags =
      Mem->isLoad() ? MachineMemOperand::MOLoad : MachineMemOperand::MOStore;
  return MF.getMachineMemOperand(Info, Flags, LLT::fixed_vector(Count, 32),
                                 Align(Count * 4));
}

static bool combineLoads(MutableArrayRef<Access> Reads) {
  bool Changed = false;
  for (unsigned J = 0; J < Reads.size(); ++J) {
    Access &First = Reads[J];
    if (!First.I || !First.aligned(8))
      continue;
    std::array<Access *, 4> Group = {&First};
    unsigned Limit = First.aligned(16) ? 4 : 2;
    // Limit compile time and the live-range extension when other streams
    // of loads are interleaved with the contiguous words.
    for (auto &R : Reads.drop_front(J + 1).take_front(32)) {
      unsigned Index;
      if (R.I && adjacent(First, R, Limit, Index) && !Group[Index])
        Group[Index] = &R;
    }
    if (!Group[1])
      continue;
    unsigned Count = Group[2] && Group[3] ? 4 : 2;
    MachineIRBuilder B(*First.I);
    auto *Wide = widen(First, Count);
    auto Vec = B.buildLoad(Wide->getMemoryType(),
                           First.I->getOperand(1).getReg(), *Wide);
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

static bool combineStores(ArrayRef<Access> Writes) {
  bool Changed = false;
  while (Writes.size() >= 2) {
    const auto &First = Writes.front();
    if (!First.aligned(8)) {
      Writes = Writes.drop_front();
      continue;
    }
    unsigned Limit = First.aligned(16) ? 4 : 2;
    SmallVector<Register, 4> Parts;
    for (const auto &A : Writes.take_front(Limit)) {
      unsigned Index;
      Register R = A.I->getOperand(0).getReg();
      // Repeated data words cannot coalesce with distinct tuple members.
      if (!adjacent(First, A, Limit, Index) || Index != Parts.size() ||
          llvm::is_contained(Parts, R))
        break;
      Parts.push_back(R);
    }
    if (Parts.size() < 2) {
      Writes = Writes.drop_front();
      continue;
    }
    if (Parts.size() == 3)
      Parts.pop_back();
    unsigned Count = Parts.size();
    // A value may have been computed between the original stores. Delay the
    // write to the last site, without crossing any other memory operation.
    MachineIRBuilder B(*Writes[Count - 1].I);
    auto &MRI = First.I->getMF()->getRegInfo();
    auto *Wide = widen(First, Count);
    Register Vec = SASS::originalTuple(Parts, MRI);
    if (!Vec) {
      Vec = MRI.createGenericVirtualRegister(Wide->getMemoryType());
      auto Pack =
          B.buildInstr(Count == 4 ? SASS::PACK4 : SASS::PACK2).addDef(Vec);
      for (Register R : Parts)
        Pack.addUse(R);
    }
    B.buildStore(Vec, First.I->getOperand(1).getReg(), *Wide);
    for (const auto &A : Writes.take_front(Count))
      A.I->eraseFromParent();
    Writes = Writes.drop_front(Count);
    Changed = true;
  }
  return Changed;
}

class WideMemory final : public MachineFunctionPass {
public:
  static char ID;
  WideMemory() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Combine aligned sm_120 global and shared accesses";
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
      SmallVector<Access> Reads, Writes;
      auto flushLoads = [&] {
        Changed |= combineLoads(Reads);
        Reads.clear();
      };
      auto flushStores = [&] {
        Changed |= combineStores(Writes);
        Writes.clear();
      };
      for (auto &I : BB) {
        if (I.isInlineAsm() || I.isConvergent() ||
            I.hasUnmodeledSideEffects() || I.getOpcode() == G_FENCE ||
            llvm::any_of(I.memoperands(), [](auto *M) {
              return M->isVolatile() || M->isAtomic();
            })) {
          flushLoads();
          flushStores();
          continue;
        }
        if (I.mayStore())
          flushLoads();
        if (I.mayLoad())
          flushStores();
        if (I.getOpcode() == G_LOAD) {
          if (auto A = decode(I, MRI))
            Reads.push_back(*A);
        } else if (I.mayStore()) {
          if (I.getOpcode() == G_STORE)
            if (auto A = decode(I, MRI)) {
              Writes.push_back(*A);
              continue;
            }
          flushStores();
        }
      }
      flushLoads();
      flushStores();
    }
    return Changed;
  }
};
char WideMemory::ID;
} // namespace

MachineFunctionPass *SASS::createWideMemoryPass() { return new WideMemory(); }
