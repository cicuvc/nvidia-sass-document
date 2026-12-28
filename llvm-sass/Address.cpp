// Recognize base + scale * [sz]ext(index32) + displacement. Compute the
// affine expression only in the pointer-width ring. Moving a constant
// through an extension would change the wraparound of the 32-bit index.
#include "Address.h"
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"
#include <algorithm>

using namespace llvm;
using namespace TargetOpcode;

bool SASS::hasBinding(Register R, const MachineRegisterInfo &MRI) {
  return llvm::any_of(MRI.use_nodbg_instructions(R),
                      [](const MachineInstr &Use) {
                        return Use.getOpcode() == TargetOpcode::FAKE_USE;
                      });
}

std::optional<SASS::ScaledIndex>
SASS::matchScaledIndex(Register R, MachineRegisterInfo &MRI) {
  uint64_t Scale = 1, Bias = 0;
  for (;;) {
    if (MRI.getType(R) != LLT::scalar(64) || hasBinding(R, MRI))
      return std::nullopt;
    auto *I = MRI.getVRegDef(R);
    auto Op = I->getOpcode();
    if (Op == G_SEXT || Op == G_ZEXT) {
      Register X = I->getOperand(1).getReg();
      bool Signed = Op == G_SEXT;
      int64_t S = APInt(64, Scale).getSExtValue();
      int64_t Offset = APInt(64, Bias).getSExtValue();
      if (MRI.getType(X) != LLT::scalar(32) || !isInt<24>(Offset) ||
          !(Signed ? isInt<32>(S) : isUInt<32>(Scale)))
        return std::nullopt;
      return ScaledIndex{X, S, Signed, Offset};
    }
    if (Op != G_ADD && Op != G_SUB && Op != G_MUL && Op != G_SHL)
      return std::nullopt;
    Register X = I->getOperand(1).getReg(), Y = I->getOperand(2).getReg();
    bool Swap = MRI.getVRegDef(Y)->getOpcode() != G_CONSTANT;
    if (Swap)
      std::swap(X, Y);
    auto *C = MRI.getVRegDef(Y);
    if (C->getOpcode() != G_CONSTANT || hasBinding(Y, MRI))
      return std::nullopt;
    uint64_t Value = C->getOperand(1).getCImm()->getZExtValue();
    switch (Op) {
    case G_ADD:
      Bias += Scale * Value;
      break;
    case G_SUB:
      if (Swap)
        Scale = -Scale;
      Bias -= Scale * Value;
      break;
    case G_MUL:
      Scale *= Value;
      break;
    case G_SHL:
      if (Swap || Value >= 64)
        return std::nullopt;
      Scale <<= Value;
      break;
    }
    R = X;
  }
}

