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
  case 8:
  case 16:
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

// Leave a multiply-add intact when both possible forms take two
// instructions. IMAD can encode an immediate in either B or C.
bool selectIADD3(MachineInstr &I, MachineRegisterInfo &MRI,
                 const TargetInstrInfo &TII) {
  for (unsigned N : {1u, 2u}) {
    Register Sum = I.getOperand(N).getReg();
    auto *Add = MRI.getVRegDef(Sum);
    if (Add->getOpcode() != G_ADD || !MRI.hasOneNonDBGUse(Sum))
      continue;
    Register A = Add->getOperand(1).getReg(), B = Add->getOperand(2).getReg();
    Register C = I.getOperand(3 - N).getReg();
    auto opcode = [&](Register R) { return MRI.getVRegDef(R)->getOpcode(); };
    if (opcode(A) == G_MUL || opcode(B) == G_MUL)
      continue;
    if (opcode(B) != G_CONSTANT) {
      if (opcode(A) == G_CONSTANT)
        std::swap(A, B);
      else if (opcode(C) == G_CONSTANT)
        std::swap(C, B);
    }
    I.setDesc(TII.get(SASS::IADD3));
    I.getOperand(1).setReg(A);
    I.getOperand(2).setReg(B);
    I.addOperand(MachineOperand::CreateReg(C, false));
    return true;
  }
  return false;
}

unsigned selectConversion(MachineInstr &I, MachineRegisterInfo &MRI) {
  unsigned Op = I.getOpcode();
  unsigned Dst = MRI.getType(I.getOperand(0).getReg()).getSizeInBits();
  unsigned Src = MRI.getType(I.getOperand(1).getReg()).getSizeInBits();
  I.addOperand(MachineOperand::CreateImm(Dst));
  I.addOperand(MachineOperand::CreateImm(Src));
  I.addOperand(MachineOperand::CreateImm(Op == G_SITOFP || Op == G_FPTOSI));

  constexpr unsigned Codes[][4] = {
      {SASS::I2F_WW, SASS::I2F_WD, SASS::I2F_DW, SASS::I2F_DD},
      {SASS::F2I_WW, SASS::F2I_WD, SASS::F2I_DW, SASS::F2I_DD},
      {SASS::F2F_WW, SASS::F2F_WD, SASS::F2F_DW, SASS::F2F_DD},
  };
  unsigned Row = (Op == G_SITOFP || Op == G_UITOFP)   ? 0
                 : (Op == G_FPTOSI || Op == G_FPTOUI) ? 1
                                                      : 2;
  return Codes[Row][2 * (Dst == 64) + (Src == 64)];
}

