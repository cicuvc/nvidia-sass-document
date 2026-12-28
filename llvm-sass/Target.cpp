#include "SASS.h"
#include "llvm/CodeGen/CodeGenTargetMachineImpl.h"
#include "llvm/CodeGen/GlobalISel/CallLowering.h"
#include "llvm/CodeGen/GlobalISel/InlineAsmLowering.h"
#include "llvm/CodeGen/GlobalISel/InstructionSelector.h"
#include "llvm/CodeGen/GlobalISel/LegalizerInfo.h"
#include "llvm/CodeGen/RegisterBankInfo.h"
#include "llvm/CodeGen/TargetFrameLowering.h"
#include "llvm/CodeGen/TargetLowering.h"
#include "llvm/CodeGen/TargetLoweringObjectFileImpl.h"
#include "llvm/IR/IntrinsicsNVPTX.h"
#include "llvm/MC/MCAsmInfoELF.h"
#include "llvm/MC/TargetRegistry.h"

using namespace llvm;

#define GET_SUBTARGETINFO_HEADER
#include "SASSGenSubtargetInfo.inc"

namespace llvm {
class SASSFrameLowering final : public TargetFrameLowering {
public:
  SASSFrameLowering() : TargetFrameLowering(StackGrowsDown, Align(16), 0) {}
  bool hasFPImpl(const MachineFunction &) const override { return false; }
  void emitPrologue(MachineFunction &, MachineBasicBlock &) const override {}
  void emitEpilogue(MachineFunction &, MachineBasicBlock &) const override {}
};
} // namespace llvm

#define GET_REGINFO_MC_DESC
#define GET_REGINFO_TARGET_DESC
#include "SASSGenRegisterInfo.inc"
#define GET_INSTRINFO_MC_DESC
#define GET_INSTRINFO_CTOR_DTOR
#include "SASSGenInstrInfo.inc"
#define GET_SUBTARGETINFO_MC_DESC
#define GET_SUBTARGETINFO_CTOR
#include "SASSGenSubtargetInfo.inc"

