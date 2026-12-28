// Intrinsics with sm_120 instructions or launch ABI slots.
#include "SASS.h"
#include "llvm/ADT/StringSwitch.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/IntrinsicsNVPTX.h"

using namespace llvm;
using namespace TargetOpcode;

// Decode scalar NVVM arithmetic by its canonical intrinsic name. Explicit
// rounding must survive even if the function allows contraction or FTZ.
static unsigned explicitArithmetic(MachineInstr &I, StringRef Name) {
  if (!Name.consume_front("llvm.nvvm."))
    return 0;
  bool Double = Name.consume_back(".d");
  if (!Double && !Name.consume_back(".f"))
    return 0;
  bool Sat = !Double && Name.consume_back(".sat");
  bool FTZ = !Double && Name.consume_back(".ftz");
  auto [Op, Direction] = Name.split('.');
  int Mode = StringSwitch<int>(Direction)
                 .Case("rn", 0)
                 .Case("rm", 1)
                 .Case("rp", 2)
                 .Case("rz", 3)
                 .Default(-1);
  if (Mode < 0)
    return 0;
  unsigned Code = StringSwitch<unsigned>(Op)
                      .Case("add", Double ? SASS::DADD_MODE : SASS::FADD_MODE)
                      .Case("mul", Double ? SASS::DMUL_MODE : SASS::FMUL_MODE)
                      .Case("fma", Double ? SASS::DFMA_MODE : SASS::FFMA_MODE)
                      .Default(0);
  if (Code)
    I.getOperand(1).ChangeToImmediate(Mode | (FTZ << 2) | (Sat << 3));
  return Code;
}

static const APInt &constantOperand(MachineInstr &I, MachineRegisterInfo &MRI,
                                    unsigned Op) {
  auto *C = MRI.getVRegDef(I.getOperand(Op).getReg());
  if (C->getOpcode() != G_CONSTANT)
    SASS::fail(I, "expected immediate barrier number or full-warp member mask");
  return C->getOperand(1).getCImm()->getValue();
}

