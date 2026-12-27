// Global-to-shared copy groups and warp matrix loads have implicit memory
// effects and differ from scalar G_LOAD/G_STORE in both ABI and ordering.
#include "Address.h"
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/GenericMachineInstrs.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/IntrinsicsNVPTX.h"

using namespace llvm;

namespace {
class Staging {
  MachineIRBuilder B;
  MachineRegisterInfo &MRI;
  MachineInstr &I;
  const LLT Word = LLT::scalar(32);

  Register address(unsigned Index) {
    Register Ptr = I.getOperand(Index).getReg();
    LLT Ty = MRI.getType(Ptr);
    if (!Ty.isPointer() || Ty.getAddressSpace() != 3)
      SASS::fail(I, "expected a shared pointer in address space 3");
    auto P = B.buildPtrToInt(LLT::scalar(Ty.getSizeInBits()), Ptr);
    return Ty.getSizeInBits() == 32 ? P.getReg(0)
                                    : B.buildTrunc(Word, P).getReg(0);
  }

  void copy(unsigned Bytes, bool Bypass = false) {
    Register Dst = address(1);
    Register Src = I.getOperand(2).getReg();
    if (MRI.getType(Src) != LLT::pointer(1, 64))
      SASS::fail(I, "expected a global source in address space 1");
    Register Copy;
    if (I.getNumExplicitOperands() == 4) {
      // The hardware predicate selects a full transfer or zero-fill.
      // Accept the common masked-tile idiom without rounding a partial
      // byte count up to a potentially out-of-bounds read.
      Register Size = I.getOperand(3).getReg();
      auto *Def = MRI.getVRegDef(Size);
      auto amount = [&](Register R) -> uint64_t {
        auto *C = MRI.getVRegDef(R);
        if (C->getOpcode() == TargetOpcode::G_CONSTANT)
          return C->getOperand(1).getCImm()->getZExtValue();
        return ~uint64_t(0);
      };
      if (amount(Size) == 0) {
        Copy = B.buildConstant(LLT::scalar(1), 0).getReg(0);
      } else if (Def->getOpcode() == TargetOpcode::G_SELECT) {
        auto A = amount(Def->getOperand(2).getReg());
        auto C = amount(Def->getOperand(3).getReg());
        if (!((A == Bytes && C == 0) || (A == 0 && C == Bytes)))
          SASS::fail(I, "expected select between zero and full copy size");
        Copy = Def->getOperand(1).getReg();
        if (A == 0)
          Copy = B.buildNot(LLT::scalar(1), Copy).getReg(0);
        if (SASS::hasBinding(Size, MRI))
          Copy = B.buildICmp(CmpInst::ICMP_NE, LLT::scalar(1), Size,
                             B.buildConstant(Word, 0))
                     .getReg(0);
      } else if (amount(Size) != Bytes) {
        SASS::fail(I,
                   "expected zero or full copy size, or a select between them");
      }
    }
    auto MI = B.buildInstr(Copy ? SASS::CP_ASYNC_Z : SASS::CP_ASYNC)
                  .addUse(Dst)
                  .addUse(Src);
    if (Copy)
      MI.addUse(Copy);
    MI.addImm(Bytes).addImm(Bypass).addImm(0).addImm(0);
  }

  void wait(int64_t N) {
    if (!isUInt<3>(N))
      SASS::fail(I, "expected an asynchronous wait count in 0..7");
    B.buildInstr(SASS::CP_WAIT).addImm(N);
  }

  void matrix(bool Transpose) {
    unsigned Count = I.getNumExplicitDefs();
    Register Ptr = address(Count + 1);
    auto Opcode = Count == 1   ? SASS::MATRIX_LOAD1
                  : Count == 2 ? SASS::MATRIX_LOAD2
                               : SASS::MATRIX_LOAD4;
    Register V =
        Count == 1
            ? I.getOperand(0).getReg()
            : MRI.createGenericVirtualRegister(LLT::fixed_vector(Count, 32));
    B.buildInstr(Opcode).addDef(V).addUse(Ptr).addImm(Transpose).addImm(0);
    if (Count != 1)
      for (unsigned J = 0; J < Count; ++J)
        B.buildExtractVectorElementConstant(I.getOperand(J).getReg(), V, J);
  }

