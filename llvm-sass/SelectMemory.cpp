// Address matching and memory instruction selection.
#include "SASS.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
bool hasMarker(Register R, const MachineRegisterInfo &MRI) {
  return llvm::any_of(MRI.use_nodbg_instructions(R),
                      [](const MachineInstr &Use) {
                        return Use.getOpcode() == TargetOpcode::FAKE_USE;
                      });
}

// Fold GEP(base, [sz]ext(idx32) * stride) into one full-width address.
// Extending a *32-bit product* is intentionally not this pattern.
bool selectAddress(MachineInstr &I, MachineRegisterInfo &MRI,
                   const TargetInstrInfo &TII) {
  MachineInstr *Index = MRI.getVRegDef(I.getOperand(2).getReg());
  if (hasMarker(Index->getOperand(0).getReg(), MRI))
    return false;
  int64_t Scale = 1;
  if (Index->getOpcode() == G_MUL) {
    auto *C = MRI.getVRegDef(Index->getOperand(2).getReg());
    if (C->getOpcode() != G_CONSTANT ||
        hasMarker(Index->getOperand(1).getReg(), MRI))
      return false;
    Scale = C->getOperand(1).getCImm()->getSExtValue();
    Index = MRI.getVRegDef(Index->getOperand(1).getReg());
  }
  bool Signed = Index->getOpcode() == G_SEXT;
  if (!Signed && Index->getOpcode() != G_ZEXT)
    return false;
  Register Idx = Index->getOperand(1).getReg();
  if (MRI.getType(Idx) != LLT::scalar(32) ||
      !(Signed ? isInt<32>(Scale) : isUInt<32>(Scale)))
    return false;
  I.setDesc(TII.get(SASS::IMAD_WIDE));
  Register Base = I.getOperand(1).getReg();
  I.getOperand(1).setReg(Idx);
  I.getOperand(2).ChangeToImmediate(Scale);
  I.addOperand(MachineOperand::CreateReg(Base, false));
  I.addOperand(MachineOperand::CreateImm(Signed));
  return true;
}

// Look through pointer copies emitted by IRTranslator. An offset larger
// than the signed displacement field remains an explicit pointer addition.
void foldOffset(MachineInstr &I, MachineRegisterInfo &MRI) {
  auto &Address = I.getOperand(1);
  Register Base = Address.getReg();
  int64_t Offset = 0;
  while (true) {
    if (hasMarker(Base, MRI))
      break;
    auto *Def = MRI.getVRegDef(Base);
    if (Def->isCopy()) {
      Base = Def->getOperand(1).getReg();
      continue;
    }
    if (Def->getOpcode() != G_PTR_ADD)
      break;
    auto *Delta = MRI.getVRegDef(Def->getOperand(2).getReg());
    if (Delta->getOpcode() != G_CONSTANT)
      break;
    int64_t Value = Delta->getOperand(1).getCImm()->getSExtValue();
    if (!isInt<25>(Value) || !isInt<24>(Offset + Value))
      break;
    Offset += Value;
    Base = Def->getOperand(1).getReg();
  }
  Address.setReg(Base);
  I.addOperand(MachineOperand::CreateImm(Offset));
}
} // namespace

unsigned SASS::selectMemory(MachineInstr &I, MachineRegisterInfo &MRI,
                            const TargetInstrInfo &TII) {
  if (I.getOpcode() == G_PTR_ADD) {
    if (MRI.getType(I.getOperand(0).getReg()).getSizeInBits() == 32)
      return SASS::IADD;
    return selectAddress(I, MRI, TII) ? I.getOpcode() : SASS::IADD64;
  }
  auto *Mem = *I.memoperands_begin();
  uint64_t Bits = MRI.getType(I.getOperand(0).getReg()).getSizeInBits();
  if (Mem->isAtomic() || Mem->getSize() != Bits / 8 ||
      Mem->getAlign().value() < Bits / 8)
    SASS::fail(I, "expected naturally aligned, non-atomic memory");
  foldOffset(I, MRI);
  if (Mem->getAddrSpace() == 3) {
    bool Wide = MRI.getType(I.getOperand(1).getReg()).getSizeInBits() == 64;
    if (I.getOpcode() == G_LOAD) {
      if (Wide)
        return Bits == 32   ? SASS::LDS_A64
               : Bits == 64 ? SASS::LDS64_A64
                            : SASS::LDS128_A64;
      return Bits == 32 ? SASS::LDS : Bits == 64 ? SASS::LDS64 : SASS::LDS128;
    }
    if (Wide)
      return Bits == 32   ? SASS::STS_A64
             : Bits == 64 ? SASS::STS64_A64
                          : SASS::STS128_A64;
    return Bits == 32 ? SASS::STS : Bits == 64 ? SASS::STS64 : SASS::STS128;
  }
  if (I.getOpcode() == G_LOAD)
    return Bits == 32 ? SASS::LDG : Bits == 64 ? SASS::LDG64 : SASS::LDG128;
  return Bits == 32 ? SASS::STG : Bits == 64 ? SASS::STG64 : SASS::STG128;
}
