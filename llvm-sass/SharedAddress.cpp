// Shared and constant loads consume a 32-bit byte address even when IR
// pointers are wider. Normalize just the address at the access, preserving
// the original pointer value for integer conversions, inline asm and pins.
#include "Address.h"
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineCycleAnalysis.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
using Key = std::tuple<Register, uint32_t, MachineInstr *>;

struct Affine {
  Register Index;
  uint32_t Scale = 1, Bias = 0;
  MachineInstr *ScaleAt = nullptr;
  Register ScaleInput;

  // Arithmetic is modulo 2^32. In particular, truncating the low word
  // of a scaled sign extension is the same as scaling its 32-bit source.
  void match(Register R, MachineRegisterInfo &MRI) {
    while (!SASS::hasBinding(R, MRI)) {
      auto *I = MRI.getVRegDef(R);
      unsigned Op = I->getOpcode();
      if (Op == COPY || Op == G_SEXT || Op == G_ZEXT || Op == G_TRUNC ||
          Op == G_INTTOPTR || Op == G_PTRTOINT) {
        Register Src = I->getOperand(1).getReg();
        if (!Src.isVirtual() || MRI.getType(Src).getSizeInBits() < 32)
          break;
        R = Src;
        continue;
      }
      if (Op != G_PTR_ADD && Op != G_ADD && Op != G_SUB && Op != G_MUL &&
          Op != G_SHL)
        break;
      Register X = I->getOperand(1).getReg(), Y = I->getOperand(2).getReg();
      bool Swap = MRI.getVRegDef(Y)->getOpcode() != G_CONSTANT;
      if (Swap)
        std::swap(X, Y);
      auto *C = MRI.getVRegDef(Y);
      if (C->getOpcode() != G_CONSTANT || SASS::hasBinding(Y, MRI))
        break;
      uint64_t V = C->getOperand(1).getCImm()->getZExtValue();
      uint32_t Prior = Scale;
      if (Op == G_SHL) {
        if (Swap || V >= 32)
          break;
        Scale <<= V;
      } else if (Op == G_MUL) {
        Scale *= uint32_t(V);
      } else {
        if (Op == G_SUB) {
          if (Swap)
            Scale = -Scale;
          V = -V;
        }
        Bias += Scale * uint32_t(V);
      }
      // Remember the outermost operation that actually scaled the index.
      // A pointer cast or displacement at the access is not that operation.
      if (!ScaleAt && Prior != Scale) {
        ScaleAt = I;
        if (Op != G_SUB)
          ScaleInput = X;
      }
      R = X;
    }
    if (MRI.getType(R) == LLT::scalar(32))
      Index = R;
  }

  Register materialize(MachineInstr &Use, MachineRegisterInfo &MRI,
                       MachineCycleInfo &Cycles,
                       DenseMap<Key, Register> &Bases) const {
    if (Scale == 1)
      return Index;
    MachineInstr *At = nullptr;
    auto *Cycle = Cycles.getCycle(Use.getParent());
    if (Cycle && !Cycle->contains(ScaleAt->getParent())) {
      // The matched SSA chain proves Index dominates ScaleAt, which in
      // turn dominates Use. Retain an exact word product, or normalize a
      // wider/composite expression at the original scale, outside the cycle.
      Register Product = ScaleAt->getOperand(0).getReg();
      if (ScaleInput == Index && MRI.getType(Product) == LLT::scalar(32))
        return Product;
      At = ScaleAt;
    }
    Register &Scaled = Bases[{Index, Scale, At}];
    if (!Scaled)
      Scaled = MachineIRBuilder(At ? *At : Use)
                   .buildInstr(SASS::IMUL_IMM, {LLT::scalar(32)}, {Index})
                   .addImm(Scale)
                   .getReg(0);
    return Scaled;
  }
};

class SharedAddress final : public MachineFunctionPass {
  static bool lower(MachineInstr &I, MachineRegisterInfo &MRI,
                    MachineCycleInfo &Cycles, DenseMap<Key, Register> &Bases) {
    // The shared operand is first among the uses of the staging pseudos.
    // Matrix accesses have one trailing offset; LDGSTS has two.
    unsigned Trailing = 0;
    switch (I.getOpcode()) {
    case G_LOAD:
    case G_STORE:
      if (((*I.memoperands_begin())->getAddrSpace() != 3 &&
           (*I.memoperands_begin())->getAddrSpace() != 4 &&
           (*I.memoperands_begin())->getAddrSpace() != 5) ||
          (*I.memoperands_begin())->isAtomic())
        return false;
      break;
    case SASS::CP_ASYNC:
    case SASS::CP_ASYNC_Z:
      Trailing = 2;
      break;
    case SASS::MATRIX_LOAD1:
    case SASS::MATRIX_LOAD2:
    case SASS::MATRIX_LOAD4:
    case SASS::MATRIX_STORE1:
    case SASS::MATRIX_STORE2:
    case SASS::MATRIX_STORE4:
      Trailing = 1;
      break;
    default:
      return false;
    }
    auto &Addr = I.getOperand(Trailing ? I.getNumExplicitDefs() : 1);
    Affine A;
    A.match(Addr.getReg(), MRI);
    int64_t Offset = APInt(32, A.Bias).getSExtValue();
    if (!A.Index || !A.Scale || !isInt<24>(Offset) ||
        (Trailing == 2 && !isInt<20>(Offset)))
      return false;

    LLT Ty = MRI.getType(Addr.getReg());
    MachineIRBuilder B(I);
    Register Scaled = A.materialize(I, MRI, Cycles, Bases);

    if (Trailing) {
      Addr.setReg(Scaled);
      I.getOperand(I.getNumExplicitOperands() - Trailing).setImm(Offset);
      return true;
    }

    // Rebuild the legal, pointer-width shape recognized by foldOffset.
    // Only the scaled register is live after InstructionSelect.
    Register Delta = Scaled;
    if (Ty.getSizeInBits() == 64)
      Delta = B.buildZExt(LLT::scalar(64), Scaled).getReg(0);
    Register Object = B.buildConstant(Ty, Offset).getReg(0);
    Addr.setReg(B.buildPtrAdd(Ty, Object, Delta).getReg(0));
    return true;
  }

public:
  static char ID;
  SharedAddress() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Factor sm_120 shared and constant addresses";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    MachineCycleInfo Cycles;
    Cycles.compute(MF);
    bool Changed = false;
    for (auto &MBB : MF) {
      DenseMap<Key, Register> Bases;
      for (auto &I : MBB)
        Changed |= lower(I, MF.getRegInfo(), Cycles, Bases);
    }
    return Changed;
  }
};
char SharedAddress::ID;
} // namespace

MachineFunctionPass *SASS::createSharedAddressPass() {
  return new SharedAddress();
}
