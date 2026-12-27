#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/CallLowering.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/RegisterBank.h"
#include "llvm/CodeGen/RegisterBankInfo.h"
#include "llvm/CodeGen/TargetLowering.h"

using namespace llvm;

#define GET_REGBANK_DECLARATIONS
#include "SASSGenRegisterBank.inc"
namespace llvm {
class SASSGenRegisterBankInfo : public RegisterBankInfo {
#define GET_TARGET_REGBANK_CLASS
#include "SASSGenRegisterBank.inc"
};
} // namespace llvm
#define GET_TARGET_REGBANK_IMPL
#include "SASSGenRegisterBank.inc"

namespace {
class SASSLowering final : public TargetLowering {
public:
  SASSLowering(const TargetMachine &TM, const TargetSubtargetInfo &ST)
      : TargetLowering(TM, ST) {
    addRegisterClass(MVT::i1, &SASS::PredRegClass);
    for (auto T : {MVT::i32, MVT::f32, MVT::i8, MVT::i16, MVT::f16, MVT::bf16,
                   MVT::v2f16, MVT::v2bf16, MVT::v2i16})
      addRegisterClass(T, &SASS::GPRRegClass);
    for (auto T : {MVT::i64, MVT::f64, MVT::v2i32, MVT::v2f32})
      addRegisterClass(T, &SASS::PairRegClass);
    for (auto T : {MVT::i128, MVT::v4i32, MVT::v4f32})
      addRegisterClass(T, &SASS::QuadRegClass);
    computeRegisterProperties(ST.getRegisterInfo());
  }

  // The cubin writer resolves direct branches, but has no relocatable
  // jump-table section. Keep dense switches on the direct-branch path too.
  bool areJTsAllowed(const Function *) const override { return false; }

  ConstraintType getConstraintType(StringRef C) const override {
    if (C == "r" || C == "f" || C == "h" || C == "l" || C == "q" || C == "b" ||
        C == "u")
      return C_RegisterClass;
    if (C.starts_with("{R") || C.starts_with("{P") || C.starts_with("{UR"))
      return C_Register;
    return TargetLowering::getConstraintType(C);
  }

