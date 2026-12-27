// Lossless-for-lowering bridge between selected LLVM MI and Python passes.
// Use LLVM's structured operands, never parse LLVM's diagnostic MIR printer.
#include "ExportRegs.h"
#include "SASS.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/DataLayout.h"
#include "llvm/IR/InlineAsm.h"
#include "llvm/IR/InstrTypes.h"
#include "llvm/IR/Intrinsics.h"
#include "llvm/Support/AtomicOrdering.h"
#include "llvm/Support/JSON.h"

using namespace llvm;

namespace {
std::string blockName(const MachineBasicBlock &B) {
  return "bb" + std::to_string(B.getNumber());
}

void exportInline(const MachineInstr &MI, json::Object &Out,
                  SASS::ExportRegs &Regs) {
  Out["asm"] = MI.getOperand(InlineAsm::MIOp_AsmString).getSymbolName();
  json::Array Defs, Uses, Ties, Immediates, Clobbers;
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
    const auto &MO = MI.getOperand(I++);
    auto Name = Regs.name(MO);
    if (Flag.isRegDefKind() || Flag.isRegDefEarlyClobberKind()) {
      Defs.push_back(Name);
      Early |= Flag.isRegDefEarlyClobberKind();
    } else if (Flag.isRegUseKind()) {
      unsigned Def;
      if (Flag.isUseOperandTiedToDef(Def))
        Ties.push_back(json::Array{Def, Uses.size()});
      Uses.push_back(Name);
    } else if (Flag.isClobberKind() && MO.getReg().isPhysical()) {
      Clobbers.push_back(json::Array{Regs.physical(MO.getReg()), Name});
    } else {
      SASS::fail(MI, "unsupported inline asm constraint");
    }
  }
  Out["defs"] = std::move(Defs);
  Out["uses"] = std::move(Uses);
  Out["ties"] = std::move(Ties);
  Out["early"] = Early;
  Out["clobbers"] = std::move(Clobbers);
  Out["immediates"] = std::move(Immediates);
}