namespace {
using Key = std::tuple<Register, Register, int64_t, unsigned, Register>;

// A dynamic byte pitch can use the register form of IMAD.WIDE.U32.
// Both extensions must precede the multiply. If IR extends an i32
// product, its carry is discarded and the wide multiply would restore it.
std::optional<std::pair<Register, Register>>
matchBytePitch(Register Offset, MachineRegisterInfo &MRI) {
  auto *Mul = MRI.getVRegDef(Offset);
  if (MRI.getType(Offset) != LLT::scalar(64) || Mul->getOpcode() != G_MUL ||
      SASS::hasBinding(Offset, MRI))
    return std::nullopt;
  auto Factor = [&](Register R) -> Register {
    auto *Ext = MRI.getVRegDef(R);
    if (Ext->getOpcode() != G_ZEXT || SASS::hasBinding(R, MRI))
      return {};
    Register Word = Ext->getOperand(1).getReg();
    return MRI.getType(Word) == LLT::scalar(32) ? Word : Register();
  };
  Register X = Factor(Mul->getOperand(1).getReg());
  Register Y = Factor(Mul->getOperand(2).getReg());
  if (!X || !Y)
    return std::nullopt;
  // Reuse the same address for either operand order.
  return std::minmax(X, Y);
}

// The source of LDGSTS has a separate, smaller displacement field.
// Keep the longest encodable constant suffix of the pointer expression.
bool foldCopySource(MachineInstr &I, MachineRegisterInfo &MRI) {
  Register R = I.getOperand(1).getReg();
  uint64_t Offset = 0;
  bool Changed = false;
  while (!SASS::hasBinding(R, MRI)) {
    auto *D = MRI.getVRegDef(R);
    if (D->isCopy()) {
      R = D->getOperand(1).getReg();
      continue;
    }
    if (D->getOpcode() != G_PTR_ADD)
      break;
    Register Delta = D->getOperand(2).getReg();
    auto *C = MRI.getVRegDef(Delta);
    if (C->getOpcode() != G_CONSTANT || SASS::hasBinding(Delta, MRI))
      break;
    Offset += C->getOperand(1).getCImm()->getZExtValue();
    R = D->getOperand(1).getReg();
    int64_t Signed = APInt(64, Offset).getSExtValue();
    if (isInt<12>(Signed)) {
      I.getOperand(1).setReg(R);
      I.getOperand(I.getNumExplicitOperands() - 1).setImm(Signed);
      Changed = true;
    }
  }
  return Changed;
}

class AddressLowering final : public MachineFunctionPass {
  static bool lower(MachineInstr &I, MachineRegisterInfo &MRI,
                    DenseMap<Key, Register> &Bases) {
    if (I.getOpcode() == SASS::CP_ASYNC || I.getOpcode() == SASS::CP_ASYNC_Z)
      return foldCopySource(I, MRI);
    if (I.getOpcode() != G_PTR_ADD)
      return false;
    Register Dst = I.getOperand(0).getReg(), Base = I.getOperand(1).getReg();
    LLT Ty = MRI.getType(Dst);
    if (Ty.getAddressSpace() > 1 || SASS::hasBinding(Dst, MRI))
      return false;
    Register OffsetReg = I.getOperand(2).getReg(), Pitch;
    auto Index = SASS::matchScaledIndex(OffsetReg, MRI);
    if (!Index) {
      auto Product = matchBytePitch(OffsetReg, MRI);
      if (!Product)
        return false;
      Pitch = Product->second;
      Index = SASS::ScaledIndex{Product->first, 0, false, 0};
    }
    auto [Idx, Scale, Signed, Offset] = *Index;
    // A block-local reuse never extends a value across new control paths.
    auto &Dynamic = Bases[Key(Base, Idx, Scale, Signed, Pitch)];
    MachineIRBuilder B(I);
    if (!Dynamic) {
      Dynamic = MRI.createGenericVirtualRegister(Ty);
      if (Pitch)
        B.buildInstr(SASS::IMAD_WIDE_REG)
            .addDef(Dynamic)
            .addUse(Idx)
            .addUse(Pitch)
            .addUse(Base);
      else
        B.buildInstr(SASS::IMAD_WIDE)
            .addDef(Dynamic)
            .addUse(Idx)
            .addImm(Scale)
            .addUse(Base)
            .addImm(Signed);
    }
    if (Offset) {
      auto Delta = B.buildConstant(LLT::scalar(64), Offset).getReg(0);
      I.getOperand(1).setReg(Dynamic);
      I.getOperand(2).setReg(Delta);
    } else {
      MRI.replaceRegWith(Dst, Dynamic);
      I.eraseFromParent();
    }
    return true;
  }

public:
  static char ID;
  AddressLowering() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Factor sm_120 global addresses";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    bool Changed = false;
    for (auto &MBB : MF) {
      DenseMap<Key, Register> Bases;
      for (auto &I : make_early_inc_range(MBB))
        Changed |= lower(I, MF.getRegInfo(), Bases);
    }
    return Changed;
  }
};
char AddressLowering::ID;
} // namespace

MachineFunctionPass *SASS::createAddressPass() { return new AddressLowering(); }