unsigned SASS::selectIntrinsic(MachineInstr &I, MachineRegisterInfo &MRI) {
  unsigned N = I.getNumExplicitDefs();
  auto ID = I.getOperand(N).getIntrinsicID();
  auto checkWarp = [&](unsigned Mask) {
    if (!constantOperand(I, MRI, Mask).isAllOnes())
      SASS::fail(I, "expected a full-warp member mask");
    I.removeOperand(Mask);
  };
  auto withoutID = [&](unsigned Opcode) {
    I.removeOperand(N);
    return Opcode;
  };
  auto withID = [&](unsigned Opcode) {
    I.getOperand(N).ChangeToImmediate(ID);
    return Opcode;
  };
  switch (ID) {
  case Intrinsic::nvvm_barrier_cta_red_and_all:
  case Intrinsic::nvvm_barrier_cta_red_and_aligned_all:
  case Intrinsic::nvvm_barrier_cta_red_or_all:
  case Intrinsic::nvvm_barrier_cta_red_or_aligned_all:
  case Intrinsic::nvvm_barrier_cta_red_popc_all:
  case Intrinsic::nvvm_barrier_cta_red_popc_aligned_all:
  case Intrinsic::nvvm_barrier_cta_sync_aligned_all:
  case Intrinsic::nvvm_barrier_cta_sync_all: {
    auto &Slot = constantOperand(I, MRI, N + 1);
    if (!Slot.isIntN(4))
      SASS::fail(I, "expected immediate barrier number in 0..15");
    I.getOperand(N).ChangeToImmediate(Slot.getZExtValue());
    I.removeOperand(N + 1);
    if (!N)
      return SASS::BAR_SYNC;
    if (ID == Intrinsic::nvvm_barrier_cta_red_and_all ||
        ID == Intrinsic::nvvm_barrier_cta_red_and_aligned_all)
      return SASS::BAR_AND;
    if (ID == Intrinsic::nvvm_barrier_cta_red_or_all ||
        ID == Intrinsic::nvvm_barrier_cta_red_or_aligned_all)
      return SASS::BAR_OR;
    return SASS::BAR_POPC;
  }
  case Intrinsic::nvvm_bar_warp_sync:
    checkWarp(N + 1);
    return withoutID(SASS::WARPSYNC);
  case Intrinsic::nvvm_activemask:
    return withoutID(SASS::ACTIVE_MASK);
  case Intrinsic::nvvm_vote_any_sync:
  case Intrinsic::nvvm_vote_all_sync:
  case Intrinsic::nvvm_vote_uni_sync:
  case Intrinsic::nvvm_vote_ballot_sync:
    checkWarp(N + 1);
    return ID == Intrinsic::nvvm_vote_ballot_sync ? withoutID(SASS::BALLOT)
                                                  : withID(SASS::VOTE);
  case Intrinsic::nvvm_match_any_sync_i32:
  case Intrinsic::nvvm_match_any_sync_i64:
  case Intrinsic::nvvm_match_all_sync_i32p:
  case Intrinsic::nvvm_match_all_sync_i64p:
    checkWarp(N + 1);
    if (N == 1)
      return withoutID(ID == Intrinsic::nvvm_match_any_sync_i64
                           ? SASS::MATCH_ANY64
                           : SASS::MATCH_ANY);
    return withoutID(ID == Intrinsic::nvvm_match_all_sync_i64p
                         ? SASS::MATCH_ALL64
                         : SASS::MATCH_ALL);
  case Intrinsic::nvvm_redux_sync_add:
  case Intrinsic::nvvm_redux_sync_and:
  case Intrinsic::nvvm_redux_sync_or:
  case Intrinsic::nvvm_redux_sync_xor:
  case Intrinsic::nvvm_redux_sync_min:
  case Intrinsic::nvvm_redux_sync_max:
  case Intrinsic::nvvm_redux_sync_umin:
  case Intrinsic::nvvm_redux_sync_umax:
    checkWarp(N + 2);
    return withID(SASS::REDUX);
  case Intrinsic::nvvm_read_ptx_sreg_warpsize:
    I.getOperand(N).ChangeToImmediate(32);
    return SASS::MOV32I;
  case Intrinsic::nvvm_read_ptx_sreg_clock:
  case Intrinsic::nvvm_read_ptx_sreg_globaltimer_lo:
  case Intrinsic::nvvm_read_ptx_sreg_smid:
  case Intrinsic::nvvm_read_ptx_sreg_warpid:
    return withID(SASS::OBSERVE32);
  case Intrinsic::nvvm_read_ptx_sreg_clock64:
  case Intrinsic::nvvm_read_ptx_sreg_globaltimer:
    return withID(SASS::OBSERVE64);
  case Intrinsic::nvvm_read_ptx_sreg_lanemask_eq:
  case Intrinsic::nvvm_read_ptx_sreg_lanemask_lt:
  case Intrinsic::nvvm_read_ptx_sreg_lanemask_le:
  case Intrinsic::nvvm_read_ptx_sreg_lanemask_gt:
  case Intrinsic::nvvm_read_ptx_sreg_lanemask_ge:
  case Intrinsic::nvvm_read_ptx_sreg_nwarpid:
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
    return withID(SASS::S2R);
  default:
    if (unsigned Op = explicitArithmetic(I, Intrinsic::getBaseName(ID)))
      return Op;
    // All four shuffle modes share the same operand contract for i32 and f32.
    if (Intrinsic::getBaseName(ID).starts_with("llvm.nvvm.shfl.sync.")) {
      checkWarp(N + 1);
      return withID(N == 2 ? SASS::SHFL_P : SASS::SHFL);
    }
    SASS::fail(I, "unsupported intrinsic");
  }
}