  std::pair<unsigned, const TargetRegisterClass *>
  getRegForInlineAsmConstraint(const TargetRegisterInfo *, StringRef C,
                               MVT VT) const override {
    if (C == "r" || C == "f" || C == "h")
      return {0, &SASS::GPRRegClass};
    if (C == "l")
      return {0, &SASS::PairRegClass};
    if (C == "q")
      return {0, &SASS::QuadRegClass};
    if (C == "b")
      return {0, &SASS::PredRegClass};
    if (C == "u" || C.starts_with("{UR")) {
      unsigned Bits = VT == MVT::Other ? 32 : unsigned(VT.getSizeInBits());
      unsigned Base = 0;
      if (C != "u" &&
          (!C.consume_back("}") || C.drop_front(3).getAsInteger(10, Base)))
        SASS::fail("expected a numbered uniform register in inline constraint");
      if (Base < 80 && Bits == 32)
        return {C == "u" ? 0 : SASS::UR0 + Base, &SASS::UGPRRegClass};
      if (Base < 80 && !(Base % 2) && Bits == 64)
        return {C == "u" ? 0 : SASS::UD0 + Base / 2, &SASS::UPairRegClass};
      SASS::fail("invalid or misaligned uniform register " + C + "}");
    }
    if (C.starts_with("{R") || C.starts_with("{P")) {
      unsigned Base;
      if (!C.consume_back("}") || C.drop_front(2).getAsInteger(10, Base))
        SASS::fail("expected a numbered register in inline constraint");
      bool Pred = C[1] == 'P';
      unsigned Bits =
          VT == MVT::Other ? (Pred ? 1 : 32) : unsigned(VT.getSizeInBits());
      if (Pred && Base < 7 && Bits == 1)
        return {SASS::P0 + Base, &SASS::PredRegClass};
      if (!Pred && Base < 254) {
        if (Bits == 8 || Bits == 16 || Bits == 32)
          return {SASS::R0 + Base, &SASS::GPRRegClass};
        if (Bits == 64 && !(Base % 2))
          return {SASS::D0 + Base / 2, &SASS::PairRegClass};
        if (Bits == 128 && !(Base % 4) && Base < 252)
          return {SASS::Q0 + Base / 4, &SASS::QuadRegClass};
      }
      SASS::fail("invalid or misaligned inline register " + C + "}");
    }
    return {0, nullptr};
  }
};

class SASSCalls final : public CallLowering {
public:
  explicit SASSCalls(const TargetLowering &TLI) : CallLowering(&TLI) {}
  bool lowerFormalArguments(MachineIRBuilder &B, const Function &F,
                            ArrayRef<ArrayRef<Register>> Args,
                            FunctionLoweringInfo &) const override {
    for (const auto &A : F.args()) {
      auto Regs = Args[A.getArgNo()];
      if (Regs.size() != 1)
        return false;
      auto R = Regs[0];
      unsigned Size = B.getMRI()->getType(R).getSizeInBits();
      if (Size != 8 && Size != 16 && Size != 32 && Size != 64)
        return false;
      B.getMRI()->setRegClass(R, Size <= 32 ? &SASS::GPRRegClass
                                            : &SASS::PairRegClass);
      unsigned Code = Size == 8    ? SASS::LDC8
                      : Size == 16 ? SASS::LDC16
                      : Size == 32 ? SASS::LDC
                                   : SASS::LDC64;
      B.buildInstr(Code).addDef(R).addImm(A.getArgNo());
    }
    return true;
  }
  bool lowerCall(MachineIRBuilder &B, CallLoweringInfo &Info) const override {
    if (!Info.CB || !Info.CB->getCalledFunction() ||
        Info.OrigRet.Regs.size() != 1)
      return false;
    auto Attr = Info.CB->getCalledFunction()->getFnAttribute("sass.bfloat");
    unsigned Code;
    if (!Attr.isValid() || Attr.getValueAsString().getAsInteger(10, Code))
      return false;
    auto MI = B.buildInstr(Code).addDef(Info.OrigRet.Regs.front());
    if (Code == SASS::HSETP2_BF16) {
      auto Pred = Info.CB->getFnAttr("sass.condition");
      unsigned Cond;
      if (!Pred.isValid() || Pred.getValueAsString().getAsInteger(10, Cond))
        SASS::fail("missing bfloat comparison condition");
      MI.addImm(Cond);
    }
    for (auto &A : Info.OrigArgs) {
      if (A.Regs.size() != 1)
        SASS::fail("expected single-register-group bfloat operand");
      MI.addUse(A.Regs.front());
    }
    switch (Code) {
    case SASS::FRND_BF16:
    case SASS::FRND_BF16X2:
    case SASS::HMNMX2_BF16: {
      unsigned Mode;
      auto A = Info.CB->getFnAttr("sass.mode");
      if (!A.isValid() || A.getValueAsString().getAsInteger(10, Mode))
        SASS::fail("missing bfloat intrinsic mode");
      MI.addImm(Mode);
      break;
    }
    case SASS::F2BF_WW:
    case SASS::F2BF_WD:
    case SASS::I2BF_WW:
    case SASS::I2BF_WD:
    case SASS::BF2I_WW:
    case SASS::BF2I_DW:
    case SASS::BF2F_WW:
    case SASS::BF2F_DW:
      MI.addImm(Info.CB->getType()->getScalarSizeInBits())
          .addImm(Info.CB->getArgOperand(0)->getType()->getScalarSizeInBits())
          .addImm(Info.CB->hasFnAttr("sass.signed"));
      break;
    }
    MI->copyIRFlags(*Info.CB);
    return true;
  }
  bool lowerReturn(MachineIRBuilder &B, const Value *Ret, ArrayRef<Register>,
                   FunctionLoweringInfo &) const override {
    if (Ret)
      return false;
    B.buildInstr(SASS::EXIT);
    return true;
  }
};

// Generic integer and floating values use GPRs. Only explicit inline
// constraints enter the uniform bank. COPY preserves the bank boundary.
class SASSBanks final : public SASSGenRegisterBankInfo {
public:
  const InstructionMapping &
  getInstrMapping(const MachineInstr &MI) const override {
    auto &MRI = MI.getMF()->getRegInfo();
    SmallVector<const ValueMapping *, 8> Maps;
    // RegisterBankInfo constrains only the definition of copy-like ops.
    // RegBankSelect handles incoming PHI values on predecessor edges.
    bool CopyLike = MI.isCopy() || MI.isPHI() ||
                    MI.getOpcode() == TargetOpcode::REG_SEQUENCE;
    unsigned Count = CopyLike ? 1 : MI.getNumOperands();
    for (unsigned J = 0; J < Count; ++J) {
      const auto &MO = MI.getOperand(J);
      if (!MO.isReg() || !MO.getReg()) {
        Maps.push_back(nullptr);
        continue;
      }
      Register R = MO.getReg();
      unsigned Bits =
          getSizeInBits(R, MRI, *MRI.getTargetRegisterInfo()).getFixedValue();
      bool Uniform = SASS::isUniformRegister(R, MRI);
      auto &Bank = getRegBank(Uniform     ? SASS::URBankID
                              : Bits == 1 ? SASS::PredBankID
                                          : SASS::GPRBankID);
      Maps.push_back(&getValueMapping(0, Bits, Bank));
    }
    return getInstructionMapping(DefaultMappingID, 1, getOperandsMapping(Maps),
                                 Maps.size());
  }
};
} // namespace

std::unique_ptr<TargetLowering>
SASS::createLowering(const TargetMachine &TM, const TargetSubtargetInfo &ST) {
  return std::make_unique<SASSLowering>(TM, ST);
}
std::unique_ptr<CallLowering>
SASS::createCallLowering(const TargetLowering &TLI) {
  return std::make_unique<SASSCalls>(TLI);
}
std::unique_ptr<RegisterBankInfo> SASS::createBanks() {
  return std::make_unique<SASSBanks>();
}

bool SASS::isUniformRegister(Register R, const MachineRegisterInfo &MRI) {
  if (R.isPhysical())
    return UGPRRegClass.contains(R) || UPairRegClass.contains(R);
  auto *RC = MRI.getRegClassOrNull(R);
  return RC == &UGPRRegClass || RC == &UPairRegClass;
}