  void storeMatrix(bool Transpose) {
    unsigned Count = I.getNumExplicitOperands() - 2;
    Register Ptr = address(1);
    unsigned Op = Count == 1   ? SASS::MATRIX_STORE1
                  : Count == 2 ? SASS::MATRIX_STORE2
                               : SASS::MATRIX_STORE4;
    Register V = I.getOperand(2).getReg();
    if (Count != 1) {
      SmallVector<Register, 4> Words;
      for (unsigned J = 0; J < Count; ++J)
        Words.push_back(I.getOperand(J + 2).getReg());
      V = B.buildBuildVector(LLT::fixed_vector(Count, 32), Words).getReg(0);
    }
    B.buildInstr(Op).addUse(Ptr).addUse(V).addImm(Transpose).addImm(0);
  }

public:
  explicit Staging(MachineInstr &MI)
      : B(MI), MRI(MI.getMF()->getRegInfo()), I(MI) {}
  bool lower(Intrinsic::ID ID) {
    switch (ID) {
    case Intrinsic::nvvm_cp_async_ca_shared_global_4_s:
    case Intrinsic::nvvm_cp_async_ca_shared_global_4:
      copy(4);
      break;
    case Intrinsic::nvvm_cp_async_ca_shared_global_8_s:
    case Intrinsic::nvvm_cp_async_ca_shared_global_8:
      copy(8);
      break;
    case Intrinsic::nvvm_cp_async_ca_shared_global_16_s:
    case Intrinsic::nvvm_cp_async_ca_shared_global_16:
      copy(16);
      break;
    case Intrinsic::nvvm_cp_async_cg_shared_global_16_s:
    case Intrinsic::nvvm_cp_async_cg_shared_global_16:
      copy(16, true);
      break;
    case Intrinsic::nvvm_cp_async_commit_group:
      B.buildInstr(SASS::CP_COMMIT);
      break;
    case Intrinsic::nvvm_cp_async_wait_all:
      B.buildInstr(SASS::CP_COMMIT);
      wait(0);
      break;
    case Intrinsic::nvvm_cp_async_wait_group: {
      auto &N = I.getOperand(1);
      wait(N.isCImm() ? N.getCImm()->getSExtValue() : N.getImm());
      break;
    }
    case Intrinsic::nvvm_stmatrix_sync_aligned_m8n8_x1_b16:
    case Intrinsic::nvvm_stmatrix_sync_aligned_m8n8_x2_b16:
    case Intrinsic::nvvm_stmatrix_sync_aligned_m8n8_x4_b16:
      storeMatrix(false);
      break;
    case Intrinsic::nvvm_stmatrix_sync_aligned_m8n8_x1_trans_b16:
    case Intrinsic::nvvm_stmatrix_sync_aligned_m8n8_x2_trans_b16:
    case Intrinsic::nvvm_stmatrix_sync_aligned_m8n8_x4_trans_b16:
      storeMatrix(true);
      break;
    case Intrinsic::nvvm_ldmatrix_sync_aligned_m8n8_x1_b16:
    case Intrinsic::nvvm_ldmatrix_sync_aligned_m8n8_x2_b16:
    case Intrinsic::nvvm_ldmatrix_sync_aligned_m8n8_x4_b16:
      matrix(false);
      break;
    case Intrinsic::nvvm_ldmatrix_sync_aligned_m8n8_x1_trans_b16:
    case Intrinsic::nvvm_ldmatrix_sync_aligned_m8n8_x2_trans_b16:
    case Intrinsic::nvvm_ldmatrix_sync_aligned_m8n8_x4_trans_b16:
      matrix(true);
      break;
    default:
      return false;
    }
    I.eraseFromParent();
    return true;
  }
};

class AsyncLowering final : public MachineFunctionPass {
public:
  static char ID;
  AsyncLowering() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Lower sm_120 shared staging";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    bool Changed = false;
    for (auto &BB : MF)
      for (auto &I : make_early_inc_range(BB))
        if (auto *GI = dyn_cast<GIntrinsic>(&I))
          Changed |= Staging(I).lower(GI->getIntrinsicID());
    return Changed;
  }
};
char AsyncLowering::ID;
} // namespace

MachineFunctionPass *SASS::createAsyncPass() { return new AsyncLowering(); }
