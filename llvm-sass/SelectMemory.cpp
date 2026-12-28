// Address matching and memory instruction selection.
#include "Address.h"
#include "SASS.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
bool selectAddress(MachineInstr &I, MachineRegisterInfo &MRI,
                   const TargetInstrInfo &TII) {
  auto Index = SASS::matchScaledIndex(I.getOperand(2).getReg(), MRI);
  if (!Index || Index->Offset)
    return false;
  auto [Idx, Scale, Signed, Offset] = *Index;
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
    if (SASS::hasBinding(Base, MRI))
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
      if (!Shared || C->getOpcode() != G_CONSTANT ||
          SASS::hasBinding(Object, MRI))
        break;
      int64_t Bytes = C->getOperand(1).getCImm()->getSExtValue();
      if (!isInt<25>(Bytes) || !isInt<24>(Offset + Bytes))
        break;
      Register Index = Def->getOperand(2).getReg();
      if (MRI.getType(Index).getSizeInBits() == 32) {
        Base = Index;
      } else if (auto SI = SASS::matchScaledIndex(Index, MRI)) {
        if (!isInt<24>(Offset + Bytes + SI->Offset))
          break;
        Offset += SI->Offset;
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

bool immediateAddress(MachineInstr &I, MachineRegisterInfo &MRI,
                      const TargetInstrInfo &TII, bool Local) {
  Register Original = I.getOperand(1).getReg();
  foldOffset(I, MRI, TII, /*Shared=*/true);
  Register Base = I.getOperand(1).getReg();
  auto Offset = I.getOperand(2).getImm();
  auto *D = MRI.getVRegDef(Base);
  // Local instructions still subtract the final private frame (at most
  // 512 KiB), so leave one bit free in the signed 24-bit displacement.
  auto fits = [Local](int64_t N) {
    return Local ? isInt<23>(N) : isUInt<16>(N);
  };
  if (D->getOpcode() == G_CONSTANT && !SASS::hasBinding(Base, MRI)) {
    int64_t Full =
        (D->getOperand(1).getCImm()->getValue() + Offset).getSExtValue();
    if (fits(Full)) {
      I.removeOperand(1);
      I.getOperand(1).setImm(Full);
      return true;
    }
  }
  // The 24-bit shared displacement matcher may have folded a larger
  // constant. Recover the original pointer rather than truncating it.
  if (!fits(Offset)) {
    Base = Original;
    I.getOperand(1).setReg(Base);
    I.getOperand(2).setImm(0);
  }
  return false;
}

unsigned selectLocal(MachineInstr &I, MachineRegisterInfo &MRI,
                     const TargetInstrInfo &TII, unsigned Bits) {
  bool Imm = immediateAddress(I, MRI, TII, true);
  if (!Imm && MRI.getType(I.getOperand(1).getReg()).getSizeInBits() == 64) {
    // Only the local memory operation consumes a 32-bit index. Keep
    // a shared pointer computation intact for comparisons and PHIs.
    Register Base = I.getOperand(1).getReg();
    Register Low = MRI.createGenericVirtualRegister(LLT::scalar(32));
    MRI.setRegClass(Low, &SASS::GPRRegClass);
    BuildMI(*I.getParent(), I, I.getDebugLoc(), TII.get(SASS::WORD2), Low)
        .addReg(Base)
        .addImm(0);
    I.getOperand(1).setReg(Low);
  }
  if (I.getOpcode() == G_STORE) {
    if (Bits == 128)
      return Imm ? SASS::LOCAL_STORE128_IMM : SASS::LOCAL_STORE128_REG;
    if (Bits == 64)
      return Imm ? SASS::LOCAL_STORE64_IMM : SASS::LOCAL_STORE64_REG;
    return Imm ? SASS::LOCAL_STORE_IMM : SASS::LOCAL_STORE_REG;
  }
  if (I.getOpcode() == G_SEXTLOAD)
    return Imm ? SASS::LOCAL_LOAD_SIGNED_IMM : SASS::LOCAL_LOAD_SIGNED_REG;
  if (Bits == 128)
    return Imm ? SASS::LOCAL_LOAD128_IMM : SASS::LOCAL_LOAD128_REG;
  if (Bits == 64)
    return Imm ? SASS::LOCAL_LOAD64_IMM : SASS::LOCAL_LOAD64_REG;
  return Imm ? SASS::LOCAL_LOAD_IMM : SASS::LOCAL_LOAD_REG;
}

unsigned selectTable(MachineInstr &I, MachineRegisterInfo &MRI,
                     const TargetInstrInfo &TII, unsigned Bits) {
  if (I.getOpcode() == G_STORE || Bits > 64 ||
      (*I.memoperands_begin())->isAtomic())
    SASS::fail(I, "expected a non-atomic constant load of at most 64 bits");
  bool Signed = I.getOpcode() == G_SEXTLOAD;
  if (immediateAddress(I, MRI, TII, false))
    return Signed       ? SASS::LDC3_SIGNED_IMM
           : Bits == 64 ? SASS::LDC3_64_IMM
                        : SASS::LDC3_IMM;
  Register Base = I.getOperand(1).getReg();
  if (MRI.getType(Base).getSizeInBits() == 64)
    return Signed       ? SASS::LDC3_SIGNED_A64
           : Bits == 64 ? SASS::LDC3_64_A64
                        : SASS::LDC3_A64;
  return Signed       ? SASS::LDC3_SIGNED_A32
         : Bits == 64 ? SASS::LDC3_64_A32
                      : SASS::LDC3_A32;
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
  if (Mem->isAtomic() &&
      ((Bytes != 4 && Bytes != 8) || Mem->getAddrSpace() == 3))
    SASS::fail(I, "expected 32-bit or 64-bit global atomic load or store");
  if ((Extending ? (Bits != 32 || (Bytes != 1 && Bytes != 2))
                 : Bytes != Bits / 8) ||
      Mem->getAlign().value() < Bytes)
    SASS::fail(I, "expected naturally aligned memory");
  Bits = std::max<uint64_t>(32, Bits);
  if (Mem->getAddrSpace() == 5)
    return selectLocal(I, MRI, TII, Bits);
  if (Mem->getAddrSpace() == 4)
    return selectTable(I, MRI, TII, Bits);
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
