// Round binary64 division and square root on a normalized significand.
// The high-word MUFU result is a seed only. All comparisons that decide
// the last bit use fresh residuals computed by a single DFMA.
#include "Refine.h"
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"

using namespace llvm;

namespace {
class Binary64 {
  MachineIRBuilder &B;
  const LLT D = LLT::scalar(64), W = LLT::scalar(32), P = LLT::scalar(1);
  static constexpr int Bias = 1023;

  Register word(Register R, unsigned N) {
    return B.buildInstr(SASS::WORD2, {W}, {R}).addImm(N).getReg(0);
  }
  Register pair(Register Lo, Register Hi) {
    return B.buildInstr(SASS::PACK2, {D}, {Lo, Hi}).getReg(0);
  }
  Register c(int64_t V) { return B.buildConstant(W, V).getReg(0); }
  Register fp(double V) { return B.buildFConstant(D, V).getReg(0); }
  Register inf() { return B.buildConstant(D, 0x7ff0000000000000LL).getReg(0); }
  Register nan() { return B.buildConstant(D, 0x7ff8000000000000LL).getReg(0); }

  // Each builder call emits an instruction. Keep the order explicit even
  // for constants so edit IDs are stable across host C++ compilers.
  Register scale(Register BiasedExp) {
    auto Lo = c(0);
    return pair(Lo, B.buildShl(W, BiasedExp, c(20)).getReg(0));
  }

  struct Parts {
    Register Mantissa;
    Register Exp;
  };

  Parts normalize(Register Input) {
    // Doubling the high word discards the sign. For a nonzero subnormal
    // move its leading bit to position 52 and compensate in the exponent.
    // The leading zero count of the isolated fraction is in [12,64],
    // including at zero. No shift can be negative or consume 64 bits.
    auto High = word(Input, 1), Low = word(Input, 0);
    auto Fraction = B.buildAnd(W, High, c(0xfffff));
    auto Twice = B.buildAdd(W, High, High);
    auto Raw = B.buildLShr(W, Twice, c(21));
    auto Tiny = B.buildICmp(CmpInst::ICMP_EQ, P, Raw, c(0));
    auto Bits = pair(Low, Fraction.getReg(0));
    auto Leading = B.buildInstr(TargetOpcode::G_CTLZ, {D}, {Bits});
    auto Count = word(Leading.getReg(0), 0);
    auto Shift = B.buildSub(W, Count, c(11));
    auto Shifted = B.buildShl(D, Bits, B.buildZExt(D, Shift)).getReg(0);
    auto Hi = B.buildSelect(W, Tiny, word(Shifted, 1), Fraction);
    auto Lo = B.buildSelect(W, Tiny, word(Shifted, 0), Low);
    // Bit 52 is included in the biased exponent of 1.0.
    auto Top = B.buildOr(W, Hi, c(Bias << 20));
    auto Exp = B.buildSelect(W, Tiny, B.buildSub(W, c(1), Shift), Raw);
    return {pair(Lo.getReg(0), Top.getReg(0)), Exp.getReg(0)};
  }

  Register quotient(Register X, Register Y) {
    // 1 <= Y < 2, Y <= X < 2*Y. The seed has |1-Y*R| < 2^-18 on
    // sm_120. Each correction squares the preceding error, so Q is
    // within 0.501 ulp of X/Y even in the worst seed interval.
    auto R = B.buildInstr(SASS::RCP64H, {D}, {Y});
    auto MinusY = B.buildFNeg(D, Y);
    auto Error = B.buildFMA(D, MinusY, R, fp(1));
    auto Inv = B.buildFMA(D, Error, R, R);
    auto Q0 = B.buildFMul(D, X, Inv);
    auto Residual = B.buildFMA(D, MinusY, Q0, X);
    return B.buildFMA(D, Residual, Inv, Q0).getReg(0);
  }

  // Compare a finite residual with +/-Limit. Signed integer order
  // handles the positive threshold, unsigned order compares magnitudes
  // for negative residuals. Neither test moves an exact signed zero.
  // The desired neighbor is one encoding step away, also just below 2.
  Register correct(Register Q, Register R, Register Limit, bool Root) {
    auto Up = B.buildICmp(CmpInst::ICMP_SGT, P, R, Limit);
    auto Down = B.buildICmp(Root ? CmpInst::ICMP_UGE : CmpInst::ICMP_UGT, P, R,
                            B.buildFNeg(D, Limit));
    auto One = c(1), MinusOne = c(-1);
    auto Delta =
        B.buildSelect(W, Up, One, B.buildSelect(W, Down, MinusOne, c(0)));
    return B.buildAdd(D, Q, B.buildSExt(D, Delta)).getReg(0);
  }