namespace {
class SASSRegisterInfo final : public SASSGenRegisterInfo {
public:
  SASSRegisterInfo() : SASSGenRegisterInfo(0) {}
  const MCPhysReg *getCalleeSavedRegs(const MachineFunction *) const override {
    static const MCPhysReg None[] = {0};
    return None;
  }
  BitVector getReservedRegs(const MachineFunction &) const override {
    return BitVector(getNumRegs());
  }
  Register getFrameRegister(const MachineFunction &) const override {
    return {};
  }
  bool eliminateFrameIndex(MachineBasicBlock::iterator MI, int, unsigned,
                           RegScavenger *) const override {
    SASS::fail(*MI, "LLVM frame indices are unsupported");
  }
};

// Uniformity here means equal across the entire CTA, including across
// warps. In particular a vote or reduction can vary between warps.
struct SASSInstrInfo final : SASSGenInstrInfo {
  using SASSGenInstrInfo::SASSGenInstrInfo;
#ifdef SASS_VALUE_UNIFORMITY
  using Uniformity = ValueUniformity;
  Uniformity getValueUniformity(const MachineInstr &MI) const override {
#else
  using Uniformity = InstructionUniformity;
  Uniformity getInstructionUniformity(const MachineInstr &MI) const override {
#endif
    if (MI.getOpcode() == SASS::OBSERVE32 || MI.getOpcode() == SASS::OBSERVE64)
      return Uniformity::NeverUniform;
    if (MI.getOpcode() == SASS::BAR_POPC || MI.getOpcode() == SASS::BAR_AND ||
        MI.getOpcode() == SASS::BAR_OR)
      return Uniformity::AlwaysUniform;
    if (MI.getOpcode() == SASS::S2R) {
      switch (MI.getOperand(1).getImm()) {
      case Intrinsic::nvvm_read_ptx_sreg_nwarpid:
      case Intrinsic::nvvm_read_ptx_sreg_ctaid_x:
      case Intrinsic::nvvm_read_ptx_sreg_ctaid_y:
      case Intrinsic::nvvm_read_ptx_sreg_ctaid_z:
      case Intrinsic::nvvm_read_ptx_sreg_ntid_x:
      case Intrinsic::nvvm_read_ptx_sreg_ntid_y:
      case Intrinsic::nvvm_read_ptx_sreg_ntid_z:
      case Intrinsic::nvvm_read_ptx_sreg_nctaid_x:
      case Intrinsic::nvvm_read_ptx_sreg_nctaid_y:
      case Intrinsic::nvvm_read_ptx_sreg_nctaid_z:
        return Uniformity::AlwaysUniform;
      default:
        return Uniformity::NeverUniform;
      }
    }
    if (MI.isInlineAsm() || MI.isConvergent() || MI.mayLoad() ||
        llvm::any_of(MI.operands(), [](const MachineOperand &MO) {
          return MO.isReg() && MO.getReg().isPhysical();
        }))
      return Uniformity::NeverUniform;
    return Uniformity::Default;
  }
};

class SASSSubtarget final : public SASSGenSubtargetInfo {
  SASSRegisterInfo TRI;
  SASSInstrInfo TII;
  SASSFrameLowering Frame;
  std::unique_ptr<TargetLowering> TLI;
  InlineAsmLowering Asm;
  std::unique_ptr<CallLowering> Calls;
  std::unique_ptr<LegalizerInfo> Legalizer;
  std::unique_ptr<RegisterBankInfo> Banks;
  std::unique_ptr<InstructionSelector> Selector;

public:
  SASSSubtarget(const Triple &TT, const TargetMachine &TM)
      : SASSGenSubtargetInfo(TT, "sm_120", "sm_120", ""), TII(*this, TRI),
        TLI(SASS::createLowering(TM, *this)), Asm(TLI.get()),
        Calls(SASS::createCallLowering(*TLI)),
        Legalizer(SASS::createLegalizer()), Banks(SASS::createBanks()),
        Selector(SASS::createSelector()) {}
  const TargetRegisterInfo *getRegisterInfo() const override { return &TRI; }
  const TargetInstrInfo *getInstrInfo() const override { return &TII; }
  const TargetFrameLowering *getFrameLowering() const override {
    return &Frame;
  }
  const TargetLowering *getTargetLowering() const override { return TLI.get(); }
  const InlineAsmLowering *getInlineAsmLowering() const override {
    return &Asm;
  }
  const CallLowering *getCallLowering() const override { return Calls.get(); }
  const LegalizerInfo *getLegalizerInfo() const override {
    return Legalizer.get();
  }
  const RegisterBankInfo *getRegBankInfo() const override {
    return Banks.get();
  }
  InstructionSelector *getInstructionSelector() const override {
    return Selector.get();
  }
};

struct SASSAsmInfo final : MCAsmInfoELF {
  SASSAsmInfo() {
    CodePointerSize = CalleeSaveStackSlotSize = 8;
    MaxInstLength = MinInstAlignment = 16;
    CommentString = "//";
  }
};

class SASSTargetMachine final : public CodeGenTargetMachineImpl {
  std::unique_ptr<TargetLoweringObjectFileELF> ObjectFile =
      std::make_unique<TargetLoweringObjectFileELF>();
  SASSSubtarget ST;

public:
  SASSTargetMachine(const Target &T, const Triple &TT, StringRef Layout)
      : CodeGenTargetMachineImpl(T, Layout, TT, "sm_120", "", TargetOptions(),
                                 Reloc::Static, CodeModel::Small,
                                 CodeGenOptLevel::None),
        ST(TT, *this) {
    setGlobalISel(true);
    setGlobalISelAbort(GlobalISelAbortMode::DisableWithDiag);
    initAsmInfo();
  }
  const TargetSubtargetInfo *getSubtargetImpl(const Function &) const override {
    return &ST;
  }
  TargetLoweringObjectFile *getObjFileLowering() const override {
    return ObjectFile.get();
  }
};
} // namespace

std::unique_ptr<CodeGenTargetMachineImpl>
SASS::createTargetMachine(StringRef Layout) {
  static Target T;
  RegisterTarget<Triple::UnknownArch> Info(T, "sass", "sm_120 SASS", "SASS");
  TargetRegistry::RegisterMCAsmInfo(
      T,
      [](const MCRegisterInfo &, const Triple &,
         const MCTargetOptions &) -> MCAsmInfo * { return new SASSAsmInfo(); });
  TargetRegistry::RegisterMCRegInfo(T, [](const Triple &) {
    auto *RI = new MCRegisterInfo();
    InitSASSMCRegisterInfo(RI, 0);
    return RI;
  });
  TargetRegistry::RegisterMCInstrInfo(T, []() {
    auto *II = new MCInstrInfo();
    InitSASSMCInstrInfo(II);
    return II;
  });
  TargetRegistry::RegisterMCSubtargetInfo(
      T, [](const Triple &TT, StringRef CPU, StringRef FS) {
        return createSASSMCSubtargetInfoImpl(TT, CPU, CPU, FS);
      });
  return std::make_unique<SASSTargetMachine>(T, Triple("sass64-nvidia-cuda"),
                                             Layout);
}
