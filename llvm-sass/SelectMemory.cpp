// Address matching and memory instruction selection.
#include "SASS.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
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
struct ScaledIndex {
  Register Idx;
  int64_t Scale;
  bool Signed;
};
std::optional<ScaledIndex> matchScaledIndex(MachineInstr &I,
                                            MachineRegisterInfo &MRI) {
  MachineInstr *Index = MRI.getVRegDef(I.getOperand(2).getReg());
  if (hasMarker(Index->getOperand(0).getReg(), MRI))
    return std::nullopt;
  int64_t Scale = 1;
  if (Index->getOpcode() == G_MUL) {
    auto *C = MRI.getVRegDef(Index->getOperand(2).getReg());
    if (C->getOpcode() != G_CONSTANT ||
        hasMarker(Index->getOperand(1).getReg(), MRI))
      return std::nullopt;
    Scale = C->getOperand(1).getCImm()->getSExtValue();
    Index = MRI.getVRegDef(Index->getOperand(1).getReg());
  }
  bool Signed = Index->getOpcode() == G_SEXT;
  if (!Signed && Index->getOpcode() != G_ZEXT)
    return std::nullopt;
  Register Idx = Index->getOperand(1).getReg();
  if (MRI.getType(Idx) != LLT::scalar(32) ||
      !(Signed ? isInt<32>(Scale) : isUInt<32>(Scale)))
    return std::nullopt;
  return ScaledIndex{Idx, Scale, Signed};
}

bool selectAddress(MachineInstr &I, MachineRegisterInfo &MRI,
                   const TargetInstrInfo &TII) {
  auto Index = matchScaledIndex(I, MRI);
  if (!Index)
    return false;
  auto [Idx, Scale, Signed] = *Index;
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
void foldOffset(MachineInstr &I, MachineRegisterInfo &MRI,
                const TargetInstrInfo &TII, bool Shared) {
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
    if (Delta->getOpcode() != G_CONSTANT) {
      // Shared addresses are byte offsets from the CTA window. Move the
      // known object address into LDS/STS and compute only the low word
      // of a dynamic index, including for Clang's 64-bit shared pointers.
      Register Object = Def->getOperand(1).getReg();
      auto *C = MRI.getVRegDef(Object);
      if (!Shared || C->getOpcode() != G_CONSTANT || hasMarker(Object, MRI))
        break;
      int64_t Bytes = C->getOperand(1).getCImm()->getSExtValue();
      if (!isInt<25>(Bytes) || !isInt<24>(Offset + Bytes))
        break;
      Register Index = Def->getOperand(2).getReg();
      if (MRI.getType(Index).getSizeInBits() == 32) {
        Base = Index;
      } else if (auto SI = matchScaledIndex(*Def, MRI)) {
        Base = SI->Idx;
        if (SI->Scale != 1) {
          Base = MRI.createGenericVirtualRegister(LLT::scalar(32));
          MRI.setRegClass(Base, &SASS::GPRRegClass);
          BuildMI(*I.getParent(), I, I.getDebugLoc(), TII.get(SASS::IMUL_IMM),
                  Base)
              .addReg(SI->Idx)
              .addImm(SI->Scale);
        }
      } else {
        break;
      }
      Offset += Bytes;
      break;
    }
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
    return selectAddress(I, MRI, TII) ? SASS::IMAD_WIDE : SASS::IADD64;
  }
  auto *Mem = *I.memoperands_begin();
  uint64_t Bits = MRI.getType(I.getOperand(0).getReg()).getSizeInBits();
  uint64_t Bytes = Mem->getSize().getValue().getFixedValue();
  bool Extending = I.getOpcode() == G_SEXTLOAD || I.getOpcode() == G_ZEXTLOAD;
  if (Mem->isAtomic() ||
      (Extending ? (Bits != 32 || (Bytes != 1 && Bytes != 2))
                 : Bytes != Bits / 8) ||
      Mem->getAlign().value() < Bytes)
    SASS::fail(I, "expected naturally aligned, non-atomic memory");
  Bits = std::max<uint64_t>(32, Bits);
  foldOffset(I, MRI, TII, Mem->getAddrSpace() == 3);
  if (Mem->getAddrSpace() == 3) {
    bool Wide = MRI.getType(I.getOperand(1).getReg()).getSizeInBits() == 64;
    if (I.getOpcode() == G_SEXTLOAD)
      return Wide ? SASS::LDS_SIGNED_A64 : SASS::LDS_SIGNED;
    if (I.getOpcode() == G_LOAD || I.getOpcode() == G_ZEXTLOAD) {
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
  if (I.getOpcode() == G_SEXTLOAD)
    return SASS::LDG_SIGNED;
  if (I.getOpcode() == G_LOAD || I.getOpcode() == G_ZEXTLOAD)
    return Bits == 32 ? SASS::LDG : Bits == 64 ? SASS::LDG64 : SASS::LDG128;
  return Bits == 32 ? SASS::STG : Bits == 64 ? SASS::STG64 : SASS::STG128;
}
