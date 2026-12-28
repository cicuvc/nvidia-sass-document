// Round an sm_120 MUFU estimate using single-precision residuals.
#include "Refine.h"
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"

using namespace llvm;

void SASS::buildSquareRoot32(MachineIRBuilder &B, Register Dst, Register X) {
  const LLT T = LLT::scalar(32), P = LLT::scalar(1);
  // For x >= 2^-77 the smallest spacing below sqrt(x) is 2^-62.
  // Scaling smaller positive inputs keeps its square normal, down to the
  // smallest input subnormal. A negative input uses MUFU's native special
  // value handling. The integer test also works in preserve-sign FTZ mode.
  auto Tiny =
      B.buildICmp(CmpInst::ICMP_ULT, P, X, B.buildConstant(T, 0x19000000));
  auto Y =
      B.buildSelect(T, Tiny, B.buildFMul(T, X, B.buildFConstant(T, 0x1p96)), X);
  auto Q = B.buildInstr(SASS::MUFU_SQRT, {T}, {Y});
  auto MinusQ = B.buildFNeg(T, Q);
  auto E = B.buildFMA(T, MinusQ, Q, Y);
  auto Zero = B.buildFConstant(T, 0.0);
  auto Lower = B.buildFCmp(CmpInst::FCMP_OLT, P, E, Zero);
  auto Down = B.buildConstant(T, -1);
  auto Step = B.buildSelect(T, Lower, Down, B.buildConstant(T, 1));
  auto Next = B.buildAdd(T, Q, Step);

  // MUFU.SQRT is at most one neighbor away on sm_120 (check_fp32.py
  // sweeps both significand ranges). Let h be the signed distance to
  // that neighbor. The square of the midpoint is Q^2 + Q*h + h^2/4.
  // Both Y and Q^2 are multiples of h^2 near the midpoint, and Q*h is
  // exact. Thus move upward for E > Q*h, downward for E <= Q*h.
  // Adjacent residuals around the threshold are exactly representable.
  // For zero, infinity and NaN both ordered comparisons are false.
  auto H = B.buildFSub(T, Next, Q);
  auto Delta = B.buildFMA(T, MinusQ, H, E);
  auto Above = B.buildFCmp(CmpInst::FCMP_OGT, P, Delta, Zero);
  auto Corrected = B.buildSelect(T, B.buildXor(P, Lower, Above), Next, Q);
  B.buildSelect(Dst, Tiny,
                B.buildFMul(T, Corrected, B.buildFConstant(T, 0x1p-48)),
                Corrected);
}
