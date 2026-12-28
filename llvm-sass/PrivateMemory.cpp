// Convert non-escaping alloca pointers to offsets in a fixed,
// per-thread local frame. A separately allocated UR holds the ABI stack top.
#include "SASS.h"
#include "llvm/ADT/SetVector.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFrameInfo.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
class Frame {
  MachineFunction &MF;
  MachineRegisterInfo &MRI;
  SmallSetVector<Register, 16> Local;
  SmallSetVector<MachineInstr *, 16> Accesses;
  SmallVector<MachineInstr *> Comparisons;
  DenseMap<int, unsigned> Depths;
  unsigned Bytes = 0;

  void object(MachineInstr &I) {
    const auto &MFI = MF.getFrameInfo();
    int Index = I.getOperand(1).getIndex();
    Local.insert(I.getOperand(0).getReg());
    if (Depths.contains(Index))
      return;
    // Allocate down from the 16-byte aligned stack top. Padding to an
    // eight-byte frame boundary never changes the alignment of an object.
    uint64_t Depth =
        alignTo(Bytes + MFI.getObjectSize(Index), MFI.getObjectAlign(Index));
    if (Depth > SASS::MaxPrivateBytes)
      SASS::fail(I, "alloca frame exceeds 512 KiB");
    Bytes = Depths[Index] = Depth;
  }

  void findUsers(Register R) {
    for (auto &Use : MRI.use_nodbg_operands(R)) {
      auto &I = *Use.getParent();
      switch (I.getOpcode()) {
      case G_LOAD:
      case G_STORE:
        if (&Use != &I.getOperand(1) || (*I.memoperands_begin())->isAtomic())
          SASS::fail(I, "alloca pointers cannot escape or be used by atomics");
        Accesses.insert(&I);
        break;
      case G_PTR_ADD:
      case COPY:
      case G_FREEZE:
      case G_SELECT:
      case G_PHI:
        Local.insert(I.getOperand(0).getReg());
        break;
      case G_ADDRSPACE_CAST: {
        unsigned AS = MRI.getType(I.getOperand(0).getReg()).getAddressSpace();
        if (AS != 0 && AS != 5)
          SASS::fail(I, "unsupported alloca address space cast");
        Local.insert(I.getOperand(0).getReg());
        break;
      }
      case G_ICMP:
        Comparisons.push_back(&I);
        break;
      default:
        SASS::fail(I, "escaping or unsupported alloca pointer");
      }
    }
  }

  void requireLocalInputs(MachineInstr &I) const {
    for (const auto &Op : I.uses())
      if (Op.isReg() && Op.getReg().isVirtual() &&
          MRI.getType(Op.getReg()).isPointer() && !Local.contains(Op.getReg()))
        SASS::fail(I, "mixed alloca and non-local pointers");
  }

  void lowerPointer(Register R) {
    auto &I = *MRI.getVRegDef(R);
    MachineIRBuilder B(I);
    if (I.getOpcode() == G_FRAME_INDEX) {
      // Keep the base offset nonnegative for unsigned comparisons of
      // pointers, including one-past. LDL/STL add -Bytes at emission.
      B.buildConstant(R, Bytes - Depths.lookup(I.getOperand(1).getIndex()));
      I.eraseFromParent();
    } else if (I.getOpcode() == G_ADDRSPACE_CAST) {
      Register Src = I.getOperand(1).getReg();
      if (MRI.getType(R) == MRI.getType(Src)) {
        I.setDesc(MF.getSubtarget().getInstrInfo()->get(COPY));
        return;
      }
      if (MRI.getType(R).getSizeInBits() == 32)
        B.buildInstr(SASS::WORD2, {R}, {Src}).addImm(0);
      else
        B.buildInstr(SASS::PACK2, {R},
                     {Src, B.buildConstant(LLT::scalar(32), 0)});
      I.eraseFromParent();
    }
  }

public:
  explicit Frame(MachineFunction &MF) : MF(MF), MRI(MF.getRegInfo()) {}
  unsigned lower() {
    for (auto &Block : MF)
      for (auto &I : make_early_inc_range(Block)) {
        if (I.getOpcode() == G_FRAME_INDEX)
          object(I);
        // Objects have distinct slots for the entire invocation.
        if (I.getOpcode() == LIFETIME_START || I.getOpcode() == LIFETIME_END)
          I.eraseFromParent();
      }
    Bytes = alignTo(Bytes, 8u);
    // Complete the closure first. A PHI can refer to its own loop body.
    for (unsigned K = 0; K < Local.size(); ++K)
      findUsers(Local[K]);
    for (auto R : Local)
      requireLocalInputs(*MRI.getVRegDef(R));
    for (auto *I : Comparisons)
      requireLocalInputs(*I);
    for (auto &Block : MF)
      for (auto &I : Block)
        for (auto *M : I.memoperands())
          if (M->getAddrSpace() == 5 && !Accesses.contains(&I))
            SASS::fail(I, "addrspace(5) access must be derived from an alloca");

    // Keep the original width until instruction selection. Distinct GEPs
    // can have identical low words and still compare unequal as pointers.
    for (auto R : Local) {
      unsigned Width = MRI.getType(R).getSizeInBits();
      if (Width != 32 && Width != 64)
        SASS::fail("expected 32- or 64-bit alloca pointer");
      MRI.setType(R, LLT::pointer(5, Width));
    }
    for (auto R : Local)
      lowerPointer(R);
    for (auto *I : Accesses) {
      auto *M = *I->memoperands_begin();
      auto *Copy = MF.getMachineMemOperand(
          M, MachinePointerInfo(5, M->getOffset()), M->getMemoryType());
      I->setMemRefs(MF, {Copy});
    }
    return Bytes;
  }
};

class PrivateLayout final : public MachineFunctionPass {
  unsigned &Bytes;

public:
  static char ID;
  PrivateLayout(unsigned &Bytes) : MachineFunctionPass(ID), Bytes(Bytes) {}
  StringRef getPassName() const override {
    return "Layout sm_120 private memory";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    Bytes = Frame(MF).lower();
    return Bytes != 0;
  }
};
char PrivateLayout::ID;
} // namespace

MachineFunctionPass *SASS::createPrivateLayoutPass(unsigned &Bytes) {
  return new PrivateLayout(Bytes);
}
