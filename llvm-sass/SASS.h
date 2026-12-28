// Interfaces shared by the sm_120 GlobalISel target and its driver.
#pragma once
#include "Bindings.h"
#include "llvm/CodeGen/TargetInstrInfo.h"
#include "llvm/CodeGen/TargetRegisterInfo.h"
#include "llvm/CodeGen/TargetSubtargetInfo.h"

#define GET_REGINFO_ENUM
#define GET_REGINFO_HEADER
#include "SASSGenRegisterInfo.inc"
#define GET_INSTRINFO_ENUM
#define GET_INSTRINFO_HEADER
#include "SASSGenInstrInfo.inc"

namespace llvm {
class CallLowering;
class CodeGenTargetMachineImpl;
class InstructionSelector;
class LegalizerInfo;
class MachineFunctionPass;
class RegisterBankInfo;
class TargetLowering;

namespace SASS {
inline constexpr StringLiteral DefaultLayout =
    "e-p:64:64-p3:32:32-i64:64-i128:128-v16:16-v32:32-n16:32:64";
std::unique_ptr<CodeGenTargetMachineImpl> createTargetMachine(StringRef Layout);
std::unique_ptr<TargetLowering> createLowering(const TargetMachine &TM,
                                               const TargetSubtargetInfo &ST);
std::unique_ptr<CallLowering> createCallLowering(const TargetLowering &TLI);
std::unique_ptr<LegalizerInfo> createLegalizer();
std::unique_ptr<RegisterBankInfo> createBanks();
bool isUniformRegister(Register R, const MachineRegisterInfo &MRI);
std::unique_ptr<InstructionSelector> createSelector();
inline constexpr unsigned MaxPrivateBytes = 512 * 1024;
struct EntryStorage {
  unsigned Private = 0;
  unsigned Shared = 0;
  std::string Constant3;
};
MachineFunctionPass *createPrivateLayoutPass(unsigned &Bytes);
MachineFunctionPass *createConstantLayoutPass(std::string &Image);
MachineFunctionPass *createSharedPass(unsigned &Bytes);
MachineFunctionPass *createAsyncPass();
MachineFunctionPass *createTensorPass();
MachineFunctionPass *createPackedPass();
MachineFunctionPass *createBitOpsPass();
MachineFunctionPass *createFloatPass();
MachineFunctionPass *createApproxPass();
MachineFunctionPass *createRefinePass();
MachineFunctionPass *createConstantDivisionPass();
MachineFunctionPass *createHighMultiplyPass();
MachineFunctionPass *createVectorPass();
MachineFunctionPass *createTuplePHIPass();
MachineFunctionPass *createAddressPass();
MachineFunctionPass *createSharedAddressPass();
MachineFunctionPass *createWideMemoryPass();
Register originalTuple(ArrayRef<Register> Parts,
                       const MachineRegisterInfo &MRI);
MachineFunctionPass *createCombinePass();
MachineFunctionPass *createEliminatePass();
MachineFunctionPass *createSinkConstantsPass();
MachineFunctionPass *createConvergencePass();
MachineFunctionPass *createExportPass(raw_ostream &OS,
                                      const BindingMap &Bindings,
                                      const EntryStorage &Storage);

unsigned selectAtomic(MachineInstr &I, MachineRegisterInfo &MRI);
StringRef atomicScope(const MachineInstr &I, unsigned ID);
unsigned selectLogic(MachineInstr &I, MachineRegisterInfo &MRI,
                     const TargetInstrInfo &TII);
unsigned selectIntrinsic(MachineInstr &I, MachineRegisterInfo &MRI);
unsigned selectMemory(MachineInstr &I, MachineRegisterInfo &MRI,
                      const TargetInstrInfo &TII);
void prepareIR(Function &F);
void lowerVectors(Function &F);
void prepareFPIntrinsics(Function &F);
bool flushFP32(const Function &F);
void lowerMemoryIntrinsics(Function &F);
void lowerVariableDivision(Function &F);
Function &prepareBFloat(Function &F);
void validateKernel(const Function &F);
[[noreturn]] void fail(const Twine &Reason);
[[noreturn]] void fail(const MachineInstr &MI, const Twine &Reason);
} // namespace SASS
} // namespace llvm
