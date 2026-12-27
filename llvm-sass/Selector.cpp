// Bottom-up GlobalISel selection. Machine instructions retain the LLVM CFG,
// memory operands, virtual registers and debug locations through selection.
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/InstructionSelector.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/IntrinsicsNVPTX.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
const TargetRegisterClass *regClass(LLT Ty) {
  switch (Ty.getSizeInBits().getFixedValue()) {
  case 1:
    return &SASS::PredRegClass;
  case 32:
    return &SASS::GPRRegClass;
  case 64:
    return &SASS::PairRegClass;
  case 128:
    return &SASS::QuadRegClass;
  default:
    return nullptr;
  }
}

// Fold GEP(base, [sz]ext(idx32) * stride) into one full-width address.
// Extending a *32-bit product* is intentionally not this pattern.
bool selectAddress(MachineInstr &I, MachineRegisterInfo &MRI,
                   const TargetInstrInfo &TII) {
  MachineInstr *Index = MRI.getVRegDef(I.getOperand(2).getReg());
  int64_t Scale = 1;
  if (Index->getOpcode() == G_MUL) {
    auto *C = MRI.getVRegDef(Index->getOperand(2).getReg());
    if (C->getOpcode() != G_CONSTANT)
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

bool selectIMAD(MachineInstr &I, MachineRegisterInfo &MRI,
                const TargetInstrInfo &TII) {
  for (unsigned N : {1u, 2u}) {
    Register Prod = I.getOperand(N).getReg();
    auto *Mul = MRI.getVRegDef(Prod);
    if (Mul->getOpcode() != G_MUL || !MRI.hasOneNonDBGUse(Prod))
      continue;
    Register C = I.getOperand(3 - N).getReg();
    I.setDesc(TII.get(SASS::IMAD));
    I.getOperand(1).setReg(Mul->getOperand(1).getReg());
    I.getOperand(2).setReg(Mul->getOperand(2).getReg());
    I.addOperand(MachineOperand::CreateReg(C, false));
    return true;
  }
  return false;
}

unsigned selectOpcode(MachineInstr &I, MachineRegisterInfo &MRI,
                      const TargetInstrInfo &TII) {
  auto bits = [&] {
    return MRI.getType(I.getOperand(0).getReg())
        .getSizeInBits()
        .getFixedValue();
  };
  unsigned Op = I.getOpcode();
  switch (Op) {
  case G_CONSTANT:
  case G_FCONSTANT: {
    auto &Val = I.getOperand(1);
    APInt V = Op == G_CONSTANT ? Val.getCImm()->getValue()
                               : Val.getFPImm()->getValueAPF().bitcastToAPInt();
    Val.ChangeToImmediate(V.getSExtValue());
    if (bits() == 1)
      return SASS::PIMM;
    return bits() == 64 ? SASS::MOV64I : SASS::MOV32I;
  }
  case G_PTR_ADD:
    if (selectAddress(I, MRI, TII))
      return I.getOpcode();
    return SASS::IADD64;
  case G_ADD:
    if (bits() == 64)
      return SASS::IADD64;
    return selectIMAD(I, MRI, TII) ? SASS::IMAD : SASS::IADD;
  case G_SUB:
    return bits() == 64 ? SASS::ISUB64 : SASS::ISUB;
  case G_MUL:
    return bits() == 64 ? SASS::IMUL64 : SASS::IMUL;
  case G_AND:
  case G_OR:
  case G_XOR:
    I.addOperand(MachineOperand::CreateImm(Op == G_AND  ? 0xc0
                                           : Op == G_OR ? 0xfc
                                                        : 0x3c));
    return bits() == 1 ? SASS::PLOP3 : bits() == 64 ? SASS::LOP64 : SASS::LOP3;
  case G_SHL:
    return bits() == 64 ? SASS::SHL64 : SASS::SHL;
  case G_LSHR:
    return bits() == 64 ? SASS::SHR64 : SASS::SHR;
  case G_ASHR:
    return bits() == 64 ? SASS::ASR64 : SASS::ASR;
  case G_FADD:
    return bits() == 64 ? SASS::DADD : SASS::FADD;
  case G_FSUB:
    return bits() == 64 ? SASS::DSUB : SASS::FSUB;
  case G_FMUL:
    return bits() == 64 ? SASS::DMUL : SASS::FMUL;
  case G_FNEG:
    return bits() == 64 ? SASS::DNEG : SASS::FNEG;
  case G_FABS:
    return bits() == 64 ? SASS::DABS : SASS::FABS;
  case G_FMA:
    return bits() == 64 ? SASS::DFMA : SASS::FFMA;
  case G_ICMP:
  case G_FCMP:
    I.getOperand(1).ChangeToImmediate(I.getOperand(1).getPredicate());
    if (Op == G_ICMP)
      return MRI.getType(I.getOperand(2).getReg()).getSizeInBits() == 64
                 ? SASS::ISETP64
                 : SASS::ISETP;
    return MRI.getType(I.getOperand(2).getReg()) == LLT::scalar(64)
               ? SASS::DSETP
               : SASS::FSETP;
  case G_SELECT:
    if (bits() == 1)
      return SASS::PSEL;
    return bits() == 64 ? SASS::SEL64 : SASS::SEL;
  case G_BRCOND:
    return SASS::BRA_P;
  case G_BR:
    return SASS::BRA;
  case G_PHI:
    return PHI;
  case G_ZEXT:
  case G_SEXT:
    if (MRI.getType(I.getOperand(1).getReg()) == LLT::scalar(1)) {
      I.addOperand(MachineOperand::CreateImm(Op == G_SEXT));
      return bits() == 64 ? SASS::PEXT64 : SASS::PEXT;
    }
    return Op == G_SEXT ? SASS::SEXT : SASS::ZEXT;
  case G_TRUNC:
    if (bits() == 1)
      return MRI.getType(I.getOperand(1).getReg()) == LLT::scalar(64)
                 ? SASS::LSB64
                 : SASS::LSB;
    return SASS::TRUNC;
  case G_PTRTOINT:
  case G_INTTOPTR:
  case G_ADDRSPACE_CAST:
    return COPY;
  case G_LOAD:
  case G_STORE: {
    auto *Mem = *I.memoperands_begin();
    if (Mem->isAtomic() || Mem->getSize() != bits() / 8 ||
        Mem->getAlign().value() < bits() / 8)
      SASS::fail(I, "expected naturally aligned, non-atomic memory");
    if (Op == G_LOAD)
      return bits() == 32   ? SASS::LDG
             : bits() == 64 ? SASS::LDG64
                            : SASS::LDG128;
    return bits() == 32 ? SASS::STG : bits() == 64 ? SASS::STG64 : SASS::STG128;
  }
  case G_INTRINSIC:
  case G_INTRINSIC_W_SIDE_EFFECTS:
  case G_INTRINSIC_CONVERGENT:
  case G_INTRINSIC_CONVERGENT_W_SIDE_EFFECTS: {
    auto ID = I.getOperand(I.getNumExplicitDefs()).getIntrinsicID();
    switch (ID) {
    case Intrinsic::nvvm_read_ptx_sreg_tid_x:
    case Intrinsic::nvvm_read_ptx_sreg_tid_y:
    case Intrinsic::nvvm_read_ptx_sreg_tid_z:
    case Intrinsic::nvvm_read_ptx_sreg_ctaid_x:
    case Intrinsic::nvvm_read_ptx_sreg_ctaid_y:
    case Intrinsic::nvvm_read_ptx_sreg_ctaid_z:
    case Intrinsic::nvvm_read_ptx_sreg_ntid_x:
    case Intrinsic::nvvm_read_ptx_sreg_ntid_y:
    case Intrinsic::nvvm_read_ptx_sreg_ntid_z:
    case Intrinsic::nvvm_read_ptx_sreg_nctaid_x:
    case Intrinsic::nvvm_read_ptx_sreg_nctaid_y:
    case Intrinsic::nvvm_read_ptx_sreg_nctaid_z:
    case Intrinsic::nvvm_read_ptx_sreg_laneid:
      I.getOperand(1).ChangeToImmediate(ID);
      return SASS::S2R;
    default:
      SASS::fail(I, "unsupported intrinsic");
    }
  }
  default:
    if (isPreISelGenericOpcode(Op))
      SASS::fail(I, "no sm_120 selection");
    return Op;
  }
}

class SASSSelector final : public InstructionSelector {
  void setupGeneratedPerFunctionState(MachineFunction &) override {}
  bool select(MachineInstr &I) override {
    auto &MRI = I.getMF()->getRegInfo();
    auto &TII = *I.getMF()->getSubtarget().getInstrInfo();
    if (I.isDebugInstr())
      return true;
    unsigned Opcode = selectOpcode(I, MRI, TII);
    if (Opcode != I.getOpcode())
      I.setDesc(TII.get(Opcode));
    for (auto &MO : I.operands()) {
      if (!MO.isReg() || !MO.getReg().isVirtual() ||
          MRI.getRegClassOrNull(MO.getReg()))
        continue;
      auto *RC = regClass(MRI.getType(MO.getReg()));
      if (!RC)
        SASS::fail(I, "unsupported register width");
      MRI.setRegClass(MO.getReg(), RC);
    }
    return true;
  }
};
} // namespace

std::unique_ptr<InstructionSelector> SASS::createSelector() {
  return std::make_unique<SASSSelector>();
}
