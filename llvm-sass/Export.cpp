// Lossless-for-lowering bridge between selected LLVM MI and Python passes.
// Use LLVM's structured operands, never parse LLVM's diagnostic MIR printer.
#include "SASS.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/DataLayout.h"
#include "llvm/IR/InlineAsm.h"
#include "llvm/IR/InstrTypes.h"
#include "llvm/IR/Intrinsics.h"
#include "llvm/Support/JSON.h"

using namespace llvm;

namespace {
std::string blockName(const MachineBasicBlock &B) {
  return "bb" + std::to_string(B.getNumber());
}

std::string regName(const MachineInstr &MI, Register R, json::Object &Regs) {
  if (!R.isVirtual())
    SASS::fail(MI, "expected a virtual register");
  const auto &MRI = MI.getMF()->getRegInfo();
  auto *RC = MRI.getRegClassOrNull(R);
  if (!RC)
    SASS::fail(MI, "missing register class");
  auto Name = "v" + std::to_string(R.virtRegIndex());
  Regs[Name] =
      MRI.getTargetRegisterInfo()->getRegSizeInBits(*RC).getFixedValue();
  return Name;
}

void exportInline(const MachineInstr &MI, json::Object &Out,
                  json::Object &Regs) {
  Out["asm"] = MI.getOperand(InlineAsm::MIOp_AsmString).getSymbolName();
  json::Array Defs, Uses, Ties, Immediates;
  bool Early = false;
  for (unsigned I = InlineAsm::MIOp_FirstOperand; I < MI.getNumOperands();) {
    const auto &FlagMO = MI.getOperand(I++);
    if (FlagMO.isMetadata())
      continue;
    if (!FlagMO.isImm())
      SASS::fail(MI, "unsupported inline asm operand");
    InlineAsm::Flag Flag(FlagMO.getImm());
    if (Flag.isImmKind() && Flag.getNumOperandRegisters() == 1 &&
        MI.getOperand(I).isImm()) {
      Immediates.push_back(
          json::Array{Defs.size() + Uses.size() + Immediates.size(),
                      MI.getOperand(I++).getImm()});
      continue;
    }
    if (Flag.getNumOperandRegisters() != 1 || !MI.getOperand(I).isReg())
      SASS::fail(MI, "expected a register constraint");
    auto Name = regName(MI, MI.getOperand(I++).getReg(), Regs);
    if (Flag.isRegDefKind() || Flag.isRegDefEarlyClobberKind()) {
      Defs.push_back(Name);
      Early |= Flag.isRegDefEarlyClobberKind();
    } else if (Flag.isRegUseKind()) {
      unsigned Def;
      if (Flag.isUseOperandTiedToDef(Def))
        Ties.push_back(json::Array{Def, Uses.size()});
      Uses.push_back(Name);
    } else {
      SASS::fail(MI, "unsupported inline asm constraint");
    }
  }
  Out["defs"] = std::move(Defs);
  Out["uses"] = std::move(Uses);
  Out["ties"] = std::move(Ties);
  Out["early"] = Early;
  Out["immediates"] = std::move(Immediates);
}

json::Object exportInst(const MachineInstr &MI, json::Object &Regs) {
  auto &TII = *MI.getMF()->getSubtarget().getInstrInfo();
  json::Object Out{{"op", TII.getName(MI.getOpcode())}};
  if (MI.getFlags())
    Out["flags"] = MI.getFlags();
  if (auto DL = MI.getDebugLoc())
    Out["line"] = DL.getLine();
  if (MI.isInlineAsm()) {
    exportInline(MI, Out, Regs);
    return Out;
  }
  json::Array Defs, Uses, Imms, Targets;
  for (const auto &MO : MI.operands()) {
    if (MO.isReg() && !MO.getSubReg())
      (MO.isDef() ? Defs : Uses).push_back(regName(MI, MO.getReg(), Regs));
    else if (MO.isMBB())
      Targets.push_back(blockName(*MO.getMBB()));
    else if (MO.isImm()) {
      if (MI.getOpcode() == SASS::S2R)
        Out["sreg"] = Intrinsic::getBaseName(MO.getImm());
      else if (MI.getOpcode() == SASS::ISETP ||
               MI.getOpcode() == SASS::ISETP64 ||
               MI.getOpcode() == SASS::FSETP || MI.getOpcode() == SASS::DSETP)
        Out["cond"] = CmpInst::getPredicateName(
            static_cast<CmpInst::Predicate>(MO.getImm()));
      else
        Imms.push_back(MO.getImm());
    } else {
      SASS::fail(MI, "unhandled machine operand");
    }
  }
  for (auto *MMO : MI.memoperands()) {
    Out["volatile"] = MMO->isVolatile();
    Out["address_space"] = MMO->getAddrSpace();
    Out["alignment"] = MMO->getAlign().value();
  }
  Out["defs"] = std::move(Defs);
  Out["uses"] = std::move(Uses);
  if (!Imms.empty())
    Out["imm"] = std::move(Imms);
  if (!Targets.empty())
    Out["targets"] = std::move(Targets);
  return Out;
}

class ExportPass final : public MachineFunctionPass {
  raw_ostream &OS;

public:
  static char ID;
  ExportPass(raw_ostream &OS) : MachineFunctionPass(ID), OS(OS) {}
  StringRef getPassName() const override {
    return "Export SASS machine instructions";
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel() ||
        !MF.getProperties().hasProperty(
            MachineFunctionProperties::Property::Selected))
      SASS::fail("GlobalISel failed for " + MF.getName() + " (use --dump-mir)");
    const auto &F = MF.getFunction();
    auto FP32 = F.getDenormalMode(APFloat::IEEEsingle());
    if ((FP32 != DenormalMode::getIEEE() &&
         FP32 != DenormalMode::getPreserveSign()) ||
        F.getDenormalMode(APFloat::IEEEdouble()) != DenormalMode::getIEEE())
      SASS::fail("unsupported denormal mode");
    json::Object Regs;
    json::Array Params, Blocks;
    for (const auto &A : MF.getFunction().args())
      Params.push_back(
          MF.getDataLayout().getTypeStoreSize(A.getType()).getFixedValue());
    for (auto &B : MF) {
      json::Array Insts, Succ;
      for (auto *S : B.successors())
        Succ.push_back(blockName(*S));
      for (auto &MI : B)
        if (!MI.isDebugInstr())
          Insts.push_back(exportInst(MI, Regs));
      Blocks.push_back(json::Object{{"id", blockName(B)},
                                    {"successors", std::move(Succ)},
                                    {"instructions", std::move(Insts)}});
    }
    OS << json::Value(
              json::Object{{"schema", 1},
                           {"arch", "sm_120"},
                           {"ftz", FP32 == DenormalMode::getPreserveSign()},
                           {"name", MF.getName()},
                           {"params", std::move(Params)},
                           {"regs", std::move(Regs)},
                           {"blocks", std::move(Blocks)}})
       << '\n';
    return false;
  }
};
char ExportPass::ID;
} // namespace

MachineFunctionPass *SASS::createExportPass(raw_ostream &OS) {
  return new ExportPass(OS);
}
