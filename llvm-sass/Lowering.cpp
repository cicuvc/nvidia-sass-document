#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/CallLowering.h"
#include "llvm/CodeGen/GlobalISel/LegalizerInfo.h"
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
    for (auto T : {MVT::i32, MVT::f32, MVT::v2f16, MVT::v2bf16, MVT::v2i16})
      addRegisterClass(T, &SASS::GPRRegClass);
    for (auto T : {MVT::i64, MVT::f64, MVT::v2i32, MVT::v2f32})
      addRegisterClass(T, &SASS::PairRegClass);
    for (auto T : {MVT::i128, MVT::v4i32, MVT::v4f32})
      addRegisterClass(T, &SASS::QuadRegClass);
    computeRegisterProperties(ST.getRegisterInfo());
  }

  ConstraintType getConstraintType(StringRef C) const override {
    if (C == "r" || C == "f" || C == "l" || C == "q" || C == "b")
      return C_RegisterClass;
    if (C.starts_with("{R") || C.starts_with("{P"))
      return C_Register;
    return TargetLowering::getConstraintType(C);
  }

  std::pair<unsigned, const TargetRegisterClass *>
  getRegForInlineAsmConstraint(const TargetRegisterInfo *, StringRef C,
                               MVT VT) const override {
    if (C == "r" || C == "f")
      return {0, &SASS::GPRRegClass};
    if (C == "l")
      return {0, &SASS::PairRegClass};
    if (C == "q")
      return {0, &SASS::QuadRegClass};
    if (C == "b")
      return {0, &SASS::PredRegClass};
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
        if (Bits == 32)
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
      if (Size != 32 && Size != 64)
        return false;
      B.getMRI()->setRegClass(R, Size == 32 ? &SASS::GPRRegClass
                                            : &SASS::PairRegClass);
      B.buildInstr(Size == 32 ? SASS::LDC : SASS::LDC64)
          .addDef(R)
          .addImm(A.getArgNo());
    }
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

class SASSLegalizer final : public LegalizerInfo {
public:
  SASSLegalizer() {
    using namespace TargetOpcode;
    const LLT S1 = LLT::scalar(1), S32 = LLT::scalar(32), S64 = LLT::scalar(64);
    const LLT P0 = LLT::pointer(0, 64), P1 = LLT::pointer(1, 64);
    const LLT S3 = LLT::pointer(3, 32), L3 = LLT::pointer(3, 64);
    const LLT V2 = LLT::fixed_vector(2, 32), V4 = LLT::fixed_vector(4, 32);
    const LLT Half2 = LLT::fixed_vector(2, 16);
    getActionDefinitionsBuilder(G_BITCAST).legalIf([](const LegalityQuery &Q) {
      auto Bits = Q.Types[0].getSizeInBits();
      return Bits == Q.Types[1].getSizeInBits() &&
             (Bits == 32 || Bits == 64 || Bits == 128);
    });
    getActionDefinitionsBuilder({G_ADD, G_SUB, G_MUL}).legalFor({S32, S64});
    getActionDefinitionsBuilder({G_AND, G_OR, G_XOR}).legalFor({S1, S32, S64});
    getActionDefinitionsBuilder({G_FADD, G_FSUB, G_FMUL, G_FNEG, G_FABS, G_FMA})
        .legalFor({S32, S64});
    getActionDefinitionsBuilder({G_SHL, G_LSHR, G_ASHR})
        .legalFor({{S32, S32}, {S64, S64}});
    getActionDefinitionsBuilder(G_ICMP).legalFor(
        {{S1, S32}, {S1, S64}, {S1, P0}, {S1, P1}, {S1, S3}, {S1, L3}});
    getActionDefinitionsBuilder(G_FCMP).legalFor({{S1, S32}, {S1, S64}});
    getActionDefinitionsBuilder(G_SELECT).legalFor({{S1, S1},
                                                    {S32, S1},
                                                    {S64, S1},
                                                    {P0, S1},
                                                    {P1, S1},
                                                    {S3, S1},
                                                    {L3, S1}});
    getActionDefinitionsBuilder(G_CONSTANT)
        .legalFor({S1, S32, S64, P0, P1, S3, L3});
    getActionDefinitionsBuilder(G_FCONSTANT).legalFor({S32, S64});
    getActionDefinitionsBuilder({G_ZEXT, G_SEXT})
        .legalFor({{S64, S32}, {S32, S1}, {S64, S1}});
    getActionDefinitionsBuilder(G_TRUNC).legalFor(
        {{S32, S64}, {S1, S32}, {S1, S64}});
    getActionDefinitionsBuilder(G_PTR_ADD).legalFor(
        {{P0, S64}, {P1, S64}, {S3, S32}, {L3, S64}});
    getActionDefinitionsBuilder(G_PTRTOINT)
        .legalFor({{S64, P0}, {S64, P1}, {S32, S3}, {S64, L3}});
    getActionDefinitionsBuilder(G_INTTOPTR)
        .legalFor({{P0, S64}, {P1, S64}, {S3, S32}, {L3, S64}});
    getActionDefinitionsBuilder(G_ADDRSPACE_CAST)
        .legalFor({{P0, P1}, {P1, P0}});
    getActionDefinitionsBuilder({G_LOAD, G_STORE})
        .legalForCartesianProduct({S32, S64, P0, P1, Half2, V2, V4},
                                  {P0, P1, S3, L3});
    getActionDefinitionsBuilder(G_PHI).legalFor(
        {S1, S32, S64, P0, P1, S3, L3, V2, V4});
    getActionDefinitionsBuilder(G_BRCOND).legalFor({S1});
    getActionDefinitionsBuilder(G_BR).alwaysLegal();
    getLegacyLegalizerInfo().computeTables();
  }
};

// There is exactly one bank for each supported value type. Inline asm
// constraints and argument moves can already have a target register class.
class SASSBanks final : public SASSGenRegisterBankInfo {
public:
  const InstructionMapping &
  getInstrMapping(const MachineInstr &MI) const override {
    auto &MRI = MI.getMF()->getRegInfo();
    SmallVector<const ValueMapping *, 8> Maps;
    for (auto &MO : MI.operands()) {
      if (!MO.isReg() || !MO.getReg()) {
        Maps.push_back(nullptr);
        continue;
      }
      Register R = MO.getReg();
      unsigned Bits = MRI.getTargetRegisterInfo()->getRegSizeInBits(R, MRI);
      auto &Bank = getRegBank(Bits == 1 ? SASS::PredBankID : SASS::GPRBankID);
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
std::unique_ptr<LegalizerInfo> SASS::createLegalizer() {
  return std::make_unique<SASSLegalizer>();
}
std::unique_ptr<RegisterBankInfo> SASS::createBanks() {
  return std::make_unique<SASSBanks>();
}
