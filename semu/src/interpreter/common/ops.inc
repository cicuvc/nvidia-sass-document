// Single dispatch list for execution, debugger support, and generation of
// the per-architecture capability manifest. Each entry returns Status.
// Use the effective (post-predicate) mask for all architectural writes.

// control flow
SEMU_OP(BRA, do_bra(ws, mask, inst, pc, fault))
SEMU_OP(BRX, do_bra(ws, mask, inst, pc, fault))
SEMU_OP(JMP, do_bra(ws, mask, inst, pc, fault))
SEMU_OP(JMX, do_bra(ws, mask, inst, pc, fault))
SEMU_OP(BSSY, do_bssy(ws, inst, pc, mask, fault))
SEMU_OP(BSYNC, do_bsync(ws, inst, pc, mask, fault))
SEMU_OP(BREAK, do_bsync(ws, inst, pc, mask, fault))
SEMU_OP(EXIT, do_exit(ws, inst, mask, pc))
SEMU_OP(S2R, do_s2r(ws, inst, mask, pc, fault))
SEMU_OP(S2UR, do_s2r(ws, inst, mask, pc, fault))
SEMU_OP(CS2R, do_s2r(ws, inst, mask, pc, fault))
SEMU_OP(CS2UR, do_s2r(ws, inst, mask, pc, fault))
SEMU_OP(UVIRTCOUNT, do_resources(ws, inst, mask))
SEMU_OP(USETMAXREG, do_resources(ws, inst, mask))
SEMU_OP(GETLMEMBASE, do_resources(ws, inst, mask))
SEMU_OP(SETLMEMBASE, do_resources(ws, inst, mask))
SEMU_OP(WARPSYNC, do_warpsync(ws, inst, pc, mask, fault))
SEMU_OP(ENDCOLLECTIVE, do_warpsync(ws, inst, pc, mask, fault))
SEMU_OP(BAR, do_bar(ws, inst, mask, pc, fault))
SEMU_OP(NOP, Status::success())

#include "integer_ops.inc"

// Memory addresses and widths vary by format, not by execution mode.
SEMU_OP(LD, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(ST, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(LDG, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(STG, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(LDS, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(STS, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(LDL, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(STL, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(LDC, do_ldc(ws, mask, inst, pc, fault))
SEMU_OP(LDCU, do_ldc(ws, mask, inst, pc, fault))
SEMU_OP(ULDC, do_ldc(ws, mask, inst, pc, fault))
SEMU_OP(ATOM, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(ATOMS, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(REDS, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(ATOMG, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(REDG, do_memory(ws, mask, inst, pc, fault))
SEMU_OP(MEMBAR, do_membar(ws, inst))
SEMU_OP(FENCE, do_fence(ws))
SEMU_OP(ERRBAR, do_errbar(ws, inst, pc))
SEMU_OP(CGAERRBAR, do_cgaerrbar(ws, inst, pc))
SEMU_OP(CCTL, do_cctl(ws, inst, pc))
SEMU_OP(DEPBAR, (do_depbar(ws, inst, pc), Status::success()))
SEMU_OP(LDGDEPBAR, (do_ldgdepbar(ws, inst, pc), Status::success()))
SEMU_OP(LDGSTS, do_ldgsts(ws, mask, inst, pc, fault))

// mbarrier / TMA families
#include "async_ops.inc"

// tensor core
#include "matrix_ops.inc"
SEMU_OP(HMMA, do_hmma(ws, mask, inst, pc, fault))
SEMU_OP(QMMA, do_qmma(ws, mask, inst, pc, fault))
SEMU_OP(OMMA, do_omma(ws, mask, inst, pc, fault))

// Floating-point and warp instructions
SEMU_OP(MUFU, execute_sfu(ws, mask, inst, *memory_))
SEMU_OP(FCHK, execute_sfu(ws, mask, inst, *memory_))
SEMU_OP(FADD, do_fp_arithmetic(ws, mask, inst))
SEMU_OP(FMUL, do_fp_arithmetic(ws, mask, inst))
SEMU_OP(FFMA, do_fp_arithmetic(ws, mask, inst))
SEMU_OP(DADD, do_fp_arithmetic(ws, mask, inst))
SEMU_OP(DMUL, do_fp_arithmetic(ws, mask, inst))
SEMU_OP(DFMA, do_fp_arithmetic(ws, mask, inst))
SEMU_OP(UFADD, do_fp_arithmetic(ws, mask, inst))
SEMU_OP(UFMUL, do_fp_arithmetic(ws, mask, inst))
SEMU_OP(UFFMA, do_fp_arithmetic(ws, mask, inst))
SEMU_OP(FSETP, do_fsetp(ws, mask, inst))
SEMU_OP(FSET, do_fset(ws, mask, inst))
SEMU_OP(FMNMX, do_fmnmx(ws, mask, inst))
SEMU_OP(FSEL, do_fsel(ws, mask, inst))
SEMU_OP(F2F, do_f2f(ws, mask, inst))
SEMU_OP(I2F, do_i2f(ws, mask, inst))
SEMU_OP(F2I, do_f2i(ws, mask, inst))
SEMU_OP(FRND, do_frnd(ws, mask, inst))
SEMU_OP(P2R, do_p2r(ws, mask, inst))
SEMU_OP(VOTE, do_vote(ws, mask, inst))
SEMU_OP(VOTEU, do_vote(ws, mask, inst))
SEMU_OP(ELECT, do_elect(ws, mask, inst))
SEMU_OP(REDUX, do_redux(ws, mask, inst))
SEMU_OP(SHFL, do_shfl(ws, mask, inst))
#include "packed_ops.inc"