json::Object exportInst(const MachineInstr &MI, SASS::ExportRegs &Regs) {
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
  if (MI.getOpcode() == SASS::MEMBAR) {
    Out["ordering"] =
        toIRString(static_cast<AtomicOrdering>(MI.getOperand(0).getImm()));
    Out["scope"] = SASS::atomicScope(MI, MI.getOperand(1).getImm());
  }
  json::Array Defs, Uses, Imms, Targets;
  for (const auto &MO : MI.operands()) {
    if (MO.isReg() && !MO.getSubReg())
      (MO.isDef() ? Defs : Uses).push_back(Regs.name(MO));
    else if (MO.isMBB())
      Targets.push_back(blockName(*MO.getMBB()));
    else if (MO.isImm()) {
      if (MI.getOpcode() == SASS::MEMBAR)
        continue;
      if (MI.mayLoad() && MI.mayStore() && !MI.memoperands_empty() &&
          (*MI.memoperands_begin())->isAtomic())
        Out["atomic_op"] = TII.getName(MO.getImm());
      else if (MI.getOpcode() == SASS::S2R)
        Out["sreg"] = Intrinsic::getBaseName(MO.getImm());
      else if (MI.getOpcode() == SASS::MMA || MI.getOpcode() == SASS::SHFL ||
               MI.getOpcode() == SASS::SHFL_P || MI.getOpcode() == SASS::VOTE ||
               MI.getOpcode() == SASS::REDUX)
        Out["intrinsic"] = Intrinsic::getBaseName(MO.getImm());
      else if (MI.getOpcode() == SASS::ISETP ||
               MI.getOpcode() == SASS::ISETP64 ||
               MI.getOpcode() == SASS::HSETP2 ||
               MI.getOpcode() == SASS::HSETP2_BF16 ||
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
    if (MMO->isAtomic()) {
      Out["ordering"] = toIRString(MMO->getMergedOrdering());
      Out["scope"] = SASS::atomicScope(MI, MMO->getSyncScopeID());
      if (MMO->getFailureOrdering() != AtomicOrdering::NotAtomic) {
        Out["failure_ordering"] = toIRString(MMO->getFailureOrdering());
        Out["success_ordering"] = toIRString(MMO->getSuccessOrdering());
      }
    }
    Out["address_space"] = MMO->getAddrSpace();
    Out["alignment"] = MMO->getAlign().value();
    if (MMO->getSize().hasValue())
      Out["bytes"] = MMO->getSize().getValue().getFixedValue();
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
  const SASS::BindingMap &Bindings;
  const unsigned &Shared;

public:
  static char ID;
  ExportPass(raw_ostream &OS, const SASS::BindingMap &Bindings,
             const unsigned &Shared)
      : MachineFunctionPass(ID), OS(OS), Bindings(Bindings), Shared(Shared) {}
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
    // The LLVM 23 IR reader preserves legacy text attributes as opaque
    // strings. Read these explicitly for older Clang-generated kernels.
    auto Base = F.getFnAttribute("denormal-fp-math");
    auto Override = F.getFnAttribute("denormal-fp-math-f32");
    if (Base.isValid() || Override.isValid()) {
      if (F.hasFnAttribute(Attribute::DenormalFPEnv))
        SASS::fail("mixed legacy and denormal_fpenv attributes");
      if (Base.isValid() && parseDenormalFPAttribute(Base.getValueAsString()) !=
                                DenormalMode::getIEEE())
        SASS::fail("unsupported denormal mode for all floating types");
      if (Override.isValid())
        FP32 = parseDenormalFPAttribute(Override.getValueAsString());
    }
    if ((FP32 != DenormalMode::getIEEE() &&
         FP32 != DenormalMode::getPreserveSign()) ||
        F.getDenormalMode(APFloat::IEEEdouble()) != DenormalMode::getIEEE())
      SASS::fail("unsupported denormal mode");
    json::Array Params, Pointers, Blocks, Pins;
    SASS::ExportRegs Regs(MF, Pins);
    DenseMap<const BasicBlock *, unsigned> Seen;
    for (const auto &A : MF.getFunction().args()) {
      if (A.getType()->isPointerTy())
        Pointers.push_back(A.getArgNo());
      Params.push_back(
          MF.getDataLayout().getTypeStoreSize(A.getType()).getFixedValue());
    }
    for (auto &B : MF) {
      Regs.beginBlock();
      json::Array Insts, Succ;
      for (auto *S : B.successors())
        Succ.push_back(blockName(*S));
      for (auto &MI : B) {
        Regs.visit(MI);
        if (MI.getOpcode() == TargetOpcode::FAKE_USE) {
          if (!Bindings.empty()) {
            const auto *BB = B.getBasicBlock();
            unsigned Index = Seen[BB]++;
            auto It = Bindings.find(BB);
            if (It == Bindings.end() || Index >= It->second.size())
              SASS::fail(MI, "cannot recover source register binding");
            auto Pin = It->second[Index];
            if (!Pin.Physical.empty()) {
              if (MI.getNumOperands() != 1 || !MI.getOperand(0).isReg())
                SASS::fail(MI, "binding requires one register group");
              Pins.push_back(
                  json::Object{{"name", Pin.Name},
                               {"physical", Pin.Physical},
                               {"reg", Regs.name(MI.getOperand(0))}});
            }
          }
          continue;
        }
        if (!MI.isDebugInstr())
          Insts.push_back(exportInst(MI, Regs));
      }
      Blocks.push_back(json::Object{{"id", blockName(B)},
                                    {"successors", std::move(Succ)},
                                    {"instructions", std::move(Insts)}});
    }
    for (const auto &[BB, Records] : Bindings)
      if (Seen.lookup(BB) != Records.size())
        SASS::fail("source binding lost in unreachable or rewritten block");
    auto Reserved = F.getFnAttribute("sass.reserve");
    OS << json::Value(json::Object{
              {"schema", 1},
              {"shared", Shared},
              {"arch", "sm_120"},
              {"ftz", FP32 == DenormalMode::getPreserveSign()},
              {"name", MF.getName()},
              {"params", std::move(Params)},
              {"pointer_params", std::move(Pointers)},
              {"reserved",
               Reserved.isValid() ? Reserved.getValueAsString() : ""},
              {"bindings", std::move(Pins)},
              {"regs", std::move(Regs.Widths)},
              {"blocks", std::move(Blocks)}})
       << '\n';
    return false;
  }
};
char ExportPass::ID;
} // namespace

MachineFunctionPass *SASS::createExportPass(raw_ostream &OS,
                                            const BindingMap &Bindings,
                                            const unsigned &Shared) {
  return new ExportPass(OS, Bindings, Shared);
}