  Register roundQuotient(Register X, Register Y, Register Exp) {
    auto Q = quotient(X, Y);
    auto Error = B.buildFMA(D, B.buildFNeg(D, Y), Q, X);
    // At full precision a quotient cannot be a midpoint. Compare the
    // exact residual near the boundary to half the spacing times Y.
    auto YLo = word(Y, 0), YHi = word(Y, 1);
    auto Half = pair(YLo, B.buildSub(W, YHi, c(53 << 20)).getReg(0));
    // Scaling a subnormal result drops k = 1-Exp bits. A rounded
    // candidate can coincide with a midpoint on that coarser grid only
    // if it is odd for k=1, or even for k>1. In those cases move one
    // step toward the exact answer if the residual is nonzero. All other
    // grid midpoints are at least two steps away. Limit 0 enables the
    // correction, infinity disables it. See sm120_math/binary64.md.
    auto Sub = B.buildICmp(CmpInst::ICMP_SLT, P, Exp, c(1));
    auto More = B.buildAShr(W, Exp, c(31));
    auto Parity = B.buildXor(W, More, word(Q, 0));
    auto Inverted = B.buildXor(W, Parity, c(-1));
    auto Reject = B.buildAnd(W, Inverted, c(1));
    auto Top = B.buildMul(W, Reject, c(0x7ff00000));
    auto Coarse = pair(c(0), Top.getReg(0));
    auto Limit = B.buildSelect(D, Sub, Coarse, Half);
    auto R = correct(Q, Error.getReg(0), Limit.getReg(0), false);
    // Split the scale so the multiplier is itself normal through the
    // last nonzero subnormal. Only the final multiply rounds onto the
    // output grid. Lower exponents can safely clamp the factor to zero.
    auto SubShift = c(54);
    auto Shift = B.buildSelect(W, Sub, SubShift, c(0));
    auto RHi = word(R, 1);
    auto Hi = B.buildSub(W, RHi, B.buildShl(W, Shift, c(20)));
    auto Adjusted = pair(word(R, 0), Hi.getReg(0));
    auto Shifted = B.buildAdd(W, Exp, Shift);
    auto Nonnegative = B.buildSMax(W, Shifted, c(0));
    auto E = B.buildSMin(W, Nonnegative, c(2047));
    return B.buildFMul(D, Adjusted, scale(E.getReg(0))).getReg(0);
  }

  Register root(Register X) {
    // 1 <= X < 4. Refine both sqrt(X) and half its reciprocal.
    auto R = B.buildInstr(SASS::RSQ64H, {D}, {X});
    auto Half = fp(0.5);
    auto Q0 = B.buildFMul(D, X, R);
    // The high-word seed is a normal in [0.5,1] with a zero low word.
    auto RHi = word(R.getReg(0), 1);
    auto Hi = B.buildSub(W, RHi, c(1 << 20));
    auto H0 = pair(c(0), Hi.getReg(0));
    auto Error = B.buildFMA(D, B.buildFNeg(D, Q0), H0, Half);
    auto H1 = B.buildFMA(D, Error, H0, H0);
    auto R0 = B.buildFMA(D, B.buildFNeg(D, Q0), Q0, X);
    auto Q1 = B.buildFMA(D, R0, H0, Q0);
    auto R1 = B.buildFMA(D, B.buildFNeg(D, Q1), Q1, X);
    auto Q = B.buildFMA(D, R1, H1, Q1);
    // For h=2^-52, X-Q^2 is a multiple of h^2 near the midpoint.
    // Comparing with +/-Q*h thus handles the extra h^2/4 exactly.
    auto Rem = B.buildFMA(D, B.buildFNeg(D, Q), Q, X);
    auto QHi = word(Q.getReg(0), 1);
    auto Top = B.buildSub(W, QHi, c(52 << 20));
    auto Limit = pair(word(Q.getReg(0), 0), Top.getReg(0));
    return correct(Q.getReg(0), Rem.getReg(0), Limit, true);
  }

public:
  explicit Binary64(MachineIRBuilder &B) : B(B) {}