unsigned selectOpcode(MachineInstr &I, MachineRegisterInfo &MRI,
                      const TargetInstrInfo &TII) {
  auto bits = [&] {
    return MRI.getType(I.getOperand(0).getReg())
        .getSizeInBits()
        .getFixedValue();
  };
  auto isHalf = [&] {
    return MRI.getType(I.getOperand(0).getReg()).getScalarSizeInBits() == 16;
  };
  unsigned Op = I.getOpcode();
  switch (Op) {
  case G_IMPLICIT_DEF:
    // Pick the same concrete value as the vector and packed lowerers.
    I.addOperand(MachineOperand::CreateImm(0));
    return bits() == 1    ? SASS::PIMM
           : bits() == 64 ? SASS::MOV64I
                          : SASS::MOV32I;
  case G_CONSTANT:
  case G_FCONSTANT: {
    auto &Val = I.getOperand(1);
    APInt V = Op == G_CONSTANT ? Val.getCImm()->getValue()
                               : Val.getFPImm()->getValueAPF().bitcastToAPInt();
    Val.ChangeToImmediate(V.getBitWidth() < 32 ? int64_t(V.getZExtValue())
                                               : V.getSExtValue());
    if (bits() == 1)
      return SASS::PIMM;
    return bits() == 64 ? SASS::MOV64I : SASS::MOV32I;
  }
  case G_ADD:
    if (bits() == 64)
      return SASS::IADD64;
    if (selectIMAD(I, MRI, TII))
      return SASS::IMAD;
    return selectIADD3(I, MRI, TII) ? SASS::IADD3 : SASS::IADD;
  case G_UADDO:
    return bits() == 64 ? SASS::UADDO64 : SASS::UADDO;
  case G_UMULH:
    return SASS::UMULH;
  case G_SMULH:
    return SASS::SMULH;
  case G_SUB:
    return bits() == 64 ? SASS::ISUB64 : SASS::ISUB;
  case G_MUL:
    return bits() == 64 ? SASS::IMUL64 : SASS::IMUL;
  case G_AND:
  case G_OR:
  case G_XOR:
    return SASS::selectLogic(I, MRI, TII);
  case G_SMIN:
  case G_SMAX:
  case G_UMIN:
  case G_UMAX:
    I.addOperand(MachineOperand::CreateImm(Op == G_SMIN || Op == G_SMAX));
    I.addOperand(MachineOperand::CreateImm(Op == G_SMIN || Op == G_UMIN));
    return bits() == 64 ? SASS::IMNMX64 : SASS::IMNMX;
  case G_CTPOP:
    return SASS::POPC;
  case G_BITREVERSE:
    return SASS::BREV;
  case G_BSWAP:
    return SASS::BSWAP;
  case G_ABS:
    return SASS::IABS;
  case G_CTLZ:
  case G_CTLZ_ZERO_UNDEF:
    I.addOperand(MachineOperand::CreateImm(Op == G_CTLZ_ZERO_UNDEF));
    return SASS::CLZ;
  case G_CTTZ:
  case G_CTTZ_ZERO_UNDEF:
    I.addOperand(MachineOperand::CreateImm(Op == G_CTTZ_ZERO_UNDEF));
    return SASS::CTZ;
  case G_FSHL:
    return SASS::FSHL;
  case G_FSHR:
    return SASS::FSHR;
  case G_ROTL:
    return SASS::ROTL;
  case G_ROTR:
    return SASS::ROTR;
  case G_SHL:
    return bits() == 64 ? SASS::SHL64 : SASS::SHL;
  case G_LSHR:
    return bits() == 64 ? SASS::SHR64 : SASS::SHR;
  case G_ASHR:
    return bits() == 64 ? SASS::ASR64 : SASS::ASR;
  case G_FMINNUM:
  case G_FMAXNUM:
  case G_FMINIMUM:
  case G_FMAXIMUM:
  case G_FMINIMUMNUM:
  case G_FMAXIMUMNUM: {
    bool Max = Op == G_FMAXNUM || Op == G_FMAXIMUM || Op == G_FMAXIMUMNUM;
    bool NaN = Op == G_FMINIMUM || Op == G_FMAXIMUM;
    I.addOperand(MachineOperand::CreateImm(Max + 2 * NaN));
    return isHalf() ? SASS::HMNMX2 : SASS::FMNMX;
  }
  case G_FFLOOR:
  case G_FCEIL:
  case G_FRINT:
  case G_FNEARBYINT:
  case G_INTRINSIC_ROUNDEVEN:
  case G_INTRINSIC_TRUNC: {
    unsigned Mode = Op == G_FFLOOR            ? 1
                    : Op == G_FCEIL           ? 2
                    : Op == G_INTRINSIC_TRUNC ? 3
                                              : 0;
    I.addOperand(MachineOperand::CreateImm(Mode));
    if (isHalf())
      return bits() == 32 ? SASS::FRND16X2 : SASS::FRND16;
    return bits() == 64 ? SASS::FRND64 : SASS::FRND32;
  }
  case G_FCOPYSIGN:
    return isHalf()       ? SASS::COPYSIGN16
           : bits() == 64 ? SASS::COPYSIGN64
                          : SASS::COPYSIGN32;
  case G_FADD:
    if (isHalf())
      return SASS::HADD2;
    return bits() == 64 ? SASS::DADD : SASS::FADD;
  case G_FSUB:
    if (isHalf())
      return SASS::HSUB2;
    return bits() == 64 ? SASS::DSUB : SASS::FSUB;
  case G_FMUL:
    if (isHalf())
      return SASS::HMUL2;
    return bits() == 64 ? SASS::DMUL : SASS::FMUL;
  case G_FNEG:
    if (isHalf())
      return SASS::HNEG2;
    return bits() == 64 ? SASS::DNEG : SASS::FNEG;
  case G_FABS:
    if (isHalf())
      return SASS::HABS2;
    return bits() == 64 ? SASS::DABS : SASS::FABS;
  case G_FMA:
    if (isHalf())
      return SASS::HFMA2;
    return bits() == 64 ? SASS::DFMA : SASS::FFMA;
  case G_FPTOSI:
  case G_FPTOUI:
  case G_SITOFP:
  case G_UITOFP:
  case G_FPEXT:
  case G_FPTRUNC:
    return selectConversion(I, MRI);
  case G_ICMP:
  case G_FCMP:
    I.getOperand(1).ChangeToImmediate(I.getOperand(1).getPredicate());
    if (Op == G_ICMP)
      return MRI.getType(I.getOperand(2).getReg()).getSizeInBits() == 64
                 ? SASS::ISETP64
                 : SASS::ISETP;
    if (MRI.getType(I.getOperand(2).getReg()) == LLT::scalar(16))
      return SASS::HSETP2;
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
  case G_SEXT_INREG:
    I.addOperand(MachineOperand::CreateImm(1));
    return SASS::EXT_WORD;
  case G_ANYEXT:
  case G_ZEXT:
  case G_SEXT:
    if (MRI.getType(I.getOperand(1).getReg()) == LLT::scalar(1)) {
      I.addOperand(MachineOperand::CreateImm(Op == G_SEXT));
      return bits() == 64 ? SASS::PEXT64 : SASS::PEXT;
    }
    if (unsigned Width = MRI.getType(I.getOperand(1).getReg()).getSizeInBits();
        Width < 32) {
      if (Op == G_ANYEXT && bits() <= 32)
        return COPY;
      I.addOperand(MachineOperand::CreateImm(Width));
      I.addOperand(MachineOperand::CreateImm(Op == G_SEXT));
      return bits() == 64 ? SASS::EXT_PAIR : SASS::EXT_WORD;
    }
    return Op == G_SEXT ? SASS::SEXT : SASS::ZEXT;
  case G_TRUNC:
    if (bits() == 1)
      return MRI.getType(I.getOperand(1).getReg()) == LLT::scalar(64)
                 ? SASS::LSB64
                 : SASS::LSB;
    if (MRI.getType(I.getOperand(1).getReg()).getSizeInBits() <= 32)
      return COPY;
    return SASS::TRUNC;
  case G_FREEZE:
  case G_PTRTOINT:
  case G_INTTOPTR:
  case G_BITCAST:
  case G_ADDRSPACE_CAST:
    return COPY;
  case G_FENCE:
    return SASS::MEMBAR;
  case G_ATOMIC_CMPXCHG:
  case G_ATOMICRMW_ADD:
  case G_ATOMICRMW_AND:
  case G_ATOMICRMW_OR:
  case G_ATOMICRMW_XOR:
  case G_ATOMICRMW_XCHG:
  case G_ATOMICRMW_MAX:
  case G_ATOMICRMW_MIN:
  case G_ATOMICRMW_UMAX:
  case G_ATOMICRMW_UMIN:
  case G_ATOMICRMW_FADD:
  case G_ATOMICRMW_UINC_WRAP:
  case G_ATOMICRMW_UDEC_WRAP:
    return SASS::selectAtomic(I, MRI);
  case G_PTR_ADD:
  case G_SEXTLOAD:
  case G_ZEXTLOAD:
  case G_LOAD:
  case G_STORE:
    return SASS::selectMemory(I, MRI, TII);
  case G_READCYCLECOUNTER:
    I.addOperand(
        MachineOperand::CreateImm(Intrinsic::nvvm_read_ptx_sreg_clock64));
    return SASS::OBSERVE64;
  case G_INTRINSIC:
  case G_INTRINSIC_W_SIDE_EFFECTS:
  case G_INTRINSIC_CONVERGENT:
  case G_INTRINSIC_CONVERGENT_W_SIDE_EFFECTS:
    return SASS::selectIntrinsic(I, MRI);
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