  void divide(Register Dest, Register A, Register C) {
    auto N = normalize(A), M = normalize(C);
    // Both significands are positive. Incrementing just the exponent
    // word makes the normalized dividend at least as large as the divisor.
    auto Small = B.buildICmp(CmpInst::ICMP_ULT, P, N.Mantissa, M.Mantissa);
    auto Unit = c(1 << 20);
    auto Adjust = B.buildSelect(W, Small, Unit, c(0));
    auto NLo = word(N.Mantissa, 0), NHi = word(N.Mantissa, 1);
    auto X = pair(NLo, B.buildAdd(W, NHi, Adjust).getReg(0));
    auto Difference = B.buildSub(W, N.Exp, M.Exp);
    auto LowBias = c(Bias - 1);
    auto E =
        B.buildAdd(W, Difference, B.buildSelect(W, Small, LowBias, c(Bias)));
    auto Q = roundQuotient(X, M.Mantissa, E.getReg(0));

    auto AAbs = B.buildFAbs(D, A);
    auto CAbs = B.buildFAbs(D, C);
    auto Az = B.buildICmp(CmpInst::ICMP_EQ, P, AAbs, fp(0));
    auto Cz = B.buildICmp(CmpInst::ICMP_EQ, P, CAbs, fp(0));
    auto Ai = B.buildICmp(CmpInst::ICMP_EQ, P, AAbs, inf());
    auto Ci = B.buildICmp(CmpInst::ICMP_EQ, P, CAbs, inf());
    auto Zero = B.buildOr(P, Az, Ci);
    auto Infinite = B.buildOr(P, Ai, Cz);
    auto Magnitude = B.buildSelect(D, Zero, fp(0), Q);
    auto Special = B.buildSelect(D, Infinite, inf(), Magnitude);
    auto Signed = B.buildInstr(TargetOpcode::G_FCOPYSIGN, {D},
                               {Special, B.buildXor(D, A, C)});
    // Both conditions hold precisely for 0/0 and infinity/infinity.
    auto Invalid = B.buildAnd(P, Zero, Infinite);
    auto Largest = B.buildUMax(D, AAbs, CAbs);
    auto Uno = B.buildICmp(CmpInst::ICMP_UGT, P, Largest, inf());
    auto IsNaN = B.buildOr(P, Invalid, Uno);
    B.buildSelect(Dest, IsNaN, nan(), Signed);
  }

  void squareRoot(Register Dest, Register A) {
    auto N = normalize(A);
    auto E = B.buildSub(W, N.Exp, c(Bias));
    // Absorb the odd exponent bit into the significand before taking
    // the root. All nonzero finite roots have a normal exponent.
    auto Odd = B.buildAnd(W, E, c(1));
    auto NHi = word(N.Mantissa, 1);
    auto Top = B.buildAdd(W, NHi, B.buildShl(W, Odd, c(20)));
    auto X = pair(word(N.Mantissa, 0), Top.getReg(0));
    auto Q = root(X);
    auto HalfExp = B.buildAShr(W, E, c(1));
    auto Scale = B.buildShl(W, HalfExp, c(20));
    auto QLo = word(Q, 0), QHi = word(Q, 1);
    auto Result = pair(QLo, B.buildAdd(W, QHi, Scale).getReg(0));
    auto Special =
        B.buildSelect(D, B.buildICmp(CmpInst::ICMP_EQ, P, A, inf()), A, Result);
    auto Invalid = B.buildICmp(CmpInst::ICMP_UGT, P, A, inf());
    auto Positive = B.buildSelect(D, Invalid, nan(), Special);
    auto Twice = B.buildAdd(D, A, A);
    auto Zero = B.buildICmp(CmpInst::ICMP_EQ, P, Twice, fp(0));
    B.buildSelect(Dest, Zero, A, Positive);
  }
};
} // namespace

void SASS::buildDoubleMath(MachineIRBuilder &B, MachineInstr &I) {
  Binary64 Math(B);
  auto [Dst, X] = I.getFirst2Regs();
  if (I.getOpcode() == TargetOpcode::G_FDIV)
    Math.divide(Dst, X, I.getOperand(2).getReg());
  else
    Math.squareRoot(Dst, X);
}
